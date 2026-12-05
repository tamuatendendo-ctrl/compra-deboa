const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "public, max-age=60" },
});

export async function onRequestGet({ env }) {
  if (!env.DB) return json({ error: "database_unavailable" }, 503);
  try {
    const { results = [] } = await env.DB.prepare(`
      SELECT o.offer_id, p.product_key, p.marketplace, p.title, p.category,
             p.category_label, p.image_url, p.product_url, p.rating, o.current_price, o.reference_price,
             o.discount_percent, ROUND(o.reference_price - o.current_price, 2) AS savings_brl, o.score, o.detected_at, o.expires_at,
             al.affiliate_url
      FROM offers o
      JOIN products p ON p.product_key = o.product_key
      JOIN affiliate_links al ON al.product_key = p.product_key
      WHERE o.status = 'published'
        AND p.active = 1
        AND (
          al.verification_status = 'verified'
          OR (al.verification_status = 'pending' AND al.affiliate_owner_confirmed = 1)
        )
        AND al.affiliate_url IS NOT NULL
        AND o.expires_at IS NOT NULL
        AND datetime(o.expires_at) > datetime('now')
      ORDER BY o.score DESC, o.detected_at DESC
      LIMIT 100
    `).all();
    return json({ offers: results });
  } catch {
    return json({ error: "offers_query_failed" }, 500);
  }
}
