#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def symbol_set(path: Path) -> set[str]:
    return {line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}


def select_extra_symbols(stock_basic_path: Path, base_symbols_path: Path, limit: int) -> list[str]:
    base_symbols = symbol_set(base_symbols_path)
    rows = [
        row
        for row in read_jsonl(stock_basic_path)
        if row.get("symbol")
        and row.get("symbol") not in base_symbols
        and not str(row.get("name") or "").upper().startswith("*ST")
        and "ST" not in str(row.get("name") or "").upper()
    ]
    by_industry: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_industry[str(row.get("industry") or "unknown")].append(row)
    for industry_rows in by_industry.values():
        industry_rows.sort(key=lambda r: (str(r.get("list_date") or "99999999"), str(r.get("symbol"))))

    selected: list[str] = []
    industries = sorted(by_industry, key=lambda k: (-len(by_industry[k]), k))
    while len(selected) < limit:
        changed = False
        for industry in industries:
            bucket = by_industry[industry]
            if not bucket:
                continue
            selected.append(str(bucket.pop(0)["symbol"]))
            changed = True
            if len(selected) >= limit:
                break
        if not changed:
            break
    return selected


def merge_jsonl(paths: list[Path], output: Path) -> dict[str, Any]:
    output.parent.mkdir(parents=True, exist_ok=True)
    row_count = 0
    symbols: set[str] = set()
    date_min: str | None = None
    date_max: str | None = None
    with output.open("w", encoding="utf-8") as out:
        for path in paths:
            if not path.exists():
                continue
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    row_count += 1
                    if row.get("symbol"):
                        symbols.add(str(row["symbol"]))
                    date = row.get("trade_date") or row.get("ann_date") or row.get("end_date")
                    if date:
                        date_text = str(date)[:10].replace("-", "")
                        date_min = date_text if date_min is None else min(date_min, date_text)
                        date_max = date_text if date_max is None else max(date_max, date_text)
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {
        "path": str(output),
        "row_count": row_count,
        "symbol_count": len(symbols),
        "date_start": date_min,
        "date_end": date_max,
    }


def write_pilot_config(template: Path, output: Path, pilot_snapshot_id: str) -> None:
    text = template.read_text(encoding="utf-8")
    text = text.replace("name: huatai_cleanroom_quality_lowvol", "name: huatai_cleanroom_quality_lowvol_all_a_pilot")
    text = text.replace(
        "prototype_output/snapshots/huatai_zz500_2014_2026/canonical/daily_bar.jsonl",
        f"prototype_output/snapshots/{pilot_snapshot_id}/canonical/daily_bar.jsonl",
    )
    text = text.replace(
        "prototype_output/snapshots/huatai_zz500_2014_2026/canonical/fina_indicator.jsonl",
        f"prototype_output/snapshots/{pilot_snapshot_id}/canonical/fina_indicator.jsonl",
    )
    text = text.replace(
        "prototype_output/snapshots/huatai_zz500_2014_2026/canonical/daily_basic.jsonl",
        f"prototype_output/snapshots/{pilot_snapshot_id}/canonical/daily_basic.jsonl",
    )
    text = text.replace(
        "prototype_output/snapshots/huatai_zz500_2014_2026/canonical/stock_basic.jsonl",
        f"prototype_output/snapshots/{pilot_snapshot_id}/canonical/stock_basic.jsonl",
    )
    if "feature_cache:" not in text:
        text = text.replace(
            f"stock_basic_snapshot: prototype_output/snapshots/{pilot_snapshot_id}/canonical/stock_basic.jsonl",
            f"stock_basic_snapshot: prototype_output/snapshots/{pilot_snapshot_id}/canonical/stock_basic.jsonl\n"
            f"  feature_cache: prototype_output/snapshots/{pilot_snapshot_id}/canonical/feature_cache.jsonl",
        )
    output.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--extra-limit", type=int, default=200)
    parser.add_argument("--base-snapshot-id", default="huatai_zz500_2014_2026")
    parser.add_argument("--extra-snapshot-id", default="huatai_all_a_pilot_extra200_2014_2026")
    parser.add_argument("--pilot-snapshot-id", default="huatai_all_a_pilot_700_2014_2026")
    args = parser.parse_args()

    snapshots = PROJECT_ROOT / "prototype_output" / "snapshots"
    base_root = snapshots / args.base_snapshot_id / "canonical"
    extra_root = snapshots / args.extra_snapshot_id / "canonical"
    pilot_root = snapshots / args.pilot_snapshot_id
    pilot_canonical = pilot_root / "canonical"
    stock_basic_path = base_root / "stock_basic.jsonl"
    base_symbols_path = snapshots / "zz500_members_from_pb.txt"
    symbols_path = snapshots / f"{args.extra_snapshot_id}_symbols.txt"

    selected = select_extra_symbols(stock_basic_path, base_symbols_path, args.extra_limit)
    symbols_path.write_text("\n".join(selected) + "\n", encoding="utf-8")

    stats: dict[str, Any] = {
        "extra_symbols_path": str(symbols_path),
        "extra_symbols": len(selected),
        "extra_snapshot_available": extra_root.exists(),
    }
    if extra_root.exists():
        stats["market"] = merge_jsonl([base_root / "daily_bar.jsonl", extra_root / "daily_bar.jsonl"], pilot_canonical / "daily_bar.jsonl")
        stats["daily_basic"] = merge_jsonl([base_root / "daily_basic.jsonl", extra_root / "daily_basic.jsonl"], pilot_canonical / "daily_basic.jsonl")
        stats["fina"] = merge_jsonl([base_root / "fina_indicator.jsonl", extra_root / "fina_indicator.jsonl"], pilot_canonical / "fina_indicator.jsonl")
        shutil.copy2(stock_basic_path, pilot_canonical / "stock_basic.jsonl")
        write_pilot_config(
            PROJECT_ROOT / "huatai_cleanroom_replication" / "skill_config.yaml",
            PROJECT_ROOT / "huatai_cleanroom_replication" / "skill_config_all_a_pilot.yaml",
            args.pilot_snapshot_id,
        )

    manifest = {
        "snapshot_id": args.pilot_snapshot_id,
        "base_snapshot_id": args.base_snapshot_id,
        "extra_snapshot_id": args.extra_snapshot_id,
        "selection_rule": "current listed non-ZZ500 symbols, ST names excluded, deterministic round-robin by industry",
        "stats": stats,
    }
    pilot_root.mkdir(parents=True, exist_ok=True)
    (pilot_root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
