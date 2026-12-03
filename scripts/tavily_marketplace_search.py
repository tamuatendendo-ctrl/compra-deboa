"""Busca de produtos em marketplaces via Tavily Search API (sem APIs dos marketplaces)."""
from __future__ import annotations

import hashlib
import json
from html.parser import HTMLParser
import re
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError

from discovery_engine import canonical_url, classify_category, marketplace_identity, parse_brl_price, score_lead, robots_allowed, safe_fetch, extract_jsonld_products, product_observation
from product_search_query import normalize_product_query
from marketplace_candidate_match import assess_marketplace_candidate
from product_identity import normalize_title, identify_product

MARKETPLACE_DOMAINS = {
    "amazon": ("amazon.com.br",),
    "shopee": ("shopee.com.br",),
    "mercado-livre": ("mercadolivre.com.br",),
}


def _marketplace_for_host(host: str) -> str | None:
    host = (host or "").lower().rstrip(".")
    for marketplace, domains in MARKETPLACE_DOMAINS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return marketplace
    return None


def build_query(title: str) -> str:
    # Busca por identidade do produto; preço e linguagem promocional contaminam
    # a consulta e reduzem a chance de encontrar o mesmo item no marketplace.
    clean = normalize_product_query(title)
    clean = re.sub(r'["\r\n]+', " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if len(clean) < 5:
        raise ValueError("Título insuficiente para pesquisa")
    return clean


class _ProductMetaParser(HTMLParser):
    """Extrai somente metadados explícitos de preço, moeda, estoque e título."""
    def __init__(self):
        super().__init__()
        self.values = {}
        self.title_parts = []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attrs = {str(k).lower(): str(v or "").strip() for k, v in attrs}
        if tag.lower() == "title":
            self.in_title = True
        if tag.lower() == "meta":
            key = (attrs.get("property") or attrs.get("name") or attrs.get("itemprop") or "").lower()
            value = attrs.get("content")
            if key and value:
                self.values[key] = value
        if tag.lower() == "link" and attrs.get("itemprop", "").lower() == "availability":
            if attrs.get("href"):
                self.values["availability"] = attrs["href"]

    def handle_endtag(self, tag):
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.title_parts.append(data.strip())


def _meta_product_offer(html: str, url: str, marketplace: str, external_id: str, fallback_title: str):
    parser = _ProductMetaParser()
    try:
        parser.feed(html)
    except Exception:
        return None
    values = parser.values
    price = next((values.get(key) for key in (
        "product:price:amount", "og:price:amount", "price", "itemprop:price"
    ) if values.get(key)), None)
    currency = next((values.get(key) for key in (
        "product:price:currency", "og:price:currency", "pricecurrency", "itemprop:pricecurrency"
    ) if values.get(key)), "")
    availability = next((values.get(key) for key in (
        "product:availability", "og:availability", "availability", "itemprop:availability"
    ) if values.get(key)), "")
    availability_token = re.sub(r"[^a-z]", "", availability.lower().split("/")[-1])
    if not price or currency.upper() != "BRL" or availability_token != "instock":
        return None
    title = values.get("og:title") or values.get("twitter:title") or " ".join(parser.title_parts) or fallback_title
    return {
        "@type": "Product",
        "name": title,
        "url": url,
        "offers": {
            "price": price,
            "priceCurrency": currency,
            "availability": availability,
            "url": url,
        },
    }


def inspect_product_page(url: str, expected_marketplace: str, expected_id: str, timeout: int = 8):
    """Lê apenas página pública permitida por robots.txt; nunca contorna bloqueios."""
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    root = next((domain for domain in ("amazon.com.br", "shopee.com.br", "mercadolivre.com.br")
                 if host == domain or host.endswith("." + domain)), None)
    if not root:
        return None, "unsupported_host"
    allowed = {root}
    try:
        if not robots_allowed(url, allowed, timeout):
            return None, "blocked_by_robots"
        raw, final_url = safe_fetch(url, allowed, timeout)
        final_identity = marketplace_identity(final_url, {})
        if not final_identity or final_identity != (expected_marketplace, expected_id):
            return None, "redirect_identity_mismatch"
        html = raw.decode("utf-8", errors="replace")
        for product in extract_jsonld_products(html):
            observation = product_observation(product, final_url, "marketplace-public-page")
            if observation and (observation["marketplace"], observation["external_id"]) == (expected_marketplace, expected_id):
                return observation, "structured_offer_verified"
        # Algumas páginas públicas não expõem JSON-LD, mas publicam metadados
        # Open Graph/itemprop. Só aceitar quando preço, BRL e estoque aparecem
        # explicitamente e o ID do produto continua coincidente.
        meta_parser = _ProductMetaParser()
        meta_parser.feed(html)
        meta_values = meta_parser.values
        meta_product = _meta_product_offer(html, final_url, expected_marketplace, expected_id, "")
        if meta_product:
            observation = product_observation(meta_product, final_url, "marketplace-public-meta")
            if observation and (observation["marketplace"], observation["external_id"]) == (expected_marketplace, expected_id):
                return observation, "meta_offer_verified"
        # Diagnóstico explícito: página acessível não significa oferta verificável.
        # Diferenciar ausência de metadados de preço, moeda ou disponibilidade
        # evita mascarar bloqueios/templates incompletos como um único erro.
        price_present = any(meta_values.get(key) for key in (
            "product:price:amount", "og:price:amount", "price", "itemprop:price"
        ))
        currency_present = any(meta_values.get(key) for key in (
            "product:price:currency", "og:price:currency", "pricecurrency", "itemprop:pricecurrency"
        ))
        availability_present = any(meta_values.get(key) for key in (
            "product:availability", "og:availability", "availability", "itemprop:availability"
        ))
        if not price_present:
            return None, "page_loaded_without_price_metadata"
        if not currency_present:
            return None, "page_loaded_without_currency_metadata"
        if not availability_present:
            return None, "page_loaded_without_availability_metadata"
        return None, "page_loaded_offer_not_verified"
    except Exception as exc:
        return None, "page_unavailable:" + type(exc).__name__


def search_candidates(title: str, api_key: str, timeout: int = 20) -> list[dict]:
    """Busca resultados restritos aos três domínios; snippets são pistas, não confirmação."""
    if not api_key or not api_key.strip():
        raise ValueError("TAVILY_API_KEY não configurada")
    body = {
        "api_key": api_key.strip(),
        "query": build_query(title),
        "topic": "general",
        "search_depth": "basic",
        "max_results": 10,
        "include_domains": ["amazon.com.br", "shopee.com.br", "mercadolivre.com.br"],
        "include_answer": False,
        "include_raw_content": False,
    }
    request = urllib.request.Request(
        "https://api.tavily.com/search",
        data=json.dumps(body).encode("utf-8"),
        headers={"Accept": "application/json", "Content-Type": "application/json",
                 "User-Agent": "CompraDeBoa-Garimpeiro/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read(2_000_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError("Limite de créditos/consultas Tavily atingido") from exc
        if exc.code in (401, 403):
            raise RuntimeError("Chave Tavily inválida ou sem autorização") from exc
        raise RuntimeError(f"Tavily retornou HTTP {exc.code}") from exc
    except (URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Falha ao consultar Tavily: {type(exc).__name__}") from exc

    candidates, seen = [], set()
    seen_product_ids = set()
    for item in payload.get("results", []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        title_text = str(item.get("title") or "").strip()
        parsed = urllib.parse.urlsplit(url or "")
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            continue
        marketplace = _marketplace_for_host(parsed.hostname)
        if not marketplace or not title_text:
            continue
        # Aceitar somente URLs de anúncio/produto com identificador reconhecível.
        # Páginas de busca, categorias, resultados genéricos e desafios de segurança
        # não são páginas de produto e poluem a correspondência.
        identity = marketplace_identity(url, {})
        if not identity or identity[0] != marketplace or not identity[1]:
            continue
        external_marketplace, external_id = identity
        if re.search(r"\b(?:seguranca|security|captcha|robot|resultado da busca|navegador|browser|verifique|humano|human)\b", normalize_title(title_text), re.I) or "nao e mais aceito" in normalize_title(title_text):
            continue
        product_key = (marketplace, external_id)
        if product_key in seen_product_ids:
            continue
        seen_product_ids.add(product_key)
        # Remover parâmetros de tracking da URL do anúncio e da chave do lead.
        clean_url = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))
        normalized_url = canonical_url(clean_url)
        if normalized_url in seen:
            continue
        seen.add(normalized_url)
        url = normalized_url
        snippet = str(item.get("content") or "")[:1500]
        normalized_result_title = normalize_title(title_text)
        normalized_snippet = normalize_title(snippet)
        if normalized_result_title in {"mercado livre", "amazon", "shopee", "pagina inicial", "home"}:
            continue
        if "requires javascript" in normalized_snippet or "enable javascript to continue" in normalized_snippet:
            continue
        # Snippets sem marcador explícito de Real podem conter dimensões,
        # parcelas ou valores de outra moeda. Não inferir preço nesses casos.
        price_text = " ".join((title_text, snippet))
        price = parse_brl_price(price_text) if re.search(r"R\$\s*\d", price_text, re.I) else None
        ranking = score_lead(title_text + " " + snippet, "tavily-search", price)
        lead_id = hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()
        # O título indexado pode vir truncado; o snippet frequentemente contém
        # RAM, armazenamento, tensão e outras variantes decisivas. Avaliar ambos
        # evita aprovar ou inspecionar um anúncio com variante incompatível.
        match_assessment = assess_marketplace_candidate(title, title_text + " " + snippet)
        if match_assessment["status"] == "strong_candidate":
            structured_observation, page_validation = inspect_product_page(
                url, marketplace, external_id, timeout=min(timeout, 8)
            )
        else:
            structured_observation, page_validation = None, "skipped_low_match_confidence"
        candidates.append({
            "lead_id": lead_id,
            "title": title_text[:500],
            "description": snippet,
            "url": url,
            "source": "tavily-search",
            "domain": parsed.hostname.lower(),
            "detected_price": price,
            "published_at": item.get("published_date"),
            "category": classify_category(title_text),
            "discovery_score": ranking["score"],
            "signals": ranking["signals"],
            "age_hours": None,
            "status": "search_result_candidate",
            "marketplace_hint": marketplace,
            "product": {
                "marketplace": marketplace,
                "external_id": external_id,
                "title": title_text[:500],
                "product_url": url,
                "identity_basis": "marketplace_id" if external_id else "url_without_confirmed_product_id",
                "match_assessment": match_assessment,
            },
            "match_assessment": match_assessment,
            "page_validation": page_validation,
            "structured_observation": structured_observation,
            "note": "Resultado indexado por busca externa Tavily. A avaliação textual é apenas triagem; confirmar variante, preço, vendedor, disponibilidade e destino antes de cadastrar.",
        })
    return candidates


def _lead_search_priority(lead: dict) -> int:
    """Prioriza títulos pesquisáveis: marca/modelo explícitos e especificações úteis."""
    title = str(lead.get("title") or "")
    identity = identify_product(title)
    normalized = normalize_title(title)
    score = 0
    if identity.get("brand"):
        score += 5
    model_tokens = {
        token for token in normalized.split()
        if re.fullmatch(r"[a-z]{1,5}[-]?[a-z0-9]{2,}", token)
        and any(ch.isdigit() for ch in token)
    }
    score += min(len(model_tokens), 2) * 4
    score += min(len(re.findall(r"\b\d+(?:[.,]\d+)?\s*(?:gb|tb|w|v|mah|hz|ml|l)\b", normalized)), 3)
    if len(normalized.split()) >= 4:
        score += 1
    return score


def discover_one_rotating(leads: list[dict], api_key: str, rotation_seed: int = 0) -> tuple[list[dict], dict]:
    """Executa no máximo uma consulta Tavily por execução, priorizando produtos identificáveis."""
    if not leads:
        return [], {"status": "no_leads", "queries": 0}
    if isinstance(rotation_seed, bool) or not isinstance(rotation_seed, int) or rotation_seed < 0:
        raise ValueError("rotation_seed precisa ser inteiro não negativo")
    eligible = [lead for lead in leads if str(lead.get("title") or "").strip()]
    if not eligible:
        return [], {"status": "no_eligible_leads", "queries": 0}

    # A rotação anterior percorria a lista bruta: uma execução podia gastar a
    # única consulta em um título genérico ou pouco indexável. Agora prioriza
    # produtos com marca, código de modelo e especificações; a rotação ocorre
    # dentro desse conjunto qualificado para não repetir sempre o mesmo item.
    ranked = sorted(
        eligible,
        key=lambda item: (-_lead_search_priority(item), str(item.get("lead_id") or ""), str(item.get("title") or "")),
    )
    best_score = _lead_search_priority(ranked[0])
    # Mantém diversidade entre execuções: um limiar estreito podia deixar
    # apenas um lead qualificado e repetir eternamente a mesma consulta.
    qualified = [item for item in ranked if _lead_search_priority(item) >= max(5, best_score - 8)]
    pool = (qualified or ranked)[:10]
    lead = pool[rotation_seed % len(pool)]
    try:
        results = search_candidates(lead["title"], api_key)
        return results, {"status": "ok", "queries": 1, "source_lead_id": lead.get("lead_id"),
                         "source_lead_title": lead.get("title"), "source_lead_priority": _lead_search_priority(lead),
                         "eligible_leads": len(eligible), "qualified_leads": len(pool),
                         "results": len(results), "provider": "tavily"}
    except Exception as exc:
        return [], {"status": "error", "queries": 1, "provider": "tavily",
                    "source_lead_id": lead.get("lead_id"), "source_lead_title": lead.get("title"),
                    "source_lead_priority": _lead_search_priority(lead), "error": str(exc)[:180]}
