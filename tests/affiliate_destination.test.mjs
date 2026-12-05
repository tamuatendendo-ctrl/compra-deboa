import test from "node:test";
import assert from "node:assert/strict";
import { destinationId } from "../functions/api/admin/verify-affiliate.js";

test("extracts exact Amazon ASIN from supported product paths", () => {
  assert.equal(destinationId("amazon", "https://www.amazon.com.br/dp/B0ABC12345"), "B0ABC12345");
  assert.equal(destinationId("amazon", "https://amazon.com.br/gp/product/B0ABC12345"), "B0ABC12345");
});

test("extracts Mercado Livre item ID", () => {
  assert.equal(destinationId("mercado-livre", "https://produto.mercadolivre.com.br/MLB-1234567890-titulo"), "MLB1234567890");
});

test("extracts Shopee item ID from supported paths", () => {
  assert.equal(destinationId("shopee", "https://shopee.com.br/product/12345/67890"), "67890");
  assert.equal(destinationId("shopee", "https://shopee.com.br/produto-i.12345.67890"), "67890");
});

test("rejects unsupported hosts, HTTP and malformed encoded paths", () => {
  assert.equal(destinationId("amazon", "https://evil.example/dp/B0ABC12345"), null);
  assert.equal(destinationId("amazon", "http://amazon.com.br/dp/B0ABC12345"), null);
  assert.equal(destinationId("shopee", "https://shopee.com.br/%E0%A4%A"), null);
});

test("rejects unsupported marketplace", () => {
  assert.equal(destinationId("magalu", "https://magalu.com.br/123"), null);
});

test("revalidates an already verified link and refreshes its verification timestamp", async () => {
  const { onRequestPost } = await import("../functions/api/admin/verify-affiliate.js");
  const updates = [];
  const db = {
    prepare(sql) {
      return {
        bind(...args) {
          return {
            first: async () => sql.includes("FROM price_observations") ? { price: 100, original_price: 150, shipping_price: 0, coupon_discount: 0, availability: "in_stock", observed_at: new Date().toISOString() } : ({
              id: 7, product_key: "amazon:B0ABC12345", marketplace: "amazon", external_id: "B0ABC12345",
              affiliate_url: "https://amzn.to/example", verification_status: "verified", affiliate_owner_confirmed: 1,
            }),
            run: async () => {
              updates.push({ sql, args });
              return { meta: { changes: 1 } };
            },
          };
        },
      };
    },
  };
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url) => url === "https://amzn.to/example"
    ? new Response(null, { status: 302, headers: { location: "https://www.amazon.com.br/dp/B0ABC12345" } })
    : new Response(null, { status: 200 });
  try {
    const response = await onRequestPost({
      request: new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/verify-affiliate", {
        method: "POST",
        headers: { authorization: "Bearer secret", "content-type": "application/json" },
        body: JSON.stringify({ link_id: 7 }),
      }),
      env: { ADMIN_TOKEN: "secret", DB: db },
    });
    const payload = await response.json();
    assert.equal(response.status, 200);
    assert.equal(payload.status, "verified");
    assert.equal(payload.revalidated, true);
    assert.equal(updates.length, 3);
    assert.match(updates[1].sql, /UPDATE marketplace_match_tasks SET status=/);
    assert.match(updates[2].sql, /INSERT INTO offers/);
    assert.ok(updates[0].sql.includes("verification_status IN ('pending', 'verified')"));
  } finally {
    globalThis.fetch = originalFetch;
  }
});

