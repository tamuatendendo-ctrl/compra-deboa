"""Identidade conservadora de produtos; não mescla variantes automaticamente."""
from __future__ import annotations
import re
import unicodedata

GENERIC = {
    "com", "para", "de", "da", "do", "e", "em", "por", "novo", "nova",
    "original", "oficial", "produto", "unidade", "preto", "preta", "branco",
    "branca", "azul", "vermelho", "vermelha", "verde", "gb", "tb",
}
BRANDS = (
    "apple", "samsung", "motorola", "xiaomi", "redmi", "poco", "lenovo", "dell",
    "hp", "acer", "asus", "lg", "sony", "philips", "electrolux", "consul",
    "brastemp", "mondial", "britania", "arno", "oster", "philco", "midea",
    "panasonic", "tcl", "hisense", "gree", "elgin", "hq", "jbl", "bose", "beats",
    "edifier", "anker", "baseus", "ugreen", "sandisk", "crucial", "logitech",
    "razer", "hyperx", "corsair", "kingston", "gigabyte", "msi", "zotac",
    "sapphire", "xpg", "seagate", "garmin", "dji", "nike", "adidas", "puma",
    "asics", "olympikus", "lego", "mattel", "grow", "estrela", "nivea",
    "loreal", "pantene", "dove", "john", "frieda", "oral", "colgate",
    "tramontina", "brinox", "tupperware", "stanley", "invicta", "mor",
    "coza", "sanremo", "hering", "tefal", "cariuma", "levis", "ecko",
    "geonav", "owala", "eagle", "harpic", "scotch", "oxo", "wap", "hitway",
    "nautika", "penalty", "integralmedica", "soldiers", "darklab",
    "superframe", "attack shark", "intel", "amd", "nvidia", "microsoft", "nintendo",
)


def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or "").lower())
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def identify_product(title: str, marketplace: str | None = None, external_id: str | None = None) -> dict:
    normalized = normalize_title(title)
    tokens = normalized.split()
    brand = next((brand for brand in BRANDS if brand in tokens), None)
    # Modelos precisam misturar letras e números: "A55", "SM S921B", "WH1000XM5".
    model_tokens = []
    # Capacidades/unidades não são códigos de modelo (ex.: 435L, 440L, 256GB).
    capacity_pattern = re.compile(r"\d+(?:gb|tb|ml|l|w|v|hz|mah|mm|cm)")
    for token in tokens:
        # IPX4/IPX7 são índices de proteção, não identificadores de modelo.
        if re.fullmatch(r"ipx\d+", token) or capacity_pattern.fullmatch(token):
            continue
        if re.fullmatch(r"[a-z]\d|(?=.*[a-z])(?=.*\d)[a-z0-9-]{3,20}", token):
            model_tokens.append(token)
    model_prefixes = {"iphone", "ipad", "galaxy", "thinkpad", "ideapad", "vivobook", "zenbook", "macbook", "surface", "xps", "inspiron", "pavilion", "victus", "legion", "redmi", "poco"}
    for index, token in enumerate(tokens[:-1]):
        next_token = tokens[index + 1]
        if token in model_prefixes and re.fullmatch(r"\d{1,4}[a-z]?|[a-z]\d", next_token):
            model_tokens.append(token + next_token)
    model_tokens = list(dict.fromkeys(model_tokens))
    capacity_tokens = [token for token in tokens if re.fullmatch(r"\d+(?:gb|tb|ml|l)", token)]
    variant_tokens = [token for token in tokens if token in {"5g", "4g", "pro", "plus", "ultra", "max", "mini", "lite", "fe", "wifi", "wi-fi", "oled", "4k", "8k", "preto", "preta", "branco", "branca", "azul", "vermelho", "vermelha", "verde", "prata", "grafite", "lilas", "creme", "rosa", "dourado", "dourada", "black", "white", "blue", "red", "green", "silver", "graphite", "lavender", "cream", "pink", "gold"}]
    model_family_key = None
    model_variant_key = None
    if brand and model_tokens:
        # Família identifica o modelo-base; variante/capacidade permanecem na chave específica.
        model_family_key = "|".join((brand, ",".join(sorted(model_tokens))))
        model_variant_key = "|".join((brand, ",".join(model_tokens), ",".join(capacity_tokens), ",".join(variant_tokens)))
    identity = None
    identity_basis = "insufficient_title_evidence"
    if marketplace and external_id:
        identity = f"id:{marketplace.lower()}:{str(external_id).upper()}"
        identity_basis = "marketplace_id"
    elif model_variant_key:
        identity = model_variant_key
        identity_basis = "brand_model_variant"
    meaningful = [token for token in tokens if token not in GENERIC and len(token) > 1]
    return {
        "normalized_title": normalized,
        "brand": brand,
        "model_tokens": model_tokens,
        "capacity_tokens": capacity_tokens,
        "variant_tokens": variant_tokens,
        "identity_key": identity,
        "model_variant_key": model_variant_key,
        "model_family_key": model_family_key,
        "identity_basis": identity_basis,
        "title_tokens": meaningful,
        "auto_merge_safe": identity_basis == "marketplace_id",
    }


