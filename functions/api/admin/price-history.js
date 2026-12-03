import { adminHostAllowed } from "../../../lib/admin_access.js";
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
    request.headers.get("authorization") === "Bearer " + env.ADMIN_TOKEN;
}

export async function onRequestGet({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  const params = new URL(request.url).searchParams;
  const productKey = params.get("product_key") || "";
  const rawDays = params.get("days") || "90";
  const rawLimit = params.get("limit") || "500";
  const days = Number(rawDays);
  const limit = Number(rawLimit);
  if (!productKey || productKey.length > 300) return json({ error: "product_key_required" }, 400);
  if (!/^\d+$/.test(rawDays) || !Number.isSafeInteger(days) || days < 1 || days > 365) {
    return json({ error: "invalid_days" }, 400);
  }
  if (!/^\d+$/.test(rawLimit) || !Number.isSafeInteger(limit) || limit < 1 || limit > 1000) {
    return json({ error: "invalid_limit" }, 400);
  }

  try {
    const product = await env.DB.prepare(
      "SELECT product_key, marketplace, external_id, title, rating FROM products WHERE product_key = ? AND active = 1 LIMIT 1"
    ).bind(productKey).first();
    if (!product) return json({ error: "product_not_found" }, 404);

    const query = [
      "SELECT id, observed_at, price, original_price, shipping_price,",
      "coupon_discount, final_price, availability, source",
      "FROM price_observations",
      "WHERE product_key = ? AND datetime(observed_at) >= datetime('now', ?)",
      "ORDER BY observed_at ASC, id ASC LIMIT ?",
    ].join(" ");
    const result = await env.DB.prepare(query).bind(productKey, "-" + days + " days", limit).all();
    const observations = result.results || [];

    return json({
      product,
      days,
      count: observations.length,
      observations,
      note: "Histórico bruto para análise. Não representa garantia de preço mínimo fora do período consultado.",
    });
  } catch {
    return json({ error: "price_history_query_failed" }, 500);
  }
}
