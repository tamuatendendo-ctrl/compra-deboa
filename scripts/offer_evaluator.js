export const DEFAULT_POLICY = Object.freeze({
  minScore: 70,
  minDiscountPercent: 15,
  minHistoryObservations: 5,
  minHistoryDiscountPercent: 10,
  maxPriceAgeHours: 24,
  referencePriceMaxHistoryRatio: 1.25,
});

function finiteNonNegative(value) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** Avalia observações já normalizadas. Não publica e não grava no banco. */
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
  if (!Array.isArray(priceHistory) || priceHistory.some(v => !finiteNonNegative(v) || v <= 0)) throw new TypeError("Histórico inválido");
  if (productRating !== null && (!finiteNonNegative(productRating) || productRating > 5)) throw new TypeError("Avaliação inválida");

  const timestamp = Date.parse(observedAt);
  const ageHours = Number.isFinite(timestamp) ? (now - timestamp) / 3600000 : null;
  const fresh = ageHours !== null && ageHours >= 0 && ageHours <= policy.maxPriceAgeHours;
  const finalPrice = Number((currentPrice + shippingPrice - couponDiscount).toFixed(2));
  const historyMedian = priceHistory.length >= policy.minHistoryObservations ? median(priceHistory) : null;
  const referencePriceSuspicious = historyMedian !== null && referencePrice !== null &&
    referencePrice > historyMedian * policy.referencePriceMaxHistoryRatio;
  const discount = referencePrice ? Math.max(0, (referencePrice - finalPrice) / referencePrice * 100) : null;
  const historyDiscount = historyMedian ? Math.max(0, (historyMedian - finalPrice) / historyMedian * 100) : null;
  const reasons = [];
  let score = 0;

  if (!fresh) reasons.push("preco_desatualizado_ou_sem_timestamp");
  if (discount === null) reasons.push("preco_referencia_ausente");
  else if (referencePriceSuspicious) reasons.push("preco_referencia_suspeito");
  else if (discount >= 30) score += 35;
  else if (discount >= policy.minDiscountPercent) score += 25;
  else if (discount > 0) score += 10;
  else reasons.push("sem_desconto_real_vs_referencia");

  if (historyMedian === null) reasons.push("historico_insuficiente");
  else if (historyDiscount >= 20) score += 30;
  else if (historyDiscount >= policy.minHistoryDiscountPercent) score += 20;
  else if (historyDiscount > 0) score += 10;
  else reasons.push("preco_nao_supera_historico");

  if (availability === "in_stock") score += 15;
  else reasons.push("disponibilidade_nao_confirmada");

  if (productRating !== null) {
    if (productRating >= 4.7) score += 10;
    else if (productRating >= 4.4) score += 7;
    else if (productRating >= 4.0) score += 3;
    else reasons.push("avaliacao_do_produto_baixa");
  } else reasons.push("avaliacao_do_produto_ausente");

  if (affiliateVerified) score += 10;
  else reasons.push("link_afiliado_nao_verificado");

  const status = !affiliateVerified ? "pending_affiliate" :
    !fresh || availability !== "in_stock" ||
    discount === null || discount < policy.minDiscountPercent ||
    historyMedian === null || historyDiscount < policy.minHistoryDiscountPercent ||
    referencePriceSuspicious || score < policy.minScore ? "candidate" : "approved";

  return {
    status, score: Math.min(100, score), currentPrice: finalPrice,
    referencePrice, discountPercent: discount === null ? null : Number(discount.toFixed(2)),
    historyMedian: historyMedian === null ? null : Number(historyMedian.toFixed(2)),
    referencePriceSuspicious,
    historyDiscountPercent: historyDiscount === null ? null : Number(historyDiscount.toFixed(2)),
    priceAgeHours: ageHours === null ? null : Number(ageHours.toFixed(2)),
    reasons, policy,
    publishable: false,
  };
}
