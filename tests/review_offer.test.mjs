import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/review-offer.js";
const url="https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/review-offer";
const req=(body,token="secret")=>new Request(url,{method:"POST",headers:{"content-type":"application/json",...(token?{authorization:"Bearer "+token}:{})},body:JSON.stringify(body)});
test("review endpoint requires authorization",async()=>{
 const r=await onRequestPost({request:req({offer_id:"x",action:"approve"},""),env:{ADMIN_TOKEN:"secret",DB:{}}});
 assert.equal(r.status,401);
});
test("review endpoint requires verified affiliate and product page before standard approval",async()=>{
 const db={prepare(){return{bind(){return{first:async()=>({offer_id:"x",status:"candidate",product_url:"https://www.amazon.com.br/dp/B000000000",affiliate_status:"pending"})}}}}};
 const r=await onRequestPost({request:req({offer_id:"x",action:"approve"}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,409);assert.equal((await r.json()).error,"affiliate_link_not_verified");
});
test("manual approval accepts an offer with less than R$20 savings",async()=>{
 const row={offer_id:"x",status:"pending_affiliate",product_url:"https://www.mercadolivre.com.br/p/MLB123",affiliate_status:"pending",
  affiliate_owner_confirmed:1,affiliate_url:"https://meli.la/abc",marketplace:"mercado-livre"};
 let updateArgs;
 const db={prepare(query){return{bind(...args){return{
  first:async()=>row,
  run:async()=>{updateArgs=args;return{meta:{changes:1}}}
 }}}}};
 const r=await onRequestPost({request:req({offer_id:"x",action:"approve_manual"}),env:{ADMIN_TOKEN:"secret",DB:db}});
 const payload=await r.json();
 assert.equal(r.status,200);assert.equal(payload.status,"approved");assert.equal(payload.approved,true);
 assert.deepEqual(updateArgs,["approved","x"]);
});
