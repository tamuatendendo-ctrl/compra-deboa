function configuredAdminTokens(env) {
  return [...new Set([env?.ADMIN_TOKEN, env?.GARIMPEIRO_ADMIN_TOKEN]
    .filter(value => typeof value === "string")
    .map(value => value.trim())
    .filter(Boolean))];
}

export function adminTokenAuthorized(request, env) {
  const supplied = request.headers.get("authorization") || "";
  return configuredAdminTokens(env).some(token => supplied === `Bearer ${token}`);
}

export function adminTokenMatches(value, env) {
  return typeof value === "string" && configuredAdminTokens(env).includes(value.trim());
}

export function normalizedAdminToken(env) {
  return configuredAdminTokens(env)[0] || "";
}
