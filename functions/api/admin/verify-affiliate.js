const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

const DESTINATION_HOSTS = {\n  amazon: new Set(["amazon.com.br", "www.amazon.com.br"]),\n  "mercado-livre": new Set(["mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"]),\n  shopee: new Set(["shopee.com.br", "www.shopee.com.br"]),\n};\n\nconst SHORT_HOSTS = {
  amazon: new Set(["link.amazon", "amzn.to", "amazon.com.br", "www.amazon.com.br"]),
  "mercado-livre": new Set(["meli.la", "mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"]),
  shopee: new Set(["s.shopee.com.br", "shopee.com.br", "www.shopee.com.br"]),
};

function destinationId(marketplace, value) {
  let url;
  try { url = new URL(value); } catch { return null; }
  if (url.protocol !== "https:") return null;
  const host = url.hostname.toLowerCase();
  const path = decodeURIComponent(url.pathname);

  if (marketplace === "amazon" && ["amazon.com.br", "www.amazon.com.br"].includes(host)) {
    return path.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})(?:[/?]|$)/i)?.[1]?.toUpperCase() || null;
  }
  if (marketplace === "mercado-livre" &&
      ["mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"].includes(host)) {
    return path.match(/(?:^|[/_-])(MLB-?\d{6,})(?:[/?._-]|$)/i)?.[1]?.toUpperCase().replace("-", "") || null;
  }
  if (marketplace === "shopee" && ["shopee.com.br", "www.shopee.com.br"].includes(host)) {
    return path.match(/\/product\/\d+\/(\d+)(?:[/?]|$)/)?.[1] ||
      path.match(/-i\.\d+\.(\d+)(?:[/?]|$)/)?.[1] || null;
  }
  return null;
}

function authorized(request, env) {
  return Boolean(env.ADMIN_TOKEN) &&
    request.headers.get("authorization") === `Bearer ${env.ADMIN_TOKEN}`;
}

export async function onRequestPost({ request, env }) {
  if (!authorized(request, env)) return json({ error: "unauthorized" }, 401);
  if (!env.DB) return json({ error: "database_unavailable" }, 503);

  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  const linkId = Number(body?.link_id);
  if (!Number.isSafeInteger(linkId) || linkId <= 0) return json({ error: "invalid_link_id" }, 400);

  const row = await env.DB.prepare(`
    SELECT al.id, al.marketplace, al.external_id, al.affiliate_url, al.verification_status
    FROM affiliate_links al WHERE al.id = ?
  `).bind(linkId).first();
  if (!row) return json({ error: "link_not_found" }, 404);
  if (row.verification_status === "revoked" || row.verification_status === "invalid") {
    return json({ error: "link_not_eligible", status: row.verification_status }, 409);
  }
  if (!row.external_id) return json({ status: "pending", reason: "external_id_unconfirmed" }, 200);

  let source;
  try { source = new URL(row.affiliate_url); } catch { return json({ status: "invalid", reason: "malformed_url" }, 200); }
  if (source.protocol !== "https:" || !SHORT_HOSTS[row.marketplace]?.has(source.hostname.toLowerCase())) {
    return json({ status: "pending", reason: "affiliate_host_not_allowlisted" }, 200);
  }

  try {
    let currentUrl = source;
    let response;
    for (let hop = 0; hop < 6; hop++) {
      const allowedHosts = new Set([
        ...SHORT_HOSTS[row.marketplace],
        ...DESTINATION_HOSTS[row.marketplace],
      ]);
      if (currentUrl.protocol !== "https:" || !allowedHosts.has(currentUrl.hostname.toLowerCase())) {
        return json({ status: "pending", reason: "redirect_host_not_allowlisted" }, 200);
      }
      response = await fetch(currentUrl.toString(), {
        method: "GET",
        redirect: "manual",
        headers: { "user-agent": "CompraDeBoaAffiliateVerifier/1.0", "range": "bytes=0-0" },
        signal: AbortSignal.timeout(10000),
      });
      if (![301, 302, 303, 307, 308].includes(response.status)) break;
      const location = response.headers.get("location");
      if (!location || hop === 5) return json({ status: "pending", reason: "redirect_limit_or_missing_location" }, 200);
      currentUrl = new URL(location, currentUrl);
    }
    const finalUrl = currentUrl.toString();
    const actualId = destinationId(row.marketplace, finalUrl);
    if (!actualId) return json({ status: "pending", reason: "destination_unrecognized", http_status: response.status }, 200);
    if (actualId.toLowerCase() !== String(row.external_id).toLowerCase()) {
      await env.DB.prepare(`
        UPDATE affiliate_links SET verification_status='invalid', updated_at=datetime('now')
        WHERE id=? AND verification_status='pending'
      `).bind(linkId).run();
      return json({ status: "invalid", reason: "product_id_mismatch", expected_id: row.external_id, actual_id: actualId }, 200);
    }
    if (response.status >= 400) {
      return json({ status: "pending", reason: "destination_http_error", http_status: response.status }, 200);
    }
    const updated = await env.DB.prepare(`
      UPDATE affiliate_links
      SET verification_status='verified', verified_at=datetime('now'), updated_at=datetime('now')
      WHERE id=? AND marketplace=? AND external_id=? AND verification_status='pending'
    `).bind(linkId, row.marketplace, row.external_id).run();
    if (!updated.meta?.changes) return json({ status: "pending", reason: "link_state_changed_during_verification" }, 409);
    return json({ status: "verified", product_id: actualId });
  } catch {
    return json({ status: "pending", reason: "redirect_resolution_failed" }, 200);
  }
}
