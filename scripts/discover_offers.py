#!/usr/bin/env python3
"""Descobre leads via RSS público e dados Schema.org em domínios autorizados."""
import argparse, json, os
from datetime import datetime, timezone
from pathlib import Path
from discovery_engine import discover, env_config
from product_identity import find_product_candidates, identify_product
from lead_deduplication import find_duplicate_lead_candidates, annotate_duplicate_candidates
from gatry_collector import collect_gatry


def integrate_marketplace_observations(result, leads):
    """Promove somente ofertas estruturadas BRL/em estoque, mantendo lead e observação separados."""
    known = {(item.get("marketplace"), item.get("external_id")) for item in result.observations}
    for lead in leads:
        observation = lead.pop("structured_observation", None)
        # Resultados de Google Product já passaram pela validação de URL,
        # identidade do anúncio, marketplace permitido e preço explícito em BRL.
        # Converte esse candidato em observação de preço; não aprova/publica oferta.
        if not isinstance(observation, dict):
            product = lead.get("product") if isinstance(lead.get("product"), dict) else {}
            marketplace = product.get("marketplace")
            external_id = product.get("external_id")
            price = lead.get("detected_price")
            if (marketplace in {"amazon", "mercado-livre", "shopee"}
                    and isinstance(external_id, str) and external_id
                    and isinstance(price, (int, float)) and not isinstance(price, bool) and price > 0
                    and product.get("product_url")):
                availability_map = {"available": "in_stock", "unavailable": "out_of_stock"}
                observation = {
                    "marketplace": marketplace,
                    "external_id": external_id,
                    "title": str(product.get("title") or lead.get("title") or "")[:500],
                    "source": "serpapi-google-product",
                    "price": float(price),
                    "reference_price": product.get("original_price"),
                    "shipping_price": None,
                    "coupon_discount": 0,
                    "product_rating": None,
                    "availability": availability_map.get(product.get("availability"), "unknown"),
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "image_url": None,
                    "category": lead.get("category"),
                    "category_label": None,
                    "product_url": product.get("product_url"),
                }
        if not isinstance(observation, dict):
            continue
        key = (observation.get("marketplace"), observation.get("external_id"))
        if not all(key) or key in known:
            continue
        known.add(key)
        result.observations.append(observation)
        lead["status"] = "structured_product_found"
        lead["detected_price"] = observation.get("price")
        product = lead.get("product") if isinstance(lead.get("product"), dict) else {}
        product.update({
            "marketplace": observation.get("marketplace"),
            "external_id": observation.get("external_id"),
            "title": observation.get("title"),
            "product_url": observation.get("product_url"),
            "price": observation.get("price"),
            "availability": observation.get("availability"),
            "identity_basis": "marketplace_id",
        })
        lead["product"] = product
    return leads


