import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";

const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

export async function onRequestGet({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!adminTokenAuthorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  const productKey = new URL(request.url).searchParams.get("product_key") || "";
  if (!/^(amazon|mercado-livre|shopee):[A-Z0-9_-]{4,100}$/i.test(productKey)) {
    return json({ error: "invalid_product_key" }, 400);
  }

  try {
    const product = await env.DB.prepare(
      "SELECT product_key, marketplace, external_id, title, product_url, image_url, active, first_seen_at, last_seen_at FROM products WHERE product_key=?"
    ).bind(productKey).first();

    const affiliateLinks = await env.DB.prepare(
      "SELECT id, product_key, marketplace, external_id, affiliate_url, source, verification_status, affiliate_owner_confirmed, verified_at, created_at, updated_at FROM affiliate_links WHERE product_key=? ORDER BY id DESC"
    ).bind(productKey).all();

    const offers = await env.DB.prepare(
      "SELECT offer_id, product_key, status, score, current_price, reference_price, discount_percent, validation_json, detected_at, validated_at, expires_at, updated_at FROM offers WHERE product_key=? ORDER BY updated_at DESC"
    ).bind(productKey).all();

    const tasks = await env.DB.prepare(
      "SELECT lead_id, marketplace, status, candidate_product_key, updated_at FROM marketplace_match_tasks WHERE candidate_product_key=? OR (marketplace=? AND status IN ('candidate_registered','verified')) ORDER BY updated_at DESC LIMIT 20"
    ).bind(productKey, "mercado-livre").all();

    return json({
      product_key: productKey,
      found: Boolean(product),
      product: product || null,
      affiliate_links: affiliateLinks.results || [],
      offers: offers.results || [],
      marketplace_tasks: tasks.results || [],
      diagnostic_read_only: true,
    });
  } catch (error) {
    return json({ error: "product_diagnostic_failed", detail: String(error?.message || "database_error").slice(0, 180) }, 500);
  }
}
