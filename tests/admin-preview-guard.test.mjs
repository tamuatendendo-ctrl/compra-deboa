import test from "node:test";
import assert from "node:assert/strict";
import { onRequest as adminMiddleware } from "../functions/_middleware.js";
import { onRequestGet as getAffiliateLinks } from "../functions/api/admin/affiliate-links.js";
import { onRequestPost as verifyAffiliate } from "../functions/api/admin/verify-affiliate.js";
import { onRequestPost as ingestObservations } from "../functions/api/admin/ingest-observations.js";
import { onRequestGet as getAdminOffers } from "../functions/api/admin/offers.js";
import { onRequestPost as evaluateOffers } from "../functions/api/admin/evaluate-offers.js";
import { onRequestPost as expireOffers } from "../functions/api/admin/expire-offers.js";
import { onRequestGet as getPriceHistory } from "../functions/api/admin/price-history.js";
import { onRequestPost as ingestLeads } from "../functions/api/admin/ingest-leads.js";
import { onRequestGet as getLeads } from "../functions/api/admin/leads.js";
import { onRequestPost as reviewLead } from "../functions/api/admin/review-lead.js";
import { onRequestGet as sourcePerformance } from "../functions/api/admin/source-performance.js";
import { onRequestPost as sessionLogin } from "../functions/api/admin/session/login.js";
import { onRequestPost as sessionLogout } from "../functions/api/admin/session/logout.js";
import { onRequestGet as sessionStatus } from "../functions/api/admin/session/status.js";

const handlers = [
  ["affiliate links", getAffiliateLinks],
  ["verify affiliate", verifyAffiliate],
  ["ingest observations", ingestObservations],
  ["admin offers", getAdminOffers],
  ["evaluate offers", evaluateOffers],
  ["expire offers", expireOffers],
  ["price history", getPriceHistory],
  ["ingest leads", ingestLeads],
  ["discovery leads", getLeads],
  ["review lead", reviewLead],
  ["source performance", sourcePerformance],
];

for (const [name, handler] of handlers) {
  test(name + " rejects production host before touching the database", async () => {
    const request = new Request("https://compradeboa.com/api/admin/test", {
      method: [getAffiliateLinks, getAdminOffers, getPriceHistory, getLeads, sourcePerformance].includes(handler) ? "GET" : "POST",
      headers: {"content-type":"application/json"},
      body: [getAffiliateLinks, getAdminOffers, getPriceHistory, getLeads, sourcePerformance].includes(handler) ? undefined : "{}",
    });
    const response = await handler({request, env:{ADMIN_TOKEN:"test-token"}});
    assert.equal(response.status, 403);
    assert.deepEqual(await response.json(), {error:"preview_only"});
  });
}

test("Preview host passes environment guard and reaches authentication", async () => {
  const request = new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers");
  const response = await getAdminOffers({request, env:{ADMIN_TOKEN:"test-token"}});
  assert.equal(response.status, 401);
  assert.deepEqual(await response.json(), {error:"unauthorized"});
});

test("price history validates query parameters before querying D1", async () => {
  const request = new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/price-history?product_key=x&days=400", {
    headers: {authorization:"Bearer test-token"},
  });
  const response = await getPriceHistory({request, env:{ADMIN_TOKEN:"test-token", DB:{}}});
  assert.equal(response.status, 400);
  assert.deepEqual(await response.json(), {error:"invalid_days"});
});

test("price history returns ordered observations for one active product", async () => {
  let call = 0;
  const env = {
    ADMIN_TOKEN: "test-token",
    DB: {
      prepare(sql) {
        call++;
        return {
          bind(...args) {
            assert.ok(args.length > 0);
            return call === 1
              ? {first: async () => ({product_key:"amazon:B0ABC12345", marketplace:"amazon", external_id:"B0ABC12345", title:"Notebook", rating:4.7})}
              : {all: async () => ({results:[{id:1, final_price:2999, observed_at:"2026-12-01 10:00:00"}]})};
          },
        };
      },
    },
  };
  const request = new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/price-history?product_key=amazon%3AB0ABC12345&days=90", {
    headers: {authorization:"Bearer test-token"},
  });
  assert.equal(new URL(request.url).hostname, "feature-garimpeiro-foundation.compra-deboa.pages.dev");
  assert.equal(new URL(request.url).hostname.endsWith(".compra-deboa.pages.dev"), true);
  const response = await getPriceHistory({request, env});
  assert.equal(response.status, 200);
  const body = await response.json();
  assert.equal(body.product.product_key, "amazon:B0ABC12345");
  assert.equal(body.count, 1);
  assert.equal(body.observations[0].final_price, 2999);
});