def preserve_marketplace_hints(leads):
    """Guarda a pista da fonte no JSON do lead sem declará-la como match."""
    for lead in leads:
        if not isinstance(lead.get("product"), dict) and lead.get("marketplace_hint"):
            lead["product"] = {"marketplace_hint": lead["marketplace_hint"]}
    return leads


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="artifacts/discovery")
    parser.add_argument("--max-entries", type=int, default=40)
    parser.add_argument("--max-google-resolutions", type=int, default=8)
    args = parser.parse_args(argv)
    if not 1 <= args.max_entries <= 200: raise SystemExit("--max-entries deve estar entre 1 e 200")
    if not 0 <= args.max_google_resolutions <= args.max_entries: raise SystemExit("--max-google-resolutions deve estar entre 0 e max-entries")
    queries, feeds, domains = env_config()
    try:
        rotation_seed = max(0, int(os.getenv("GITHUB_RUN_NUMBER", "0")))
    except ValueError:
        rotation_seed = 0
    result = discover(
        queries, feeds, domains, args.max_entries,
        max_google_resolutions=args.max_google_resolutions,
        rotation_seed=rotation_seed,
    )
    # Fonte auxiliar direta: Gatry. hardMOB fica desativado até haver acesso público permitido sem desafio.
    gatry_leads, gatry_errors = collect_gatry()
    gatry_ok = not gatry_errors
    known = {x.get('lead_id') for x in result.leads}
    result.leads.extend(x for x in gatry_leads if x.get('lead_id') not in known)
    result.errors.extend(gatry_errors)
    # Persiste a indicação de marketplace da fonte sem tratá-la como anúncio confirmado.
    preserve_marketplace_hints(result.leads)

    # Google Shopping/SerpApi é a fonte primária. Tavily só pode atuar como
    # fallback quando explicitamente habilitado, para impedir consultas/custos extras
    # automáticos em execuções nas quais Shopping não retornar candidatos.
    tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
    serpapi_key = os.getenv("SERPAPI_API_KEY", "").strip()
    enable_tavily_fallback = os.getenv("GARIMPEIRO_ENABLE_TAVILY_FALLBACK", "").strip().lower() in {"1", "true", "yes"}
    web_search_leads = []
    if serpapi_key:
        from serpapi_marketplace_search import discover_one_rotating
        web_search_leads, web_search_status = discover_one_rotating(result.leads, serpapi_key, rotation_seed)
        web_search_provider = "serpapi_google_shopping"
    else:
        web_search_provider = None
        web_search_status = {"status": "not_configured", "queries": 0, "results": 0, "provider": None}
    if not web_search_leads and tavily_key and enable_tavily_fallback:
        from tavily_marketplace_search import discover_one_rotating as discover_tavily
        tavily_leads, tavily_status = discover_tavily(result.leads, tavily_key, rotation_seed)
        web_search_leads = tavily_leads
        web_search_status["fallback"] = {"provider": "tavily", **tavily_status}
        web_search_provider = "serpapi_google_shopping_then_tavily"
    elif not web_search_leads and tavily_key:
        web_search_status["fallback"] = {
            "provider": "tavily", "status": "disabled_to_prevent_unapproved_extra_queries", "queries": 0
        }
    integrate_marketplace_observations(result, web_search_leads)
    known.update(x.get("lead_id") for x in result.leads)
    result.leads.extend(x for x in web_search_leads if x.get("lead_id") not in known)

    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "leads.json").write_text(json.dumps(result.leads, ensure_ascii=False, indent=2), encoding="utf-8")
    # Sem APIs dos marketplaces: gerar URLs de busca para localização manual do anúncio exato.
    import subprocess, sys
    subprocess.run([sys.executable, "scripts/marketplace_search_tasks.py", "--input", str(out / "leads.json"), "--output", str(out / "marketplace_search_tasks.json")], check=True)
    discovered_products = []
    for lead in result.leads:
        product = lead.get("product") if isinstance(lead.get("product"), dict) else {}
        marketplace = product.get("marketplace")
        external_id = product.get("external_id")
        title = product.get("title") or lead.get("title")
        if not marketplace or not external_id or not title:
            continue
        # find_product_candidates consome chaves de identidade normalizadas.
        # Os produtos vindos do adaptador de marketplace ainda não as possuem;
        # enriquecemos cada anúncio antes de comparar modelo-base e variantes.
        identity = identify_product(str(title), str(marketplace), str(external_id))
        discovered_products.append({
            **identity,
            **product,
            "title": str(title),
            "marketplace": marketplace,
            "external_id": external_id,
        })
    match_candidates = find_product_candidates(discovered_products)
    duplicate_lead_candidates = find_duplicate_lead_candidates(result.leads)
    annotate_duplicate_candidates(result.leads, duplicate_lead_candidates)
    # Regrava com alertas para que o Preview persista a revisão junto ao lead.
    (out / "leads.json").write_text(json.dumps(result.leads, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "product_match_candidates.json").write_text(
        json.dumps(match_candidates, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out / "duplicate_lead_candidates.json").write_text(
        json.dumps(duplicate_lead_candidates, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    observations = [{k:v for k,v in x.items() if k != "product_url"} for x in result.observations]
    (out / "observations.json").write_text(json.dumps(observations, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k:getattr(result,k) for k in ("feeds_read","entries_seen","pages_fetched","pages_skipped")}
    summary["direct_gatry_leads"] = sum(1 for lead in result.leads if lead.get("source") == "gatry.com")
    summary["direct_sources"] = {
        "gatry": {"status": "ok" if gatry_ok else "error", "leads": len(gatry_leads), "errors": gatry_errors},
        "hardmob": {"status": "disabled_pending_public_access_and_policy_check", "leads": 0},
        "web_search": {"provider": web_search_provider, **web_search_status, "leads": len(web_search_leads)},
    }
    summary["marketplace_hint_counts"] = {hint: sum(1 for lead in result.leads if lead.get("marketplace_hint") == hint) for hint in ("amazon", "shopee", "mercado-livre")}
    summary["lead_samples"] = [{"title": lead.get("title"), "price": lead.get("detected_price"), "marketplace_hint": lead.get("marketplace_hint"), "url": lead.get("url")} for lead in result.leads[:10]]
    category_counts, source_counts, status_counts = {}, {}, {}
    for lead in result.leads:
        for counter, key in ((category_counts, lead.get("category", "outros")),
                             (source_counts, lead.get("domain") or lead.get("source") or "desconhecida"),
                             (status_counts, lead.get("status", "unknown"))):
            counter[key] = counter.get(key, 0) + 1
    scores = [lead.get("discovery_score", 0) for lead in result.leads]
    summary.update({
        "normalized_observations": len(observations),
        "product_match_candidates": len(match_candidates),
        "duplicate_lead_candidates": len(duplicate_lead_candidates),
        "google_resolutions_attempted": result.google_resolutions_attempted,
        "google_resolutions_succeeded": result.google_resolutions_succeeded,
        "google_resolutions_failed": result.google_resolutions_attempted - result.google_resolutions_succeeded,
        "high_priority_leads": sum(1 for score in scores if score >= 75),
        "average_discovery_score": round(sum(scores) / len(scores), 1) if scores else 0,
        "category_counts": category_counts,
        "source_counts": source_counts,
        "status_counts": status_counts,
        "leads_with_detected_price": sum(1 for lead in result.leads if lead.get("detected_price") is not None),
        "structured_product_leads": sum(1 for lead in result.leads if lead.get("status") == "structured_product_found"),
        "google_news_unresolved": sum(1 for lead in result.leads if lead.get("status") == "google_news_link_unresolved"),
        "errors": result.errors,
    })
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Sem links afiliados criados; sem aprovação ou publicação.")
    if result.feeds_read == 0 and not gatry_ok:
        raise SystemExit("Nenhum feed RSS nem fonte direta pôde ser consultado; execução marcada como falha.")

if __name__ == "__main__": main()
