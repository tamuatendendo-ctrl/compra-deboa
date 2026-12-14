import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});

function auth(r,e){return adminTokenAuthorized(r,e)}
export async function onRequestGet({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 const params=new URL(request.url).searchParams;
 const limit=Math.min(50,Math.max(1,Number(params.get("limit")||20)));
 const offerId=params.get("offer_id")||"";
 if(offerId.length>400)return json({error:"invalid_offer_id"},400);
 if(!Number.isInteger(limit))return json({error:"invalid_limit"},400);
 try{
  const {results=[]}=await env.DB.prepare(`SELECT d.offer_id,d.attempts,p.title,p.marketplace,p.image_url,p.product_url,
    o.current_price,o.reference_price,o.discount_percent,o.expires_at,
    (SELECT al.affiliate_url FROM affiliate_links al
      WHERE al.product_key=p.product_key AND al.affiliate_url IS NOT NULL
        AND (al.verification_status='verified' OR (al.verification_status='pending' AND al.affiliate_owner_confirmed=1))
      ORDER BY CASE WHEN al.verification_status='verified' THEN 1 ELSE 0 END DESC,
        al.updated_at DESC, al.id DESC LIMIT 1) AS affiliate_url
   FROM telegram_deliveries d JOIN offers o ON o.offer_id=d.offer_id
   JOIN products p ON p.product_key=o.product_key
   WHERE d.status='pending' AND d.attempts<5 AND o.status='published'
     AND (?='' OR d.offer_id=?)
     AND EXISTS (SELECT 1 FROM affiliate_links al WHERE al.product_key=p.product_key
       AND al.affiliate_url IS NOT NULL
       AND (al.verification_status='verified' OR (al.verification_status='pending' AND al.affiliate_owner_confirmed=1)))
   ORDER BY d.created_at,d.offer_id LIMIT ?`).bind(offerId,offerId,limit).all();
  let diagnostic=null;
  if(offerId && results.length===0){
   diagnostic=await env.DB.prepare(`SELECT
     o.offer_id,o.status AS offer_status,o.expires_at,
     d.status AS delivery_status,d.attempts,
     p.product_key,
     EXISTS(SELECT 1 FROM affiliate_links al WHERE al.product_key=p.product_key
       AND al.affiliate_url IS NOT NULL
       AND (al.verification_status='verified' OR (al.verification_status='pending' AND al.affiliate_owner_confirmed=1))) AS affiliate_link_available
    FROM offers o
    LEFT JOIN telegram_deliveries d ON d.offer_id=o.offer_id
    LEFT JOIN products p ON p.product_key=o.product_key
    WHERE o.offer_id=?`).bind(offerId).first();
  }
  return json({deliveries:results,count:results.length,...(diagnostic?{diagnostic}: {})});
 }catch{return json({error:"telegram_queue_failed"},500)}
}
export async function onRequestPost({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
 if(!auth(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 const offerId=String(b.offer_id||"");const messageId=String(b.telegram_message_id||"");
 const error=String(b.error||"").trim().slice(0,1000);
 if(!offerId||offerId.length>400)return json({error:"invalid_request"},400);
 if(messageId){
  if(messageId.length>80)return json({error:"invalid_request"},400);
  try{
   const results=await env.DB.batch([
    env.DB.prepare(`UPDATE telegram_deliveries SET status='sent',telegram_message_id=?,sent_at=datetime('now'),updated_at=datetime('now'),last_error=NULL
     WHERE offer_id=? AND status='pending'`).bind(messageId,offerId),
    env.DB.prepare(`INSERT INTO publication_events(offer_id,channel,action,external_reference,payload_json)
     SELECT ?,'telegram','publish',?, '{}'
     WHERE EXISTS (SELECT 1 FROM telegram_deliveries WHERE offer_id=? AND status='sent' AND telegram_message_id=?)`).bind(offerId,messageId,offerId,messageId)
   ]);
   if(!results[0]?.meta?.changes)return json({error:"delivery_not_pending"},409);
   return json({offer_id:offerId,status:"sent"});
  }catch{return json({error:"telegram_ack_failed"},500)}
 }
 if(!error)return json({error:"invalid_request"},400);
 try{
  const result=await env.DB.prepare(`UPDATE telegram_deliveries
   SET attempts=attempts+1,last_error=?,updated_at=datetime('now')
   WHERE offer_id=? AND status='pending'`).bind(error,offerId).run();
  if(!result.meta?.changes)return json({error:"delivery_not_pending"},409);
  const delivery=await env.DB.prepare("SELECT attempts FROM telegram_deliveries WHERE offer_id=?").bind(offerId).first();
  return json({offer_id:offerId,status:"pending",attempts:delivery?.attempts??null,automatic_retry_blocked:(delivery?.attempts??0)>=5});
 }catch{return json({error:"telegram_failure_record_failed"},500)}
}
