#!/usr/bin/env python3
"""Envia observações de preço de um JSON local para a API de ingestão do Garimpeiro.

Entrada: arquivo JSON contendo uma lista de observações normalizadas.
Variáveis obrigatórias:
  GARIMPEIRO_API_URL=https://<preview>.compra-deboa.pages.dev ou https://compradeboa.com
  GARIMPEIRO_ADMIN_TOKEN=<secret ADMIN_TOKEN do Cloudflare>

Cada requisição envia no máximo 100 observações. O endpoint valida e grava
produtos/histórico, mas nunca aprova ou publica ofertas.
"""
import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request


def api_post(base_url, token, observations):
    body = json.dumps({"observations": observations}).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/admin/ingest-observations",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Garimpeiro-Ingest/1.0",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def validate_api_url(base_url):
    parsed = urllib.parse.urlsplit(base_url)
    host = (parsed.hostname or "").lower()
    allowed_host = (host.endswith(".compra-deboa.pages.dev") and host != "compra-deboa.pages.dev") or host == "compradeboa.com"
    return parsed.scheme == "https" and allowed_host and not parsed.username and not parsed.password and parsed.port in (None, 443)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Caminho para JSON com uma lista de observações")
    args = parser.parse_args(argv)

    base_url = os.environ.get("GARIMPEIRO_API_URL", "").strip()
    token = os.environ.get("GARIMPEIRO_ADMIN_TOKEN", "").strip()
    if not base_url or not token:
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN no ambiente.")
    if not validate_api_url(base_url):
        raise SystemExit("GARIMPEIRO_API_URL precisa ser HTTPS em um Preview Pages ou em https://compradeboa.com.")

    try:
        with open(args.input, "r", encoding="utf-8") as file:
            observations = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Não foi possível ler o JSON de observações: {exc}")
    if not isinstance(observations, list) or not observations:
        raise SystemExit("O arquivo precisa conter uma lista JSON não vazia.")

    accepted = 0
    batches = 0
    for offset in range(0, len(observations), 100):
        batch = observations[offset:offset + 100]
        try:
            result = api_post(base_url, token, batch)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise SystemExit(f"Falha no lote iniciado no item {offset + 1}: {exc}")
        accepted += int(result.get("accepted", 0))
        batches += 1
        print(f"Lote {batches}: aceitas {result.get('accepted', 0)}; produtos únicos {result.get('unique_products', 0)}")

    print(f"\nTotal aceito pela API: {accepted} de {len(observations)}")
    print("Ofertas criadas: 0. Nenhuma oferta foi publicada.")


if __name__ == "__main__":
    main()
