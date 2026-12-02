import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/verify-affiliate.js";

function makeRequest(token = "secret") {
  return new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/verify-affiliate", {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
    body: JSON.stringify({ link_id: 7 }),
  });
}

function makeDb(row) {
  const updates = [];
  const db = {
    prepare(sql) {
      return {
        bind(...values) {
          return {
            first: async () => row,
            run: async () => { updates.push({ sql, values }); return { meta: { changes: 1 } }; },
          };
        },
      };
    },
  };
  return { db, updates };
}

test("affiliate verifier requires admin authorization", async () => {
  const response = await onRequestPost({ request: makeRequest("wrong"), env: { ADMIN_TOKEN: "secret", DB: {} } });
  assert.equal(response.status, 401);
});

test("affiliate verifier refuses unapproved redirect hosts without making a request", async () => {
  const { db } = makeDb({
    id: 7, product_key: "shopee:987654321", marketplace: "shopee", external_id: "987654321",
    affiliate_url: "https://evil.example/short", verification_status: "pending", affiliate_owner_confirmed: 1,
  });
  const originalFetch = globalThis.fetch;
  let called = false;
  globalThis.fetch = async () => { called = true; throw new Error("must not fetch"); };
  try {
    const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
    const payload = await response.json();
    assert.equal(response.status, 200);
    assert.equal(payload.status, "pending");
    assert.equal(payload.reason, "affiliate_host_not_allowlisted");
    assert.equal(called, false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("affiliate verifier marks exact destination product as verified", async () => {
  const { db, updates } = makeDb({
    id: 7, marketplace: "shopee", external_id: "987654321",
    affiliate_url: "https://s.shopee.com.br/short", verification_status: "pending", affiliate_owner_confirmed: 1,
  });
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls += 1;
    return calls === 1
      ? new Response(null, { status: 302, headers: { location: "https://shopee.com.br/product/12345/987654321" } })
      : new Response(null, { status: 200 });
  };
  try {
    const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
    const payload = await response.json();
    assert.equal(response.status, 200);
    assert.equal(payload.status, "verified");
    assert.equal(payload.product_id, "987654321");
    assert.equal(updates.length, 2);
    assert.match(updates[1].sql, /UPDATE marketplace_match_tasks SET status=/);
    assert.match(updates[0].sql, /verification_status IN \('pending', 'verified'\)/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("affiliate verifier invalidates a destination that belongs to another product", async () => {
  const { db, updates } = makeDb({
    id: 7, marketplace: "shopee", external_id: "987654321",
    affiliate_url: "https://s.shopee.com.br/short", verification_status: "verified", affiliate_owner_confirmed: 1,
  });
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls += 1;
    return calls === 1
      ? new Response(null, { status: 302, headers: { location: "https://shopee.com.br/product/12345/111111111" } })
      : new Response(null, { status: 200 });
  };
  try {
    const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
    const payload = await response.json();
    assert.equal(response.status, 200);
    assert.equal(payload.status, "invalid");
    assert.equal(payload.actual_id, "111111111");
    assert.equal(updates.length, 1);
    assert.match(updates[0].sql, /SET verification_status='invalid'/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
