import { adminHostAllowed } from "../../../../lib/admin_access.js";
const json = (data, status = 200, headers = {}) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...headers },
});
const COOKIE = "garimpeiro_session";
async function digest(value) {
  const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(bytes)].map(value => value.toString(16).padStart(2, "0")).join("");
}
function cookieValue(request) {
  const cookie = request.headers.get("cookie") || "";
  const match = cookie.split(";").map(part => part.trim()).find(part => part.startsWith(COOKIE + "="));
  return match ? match.slice(COOKIE.length + 1) : "";
}
export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "admin_host_disabled" }, 403);
  const session = cookieValue(request);
  if (session && env.DB) await env.DB.prepare("DELETE FROM admin_sessions WHERE session_hash = ?").bind(await digest(session)).run();
  return json({ authenticated: false }, 200, {
    "set-cookie": COOKIE + "=; Max-Age=0; Path=/api/admin; HttpOnly; Secure; SameSite=Strict",
  });
}
