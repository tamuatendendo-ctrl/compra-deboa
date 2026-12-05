#!/usr/bin/env python3
"""Read-only preflight for locating the Nike offer in Preview."""
import json, os, sys, urllib.error, urllib.parse, urllib.request
BASE = os.getenv("GARIMPEIRO_API_URL", "https://feature-garimpeiro-foundatio.compra-deboa.pages.dev").rstrip("/")
TOKEN = os.getenv("PREVIEW_ADMIN_TOKEN", "").strip()
UA = "CompraDeBoa-Garimpeiro-PreviewSmoke/1.0"

def main():
    if not TOKEN:
        print("PREFLIGHT_SKIPPED: PREVIEW_ADMIN_TOKEN ausente", file=sys.stderr)
        return 1
    offers, cursor = [], ""
    try:
        for _ in range(20):
            params = {"status": "all", "limit": 100}
            if cursor: params["after_offer_id"] = cursor
            url = BASE + "/api/admin/offers?" + urllib.parse.urlencode(params)
            req = urllib.request.Request(url, headers={"Authorization":"Bearer "+TOKEN,"Accept":"application/json","User-Agent":UA})
            with urllib.request.urlopen(req, timeout=20) as response:
                data = json.loads(response.read(2_000_000).decode("utf-8"))
            page = data.get("offers") if isinstance(data, dict) else None
            if not isinstance(page, list): raise ValueError("resposta administrativa inválida")
            offers.extend(page)
            cursor = data.get("next_cursor") or ""
            if not cursor: break
    except urllib.error.HTTPError as exc:
        print("PREFLIGHT_ERROR: HTTP", exc.code, exc.read(1024).decode("utf-8",errors="replace")[:300], file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError, ValueError) as exc:
        print("PREFLIGHT_ERROR:", type(exc).__name__, file=sys.stderr)
        return 1
    nike = [row for row in offers if "nike" in str(row.get("title") or "").lower()]
    print("OFFERS_CHECKED:", len(offers))
    print("NIKE_OFFERS_FOUND:", len(nike))
    if len(nike) != 1:
        print("PREFLIGHT_BLOCKED: esperado exatamente um produto Nike", file=sys.stderr)
        return 1
    row = nike[0]
    savings = None
    try: savings = round(float(row.get("reference_price"))-float(row.get("current_price")),2)
    except (TypeError,ValueError): pass
    ready = (row.get("status") in {"approved","published"}
             and row.get("affiliate_status")=="verified"
             and int(row.get("affiliate_owner_confirmed") or 0)==1
             and savings is not None and savings>=20
             and bool(row.get("affiliate_url"))
             and (row.get("status")!="published" or (bool(row.get("product_url")) and bool(row.get("expires_at")))))
    print(json.dumps({
        "offer_id":row.get("offer_id"),"product_key":row.get("product_key"),
        "title":row.get("title"),"status":row.get("status"),
        "telegram_status":row.get("telegram_status"),"telegram_sent_at":row.get("telegram_sent_at"),
        "product_url_present":bool(row.get("product_url")),"expires_at":row.get("expires_at"),
        "marketplace":row.get("marketplace"),"affiliate_status":row.get("affiliate_status"),
        "affiliate_owner_confirmed":row.get("affiliate_owner_confirmed"),
        "savings_brl":savings,"transfer_ready":ready
    },ensure_ascii=False))
    if not ready:
        print("PREFLIGHT_BLOCKED: oferta Nike não atende aos critérios de transferência", file=sys.stderr)
        return 1
    return 0

if __name__=="__main__": raise SystemExit(main())
