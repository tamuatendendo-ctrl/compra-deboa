"""Pesquisa feeds RSS públicos e extrai dados estruturados de páginas autorizadas."""
from __future__ import annotations
import ipaddress, json, os, re, socket, urllib.error, urllib.parse, urllib.request, urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urlsplit

USER_AGENT = "CompraDeBoa-Garimpeiro/1.0 (+https://compradeboa.com)"
DEFAULT_QUERIES = [
    '"oferta" OR "promoção" eletrônicos Brasil',
    '"oferta do dia" tecnologia Brasil',
    'site:pelando.com.br oferta',
    'site:promobit.com.br oferta',
    'desconto notebook OR celular OR periférico Brasil',
]
SEARCH_RSS = "https://news.google.com/rss/search?q={query}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
MARKETPLACE_HOSTS = {
    "amazon": ("amazon.com.br", "www.amazon.com.br"),
    "mercado-livre": ("mercadolivre.com.br", "www.mercadolivre.com.br", "produto.mercadolivre.com.br"),
    "shopee": ("shopee.com.br", "www.shopee.com.br"),
}
PRICE_RE = re.compile(r"(?:R\$\s*)?(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d{1,3}(?:\.\d{3})*,\d{2}|\d+\.\d{1,2}|\d+)")

class DiscoveryResult:
    def __init__(self):
        self.leads, self.observations, self.errors = [], [], []
        self.feeds_read = self.entries_seen = self.pages_fetched = self.pages_skipped = 0

def host_allowed(host, allowed):
    host = (host or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in allowed)

def public_host(host):
    try:
        return ipaddress.ip_address(host.strip("[]")).is_global
    except ValueError:
        try:
            addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            return bool(addresses) and all(ipaddress.ip_address(x[4][0]).is_global for x in addresses)
        except OSError:
            return False

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed):
        super().__init__()
        self.allowed = allowed
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        p = urlsplit(newurl)
        if p.scheme != "https" or not p.hostname or not host_allowed(p.hostname, self.allowed) or not public_host(p.hostname):
            raise urllib.error.URLError("redirect bloqueado por política de domínio/HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def safe_fetch(url, allowed, timeout=12, max_bytes=2_000_000):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname or not host_allowed(p.hostname, allowed) or not public_host(p.hostname):
        raise ValueError("URL fora da allowlist HTTPS ou host não público")
    opener = urllib.request.build_opener(SafeRedirect(allowed))
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/rss+xml,application/xml"})
    with opener.open(req, timeout=timeout) as response:
        final = urlsplit(response.geturl())
        if final.scheme != "https" or not final.hostname or not host_allowed(final.hostname, allowed):
            raise ValueError("destino final fora da allowlist")
        data = response.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise ValueError("resposta excede limite")
        return data, response.geturl()

def parse_brl_price(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(float(value), 2) if value > 0 else None
    if not isinstance(value, str):
        return None
    match = PRICE_RE.search(unescape(value).replace("\xa0", " "))
    if not match:
        return None
    raw = match.group(1)
    if "," in raw:
        normalized = raw.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", raw):
        normalized = raw.replace(".", "")
    else:
        normalized = raw
    try:
        price = float(normalized)
    except ValueError:
        return None
    return round(price, 2) if price > 0 else None
def walk_json(value):
    if isinstance(value, dict):
        yield value
        for child in value.values(): yield from walk_json(child)
    elif isinstance(value, list):
        for child in value: yield from walk_json(child)

def extract_jsonld_products(html):
    blocks = re.findall(r"""<script[^>]+type=["']application/ld\+json["'][^>]*>(.*?)</script>""", html, re.I | re.S)
    products = []
    for block in blocks:
        try: parsed = json.loads(unescape(block).strip())
        except (json.JSONDecodeError, TypeError): continue
        for node in walk_json(parsed):
            kind = node.get("@type", [])
            kinds = [kind] if isinstance(kind, str) else kind
            if any(str(x).lower() == "product" for x in kinds): products.append(node)
    return products

def marketplace_identity(url, product):
    p = urlsplit(url); host = (p.hostname or "").lower()
    market = next((m for m, hosts in MARKETPLACE_HOSTS.items() if any(host == h or host.endswith("." + h) for h in hosts)), None)
    if not market: return None
    path = urllib.parse.unquote(p.path); external_id = None
    if market == "amazon":
        m = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?]|$)", path, re.I)
        external_id = m.group(1).upper() if m else None
    elif market == "mercado-livre":
        m = re.search(r"(MLB-?\d{6,})", path, re.I)
        external_id = m.group(1).replace("-", "").upper() if m else None
    else:
        m = re.search(r"-i\.\d+\.(\d+)(?:[/?]|$)", path) or re.search(r"/product/\d+/(\d+)(?:[/?]|$)", path)
        external_id = m.group(1) if m else None
    if not external_id:
        sku = product.get("sku") or product.get("productID")
        if isinstance(sku, (str, int)):
            sku = str(sku).strip()
            patterns = {"amazon": r"[A-Z0-9]{10}", "mercado-livre": r"MLB\d{6,}", "shopee": r"\d{5,}"}
            if re.fullmatch(patterns[market], sku, re.I): external_id = sku.upper() if market != "shopee" else sku
    return (market, external_id) if external_id else None

