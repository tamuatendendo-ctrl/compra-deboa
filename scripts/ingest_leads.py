#!/usr/bin/env python3
"""Envia leads descobertos para a fila administrativa do Garimpeiro no ambiente selecionado."""
import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def validate_api_url(base_url):
    parsed = urllib.parse.urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    preview_host = host.endswith(".compra-deboa.pages.dev") and host != "compra-deboa.pages.dev"
    production_host = host == "compradeboa.com"
    return parsed.scheme == "https" and (preview_host or production_host) and not parsed.username and not parsed.password and parsed.port in (None, 443)


def api_post(base_url, token, leads):
    body = json.dumps({"leads": leads}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/admin/ingest-leads",
        data=body,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Garimpeiro-Ingest/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Caminho para leads.json")
    args = parser.parse_args(argv)
    base_url = os.environ.get("GARIMPEIRO_API_URL", "").strip()
    token = os.environ.get("GARIMPEIRO_ADMIN_TOKEN", "").strip()
    if not base_url or not token:
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN.")
    if not validate_api_url(base_url):
        raise SystemExit("GARIMPEIRO_API_URL precisa ser HTTPS em um subdomínio Pages Preview ou em https://compradeboa.com.")
    try:
        leads = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Não foi possível ler leads.json: {exc}")
    if not isinstance(leads, list) or not leads:
        raise SystemExit("O arquivo precisa conter uma lista de leads não vazia.")

    accepted = 0
    for offset in range(0, len(leads), 100):
        batch = leads[offset:offset + 100]
        try:
            result = api_post(base_url, token, batch)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise SystemExit(f"Falha ao ingerir leads a partir do item {offset + 1}: {exc}")
        accepted += int(result.get("accepted", 0))
        print(f"Lote {offset // 100 + 1}: {result.get('accepted', 0)} leads persistidos.")

    print(f"Total persistido: {accepted}/{len(leads)}. Nenhuma oferta foi publicada.")


if __name__ == "__main__":
    main()