def compare_products(left: dict, right: dict) -> dict:
    """Compara duas identidades sem fundir variantes por similaridade aproximada."""
    left_key, right_key = left.get("identity_key"), right.get("identity_key")
    same = bool(left_key and right_key and left_key == right_key)
    model_match = bool(
        left.get("model_variant_key") and
        left.get("model_variant_key") == right.get("model_variant_key")
    )
    family_match = bool(
        left.get("model_family_key") and
        left.get("model_family_key") == right.get("model_family_key")
    )
    return {
        "same_product": same,
        "candidate_match": same or model_match or family_match,
        "confidence": "high" if same and left.get("identity_basis") == "marketplace_id" else "medium" if same or model_match or family_match else "insufficient",
        "merge_allowed": same and left.get("identity_basis") == right.get("identity_basis") == "marketplace_id",
        "review_required": (model_match or family_match) and not same,
        "reason": "identical_marketplace_id" if same and left.get("identity_basis") == "marketplace_id" else "title_model_variant_match_requires_review" if model_match and not same else "title_model_family_match_requires_review" if family_match and not same else "title_match_requires_review" if same else "identity_not_proven",
    }


def find_product_candidates(products: list[dict]) -> list[dict]:
    """Lista pares com mesmo modelo-base para revisão, preservando variantes e sem mesclar."""
    groups = {}
    for product in products:
        # Agrupa pelo modelo-base para que divergências de capacidade/cor também
        # apareçam para revisão, sem tratá-las como equivalentes.
        key = product.get("model_family_key") or product.get("model_variant_key")
        if key:
            groups.setdefault(key, []).append(product)
    candidates = []
    for key, group in groups.items():
        unique = {}
        for product in group:
            identity = product.get("identity_key") or product.get("normalized_title")
            unique.setdefault(identity, product)
        items = list(unique.values())
        for index, left in enumerate(items):
            for right in items[index + 1:]:
                comparison = compare_products(left, right)
                if comparison["candidate_match"] and comparison["review_required"]:
                    candidates.append({
                        "model_family_key": key,
                        "model_variant_key": left.get("model_variant_key"),
                        "left": {
                            "marketplace": left.get("marketplace"),
                            "external_id": left.get("external_id"),
                            "title": left.get("title") or left.get("normalized_title"),
                            "capacity_tokens": left.get("capacity_tokens") or [],
                            "variant_tokens": left.get("variant_tokens") or [],
                        },
                        "right": {
                            "marketplace": right.get("marketplace"),
                            "external_id": right.get("external_id"),
                            "title": right.get("title") or right.get("normalized_title"),
                            "capacity_tokens": right.get("capacity_tokens") or [],
                            "variant_tokens": right.get("variant_tokens") or [],
                        },
                        **comparison,
                    })
    return candidates
