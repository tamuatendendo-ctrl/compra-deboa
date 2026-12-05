import { adminTokenAuthorized } from "../../../lib/admin_auth.js";
import { adminHostAllowed } from "../../../lib/admin_access.js";

const json = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

const MARKETPLACES = {
  amazon: ["amazon.com.br", "www.amazon.com.br"],
  "mercado-livre": ["mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"],
  shopee: ["shopee.com.br", "www.shopee.com.br"],
};

function identifyProductUrl(value) {
  let url;
  try { url = new URL(value); } catch { return null; }
  if (url.protocol !== "https:" || url.username || url.password) return null;
  const host = url.hostname.toLowerCase();
  const marketplace = Object.keys(MARKETPLACES).find(key => MARKETPLACES[key].includes(host));
  if (!marketplace) return null;

  let externalId = "";
  if (marketplace === "amazon") {
    externalId = (url.pathname.match(/\/(?:dp|gp\/product)\/([A-Z0-9]{10})(?:[/?]|$)/i) || [])[1] || "";
  } else if (marketplace === "mercado-livre") {
    externalId = (decodeURIComponent(url.pathname).match(/(?:^|[/_-])(MLBU?\d{6,})(?:[/?._-]|$)/i) || [])[1] || "";
    const filters = url.searchParams.get("pdp_filters") || "";
    const item = filters.match(/item_id\s*:?\s*(MLB-?\d{6,})/i);
    const wid = url.searchParams.get("wid") || "";
    externalId = item?.[1] || wid || externalId;
    externalId = externalId.toUpperCase().replace("-", "");
  } else {
    const match = decodeURIComponent(url.pathname).match(/(?:\/product\/\d+\/(\d+)|-i\.\d+\.(\d+))(?:[/?]|$)/i);
    externalId = match?.[1] || match?.[2] || "";
  }
  if (!externalId) return null;
  return { url, marketplace, externalId };
}

