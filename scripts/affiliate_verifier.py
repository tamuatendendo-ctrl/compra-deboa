"""Verificação conservadora do destino final de links afiliados.

Este módulo NÃO segue redirects nem acessa a internet. Recebe a URL final já
resolvida por um componente de rede confiável e compara o identificador exato.
Qualquer ambiguidade mantém o vínculo pendente.
"""
import re
from urllib.parse import urlparse, unquote


def identify_destination(marketplace: str, final_url: str) -> str | None:
    parsed = urlparse(final_url)
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    path = unquote(parsed.path)

    if marketplace == "amazon":
        if host not in {"amazon.com.br", "www.amazon.com.br"}:
            return None
        match = re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?]|$)", path, re.I)
        return match.group(1).upper() if match else None

    if marketplace == "mercado-livre":
        if host not in {"mercadolivre.com.br", "www.mercadolivre.com.br",
                        "produto.mercadolivre.com.br"}:
            return None
        match = re.search(r"(?:^|[/_-])(MLB-?\d{6,})(?:[/?._-]|$)", path, re.I)
        return match.group(1).upper().replace("-", "") if match else None

    if marketplace == "shopee":
        if host not in {"shopee.com.br", "www.shopee.com.br"}:
            return None
        match = re.search(r"/product/\d+/(\d+)(?:[/?]|$)", path)
        if match:
            return match.group(1)
        match = re.search(r"-i\.\d+\.(\d+)(?:[/?]|$)", path)
        return match.group(1) if match else None

    return None


def verify_affiliate_destination(
    marketplace: str, expected_external_id: str | None, final_url: str | None
) -> dict:
    if not expected_external_id:
        return {"status": "pending", "reason": "external_id_unconfirmed"}
    if not final_url:
        return {"status": "pending", "reason": "final_url_not_resolved"}
    actual = identify_destination(marketplace, final_url)
    if actual is None:
        return {"status": "pending", "reason": "destination_unrecognized"}
    if actual.casefold() != str(expected_external_id).casefold():
        return {"status": "invalid", "reason": "product_id_mismatch", "actual_id": actual}
    return {"status": "verified", "reason": "exact_product_id_match", "actual_id": actual}
