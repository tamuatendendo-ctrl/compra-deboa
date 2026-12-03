import { adminHostAllowed } from "../../../lib/admin_access.js";
const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

const MARKETS = new Set(["amazon", "mercado-livre", "shopee"]);
const ID_PATTERNS = {
  amazon: /^[A-Z0-9]{10}$/i,
  "mercado-livre": /^MLB\d{6,}$/i,
  shopee: /^\d{5,}$/,
};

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

function validMoney(value, { optional = false } = {}) {
  if (value === undefined || value === null) return optional ? null : NaN;
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : NaN;
}

export function normalizeObservation(item) {
  if (!item || typeof item !== "object" || Array.isArray(item)) return null;
  const marketplace = item.marketplace;
  const externalId = String(item.external_id || "").trim();
  const title = String(item.title || "").trim();
  const source = String(item.source || "").trim();
  const price = validMoney(item.price);
  const referencePrice = validMoney(item.reference_price, { optional: true });
  const shippingPrice = validMoney(item.shipping_price, { optional: true });
  const couponDiscount = validMoney(item.coupon_discount, { optional: true }) ?? 0;
  const productRating = item.product_rating === undefined || item.product_rating === null
    ? null
    : item.product_rating;
  const availability = item.availability || "unknown";
  const observedAtInput = item.observed_at ?? new Date().toISOString();
  if (typeof observedAtInput !== "string" || observedAtInput.length > 40) return null;
  const observedAtDate = new Date(observedAtInput);
  const observedAt = Number.isFinite(observedAtDate.getTime())
    ? observedAtDate.toISOString()
    : null;

  if (!MARKETS.has(marketplace) || !ID_PATTERNS[marketplace].test(externalId)) return null;
  if (productRating !== null && (typeof productRating !== "number" || !Number.isFinite(productRating) || productRating < 0 || productRating > 5)) return null;
  if (!title || title.length > 500 || !source || source.length > 80) return null;
  if (!Number.isFinite(price) ||
      (referencePrice !== null && !Number.isFinite(referencePrice)) ||
      (shippingPrice !== null && !Number.isFinite(shippingPrice)) ||
      !Number.isFinite(couponDiscount)) return null;
  if (price <= 0 || referencePrice === 0) return null;
  if (couponDiscount > price + (shippingPrice || 0)) return null;
  if (!["in_stock", "out_of_stock", "unknown"].includes(availability)) return null;
  if (!observedAt) return null;
  // Observações futuras podem distorcer o histórico e a mediana de preços.
  if (observedAtDate.getTime() > Date.now() + 5 * 60 * 1000) return null;

  const imageUrl = item.image_url || null;
  if (imageUrl && (typeof imageUrl !== "string" || imageUrl.length > 2048)) return null;
  if (imageUrl) {
    try {
      const parsed = new URL(imageUrl);
      if (parsed.protocol !== "https:") return null;
    } catch {
      return null;
    }
  }

  const finalPrice = price + (shippingPrice || 0) - couponDiscount;
  const discount = referencePrice > 0
    ? Math.max(0, ((referencePrice - finalPrice) / referencePrice) * 100)
    : null;

  return {
    marketplace, externalId, title, source, price, referencePrice,
    shippingPrice, couponDiscount, productRating, availability, observedAt, imageUrl,
    category: typeof item.category === "string" ? item.category.trim().slice(0, 100) : null,
    categoryLabel: typeof item.category_label === "string" ? item.category_label.trim().slice(0, 100) : null,
    productKey: `${marketplace}:${externalId}`,
    finalPrice: Number(finalPrice.toFixed(2)),
    discount: discount === null ? null : Number(discount.toFixed(2)),
  };
}

export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  if (!Array.isArray(body?.observations) || body.observations.length < 1 || body.observations.length > 100) {
    return json({ error: "observations_must_be_array_of_1_to_100_items" }, 400);
  }

  const observations = body.observations.map(normalizeObservation);
  if (observations.some(item => item === null)) {
    return json({ error: "invalid_observation", detail: "Confira marketplace, ID externo, título, preços, estoque, origem e timestamps." }, 400);
  }

  const statements = [];
  for (const item of observations) {
    statements.push(env.DB.prepare(`
      INSERT INTO products
        (product_key, marketplace, external_id, title, category, category_label, image_url, rating, last_seen_at)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
      ON CONFLICT(product_key) DO UPDATE SET
        title=excluded.title,
        category=COALESCE(excluded.category, products.category),
        category_label=COALESCE(excluded.category_label, products.category_label),
        image_url=COALESCE(excluded.image_url, products.image_url),
        rating=COALESCE(excluded.rating, products.rating),
        last_seen_at=excluded.last_seen_at
    `).bind(
      item.productKey, item.marketplace, item.externalId, item.title,
      item.category, item.categoryLabel, item.imageUrl, item.productRating, item.observedAt,
    ));
    statements.push(env.DB.prepare(`
      INSERT OR IGNORE INTO price_observations
        (product_key, observed_at, price, original_price, shipping_price,
         coupon_discount, final_price, availability, source)
      VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).bind(
      item.productKey, item.observedAt, item.price, item.referencePrice,
      item.shippingPrice, item.couponDiscount, item.finalPrice,
      item.availability, item.source,
    ));
  }

  try {
    await env.DB.batch(statements);
    return json({
      accepted: observations.length,
      unique_products: new Set(observations.map(item => item.productKey)).size,
      offers_created: 0,
      note: "Observações gravadas; aprovação e publicação não são executadas neste endpoint.",
    }, 202);
  } catch {
    return json({ error: "observation_persistence_failed" }, 500);
  }
}
