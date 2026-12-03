import test from "node:test";
import assert from "node:assert/strict";
import { adminHostAllowed } from "../functions/api/admin/_access.js";

test("Cloudflare Pages preview is enabled without production flag",()=>{
  const request=new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/offers");
  assert.equal(adminHostAllowed(request,{}),true);
});

test("production admin access is disabled by default",()=>{
  const request=new Request("https://compradeboa.com/api/admin/offers");
  assert.equal(adminHostAllowed(request,{}),false);
});

test("production admin access requires explicit environment opt-in",()=>{
  const request=new Request("https://compradeboa.com/api/admin/offers");
  assert.equal(adminHostAllowed(request,{GARIMPEIRO_PRODUCTION_ENABLED:"true"}),true);
  assert.equal(adminHostAllowed(request,{GARIMPEIRO_PRODUCTION_ENABLED:"false"}),false);
});
