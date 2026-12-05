#!/usr/bin/env python3
"""Read-only preflight for locating the approved Nike offer in Preview."""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.getenv("GARIMPEIRO_API_URL", "https://feature-garimpeiro-foundatio.compra-deboa.pages.dev").rstrip("/")
TOKEN = os.getenv("PREVIEW_ADMIN_TOKEN", "").strip()


def main():
    if not TOKEN:
        print("PREFLIGHT_SKIPPED: PREVIEW_ADMIN_TOKEN ausente")
        return 0
    url = BASE + "/api/admin/offers?" + urllib.parse.urlencode({"status": "approved", "limit": 100})
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + TOKEN, "Accept": "application/json", "User-Agent": "CompraDeBoa-Garimpeiro-PreviewSmoke/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            data = json.loads(response.read(2_000_000).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        print("PREFLIGHT_ERROR: HTTP", exc.code, exc.read(1024).decode("utf-8", errors="replace"), file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        print("PREFLIGHT_ERROR:", type(exc).__name__, file=sys.stderr)
        return 1
    offers = data.get("offers") if isinstance(data, dict) else None
    if not isinstance(offers, list):
        print("PREFLIGHT_ERROR: resposta administrativa inválida", file=sys.stderr)
        return 1
    nike = [row for row in offers if "nike" in str(row.get("title") or "").lower()]
    print("APPROVED_OFFERS_CHECKED:", len(offers))
    print("NIKE_APPROVED_FOUND:", len(nike))
    for row in nike:
        savings = None
        try:
            savings = round(float(row.get("reference_price")) - float(row.get("current_price")), 2)
        except (TypeError, ValueError):
            pass
        print(json.dumps({
            "offer_id": row.get("offer_id"),
            "product_key": row.get("product_key"),
            "title": row.get("title"),
            "status": row.get("status"),
            "marketplace": row.get("marketplace"),
            "affiliate_status": row.get("affiliate_status"),
            "affiliate_owner_confirmed": row.get("affiliate_owner_confirmed"),
            "savings_brl": savings,
            "transfer_ready": (
                row.get("status") == "approved"
                and row.get("affiliate_status") == "verified"
                and int(row.get("affiliate_owner_confirmed") or 0) == 1
                and savings is not None and savings >= 20
                and bool(row.get("affiliate_url"))
            )
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