def product_observation(product, page_url, source):
    offers = product.get("offers", [])
    offers = offers if isinstance(offers, list) else [offers] if isinstance(offers, dict) else []
    offer = next((x for x in offers if isinstance(x, dict)), {})
    identity = None
    product_url = None
    for candidate in (product.get("url"), offer.get("url"), page_url):
        if isinstance(candidate, dict):
            candidate = candidate.get("@id") or candidate.get("url")
        if not isinstance(candidate, str) or not candidate.startswith("https://"):
            continue
        candidate_identity = marketplace_identity(candidate, product)
        if candidate_identity:
            product_url, identity = candidate, candidate_identity
            break
    if not identity:
        return None
    market, external_id = identity
    if str(offer.get("priceCurrency") or product.get("priceCurrency") or "BRL").upper() != "BRL": return None
    price = parse_brl_price(offer.get("price") or offer.get("lowPrice") or product.get("price"))
    title = str(product.get("name") or "").strip()
    if not price or not title: return None
    availability_raw = str(offer.get("availability") or "").lower()
    availability = "in_stock" if "instock" in availability_raw else "out_of_stock" if "outofstock" in availability_raw else "unknown"
    image = product.get("image")
    if isinstance(image, list): image = next((x for x in image if isinstance(x, str)), None)
    if isinstance(image, dict): image = image.get("url")
    if not isinstance(image, str) or not image.startswith("https://"): image = None
    return {
        "marketplace": market, "external_id": external_id, "title": title[:500],
        "price": price, "reference_price": None, "shipping_price": None, "coupon_discount": 0,
        "availability": availability, "source": source[:80],
        "observed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "image_url": image, "category": str(product.get("category") or "")[:100] or None,
        "category_label": None, "product_rating": None, "product_url": product_url,
    }

def feed_entries(xml_data):
    root = ET.fromstring(xml_data); entries = []
    for item in root.findall(".//item"):
        title, link = item.findtext("title") or "", item.findtext("link") or ""
        src = item.find("source")
        if title and link: entries.append({"title": title.strip(), "url": link.strip(), "source": (src.text if src is not None and src.text else "rss")})
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall(".//a:entry", ns):
        title = entry.findtext("a:title", default="", namespaces=ns); node = entry.find("a:link", ns)
        link = node.get("href", "") if node is not None else ""
        if title and link: entries.append({"title": title.strip(), "url": link.strip(), "source": "atom"})
    return entries

def unwrap_google(url):
    p = urlsplit(url)
    if p.hostname and p.hostname.endswith("news.google.com"):
        target = urllib.parse.parse_qs(p.query).get("url", [None])[0]
        if target and target.startswith("https://"): return target
    return url

_ROBOTS_CACHE = {}

