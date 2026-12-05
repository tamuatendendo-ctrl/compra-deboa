import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/resolve-product-url.js";

const makeRequest = (url, token = "secret") => new Request(
  "https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/resolve-product-url",
  {
    method: "POST",
    headers: { "content-type": "application/json", ...(token ? { authorization: "Bearer " + token } : {}) },
    body: JSON.stringify({ url }),
  },
);

test("product lookup extracts Amazon ASIN and available Open Graph metadata", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () => new Response(
    '<html><head><meta property="og:title" content="Oakley HSTN OO9242"><meta property="og:image" content="https://images.example/item.jpg"><meta property="product:price:amount" content="899.90"></head></html>',
    { status: 200, headers: { "content-type": "text/html; charset=utf-8" } },
  );
  try {
    const response = await onRequestPost({
      request: makeRequest("https://www.amazon.com.br/Oakley/dp/B0BXQ2KWLL/ref=sr_1_4"),
      env: { ADMIN_TOKEN: "secret" },
    });
    const result = await response.json();
    assert.equal(response.status, 200);
    assert.equal(result.marketplace, "amazon");
    assert.equal(result.external_id, "B0BXQ2KWLL");
    assert.equal(result.title, "Oakley HSTN OO9242");
    assert.equal(result.current_price, 899.9);
    assert.equal(result.image_url, "https://images.example/item.jpg");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("product lookup rejects URLs outside supported marketplace hosts", async () => {
  const response = await onRequestPost({
    request: makeRequest("https://example.com/dp/B0BXQ2KWLL"),
    env: { ADMIN_TOKEN: "secret" },
  });
  assert.equal(response.status, 400);
  assert.equal((await response.json()).error, "unsupported_or_invalid_product_url");
});

test("product lookup requires admin authorization", async () => {
  const response = await onRequestPost({
    request: makeRequest("https://www.amazon.com.br/dp/B0BXQ2KWLL", "wrong"),
    env: { ADMIN_TOKEN: "secret" },
  });
  assert.equal(response.status, 401);
});
