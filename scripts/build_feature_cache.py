#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from replication_core import (
    build_feature_map,
    date_iso,
    feature_cache_signature,
    load_daily_basic,
    load_financial,
    load_market,
    load_security_meta,
    load_yaml,
    parse_date,
    rebalance_schedule,
    resolve_path,
    trading_dates,
    write_json,
)


def cache_dates(cfg: dict[str, Any], market: dict[str, Any]) -> list[int]:
    all_dates = trading_dates(market)
    out: set[int] = set()
    for split_cfg in cfg["sample_splits"].values():
        requested_start = parse_date(split_cfg["start"])
        requested_end = parse_date(split_cfg["end"])
        dates = [d for d in all_dates if requested_start <= d <= requested_end]
        if len(dates) < 2:
            continue
        out.add(dates[0])
        for d in rebalance_schedule(dates, int(cfg["strategy"]["rebalance_days"])):
            if d in dates[:-1]:
                out.add(d)
    return sorted(out)


def build_cache(config_path: str | Path, output_path: str | Path | None = None) -> dict[str, Any]:
    cfg = load_yaml(config_path)
    market = load_market(cfg["data"]["market_snapshot"])
    financial = load_financial(cfg["data"]["financial_snapshot"])
    daily_basic = load_daily_basic(cfg["data"].get("daily_basic_snapshot"))
    security_meta = load_security_meta(cfg["data"].get("stock_basic_snapshot"))
    target = resolve_path(output_path or cfg["data"]["feature_cache"])
    dates = cache_dates(cfg, market)

    target.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    row_count = 0
    symbols_seen: set[str] = set()
    counts_by_date: dict[str, int] = {}
    with target.open("w", encoding="utf-8") as f:
        for idx, as_of in enumerate(dates, 1):
            features = build_feature_map(market, financial, daily_basic, security_meta, as_of, cfg)
            counts_by_date[date_iso(as_of)] = len(features)
            for symbol, values in sorted(features.items()):
                symbols_seen.add(symbol)
                row = {"as_of": date_iso(as_of), "symbol": symbol}
                row.update(values)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                row_count += 1
            if idx == 1 or idx % 25 == 0 or idx == len(dates):
                print(
                    json.dumps(
                        {
                            "processed_dates": idx,
                            "total_dates": len(dates),
                            "row_count": row_count,
                            "elapsed_seconds": round(time.time() - start, 1),
                        },
                        ensure_ascii=False,
                    )
                )

    metadata = {
        "cache_path": str(target),
        "signature": feature_cache_signature(cfg),
        "date_count": len(dates),
        "row_count": row_count,
        "symbols_seen": len(symbols_seen),
        "counts_by_date_sample": {
            key: counts_by_date[key]
            for key in list(counts_by_date)[:3] + list(counts_by_date)[-3:]
        },
        "elapsed_seconds": round(time.time() - start, 1),
    }
    write_json(target.with_suffix(".meta.json"), metadata)
    return metadata


def main() -> None:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(base / "skill_config.yaml"))
    parser.add_argument("--output")
    args = parser.parse_args()
    print(json.dumps(build_cache(args.config, args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
