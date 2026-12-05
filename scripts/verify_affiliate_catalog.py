#!/usr/bin/env python3
"""Verifica os links afiliados pendentes do D1 usando a API administrativa.

Variáveis obrigatórias:
  GARIMPEIRO_API_URL=https://<preview>.compra-deboa.pages.dev ou https://compradeboa.com
  GARIMPEIRO_ADMIN_TOKEN=<secret ADMIN_TOKEN do Cloudflare>

O script não publica ofertas. Links sem ID externo ou destinos não reconhecidos
continuam pending para revisão manual.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def validate_api_url(base_url):
    parsed = urllib.parse.urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    allowed_host = (host.endswith(".compra-deboa.pages.dev") and host != "compra-deboa.pages.dev") or host == "compradeboa.com"
    return parsed.scheme == "https" and allowed_host and not parsed.username and not parsed.password and parsed.port in (None, 443)


def api_request(base_url, token, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(base_url.rstrip("/") + path, data=body, headers=headers,
                                     method="GET" if body is None else "POST")
    with urllib.request.urlopen(request, timeout=75) as response:
        return json.loads(response.read().decode("utf-8"))


def main():
    base_url = os.environ.get("GARIMPEIRO_API_URL", "").strip()
    token = os.environ.get("GARIMPEIRO_ADMIN_TOKEN", "").strip()
    if not base_url or not token:
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN no ambiente.")
    if not validate_api_url(base_url):
        raise SystemExit("GARIMPEIRO_API_URL precisa ser HTTPS em um Preview Pages ou em https://compradeboa.com.")

    counts = {"verified": 0, "invalid": 0, "pending": 0, "errors": 0}
    after_id = 0
    processed = 0
    while True:
        query = urllib.parse.urlencode({"after_id": after_id, "limit": 250})
        try:
            page = api_request(base_url, token, f"/api/admin/affiliate-links?{query}")
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise SystemExit(f"Falha ao listar links pendentes: {exc}")
        links = page.get("pending", [])
        if not links:
            break

        for link in links:
            link_id = link.get("id")
            if not isinstance(link_id, int):
                counts["errors"] += 1
                print(f"[ERRO] Registro sem ID válido: {link.get('product_key', 'desconhecido')}")
                continue
            try:
                result = api_request(base_url, token, "/api/admin/verify-affiliate", {"link_id": link_id})
                status = result.get("status", "pending")
                counts[status if status in ("verified", "invalid", "pending") else "errors"] += 1
                print(f"[{status.upper()}] {link.get('marketplace')} {link.get('product_key')}: {result.get('reason', result.get('product_id', 'sem detalhe'))}")
            except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                counts["errors"] += 1
                print(f"[ERRO] link_id={link_id}: {exc}")
            processed += 1
            time.sleep(0.15)

        after_id = page.get("next_cursor") or links[-1]["id"]
        if not page.get("has_more"):
            break

    print("\nResumo da verificação")
    print(f"Processados: {processed}")
    for status, count in counts.items():
        print(f"{status}: {count}")
    print("Nenhuma oferta foi publicada.")


if __name__ == "__main__":
    main()
