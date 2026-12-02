#!/usr/bin/env python3
"""Descobre leads via RSS público e dados Schema.org em domínios autorizados."""
import argparse, json
from pathlib import Path
from discovery_engine import discover, env_config

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="artifacts/discovery")
    parser.add_argument("--max-entries", type=int, default=40)
    args = parser.parse_args(argv)
    if not 1 <= args.max_entries <= 200: raise SystemExit("--max-entries deve estar entre 1 e 200")
    queries, feeds, domains = env_config()
    result = discover(queries, feeds, domains, args.max_entries)
    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
    (out / "leads.json").write_text(json.dumps(result.leads, ensure_ascii=False, indent=2), encoding="utf-8")
    observations = [{k:v for k,v in x.items() if k != "product_url"} for x in result.observations]
    (out / "observations.json").write_text(json.dumps(observations, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k:getattr(result,k) for k in ("feeds_read","entries_seen","pages_fetched","pages_skipped")}
    summary.update({"normalized_observations":len(observations),"errors":result.errors})
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print("Sem links afiliados criados; sem aprovação ou publicação.")

if __name__ == "__main__": main()
