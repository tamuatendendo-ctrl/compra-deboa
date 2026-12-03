import { adminHostAllowed } from "../../../lib/admin_access.js";
const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

function previewOnly(request, env) {
  try { const hostname=new URL(request.url).hostname.toLowerCase();
    const isPreview=hostname.endsWith(".compra-deboa.pages.dev")&&hostname!=="compra-deboa.pages.dev";
    const isProduction=hostname==="compradeboa.com"&&env?.GARIMPEIRO_PRODUCTION_ENABLED==="true";
    return isPreview||isProduction;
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
  const rawDays = params.get("days") || "30";
  const days = Number(rawDays);
  if (!/^\d+$/.test(rawDays) || !Number.isInteger(days) || days < 1 || days > 365) {
    return json({ error: "invalid_days" }, 400);
  }

  try {
    const result = await env.DB.prepare([
      "SELECT COALESCE(domain, 'desconhecida') AS domain,",
      "COUNT(*) AS leads_total,",
      "ROUND(AVG(discovery_score), 1) AS average_score,",
      "SUM(CASE WHEN discovery_score >= 75 THEN 1 ELSE 0 END) AS high_priority_count,",
      "SUM(CASE WHEN review_status = 'reviewed' THEN 1 ELSE 0 END) AS reviewed_count,",
      "SUM(CASE WHEN review_status = 'ignored' THEN 1 ELSE 0 END) AS ignored_count,",
      "MAX(last_seen_at) AS last_seen_at",
      "FROM discovery_leads",
      "WHERE last_seen_at >= datetime('now', ?)",
      "GROUP BY domain ORDER BY average_score DESC, leads_total DESC LIMIT 50",
    ].join(" ")).bind("-" + days + " days").all();
    return json({days, sources:result.results || []});
  } catch {
    return json({error:"source_performance_query_failed"},500);
  }
}
