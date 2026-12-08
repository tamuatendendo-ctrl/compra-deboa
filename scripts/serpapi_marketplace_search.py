"""Descoberta de ofertas via Google Shopping/SerpApi; não usa APIs oficiais dos marketplaces."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.parse
import urllib.request
from urllib.error import HTTPError, URLError

from discovery_engine import canonical_url, classify_category, marketplace_identity, parse_brl_price, score_lead
from product_search_query import normalize_product_query
from marketplace_candidate_match import assess_marketplace_candidate
from product_identity import identify_product, normalize_title

MAX_SERPAPI_QUERIES_PER_DISCOVERY = 2  # one Shopping query + at most one product-details query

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
    clean = re.sub(r'["\r\n]+', " ", clean).strip()
    if len(clean) < 5:
        raise ValueError("Título insuficiente para pesquisa")

    # Quando a fonte fornece modelo comercial explícito, a busca longa demais
    # dilui o código em termos promocionais e especificações. Prioriza categoria,
    # marca, família e código de modelo para o Shopping retornar o item exato.
    normalized = normalize_title(clean)
    tokens = normalized.split()
    original_tokens = {
        normalize_title(token): token.strip(".,;:!?()[]{}")
        for token in clean.split()
    }
    identity = identify_product(clean)
    brand = identity.get("brand")
    excluded = re.compile(r"^(?:\d+(?:gb|tb|hz|w|v|mah|ml|mm|cm|l)|\d{3,4}[hup]|(?:ddr|lpddr)\d+|(?:rtx|gtx|rx)\d{3,4}|i[3579]\d*)$")
    model_codes = [
        token for token in tokens
        if len(token) >= 4
        and re.fullmatch(r"[a-z]{2,8}\d[a-z0-9]*|\d{1,4}[a-z]{1,8}\d[a-z0-9]*|\d{2,4}[a-z]{2,8}", token)
        and not excluded.fullmatch(token)
    ]
    category_terms = (
        "notebook", "laptop", "geladeira", "refrigerador", "air", "fryer",
        "secador", "panela", "smart", "tv", "fone", "headset", "tenis",
        "smartphone", "celular", "monitor", "camera", "lavadora",
        "microondas", "ventilador", "aspirador", "lixadeira", "bicicleta",
        "controle", "gamepad", "joystick", "console",
    )
    category = [token for token in tokens if token in category_terms][:2]
    families = {"galaxy", "thinkpad", "ideapad", "vivobook", "zenbook", "macbook", "nitro", "tuf", "pavilion", "victus", "legion", "surface", "xps", "quantum", "tune", "dualsense", "dualshock"}
    family = [token for token in tokens if token in families][:2]
    if brand and model_codes:
        # "Notebook" é ambíguo em português (computador ou caderno).
        # Com marca + família + código comercial, removemos o termo genérico
        # para não desviar o Google Shopping para papelaria.
        focused_category = [
            "laptop" if token in {"notebook", "laptop"} else token
            for token in category
        ]
        focused = list(dict.fromkeys(
            [original_tokens.get(token, token) for token in focused_category]
            + [original_tokens.get(brand, brand.title())]
            + [original_tokens.get(token, token) for token in family]
            + [original_tokens.get(model_codes[0], model_codes[0].upper())]
        ))
        return " ".join(focused)[:120]
    return clean

def _safe_marketplace_url(value: str) -> str | None:
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    if _marketplace_for_host(parsed.hostname):
        return value
    # Só desembrulha redirecionadores Google quando o destino explícito já é
    # HTTPS e pertence a um dos marketplaces permitidos. Nunca confia no host externo.
    if parsed.hostname.lower() in {"google.com", "www.google.com"}:
        query = urllib.parse.parse_qs(parsed.query)
        for key in ("url", "q", "adurl"):
            for destination in query.get(key, []):
                candidate = _safe_marketplace_url(destination)
                if candidate:
                    return candidate
    return None


def _shopping_result_url(item: dict) -> tuple[str | None, str, dict]:
    # product_link é o destino comercial; link pode ser um redirect interno do Google.
    observed_hosts = {}
    saw_url = False
    for key in ("product_link", "link"):
        value = item.get(key)
        if not value:
            continue
        saw_url = True
        parsed = urllib.parse.urlsplit(str(value))
        host = (parsed.hostname or "<invalid>").lower()
        observed_hosts[key] = host
        direct = _safe_marketplace_url(str(value))
        if direct:
            return direct, "accepted", observed_hosts
    return None, "non_marketplace_or_indirect_url" if saw_url else "missing_url", observed_hosts


def _explicit_brl_price(value) -> float | None:
    if value is None:
        return None
    text = str(value)
    if not re.search(r"R\$\s*\d", text, re.I):
        return None
    return parse_brl_price(text)


def _shopping_price_details(item: dict) -> tuple[float | None, str | None]:
    # Números isolados não provam BRL. O marcador R$ é obrigatório.
    price = _explicit_brl_price(item.get("price"))
    if price is None:
        price = _explicit_brl_price(item.get("extracted_price"))

    installment_description = str(item.get("installments_description") or "")
    installment_amount_text = re.sub(r"^\s*\d+\s*x\s*(?:de\s*)?", "", installment_description, flags=re.I)
    installment_amount = _explicit_brl_price(installment_amount_text)
    try:
        duration = int(item.get("monthly_payment_duration") or 0)
    except (TypeError, ValueError):
        duration = 0

    # Algumas lojas informam no campo price apenas a parcela mensal. Quando
    # preço e descrição coincidem, usa o total final explícito; sem total,
    # calcula parcelas x quantidade, pois ambas as partes estão explícitas.
    if price is not None and duration > 1 and installment_amount is not None:
        if abs(price - installment_amount) <= max(0.02, installment_amount * 0.01):
            total = _explicit_brl_price(item.get("total"))
            if total is not None:
                return total, "google_product_total_brl"
            return round(installment_amount * duration, 2), "google_product_calculated_installment_total_brl"

    return price, "google_product_explicit_brl" if price is not None else None


def _installment_total(item: dict) -> float | None:
    description = str(item.get("installments_description") or "")
    amount_text = re.sub(r"^\s*\d+\s*x\s*(?:de\s*)?", "", description, flags=re.I)
    amount = _explicit_brl_price(amount_text)
    try:
        duration = int(item.get("monthly_payment_duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if amount is not None and duration > 1:
        return round(amount * duration, 2)
    return None


def _shopping_price(item: dict) -> float | None:
    return _shopping_price_details(item)[0]

def _serpapi_json(params: dict, api_key: str, timeout: int) -> dict:
    query = {**params, "api_key": api_key.strip()}
    request = urllib.request.Request(
        "https://serpapi.com/search.json?" + urllib.parse.urlencode(query),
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
    if not isinstance(payload, dict) or payload.get("error"):
        message = str(payload.get("error") or "resposta inválida do provedor") if isinstance(payload, dict) else "resposta inválida do provedor"
        raise RuntimeError(message[:180])
    return payload



def _detail_lookup_eligible(assessment: dict) -> bool:
    """Aceita correspondência forte ou alternativa da mesma categoria.

    O Garimpeiro procura oportunidades comerciais, não equivalência técnica.
    Modelo, marca, tamanho, capacidade, cor e outras variantes podem divergir.
    """
    if assessment.get("status") == "strong_candidate":
        return True
    # Uma categoria ampla (ex.: controle/gamepad) não basta para justificar
    # uma consulta paga. Alternativas precisam ter aderência textual mínima.
    score = int(assessment.get("score") or 0)
    same_category = bool(
        assessment.get("source_category")
        and assessment.get("source_category") == assessment.get("candidate_category")
    )
    return bool(
        score > 0
        and (assessment.get("related_candidate") is True or same_category)
    )

def _product_detail_candidates(source_title: str, shopping_item: dict, api_key: str, timeout: int, stats: dict, source_price: float | None = None, _pagination_token: str | None = None, allow_pagination: bool = True) -> list[dict]:
    """Resolve lojas para um único resultado Shopping; nunca percorre mais de um produto."""
    page_token = str(shopping_item.get("immersive_product_page_token") or "").strip()
    product_id = str(shopping_item.get("product_id") or "").strip()
    if page_token:
        # O token de oferta exige o mecanismo Google Immersive Product.
        # more_stores amplia a resposta de 3-5 para até 13 vendedores.
        params = {"engine": "google_immersive_product", "page_token": page_token, "more_stores": "true", "gl": "br", "hl": "pt"}
        if _pagination_token:
            params["next_page_token"] = _pagination_token
        stats["product_details_identifier"] = "page_token"
        stats["product_details_engine"] = "google_immersive_product"
    elif product_id:
        # Fallback para produtos sem token de oferta: página geral do produto.
        params = {"engine": "google_product", "product_id": product_id, "offer_view": "true", "gl": "br", "hl": "pt"}
        stats["product_details_identifier"] = "product_id"
        stats["product_details_engine"] = "google_product"
    else:
        stats.update({
            "product_details_status": "skipped_missing_product_identifier",
            "product_details_raw_stores": 0,
            "product_details_accepted_stores": 0,
            "product_details_rejected_stores": {},
            "product_details_store_hosts_seen": {},
        })
        return []

    stats["product_details_queries"] = 1
    stats["product_details_status"] = "requested"
    stats["product_details_raw_stores"] = 0
    stats["product_details_accepted_stores"] = 0
    stats["product_details_rejected_stores"] = {}
    stats["product_details_store_hosts_seen"] = {}
    try:
        payload = _serpapi_json(params, api_key, timeout)
    except Exception as exc:
        stats["product_details_status"] = "error"
        stats["product_details_error"] = str(exc)[:180]
        return []

    product = payload.get("product_results") if isinstance(payload.get("product_results"), dict) else {}
    product_title = str(product.get("title") or shopping_item.get("title") or source_title).strip()
    stores = product.get("stores") if isinstance(product.get("stores"), list) else []
    if not stores:
        seller_results = payload.get("sellers_results") if isinstance(payload.get("sellers_results"), dict) else {}
        online_sellers = seller_results.get("online_sellers")
        if isinstance(online_sellers, list):
            stores = online_sellers
    stats["product_details_response_title"] = product_title[:240]
    stats["product_details_raw_stores"] = len(stores)
    candidates = []
    seen = set()
    stats["product_details_rejected_store_samples"] = []
    for store in stores:
        if not isinstance(store, dict):
            stats["product_details_rejected_stores"]["invalid_record"] = stats["product_details_rejected_stores"].get("invalid_record", 0) + 1
            continue
        raw_url = str(store.get("link") or "").strip()
        parsed_raw = urllib.parse.urlsplit(raw_url) if raw_url else None
        raw_host = (parsed_raw.hostname or "<invalid>").lower() if parsed_raw else "<missing>"
        hosts = stats["product_details_store_hosts_seen"]
        hosts[raw_host] = hosts.get(raw_host, 0) + 1
        url = _safe_marketplace_url(raw_url) if raw_url else None
        if not url:
            reason = "non_marketplace_or_unsafe_url"
            stats["product_details_rejected_stores"][reason] = stats["product_details_rejected_stores"].get(reason, 0) + 1
            if len(stats["product_details_rejected_store_samples"]) < 10:
                stats["product_details_rejected_store_samples"].append({"seller": str(store.get("name") or "")[:120], "title": str(store.get("title") or "")[:180], "host": raw_host, "reason": reason})
            continue
        parsed = urllib.parse.urlsplit(url)
        marketplace = _marketplace_for_host(parsed.hostname or "")
        identity = marketplace_identity(url, {})
        if not marketplace or not identity or identity[0] != marketplace or not identity[1]:
            reason = "invalid_marketplace_identity"
            stats["product_details_rejected_stores"][reason] = stats["product_details_rejected_stores"].get(reason, 0) + 1
            if len(stats["product_details_rejected_store_samples"]) < 10:
                stats["product_details_rejected_store_samples"].append({"seller": str(store.get("name") or "")[:120], "title": str(store.get("title") or "")[:180], "host": raw_host, "reason": reason})
            continue
        store_title = str(store.get("title") or product_title).strip()
        product_assessment = assess_marketplace_candidate(source_title, product_title)
        store_assessment = assess_marketplace_candidate(source_title, store_title)
        # O Google agrupou estas lojas sob o produto resolvido. Não exigimos
        # identidade textual entre títulos: anúncios podem variar em marca,
        # modelo, tamanho, capacidade, cor e especificações.
        # Mantemos a avaliação como metadado para classificar a oportunidade.
        assessment = product_assessment
        canonical = canonical_url(url)
        if canonical in seen:
            stats["product_details_rejected_stores"]["duplicate"] = stats["product_details_rejected_stores"].get("duplicate", 0) + 1
            continue
        seen.add(canonical)
        seller = str(store.get("name") or "").strip()[:160] or None
        price, price_basis = _shopping_price_details(store)
        original_price = _explicit_brl_price(store.get("original_price"))
        discount_percentage = None
        if original_price is not None and price is not None and original_price > price:
            discount_percentage = round((original_price - price) / original_price * 100, 2)
        try:
            comparable_source_price = float(source_price) if source_price is not None else None
        except (TypeError, ValueError):
            comparable_source_price = None
        # O preço da fonte só é comparável quando o resultado foi classificado
        # como correspondência forte. Alternativas e correspondências incompletas
        # não devem ser descartadas por comparação de preços entre produtos diferentes.
        source_models = set(product_assessment.get("source_model_codes") or [])
        candidate_models = set(product_assessment.get("candidate_model_codes") or [])
        shared_model_anchor = bool(source_models & candidate_models)
        if product_assessment.get("status") != "strong_candidate" and not shared_model_anchor:
            comparable_source_price = None
        if comparable_source_price and price is not None and price > comparable_source_price * 1.01:
            reason = "price_above_source"
            stats["product_details_rejected_stores"][reason] = stats["product_details_rejected_stores"].get(reason, 0) + 1
            if len(stats["product_details_rejected_store_samples"]) < 10:
                stats["product_details_rejected_store_samples"].append({
                    "seller": seller,
                    "title": store_title[:180],
                    "host": raw_host,
                    "reason": reason,
                    "marketplace_price": price,
                    "source_price": comparable_source_price,
                })
            continue
        price_comparison = None
        if comparable_source_price is not None and price is not None:
            price_comparison = "below_source_price" if price < comparable_source_price * 0.99 else "near_source_price"
        details = store.get("details_and_offers") if isinstance(store.get("details_and_offers"), list) else []
        details_text = " | ".join(str(x) for x in details if x)[:1000]
        availability = None
        if re.search(r"\b(?:em estoque|disponivel|in stock|available)\b", details_text, re.I):
            availability = "available"
        elif re.search(r"\b(?:esgotado|indisponivel|out of stock|unavailable)\b", details_text, re.I):
            availability = "unavailable"
        lead_id = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        ranking = score_lead(source_title + " " + store_title + " " + details_text, "serpapi-google-product", price)
        external_marketplace, external_id = identity
        candidates.append({
            "lead_id": lead_id,
            "title": store_title[:500],
            "description": " | ".join(x for x in (seller, details_text) if x)[:1500],
            "url": url,
            "source": "serpapi-google-product",
            "domain": (parsed.hostname or "").lower(),
            "detected_price": price,
            "published_at": None,
            "category": classify_category(store_title),
            "discovery_score": ranking["score"],
            "signals": ranking["signals"],
            "age_hours": None,
            "status": "search_result_candidate",
            "marketplace_hint": marketplace,
            "match_assessment": assessment,
            "product": {
                "marketplace": marketplace,
                "external_id": external_id,
                "title": store_title[:500],
                "product_url": url,
                "identity_basis": "marketplace_id",
                "match_assessment": assessment,
                "seller": seller,
                "price_evidence": price_basis,
                "original_price": original_price,
                "discount": str(store.get("discount") or "")[:80] or None,
                "discount_percentage": discount_percentage,
                "raw_price": str(store.get("price") or "")[:100] or None,
                "installments_description": str(store.get("installments_description") or "")[:160] or None,
                "monthly_payment_duration": store.get("monthly_payment_duration"),
                "installment_total": _installment_total(store),
                "total_price": str(store.get("total") or "")[:100] or None,
                "source_price": comparable_source_price,
                "price_comparison": price_comparison,
                "availability": availability,
                "availability_evidence": details_text or None,
                "shipping": str(store.get("shipping") or "").strip()[:250] or None,
            },
            "note": "Oferta localizada no Google Product. Confirmar manualmente identidade, variante, preço final, frete e estoque no marketplace antes de qualquer aprovação.",
        })
        stats["product_details_accepted_stores"] += 1
    # A primeira página pode conter apenas vendedores externos ou anúncios
    # inválidos. Se o Google informar paginação, fazemos uma única tentativa
    # adicional — e somente quando ainda não existe nenhuma oferta elegível.
    next_page_token = str(payload.get("stores_next_page_token") or "").strip()
    if allow_pagination and not candidates and page_token and next_page_token and not _pagination_token:
        next_stats = {}
        next_candidates = _product_detail_candidates(
            source_title, shopping_item, api_key, timeout, next_stats,
            source_price=source_price, _pagination_token=next_page_token,
        )
        stats["product_details_queries"] += int(next_stats.get("product_details_queries") or 0)
        stats["product_details_raw_stores"] += int(next_stats.get("product_details_raw_stores") or 0)
        stats["product_details_accepted_stores"] += int(next_stats.get("product_details_accepted_stores") or 0)
        for key, count in (next_stats.get("product_details_rejected_stores") or {}).items():
            stats["product_details_rejected_stores"][key] = stats["product_details_rejected_stores"].get(key, 0) + count
        for host, count in (next_stats.get("product_details_store_hosts_seen") or {}).items():
            stats["product_details_store_hosts_seen"][host] = stats["product_details_store_hosts_seen"].get(host, 0) + count
        for sample in next_stats.get("product_details_rejected_store_samples") or []:
            if len(stats["product_details_rejected_store_samples"]) < 10:
                stats["product_details_rejected_store_samples"].append(sample)
        stats["product_details_pagination_used"] = True
        stats["product_details_status"] = next_stats.get("product_details_status") or "no_eligible_marketplace_stores"
        return next_candidates

    stats["product_details_pagination_used"] = bool(_pagination_token)
    stats["product_details_status"] = "ok" if candidates else "no_eligible_marketplace_stores"
    return candidates

def search_candidates(title: str, api_key: str, timeout: int = 45, diagnostics: dict | None = None, preferred_marketplace: str | None = None, source_price: float | None = None) -> list[dict]:
    """Executa uma consulta Google Shopping; aceita apenas links diretos dos 3 marketplaces."""
    if not api_key or not api_key.strip():
        raise ValueError("SERPAPI_API_KEY não configurada")
    params = urllib.parse.urlencode({
        "engine": "google_shopping",
        "q": build_query(title),
        "gl": "br",
        "hl": "pt",
        "api_key": api_key.strip(),
    })
    stats = diagnostics if diagnostics is not None else {}
    stats["search_query"] = build_query(title)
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
    shopping_results = payload.get("shopping_results", []) if isinstance(payload, dict) else []
    stats.update({
        "raw_shopping_results": len(shopping_results),
        "preferred_marketplace": preferred_marketplace,
        "accepted_marketplace_results": 0,
        "rejected_missing_title": 0,
        "rejected_missing_url": 0,
        "rejected_non_marketplace_or_indirect_url": 0,
        "rejected_invalid_marketplace_identity": 0,
        "rejected_security_or_captcha": 0,
        "rejected_duplicate": 0,
        "marketplace_hosts_seen": {},
        "url_hosts_by_field": {},
        "source_labels_seen": {},
        "shopping_result_samples": [],
        "product_details_queries": 0,
        "total_serpapi_queries": 1,
        "product_details_status": "not_attempted",
    })
    for item in shopping_results:
        if not isinstance(item, dict):
            stats["rejected_non_marketplace_or_indirect_url"] += 1
            continue
        title_text = str(item.get("title") or "").strip()
        if not title_text:
            stats["rejected_missing_title"] += 1
            continue
        result_assessment = assess_marketplace_candidate(title, title_text)
        if len(stats["shopping_result_samples"]) < 10:
            raw_product_url = str(item.get("product_link") or item.get("link") or "")
            raw_host = (urllib.parse.urlsplit(raw_product_url).hostname or "<invalid>").lower() if raw_product_url else "<missing>"
            stats["shopping_result_samples"].append({
                "title": title_text[:180],
                "source": str(item.get("source") or "")[:120],
                "host": raw_host,
                "assessment_status": result_assessment.get("status"),
                "assessment_score": result_assessment.get("score"),
                "source_model_codes": result_assessment.get("source_model_codes", []),
                "candidate_model_codes": result_assessment.get("candidate_model_codes", []),
                "has_product_id": bool(item.get("product_id")),
                "has_page_token": bool(item.get("immersive_product_page_token")),
            })
        url, url_status, observed_hosts = _shopping_result_url(item)
        for field, host in observed_hosts.items():
            bucket = stats["url_hosts_by_field"].setdefault(field, {})
            bucket[host] = bucket.get(host, 0) + 1
        source = str(item.get("source") or "").strip()[:160]
        if source:
            stats["source_labels_seen"][source] = stats["source_labels_seen"].get(source, 0) + 1
        if not url:
            stats["rejected_" + url_status] += 1
            continue
        parsed = urllib.parse.urlsplit(url)
        host = (parsed.hostname or "").lower()
        marketplace = _marketplace_for_host(host)
        stats["marketplace_hosts_seen"][host] = stats["marketplace_hosts_seen"].get(host, 0) + 1
        identity = marketplace_identity(url, {})
        if not marketplace or not identity or identity[0] != marketplace or not identity[1]:
            stats["rejected_invalid_marketplace_identity"] += 1
            continue
        normalized_title = normalize_title(title_text)
        if re.search(r"\b(?:seguranca|security|captcha|robot|resultado da busca|navegador|browser|verifique|humano|human)\b", normalized_title, re.I):
            stats["rejected_security_or_captcha"] += 1
            continue
        normalized_url = canonical_url(url)
        if normalized_url in seen:
            stats["rejected_duplicate"] += 1
            continue
        seen.add(normalized_url)
        # Shopping fornece preço estruturado, mas só o tratamos como BRL se o retorno
        # trouxer explicitamente R$. extracted_price numérico, isoladamente, não basta.
        price = _shopping_price(item)
        source = str(item.get("source") or "").strip()[:160]
        snippet_parts = [str(item.get(k) or "") for k in ("snippet", "delivery", "second_hand_condition")]
        snippet = " | ".join(part for part in snippet_parts if part)[:1500]
        external_marketplace, external_id = identity
        ranking = score_lead(title_text + " " + snippet, "serpapi-google-shopping", price)
        lead_id = hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()
        assessment = assess_marketplace_candidate(title, title_text)
        candidates.append({
            "lead_id": lead_id,
            "title": title_text[:500],
            "description": " | ".join(part for part in (source, snippet) if part)[:1500],
            "url": url,
            "source": "serpapi-google-shopping",
            "domain": (parsed.hostname or "").lower(),
            "detected_price": price,
            "published_at": None,
            "category": classify_category(title_text),
            "discovery_score": ranking["score"],
            "signals": ranking["signals"],
            "age_hours": None,
            "status": "search_result_candidate",
            "marketplace_hint": marketplace,
            "match_assessment": assessment,
            "product": {
                "marketplace": marketplace,
                "external_id": external_id,
                "title": title_text[:500],
                "product_url": url,
                "identity_basis": "marketplace_id",
                "match_assessment": assessment,
                "seller": source or None,
                "price_evidence": "google_shopping_explicit_brl" if price is not None else None,
            },
            "note": "Resultado do Google Shopping via SerpApi. Confirmar modelo, variante, vendedor, preço atual, frete e disponibilidade antes de cadastrar.",
        })
        stats["accepted_marketplace_results"] += 1

    # Google Shopping product_link costuma apontar para o Google.
    # Tentamos até três produtos resolvíveis; se um não trouxer oferta válida,
    # avançamos para o próximo resultado em vez de encerrar a descoberta.
    if stats["accepted_marketplace_results"] == 0:
        identified_items = []
        for item in shopping_results:
            if not isinstance(item, dict) or not (
                str(item.get("immersive_product_page_token") or "").strip()
                or str(item.get("product_id") or "").strip()
            ):
                continue
            item_title = str(item.get("title") or "").strip()
            # Não confundir o produto com peças/acessórios citados junto ao modelo.
            accessory_terms = r"\b(?:cesto|peca|pecas|reposicao|reparo|suporte|capa|pelicula|refil|filtro|carcaca|bateria avulsa|carregador avulso)\b"
            if re.search(accessory_terms, normalize_title(item_title)) and not re.search(accessory_terms, normalize_title(title)):
                bucket = stats.setdefault("shopping_results_skipped_before_detail", {})
                bucket["accessory_or_component"] = bucket.get("accessory_or_component", 0) + 1
                continue
            assessment = assess_marketplace_candidate(title, item_title)
            if not _detail_lookup_eligible(assessment):
                bucket = stats.setdefault("shopping_results_skipped_before_detail", {})
                reason = str(assessment.get("status") or "unknown")
                bucket[reason] = bucket.get(reason, 0) + 1
                continue
            identified_items.append((item, assessment))

        def detail_priority(entry: tuple) -> tuple:
            item, assessment = entry
            source = normalize_title(str(item.get("source") or ""))
            hint = normalize_title(str(preferred_marketplace or ""))
            aliases = {
                "mercado-livre": ("mercado livre", "mercadolivre"),
                "amazon": ("amazon",),
                "shopee": ("shopee",),
            }
            preferred_terms = aliases.get(hint, (hint,) if hint else ())
            if preferred_terms and any(term in source for term in preferred_terms):
                marketplace_rank = 0
            elif any(term in source for term in ("amazon", "shopee", "mercado livre", "mercadolivre")):
                marketplace_rank = 1
            else:
                marketplace_rank = 2
            has_page_token = 0 if str(item.get("immersive_product_page_token") or "").strip() else 1
            source_models = set(assessment.get("source_model_codes") or [])
            candidate_models = set(assessment.get("candidate_model_codes") or [])
            shared_model = bool(source_models & candidate_models)
            match_rank = 0 if assessment.get("status") == "strong_candidate" or shared_model else 1
            preferred_rank = 0 if marketplace_rank == 0 else 1
            # Resultados originados em marketplaces têm prioridade sobre lojas
            # externas, sem exigir correspondência exata de produto.
            # A aderência ao produto vem antes do marketplace preferido:
            # evita aprofundar um resultado genérico só porque a loja coincide.
            return (match_rank, preferred_rank, marketplace_rank, -int(assessment.get("score") or 0), has_page_token)

        identified_items.sort(key=detail_priority)
        # Deduplicar depois da ordenação preserva o resultado melhor ranqueado
        # (por exemplo, o marketplace preferido em vez de uma loja externa).
        unique_items = []
        seen_detail_products = set()
        for item, assessment in identified_items:
            candidate_models = tuple(assessment.get("candidate_model_codes") or [])
            product_signature = ("model", candidate_models) if candidate_models else (
                "title", normalize_title(str(item.get("title") or ""))
            )
            if product_signature in seen_detail_products:
                bucket = stats.setdefault("shopping_results_skipped_before_detail", {})
                bucket["duplicate_product_model"] = bucket.get("duplicate_product_model", 0) + 1
                continue
            seen_detail_products.add(product_signature)
            unique_items.append((item, assessment))
        identified_items = unique_items
        stats["product_details_attempted_items"] = []
        stats["product_details_pagination_used"] = False
        stats["product_details_identifier"] = None
        stats["product_details_engine"] = None
        stats["product_details_queries"] = 0
        stats["product_details_raw_stores"] = 0
        stats["product_details_accepted_stores"] = 0
        stats["product_details_rejected_stores"] = {}
        stats["product_details_store_hosts_seen"] = {}
        stats["product_details_rejected_store_samples"] = []
        stats["product_details_status"] = "skipped_no_matching_shopping_result"
        for detail_item, shopping_assessment in identified_items[:MAX_SERPAPI_QUERIES_PER_DISCOVERY - 1]:
            detail_stats = {}
            if not stats.get("product_details_source_label"):
                stats["product_details_source_label"] = str(detail_item.get("source") or "")[:160]
                stats["product_details_shopping_match_assessment"] = shopping_assessment
            detail_candidates = _product_detail_candidates(
                title, detail_item, api_key, timeout, detail_stats,
                source_price=source_price, allow_pagination=False,
            )
            stats["product_details_attempted_items"].append({
                "title": str(detail_item.get("title") or "")[:180],
                "source": str(detail_item.get("source") or "")[:120],
                "status": detail_stats.get("product_details_status"),
                "offers": len(detail_candidates),
            })
            stats["product_details_queries"] += int(detail_stats.get("product_details_queries") or 0)
            if not stats.get("product_details_identifier"):
                stats["product_details_identifier"] = detail_stats.get("product_details_identifier")
                stats["product_details_engine"] = detail_stats.get("product_details_engine")
            stats["product_details_status"] = detail_stats.get("product_details_status") or stats["product_details_status"]
            stats["product_details_pagination_used"] = bool(
                stats.get("product_details_pagination_used") or detail_stats.get("product_details_pagination_used")
            )
            if detail_stats.get("product_details_error"):
                stats["product_details_error"] = detail_stats["product_details_error"]
            stats["product_details_raw_stores"] += int(detail_stats.get("product_details_raw_stores") or 0)
            stats["product_details_accepted_stores"] += int(detail_stats.get("product_details_accepted_stores") or 0)
            for key, count in (detail_stats.get("product_details_rejected_stores") or {}).items():
                stats["product_details_rejected_stores"][key] = stats["product_details_rejected_stores"].get(key, 0) + count
            for host, count in (detail_stats.get("product_details_store_hosts_seen") or {}).items():
                stats["product_details_store_hosts_seen"][host] = stats["product_details_store_hosts_seen"].get(host, 0) + count
            for sample in detail_stats.get("product_details_rejected_store_samples") or []:
                if len(stats["product_details_rejected_store_samples"]) < 20:
                    stats["product_details_rejected_store_samples"].append(sample)
            if detail_stats.get("product_details_pagination_used"):
                stats["product_details_pagination_used"] = True
            candidates.extend(detail_candidates)
            if detail_candidates:
                stats["product_details_status"] = "ok"
                break
            if detail_stats.get("product_details_status") == "error":
                error_text = str(detail_stats.get("product_details_error") or "").lower()
                # Token sem página de produto não deve encerrar a busca: tente
                # o próximo resultado. Erros de limite/rede encerram para não
                # multiplicar chamadas inúteis.
                if "hasn't returned any results" in error_text or "no results" in error_text:
                    continue
                break
        if not identified_items:
            stats["product_details_queries"] = 0
            stats["product_details_raw_stores"] = 0
            stats["product_details_accepted_stores"] = 0
            stats["product_details_rejected_stores"] = {}
            stats["product_details_store_hosts_seen"] = {}
            stats["product_details_status"] = "skipped_no_matching_shopping_result"

    stats["max_serpapi_queries"] = MAX_SERPAPI_QUERIES_PER_DISCOVERY
    stats["total_serpapi_queries"] = 1 + int(stats.get("product_details_queries") or 0)
    if stats["total_serpapi_queries"] > MAX_SERPAPI_QUERIES_PER_DISCOVERY:
        raise RuntimeError("Limite interno de consultas SerpApi excedido")
    return candidates


def discover_one_rotating(leads: list[dict], api_key: str, rotation_seed: int = 0) -> tuple[list[dict], dict]:
    """Executa no máximo 2 consultas SerpApi: Shopping + um detalhamento, sem paginação."""
    if not leads:
        return [], {"status": "no_leads", "queries": 0, "provider": "serpapi_google_shopping"}
    if isinstance(rotation_seed, bool) or not isinstance(rotation_seed, int) or rotation_seed < 0:
        raise ValueError("rotation_seed precisa ser inteiro não negativo")
    eligible = [lead for lead in leads if str(lead.get("title") or "").strip()]
    if not eligible:
        return [], {"status": "no_eligible_leads", "queries": 0, "provider": "serpapi_google_shopping"}
    # Quando existem leads com código de modelo comercial, prioriza esses itens.
    # Isso evita gastar a consulta única em produtos genéricos sem identidade suficiente.
    def has_specific_model_code(lead: dict) -> bool:
        normalized = normalize_title(str(lead.get("title") or ""))
        for token in normalized.split():
            if len(token) < 4:
                continue
            if re.fullmatch(r"\d+(?:gb|tb|hz|w|v|mah|ml|mm|cm|l)|\d{3,4}[hup]|(?:ddr|lpddr)\d+|(?:rtx|gtx|rx)\d{3,4}", token):
                continue
            if re.fullmatch(r"[a-z]{2,8}\d[a-z0-9]*|\d{1,4}[a-z]{1,8}\d[a-z0-9]*", token):
                return True
        return False

    def priority(lead: dict) -> tuple:
        normalized = normalize_title(str(lead.get("title") or ""))
        score = 0
        if has_specific_model_code(lead):
            score += 12
        if re.search(r"\b[a-z]{2,}\b", normalized):
            score += 2
        if re.search(r"\b[a-z]{1,5}[- ]?\w*\d\w*\b", normalized):
            score += 4
        score += min(3, len(re.findall(r"\b\d+(?:[.,]\d+)?\s*(?:gb|tb|w|v|mah|hz|ml|l)\b", normalized)))
        if lead.get("marketplace_hint"):
            score += 1
        return (-score, str(lead.get("lead_id") or ""), str(lead.get("title") or ""))

    coded_leads = [lead for lead in eligible if has_specific_model_code(lead)]
    pool = sorted(coded_leads or eligible, key=priority)[:10]
    lead = pool[rotation_seed % len(pool)]
    try:
        diagnostics = {}
        results = search_candidates(lead["title"], api_key, diagnostics=diagnostics, preferred_marketplace=lead.get("marketplace_hint"), source_price=lead.get("detected_price"))
        for candidate in results:
            assessment = candidate.get("match_assessment") if isinstance(candidate.get("match_assessment"), dict) else {}
            relationship = "related_alternative" if assessment.get("match_level") == "related" else "strong_candidate"
            candidate["source_lead"] = {
                "lead_id": lead.get("lead_id"),
                "title": str(lead.get("title") or "")[:500],
                "detected_price": lead.get("detected_price"),
            }
            candidate["opportunity_classification"] = {
                "type": relationship,
                "label": "Alternativa relacionada — não é o mesmo produto" if relationship == "related_alternative" else "Correspondência forte — validar anúncio",
                "is_confirmed_match": False,
            }
            product = candidate.get("product") if isinstance(candidate.get("product"), dict) else {}
            product["source_lead_id"] = lead.get("lead_id")
            product["source_lead_title"] = str(lead.get("title") or "")[:500]
            product["opportunity_type"] = relationship
            product["opportunity_label"] = candidate["opportunity_classification"]["label"]
            candidate["product"] = product
        return results, {
            "status": "ok", "queries": int(diagnostics.get("total_serpapi_queries") or 1),
            "provider": "serpapi_google_shopping_plus_product" if diagnostics.get("product_details_queries") else "serpapi_google_shopping",
            "diagnostics": diagnostics,
            "source_lead_id": lead.get("lead_id"), "source_lead_title": lead.get("title"),
            "eligible_leads": len(eligible), "qualified_leads": len(pool), "results": len(results),
        }
    except Exception as exc:
        return [], {"status": "error", "queries": 1, "provider": "serpapi_google_shopping",
                    "source_lead_id": lead.get("lead_id"), "error": str(exc)[:180]}