def robots_allowed(url, allowed, timeout=12):
    """Consulta robots.txt antes de buscar a página de produto; falha fechada em erro."""
    host = (urlsplit(url).hostname or "").lower()
    if not host_allowed(host, allowed):
        return False
    robots_url = "https://" + host + "/robots.txt"
    if robots_url not in _ROBOTS_CACHE:
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(robots_url)
        try:
            raw, _ = safe_fetch(robots_url, {host}, timeout=timeout, max_bytes=256_000)
            parser.parse(raw.decode("utf-8", errors="replace").splitlines())
            _ROBOTS_CACHE[robots_url] = parser
        except urllib.error.HTTPError as exc:
            _ROBOTS_CACHE[robots_url] = True if exc.code == 404 else False
        except Exception:
            _ROBOTS_CACHE[robots_url] = False
    policy = _ROBOTS_CACHE[robots_url]
    if policy is True:
        return True
    if policy is False:
        return False
    return policy.can_fetch(USER_AGENT, url)

def discover(queries=None, extra_feeds=None, allowed_domains=None, max_entries=40, timeout=12):
    result = DiscoveryResult()
    allowed = {d.lower().strip().lstrip(".") for d in (allowed_domains or set()) if d.strip()}
    feeds = [SEARCH_RSS.format(query=urllib.parse.quote_plus(q)) for q in (queries or DEFAULT_QUERIES)] + (extra_feeds or [])
    seen, product_keys = set(), set()
    for feed in feeds:
        try:
            feed_host = (urlsplit(feed).hostname or "").lower()
            feed_allowed = {"news.google.com", "www.google.com", "google.com"} if feed_host.endswith("google.com") else {feed_host}
            data, _ = safe_fetch(feed, feed_allowed, timeout)
            entries = feed_entries(data); result.feeds_read += 1
        except Exception as exc:
            result.errors.append(f"feed: {type(exc).__name__}: {str(exc)[:160]}"); continue
        for entry in entries:
            if result.entries_seen >= max_entries: return result
            target = unwrap_google(entry["url"])
            if target in seen: continue
            seen.add(target); result.entries_seen += 1
            p = urlsplit(target)
            lead = {"title": entry["title"][:500], "url": target, "source": entry["source"][:120],
                    "domain": (p.hostname or "").lower(), "detected_price": parse_brl_price(entry["title"]), "status": "lead_only"}
            is_google_redirect = bool(p.hostname and p.hostname.endswith("news.google.com"))
            if is_google_redirect:
                result.pages_skipped += 1; result.leads.append(lead); continue
            if not allowed or not host_allowed(p.hostname or "", allowed):
                result.pages_skipped += 1; result.leads.append(lead); continue
            if not robots_allowed(target, allowed, timeout):
                result.pages_skipped += 1; lead["status"] = "blocked_by_robots"; result.leads.append(lead); continue
            try:
                fetch_allowlist = allowed | {"news.google.com", "www.google.com", "google.com"}
                raw, final_url = safe_fetch(target, fetch_allowlist, timeout)
                final_host = (urlsplit(final_url).hostname or "").lower()
                if not host_allowed(final_host, allowed):
                    raise ValueError("página de destino não pertence à allowlist configurada")
                result.pages_fetched += 1
                html = raw.decode("utf-8", errors="replace")
                for product in extract_jsonld_products(html):
                    obs = product_observation(product, final_url, "rss:" + (urlsplit(final_url).hostname or "source"))
                    if obs:
                        key = (obs["marketplace"], obs["external_id"])
                        if key not in product_keys: product_keys.add(key); result.observations.append(obs)
                        lead["status"] = "structured_product_found"
                        lead["product"] = {k: obs[k] for k in ("marketplace", "external_id", "title", "price", "product_url")}
                        break
                else: lead["status"] = "page_without_supported_product_data"
            except Exception as exc:
                result.errors.append(f"page {p.hostname}: {type(exc).__name__}: {str(exc)[:120]}")
                lead["status"] = "fetch_failed_or_blocked"
            result.leads.append(lead)
    return result

def env_config():
    queries = [x.strip() for x in os.getenv("GARIMPEIRO_SEARCH_QUERIES", "").splitlines() if x.strip()]
    feeds = [x.strip() for x in os.getenv("GARIMPEIRO_EXTRA_FEEDS", "").splitlines() if x.strip()]
    domains = {x.strip().lower() for x in os.getenv("GARIMPEIRO_ALLOWED_DOMAINS", "").split(",") if x.strip()}
    return queries or DEFAULT_QUERIES, feeds, domains
