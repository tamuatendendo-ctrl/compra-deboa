import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});

function auth(r,e){return adminTokenAuthorized(r,e)}
export async function onRequestPost({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 const offerId=String(b.offer_id||"");const action=String(b.action||"");
 if(!offerId||offerId.length>400||!["approve","approve_manual","reject"].includes(action))return json({error:"invalid_request"},400);
 try{
  const row=await env.DB.prepare(`SELECT o.offer_id,o.status,o.current_price,o.reference_price,p.product_url,
    al.verification_status affiliate_status,al.affiliate_url,al.affiliate_owner_confirmed,al.marketplace
   FROM offers o JOIN products p ON p.product_key=o.product_key
   LEFT JOIN affiliate_links al ON al.product_key=p.product_key WHERE o.offer_id=?`).bind(offerId).first();
  if(!row)return json({error:"offer_not_found"},404);
  if(!["candidate","pending_affiliate","approved"].includes(row.status))return json({error:"offer_not_reviewable",status:row.status},409);
  if(action==="approve" || action==="approve_manual"){
   if(action==="approve" && row.affiliate_status!=="verified")return json({error:"affiliate_link_not_verified"},409);
   if(action==="approve_manual"){
    const hosts={
     amazon:["link.amazon","amzn.to","amazon.com.br","www.amazon.com.br"],
     "mercado-livre":["meli.la","mercadolivre.com.br","www.mercadolivre.com.br","produto.mercadolivre.com.br"],
     shopee:["s.shopee.com.br","shopee.com.br","www.shopee.com.br"]
    };
    let affiliate;
    try{affiliate=new URL(row.affiliate_url||"")}catch{return json({error:"affiliate_url_invalid"},409)}
    if(row.affiliate_status!=="pending"||Number(row.affiliate_owner_confirmed)!==1||
       affiliate.protocol!=="https:"||!hosts[row.marketplace]?.includes(affiliate.hostname.toLowerCase())){
      return json({error:"manual_approval_requirements_not_met"},409);
    }
   }
   if(!row.product_url)return json({error:"product_page_missing"},409);
   const savings=Number(row.reference_price)-Number(row.current_price);
   if(!Number.isFinite(savings)||savings<20)return json({error:"discount_below_minimum",minimum_savings_brl:20,actual_savings_brl:Number.isFinite(savings)?Number(savings.toFixed(2)):null},409);
  }
  const status=(action==="approve"||action==="approve_manual")?"approved":"rejected";
  const result=await env.DB.prepare(`UPDATE offers SET status=?,validated_at=datetime('now'),updated_at=datetime('now')
   WHERE offer_id=? AND status IN ('candidate','pending_affiliate','approved')`).bind(status,offerId).run();
  if(!result.meta?.changes)return json({error:"offer_state_changed"},409);
  return json({offer_id:offerId,status,approved:action==="approve"});
 }catch(e){return json({error:"offer_review_failed",detail:String(e?.message||"database_error").slice(0,120)},500)}
}
