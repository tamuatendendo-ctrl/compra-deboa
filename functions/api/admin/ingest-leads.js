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

function validLead(lead) {
  if (!lead || typeof lead !== "object" || Array.isArray(lead)) return false;
  if (typeof lead.lead_id !== "string" || !/^[a-f0-9]{64}$/.test(lead.lead_id)) return false;
  if (typeof lead.title !== "string" || !lead.title.trim() || lead.title.length > 500) return false;
  if (lead.description !== undefined && lead.description !== null &&
      (typeof lead.description !== "string" || lead.description.length > 2000)) return false;
  if (typeof lead.url !== "string" || lead.url.length > 2048) return false;
  try {
    const url = new URL(lead.url);
    if (url.protocol !== "https:" || url.username || url.password || (url.port && url.port !== "443")) return false;
  } catch {
    return false;
  }
  if (!Number.isInteger(lead.discovery_score) || lead.discovery_score < 0 || lead.discovery_score > 100) return false;
  if (lead.detected_price !== null && lead.detected_price !== undefined &&
      (typeof lead.detected_price !== "number" || !Number.isFinite(lead.detected_price) || lead.detected_price <= 0 || lead.detected_price > 100000000)) return false;
  if (lead.age_hours !== null && lead.age_hours !== undefined &&
      (typeof lead.age_hours !== "number" || !Number.isFinite(lead.age_hours) || lead.age_hours < 0)) return false;
  if (lead.published_at !== null && lead.published_at !== undefined &&
      (typeof lead.published_at !== "string" || lead.published_at.length > 80)) return false;
  if (typeof lead.status !== "string" || lead.status.length > 80) return false;
  if (lead.signals !== undefined &&
      (!Array.isArray(lead.signals) || lead.signals.length > 20 ||
       lead.signals.some(value => typeof value !== "string" || value.length > 80))) return false;
  if (lead.product !== undefined && lead.product !== null &&
      (typeof lead.product !== "object" || Array.isArray(lead.product) ||
       JSON.stringify(lead.product).length > 5000)) return false;
  for (const field of ["source", "domain", "category"]) {
    if (lead[field] !== undefined && lead[field] !== null &&
        (typeof lead[field] !== "string" || lead[field].length > 200)) return false;
  }
  return true;
}

export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  if (!body || !Array.isArray(body.leads) || body.leads.length < 1 || body.leads.length > 100) {
    return json({ error: "invalid_leads_batch" }, 400);
  }
  if (!body.leads.every(validLead)) return json({ error: "invalid_lead_record" }, 400);

  try {
    const sql = [
      "INSERT INTO discovery_leads",
      "(lead_id, title, description, url, source, domain, category, discovery_score,",
      "detected_price, published_at, age_hours, discovery_status,",
      "signals_json, product_json, first_seen_at, last_seen_at)",
      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'), datetime('now'))",
      "ON CONFLICT(lead_id) DO UPDATE SET",
      "title=excluded.title, description=excluded.description, url=excluded.url, source=excluded.source,",
      "domain=excluded.domain, category=excluded.category,",
      "discovery_score=excluded.discovery_score, detected_price=excluded.detected_price,",
      "published_at=excluded.published_at, age_hours=excluded.age_hours,",
      "discovery_status=excluded.discovery_status, signals_json=excluded.signals_json,",
      "product_json=excluded.product_json, last_seen_at=datetime('now')",
    ].join(" ");
    const statements = body.leads.map(lead => env.DB.prepare(sql).bind(
      lead.lead_id, lead.title.trim(), lead.description || null, lead.url, lead.source || null,
      lead.domain || null, lead.category || "outros", lead.discovery_score,
      lead.detected_price ?? null, lead.published_at || null, lead.age_hours ?? null,
      lead.status, JSON.stringify(lead.signals || []),
      lead.product ? JSON.stringify(lead.product) : null,
    ));
    await env.DB.batch(statements);
    return json({ accepted: body.leads.length, review_status_preserved: true, published: 0 });
  } catch {
    return json({ error: "lead_ingestion_failed" }, 500);
  }
}
