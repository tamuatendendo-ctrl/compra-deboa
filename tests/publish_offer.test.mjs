import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/publish-offer.js";
const url="https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/publish-offer";
const req=(body,token="secret")=>new Request(url,{method:"POST",headers:{"content-type":"application/json",...(token?{authorization:"Bearer "+token}:{})},body:JSON.stringify(body)});
test("publish endpoint rejects production host",async()=>{
 const r=await onRequestPost({request:new Request("https://compradeboa.com/api/admin/publish-offer",{method:"POST"}),env:{ADMIN_TOKEN:"secret",DB:{}}});
 assert.equal(r.status,403);
});
test("publish endpoint requires a verified affiliate and approved offer",async()=>{
 const db={prepare(){return{bind(){return{first:async()=>({offer_id:"x",status:"candidate",current_price:80,reference_price:100,title:"Produto",product_url:"https://www.amazon.com.br/dp/B000000000",affiliate_url:"https://amzn.to/abc",affiliate_status:"verified"})}}}}};
 const r=await onRequestPost({request:req({offer_id:"x",expiration_hours:48}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,409);assert.equal((await r.json()).error,"offer_not_approved");
});

test("publish endpoint blocks an approved offer without a product image",async()=>{
 const row={offer_id:"x",status:"approved",current_price:80,reference_price:100,title:"Produto",
  product_url:"https://www.amazon.com.br/dp/B000000000",image_url:null,
  affiliate_url:"https://amzn.to/abc",affiliate_status:"verified"};
 let batchCalled=false;
 const db={prepare(){return{bind(){return{first:async()=>row}}}},batch:async()=>{batchCalled=true}};
 const r=await onRequestPost({request:req({offer_id:"x",expiration_hours:48}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,409);assert.equal((await r.json()).error,"product_image_missing");assert.equal(batchCalled,false);
});
test("publish endpoint blocks a non-HTTPS product image",async()=>{
 const row={offer_id:"x",status:"approved",current_price:80,reference_price:100,title:"Produto",
  product_url:"https://www.amazon.com.br/dp/B000000000",image_url:"http://images.example/product.jpg",
  affiliate_url:"https://amzn.to/abc",affiliate_status:"verified"};
 let batchCalled=false;
 const db={prepare(){return{bind(){return{first:async()=>row}}}},batch:async()=>{batchCalled=true}};
 const r=await onRequestPost({request:req({offer_id:"x",expiration_hours:48}),env:{ADMIN_TOKEN:"secret",DB:db}});
 assert.equal(r.status,409);assert.equal((await r.json()).error,"product_image_invalid");assert.equal(batchCalled,false);
});
