import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});

function auth(r,e){return adminTokenAuthorized(r,e)}
export async function onRequestPost({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 const offerId=String(b.offer_id||"");const hours=Number(b.expiration_hours??48);
 if(!offerId||offerId.length>400||!Number.isInteger(hours)||hours<1||hours>168)return json({error:"invalid_request"},400);
 let stage="load_offer";
 try{
  const row=await env.DB.prepare(`SELECT o.offer_id,o.status,o.current_price,o.reference_price,p.title,p.product_url,p.image_url,
    al.affiliate_url,al.verification_status affiliate_status,al.affiliate_owner_confirmed,al.marketplace
   FROM offers o JOIN products p ON p.product_key=o.product_key
   JOIN affiliate_links al ON al.product_key=p.product_key WHERE o.offer_id=?`).bind(offerId).first();
  if(!row)return json({error:"offer_not_found"},404);
  if(row.status!=="approved")return json({error:"offer_not_approved",status:row.status},409);
  if(!row.affiliate_url)return json({error:"affiliate_link_missing"},409);
  if(row.affiliate_status!=="verified"){
   const hosts={
    amazon:["link.amazon","amzn.to","amazon.com.br","www.amazon.com.br"],
    "mercado-livre":["meli.la","mercadolivre.com.br","www.mercadolivre.com.br","produto.mercadolivre.com.br"],
    shopee:["s.shopee.com.br","shopee.com.br","www.shopee.com.br"]
   };
   let affiliate;
   try{affiliate=new URL(row.affiliate_url)}catch{return json({error:"affiliate_url_invalid"},409)}
   if(row.affiliate_status!=="pending"||Number(row.affiliate_owner_confirmed)!==1||
      affiliate.protocol!=="https:"||!hosts[row.marketplace]?.includes(affiliate.hostname.toLowerCase())){
    return json({error:"affiliate_link_not_verified_or_manually_eligible"},409);
   }
  }
  if(!row.product_url||!/^https:\/\//i.test(row.product_url))return json({error:"product_page_missing"},409);
  if(!row.image_url)return json({error:"product_image_missing"},409);
  let productImage;
  try{productImage=new URL(row.image_url)}catch{return json({error:"product_image_invalid"},409)}
  if(productImage.protocol!=="https:"||!productImage.hostname||productImage.username||productImage.password)
   return json({error:"product_image_invalid"},409);
  const savings=Number(row.reference_price)-Number(row.current_price);
  if(!Number.isFinite(savings)||savings<20)return json({error:"discount_below_minimum"},409);
  const expiresAt=new Date(Date.now()+hours*3600000).toISOString();
  stage="publish_offer_and_queue_site_telegram";
  await env.DB.batch([
   env.DB.prepare(`UPDATE offers SET status='published',published_at=datetime('now'),expires_at=?,updated_at=datetime('now')
    WHERE offer_id=? AND status='approved'`).bind(expiresAt,offerId),
   env.DB.prepare(`INSERT OR IGNORE INTO publication_events(offer_id,channel,action,external_reference,payload_json)
    SELECT offer_id,'site','publish',?,json_object('title',?,'affiliate_url',?,'product_url',?) FROM offers
    WHERE offer_id=? AND status='published'`).bind(row.product_url,row.title,row.affiliate_url,row.product_url,offerId),
   env.DB.prepare(`INSERT OR IGNORE INTO telegram_deliveries(offer_id,status) SELECT offer_id,'pending'
    FROM offers WHERE offer_id=? AND status='published'`).bind(offerId)
  ]);
  stage="confirm_publication";
  const final=await env.DB.prepare("SELECT status,expires_at FROM offers WHERE offer_id=?").bind(offerId).first();
  if(final?.status!=="published")return json({error:"publication_state_conflict",status:final?.status||null},409);

  // Solicita a drenagem imediata da fila. O cron continua como mecanismo de recuperação.
  let telegramTriggered=false;
  let telegramTriggerReason="github_dispatch_not_configured";
  if(env.GARIMPEIRO_GITHUB_TOKEN){
   try{
    const dispatch=await fetch("https://api.github.com/repos/tamuatendendo-ctrl/compra-deboa/actions/workflows/garimpeiro-telegram.yml/dispatches",{
     method:"POST",
     headers:{
      "Accept":"application/vnd.github+json",
      "Authorization":"Bearer "+env.GARIMPEIRO_GITHUB_TOKEN,
      "X-GitHub-Api-Version":"2022-11-28",
              "User-Agent":"CompraDeBoa-Garimpeiro/1.0",
      "Content-Type":"application/json"
     },
     body:JSON.stringify({ref:"main"})
    });
    if(dispatch.ok){telegramTriggered=true;telegramTriggerReason=null;}
    else telegramTriggerReason="github_dispatch_http_"+dispatch.status;
   }catch(error){telegramTriggerReason=String(error?.message||"github_dispatch_failed").slice(0,120);}
  }
  return json({
   offer_id:offerId,status:"published",expires_at:final.expires_at,
   site_url:"https://compradeboa.com/",telegram_queued:true,
   telegram_triggered:telegramTriggered,telegram_trigger_reason:telegramTriggerReason
  });
 }catch(e){return json({error:"offer_publish_failed",stage,detail:String(e?.message||"database_error").slice(0,240)},500)}
}