const PREVIEW = "https://feature-garimpeiro-foundation.compra-deboa.pages.dev";
const sampleLead = {
  lead_id: "a".repeat(64),
  title: "Oferta notebook gamer por R$ 2.000",
  description: "Por apenas R$ 2.000 com frete grátis",
  url: "https://publisher.example/deal",
  source: "Publisher",
  domain: "publisher.example",
  category: "informatica",
  discovery_score: 80,
  detected_price: 2000,
  published_at: "2026-12-02T10:00:00Z",
  age_hours: 1,
  status: "lead_only",
  signals: ["termo_promocional"],
};

test("lead ingestion rejects non-HTTPS URLs and accepts valid records", async () => {
  const db = {batch: async statements => assert.equal(statements.length, 1), prepare: sql => { assert.ok(sql.includes("description")); return {bind: (...args) => ({sql,args})}; }};
  const invalidRequest = new Request(PREVIEW + "/api/admin/ingest-leads", {
    method:"POST", headers:{authorization:"Bearer test-token","content-type":"application/json"},
    body:JSON.stringify({leads:[{...sampleLead,url:"http://publisher.example/deal"}]}),
  });
  const invalid = await ingestLeads({request:invalidRequest,env:{ADMIN_TOKEN:"test-token",DB:db}});
  assert.equal(invalid.status,400);
  const validRequest = new Request(PREVIEW + "/api/admin/ingest-leads", {
    method:"POST", headers:{authorization:"Bearer test-token","content-type":"application/json"},
    body:JSON.stringify({leads:[sampleLead]}),
  });
  const valid = await ingestLeads({request:validRequest,env:{ADMIN_TOKEN:"test-token",DB:db}});
  assert.equal(valid.status,200);
  assert.equal((await valid.json()).accepted,1);
});

