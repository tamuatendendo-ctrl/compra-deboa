const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});
export async function onRequestGet({ request, env }) {
  const authorized = Boolean(env.ADMIN_TOKEN) && request.headers.get("authorization") === "Bearer " + env.ADMIN_TOKEN;
  return json({ authenticated: authorized }, authorized ? 200 : 401);
}
