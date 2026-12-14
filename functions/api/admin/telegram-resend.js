import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";

const json=(data,status=200)=>new Response(JSON.stringify(data),{
  status,
  headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}
});

function auth(request,env){return adminTokenAuthorized(request,env)}

export async function onRequestPost({request,env}){
  if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
  if(!auth(request,env))return json({error:"unauthorized"},401);
  if(!env.DB)return json({error:"database_unavailable"},503);

  let body;
  try{body=await request.json()}catch{return json({error:"invalid_json"},400)}
  const offerId=String(body.offer_id||"");
  if(!offerId||offerId.length>400)return json({error:"invalid_offer_id"},400);

  try{
    const offer=await env.DB.prepare(
      "SELECT offer_id,status FROM offers WHERE offer_id=?"
    ).bind(offerId).first();
    if(!offer)return json({error:"offer_not_found"},404);
    if(offer.status!=="published")return json({error:"offer_not_published"},409);

    const delivery=await env.DB.prepare(
      "SELECT status,attempts FROM telegram_deliveries WHERE offer_id=?"
    ).bind(offerId).first();
    if(!delivery)return json({error:"telegram_delivery_not_found"},404);
    if(!["pending","sent"].includes(delivery.status)){
      return json({error:"telegram_delivery_status_invalid",status:delivery.status},409);
    }

    // Reenvio é idempotente: se já estiver pendente, mantém a fila e apenas
    // tenta disparar novamente o workflow. Se estiver enviado, reabre a entrega.
    if(delivery.status==="sent"){
      const updated=await env.DB.prepare(`
        UPDATE telegram_deliveries
        SET status='pending',attempts=0,telegram_message_id=NULL,sent_at=NULL,last_error=NULL,updated_at=datetime('now')
        WHERE offer_id=? AND status='sent'
      `).bind(offerId).run();
      if(!updated.meta?.changes)return json({error:"telegram_resend_conflict"},409);
    }else{
      const updated=await env.DB.prepare(`
        UPDATE telegram_deliveries
        SET attempts=0,last_error=NULL,updated_at=datetime('now')
        WHERE offer_id=? AND status='pending'
      `).bind(offerId).run();
      if(!updated.meta?.changes)return json({error:"telegram_resend_conflict"},409);
    }

    if(!env.GARIMPEIRO_GITHUB_TOKEN){
      return json({error:"telegram_queued_dispatch_not_configured",telegram_queued:true,telegram_triggered:false,site_unchanged:true},503);
    }
    let response;
    try{
      response=await fetch(
        "https://api.github.com/repos/tamuatendendo-ctrl/compra-deboa/actions/workflows/garimpeiro-telegram.yml/dispatches",
        {
          method:"POST",
          headers:{
            "Accept":"application/vnd.github+json",
            "Authorization":"Bearer "+env.GARIMPEIRO_GITHUB_TOKEN,
            "X-GitHub-Api-Version":"2022-11-28",
            "User-Agent":"CompraDeBoa-Garimpeiro/1.0",
            "Content-Type":"application/json"
          },
          body:JSON.stringify({ref:"main",inputs:{offer_id:offerId}})
        }
      );
    }catch(error){
      return json({error:"telegram_queued_dispatch_network_error",detail:String(error?.message||"github_dispatch_failed").slice(0,160),telegram_queued:true,telegram_triggered:false,site_unchanged:true},502);
    }
    if(!response.ok){
      const responseBody=(await response.text().catch(()=>"")).slice(0,400);
      return json({
        error:"telegram_queued_dispatch_rejected",
        github_status:response.status,
        detail:responseBody,
        telegram_queued:true,
        telegram_triggered:false,
        site_unchanged:true
      },502);
    }
    return json({
      offer_id:offerId,
      telegram_status:"pending",
      telegram_queued:true,
      telegram_triggered:true,
      telegram_trigger_reason:null,
      dispatch_scope:"single_offer",
      site_unchanged:true
    });
  }catch(error){
    return json({error:"telegram_resend_failed",detail:String(error?.message||"database_error").slice(0,200)},500);
  }
}
