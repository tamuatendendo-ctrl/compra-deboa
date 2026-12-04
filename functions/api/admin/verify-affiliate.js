import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";
const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

const DESTINATION_HOSTS = {
  amazon: new Set(["amazon.com.br", "www.amazon.com.br"]),
  "mercado-livre": new Set(["mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"]),
  shopee: new Set(["shopee.com.br", "www.shopee.com.br"]),
};

const SHORT_HOSTS = {
  amazon: new Set(["link.amazon", "amzn.to", "amazon.com.br", "www.amazon.com.br"]),
  "mercado-livre": new Set(["meli.la", "mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"]),
  shopee: new Set(["s.shopee.com.br", "shopee.com.br", "www.shopee.com.br"]),
};

export function destinationId(marketplace, value) {
  let url;
  try {
    url = new URL(value);
    if (url.protocol !== "https:") return null;
    const host = url.hostname.toLowerCase();
    // Malformed percent-encoding must fail closed rather than throw out of the handler.
    let path;
    try { path = decodeURIComponent(url.pathname); } catch { return null; }

    if (marketplace === "amazon" && DESTINATION_HOSTS.amazon.has(host)) {
      return path.match(/(?:^|[/])(?:dp|gp[/]product)[/]([A-Z0-9]{10})(?:[/?]|$)/i)?.[1]?.toUpperCase() || null;
    }
    if (marketplace === "mercado-livre" && DESTINATION_HOSTS["mercado-livre"].has(host)) {
      return path.match(/(?:^|[/_-])(MLB-?\d{6,})(?:[/?._-]|$)/i)?.[1]?.toUpperCase().replace("-", "") || null;
    }
    if (marketplace === "shopee" && DESTINATION_HOSTS.shopee.has(host)) {
      return path.match(/(?:^|[/])product[/]\d+[/](\d+)(?:[/?]|$)/)?.[1] ||
        path.match(/-i[.]\d+[.](\d+)(?:[/?]|$)/)?.[1] || null;
    }
    return null;
  } catch {
    return null;
  }
}

