import test from "node:test";
import assert from "node:assert/strict";
import { onRequestGet } from "../functions/api/admin/telegram-queue.js";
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
