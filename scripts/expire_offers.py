#!/usr/bin/env python3
"""Expira ofertas vencidas no ambiente Compra de Boa selecionado.

GARIMPEIRO_API_URL aceita um subdomínio HTTPS de Preview ou https://compradeboa.com.
A API de produção permanece bloqueada até GARIMPEIRO_PRODUCTION_ENABLED=true.
"""
import json
import os
import urllib.parse
import urllib.request


def validate_api_url(base_url):
    parsed = urllib.parse.urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    allowed_host = (host.endswith(".compra-deboa.pages.dev") and host != "compra-deboa.pages.dev") or host == "compradeboa.com"
    return parsed.scheme == "https" and allowed_host and not parsed.username and not parsed.password and parsed.port in (None, 443)


def expire_offers(base_url, token):
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/admin/expire-offers",
        data=b"{}",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        raise SystemExit(
            f"API retornou HTTP {error.code} em {error.url}. "
            f"Resposta: {body[:1000] or '(sem corpo)'}"
        ) from error


def main():
    base_url = os.environ.get("GARIMPEIRO_API_URL", "").strip()
    token = os.environ.get("GARIMPEIRO_ADMIN_TOKEN", "").strip()
    if not base_url or not token:
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN.")
    if not validate_api_url(base_url):
        raise SystemExit("GARIMPEIRO_API_URL precisa ser HTTPS em um Preview Pages ou em https://compradeboa.com.")

    result = expire_offers(base_url, token)
    print(f"Ofertas expiradas nesta execução: {int(result.get('expired', 0))}")
    print("Nenhuma oferta foi aprovada ou publicada.")


if __name__ == "__main__":
    main()
