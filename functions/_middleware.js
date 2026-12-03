import { normalizedAdminToken } from "../lib/admin_auth.js";
async function digest(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(bytes)].map(value => value.toString(16).padStart(2, "0")).join("");
}
function cookieValue(request, name) {
  const cookie = request.headers.get("cookie") || "";
  const match = cookie.split(";").map(part => part.trim()).find(part => part.startsWith(name + "="));
  return match ? match.slice(name.length + 1) : "";
}
export async function onRequest({ request, next, env }) {
  const url = new URL(request.url);
  if (url.hostname === "compra-deboa.pages.dev") {
    url.hostname = "compradeboa.com";
    return Response.redirect(url.toString(), 301);
  }
  if (url.hostname === "www.compradeboa.com") {
    url.hostname = "compradeboa.com";
    return Response.redirect(url.toString(), 301);
  }
  if (url.pathname.startsWith("/api/admin/") &&
      url.pathname !== "/api/admin/session/login" &&
      url.pathname !== "/api/admin/session/logout") {
    const session = cookieValue(request, "garimpeiro_session");
    const adminToken = normalizedAdminToken(env);
    if (session && env.DB && adminToken) {
      try {
        const sessionHash = await digest(session);
        const valid = await env.DB.prepare(
          "SELECT session_hash FROM admin_sessions WHERE session_hash = ? AND expires_at > datetime('now') LIMIT 1"
        ).bind(sessionHash).first();
        if (valid) {
          const headers = new Headers(request.headers);
          headers.set("authorization", "Bearer " + adminToken);
          request = new Request(request, { headers });
        }
      } catch {
        // Fail closed; protected endpoints reject requests without a valid session.
      }
    }
  }
  return next(request);
}
