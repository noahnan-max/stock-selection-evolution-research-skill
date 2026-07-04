#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Iterable
import os

SCRIPTS = os.environ.get("INVEST_AGENT_SCRIPTS", "").strip()
if SCRIPTS:
    sys.path.insert(0, SCRIPTS)

PROJECT_ROOT = Path(__file__).resolve().parents[1]

DAILY_BASIC_FIELDS_FULL = "ts_code,trade_date,pb,pe_ttm,total_mv,circ_mv,dv_ratio,dv_ttm"
DAILY_BASIC_FIELDS_BASE = "ts_code,trade_date,pb,pe_ttm"
FINA_FIELDS_FULL = ",".join(
    [
        "ts_code",
        "ann_date",
        "end_date",
        "roe_yearly",
        "roe",
        "roe_dt",
        "debt_to_assets",
        "netprofit_yoy",
        "ocf_to_profit",
        "grossprofit_margin",
        "roic",
        "or_yoy",
        "q_sales_yoy",
        "q_profit_yoy",
    ]
)
FINA_FIELDS_BASE = "ts_code,ann_date,end_date,roe_yearly,roe,roe_dt,debt_to_assets,netprofit_yoy,ocf_to_profit,grossprofit_margin"


def to_ts_code(value: str) -> str:
    value = str(value).strip()
    if not value:
        return ""
    if "." in value:
        return value
    return value + (".SH" if value.startswith("6") else ".SZ")


