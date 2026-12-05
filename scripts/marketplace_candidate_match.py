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


def _labeled_specs(value: str) -> dict[str, list[str]]:
    """Extrai capacidades cujo papel está explícito no título (RAM ou SSD)."""
    text = normalize_title(value)
    found: dict[str, list[str]] = {"ram": [], "storage": []}
    patterns = {
        "ram": (
            r"(?<![a-z0-9])(\d+(?:[.,]\d+)?)\s*gb\s*(?:de\s*)?(?:ram|ddr[345]?)\b",
            r"\b(?:ram|ddr[345]?)\s*(\d+(?:[.,]\d+)?)\s*gb\b",
        ),
        "storage": (
            r"(?<![a-z0-9])(\d+(?:[.,]\d+)?)\s*(gb|tb)\s*(?:ssd|hd|hdd)\b",
            r"\b(?:ssd|hd|hdd)\s*(\d+(?:[.,]\d+)?)\s*(gb|tb)\b",
        ),
    }
    for kind, expressions in patterns.items():
        for expression in expressions:
            for match in re.finditer(expression, text):
                groups = match.groups()
                number = groups[0].replace(",", ".")
                unit = groups[1].lower() if len(groups) > 1 and groups[1] else "gb"
                normalized = f"{number}{unit}"
                if normalized not in found[kind]:
                    found[kind].append(normalized)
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
    # Códigos de modelo podem começar por letras ou números (WAOD3, AB1030,
    # 15IAU7, FA607NUQ). Exclui capacidades/unidades para não confundir 220V,
    # 16GB, 512GB e 144Hz com o código comercial do produto.
    def model_codes(value: str) -> set[str]:
        codes = set()
        for token in normalize_title(value).split():
            if len(token) < 4:
                continue
            # Resolução de tela (ex.: 1600x900) é especificação, não SKU/modelo.
            if re.fullmatch(r"\d{3,4}x\d{3,4}", token):
                continue
            if re.fullmatch(r"\d+(?:gb|tb|hz|w|v|mah|ml|mm|cm|l)", token) or re.fullmatch(r"ipx\d+", token):
                continue
            # Processador, GPU e memória são especificações, não SKU do produto.
            if re.fullmatch(r"\d{3,4}[hup]|(?:ddr|lpddr)\d+|(?:rtx|gtx|rx)\d{3,4}|i[3579]\d*", token):
                continue
            if re.fullmatch(r"[a-z]{1,8}\d[a-z0-9]*|\d{1,4}[a-z]{1,8}[a-z0-9]*|\d{2,4}[a-z]{2,8}", token):
                codes.add(token)
        return codes

    source_models = model_codes(source_title)
    candidate_models = model_codes(candidate_title)
    shared_model_codes = source_models & candidate_models
    missing_model_code = bool(source_models and not candidate_models)
    partial_model_code_match = bool(source_models and candidate_models and shared_model_codes and source_models != candidate_models)
    if source_models and candidate_models and not shared_model_codes:
        conflicts.append({"spec": "model", "source": sorted(source_models), "candidate": sorted(candidate_models)})

    # CPU/GPU são variantes relevantes e não podem ser confundidas com SKU.
    def hardware_codes(value: str) -> dict[str, set[str]]:
        normalized_value = normalize_title(value)
        return {
            "cpu_tier": set(re.findall(r"\b(?:intel )?core ?([3579])\b|\bryzen ?([3579])\b", normalized_value)),
            "cpu_model": set(re.findall(r"\b(\d{3,4}[hup])\b", normalized_value)),
            "gpu_model": set(re.findall(r"\b((?:rtx|gtx|rx) ?\d{3,4})\b", normalized_value)),
        }

    source_hardware = hardware_codes(source_title)
    candidate_hardware = hardware_codes(candidate_title)
    for spec, values in source_hardware.items():
        other = candidate_hardware.get(spec, set())
        if values and other and values.isdisjoint(other):
            conflicts.append({"spec": spec, "source": sorted(map(str, values)), "candidate": sorted(map(str, other))})
    color_tokens = {"preto", "preta", "branco", "branca", "azul", "vermelho", "vermelha", "verde", "prata", "grafite", "lilas", "creme", "rosa", "dourado", "dourada", "black", "white", "blue", "red", "green", "silver", "graphite", "lavender", "cream", "pink", "gold"}
    source_colors = set(source_identity.get("variant_tokens") or []) & color_tokens
    candidate_colors = set(candidate_identity.get("variant_tokens") or []) & color_tokens
    missing_variant = bool(source_colors and not candidate_colors)
    if source_colors and candidate_colors and source_colors.isdisjoint(candidate_colors):
        conflicts.append({"spec": "color", "source": sorted(source_colors), "candidate": sorted(candidate_colors)})
    # Comparar RAM e armazenamento pelo rótulo explícito, mesmo quando o
    # título do anúncio omite uma das capacidades (ex.: 8GB RAM sem informar SSD).
    source_labeled, candidate_labeled = _labeled_specs(source_title), _labeled_specs(candidate_title)
    for kind, values in source_labeled.items():
        other = candidate_labeled.get(kind, [])
        if values and other and set(values).isdisjoint(other):
            conflicts.append({"spec": kind, "source": values, "candidate": other})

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
    missing_voltage = bool(source_voltage and not candidate_voltage)
    if source_voltage and candidate_voltage and source_voltage.isdisjoint(candidate_voltage):
        conflicts.append({"spec": "voltage", "source": sorted(source_voltage), "candidate": sorted(candidate_voltage)})

    # Nível alternativo: produtos da mesma categoria podem ser oportunidades
    # relacionadas mesmo quando modelo/marca divergem. Tensão elétrica continua
    # sendo conflito impeditivo para não sugerir substituição incompatível.
    category_groups = {
        "notebook": {"notebook", "laptop", "computador"},
        "geladeira": {"geladeira", "refrigerador"},
        "smartphone": {"smartphone", "celular", "telefone"},
        "tv": {"tv", "televisao", "smarttv"},
        "air_fryer": {"air", "fryer", "fritadeira"},
        "fone": {"fone", "headset", "headphone", "earbuds"},
        "secador": {"secador"},
        "panela": {"panela", "paneleira"},
        "lavadora": {"lavadora", "lava"},
        "monitor": {"monitor"},
        "aspirador": {"aspirador"},
        "bicicleta": {"bicicleta", "bike"},
        "lixadeira": {"lixadeira"},
        "cafeteira": {"cafeteira", "coffee"},
        "caixa_som": {"caixa de som", "speaker", "speakers", "alto falante", "soundbar"},
        "controle_videogame": {"controle", "gamepad", "joystick", "dualsense", "dualshock", "xbox controller"},
        "console": {"console", "playstation", "xbox", "nintendo", "videogame"},
        "camera": {"camera", "câmera", "action cam", "webcam"},
        "tablet": {"tablet", "ipad"},
        "ar_condicionado": {"ar condicionado", "climatizador"},
        "sound": {"microfone", "microphone", "headphone", "earbuds"},
        "ferramenta": {"furadeira", "parafusadeira", "lixadeira", "esmerilhadeira", "serra"},
        "roupa": {"camisa", "camiseta", "calca", "bermuda", "vestido", "jaqueta"},
        "calcado": {"tenis", "sapato", "bota", "sandalia"},
    }
    def category_family(value: str) -> str | None:
        normalized_value = normalize_title(value)
        words = set(normalized_value.split())
        # "Notebook" também significa caderno em inglês. Só classifica como
        # computador quando há contexto inequívoco de hardware/informática.
        if "notebook" in words:
            computer_context = {
                "laptop", "computador", "pc", "gamer", "gaming", "ryzen",
                "intel", "celeron", "pentium", "core", "ssd", "hdd", "ram",
                "rtx", "gtx", "geforce", "radeon", "amd", "windows",
                "ideapad", "vivobook", "thinkpad", "tuf", "nitro", "macbook",
                "zenbook", "pavilion", "victus", "legion", "xps", "aspire",
                "inspiron", "latitude", "chromebook",
            }
            has_model_code = any(
                re.fullmatch(r"[a-z]{2,8}\d[a-z0-9]*|\d{1,4}[a-z]{1,8}\d[a-z0-9]*", token)
                for token in words
            )
            if not (words & computer_context) and not has_model_code:
                return None
        for family, aliases in category_groups.items():
            for alias in aliases:
                normalized_alias = normalize_title(alias)
                if (" " in normalized_alias and normalized_alias in normalized_value) or (
                    " " not in normalized_alias and normalized_alias in words
                ):
                    return family
        return None
    source_category = category_family(source_title)
    candidate_category = category_family(candidate_title)
    same_category = bool(source_category and source_category == candidate_category)

    # Similaridade de palavras de categoria/função não prova identidade.
    # Para ser candidato forte, exige âncora compartilhada de marca ou modelo.
    shared_model = bool(source_models & candidate_models)
    shared_brand = bool(source_brand and candidate_brand and source_brand == candidate_brand)
    has_identity_anchor = bool(shared_model_codes) or (shared_brand and not source_models)

    if conflicts:
        status = "variant_conflict"
    elif missing_variant or missing_model_code or partial_model_code_match or missing_voltage:
        status = "manual_review"
    elif coverage >= 0.70 and len(matched) >= 2 and has_identity_anchor:
        status = "strong_candidate"
    elif coverage >= 0.35 and len(matched) >= 1:
        status = "manual_review"
    else:
        status = "low_relevance"

    # Alternativas da mesma família só são classificadas depois da triagem
    # principal; assim status já está definido e conflitos de tensão bloqueiam.
    related_candidate = bool(
        status != "strong_candidate"
        and same_category
        and not any(x.get("spec") == "voltage" for x in conflicts)
    )

    return {
        "status": status,
        "score": round(coverage * 100),
        "matched_tokens": matched[:20],
        "missing_tokens": missing[:20],
        "variant_conflicts": conflicts,
        "source_model_codes": sorted(source_models),
        "candidate_model_codes": sorted(candidate_models),
        "missing_model_code": missing_model_code,
        "missing_voltage": missing_voltage,
        "partial_model_code_match": partial_model_code_match,
        "is_confirmed_match": False,
        "source_category": source_category,
        "candidate_category": candidate_category,
        "related_candidate": related_candidate,
        "match_level": "exact_or_strong" if status == "strong_candidate" else ("related" if related_candidate else ("review" if status == "manual_review" else "low")),
    }
