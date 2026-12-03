import { adminHostAllowed } from "./_access.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});
function preview(r){try{const h=new URL(r.url).hostname.toLowerCase();return h.endsWith(".compra-deboa.pages.dev")&&h!=="compra-deboa.pages.dev"}catch{return false}}
function auth(r,e){return Boolean(e.ADMIN_TOKEN)&&r.headers.get("authorization")===`Bearer ${e.ADMIN_TOKEN}`}
export async function onRequestPost({request,env}){
 if(!preview(request))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 const offerId=String(b.offer_id||"");const hours=Number(b.expiration_hours??48);
 if(!offerId||offerId.length>400||!Number.isInteger(hours)||hours<1||hours>168)return json({error:"invalid_request"},400);
 try{
  const row=await env.DB.prepare(`SELECT o.offer_id,o.status,o.current_price,o.reference_price,p.title,p.product_url,p.image_url,
    al.affiliate_url,al.verification_status affiliate_status
   FROM offers o JOIN products p ON p.product_key=o.product_key
   JOIN affiliate_links al ON al.product_key=p.product_key WHERE o.offer_id=?`).bind(offerId).first();
  if(!row)return json({error:"offer_not_found"},404);
  if(row.status!=="approved")return json({error:"offer_not_approved",status:row.status},409);
  if(row.affiliate_status!=="verified"||!row.affiliate_url)return json({error:"affiliate_link_not_verified"},409);
  if(!row.product_url||!/^https:\/\//i.test(row.product_url))return json({error:"product_page_missing"},409);
  const savings=Number(row.reference_price)-Number(row.current_price);
  if(!Number.isFinite(savings)||savings<20)return json({error:"discount_below_minimum"},409);
  const expiresAt=new Date(Date.now()+hours*3600000).toISOString();
  await env.DB.batch([
   env.DB.prepare(`UPDATE offers SET status='published',published_at=datetime('now'),expires_at=?,updated_at=datetime('now')
    WHERE offer_id=? AND status='approved'`).bind(expiresAt,offerId),
   env.DB.prepare(`INSERT OR IGNORE INTO publication_events(offer_id,channel,action,external_reference,payload_json)
    SELECT offer_id,'site','publish',product_url,json_object('title',?,'affiliate_url',?,'product_url',?) FROM offers
    WHERE offer_id=? AND status='published'`).bind(row.title,row.affiliate_url,row.product_url,offerId),
   env.DB.prepare(`INSERT OR IGNORE INTO telegram_deliveries(offer_id,status) SELECT offer_id,'pending'
    FROM offers WHERE offer_id=? AND status='published'`).bind(offerId)
  ]);
  const final=await env.DB.prepare("SELECT status,expires_at FROM offers WHERE offer_id=?").bind(offerId).first();
  if(final?.status!=="published")return json({error:"publication_state_conflict",status:final?.status||null},409);
  return json({offer_id:offerId,status:"published",expires_at:final.expires_at,site_url:"https://compradeboa.com/",telegram_queued:true});
 }catch(e){return json({error:"offer_publish_failed",detail:String(e?.message||"database_error").slice(0,120)},500)}
}
