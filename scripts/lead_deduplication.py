"""Detecção conservadora de possíveis leads duplicados; nunca mescla registros."""
from __future__ import annotations
from itertools import combinations
import re
from product_identity import identify_product, normalize_title

STOPWORDS = {
    "com", "para", "de", "da", "do", "das", "dos", "e", "em", "no", "na",
    "por", "apenas", "oferta", "promocao", "promo", "desconto", "pix",
    "novo", "nova", "original", "oficial", "produto", "unidade", "un",
    "r", "ml", "g", "kg", "w", "v", "hz",
}
COLORS = {
    "preto", "preta", "branco", "branca", "azul", "vermelho", "vermelha",
    "verde", "prata", "grafite", "lilas", "creme", "rosa", "dourado",
    "dourada", "black", "white", "blue", "red", "green", "silver",
}
CATEGORIES = {
    "air_fryer": {"air", "fryer", "fritadeira"},
    "geladeira": {"geladeira", "refrigerador"},
    "notebook": {"notebook", "laptop"},
    "panelas": {"panela", "panelas"},
}


def _title(lead):
    product = lead.get("product")
    if isinstance(product, dict) and product.get("title"):
        return str(product["title"])
    return str(lead.get("title") or "")


def _tokens(title):
    normalized = normalize_title(re.sub(r"r\$\s*[\d.,]+", " ", title, flags=re.I))
    return {
        token for token in normalized.split()
        if token not in STOPWORDS and len(token) > 1 and not token.isdigit()
    }


def _category_family(title, category):
    tokens = set(normalize_title(title).split())
    for family, words in CATEGORIES.items():
        if tokens & words:
            return family
    return category or "outros"


def _model_codes(identity):
    return {
        token for token in identity.get("model_tokens", [])
        if sum(char.isalpha() for char in token) >= 2
        and sum(char.isdigit() for char in token) >= 2
    }


def compare_leads(left, right, threshold=0.78):
    """Retorna candidato apenas com marca/família e texto fortemente coincidentes."""
    left_title, right_title = _title(left), _title(right)
    if not left_title or not right_title:
        return None
    left_identity, right_identity = identify_product(left_title), identify_product(right_title)
    left_brand, right_brand = left_identity.get("brand"), right_identity.get("brand")
    if not left_brand or left_brand != right_brand:
        return None
    if _category_family(left_title, left.get("category")) != _category_family(right_title, right.get("category")):
        return None

    left_models, right_models = _model_codes(left_identity), _model_codes(right_identity)
    if left_models and right_models and left_models.isdisjoint(right_models):
        return None

    left_colors = set(left_identity.get("variant_tokens", [])) & COLORS
    right_colors = set(right_identity.get("variant_tokens", [])) & COLORS
    if left_colors and right_colors and left_colors.isdisjoint(right_colors):
        return None

    a, b = _tokens(left_title), _tokens(right_title)
    if not a or not b:
        return None
    similarity = len(a & b) / len(a | b)
    containment = len(a & b) / min(len(a), len(b))
    if similarity < threshold and containment < 0.90:
        return None
    return {
        "left_lead_id": left.get("lead_id"),
        "right_lead_id": right.get("lead_id"),
        "left_title": left_title,
        "right_title": right_title,
        "left_source": left.get("source") or left.get("domain"),
        "right_source": right.get("source") or right.get("domain"),
        "left_price": left.get("detected_price"),
        "right_price": right.get("detected_price"),
        "brand": left_brand,
        "similarity": round(similarity, 3),
        "containment": round(containment, 3),
        "review_required": True,
        "auto_merge": False,
        "reason": "same_brand_category_and_high_title_overlap",
    }


def find_duplicate_lead_candidates(leads, threshold=0.78):
    """Produz pares para revisão humana; não altera nem remove leads."""
    candidates = []
    for left, right in combinations(leads, 2):
        candidate = compare_leads(left, right, threshold=threshold)
        if candidate:
            candidates.append(candidate)
    return sorted(candidates, key=lambda item: (item["similarity"], item["containment"]), reverse=True)


def annotate_duplicate_candidates(leads, candidates):
    """Anexa alertas resumidos ao JSON ingerido, sem modificar status nem identidade."""
    by_id = {lead.get("lead_id"): lead for lead in leads if lead.get("lead_id")}
    annotations = {lead_id: [] for lead_id in by_id}
    for candidate in candidates:
        left_id, right_id = candidate.get("left_lead_id"), candidate.get("right_lead_id")
        left, right = by_id.get(left_id), by_id.get(right_id)
        if not left or not right:
            continue
        annotations[left_id].append({
            "lead_id": right_id, "title": _title(right)[:180],
            "source": right.get("source") or right.get("domain"),
            "price": right.get("detected_price"),
            "similarity": candidate.get("similarity"),
        })
        annotations[right_id].append({
            "lead_id": left_id, "title": _title(left)[:180],
            "source": left.get("source") or left.get("domain"),
            "price": left.get("detected_price"),
            "similarity": candidate.get("similarity"),
        })
    for lead_id, matches in annotations.items():
        if not matches:
            continue
        lead = by_id[lead_id]
        product = lead.get("product")
        if not isinstance(product, dict):
            product = {}
        product["duplicate_review_required"] = True
        product["possible_duplicate_leads"] = matches[:5]
        lead["product"] = product
    return leads
