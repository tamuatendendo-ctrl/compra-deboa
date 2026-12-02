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

function authorized(request, env) {
  return Boolean(env.ADMIN_TOKEN) &&
    request.headers.get("authorization") === "Bearer " + env.ADMIN_TOKEN;
}

export async function onRequestGet({ request, env }) {
  if (!previewOnly(request)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  const params = new URL(request.url).searchParams;
  const reviewStatus = params.get("review_status") || "new";
  const rawMinScore = params.get("min_score") || "0";
  const rawLimit = params.get("limit") || "100";
  const rawAfterScore = params.get("after_score");
  const afterLeadId = params.get("after_lead_id") || "";
  const minScore = Number(rawMinScore);
  const limit = Number(rawLimit);
  const afterScore = rawAfterScore === null ? null : Number(rawAfterScore);

  if (!["all", "new", "reviewed", "ignored"].includes(reviewStatus)) return json({ error: "invalid_review_status" }, 400);
  if (!/^\d+$/.test(rawMinScore) || !Number.isInteger(minScore) || minScore < 0 || minScore > 100) return json({ error: "invalid_min_score" }, 400);
  if (!/^\d+$/.test(rawLimit) || !Number.isInteger(limit) || limit < 1 || limit > 100) return json({ error: "invalid_limit" }, 400);
  if (rawAfterScore !== null && (!/^\d+$/.test(rawAfterScore) || !Number.isInteger(afterScore) || afterScore < 0 || afterScore > 100 || !/^[a-f0-9]{64}$/.test(afterLeadId))) {
    return json({ error: "invalid_cursor" }, 400);
  }

  try {
    const sql = [
      "SELECT lead_id, title, description, url, source, domain, category, discovery_score,",
      "detected_price, published_at, age_hours, discovery_status,",
      "signals_json, product_json, review_status, first_seen_at, last_seen_at",
      "FROM discovery_leads",
      "WHERE (? = 'all' OR review_status = ?) AND discovery_score >= ?",
      "AND (? IS NULL OR discovery_score < ? OR (discovery_score = ? AND lead_id > ?))",
      "ORDER BY discovery_score DESC, lead_id ASC LIMIT ?",
    ].join(" ");
    const result = await env.DB.prepare(sql).bind(
      reviewStatus, reviewStatus, minScore,
      afterScore, afterScore, afterScore, afterLeadId, limit + 1,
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
      leads,
      count: leads.length,
      review_status: reviewStatus,
      min_score: minScore,
      next_cursor: hasMore && last ? {score:last.discovery_score, lead_id:last.lead_id} : null,
      has_more: hasMore,
    });
  } catch {
    return json({ error: "discovery_leads_query_failed" }, 500);
  }
}
