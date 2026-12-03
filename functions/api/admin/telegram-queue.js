import { adminHostAllowed } from "./_access.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});
function preview(r){try{const h=new URL(r.url).hostname.toLowerCase();return h.endsWith(".compra-deboa.pages.dev")&&h!=="compra-deboa.pages.dev"}catch{return false}}
function auth(r,e){return Boolean(e.ADMIN_TOKEN)&&r.headers.get("authorization")===`Bearer ${e.ADMIN_TOKEN}`}
export async function onRequestGet({request,env}){
 if(!preview(request))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 const limit=Math.min(50,Math.max(1,Number(new URL(request.url).searchParams.get("limit")||20)));
 if(!Number.isInteger(limit))return json({error:"invalid_limit"},400);
 try{
  const {results=[]}=await env.DB.prepare(`SELECT d.offer_id,d.attempts,p.title,p.marketplace,p.image_url,p.product_url,
    o.current_price,o.reference_price,o.discount_percent,o.expires_at,al.affiliate_url
   FROM telegram_deliveries d JOIN offers o ON o.offer_id=d.offer_id
   JOIN products p ON p.product_key=o.product_key JOIN affiliate_links al ON al.product_key=p.product_key
   WHERE d.status='pending' AND o.status='published' AND datetime(o.expires_at)>datetime('now')
   ORDER BY d.created_at,d.offer_id LIMIT ?`).bind(limit).all();
  return json({deliveries:results,count:results.length});
 }catch{return json({error:"telegram_queue_failed"},500)}
}
export async function onRequestPost({request,env}){
 if(!preview(request))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 const offerId=String(b.offer_id||"");const messageId=String(b.telegram_message_id||"");
 if(!offerId||offerId.length>400||!messageId||messageId.length>80)return json({error:"invalid_request"},400);
 try{
  const result=await env.DB.prepare(`UPDATE telegram_deliveries SET status='sent',telegram_message_id=?,sent_at=datetime('now'),updated_at=datetime('now'),last_error=NULL
   WHERE offer_id=? AND status='pending'`).bind(messageId,offerId).run();
  if(!result.meta?.changes)return json({error:"delivery_not_pending"},409);
  await env.DB.prepare(`INSERT INTO publication_events(offer_id,channel,action,external_reference,payload_json)
   VALUES(?,'telegram','publish',?, '{}')`).bind(offerId,messageId).run();
  return json({offer_id:offerId,status:"sent"});
 }catch{return json({error:"telegram_ack_failed"},500)}
}
