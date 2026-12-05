#!/usr/bin/env python3
"""Transfere uma única oferta Nike aprovada do D1 Preview para Production."""
import json
import os
import subprocess
import sys

PREVIEW_DB = "compra-deboa-preview"
PRODUCTION_DB = "compra-deboa-production"


def run_sql(database, sql):
    command = ["npx", "--yes", "wrangler", "d1", "execute", database,
               "--remote", "--json", "--command", sql]
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    payload = json.loads(result.stdout)
    if not isinstance(payload, list) or not payload or not payload[0].get("success"):
        raise RuntimeError("Consulta D1 não confirmada")
    return payload[0].get("results", [])


def literal(value):
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def one_row(rows, label):
    if len(rows) != 1:
        raise RuntimeError(f"Esperado exatamente 1 {label}; encontrados: {len(rows)}")
    return rows[0]


def main():
    if os.getenv("CONFIRM_NIKE_TRANSFER") != "TRANSFERIR_NIKE_APROVADA":
        raise RuntimeError("Execução bloqueada: confirmação explícita ausente")
    if not os.getenv("CLOUDFLARE_API_TOKEN") or not os.getenv("CLOUDFLARE_ACCOUNT_ID"):
        raise RuntimeError("Credenciais Cloudflare ausentes")

    rows = run_sql(PREVIEW_DB, """
      SELECT p.product_key,p.marketplace,p.external_id,p.title,p.category,p.category_label,
             p.image_url,p.affiliate_url,p.seller_name,p.rating,p.review_count,p.active,
             p.first_seen_at,p.last_seen_at,p.product_url,
             al.marketplace AS al_marketplace,al.external_id AS al_external_id,
             al.affiliate_url AS al_url,al.source AS al_source,
             al.verification_status AS al_status,al.verified_at AS al_verified_at,
             al.created_at AS al_created_at,al.updated_at AS al_updated_at,
             al.affiliate_owner_confirmed,o.offer_id,o.status AS offer_status,o.score,
             o.current_price,o.reference_price,o.discount_percent,o.validation_json,
             o.detected_at,o.validated_at,o.expires_at,o.published_at,
             o.updated_at AS offer_updated_at,
             (SELECT json_group_array(json_object(
               'observed_at',po.observed_at,'price',po.price,'original_price',po.original_price,
               'shipping_price',po.shipping_price,'coupon_discount',po.coupon_discount,
               'final_price',po.final_price,'currency',po.currency,
               'availability',po.availability,'source',po.source
             )) FROM price_observations po WHERE po.product_key=p.product_key) AS observations_json
      FROM offers o JOIN products p ON p.product_key=o.product_key
      JOIN affiliate_links al ON al.product_key=p.product_key
      WHERE o.status='approved' AND lower(p.title) LIKE '%nike%'
        AND al.verification_status='verified' AND al.affiliate_owner_confirmed=1
    """)
    item = one_row(rows, "oferta Nike aprovada com afiliado verificado")
    if not item["al_url"] or not item["affiliate_owner_confirmed"]:
        raise RuntimeError("Link afiliado ou titularidade não confirmados")
    if item["current_price"] is None or item["reference_price"] is None:
        raise RuntimeError("Preço atual ou de referência ausente")
    if float(item["reference_price"]) - float(item["current_price"]) < 20:
        raise RuntimeError("Economia inferior a R$ 20")

    key = literal(item["product_key"])
    offer_id = literal(item["offer_id"])
    state = one_row(run_sql(PRODUCTION_DB, f"""
      SELECT (SELECT COUNT(*) FROM offers WHERE offer_id={offer_id}) AS offer_count,
             (SELECT COUNT(*) FROM products WHERE product_key={key}) AS product_count,
             (SELECT COUNT(*) FROM affiliate_links WHERE product_key={key}) AS affiliate_count
    """), "diagnóstico do destino")
    counts = (int(state["offer_count"]), int(state["product_count"]), int(state["affiliate_count"]))
    if counts == (1, 1, 1):
        print("TRANSFERENCIA_JA_EXISTENTE: nada foi sobrescrito")
        return
    if counts != (0, 0, 0):
        raise RuntimeError("Produção contém dados parciais; transferência interrompida")

    observations = json.loads(item["observations_json"] or "[]")
    product_fields = ["product_key","marketplace","external_id","title","category","category_label",
                      "image_url","affiliate_url","seller_name","rating","review_count","active",
                      "first_seen_at","last_seen_at","product_url"]
    affiliate_fields = ["product_key","al_marketplace","al_external_id","al_url","al_source",
                        "al_status","al_verified_at","al_created_at","al_updated_at",
                        "affiliate_owner_confirmed"]
    offer_fields = ["offer_id","product_key","offer_status","score","current_price","reference_price",
                    "discount_percent","validation_json","detected_at","validated_at","expires_at",
                    "published_at","offer_updated_at"]

    def insert(table, columns, values):
        cols = ",".join(columns)
        vals = ",".join(literal(v) for v in values)
        run_sql(PRODUCTION_DB, f"INSERT INTO {table} ({cols}) VALUES ({vals})")

    inserted_product = False
    try:
        insert("products", product_fields, [item[k] for k in product_fields])
        inserted_product = True
        insert("affiliate_links",
               ["product_key","marketplace","external_id","affiliate_url","source",
                "verification_status","verified_at","created_at","updated_at","affiliate_owner_confirmed"],
               [item[k] for k in affiliate_fields])
        for obs in observations:
            fields = ["product_key","observed_at","price","original_price","shipping_price",
                      "coupon_discount","final_price","currency","availability","source"]
            values = [item["product_key"]] + [obs.get(k) for k in fields[1:]]
            insert("price_observations", fields, values)
        insert("offers",
               ["offer_id","product_key","status","score","current_price","reference_price",
                "discount_percent","validation_json","detected_at","validated_at","expires_at",
                "published_at","updated_at"],
               [item[k] for k in offer_fields])
    except Exception:
        if inserted_product:
            for statement in [
                f"DELETE FROM offers WHERE offer_id={offer_id} AND product_key={key}",
                f"DELETE FROM price_observations WHERE product_key={key}",
                f"DELETE FROM affiliate_links WHERE product_key={key}",
                f"DELETE FROM products WHERE product_key={key}",
            ]:
                try:
                    run_sql(PRODUCTION_DB, statement)
                except Exception:
                    pass
        raise

    final = one_row(run_sql(PRODUCTION_DB, f"""
      SELECT o.offer_id,o.status,p.title,o.current_price,o.reference_price,
             al.verification_status,al.affiliate_owner_confirmed
      FROM offers o JOIN products p ON p.product_key=o.product_key
      JOIN affiliate_links al ON al.product_key=p.product_key
      WHERE o.offer_id={offer_id}
    """), "oferta transferida")
    if (final["status"] != "approved" or final["verification_status"] != "verified"
            or int(final["affiliate_owner_confirmed"]) != 1):
        raise RuntimeError("Verificação final falhou")
    print("TRANSFERENCIA_CONCLUIDA")
    print("Oferta:", final["offer_id"])
    print("Produto:", final["title"])
    print("Status:", final["status"])
    print("Observações históricas:", len(observations))
    print("Publicação automática: NÃO")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("TRANSFERENCIA_INTERROMPIDA:", str(exc), file=sys.stderr)
        sys.exit(1)
