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
  const reviewStatus = params.get("review_status") || "new";
  const rawMinScore = params.get("min_score") || "0";
  const rawLimit = params.get("limit") || "20";
  const source = (params.get("source") || "").trim().toLowerCase();
  const search = (params.get("q") || "").trim().slice(0, 160);
  const beforeSeen = params.get("before_seen");
  const beforeLeadId = params.get("before_lead_id") || "";
  const minScore = Number(rawMinScore);
  const limit = Number(rawLimit);

  if (!["all", "new", "reviewed", "ignored"].includes(reviewStatus)) return json({ error: "invalid_review_status" }, 400);
  if (!/^\d+$/.test(rawMinScore) || !Number.isInteger(minScore) || minScore < 0 || minScore > 100) return json({ error: "invalid_min_score" }, 400);
  if (!/^\d+$/.test(rawLimit) || !Number.isInteger(limit) || limit < 1 || limit > 100) return json({ error: "invalid_limit" }, 400);
  if (beforeSeen !== null && (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(beforeSeen) || !/^[a-f0-9]{64}$/.test(beforeLeadId))) return json({ error: "invalid_cursor" }, 400);

  try {
    const sql = [
      "SELECT lead_id, title, description, url, source, domain, category, discovery_score,",
      "detected_price, published_at, age_hours, discovery_status,",
      "signals_json, product_json, review_status, first_seen_at, last_seen_at",
      "FROM discovery_leads",
      "WHERE (? = 'all' OR review_status = ?) AND discovery_score >= ?",
      "AND (? = '' OR lower(COALESCE(domain, source, '')) = ?)",
      "AND (? = '' OR lower(title || ' ' || COALESCE(description,'')) LIKE '%' || ? || '%')",
      "AND (? IS NULL OR last_seen_at < ? OR (last_seen_at = ? AND lead_id < ?))",
      "ORDER BY last_seen_at DESC, lead_id DESC LIMIT ?",
    ].join(" ");
    const result = await env.DB.prepare(sql).bind(
      reviewStatus, reviewStatus, minScore, source, source, search, search,
      beforeSeen, beforeSeen, beforeSeen, beforeLeadId, limit + 1,
    ).all();
    const rows = result.results || [];
    const hasMore = rows.length > limit;
    const leads = rows.slice(0, limit).map(row => {
      let signals = [], product = null;
      try { signals = JSON.parse(row.signals_json || "[]"); } catch {}
      try { product = row.product_json ? JSON.parse(row.product_json) : null; } catch {}
      return {...row, signals, product};
    });
    const last = leads[leads.length - 1];
    return json({
      leads, count: leads.length, review_status: reviewStatus, min_score: minScore,
      next_cursor: hasMore && last ? {seen:last.last_seen_at, lead_id:last.lead_id} : null,
      has_more: hasMore,
    });
  } catch {
    return json({ error: "discovery_leads_query_failed" }, 500);
  }
}
