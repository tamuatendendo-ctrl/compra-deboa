export function adminHostAllowed(request, env) {
  try {
    const hostname = new URL(request.url).hostname.toLowerCase();
    const preview = hostname.endsWith(".compra-deboa.pages.dev") && hostname !== "compra-deboa.pages.dev";
    const production = hostname === "compradeboa.com" && env?.GARIMPEIRO_PRODUCTION_ENABLED === "true";
    return preview || production;
  } catch {
    return false;
  }
}
