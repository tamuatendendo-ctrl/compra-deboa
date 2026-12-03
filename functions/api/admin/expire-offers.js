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
    request.headers.get("authorization") === `Bearer ${env.ADMIN_TOKEN}`;
}

// Expira apenas ofertas publicadas com prazo definido e vencido.
// Não aprova, publica ou altera links afiliados.
export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  try {
    const result = await env.DB.prepare(`
      UPDATE offers
      SET status = 'expired', updated_at = datetime('now')
      WHERE status = 'published'
        AND expires_at IS NOT NULL
        AND datetime(expires_at) <= datetime('now')
    `).run();

    return json({
      expired: result.meta?.changes ?? 0,
      note: "Somente ofertas publicadas com prazo vencido foram expiradas.",
    });
  } catch {
    return json({ error: "expiration_failed" }, 500);
  }
}
