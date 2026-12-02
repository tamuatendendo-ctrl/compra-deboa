const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

function authorized(request, env) {
  const expected = env.ADMIN_TOKEN;
  const supplied = request.headers.get("authorization") || "";
  return Boolean(expected) && supplied === `Bearer ${expected}`;
}

export async function onRequestGet({ request, env }) {
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);
  try {
    const { results = [] } = await env.DB.prepare(`
      SELECT al.id, al.product_key, al.marketplace, al.external_id,
             al.affiliate_url, al.source, al.verification_status,
             al.created_at, p.title, p.image_url
      FROM affiliate_links al
      JOIN products p ON p.product_key = al.product_key
      WHERE al.verification_status = 'pending'
      ORDER BY al.created_at ASC
      LIMIT 250
    `).all();
    return json({ pending: results, count: results.length });
  } catch {
    return json({ error: "pending_links_query_failed" }, 500);
  }
}
