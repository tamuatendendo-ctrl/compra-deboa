import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/publish-offer.js";

test("approved offer publication has no automatic expiry and writes site and Telegram outbox events", async () => {
  const statements=[];
  const row={offer_id:"offer-1",status:"approved",current_price:99,reference_price:100,title:"Produto teste",
    product_url:"https://www.amazon.com.br/dp/B000000001",image_url:"https://images.example/product.jpg",
    affiliate_url:"https://amzn.to/abc",affiliate_status:"verified"};
  const db={
    prepare(query){
      return {
        bind(...args){return {
          query,
          args,
          first:async()=>{
            if(query.includes("SELECT o.offer_id")) return row;
            if(query.includes("SELECT status,expires_at")) return {status:"published",expires_at:null};
            return null;
          },
          run:async()=>({meta:{changes:1}}),
        };},
      };
    },
    batch:async(items)=>{statements.push(...items);return [];}
  };
  const request=new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/publish-offer",{
    method:"POST",headers:{"content-type":"application/json",authorization:"Bearer secret"},
    body:JSON.stringify({offer_id:"offer-1"})
  });
  const response=await onRequestPost({request,env:{ADMIN_TOKEN:"secret",DB:db}});
  const payload=await response.json();
  assert.equal(response.status,200);
  assert.equal(payload.status,"published");
  assert.equal(payload.telegram_queued,true);
  assert.equal(payload.expires_at,null);
  assert.equal(statements[0].args[0],null);
  assert.equal(statements.length,3);
  assert.match(statements[1].query, /SELECT offer_id,'site','publish',\?/);
  assert.doesNotMatch(statements[1].query, /SELECT offer_id,'site','publish',product_url/);
  assert.equal(statements[1].args[0], row.product_url);
});

test("publication expiration is limited to seven days", async () => {
  const request=new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/publish-offer",{
    method:"POST",headers:{"content-type":"application/json",authorization:"Bearer secret"},
    body:JSON.stringify({offer_id:"offer-1",expiration_hours:720})
  });
  const response=await onRequestPost({request,env:{ADMIN_TOKEN:"secret",DB:{}}});
  assert.equal(response.status,400);
});


test("standard publication immediately dispatches the Telegram workflow", async () => {
  const originalFetch = globalThis.fetch;
  let dispatchRequest;
  globalThis.fetch = async (url, options) => {
    dispatchRequest = {url, options};
    return new Response(null, {status:204});
  };
  try {
    const row={offer_id:"offer-telegram",status:"approved",current_price:80,reference_price:100,title:"Produto teste",
      product_url:"https://www.amazon.com.br/dp/B000000001",image_url:"https://images.example/product.jpg",
      affiliate_url:"https://amzn.to/abc",affiliate_status:"verified"};
    const db={
      prepare(query){
        return {bind(...args){return {
          query,args,
          first:async()=>{
            if(query.includes("SELECT o.offer_id")) return row;
            if(query.includes("SELECT status,expires_at")) return {status:"published",expires_at:null};
            return null;
          },
          run:async()=>({meta:{changes:1}})
        };}};
      },
      batch:async()=>[]
    };
    const request=new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/publish-offer",{
      method:"POST",headers:{"content-type":"application/json",authorization:"Bearer secret"},
      body:JSON.stringify({offer_id:"offer-telegram"})
    });
    const response=await onRequestPost({request,env:{ADMIN_TOKEN:"secret",GARIMPEIRO_GITHUB_TOKEN:"github-token",DB:db}});
    const payload=await response.json();
    assert.equal(response.status,200);
    assert.equal(payload.telegram_queued,true);
    assert.equal(payload.telegram_triggered,true);
    assert.equal(payload.telegram_trigger_reason,null);
    assert.equal(dispatchRequest.url,"https://api.github.com/repos/tamuatendendo-ctrl/compra-deboa/actions/workflows/garimpeiro-telegram.yml/dispatches");
    assert.equal(dispatchRequest.options.headers["User-Agent"],"CompraDeBoa-Garimpeiro/1.0");
    assert.deepEqual(JSON.parse(dispatchRequest.options.body),{ref:"main"});
  } finally {
    globalThis.fetch = originalFetch;
  }
});
