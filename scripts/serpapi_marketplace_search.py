"""Busca assistida de anúncios indexados via SerpApi/Google; não acessa páginas dos marketplaces."""
from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError

from discovery_engine import canonical_url, classify_category, marketplace_identity, normalize_text, parse_brl_price, score_lead
from product_search_query import normalize_product_query
from marketplace_candidate_match import assess_marketplace_candidate
from product_identity import normalize_title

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
    clean = normalize_product_query(title)
    clean = re.sub(r'["\\r\\n]+', " ", clean).strip()
    if len(clean) < 5:
        raise ValueError("Título insuficiente para pesquisa")
    return f'{clean} (site:amazon.com.br OR site:shopee.com.br OR site:mercadolivre.com.br)'


def search_candidates(title: str, api_key: str, timeout: int = 20) -> list[dict]:
    """Executa uma busca por chamada; aceita somente resultados com URL direta de marketplace."""
    if not api_key or not api_key.strip():
        raise ValueError("SERPAPI_API_KEY não configurada")
    params = urllib.parse.urlencode({
        "engine": "google",
        "q": build_query(title),
        "gl": "br",
        "hl": "pt",
        "num": "20",
        "api_key": api_key.strip(),
    })
    request = urllib.request.Request(
        "https://serpapi.com/search.json?" + params,
        headers={"Accept": "application/json", "User-Agent": "CompraDeBoa-Garimpeiro/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read(2_000_000).decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError("Limite de consultas do provedor atingido") from exc
        raise RuntimeError(f"Provedor de busca retornou HTTP {exc.code}") from exc
    except (URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(f"Falha ao consultar provedor de busca: {type(exc).__name__}") from exc

    candidates, seen = [], set()
    for item in payload.get("organic_results", []) if isinstance(payload, dict) else []:
        if not isinstance(item, dict):
            continue
        url = item.get("link")
        title_text = str(item.get("title") or "").strip()
        parsed = urllib.parse.urlsplit(url or "")
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            continue
        marketplace = _marketplace_for_host(parsed.hostname)
        if not marketplace or not title_text:
            continue
        identity = marketplace_identity(url, {})
        if not identity or identity[0] != marketplace or not identity[1]:
            continue
        if re.search(r"\b(?:seguranca|security|captcha|robot|resultado da busca|navegador|browser|verifique|humano|human)\b", normalize_title(title_text), re.I) or "nao e mais aceito" in normalize_title(title_text):
            continue
        normalized_url = canonical_url(url)
        if normalized_url in seen:
            continue
        seen.add(normalized_url)
        snippet = str(item.get("snippet") or "")[:1500]
        external_marketplace, external_id = identity
        price_text = " ".join((title_text, snippet))
        price = parse_brl_price(price_text) if re.search(r"R\$\s*\d", price_text, re.I) else None
        ranking = score_lead(title_text + " " + snippet, "serpapi-google", price)
        lead_id = hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()
        candidates.append({
            "lead_id": lead_id,
            "title": title_text[:500],
            "description": snippet,
            "url": url,
            "source": "serpapi-google",
            "domain": parsed.hostname.lower(),
            "detected_price": price,
            "published_at": None,
            "category": classify_category(title_text),
            "discovery_score": ranking["score"],
            "signals": ranking["signals"],
            "age_hours": None,
            "status": "search_result_candidate",
            "marketplace_hint": marketplace,
            "match_assessment": assess_marketplace_candidate(title, title_text),
            "product": {
                "marketplace": marketplace,
                "external_id": external_id,
                "title": title_text[:500],
                "product_url": url,
                "identity_basis": "marketplace_id" if external_id else "url_without_confirmed_product_id",
                "match_assessment": assess_marketplace_candidate(title, title_text),
            },
            "match_assessment": assess_marketplace_candidate(title, title_text),
            "note": "Resultado indexado pelo Google via provedor externo. Confirmar variante, preço, vendedor, disponibilidade e destino antes de cadastrar.",
        })
    return candidates


def discover_one_rotating(leads: list[dict], api_key: str, rotation_seed: int = 0) -> tuple[list[dict], dict]:
    """No máximo uma consulta por execução para respeitar o plano gratuito do provedor."""
    if not leads:
        return [], {"status": "no_leads", "queries": 0}
    if isinstance(rotation_seed, bool) or not isinstance(rotation_seed, int) or rotation_seed < 0:
        raise ValueError("rotation_seed precisa ser inteiro não negativo")
    eligible = [lead for lead in leads if str(lead.get("title") or "").strip()]
    if not eligible:
        return [], {"status": "no_eligible_leads", "queries": 0}
    lead = eligible[rotation_seed % len(eligible)]
    try:
        results = search_candidates(lead["title"], api_key)
        return results, {
            "status": "ok",
            "queries": 1,
            "source_lead_id": lead.get("lead_id"),
            "results": len(results),
        }
    except Exception as exc:
        return [], {"status": "error", "queries": 1, "error": str(exc)[:180]}
