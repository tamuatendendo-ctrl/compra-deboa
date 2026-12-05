#!/usr/bin/env python3
"""Gera tarefas de localização manual nos marketplaces, sem usar APIs."""
import argparse
import json
from pathlib import Path
from urllib.parse import quote_plus
from product_search_query import normalize_product_query

MARKETPLACES = {
    "amazon": lambda q: "https://www.amazon.com.br/s?k=" + quote_plus(q),
    "shopee": lambda q: "https://shopee.com.br/search?keyword=" + quote_plus(q),
    "mercado-livre": lambda q: "https://lista.mercadolivre.com.br/" + quote_plus(q),
}

def build_tasks(leads):
    tasks = []
    for lead in leads:
        title = str(lead.get("title") or "").strip()
        if not title:
            continue
        product = lead.get("product") if isinstance(lead.get("product"), dict) else {}
        assessment = product.get("match_assessment") if isinstance(product.get("match_assessment"), dict) else lead.get("match_assessment", {})
        if lead.get("source") == "tavily-search" and (
            assessment.get("status") == "variant_conflict"
            or assessment.get("status") == "low_relevance"
            or (assessment.get("status") == "manual_review" and int(assessment.get("score") or 0) < 20)
        ):
            continue
        query = normalize_product_query(product.get("title") or title)
        if not query:
            continue
        tasks.append({
            "lead_id": lead.get("lead_id"),
            "lead_title": title,
            "source": lead.get("source") or lead.get("domain"),
            "detected_price": lead.get("detected_price"),
            "marketplace_hint": lead.get("marketplace_hint"),
            "preferred_marketplace": lead.get("marketplace_hint"),
            "status": "awaiting_marketplace_match",
            "marketplace_matches": {
                marketplace: {
                    "search_url": make_url(query),
                    "matched": False,
                    "product_url": None,
                    "external_id": None,
                    "current_price": None,
                    "seller": None,
                    "availability": None,
                    "affiliate_url": None,
                    "affiliate_link_status": "not_created",
                }
                for marketplace, make_url in MARKETPLACES.items()
            },
            "approval_rule": "Não aprovar nem publicar sem produto exato validado e link de afiliado próprio correspondente.",
        })
    return tasks

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="artifacts/discovery/leads.json")
    parser.add_argument("--output", default="artifacts/discovery/marketplace_search_tasks.json")
    args = parser.parse_args()
    leads = json.loads(Path(args.input).read_text(encoding="utf-8"))
    tasks = build_tasks(leads)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"marketplace_search_tasks": len(tasks), "marketplaces": list(MARKETPLACES), "affiliate_links_created": 0}, ensure_ascii=False))

if __name__ == "__main__":
    main()
