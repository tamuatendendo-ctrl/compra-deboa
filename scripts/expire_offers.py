#!/usr/bin/env python3
"""Expira ofertas vencidas no ambiente Preview do Cloudflare Pages.

Variáveis obrigatórias:
  GARIMPEIRO_API_URL=https://<preview>.compra-deboa.pages.dev
  GARIMPEIRO_ADMIN_TOKEN=<secret ADMIN_TOKEN>

O destino é restrito a previews *.compra-deboa.pages.dev para impedir execução
acidental contra o domínio de produção.
"""
import json
import os
import urllib.parse
import urllib.request


def validate_preview_url(base_url):
    parsed = urllib.parse.urlsplit(base_url)
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname and parsed.hostname.endswith(".compra-deboa.pages.dev"))
        and not parsed.username
        and not parsed.password
    )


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
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    base_url = os.environ.get("GARIMPEIRO_API_URL", "").strip()
    token = os.environ.get("GARIMPEIRO_ADMIN_TOKEN", "").strip()
    if not base_url or not token:
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN.")
    if not validate_preview_url(base_url):
        raise SystemExit("A expiração agendada aceita somente URLs HTTPS de preview *.compra-deboa.pages.dev.")

    result = expire_offers(base_url, token)
    print(f"Ofertas expiradas nesta execução: {int(result.get('expired', 0))}")
    print("Nenhuma oferta foi aprovada ou publicada.")


if __name__ == "__main__":
    main()
