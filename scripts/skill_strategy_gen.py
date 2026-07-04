from __future__ import annotations

import argparse
import json
from pathlib import Path

from replication_core import (
    date_iso,
    load_daily_basic,
    load_feature_cache,
    load_financial,
    load_market,
    load_security_meta,
    load_yaml,
    parse_date,
    resolve_path,
    score_universe,
    write_json,
)


def generate_positions(config_path: str | Path, as_of: str | int) -> dict:
    cfg = load_yaml(config_path)
    market = load_market(cfg["data"]["market_snapshot"])
    financial = load_financial(cfg["data"]["financial_snapshot"])
    daily_basic = load_daily_basic(cfg["data"].get("daily_basic_snapshot"))
    security_meta = load_security_meta(cfg["data"].get("stock_basic_snapshot"))
    feature_cache = load_feature_cache(cfg["data"].get("feature_cache"))
    as_of_int = parse_date(as_of)
    ranked = score_universe(market, financial, daily_basic, security_meta, as_of_int, cfg, feature_cache)
    hold_n = int(cfg["strategy"]["hold_n"])
    return {
        "skill_name": cfg["skill"]["name"],
        "version": cfg["skill"]["version"],
        "as_of": date_iso(as_of_int),
        "n_universe_scored": len(ranked),
        "n_holdings": min(hold_n, len(ranked)),
        "holdings": ranked[:hold_n],
    }


def main() -> None:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(base / "skill_config.yaml"))
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--output")
    args = parser.parse_args()

    payload = generate_positions(args.config, args.as_of)
    if args.output:
        write_json(args.output, payload)
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
