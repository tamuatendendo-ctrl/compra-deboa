#!/usr/bin/env python3
"""Executa a avaliação de todos os produtos observados no D1 em lotes de 100.

Variáveis obrigatórias:
  GARIMPEIRO_API_URL=https://<preview>.compra-deboa.pages.dev ou https://compradeboa.com
  GARIMPEIRO_ADMIN_TOKEN=<secret ADMIN_TOKEN do Cloudflare>

A avaliação cria/atualiza somente candidate, pending_affiliate ou approved.
Este script nunca publica ofertas.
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


def evaluate_batch(base_url, token, after_product_key=""):
    body = json.dumps({"after_product_key": after_product_key}).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/admin/evaluate-offers",
        data=body,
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
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN no ambiente.")
    if not validate_api_url(base_url):
        raise SystemExit("GARIMPEIRO_API_URL precisa ser HTTPS em um Preview Pages ou em https://compradeboa.com.")

    totals = {"evaluated": 0, "approved": 0, "candidates": 0, "pending_affiliate": 0}
    cursor = ""
    batches = 0
    while True:
        result = evaluate_batch(base_url, token, cursor)
        for key in totals:
            totals[key] += int(result.get(key, 0))
        batches += 1
        print(
            f"Lote {batches}: avaliados {result.get('evaluated', 0)}, "
            f"approved {result.get('approved', 0)}, "
            f"candidate {result.get('candidates', 0)}, "
            f"pending_affiliate {result.get('pending_affiliate', 0)}"
        )
        if not result.get("has_more"):
            break
        next_cursor = result.get("next_cursor")
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor == cursor:
            raise SystemExit("Cursor de avaliação inválido; execução interrompida para evitar loop.")
        cursor = next_cursor

    print(f"\nTotal avaliado: {totals['evaluated']}")
    print(f"Aprovadas: {totals['approved']}")
    print(f"Candidatas: {totals['candidates']}")
    print(f"Pendentes de afiliado: {totals['pending_affiliate']}")
    print("Publicadas: 0 (a avaliação nunca publica ofertas).")


if __name__ == "__main__":
    main()
