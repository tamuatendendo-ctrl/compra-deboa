import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
const json=(data,status=200)=>new Response(JSON.stringify(data),{status,headers:{"content-type":"application/json; charset=utf-8","cache-control":"no-store"}});
function previewOnly(request, env) {
  try {
    const hostname = new URL(request.url).hostname.toLowerCase();
    const isPreview = hostname.endsWith(".compra-deboa.pages.dev") && hostname !== "compra-deboa.pages.dev";
    const isProduction = hostname === "compradeboa.com" && env?.GARIMPEIRO_PRODUCTION_ENABLED === "true";
    return isPreview || isProduction;
  } catch { return false; }
}
function authorized(request,env){return adminTokenAuthorized(request,env)}
const MARKETPLACES=["amazon","shopee","mercado-livre"];
const USER_STATUSES=["searching","no_match","rejected"];
export async function onRequestGet({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
 if(!authorized(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 const p=new URL(request.url).searchParams,leadId=p.get("lead_id")||"",status=p.get("status")||"",raw=p.get("limit")||"100",limit=Number(raw);
 if(leadId&&!/^[a-f0-9]{64}$/.test(leadId))return json({error:"invalid_lead_id"},400);
 if(status&&!["pending","searching","no_match","candidate_registered","verified","rejected"].includes(status))return json({error:"invalid_status"},400);
 if(!/^\d+$/.test(raw)||!Number.isInteger(limit)||limit<1||limit>200)return json({error:"invalid_limit"},400);
 try{
  const result=await env.DB.prepare(`SELECT t.id,t.lead_id,t.marketplace,t.status,t.search_query,t.candidate_product_key,t.notes,t.created_at,t.updated_at,l.title AS lead_title,l.detected_price
   FROM marketplace_match_tasks t JOIN discovery_leads l ON l.lead_id=t.lead_id
   WHERE (?='' OR t.lead_id=?) AND (?='' OR t.status=?)
   ORDER BY t.updated_at DESC,t.id DESC LIMIT ?`).bind(leadId,leadId,status,status,limit).all();
  return json({tasks:result.results||[],count:(result.results||[]).length});
 }catch{return json({error:"marketplace_tasks_query_failed"},500)}
}
export async function onRequestPost({request,env}){
 if(!adminHostAllowed(request,env))return json({error:"preview_only"},403);
 if(!authorized(request,env))return json({error:"unauthorized"},401);
 if(!env.DB)return json({error:"database_unavailable"},503);
 let b;try{b=await request.json()}catch{return json({error:"invalid_json"},400)}
 const action=String(b?.action||"");
 const leadId=String(b?.lead_id||"");
 if(action!=="create_batch"&&!/^[a-f0-9]{64}$/.test(leadId))return json({error:"invalid_lead_id"},400);
 try{
  if(b.action==="create_batch"){
   const rawIds=b.lead_ids;
   if(!Array.isArray(rawIds)||rawIds.length<1||rawIds.length>30||rawIds.some(id=>typeof id!=="string"||!/^[a-f0-9]{64}$/.test(id)))return json({error:"invalid_lead_ids",max_batch:30},400);
   const leadIds=[...new Set(rawIds)];
   if(leadIds.length!==rawIds.length)return json({error:"duplicate_lead_ids"},400);
   const placeholders=leadIds.map(()=>"?").join(",");
   const found=await env.DB.prepare("SELECT lead_id,title,product_json FROM discovery_leads WHERE lead_id IN ("+placeholders+")").bind(...leadIds).all();
   const leads=found.results||[];
   if(leads.length!==leadIds.length)return json({error:"one_or_more_leads_not_found",found:leads.length,requested:leadIds.length},404);
   const statements=[];
   for(const lead of leads){
    let product={};try{product=lead.product_json?JSON.parse(lead.product_json):{}}catch{}
    const query=String(product.title||lead.title||"").trim().slice(0,300);
    if(!query)continue;
    for(const marketplace of MARKETPLACES){
     statements.push(env.DB.prepare(`INSERT INTO marketplace_match_tasks(lead_id,marketplace,search_query)
      VALUES(?,?,?) ON CONFLICT(lead_id,marketplace) DO UPDATE SET search_query=excluded.search_query,updated_at=datetime('now')`).bind(lead.lead_id,marketplace,query));
    }
   }
   if(statements.length)await env.DB.batch(statements);
   return json({created:true,lead_count:leads.length,task_count:statements.length,marketplaces:MARKETPLACES},201);
  }
  if(b.action==="create"){
   const lead=await env.DB.prepare("SELECT lead_id,title,product_json FROM discovery_leads WHERE lead_id=?").bind(leadId).first();
   if(!lead)return json({error:"lead_not_found"},404);
   let product={};try{product=lead.product_json?JSON.parse(lead.product_json):{}}catch{}
   const query=String(product.title||lead.title).trim().slice(0,300);
   await env.DB.batch(MARKETPLACES.map(m=>env.DB.prepare(`INSERT INTO marketplace_match_tasks(lead_id,marketplace,search_query)
    VALUES(?,?,?) ON CONFLICT(lead_id,marketplace) DO UPDATE SET search_query=excluded.search_query,updated_at=datetime('now')`).bind(leadId,m,query)));
   const result=await env.DB.prepare("SELECT id,lead_id,marketplace,status,search_query,candidate_product_key,notes,created_at,updated_at FROM marketplace_match_tasks WHERE lead_id=? ORDER BY marketplace").bind(leadId).all();
   return json({created:true,tasks:result.results||[]},201);
  }
  if(b.action==="update"){
   const taskId=Number(b.task_id),status=String(b.status||""),notes=String(b.notes||"").trim();
   if(!Number.isSafeInteger(taskId)||taskId<1)return json({error:"invalid_task_id"},400);
   if(!USER_STATUSES.includes(status))return json({error:"invalid_user_status"},400);
   if(notes.length>1000)return json({error:"notes_too_long"},400);
   const result=await env.DB.prepare("UPDATE marketplace_match_tasks SET status=?,notes=?,updated_at=datetime('now') WHERE id=? AND lead_id=? AND status IN ('pending','searching','no_match','rejected')").bind(status,notes||null,taskId,leadId).run();
   if(!result.meta?.changes)return json({error:"task_not_found_or_locked"},404);
   return json({updated:true,task_id:taskId,status});
  }
  return json({error:"invalid_action"},400);
 }catch{return json({error:"marketplace_tasks_write_failed"},500)}
}
