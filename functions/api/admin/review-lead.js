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

export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  if (!body || typeof body.lead_id !== "string" || !/^[a-f0-9]{64}$/.test(body.lead_id)) {
    return json({ error: "invalid_lead_id" }, 400);
  }
  if (!["new", "reviewed", "ignored"].includes(body.review_status)) {
    return json({ error: "invalid_review_status" }, 400);
  }

  try {
    const result = await env.DB.prepare(
      "UPDATE discovery_leads SET review_status = ? WHERE lead_id = ?"
    ).bind(body.review_status, body.lead_id).run();
    if (!result.meta || result.meta.changes === 0) return json({ error: "lead_not_found" }, 404);
    return json({ lead_id: body.lead_id, review_status: body.review_status, updated: true });
  } catch {
    return json({ error: "lead_review_update_failed" }, 500);
  }
}