function socialPageProductId(html, expectedIds) {
  const expected = new Set(expectedIds.map(value => String(value || "").toUpperCase()));
  const hrefs = [...String(html || "").matchAll(/href\s*=\s*["']([^"']+)["']/gi)]
    .map(match => match[1].replace(/&amp;/g, "&").replace(/\\\//g, "/"));
  for (const href of hrefs) {
    try {
      const url = new URL(href, "https://www.mercadolivre.com.br");
      if (!DESTINATION_HOSTS["mercado-livre"].has(url.hostname.toLowerCase())) continue;
      const pathId = destinationId("mercado-livre", url.toString());
      if (pathId && expected.has(pathId)) return pathId;
      const wid = (url.searchParams.get("wid") || "").toUpperCase();
      if (wid && expected.has(wid)) return wid;
      const filters = url.searchParams.get("pdp_filters") || "";
      const itemId = filters.match(/item_id:?\s*(MLB-?\d{6,})/i)?.[1]?.toUpperCase().replace("-", "");
      if (itemId && expected.has(itemId)) return itemId;
    } catch {}
  }
  return null;
}

function previewOnly(request, env) {
  try { const hostname=new URL(request.url).hostname.toLowerCase();
    const isPreview=hostname.endsWith(".compra-deboa.pages.dev")&&hostname!=="compra-deboa.pages.dev";
    const isProduction=hostname==="compradeboa.com"&&env?.GARIMPEIRO_PRODUCTION_ENABLED==="true";
    return isPreview||isProduction;
  } catch { return false; }
}

function authorized(request, env) { return adminTokenAuthorized(request, env); }

export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  const linkId = Number(body?.link_id);
  if (!Number.isSafeInteger(linkId) || linkId <= 0) return json({ error: "invalid_link_id" }, 400);

  const row = await env.DB.prepare(`
    SELECT al.id, al.product_key, al.marketplace, al.external_id, al.affiliate_url, al.verification_status, al.affiliate_owner_confirmed, p.external_id AS catalog_external_id
    FROM affiliate_links al JOIN products p ON p.product_key=al.product_key WHERE al.id = ?
  `).bind(linkId).first();
  if (!row) return json({ error: "link_not_found" }, 404);
  if (row.verification_status === "revoked" || row.verification_status === "invalid") {
    return json({ error: "link_not_eligible", status: row.verification_status }, 409);
  }
  const wasVerified = row.verification_status === "verified";
  if (!row.external_id) return json({ status: "pending", reason: "external_id_unconfirmed" }, 200);

  let source;
  try { source = new URL(row.affiliate_url); } catch { return json({ status: "pending", reason: "malformed_url" }, 200); }
  const shortHosts = SHORT_HOSTS[row.marketplace];
  const destinationHosts = DESTINATION_HOSTS[row.marketplace];
  if (source.protocol !== "https:" || !shortHosts?.has(source.hostname.toLowerCase())) {
    return json({ status: "pending", reason: "affiliate_host_not_allowlisted" }, 200);
  }

  if (Number(row.affiliate_owner_confirmed) !== 1) return json({ status: "pending", reason: "affiliate_account_not_confirmed" }, 200);

  try {
    let currentUrl = source;
    let response;
    for (let hop = 0; hop < 6; hop++) {
      const allowedHosts = new Set([...shortHosts, ...destinationHosts]);
      if (currentUrl.protocol !== "https:" || !allowedHosts.has(currentUrl.hostname.toLowerCase())) {
        return json({ status: "pending", reason: "redirect_host_not_allowlisted" }, 200);
      }
      response = await fetch(currentUrl.toString(), {
        method: "GET",
        redirect: "manual",
        headers: { "user-agent": "Mozilla/5.0 (compatible; CompraDeBoaAffiliateVerifier/1.0)", "accept": "text/html,application/xhtml+xml" },
        signal: AbortSignal.timeout(10000),
      });
      if (![301, 302, 303, 307, 308].includes(response.status)) break;
      const location = response.headers.get("location");
      if (!location || hop === 5) {
        return json({ status: "pending", reason: "redirect_limit_or_missing_location" }, 200);
      }
      currentUrl = new URL(location, currentUrl);
    }

    if (!response) return json({ status: "pending", reason: "redirect_resolution_failed" }, 200);
    if (response.status >= 400) {
      return json({ status: "pending", reason: "destination_http_error", http_status: response.status }, 200);
    }
    let actualId = destinationId(row.marketplace, currentUrl.toString());
    const expectedIds = [...new Set([row.external_id, row.catalog_external_id].filter(Boolean).map(value => String(value).toUpperCase()))];
    if (!actualId && row.marketplace === "mercado-livre" &&
        DESTINATION_HOSTS["mercado-livre"].has(currentUrl.hostname.toLowerCase()) &&
        /^\/social\//i.test(currentUrl.pathname)) {
      const html = (await response.text()).slice(0, 2_000_000);
      actualId = socialPageProductId(html, expectedIds);
      if (!actualId) return json({ status: "pending", reason: "affiliate_social_product_not_found", http_status: response.status }, 200);
    }
    if (!actualId) {
      return json({ status: "pending", reason: "destination_unrecognized", http_status: response.status }, 200);
    }
    if (!expectedIds.includes(actualId.toUpperCase())) {
      const changed = await env.DB.prepare(`
        UPDATE affiliate_links SET verification_status='invalid', updated_at=datetime('now')
        WHERE id=? AND marketplace=? AND external_id=? AND verification_status IN ('pending', 'verified')
      `).bind(linkId, row.marketplace, row.external_id).run();
      if (!changed.meta?.changes) {
        return json({ status: "pending", reason: "link_state_changed_during_verification" }, 409);
      }
      return json({ status: "invalid", reason: "product_id_mismatch", expected_id: row.external_id, actual_id: actualId }, 200);
    }

    const updated = await env.DB.prepare(`
      UPDATE affiliate_links
      SET verification_status='verified', verified_at=datetime('now'), updated_at=datetime('now')
      WHERE id=? AND marketplace=? AND external_id=? AND verification_status IN ('pending', 'verified')
    `).bind(linkId, row.marketplace, row.external_id).run();
    if (!updated.meta?.changes) return json({ status: "pending", reason: "link_state_changed_during_verification" }, 409);
    await env.DB.prepare("UPDATE marketplace_match_tasks SET status='verified',updated_at=datetime('now') WHERE candidate_product_key=? AND marketplace=?").bind(row.product_key,row.marketplace).run();
    await env.DB.prepare("UPDATE offers SET status='candidate',updated_at=datetime('now') WHERE product_key=? AND status='pending_affiliate'").bind(row.product_key).run();
    return json({ status: "verified", product_id: actualId, revalidated: wasVerified });
  } catch {
    return json({ status: "pending", reason: "redirect_resolution_failed" }, 200);
  }
}
