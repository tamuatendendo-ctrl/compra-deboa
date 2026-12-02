import test from "node:test";
import assert from "node:assert/strict";
import { onRequestPost } from "../functions/api/admin/ingest-observations.js";

const makeRequest = (observations, token = "secret") => new Request("https://feature-garimpeiro-foundation.compra-deboa.pages.dev/api/admin/ingest-observations", {
  method: "POST",
  headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
  body: JSON.stringify({ observations }),
});

const validObservation = (overrides = {}) => ({
  marketplace: "shopee",
  external_id: "123456789",
  title: "Produto de teste",
  source: "authorized_feed",
  price: 80,
  reference_price: 100,
  shipping_price: 10,
  coupon_discount: 20,
  product_rating: 4.8,
  availability: "in_stock",
  observed_at: new Date().toISOString(),
  image_url: "https://cdn.example.com/product.jpg",
  ...overrides,
});

test("observation ingestion requires admin authorization", async () => {
  const response = await onRequestPost({
    request: makeRequest([validObservation()], "wrong"),
    env: { ADMIN_TOKEN: "secret", DB: {} },
  });
  assert.equal(response.status, 401);
});

test("observation ingestion rejects invalid records without writing to D1", async () => {
  let batchCalled = false;
  const db = { batch: async () => { batchCalled = true; } };
  const response = await onRequestPost({
    request: makeRequest([validObservation({ product_rating: 5.5 })]),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  assert.equal(response.status, 400);
  assert.equal(batchCalled, false);
});

test("observation ingestion writes product and price history without publishing", async () => {
  let statements = [];
  const db = {
    prepare(sql) {
      return {
        bind(...values) {
          statements.push({ sql, values });
          return { sql, values };
        },
      };
    },
    batch: async (items) => { assert.equal(items.length, 2); },
  };
  const response = await onRequestPost({
    request: makeRequest([validObservation()]),
    env: { ADMIN_TOKEN: "secret", DB: db },
  });
  const payload = await response.json();
  assert.equal(response.status, 202);
  assert.equal(payload.accepted, 1);
  assert.equal(payload.unique_products, 1);
  assert.equal(payload.offers_created, 0);
  assert.equal(statements.length, 2);
  assert.match(statements[0].sql, /INSERT INTO products/);
  assert.match(statements[0].sql, /rating/);
  assert.equal(statements[0].values[7], 4.8);
  assert.match(statements[1].sql, /INSERT OR IGNORE INTO price_observations/);
});
