#!/usr/bin/env python3
"""Smoke test somente leitura do ambiente selecionado para o Garimpeiro."""
import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request


USER_AGENT = "CompraDeBoa-Garimpeiro-PreviewSmoke/1.0"

ENDPOINTS = (
    "/api/admin/offers?limit=1",
    "/api/admin/affiliate-links?limit=1",
    "/api/admin/leads?review_status=all&limit=20",
    "/api/admin/source-performance?days=7",
    "/api/admin/marketplace-tasks?limit=1",
)


def validate_api_url(value):
    try:
        parsed = urllib.parse.urlsplit(value)
        host = (parsed.hostname or "").lower()
        return (
            parsed.scheme == "https"
            and (
                (host.endswith(".compra-deboa.pages.dev") and host != "compra-deboa.pages.dev")
                or host == "compradeboa.com"
            )
            and not parsed.username and not parsed.password
            and parsed.port in (None, 443)
            and not parsed.query and not parsed.fragment
        )
    except ValueError:
        return False


def check_endpoint(base_url, token, path, timeout=15):
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return {
                    "endpoint": path,
                    "ok": False,
                    "status": response.status,
                    "error": "invalid_json_response",
                    "body_preview": raw[:500].decode("utf-8", errors="replace"),
                }
            result = {"endpoint": path, "ok": response.status == 200, "status": response.status, "error": None}
            if path.startswith("/api/admin/leads?"):
                leads = data.get("leads", []) if isinstance(data, dict) else []
                result["leads_returned"] = len(leads)
                hint_count = sum(
                    1 for lead in leads
                    if isinstance(lead, dict)
                    and isinstance(lead.get("product"), dict)
                    and lead["product"].get("marketplace_hint") in {"amazon", "shopee", "mercado-livre"}
                )
                result["marketplace_hints_persisted"] = hint_count
                if leads and hint_count == 0:
                    result["warning"] = "no_marketplace_hints_in_sample"
            return result
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(2000).decode("utf-8", errors="replace")
        except OSError:
            body = ""
        return {"endpoint": path, "ok": False, "status": exc.code, "error": body[:500]}
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        return {"endpoint": path, "ok": False, "status": None, "error": str(exc)[:500]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default=os.environ.get("GARIMPEIRO_API_URL", ""))
    parser.add_argument("--timeout", type=int, default=15)
    args = parser.parse_args(argv)
    token = os.environ.get("GARIMPEIRO_ADMIN_TOKEN", "").strip()
    if not args.url or not token:
        raise SystemExit("Defina GARIMPEIRO_API_URL e GARIMPEIRO_ADMIN_TOKEN.")
    if not validate_api_url(args.url):
        raise SystemExit("URL inválida: use HTTPS no domínio oficial ou em um subdomínio Cloudflare Pages Preview.")
    if not 3 <= args.timeout <= 60:
        raise SystemExit("--timeout deve estar entre 3 e 60 segundos.")

    results = [check_endpoint(args.url, token, path, args.timeout) for path in ENDPOINTS]
    print(json.dumps({
        "api_url": args.url.rstrip("/"),
        "checks_passed": sum(1 for result in results if result["ok"]),
        "checks_total": len(results),
        "results": results,
    }, ensure_ascii=False, indent=2))
    if any(not result["ok"] for result in results):
        raise SystemExit(1)
    print("Ambiente administrativo operacional. Nenhuma alteração foi realizada.")


if __name__ == "__main__":
    main()
