const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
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
export async function onRequestGet({ request, env }) {
  const session = cookieValue(request);
  if (!session || !env.DB || !env.ADMIN_TOKEN) return json({ authenticated: false }, 401);
  try {
    const sessionHash = await digest(session);
    const valid = await env.DB.prepare(
      "SELECT session_hash FROM admin_sessions WHERE session_hash = ? AND expires_at > datetime('now') LIMIT 1"
    ).bind(sessionHash).first();
    return valid ? json({ authenticated: true }) : json({ authenticated: false }, 401);
  } catch {
    return json({ authenticated: false }, 503);
  }
}
