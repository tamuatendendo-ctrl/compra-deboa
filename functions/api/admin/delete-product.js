import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";

const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
  },
});

export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!adminTokenAuthorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body;
  try { body = await request.json(); }
  catch { return json({ error: "invalid_json" }, 400); }

  const productKey = String(body?.product_key || "").trim();
  if (!/^(amazon|mercado-livre|shopee):[A-Z0-9_-]{4,100}$/i.test(productKey)) {
    return json({ error: "invalid_product_key" }, 400);
  }

  try {
    const product = await env.DB.prepare(
      "SELECT product_key, title, marketplace, external_id FROM products WHERE product_key = ?"
    ).bind(productKey).first();

    if (!product) return json({ error: "product_not_found" }, 404);

    const counts = await env.DB.prepare(`
      SELECT
        (SELECT COUNT(*) FROM offers WHERE product_key = ?) AS offers_count,
        (SELECT COUNT(*) FROM affiliate_links WHERE product_key = ?) AS affiliate_links_count,
        (SELECT COUNT(*) FROM price_observations WHERE product_key = ?) AS observations_count,
        (SELECT COUNT(*) FROM telegram_deliveries td JOIN offers o ON o.offer_id = td.offer_id
          WHERE o.product_key = ? AND td.status = 'sent') AS telegram_sent_count
    `).bind(productKey, productKey, productKey, productKey).first();

    // Remove dependent publication/queue/history records before their parent offers.
    // D1 batch executes these statements transactionally.
    await env.DB.batch([
      env.DB.prepare(`DELETE FROM publication_events
        WHERE offer_id IN (SELECT offer_id FROM offers WHERE product_key = ?)`).bind(productKey),
      env.DB.prepare(`DELETE FROM telegram_deliveries
        WHERE offer_id IN (SELECT offer_id FROM offers WHERE product_key = ?)`).bind(productKey),
      env.DB.prepare("DELETE FROM offers WHERE product_key = ?").bind(productKey),
      env.DB.prepare("DELETE FROM affiliate_links WHERE product_key = ?").bind(productKey),
      env.DB.prepare("DELETE FROM price_observations WHERE product_key = ?").bind(productKey),
      env.DB.prepare("DELETE FROM products WHERE product_key = ?").bind(productKey),
    ]);

    const remaining = await env.DB.prepare(
      "SELECT COUNT(*) AS count FROM products WHERE product_key = ?"
    ).bind(productKey).first();

    if (Number(remaining?.count || 0) !== 0) {
      return json({ error: "product_delete_not_confirmed" }, 500);
    }

    return json({
      deleted: true,
      product_key: productKey,
      title: product.title,
      deleted_offers: Number(counts?.offers_count || 0),
      deleted_affiliate_links: Number(counts?.affiliate_links_count || 0),
      deleted_price_observations: Number(counts?.observations_count || 0),
      telegram_messages_already_sent: Number(counts?.telegram_sent_count || 0),
      note: Number(counts?.telegram_sent_count || 0) > 0
        ? "Mensagens já enviadas ao Telegram não são removidas por esta operação."
        : null,
    });
  } catch (error) {
    return json({
      error: "product_delete_failed",
      detail: String(error?.message || "database_error").slice(0, 180),
    }, 500);
  }
}
