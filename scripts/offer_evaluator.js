export const DEFAULT_POLICY = Object.freeze({
  minimumSavingsBrl: 20,
  maxPriceAgeHours: 24,
});

function finiteNonNegative(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

/**
 * Triagem comercial simples: identifica desconto nominal de pelo menos R$20.
 * Não exige histórico de preços, menor preço do mercado, reputação nem checkout.
 * A aprovação final continua manual no painel.
 */
export function evaluateObservedOffer({
  currentPrice,
  referencePrice = null,
  shippingPrice = 0,
  couponDiscount = 0,
  availability = "unknown",
  affiliateVerified = false,
  productRating = null,
  priceHistory = [],
  observedAt,
  now = Date.now(),
  policy = DEFAULT_POLICY,
}) {
  if (!finiteNonNegative(currentPrice) || currentPrice <= 0) throw new TypeError("Preço atual inválido");
  if (referencePrice !== null && (!finiteNonNegative(referencePrice) || referencePrice <= 0)) throw new TypeError("Preço de referência inválido");
  if (!finiteNonNegative(shippingPrice) || !finiteNonNegative(couponDiscount)) throw new TypeError("Frete ou cupom inválido");
  if (couponDiscount > currentPrice + shippingPrice) throw new TypeError("Cupom supera subtotal");
  const timestamp = Date.parse(observedAt);
  const ageHours = Number.isFinite(timestamp) ? (now - timestamp) / 3600000 : null;
  const fresh = ageHours !== null && ageHours >= 0 && ageHours <= policy.maxPriceAgeHours;
  const finalPrice = Number((currentPrice + shippingPrice - couponDiscount).toFixed(2));
  const savings = referencePrice === null ? null : Number((referencePrice - finalPrice).toFixed(2));
  const discount = referencePrice && savings !== null ? Number((savings / referencePrice * 100).toFixed(2)) : null;
  const qualifies = savings !== null && savings >= policy.minimumSavingsBrl;
  const reasons = [];
  if (savings === null) reasons.push("preco_referencia_ausente");
  else if (!qualifies) reasons.push("desconto_inferior_a_20_reais");
  if (!fresh) reasons.push("preco_desatualizado_ou_sem_timestamp");
  if (!affiliateVerified) reasons.push("link_afiliado_nao_verificado");
  if (availability === "out_of_stock") reasons.push("produto_indisponivel_na_pagina");
  let score = qualifies ? 70 : 20;
  if (discount !== null && discount >= 30) score += 10;
  if (affiliateVerified) score += 10;
  if (fresh) score += 10;
  if (availability === "in_stock") score += 10;
  return {
    status: affiliateVerified ? "candidate" : "pending_affiliate",
    score: Math.min(100, score),
    currentPrice: finalPrice,
    referencePrice,
    savingsBrl: savings,
    discountPercent: discount,
    historyMedian: null,
    referencePriceSuspicious: false,
    historyDiscountPercent: null,
    priceAgeHours: ageHours === null ? null : Number(ageHours.toFixed(2)),
    reasons,
    policy,
    qualifies,
    publishable: false,
  };
}
