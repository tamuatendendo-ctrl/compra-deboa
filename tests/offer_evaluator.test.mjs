import test from "node:test";
import assert from "node:assert/strict";
import { evaluateObservedOffer } from "../scripts/offer_evaluator.js";

const NOW = Date.parse("2026-12-02T12:00:00.000Z");
const good = (overrides = {}) => evaluateObservedOffer({
  currentPrice: 70,
  referencePrice: 100,
  shippingPrice: 0,
  couponDiscount: 0,
  availability: "in_stock",
  affiliateVerified: true,
  productRating: 4.8,
  priceHistory: [100, 98, 105, 100, 102, 99],
  observedAt: "2026-12-02T11:00:00.000Z",
  now: NOW,
  ...overrides,
});

test("strong real discount is approved but never publishable", () => {
  const result = good();
  assert.equal(result.status, "approved");
  assert.ok(result.score >= 70);
  assert.equal(result.publishable, false);
});

test("missing affiliate stays pending", () => {
  assert.equal(good({ affiliateVerified: false }).status, "pending_affiliate");
});

test("stale or future observation cannot be approved", () => {
  assert.equal(good({ observedAt: "2026-12-01T10:00:00.000Z" }).status, "candidate");
  assert.equal(good({ observedAt: "2026-12-02T13:00:00.000Z" }).status, "candidate");
});

test("insufficient history cannot be approved", () => {
  const result = good({ priceHistory: [100, 99, 98] });
  assert.equal(result.status, "candidate");
  assert.ok(result.reasons.includes("historico_insuficiente"));
});

test("coupon and shipping are reflected in final price", () => {
  assert.equal(good({ currentPrice: 80, shippingPrice: 10, couponDiscount: 20 }).currentPrice, 70);
});

test("out of stock cannot be approved", () => {
  assert.equal(good({ availability: "out_of_stock" }).status, "candidate");
});

test("invalid numbers and oversized coupons are rejected", () => {
  assert.throws(() => good({ currentPrice: 0 }), /Preço atual inválido/);
  assert.throws(() => good({ couponDiscount: 200 }), /Cupom supera subtotal/);
  assert.throws(() => good({ priceHistory: [10, 9, NaN] }), /Histórico inválido/);
});

test("inflated reference price is flagged and cannot approve", () => {
  const result = good({ referencePrice: 150, priceHistory: [100, 98, 105, 100, 102, 99] });
  assert.equal(result.referencePriceSuspicious, true);
  assert.equal(result.status, "candidate");
  assert.ok(result.reasons.includes("preco_referencia_suspeito"));
});
