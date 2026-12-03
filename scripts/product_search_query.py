"""Normalização conservadora de consultas de produtos para marketplaces."""
import re
import unicodedata

_PRICE = re.compile(r"\s*(?:por|a partir de|de)\s*R\$\s*[\d.,]+.*$", re.I)
_TRAILING_PROMO = re.compile(r"\s+(?:no pix|à vista|com cupom|cupom|promoção|oferta|imperdível|frete grátis).*$", re.I)
_SPACE = re.compile(r"\s+")

def normalize_product_query(title: str) -> str:
    """Remove preço e linguagem promocional, preservando marca, modelo e variante."""
    value = unicodedata.normalize("NFKC", str(title or "")).strip()
    value = _PRICE.sub("", value)
    value = re.sub(r"\\s*[|–—-]\\s*(?:amazon(?:\\.com\\.br)?|mercado\\s*livre|mercadolivre|shopee)(?:\\.com\\.br)?\\s*$", "", value, flags=re.I)
    value = _TRAILING_PROMO.sub("", value)
    value = re.sub(r"[|•]+", " ", value)
    value = _SPACE.sub(" ", value).strip(" -,:;")
    return value[:180]
