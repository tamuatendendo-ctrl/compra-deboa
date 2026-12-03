import test from "node:test";
import assert from "node:assert/strict";
import { normalizeObservation } from "../functions/api/admin/ingest-observations.js";

const valid = (overrides = {}) => ({
  marketplace: "shopee",
  external_id: "123456789",
  title: "Produto de teste",
  source: "authorized_feed",
  price: 80,
  reference_price: 100,
  shipping_price: 10,
  coupon_discount: 20,
  availability: "in_stock",
  observed_at: "2026-12-01T11:00:00-03:00",
  image_url: "https://cdn.example.com/product.jpg",
  ...overrides,
});

test("normalizes valid observations to UTC and computes final price", () => {
  const result = normalizeObservation(valid());
  assert.ok(result);
  assert.equal(result.observedAt, "2026-12-01T14:00:00.000Z");
  assert.equal(result.finalPrice, 70);
  assert.equal(result.productKey, "shopee:123456789");
});

test("allows optional reference and shipping prices to be absent", () => {
  const result = normalizeObservation(valid({ reference_price: undefined, shipping_price: undefined }));
  assert.ok(result);
  assert.equal(result.referencePrice, null);
  assert.equal(result.shippingPrice, null);
  assert.equal(result.finalPrice, 60);
});

test("rejects zero or negative current and reference prices", () => {
  assert.equal(normalizeObservation(valid({ price: 0 })), null);
  assert.equal(normalizeObservation(valid({ price: -1 })), null);
  assert.equal(normalizeObservation(valid({ reference_price: 0 })), null);
});

test("rejects future observations beyond five minutes", () => {
  assert.equal(normalizeObservation(valid({ observed_at: new Date(Date.now() + 6 * 60 * 1000).toISOString() })), null);
});

test("rejects invalid identifiers, availability and coupon arithmetic", () => {
  assert.equal(normalizeObservation(valid({ external_id: "bad-id" })), null);
  assert.equal(normalizeObservation(valid({ availability: "maybe" })), null);
  assert.equal(normalizeObservation(valid({ coupon_discount: 500 })), null);
});

test("rejects non-HTTPS or oversized image URLs", () => {
  assert.equal(normalizeObservation(valid({ image_url: "http://cdn.example.com/a.jpg" })), null);
  assert.equal(normalizeObservation(valid({ image_url: "https://" + "a".repeat(2050) })), null);
});

test("accepts and preserves a valid product rating", () => {
  const result = normalizeObservation(valid({ product_rating: 4.8 }));
  assert.ok(result);
  assert.equal(result.productRating, 4.8);
});

test("rejects product ratings outside the 0 to 5 range", () => {
  assert.equal(normalizeObservation(valid({ product_rating: 5.1 })), null);
  assert.equal(normalizeObservation(valid({ product_rating: -0.1 })), null);
  assert.equal(normalizeObservation(valid({ product_rating: "4.8" })), null);
});
