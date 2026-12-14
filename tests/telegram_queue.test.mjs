import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet, onRequestPost } from "../functions/api/admin/telegram-queue.js";
const url="https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/telegram-queue";
test("telegram queue requires authorization",async()=>{
 const r=await onRequestGet({request:new Request(url),env:{ADMIN_TOKEN:"secret",DB:{}}});
 assert.equal(r.status,401);
});
test("telegram queue returns only pending deliveries",async()=>{
 let sql="";
 const db={prepare(q){sql=q;return{bind(){return{all:async()=>({results:[{offer_id:"x",title:"Produto"}]})}}}}};
 const r=await onRequestGet({request:new Request(url,{headers:{authorization:"Bearer secret"}}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const data=await r.json();
 assert.equal(r.status,200);assert.equal(data.count,1);assert.match(sql,/d.status='pending'/);assert.match(sql,/o.status='published'/);
});

test("telegram queue excludes deliveries after five failed attempts",async()=>{
 let sql="";
 const db={prepare(q){sql=q;return{bind(){return{all:async()=>({results:[]})}}}}};
 const r=await onRequestGet({request:new Request(url,{headers:{authorization:"Bearer secret"}}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,200);assert.match(sql,/d\.attempts<5/);
});
test("telegram queue records an individual failure and increments attempts",async()=>{
 const statements=[];
 const db={prepare(q){statements.push(q);return{bind(...args){return{
  run:async()=>({meta:{changes:1}}),
  first:async()=>({attempts:5}),
  args
 }}}}};
 const r=await onRequestPost({request:new Request(url,{method:"POST",headers:{authorization:"Bearer secret","content-type":"application/json"},body:JSON.stringify({offer_id:"offer-1",error:"photo rejected"})}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const data=await r.json();
 assert.equal(r.status,200);assert.equal(data.attempts,5);assert.equal(data.automatic_retry_blocked,true);
 assert.match(statements[0],/attempts=attempts\+1/);assert.match(statements[0],/last_error=\?/);
});


test("telegram ACK updates delivery and event atomically",async()=>{
 const statements=[];
 const db={batch:async(items)=>[{meta:{changes:1}},{meta:{changes:1}}],prepare(q){statements.push(q);return{bind(...args){return{args}}}}};
 const r=await onRequestPost({request:new Request(url,{method:"POST",headers:{authorization:"Bearer secret","content-type":"application/json"},body:JSON.stringify({offer_id:"offer-1",telegram_message_id:"123"})}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const data=await r.json();
 assert.equal(r.status,200);assert.equal(data.status,"sent");
 assert.equal(statements.length,2);
 assert.match(statements[0],/status='sent'/);
 assert.match(statements[1],/INSERT INTO publication_events/);
});


test("telegram queue does not block published offers by expiration date",async()=>{
 let sql="";
 const db={prepare(q){sql=q;return{bind(){return{all:async()=>({results:[]})}}}}};
 const r=await onRequestGet({request:new Request(url,{headers:{authorization:"Bearer secret"}}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,200);
 assert.doesNotMatch(sql,/expires_at.*datetime|datetime\(o\.expires_at\)/);
 assert.match(sql,/o\.status='published'/);
});
