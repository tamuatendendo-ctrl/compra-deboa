import test from "node:test";
import assert from "node:assert/strict";
import { evaluateObservedOffer } from "../scripts/offer_evaluator.js";

const NOW = Date.parse("2026-12-02T12:00:00.000Z");
const good = (overrides = {}) => evaluateObservedOffer({
  currentPrice: 80,
  referencePrice: 100,
  shippingPrice: 0,
  couponDiscount: 0,
  availability: "in_stock",
  affiliateVerified: true,
  observedAt: "2026-12-02T11:00:00.000Z",
  now: NOW,
  ...overrides,
});

test("R$20 nominal savings qualifies without historical price samples", () => {
  const result = good();
  assert.equal(result.qualifies, true);
  assert.equal(result.savingsBrl, 20);
  assert.equal(result.status, "candidate");
  assert.equal(result.publishable, false);
});

test("discount below R$20 does not qualify", () => {
  const result = good({ currentPrice: 81 });
  assert.equal(result.qualifies, false);
  assert.ok(result.reasons.includes("desconto_inferior_a_20_reais"));
});

test("missing affiliate stays pending", () => {
  assert.equal(good({ affiliateVerified: false }).status, "pending_affiliate");
});

test("stale or future observation is not eligible for manual approval", () => {
  assert.ok(good({ observedAt: "2026-12-01T10:00:00.000Z" }).reasons.includes("preco_desatualizado_ou_sem_timestamp"));
  assert.ok(good({ observedAt: "2026-12-02T13:00:00.000Z" }).reasons.includes("preco_desatualizado_ou_sem_timestamp"));
});

test("coupon and shipping are reflected in final price and savings", () => {
  const result = good({ currentPrice: 100, referencePrice: 130, shippingPrice: 10, couponDiscount: 20 });
  assert.equal(result.currentPrice, 90);
  assert.equal(result.savingsBrl, 40);
});

test("out of stock is recorded but no checkout validation is performed", () => {
  const result = good({ availability: "out_of_stock" });
  assert.ok(result.reasons.includes("produto_indisponivel_na_pagina"));
});

test("invalid numbers and oversized coupons are rejected", () => {
  assert.throws(() => good({ currentPrice: 0 }), /Preço atual inválido/);
  assert.throws(() => good({ couponDiscount: 200 }), /Cupom supera subtotal/);
});
