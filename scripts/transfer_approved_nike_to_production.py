#!/usr/bin/env python3
"""Transfere o produto Nike publicado/aprovado do D1 Preview para Production."""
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


def insert(table, columns, values):
    cols = ",".join(columns)
    vals = ",".join(literal(v) for v in values)
    run_sql(PRODUCTION_DB, f"INSERT INTO {table} ({cols}) VALUES ({vals})")


def main():
    dry_run = "--dry-run" in sys.argv
    if not dry_run and os.getenv("CONFIRM_NIKE_TRANSFER") != "TRANSFERIR_NIKE_APROVADA":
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
             )) FROM price_observations po WHERE po.product_key=p.product_key) AS observations_json,
             (SELECT json_group_array(json_object(
               'channel',pe.channel,'action',pe.action,'external_reference',pe.external_reference,
               'payload_json',pe.payload_json,'created_at',pe.created_at
             )) FROM publication_events pe WHERE pe.offer_id=o.offer_id) AS events_json,
             (SELECT json_object('status',td.status,'attempts',td.attempts,
               'telegram_message_id',td.telegram_message_id,'last_error',td.last_error,
               'sent_at',td.sent_at,'created_at',td.created_at,'updated_at',td.updated_at)
              FROM telegram_deliveries td WHERE td.offer_id=o.offer_id LIMIT 1) AS telegram_json
      FROM offers o JOIN products p ON p.product_key=o.product_key
      JOIN affiliate_links al ON al.product_key=p.product_key
      WHERE o.status IN ('approved','published') AND lower(p.title) LIKE '%nike%'
        AND al.verification_status='verified' AND al.affiliate_owner_confirmed=1
    """)
    item = one_row(rows, "oferta Nike aprovada/publicada com afiliado verificado")
    if not item["al_url"] or not item["affiliate_owner_confirmed"]:
        raise RuntimeError("Link afiliado ou titularidade não confirmados")
    if item["current_price"] is None or item["reference_price"] is None:
        raise RuntimeError("Preço atual ou de referência ausente")
    if float(item["reference_price"]) - float(item["current_price"]) < 20:
        raise RuntimeError("Economia inferior a R$ 20")
    if item["offer_status"] == "published" and (not item["product_url"] or not item["expires_at"]):
        raise RuntimeError("Oferta publicada sem página do produto ou expiração")

    key, offer_id = literal(item["product_key"]), literal(item["offer_id"])
    state = one_row(run_sql(PRODUCTION_DB, f"""
      SELECT (SELECT COUNT(*) FROM offers WHERE offer_id={offer_id}) AS offer_count,
             (SELECT COUNT(*) FROM products WHERE product_key={key}) AS product_count,
             (SELECT COUNT(*) FROM affiliate_links WHERE product_key={key}) AS affiliate_count
    """), "diagnóstico do destino")
    counts = (int(state["offer_count"]), int(state["product_count"]), int(state["affiliate_count"]))
    if counts == (1, 1, 1):
        existing_row = one_row(run_sql(PRODUCTION_DB, f"""
          SELECT o.status,al.verification_status,al.affiliate_owner_confirmed,
                 (SELECT status FROM telegram_deliveries WHERE offer_id={offer_id}) AS telegram_status
          FROM offers o JOIN affiliate_links al ON al.product_key=o.product_key
          WHERE o.offer_id={offer_id}
        """), "oferta já existente em Production")
        if (existing_row["status"] != item["offer_status"]
                or existing_row["verification_status"] != "verified"
                or int(existing_row["affiliate_owner_confirmed"]) != 1):
            raise RuntimeError("Registros já existem em Production, mas divergem do Preview; nada foi sobrescrito")
        if item["offer_status"] == "published" and existing_row["telegram_status"] != (telegram.get("status") if telegram else "pending"):
            raise RuntimeError("Fila Telegram existente diverge do Preview; nada foi sobrescrito")
        print("TRANSFERENCIA_JA_EXISTENTE: oferta, vínculo e status conferidos; nada foi sobrescrito")
        return
    if counts != (0, 0, 0):
        raise RuntimeError("Produção contém dados parciais; transferência interrompida")

    if dry_run:
        print("DRY_RUN_CONCLUIDO: nenhuma escrita executada")
        print("Oferta encontrada no Preview:", item["offer_id"])
        print("Produto:", item["title"])
        print("Status que será preservado:", item["offer_status"])
        print("Link afiliado:", item["al_status"])
        print("Titularidade confirmada:", bool(item["affiliate_owner_confirmed"]))
        print("Observações históricas:", len(json.loads(item["observations_json"] or "[]")))
        print("Eventos de publicação:", len(json.loads(item["events_json"] or "[]")))
        telegram_info = json.loads(item["telegram_json"]) if item["telegram_json"] else {}
        print("Fila Telegram no Preview:", telegram_info.get("status", "ausente"))
        print("Destino Production: vazio para esta oferta/produto")
        return

    observations = json.loads(item["observations_json"] or "[]")
    events = json.loads(item["events_json"] or "[]")
    telegram = json.loads(item["telegram_json"]) if item["telegram_json"] else None

    product_fields = ["product_key","marketplace","external_id","title","category","category_label",
                      "image_url","affiliate_url","seller_name","rating","review_count","active",
                      "first_seen_at","last_seen_at","product_url"]
    affiliate_item_fields = ["product_key","al_marketplace","al_external_id","al_url","al_source",
                             "al_status","al_verified_at","al_created_at","al_updated_at",
                             "affiliate_owner_confirmed"]
    offer_item_fields = ["offer_id","product_key","offer_status","score","current_price","reference_price",
                         "discount_percent","validation_json","detected_at","validated_at","expires_at",
                         "published_at","offer_updated_at"]

    inserted_product = False
    try:
        insert("products", product_fields, [item[k] for k in product_fields])
        inserted_product = True
        insert("affiliate_links",
               ["product_key","marketplace","external_id","affiliate_url","source",
                "verification_status","verified_at","created_at","updated_at","affiliate_owner_confirmed"],
               [item[k] for k in affiliate_item_fields])
        for obs in observations:
            fields = ["product_key","observed_at","price","original_price","shipping_price",
                      "coupon_discount","final_price","currency","availability","source"]
            insert("price_observations", fields,
                   [item["product_key"]] + [obs.get(k) for k in fields[1:]])
        insert("offers",
               ["offer_id","product_key","status","score","current_price","reference_price",
                "discount_percent","validation_json","detected_at","validated_at","expires_at",
                "published_at","updated_at"],
               [item[k] for k in offer_item_fields])

        for event in events:
            insert("publication_events",
                   ["offer_id","channel","action","external_reference","payload_json","created_at"],
                   [item["offer_id"],event.get("channel"),event.get("action"),
                    event.get("external_reference"),event.get("payload_json") or "{}",event.get("created_at")])
        if item["offer_status"] == "published" and not any(
            e.get("channel") == "site" and e.get("action") == "publish" for e in events
        ):
            insert("publication_events",
                   ["offer_id","channel","action","payload_json","created_at"],
                   [item["offer_id"],"site","publish",'{"source":"preview_transfer"}',item["published_at"]])

        if item["offer_status"] == "published":
            if telegram:
                insert("telegram_deliveries",
                       ["offer_id","status","attempts","telegram_message_id","last_error",
                        "sent_at","created_at","updated_at"],
                       [item["offer_id"],telegram.get("status") or "pending",
                        telegram.get("attempts") or 0,telegram.get("telegram_message_id"),
                        telegram.get("last_error"),telegram.get("sent_at"),
                        telegram.get("created_at"),telegram.get("updated_at")])
            else:
                insert("telegram_deliveries",["offer_id","status"],[item["offer_id"],"pending"])
    except Exception:
        if inserted_product:
            for statement in [
                f"DELETE FROM telegram_deliveries WHERE offer_id={offer_id}",
                f"DELETE FROM publication_events WHERE offer_id={offer_id}",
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
             al.verification_status,al.affiliate_owner_confirmed,
             (SELECT status FROM telegram_deliveries WHERE offer_id=o.offer_id) AS telegram_status
      FROM offers o JOIN products p ON p.product_key=o.product_key
      JOIN affiliate_links al ON al.product_key=p.product_key
      WHERE o.offer_id={offer_id}
    """), "oferta transferida")
    if (final["status"] != item["offer_status"] or final["verification_status"] != "verified"
            or int(final["affiliate_owner_confirmed"]) != 1):
        raise RuntimeError("Verificação final falhou")
    print("TRANSFERENCIA_CONCLUIDA")
    print("Oferta:", final["offer_id"])
    print("Produto:", final["title"])
    print("Status preservado:", final["status"])
    print("Observações históricas:", len(observations))
    print("Eventos copiados:", len(events))
    print("Telegram:", final["telegram_status"] or "não aplicável")
    print("Nenhuma nova publicação ou mensagem foi disparada por este script.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("TRANSFERENCIA_INTERROMPIDA:", str(exc), file=sys.stderr)
        sys.exit(1)
