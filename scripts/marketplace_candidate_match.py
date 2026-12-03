"""Avaliação conservadora da relevância de resultados de marketplace."""
from __future__ import annotations

import re
from product_identity import identify_product, normalize_title
from product_search_query import normalize_product_query

_GENERIC = {
    "de", "da", "do", "das", "dos", "com", "para", "por", "em", "e",
    "produto", "original", "oficial", "novo", "nova", "oferta", "promocao",
    "garrafa", "squeeze", "panela", "eletrica", "eletrico", "notebook",
    "celular", "smartphone", "controle", "sem", "fio", "unidade",
}
_SPEC = re.compile(r"(?<![a-z0-9])(\d+(?:[.,]\d+)?)\s*(ml|l|gb|tb|w|v|hz|mah|pol|polegadas)(?![a-z])", re.I)


def _specs(value: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for number, unit in _SPEC.findall(str(value or "").lower()):
        key = unit.lower()
        if key == "v":
            continue  # Tensão é tratada separadamente para não duplicar o conflito.
        normalized = number.replace(",", ".")
        if normalized not in found.setdefault(key, []):
            found[key].append(normalized)
    return found


def assess_marketplace_candidate(source_title: str, candidate_title: str) -> dict:
    """Não confirma anúncios; classifica aderência textual e conflitos explícitos."""
    source = normalize_title(normalize_product_query(source_title))
    candidate = normalize_title(normalize_product_query(candidate_title))
    source_tokens = {t for t in source.split() if len(t) > 2 and t not in _GENERIC}
    candidate_tokens = {t for t in candidate.split() if len(t) > 2 and t not in _GENERIC}
    matched = sorted(source_tokens & candidate_tokens)
    missing = sorted(source_tokens - candidate_tokens)
    coverage = len(matched) / len(source_tokens) if source_tokens else 0.0

    source_identity = identify_product(source_title)
    candidate_identity = identify_product(candidate_title)
    conflicts = []
    source_brand, candidate_brand = source_identity.get("brand"), candidate_identity.get("brand")
    if source_brand and candidate_brand and source_brand != candidate_brand:
        conflicts.append({"spec": "brand", "source": source_brand, "candidate": candidate_brand})
    # Comparar códigos de modelo de produto, não números de RAM/SSD, CPU ou GPU.
    # Títulos truncados sem código explícito permanecem em revisão, não são rejeitados.
    source_models = {
        token for token in source.split()
        if re.fullmatch(r"[a-z]{1,4}\d{2,}[a-z0-9]*", token)
    }
    candidate_models = {
        token for token in candidate.split()
        if re.fullmatch(r"[a-z]{1,4}\d{2,}[a-z0-9]*", token)
    }
    if source_models and candidate_models and source_models.isdisjoint(candidate_models):
        conflicts.append({"spec": "model", "source": sorted(source_models), "candidate": sorted(candidate_models)})
    color_tokens = {"preto", "preta", "branco", "branca", "azul", "vermelho", "vermelha", "verde", "prata", "grafite", "lilas", "creme", "rosa", "dourado", "dourada", "black", "white", "blue", "red", "green", "silver", "graphite", "lavender", "cream", "pink", "gold"}
    source_colors = set(source_identity.get("variant_tokens") or []) & color_tokens
    candidate_colors = set(candidate_identity.get("variant_tokens") or []) & color_tokens
    missing_variant = bool(source_colors and not candidate_colors)
    if source_colors and candidate_colors and source_colors.isdisjoint(candidate_colors):
        conflicts.append({"spec": "color", "source": sorted(source_colors), "candidate": sorted(candidate_colors)})
    source_specs, candidate_specs = _specs(source_title), _specs(candidate_title)
    for unit, values in source_specs.items():
        other = candidate_specs.get(unit, [])
        # Comparar a ordem apenas quando ambos os títulos informam a mesma
        # quantidade de especificações daquela unidade. Assim 16GB RAM + 512GB
        # SSD não conflita com um título truncado que só menciona 8GB, mas
        # conflita quando ambos informam RAM e SSD e os valores divergem.
        if other and len(values) == len(other) and values != other:
            conflicts.append({"spec": unit, "source": values, "candidate": other})

    source_voltage = {x.replace(" ", "") for x in re.findall(r"(?<!\d)(?:110|127|220|bivolt)(?:\s*v)?(?!\d)", source_title, re.I)}
    candidate_voltage = {x.replace(" ", "") for x in re.findall(r"(?<!\d)(?:110|127|220|bivolt)(?:\s*v)?(?!\d)", candidate_title, re.I)}
    if source_voltage and candidate_voltage and source_voltage.isdisjoint(candidate_voltage):
        conflicts.append({"spec": "voltage", "source": sorted(source_voltage), "candidate": sorted(candidate_voltage)})

    if conflicts:
        status = "variant_conflict"
    elif missing_variant:
        status = "manual_review"
    elif coverage >= 0.70 and len(matched) >= 2:
        status = "strong_candidate"
    elif coverage >= 0.35 and len(matched) >= 1:
        status = "manual_review"
    else:
        status = "low_relevance"

    return {
        "status": status,
        "score": round(coverage * 100),
        "matched_tokens": matched[:20],
        "missing_tokens": missing[:20],
        "variant_conflicts": conflicts,
        "is_confirmed_match": False,
    }
