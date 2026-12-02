"""CLI de descoberta do Garimpeiro. Não publica ofertas."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from discovery_engine import DEFAULT_QUERIES, discover


def load_config(path: str) -> dict:
    file_path = Path(path)
    if not file_path.exists():
        return {}
    data = json.loads(file_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("O arquivo de configuração precisa conter um objeto JSON.")
    return data


def ingest_preview(api_url: str, token: str, observations: list[dict]) -> dict:
    parsed = urlsplit(api_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not host.endswith(".compra-deboa.pages.dev"):
        raise ValueError("Por segurança, a ingestão só aceita HTTPS em *.compra-deboa.pages.dev.")
    if not token:
        raise ValueError("GARIMPEIRO_ADMIN_TOKEN não foi configurado.")
    accepted = 0
    for offset in range(0, len(observations), 100):
        payload = json.dumps({"observations": observations[offset:offset + 100]}).encode("utf-8")
        request = Request(
            api_url.rstrip("/") + "/api/admin/ingest-observations",
            data=payload,
            headers={
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
        accepted += int(result.get("accepted", 0))
    return {"accepted": accepted, "destination": "preview"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Pesquisa feeds e páginas públicas permitidas para descobrir produtos.")
    parser.add_argument("--config", default="discovery_sources.json")
    parser.add_argument("--output-dir", default="discovery-output")
    parser.add_argument("--max-entries", type=int, default=None)
    parser.add_argument("--ingest-preview", action="store_true",
                        help="Envia observações estruturadas somente para o D1 de Preview; nunca publica ofertas.")
    args = parser.parse_args()

    config = load_config(args.config)
    queries = config.get("queries") or DEFAULT_QUERIES
    feeds = list(config.get("feeds") or [])
    feeds.extend(x.strip() for x in os.getenv("GARIMPEIRO_EXTRA_FEEDS", "").splitlines() if x.strip())
    domains = set(config.get("allowed_domains") or [])
    domains.update(x.strip().lower() for x in os.getenv("GARIMPEIRO_ALLOWED_DOMAINS", "").split(",") if x.strip())
    max_entries = args.max_entries or int(config.get("max_entries", 60))
    timeout = int(config.get("timeout_seconds", 12))

    result = discover(
        queries=queries,
        extra_feeds=feeds,
        allowed_domains=domains,
        max_entries=max_entries,
        timeout=timeout,
    )

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    (output / "discovery_leads.json").write_text(
        json.dumps(result.leads, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output / "discovery_observations.json").write_text(
        json.dumps(result.observations, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "feeds_read": result.feeds_read,
        "entries_seen": result.entries_seen,
        "pages_fetched": result.pages_fetched,
        "pages_skipped": result.pages_skipped,
        "leads_found": len(result.leads),
        "structured_products_found": len(result.observations),
        "errors": result.errors,
        "allowed_domains": sorted(domains),
        "automatic_publication": False,
        "ingestion": "not_requested",
    }
    if args.ingest_preview and result.observations:
        report["ingestion"] = ingest_preview(
            os.getenv("GARIMPEIRO_API_URL", ""),
            os.getenv("GARIMPEIRO_ADMIN_TOKEN", ""),
            result.observations,
        )
    (output / "discovery_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
