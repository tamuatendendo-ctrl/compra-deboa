#!/usr/bin/env python3
"""Gera SQL de importação do catálogo para D1, sem promover links a verificados.

Uso:
  python scripts/import_affiliate_catalog.py catalogo-shopee-teste-250.json > /tmp/catalogo-seed.sql
  npx wrangler d1 execute compra-deboa --local --file=/tmp/catalogo-seed.sql

Todos os links entram como pending. A confirmação do destino exige resolver o link
encurtado e comparar o produto final; este script não faz essa suposição.
"""
import json
import math
import re
import sys
from pathlib import Path

MARKETPLACES = {"amazon", "mercado-livre", "shopee"}
ID_PATTERNS = {
    "amazon": re.compile(r"^[A-Z0-9]{10}$", re.I),
    "mercado-livre": re.compile(r"^MLB\d+$", re.I),
    "shopee": re.compile(r"^\d+$"),
}
HOSTS = {
    "amazon": {"link.amazon", "amzn.to", "amazon.com.br"},
    "mercado-livre": {"meli.la", "mercadolivre.com.br", "produto.mercadolivre.com.br"},
    "shopee": {"s.shopee.com.br", "shopee.com.br"},
}

def q(value):
    if value is None:
        return "NULL"
    return "'" + str(value).replace("'", "''") + "'"

def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "catalogo-shopee-teste-250.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise SystemExit("O catálogo precisa ser uma lista JSON.")
    seen_products, seen_urls = set(), set()
    rows = []
    for item in data:
        market = item.get("store")
        catalog_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        url = str(item.get("affiliateUrl") or "").strip()
        rating = item.get("rating")
        if rating is not None and (isinstance(rating, bool) or not isinstance(rating, (int, float)) or not math.isfinite(rating) or not 0 <= rating <= 5):
            raise SystemExit(f"Avaliação inválida: {catalog_id}")
        if market not in MARKETPLACES or not catalog_id or not title or not url:
            raise SystemExit(f"Registro incompleto/inválido: {catalog_id!r}")
        if not re.match(r"^https://", url, re.I):
            raise SystemExit(f"URL não HTTPS: {catalog_id}")
        host_match = re.match(r"^https://([^/:?#]+)", url, re.I)
        host = host_match.group(1).lower() if host_match else ""
        if host not in HOSTS[market]:
            raise SystemExit(f"Host incompatível com {market}: {url}")
        product_key = market + ":" + catalog_id
        if product_key in seen_products:
            raise SystemExit(f"Produto duplicado: {product_key}")
        if url in seen_urls:
            raise SystemExit(f"URL afiliada reutilizada por mais de um produto: {url}")
        seen_products.add(product_key)
        seen_urls.add(url)
        external_id = catalog_id if ID_PATTERNS[market].match(catalog_id) else None
        rows.append((product_key, market, external_id, title, item.get("category"),
                     item.get("categoryLabel"), item.get("image"), rating, url))
    print("PRAGMA foreign_keys = ON;")
    print("BEGIN TRANSACTION;")
    for key, market, ext, title, category, label, image, rating, url in rows:
        print("INSERT INTO products (product_key, marketplace, external_id, title, category, category_label, image_url, rating) VALUES "
              f"({q(key)}, {q(market)}, {q(ext)}, {q(title)}, {q(category)}, {q(label)}, {q(image)}, {q(rating)}) "
              "ON CONFLICT(product_key) DO UPDATE SET title=excluded.title, category=excluded.category, "
              "category_label=excluded.category_label, image_url=excluded.image_url, rating=COALESCE(excluded.rating, products.rating), last_seen_at=datetime('now');")
        print("INSERT INTO affiliate_links (product_key, marketplace, external_id, affiliate_url, source, verification_status) VALUES "
              f"({q(key)}, {q(market)}, {q(ext)}, {q(url)}, 'catalog_import', 'pending') "
              "ON CONFLICT(product_key) DO UPDATE SET "
              "verification_status=CASE WHEN affiliate_links.affiliate_url=excluded.affiliate_url "
              "AND affiliate_links.external_id IS excluded.external_id "
              "AND affiliate_links.verification_status='verified' THEN 'verified' ELSE 'pending' END, "
              "verified_at=CASE WHEN affiliate_links.affiliate_url=excluded.affiliate_url "
              "AND affiliate_links.external_id IS excluded.external_id "
              "AND affiliate_links.verification_status='verified' THEN affiliate_links.verified_at ELSE NULL END, "
              "affiliate_url=excluded.affiliate_url, external_id=excluded.external_id, updated_at=datetime('now');")
    print("COMMIT;")
    print(f"-- {len(rows)} produtos importados; {len(seen_urls)} URLs individuais; todos pending.")

if __name__ == "__main__":
    main()
