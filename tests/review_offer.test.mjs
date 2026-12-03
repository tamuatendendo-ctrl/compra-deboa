import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/review-offer.js";
const url="https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/review-offer";
const req=(body,token="secret")=>new Request(url,{method:"POST",headers:{"content-type":"application/json",...(token?{authorization:"Bearer "+token}:{})},body:JSON.stringify(body)});
test("review endpoint requires authorization",async()=>{
 const r=await onRequestPost({request:req({offer_id:"x",action:"approve"},""),env:{ADMIN_TOKEN:"secret",DB:{}}});
 assert.equal(r.status,401);
});
test("review endpoint requires verified affiliate and product page before approval",async()=>{
 const db={prepare(){return{bind(){return{first:async()=>({offer_id:"x",status:"candidate",current_price:80,reference_price:100,product_url:"https://www.amazon.com.br/dp/B000000000",affiliate_status:"pending"})}}}}};
 const r=await onRequestPost({request:req({offer_id:"x",action:"approve"}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,409);assert.equal((await r.json()).error,"affiliate_link_not_verified");
});
test("review endpoint requires at least R$20 savings",async()=>{
 const db={prepare(){return{bind(){return{first:async()=>({offer_id:"x",status:"candidate",current_price:81,reference_price:100,product_url:"https://www.amazon.com.br/dp/B000000000",affiliate_status:"verified"})}}}}};
 const r=await onRequestPost({request:req({offer_id:"x",action:"approve"}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,409);assert.equal((await r.json()).error,"discount_below_minimum");
});
