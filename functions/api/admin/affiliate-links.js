import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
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

function authorized(request, env) { return adminTokenAuthorized(request, env); }

export async function onRequestGet({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  const params = new URL(request.url).searchParams;
  const rawAfter = params.get("after_id") || "0";
  const rawLimit = params.get("limit") || "20";
  const marketplace = (params.get("marketplace") || "").trim().toLowerCase();
  const search = (params.get("q") || "").trim().slice(0, 160).toLowerCase();
  const afterId = Number(rawAfter);
  const limit = Number(rawLimit);
  if (marketplace && !["amazon", "shopee", "mercado-livre"].includes(marketplace)) return json({ error: "invalid_marketplace" }, 400);
  if (!/^\d+$/.test(rawAfter) || !Number.isSafeInteger(afterId) || afterId < 0) {
    return json({ error: "invalid_cursor" }, 400);
  }
  if (!/^\d+$/.test(rawLimit) || !Number.isSafeInteger(limit) || limit < 1 || limit > 500) {
    return json({ error: "invalid_limit" }, 400);
  }

  try {
    const { results = [] } = await env.DB.prepare(`
      SELECT al.id, al.product_key, al.marketplace, al.external_id,
             al.affiliate_url, al.source, al.verification_status,
             al.created_at, p.title, p.image_url, p.external_id AS catalog_external_id
      FROM affiliate_links al
      JOIN products p ON p.product_key = al.product_key
      WHERE al.verification_status = 'pending'
        AND al.id > ?
        AND (? = '' OR al.marketplace = ?)
        AND (? = '' OR lower(p.title) LIKE '%' || ? || '%')
      ORDER BY al.id ASC
      LIMIT ?
    `).bind(afterId, marketplace, marketplace, search, search, limit + 1).all();

    // Recuperação transparente de registros antigos: link já verificado sem oferta.
    // O painel reconcilia esses vínculos pela mesma rotina de verificação, sem etapa manual.
    const { results: repairable = [] } = await env.DB.prepare(`
      SELECT al.id, al.product_key, al.marketplace, al.external_id,
             al.affiliate_url, al.verification_status
      FROM affiliate_links al
      WHERE al.verification_status = 'verified'
        AND NOT EXISTS (SELECT 1 FROM offers o WHERE o.product_key = al.product_key)
      ORDER BY al.updated_at DESC
      LIMIT 20
    `).all();

    const hasMore = results.length > limit;
    const pending = results.slice(0, limit);
    return json({
      pending,
      repairable,
      count: pending.length,
      next_cursor: hasMore && pending.length ? pending[pending.length - 1].id : null,
      has_more: hasMore,
    });
  } catch {
    return json({ error: "pending_links_query_failed" }, 500);
  }
}
