import { normalizedAdminToken } from "../../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../../lib/admin_access.js";
const json = (data, status = 200, headers = {}) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
});
const COOKIE = "garimpeiro_session";
const SESSION_SECONDS = 7 * 24 * 60 * 60;
const hex = (bytes) => [...new Uint8Array(bytes)].map(value => value.toString(16).padStart(2, "0")).join("");
async function digest(value) {
  return hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value)));
}
function previewOnly(request, env) {
    try { const hostname=new URL(request.url).hostname.toLowerCase();
      return (hostname.endsWith(".compra-deboa.pages.dev")&&hostname!=="compra-deboa.pages.dev")||
        (hostname==="compradeboa.com"&&env?.GARIMPEIRO_PRODUCTION_ENABLED==="true");
    } catch { return false; }
  }
export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  const adminToken = normalizedAdminToken(env);
  if (!adminToken || !env.DB) return json({ error: "session_service_unavailable" }, 503);
  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  if (typeof body.token !== "string" || body.token.trim() !== adminToken) return json({ error: "unauthorized" }, 401);
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  const session = hex(bytes);
  const sessionHash = await digest(session);
  await env.DB.prepare("DELETE FROM admin_sessions WHERE expires_at <= datetime('now')").run();
  await env.DB.prepare("INSERT INTO admin_sessions(session_hash, expires_at) VALUES(?, datetime('now', '+7 days'))").bind(sessionHash).run();
  return json({ authenticated: true, expires_in: SESSION_SECONDS }, 200, {
    "set-cookie": COOKIE + "=" + session + "; Max-Age=" + SESSION_SECONDS + "; Path=/api/admin; HttpOnly; Secure; SameSite=Strict",
  });
}
