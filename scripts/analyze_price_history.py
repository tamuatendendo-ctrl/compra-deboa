#!/usr/bin/env python3
"""Gera relatório histórico por produto a partir de observações JSON."""
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from price_intelligence import analyze_price_history


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSON com lista de observações")
    parser.add_argument("--output", default="artifacts/price-intelligence.json")
    parser.add_argument("--lookback-days", type=int, default=90)
    args = parser.parse_args(argv)
    if not 1 <= args.lookback_days <= 365:
        raise SystemExit("--lookback-days deve estar entre 1 e 365")
    raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    observations = raw.get("observations", []) if isinstance(raw, dict) else raw
    if not isinstance(observations, list):
        raise SystemExit("O JSON precisa conter uma lista de observações.")
    grouped = defaultdict(list)
    for item in observations:
        if not isinstance(item, dict) or not item.get("marketplace") or not item.get("external_id"):
            continue
        grouped[(str(item["marketplace"]), str(item["external_id"]))].append(item)
    now = datetime.now(timezone.utc)
    reports = []
    for (marketplace, external_id), history in sorted(grouped.items()):
        latest = sorted(
            (x for x in history if isinstance(x.get("observed_at"), str)),
            key=lambda x: x["observed_at"],
        )
        if not latest:
            continue
        current = latest[-1].get("final_price", latest[-1].get("price"))
        try:
            current = float(current)
        except (TypeError, ValueError):
            continue
        result = analyze_price_history(
            latest[:-1], current, as_of=now, lookback_days=args.lookback_days,
            suspicious_reference_price=latest[-1].get("reference_price") or latest[-1].get("original_price"),
        )
        reports.append({
            "marketplace": marketplace, "external_id": external_id,
            "title": latest[-1].get("title"), "current_price": current, **result,
        })
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "products_analyzed": len(reports),
        "history_sufficient": sum(1 for x in reports if x["history_sufficient"]),
        "suspicious_reference_prices": sum(1 for x in reports if x["reference_price_suspicious"]),
        "products": reports,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Produtos analisados: {len(reports)}")
    print(f"Com histórico suficiente: {sum(1 for x in reports if x['history_sufficient'])}")
    print(f"Referências suspeitas: {sum(1 for x in reports if x['reference_price_suspicious'])}")
    print(f"Relatório: {output}")


if __name__ == "__main__":
    main()
