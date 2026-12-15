import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

const STATUSES = new Set([
  "candidate", "pending_affiliate", "approved", "published", "expired", "rejected",
]);

function previewOnly(request, env) {
  try {
    const hostname = new URL(request.url).hostname.toLowerCase();
    const isPreview = hostname.endsWith(".compra-deboa.pages.dev") && hostname !== "compra-deboa.pages.dev";
    const isProduction = hostname === "compradeboa.com" && env?.GARIMPEIRO_PRODUCTION_ENABLED === "true";
    return isPreview || isProduction;
  } catch { return false; }
}

function authorized(request, env) { return adminTokenAuthorized(request, env); }

// Fila administrativa somente leitura: não aprova, altera nem publica ofertas.
export async function onRequestGet({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  const params = new URL(request.url).searchParams;
  const status = params.get("status") || "all";
  const after = params.get("after_offer_id") || "";
  const search = (params.get("q") || "").trim().slice(0, 160).toLowerCase();
  const rawLimit = params.get("limit") || "20";
  const limit = Number(rawLimit);

  if (status !== "all" && !STATUSES.has(status)) return json({ error: "invalid_status" }, 400);
  if (after.length > 400) return json({ error: "invalid_cursor" }, 400);
  if (!/^\d+$/.test(rawLimit) || !Number.isSafeInteger(limit) || limit < 1 || limit > 100) {
    return json({ error: "invalid_limit" }, 400);
  }

  try {
    const result = await env.DB.prepare(`
      SELECT o.offer_id, o.product_key, o.status, o.score, o.current_price,
             o.reference_price, o.discount_percent, o.validation_json,
             o.detected_at, o.validated_at, o.expires_at, o.updated_at,
             p.marketplace, p.external_id, p.title, p.image_url, p.product_url, p.category, p.category_label, p.rating,
             al.affiliate_url, al.verification_status AS affiliate_status,
             al.verified_at, al.affiliate_owner_confirmed, td.status AS telegram_status, td.sent_at AS telegram_sent_at, td.attempts AS telegram_attempts, td.last_error AS telegram_last_error
      FROM offers o
      JOIN products p ON p.product_key = o.product_key
      LEFT JOIN affiliate_links al ON al.product_key = p.product_key
      LEFT JOIN telegram_deliveries td ON td.offer_id = o.offer_id
      WHERE (? = 'all' OR o.status = ?)
        AND o.offer_id > ?
        AND (? = '' OR lower(p.title) LIKE '%' || ? || '%')
      ORDER BY o.offer_id ASC
      LIMIT ?
    `).bind(status, status, after, search, search, limit + 1).all();

    const rows = result.results || [];
    const hasMore = rows.length > limit;
    const page = rows.slice(0, limit).map((row) => {
      let validation = {};
      try { validation = JSON.parse(row.validation_json || "{}"); } catch { /* keep empty validation */ }
      return { ...row, validation };
    });
    const nextCursor = hasMore && page.length ? page[page.length - 1].offer_id : null;

    return json({
      offers: page,
      count: page.length,
      status,
      next_cursor: nextCursor,
      has_more: hasMore,
      read_only: true,
    });
  } catch {
    return json({ error: "offers_admin_query_failed" }, 500);
  }
}
