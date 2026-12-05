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
            first: async () => sql.includes("FROM price_observations") ? { price: 100, original_price: 150, shipping_price: 0, coupon_discount: 0, availability: "in_stock", observed_at: new Date().toISOString() } : row,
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

test("affiliate verifier reports the exact blocked redirect hostname", async () => {
  const { db } = makeDb({
    id: 7, product_key: "amazon:B0ABC12345", marketplace: "amazon", external_id: "B0ABC12345",
    affiliate_url: "https://link.amazon/example", verification_status: "pending", affiliate_owner_confirmed: 1,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(null, {
    status: 302,
    headers: { location: "https://www.amazon-tracking.example/redirect" },
  });
  try {
    const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
    const payload = await response.json();
    assert.equal(payload.status, "pending");
    assert.equal(payload.reason, "redirect_host_not_allowlisted");
    assert.equal(payload.blocked_host, "www.amazon-tracking.example");
    assert.equal(payload.marketplace, "amazon");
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
    assert.equal(updates.length, 3);
    assert.match(updates[1].sql, /UPDATE marketplace_match_tasks SET status=/);
    assert.match(updates[2].sql, /INSERT INTO offers/);
    assert.match(updates[0].sql, /verification_status IN \('pending', 'verified'\)/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("Mercado Livre affiliate social page verifies the exact catalog or listing ID shown in its product card", async () => {
  const { db, updates } = makeDb({
    id: 7, product_key: "mercado-livre:MLB73480457", marketplace: "mercado-livre",
    external_id: "MLB6982689078", catalog_external_id: "MLB73480457",
    affiliate_url: "https://meli.la/1W8ZvLd", verification_status: "pending", affiliate_owner_confirmed: 1,
  });
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls += 1;
    return calls === 1
      ? new Response(null, { status: 302, headers: { location: "https://www.mercadolivre.com.br/social/thiagotfc86?ref=test" } })
      : new Response('<a href="https://www.mercadolivre.com.br/p/MLB73480457?pdp_filters=item_id%3AMLB6982689078">Ir para produto</a>', { status: 200, headers: { "content-type": "text/html" } });
  };
  try {
    const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
    const payload = await response.json();
    assert.equal(payload.status, "verified");
    assert.equal(payload.product_id, "MLB73480457");
    assert.equal(updates.length, 3);
    assert.match(updates[2].sql, /INSERT INTO offers/);
  } finally { globalThis.fetch = originalFetch; }
});

test("Mercado Livre affiliate social page remains pending when the registered product is absent", async () => {
  const { db, updates } = makeDb({
    id: 7, product_key: "mercado-livre:MLB73480457", marketplace: "mercado-livre",
    external_id: "MLB6982689078", catalog_external_id: "MLB73480457",
    affiliate_url: "https://meli.la/1W8ZvLd", verification_status: "pending", affiliate_owner_confirmed: 1,
  });
  const originalFetch = globalThis.fetch;
  let calls = 0;
  globalThis.fetch = async () => {
    calls += 1;
    return calls === 1
      ? new Response(null, { status: 302, headers: { location: "https://www.mercadolivre.com.br/social/thiagotfc86?ref=test" } })
      : new Response('<a href="https://www.mercadolivre.com.br/p/MLB11111111">Outro produto</a>', { status: 200 });
  };
  try {
    const response = await onRequestPost({ request: makeRequest(), env: { ADMIN_TOKEN: "secret", DB: db } });
    const payload = await response.json();
    assert.equal(payload.status, "pending");
    assert.equal(payload.reason, "affiliate_social_product_not_found");
    assert.equal(updates.length, 0);
  } finally { globalThis.fetch = originalFetch; }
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