def fnum(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def load_symbols(args: argparse.Namespace, pro: Any) -> list[str]:
    if args.symbols:
        raw = args.symbols.split(",")
    elif args.symbols_file:
        raw = Path(args.symbols_file).read_text(encoding="utf-8").split()
    elif args.universe_source == "stock_basic":
        df = pro.stock_basic(exchange="", list_status="L", fields="ts_code,symbol,name,area,industry,list_date,market")
        raw = list(df["ts_code"]) if df is not None and len(df) else []
        universe_path = output_root(args) / "universe_stock_basic.jsonl"
        universe_path.parent.mkdir(parents=True, exist_ok=True)
        with universe_path.open("w", encoding="utf-8") as f:
            for _, row in df.iterrows():
                f.write(json.dumps({k: safe_cell(row.get(k)) for k in df.columns}, ensure_ascii=False) + "\n")
    else:
        raise SystemExit("Provide --symbols, --symbols-file, or --universe-source stock_basic")
    symbols = [to_ts_code(x) for x in raw if str(x).strip()]
    symbols = list(dict.fromkeys(symbols))
    if args.limit_symbols:
        symbols = symbols[: args.limit_symbols]
    return symbols


def output_root(args: argparse.Namespace) -> Path:
    return Path(args.output_root) / "snapshots" / args.snapshot_id


def done_symbols(path: Path) -> set[str]:
    if not path.exists():
        return set()
    done: set[str] = set()
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            symbol = row.get("symbol")
            if symbol:
                done.add(str(symbol))
    return done


def safe_cell(value: Any) -> Any:
    if value is None:
        return None
    try:
        if value != value:
            return None
    except Exception:
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:
            return str(value)
    return value


def write_rows(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    count = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            count += 1
    return count


def fetch_market(symbol: str, begin: str, end: str, snapshot_id: str, adj: str) -> list[dict[str, Any]]:
    import tushare as ts

    df = ts.pro_bar(ts_code=symbol, adj=adj, start_date=begin, end_date=end)
    if df is None or len(df) == 0:
        return []
    rows: list[dict[str, Any]] = []
    for _, r in df.iterrows():
        rows.append(
            {
                "symbol": symbol,
                "trade_date": str(r["trade_date"]),
                "open": fnum(r.get("open")),
                "high": fnum(r.get("high")),
                "low": fnum(r.get("low")),
                "close": fnum(r.get("close")),
                "volume": fnum(r.get("vol")),
                "amount": fnum(r.get("amount")),
                "adj_type": adj,
                "source_id": "tushare",
                "data_snapshot_id": snapshot_id,
            }
        )
    rows.sort(key=lambda x: (x["symbol"], x["trade_date"]))
    return rows


def fetch_daily_basic(pro: Any, symbol: str, begin: str, end: str, snapshot_id: str) -> list[dict[str, Any]]:
    try:
        df = pro.query("daily_basic", ts_code=symbol, start_date=begin, end_date=end, fields=DAILY_BASIC_FIELDS_FULL)
    except Exception:
        df = pro.query("daily_basic", ts_code=symbol, start_date=begin, end_date=end, fields=DAILY_BASIC_FIELDS_BASE)
    if df is None or len(df) == 0:
        return []
    rows: list[dict[str, Any]] = []
    for _, r in df.iterrows():
        rows.append(
            {
                "symbol": symbol,
                "trade_date": str(r["trade_date"]),
                "pb": fnum(r.get("pb")),
                "pe_ttm": fnum(r.get("pe_ttm")),
                "total_mv": fnum(r.get("total_mv")),
                "circ_mv": fnum(r.get("circ_mv")),
                "dv_ratio": fnum(r.get("dv_ratio")),
                "dv_ttm": fnum(r.get("dv_ttm")),
                "source_id": "tushare",
                "data_snapshot_id": snapshot_id,
            }
        )
    rows.sort(key=lambda x: (x["symbol"], x["trade_date"]))
    return rows


def fetch_fina(pro: Any, symbol: str, begin: str, end: str, snapshot_id: str) -> list[dict[str, Any]]:
    try:
        df = pro.query("fina_indicator", ts_code=symbol, start_date=begin, end_date=end, fields=FINA_FIELDS_FULL)
    except Exception:
        df = pro.query("fina_indicator", ts_code=symbol, start_date=begin, end_date=end, fields=FINA_FIELDS_BASE)
    if df is None or len(df) == 0:
        return []
    rows: list[dict[str, Any]] = []
    for _, r in df.iterrows():
        ann_date = r.get("ann_date")
        if not ann_date:
            continue
        row = {
            "symbol": symbol,
            "ann_date": str(ann_date),
            "end_date": str(r.get("end_date")),
            "source_id": "tushare",
            "data_snapshot_id": snapshot_id,
        }
        for field in [
            "roe_yearly",
            "roe",
            "roe_dt",
            "debt_to_assets",
            "netprofit_yoy",
            "ocf_to_profit",
            "grossprofit_margin",
            "roic",
            "or_yoy",
            "q_sales_yoy",
            "q_profit_yoy",
        ]:
            row[field] = fnum(r.get(field))
        rows.append(row)
    rows.sort(key=lambda x: (x["symbol"], x["ann_date"], x.get("end_date") or ""))
    return rows


def scan_jsonl(path: Path, date_keys: tuple[str, ...]) -> dict[str, Any]:
    if not path.exists():
        return {"path": str(path), "exists": False}
    n = 0
    symbols: set[str] = set()
    dates: list[int] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            n += 1
            if row.get("symbol"):
                symbols.add(str(row["symbol"]))
            for key in date_keys:
                if row.get(key):
                    text = str(row[key])[:10].replace("-", "")
                    if len(text) >= 8 and text[:8].isdigit():
                        dates.append(int(text[:8]))
                        break
    return {
        "path": str(path),
        "exists": True,
        "row_count": n,
        "symbol_count": len(symbols),
        "date_start": str(min(dates)) if dates else None,
        "date_end": str(max(dates)) if dates else None,
    }


def write_manifest(args: argparse.Namespace, symbols: list[str], stats: dict[str, Any], errors: list[dict[str, Any]]) -> None:
    root = output_root(args)
    manifest = {
        "snapshot_id": args.snapshot_id,
        "source_id": "tushare",
        "begin": args.begin,
        "end": args.end,
        "symbols_requested": len(symbols),
        "datasets_requested": args.datasets,
        "quality_status": "pass" if not errors else ("partial" if any(v.get("row_count", 0) for v in stats.values()) else "failed"),
        "stats": stats,
        "error_count": len(errors),
        "errors_path": str(root / "errors.json"),
        "credential_note": "Credentials are read through the existing local tushare_client boundary and are not written here.",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (root / "errors.json").write_text(json.dumps(errors, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-id", required=True)
    parser.add_argument("--begin", required=True)
    parser.add_argument("--end", required=True)
    parser.add_argument("--symbols")
    parser.add_argument("--symbols-file")
    parser.add_argument("--universe-source", choices=["stock_basic"])
    parser.add_argument("--limit-symbols", type=int)
    parser.add_argument("--datasets", default="market,daily_basic,fina")
    parser.add_argument("--output-root", default=str(PROJECT_ROOT / "prototype_output"))
    parser.add_argument("--adj", default="qfq")
    parser.add_argument("--sleep", type=float, default=0.16)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()

    import tushare_client as tsc

    pro = tsc.get_pro()
    symbols = load_symbols(args, pro)
    root = output_root(args)
    canonical = root / "canonical"
    canonical.mkdir(parents=True, exist_ok=True)

    datasets = {x.strip() for x in args.datasets.split(",") if x.strip()}
    paths = {
        "market": canonical / "daily_bar.jsonl",
        "daily_basic": canonical / "daily_basic.jsonl",
        "fina": canonical / "fina_indicator.jsonl",
    }
    done = {name: done_symbols(path) if args.resume else set() for name, path in paths.items()}
    errors: list[dict[str, Any]] = []
    written = {name: 0 for name in paths}
    start = time.time()

    for idx, symbol in enumerate(symbols, 1):
        if "market" in datasets and symbol not in done["market"]:
            try:
                rows = fetch_market(symbol, args.begin, args.end, args.snapshot_id, args.adj)
                if not rows:
                    errors.append({"dataset": "market", "symbol": symbol, "error": "empty"})
                written["market"] += write_rows(paths["market"], rows)
            except Exception as exc:
                errors.append({"dataset": "market", "symbol": symbol, "error": str(exc)[:200]})
            time.sleep(args.sleep)

        if "daily_basic" in datasets and symbol not in done["daily_basic"]:
            try:
                rows = fetch_daily_basic(pro, symbol, args.begin, args.end, args.snapshot_id)
                if not rows:
                    errors.append({"dataset": "daily_basic", "symbol": symbol, "error": "empty"})
                written["daily_basic"] += write_rows(paths["daily_basic"], rows)
            except Exception as exc:
                errors.append({"dataset": "daily_basic", "symbol": symbol, "error": str(exc)[:200]})
            time.sleep(args.sleep)

        if "fina" in datasets and symbol not in done["fina"]:
            try:
                rows = fetch_fina(pro, symbol, args.begin, args.end, args.snapshot_id)
                if not rows:
                    errors.append({"dataset": "fina", "symbol": symbol, "error": "empty"})
                written["fina"] += write_rows(paths["fina"], rows)
            except Exception as exc:
                errors.append({"dataset": "fina", "symbol": symbol, "error": str(exc)[:200]})
            time.sleep(args.sleep)

        if idx == 1 or idx % 50 == 0 or idx == len(symbols):
            progress = {
                "snapshot_id": args.snapshot_id,
                "processed": idx,
                "total": len(symbols),
                "written_rows": written,
                "errors": len(errors),
                "elapsed_seconds": round(time.time() - start, 1),
            }
            (root / "progress.json").write_text(json.dumps(progress, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(progress, ensure_ascii=False))

    stats = {
        "market": scan_jsonl(paths["market"], ("trade_date",)),
        "daily_basic": scan_jsonl(paths["daily_basic"], ("trade_date",)),
        "fina": scan_jsonl(paths["fina"], ("ann_date", "end_date")),
    }
    write_manifest(args, symbols, stats, errors)
    result = {"snapshot_id": args.snapshot_id, "stats": stats, "error_count": len(errors), "seconds": round(time.time() - start, 1)}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if any(v.get("row_count", 0) for v in stats.values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())
