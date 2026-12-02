const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

function previewOnly(request) {
  try {
    return /^[a-z0-9-]+\.compra-deboa\.pages\.dev$/.test(new URL(request.url).hostname.toLowerCase());
  } catch {
    return false;
  }
}

function numericOrNull(value) {\n  return value === null || value === undefined || value === "" || !Number.isFinite(Number(value)) ? null : Number(value);\n}\n\nfunction authorized(request, env) {
  return Boolean(env.ADMIN_TOKEN) &&
    request.headers.get("authorization") === "Bearer " + env.ADMIN_TOKEN;
}

export async function onRequestGet({ request, env }) {
  if (!previewOnly(request)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);

  const params = new URL(request.url).searchParams;
  const query = (params.get("q") || "").replace(/\s+/g, " ").trim();
  const rawLimit = params.get("limit") || "10";
  const limit = Number(rawLimit);
  if (query.length < 3 || query.length > 120) return json({ error: "invalid_query" }, 400);
  if (!/^\d+$/.test(rawLimit) || !Number.isInteger(limit) || limit < 1 || limit > 20) {
    return json({ error: "invalid_limit" }, 400);
  }

  const url = new URL("https://api.mercadolibre.com/sites/MLB/search");
  url.searchParams.set("q", query);
  url.searchParams.set("limit", String(limit));
  try {
    const response = await fetch(url.toString(), {
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) {
      return json({
        error: "mercado_livre_search_unavailable",
        provider_status: response.status,
      }, 502);
    }
    const payload = await response.json();
    const results = Array.isArray(payload.results) ? payload.results : [];
    const items = results.map(item => ({
      id: String(item.id || ""),
      title: String(item.title || ""),
      price: numericOrNull(item.price),
      original_price: numericOrNull(item.original_price),
      currency_id: String(item.currency_id || "BRL"),
      permalink: String(item.permalink || ""),
      thumbnail: String(item.thumbnail || ""),
      seller_id: item.seller?.id == null ? null : String(item.seller.id),
      seller_name: String(item.seller?.nickname || ""),
      condition: String(item.condition || ""),
      available_quantity: numericOrNull(item.available_quantity),
      free_shipping: Boolean(item.shipping?.free_shipping),
      official_store_name: String(item.official_store_name || ""),
    })).filter(item => /^MLB-?\d{6,}$/i.test(item.id) && item.title && /^https:\/\/(?:www\.)?mercadolivre\.com\.br\//i.test(item.permalink));

    return json({
      provider: "Mercado Livre",
      query,
      site_id: "MLB",
      paging: {
        total: Number(payload.paging?.total) || 0,
        limit: Number(payload.paging?.limit) || limit,
      },
      count: items.length,
      items,
      affiliate_link_required: true,
      note: "Resultados da API pública de busca. Confirme variante, vendedor, preço e disponibilidade e gere seu próprio link de afiliado antes de cadastrar.",
    });
  } catch {
    return json({ error: "mercado_livre_search_failed" }, 502);
  }
}
