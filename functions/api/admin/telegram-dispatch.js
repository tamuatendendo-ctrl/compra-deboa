import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";

const json=(data,status=200)=>new Response(JSON.stringify(data),{
  status,
  headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}
});

export async function onRequestPost({request,env}){
  if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
  if(!adminTokenAuthorized(request,env))return json({error:"unauthorized"},401);
  if(!env.DB)return json({error:"database_unavailable"},503);
  if(!env.GARIMPEIRO_GITHUB_TOKEN)return json({
    triggered:false,reason:"github_token_not_configured"
  },503);

  try{
    const pending=await env.DB.prepare(`SELECT COUNT(*) AS count
      FROM telegram_deliveries d
      JOIN offers o ON o.offer_id=d.offer_id
      WHERE d.status='pending' AND o.status='published'
        AND datetime(o.expires_at)>datetime('now')`).first();
    if(!Number(pending?.count||0))return json({
      triggered:false,reason:"no_pending_deliveries",pending:0
    });

    const response=await fetch(
      "https://api.github.com/repos/tamuatendendo-ctrl/compra-deboa/actions/workflows/garimpeiro-telegram.yml/dispatches",
      {
        method:"POST",
        headers:{
          "Accept":"application/vnd.github+json",
          "Authorization":"Bearer "+env.GARIMPEIRO_GITHUB_TOKEN,
          "X-GitHub-Api-Version":"2022-11-28",
          "Content-Type":"application/json"
        },
        body:JSON.stringify({ref:"main"})
      }
    );
    if(!response.ok){
      const detail=(await response.text()).slice(0,300);
      return json({
        triggered:false,
        reason:"github_dispatch_http_"+response.status,
        detail,
        pending:Number(pending.count)
      },502);
    }
    return json({triggered:true,pending:Number(pending.count)});
  }catch(error){
    return json({
      triggered:false,
      reason:"dispatch_request_failed",
      detail:String(error?.message||"unknown_error").slice(0,200)
    },502);
  }
}