function decodeHtml(value) {
  return String(value || "")
    .replace(/&amp;/gi, "&").replace(/&quot;/gi, '"').replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, "<").replace(/&gt;/gi, ">").replace(/&#(\d+);/g, (_, n) => String.fromCodePoint(Number(n)))
    .replace(/&#x([0-9a-f]+);/gi, (_, n) => String.fromCodePoint(parseInt(n, 16)));
}
function clean(value) {
  return decodeHtml(String(value || "").replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim()).slice(0, 1000);
}
function metaContent(html, key) {
  const tags = html.match(/<meta\b[^>]*>/gi) || [];
  for (const tag of tags) {
    const attrs = {};
    for (const match of tag.matchAll(/([a-z:-]+)\\s*=\\s*(?:"([^"]*)"|'([^']*)')/gi)) {
      attrs[match[1].toLowerCase()] = match[2] ?? match[3] ?? "";
    }
    const identity = (attrs.property || attrs.name || attrs.itemprop || "").toLowerCase();
    if (identity === key.toLowerCase()) return clean(attrs.content || "");
  }
  return "";
}
function structuredProduct(html) {
  const scripts = html.match(/<script\b[^>]*type\s*=\s*["']application\/ld\+json["'][^>]*>[\s\S]*?<\/script>/gi) || [];
  for (const script of scripts) {
    const raw = script.replace(/^.*?>/s, "").replace(/<\/script>$/i, "");
    try {
      const parsed = JSON.parse(raw);
      const queue = Array.isArray(parsed) ? [...parsed] : [parsed];
      while (queue.length) {
        const item = queue.shift();
        if (!item || typeof item !== "object") continue;
        if (Array.isArray(item)) { queue.push(...item); continue; }
        if (item["@graph"]) queue.push(...(Array.isArray(item["@graph"]) ? item["@graph"] : [item["@graph"]]));
        const types = Array.isArray(item["@type"]) ? item["@type"] : [item["@type"]];
        if (types.some(type => String(type).toLowerCase() === "product")) return item;
      }
    } catch {}
  }
  return null;
}
function scalarPrice(value) {
  const n = Number(String(value ?? "").replace(",", "."));
  return Number.isFinite(n) && n > 0 && n < 100000000 ? Number(n.toFixed(2)) : null;
}

export async function onRequestPost({ request, env }) {
  if (!adminHostAllowed(request, env)) return json({ error: "preview_only" }, 403);
  if (!adminTokenAuthorized(request, env)) return json({ error: "unauthorized" }, 401);
  let body;
  try { body = await request.json(); } catch { return json({ error: "invalid_json" }, 400); }
  const identified = identifyProductUrl(String(body?.url || "").trim());
  if (!identified) return json({ error: "unsupported_or_invalid_product_url" }, 400);

  let currentUrl = identified.url;
  let response;
  try {
    for (let attempt = 0; attempt < 6; attempt++) {
      response = await fetch(currentUrl.toString(), {
        method: "GET",
        redirect: "manual",
        headers: {
          "user-agent": "Mozilla/5.0 (compatible; CompraDeBoaProductLookup/1.0)",
          "accept": "text/html,application/xhtml+xml",
        },
        signal: AbortSignal.timeout(10000),
      });
      if (![301, 302, 303, 307, 308].includes(response.status)) break;
      const location = response.headers.get("location");
      if (!location || attempt === 5) break;
      const next = new URL(location, currentUrl);
      if (next.protocol !== "https:" || !MARKETPLACES[identified.marketplace].includes(next.hostname.toLowerCase())) {
        return json({ error: "redirect_outside_marketplace" }, 422);
      }
      currentUrl = next;
    }
    if (!response || !response.ok) {
      return json({
        resolved: true, marketplace: identified.marketplace, external_id: identified.externalId,
        product_url: identified.url.toString(), metadata_available: false,
        warning: "A página bloqueou ou não disponibilizou os metadados. ID e marketplace foram identificados pela URL.",
      });
    }
    const type = response.headers.get("content-type") || "";
    if (!type.includes("text/html")) {
      return json({
        resolved: true, marketplace: identified.marketplace, external_id: identified.externalId,
        product_url: identified.url.toString(), metadata_available: false,
        warning: "A página não retornou HTML legível. ID e marketplace foram identificados pela URL.",
      });
    }
    const html = (await response.text()).slice(0, 2_000_000);
    const product = structuredProduct(html);
    const offers = product?.offers;
    const offer = Array.isArray(offers) ? offers[0] : offers;
    const title = metaContent(html, "og:title") || clean(product?.name) || metaContent(html, "twitter:title");
    const image = metaContent(html, "og:image") || (typeof product?.image === "string" ? product.image : Array.isArray(product?.image) ? product.image[0] : clean(product?.image?.url));
    const currentPrice = scalarPrice(metaContent(html, "product:price:amount") || metaContent(html, "og:price:amount") || offer?.price || offer?.lowPrice);
    const description = metaContent(html, "og:description") || clean(product?.description);
    const brand = clean(product?.brand?.name || product?.brand);
    const seller = clean(offer?.seller?.name || "");
    return json({
      resolved: true, marketplace: identified.marketplace, external_id: identified.externalId,
      product_url: identified.url.toString(), title, image_url: image, current_price: currentPrice,
      description, brand, seller, metadata_available: Boolean(title || image || currentPrice),
      fields_found: { title: Boolean(title), image: Boolean(image), current_price: currentPrice !== null },
      warning: title || image || currentPrice ? null : "O marketplace não disponibilizou metadados do produto. Confira o anúncio e preencha os campos manualmente.",
    });
  } catch (error) {
    return json({
      resolved: true, marketplace: identified.marketplace, external_id: identified.externalId,
      product_url: identified.url.toString(), metadata_available: false,
      warning: "Não foi possível consultar os metadados agora. ID e marketplace foram identificados pela URL.",
      detail: String(error?.message || "fetch_failed").slice(0, 120),
    });
  }
}
