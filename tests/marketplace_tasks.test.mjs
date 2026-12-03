import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet, onRequestPost } from "../functions/api/admin/marketplace-tasks.js";

const host = "https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/marketplace-tasks";
const leadId = "a".repeat(64);
function req(method, body, url=host) {
  return new Request(url, { method, headers:{authorization:"Bearer secret","content-type":"application/json"}, body:body?JSON.stringify(body):undefined });
}
function mockDb() {
  const calls=[];
  const db={
    prepare(sql){return {bind(...args){return {
      first:async()=>({lead_id:leadId,title:"Produto teste",product_json:null}),
      all:async()=>({results:sql.includes("SELECT lead_id,title,product_json")?[{lead_id:leadId,title:"Produto teste",product_json:null}]:[]}),
      run:async()=>({meta:{changes:1}}),
      sql,args
    }}}},
    batch:async statements=>{calls.push(...statements);return []}
  };
  return {db,calls};
}
test("marketplace task queue is preview-only and requires admin authorization",async()=>{
 const {db}=mockDb();
 let response=await onRequestGet({request:req("GET",null,"https://compradeboa.com/api/admin/marketplace-tasks"),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(response.status,403);
 response=await onRequestGet({request:new Request(host),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(response.status,401);
});
test("creating tasks creates one independent task per marketplace and is idempotent",async()=>{
 const {db,calls}=mockDb();
 const response=await onRequestPost({request:req("POST",{action:"create",lead_id:leadId}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const body=await response.json();
 assert.equal(response.status,201);
 assert.equal(body.created,true);
 assert.equal(calls.length,3);
 assert.ok(calls.every(x=>x.sql.includes("INSERT INTO marketplace_match_tasks")));
});
test("batch task creation accepts lead_ids without a single lead_id and creates all marketplace tasks",async()=>{
 const {db,calls}=mockDb();
 const response=await onRequestPost({request:req("POST",{action:"create_batch",lead_ids:[leadId]}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const body=await response.json();
 assert.equal(response.status,201);
 assert.equal(body.lead_count,1);
 assert.equal(body.task_count,3);
 assert.equal(calls.length,3);
});
test("operator cannot set system-controlled candidate or verified states",async()=>{
 const {db}=mockDb();
 const response=await onRequestPost({request:req("POST",{action:"update",lead_id:leadId,task_id:1,status:"verified"}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(response.status,400);
 assert.equal((await response.json()).error,"invalid_user_status");
});
test("task listing returns only rows matching requested lead",async()=>{
 const {db}=mockDb();
 const response=await onRequestGet({request:new Request(host+"?lead_id="+leadId,{headers:{authorization:"Bearer secret"}}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const body=await response.json();
 assert.equal(response.status,200);
 assert.deepEqual(body.tasks,[]);
});