test("discovery lead queue returns parsed review records", async () => {
  const DB = {prepare:sql => ({bind:()=>({all:async()=>({results:[{
    lead_id:"a".repeat(64),title:"Oferta notebook",description:"Oferta por R$ 2.000",url:"https://publisher.example/deal",
    discovery_score:80,review_status:"new",signals_json:'["termo_promocional"]',product_json:null,
  }]})})})};
  const request = new Request(PREVIEW + "/api/admin/leads?review_status=new&min_score=60");
  const response = await getLeads({request,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(response.status,401);
  const authenticated = new Request(PREVIEW + "/api/admin/leads?review_status=new&min_score=60",{headers:{authorization:"Bearer test-token"}});
  const result = await getLeads({request:authenticated,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(result.status,200);
  const body = await result.json();
  assert.equal(body.count,1);
  assert.equal(body.leads[0].description,"Oferta por R$ 2.000");
  assert.deepEqual(body.leads[0].signals,["termo_promocional"]);
});

test("lead review status can be updated without publishing", async () => {
  const DB = {prepare:sql=>({bind:()=>({run:async()=>({meta:{changes:1}})})})};
  const request = new Request(PREVIEW + "/api/admin/review-lead",{
    method:"POST",headers:{authorization:"Bearer test-token","content-type":"application/json"},
    body:JSON.stringify({lead_id:"a".repeat(64),review_status:"reviewed"}),
  });
  const response = await reviewLead({request,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(response.status,200);
  assert.equal((await response.json()).review_status,"reviewed");
});

test("source performance validates date range and aggregates by domain", async () => {
  const DB = {prepare:sql=>({bind:days=>({all:async()=>({results:[{
    domain:"promobit.com.br",leads_total:10,average_score:78.5,
    high_priority_count:7,reviewed_count:3,ignored_count:1,last_seen_at:"2026-12-02 10:00:00",
  }]})})})};
  const badRequest = new Request(PREVIEW + "/api/admin/source-performance?days=500",{headers:{authorization:"Bearer test-token"}});
  const bad = await sourcePerformance({request:badRequest,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(bad.status,400);
  const request = new Request(PREVIEW + "/api/admin/source-performance?days=30",{headers:{authorization:"Bearer test-token"}});
  const response = await sourcePerformance({request,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(response.status,200);
  const body = await response.json();
  assert.equal(body.sources[0].domain,"promobit.com.br");
  assert.equal(body.sources[0].average_score,78.5);
});


test("admin session login only accepts preview and sets secure HttpOnly cookie", async () => {
  const calls=[];
  const DB={prepare(sql){return {run:async()=>{calls.push({sql,args:[]});return {success:true}},bind(...args){calls.push({sql,args});return {run:async()=>({success:true})}}}}};
  const request=new Request(PREVIEW+"/api/admin/session/login",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({token:"test-token"})});
  const response=await sessionLogin({request,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(response.status,200);
  const cookie=response.headers.get("set-cookie");
  assert.match(cookie,/HttpOnly/); assert.match(cookie,/Secure/); assert.match(cookie,/SameSite=Strict/); assert.match(cookie,/Max-Age=604800/);
  assert.equal(calls.length,2);
  const production=new Request("https://compradeboa.com/api/admin/session/login",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({token:"test-token"})});
  assert.equal((await sessionLogin({request:production,env:{ADMIN_TOKEN:"test-token",DB}})).status,403);
});

test("admin session login rejects invalid token without setting cookie", async () => {
  const request=new Request(PREVIEW+"/api/admin/session/login",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({token:"wrong"})});
  const response=await sessionLogin({request,env:{ADMIN_TOKEN:"test-token",DB:{prepare(){throw new Error("must not query")}}}});
  assert.equal(response.status,401);
  assert.equal(response.headers.get("set-cookie"),null);
});

test("admin session status and logout operate on hashed cookie", async () => {
  let selected=null, deleted=null;
  const DB={prepare(sql){return {bind(...args){return {first:async()=>{selected={sql,args};return {session_hash:"hash"}},run:async()=>{deleted={sql,args};return {success:true}}}}}}};
  const cookie="garimpeiro_session="+"a".repeat(64);
  const request=new Request(PREVIEW+"/api/admin/session/status",{headers:{cookie,authorization:"Bearer test-token"}});
  const DB={prepare(sql){assert.match(sql,/SELECT session_hash FROM admin_sessions/);return {bind(value){assert.equal(typeof value,"string");return {first:async()=>({session_hash:value})}}}}};
  const status=await sessionStatus({request,env:{ADMIN_TOKEN:"test-token",DB}});
  assert.equal(status.status,200);
  const logout=await sessionLogout({request:new Request(PREVIEW+"/api/admin/session/logout",{method:"POST",headers:{cookie}}),env:{DB}});
  assert.equal(logout.status,200);
  assert.ok(deleted.sql.includes("DELETE FROM admin_sessions"));
  assert.equal(selected,null);
  assert.match(logout.headers.get("set-cookie"),/Max-Age=0/);
});


test("admin middleware validates hashed session and injects authorization", async () => {
  const token="a".repeat(64);
  const hashBytes=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(token));
  const hash=[...new Uint8Array(hashBytes)].map(v=>v.toString(16).padStart(2,"0")).join("");
  let boundHash=null;
  const DB={prepare(sql){assert.match(sql,/FROM admin_sessions/);return {bind(value){boundHash=value;return {first:async()=>({session_hash:hash})}}}}};
  let forwarded=null;
  const request=new Request(PREVIEW+"/api/admin/leads",{headers:{cookie:"garimpeiro_session="+token}});
  const response=await adminMiddleware({request,env:{DB,ADMIN_TOKEN:"server-secret"},next:async req=>{forwarded=req;return new Response("ok")}});
  assert.equal(response.status,200);
  assert.equal(boundHash,hash);
  assert.equal(forwarded.headers.get("authorization"),"Bearer server-secret");
  assert.equal(forwarded.headers.get("cookie"),"garimpeiro_session="+token);
});

test("admin middleware fails closed for unknown session and skips login endpoint", async () => {
  let queries=0, forwarded=null;
  const DB={prepare(){queries++;return {bind(){return {first:async()=>null}}}}};
  const protectedRequest=new Request(PREVIEW+"/api/admin/leads",{headers:{cookie:"garimpeiro_session=invalid"}});
  await adminMiddleware({request:protectedRequest,env:{DB,ADMIN_TOKEN:"server-secret"},next:async req=>{forwarded=req;return new Response("ok")}});
  assert.equal(queries,1);
  assert.equal(forwarded.headers.get("authorization"),null);
  const loginRequest=new Request(PREVIEW+"/api/admin/session/login",{method:"POST"});
  await adminMiddleware({request:loginRequest,env:{DB,ADMIN_TOKEN:"server-secret"},next:async req=>{forwarded=req;return new Response("ok")}});
  assert.equal(queries,1);
  assert.equal(forwarded.headers.get("authorization"),null);
});
