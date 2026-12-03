export function adminTokenAuthorized(request, env) {
  const expected = typeof env?.ADMIN_TOKEN === "string" ? env.ADMIN_TOKEN.trim() : "";
  const supplied = request.headers.get("authorization") || "";
  return Boolean(expected) && supplied === `Bearer ${expected}`;
}

export function normalizedAdminToken(env) {
  return typeof env?.ADMIN_TOKEN === "string" ? env.ADMIN_TOKEN.trim() : "";
}
