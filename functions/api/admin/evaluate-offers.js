import { adminHostAllowed } from "../../../lib/admin_access.js";
import { evaluateObservedOffer } from "../../../scripts/offer_evaluator.js";

const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

function previewOnly(request, env) {
  try {
    const hostname = new URL(request.url).hostname.toLowerCase();
    const isPreview = hostname.endsWith(".compra-deboa.pages.dev") && hostname !== "compra-deboa.pages.dev";
    const isProduction = hostname === "compradeboa.com" && env?.GARIMPEIRO_PRODUCTION_ENABLED === "true";
    return isPreview || isProduction;
  } catch { return false; }
}

function authorized(request, env) {
  return Boolean(env.ADMIN_TOKEN) &&
    request.headers.get("authorization") === `Bearer ${env.ADMIN_TOKEN}`;
}

// Avalia observações recentes e grava somente candidate/pending_affiliate/approved.
// Não publica, não altera links afiliados e não cria eventos de publicação.
export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body = {};
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  const after = body.after_product_key ?? "";
  if (typeof after !== "string" || after.length > 300) return json({ error: "invalid_cursor" }, 400);

  try {
    const productsResult = await env.DB.prepare(`
      SELECT p.product_key, p.rating,
        o.price, o.original_price, o.shipping_price, o.coupon_discount,
        o.availability, o.observed_at,
        EXISTS (
          SELECT 1 FROM affiliate_links al
          WHERE al.product_key = p.product_key
            AND al.verification_status = 'verified'
        ) AS affiliate_verified
      FROM products p
      JOIN price_observations o ON o.id = (
        SELECT latest.id FROM price_observations latest
        WHERE latest.product_key = p.product_key
        ORDER BY latest.observed_at DESC, latest.id DESC LIMIT 1
      )
      WHERE p.active = 1
        AND p.product_key > ?
      ORDER BY p.product_key
      LIMIT 100
    `).bind(after).all();

    const products = productsResult.results || [];
    const statements = [];
    const summary = { evaluated: 0, approved: 0, candidates: 0, pending_affiliate: 0, skipped: 0 };
    const now = Date.now();

    // Busca o histórico dos até 100 produtos em uma única consulta, evitando N+1 queries.
    const historyByProduct = new Map();
    if (products.length) {
      const placeholders = products.map(() => "?").join(", ");
      const historyResult = await env.DB.prepare(`
        WITH ranked_history AS (
          SELECT product_key, final_price,
            ROW_NUMBER() OVER (
              PARTITION BY product_key
              ORDER BY observed_at DESC, id DESC
            ) AS observation_rank
          FROM price_observations
          WHERE product_key IN (${placeholders})
        )
        SELECT product_key, final_price
        FROM ranked_history
        WHERE observation_rank BETWEEN 2 AND 31
        ORDER BY product_key, observation_rank
      `).bind(...products.map(product => product.product_key)).all();
      for (const row of historyResult.results || []) {
        if (!historyByProduct.has(row.product_key)) historyByProduct.set(row.product_key, []);
        historyByProduct.get(row.product_key).push(Number(row.final_price));
      }
    }

    for (const product of products) {
      const history = historyByProduct.get(product.product_key) || [];
      const result = evaluateObservedOffer({
        currentPrice: Number(product.price),
        referencePrice: product.original_price === null ? null : Number(product.original_price),
        shippingPrice: product.shipping_price === null ? 0 : Number(product.shipping_price),
        couponDiscount: product.coupon_discount === null ? 0 : Number(product.coupon_discount),
        availability: product.availability,
        affiliateVerified: Boolean(product.affiliate_verified),
        productRating: product.rating === null ? null : Number(product.rating),
        priceHistory: history,
        observedAt: product.observed_at,
        now,
      });

      const offerId = `auto:${product.product_key}`;
      const validation = JSON.stringify({
        reasons: result.reasons,
        history_median: result.historyMedian,
        history_discount_percent: result.historyDiscountPercent,
        reference_price_suspicious: result.referencePriceSuspicious,
        price_age_hours: result.priceAgeHours,
        policy: result.policy,
        evaluated_at: new Date(now).toISOString(),
        publishable: false,
      });

      statements.push(env.DB.prepare(`
        INSERT INTO offers
          (offer_id, product_key, status, score, current_price, reference_price,
           discount_percent, validation_json, validated_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))
        ON CONFLICT(offer_id) DO UPDATE SET
          status=excluded.status,
          score=excluded.score,
          current_price=excluded.current_price,
          reference_price=excluded.reference_price,
          discount_percent=excluded.discount_percent,
          validation_json=excluded.validation_json,
          validated_at=excluded.validated_at,
          updated_at=excluded.updated_at
        WHERE offers.status IN ('candidate', 'pending_affiliate', 'approved')
      `).bind(
        offerId, product.product_key, result.status, result.score,
        result.currentPrice, result.referencePrice, result.discountPercent, validation,
      ));

      summary.evaluated += 1;
      if (result.status === "candidate") summary.candidates += 1;
      else summary[result.status] += 1;
    }

    if (statements.length) await env.DB.batch(statements);
    const nextCursor = products.length === 100 ? products[products.length - 1].product_key : null;
    return json({
      ...summary,
      next_cursor: nextCursor,
      has_more: nextCursor !== null,
      published: 0,
      note: "Avaliação concluída. Este endpoint nunca publica ofertas.",
    }, 200);
  } catch {
    return json({ error: "offer_evaluation_failed" }, 500);
  }
}
