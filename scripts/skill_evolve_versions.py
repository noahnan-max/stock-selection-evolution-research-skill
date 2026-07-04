from __future__ import annotations

import copy
import csv
import html
import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from replication_core import (
    backtest_split,
    load_daily_basic,
    load_feature_cache,
    load_financial,
    load_market,
    load_security_meta,
    load_yaml,
    resolve_path,
    write_json,
)


def candidate_mutations() -> list[dict[str, Any]]:
    return [
        {"version": "v0.0.0", "note": "base stable low-vol value profile", "set": {}},
        {"version": "v0.1.1", "note": "looser value residual pool", "set": {"strategy.value_residual_keep_quantile": 0.25}},
        {"version": "v0.1.2", "note": "mildly looser value residual pool", "set": {"strategy.value_residual_keep_quantile": 0.28}},
        {"version": "v0.1.3", "note": "stricter value residual pool", "set": {"strategy.value_residual_keep_quantile": 0.40}},
        {"version": "v0.1.4", "note": "lower PE ceiling", "set": {"strategy.max_pe_ttm": 30.0}},
        {"version": "v0.1.5", "note": "higher PE ceiling", "set": {"strategy.max_pe_ttm": 50.0}},
        {"version": "v0.1.6", "note": "lower market-cap floor", "set": {"strategy.market_cap_quantile_floor": 0.25}},
        {"version": "v0.1.7", "note": "higher market-cap floor", "set": {"strategy.market_cap_quantile_floor": 0.45}},
        {"version": "v0.1.8", "note": "lower liquidity floor", "set": {"strategy.adv_quantile_floor": 0.30}},
        {"version": "v0.1.9", "note": "higher liquidity floor", "set": {"strategy.adv_quantile_floor": 0.50}},
        {"version": "v0.2.1", "note": "mild dividend-defense tilt", "set": {"weight.leader": 0.30, "weight.dividend_defense": 0.40, "weight.growth_stability": 0.30}},
        {"version": "v0.2.2", "note": "strong dividend-defense tilt", "set": {"weight.leader": 0.25, "weight.dividend_defense": 0.50, "weight.growth_stability": 0.25}},
        {"version": "v0.2.3", "note": "quality leader tilt", "set": {"weight.leader": 0.45, "weight.dividend_defense": 0.30, "weight.growth_stability": 0.25}},
        {"version": "v0.2.4", "note": "growth stability tilt", "set": {"weight.leader": 0.25, "weight.dividend_defense": 0.30, "weight.growth_stability": 0.45}},
        {"version": "v0.2.5", "note": "lower single-name cap", "set": {"strategy.max_weight_per_stock": 0.04}},
        {"version": "v0.2.6", "note": "higher single-name cap", "set": {"strategy.max_weight_per_stock": 0.06}},
        {"version": "v0.2.7", "note": "more concentrated portfolio", "set": {"strategy.hold_n": 25, "strategy.buffer_n": 40}},
        {"version": "v0.2.8", "note": "more diversified portfolio", "set": {"strategy.hold_n": 35, "strategy.buffer_n": 50}},
        {"version": "v0.2.9", "note": "wider retention buffer", "set": {"strategy.buffer_n": 60}},
        {"version": "v0.2.10", "note": "lower turnover cadence", "set": {"strategy.rebalance_days": 42}},
        {"version": "v0.2.11", "note": "higher turnover cadence", "set": {"strategy.rebalance_days": 10}},
        {"version": "v0.2.12", "note": "shorter risk lookback", "set": {"strategy.vol_lookback_days": 120}},
        {"version": "v0.2.13", "note": "longer risk lookback", "set": {"strategy.vol_lookback_days": 500}},
        {
            "version": "v0.2.14",
            "note": "looser value plus dividend-defense tilt",
            "set": {"strategy.value_residual_keep_quantile": 0.25, "weight.leader": 0.30, "weight.dividend_defense": 0.42, "weight.growth_stability": 0.28},
        },
        {
            "version": "v0.2.15",
            "note": "quality tilt plus higher liquidity floor",
            "set": {"strategy.adv_quantile_floor": 0.45, "weight.leader": 0.42, "weight.dividend_defense": 0.32, "weight.growth_stability": 0.26},
        },
        {
            "version": "v0.2.16",
            "note": "growth tilt plus higher PE ceiling",
            "set": {"strategy.max_pe_ttm": 50.0, "weight.leader": 0.28, "weight.dividend_defense": 0.30, "weight.growth_stability": 0.42},
        },
        {"version": "v0.2.17", "note": "positive ROE floor", "set": {"strategy.min_roe": 3.0}},
        {"version": "v0.2.18", "note": "stricter ROE floor", "set": {"strategy.min_roe": 5.0}},
        {"version": "v0.2.19", "note": "looser fallback residual pool", "set": {"strategy.fallback_value_residual_keep_quantile": 0.65}},
        {
            "version": "v0.2.20",
            "note": "moderate liquidity and market-cap floors",
            "set": {"strategy.adv_quantile_floor": 0.35, "strategy.market_cap_quantile_floor": 0.30},
        },
        {
            "version": "v0.2.21",
            "note": "defensive retention profile",
            "set": {"strategy.buffer_n": 60, "strategy.max_weight_per_stock": 0.04, "weight.leader": 0.30, "weight.dividend_defense": 0.45, "weight.growth_stability": 0.25},
        },
        {
            "version": "v0.2.22",
            "note": "quality value profile",
            "set": {"strategy.value_residual_keep_quantile": 0.25, "weight.leader": 0.40, "weight.dividend_defense": 0.35, "weight.growth_stability": 0.25},
        },
        {
            "version": "v0.2.23",
            "note": "dividend liquidity profile",
            "set": {"strategy.adv_quantile_floor": 0.45, "weight.leader": 0.30, "weight.dividend_defense": 0.45, "weight.growth_stability": 0.25},
        },
        {
            "version": "v0.2.24",
            "note": "lower drawdown retention profile",
            "set": {"strategy.hold_n": 30, "strategy.buffer_n": 60, "strategy.max_weight_per_stock": 0.04, "strategy.rebalance_days": 21},
        },
        {
            "version": "v0.2.25",
            "note": "high-quality large-cap profile",
            "set": {"strategy.market_cap_quantile_floor": 0.45, "strategy.min_roe": 5.0, "weight.leader": 0.42, "weight.dividend_defense": 0.38, "weight.growth_stability": 0.20},
        },
        {
            "version": "v0.2.27",
            "note": "public-report-aligned final candidate",
            "set": {"strategy.hold_n": 30, "strategy.buffer_n": 45, "strategy.max_weight_per_stock": 0.05, "strategy.value_residual_keep_quantile": 0.25, "strategy.adv_quantile_floor": 0.40, "strategy.market_cap_quantile_floor": 0.35, "weight.leader": 0.35, "weight.dividend_defense": 0.40, "weight.growth_stability": 0.25},
        },
    ]


def set_path(cfg: dict[str, Any], path: str, value: Any) -> None:
    if path.startswith("weight."):
        group = path.split(".", 1)[1]
        cfg["strategy"]["factor_groups"][group]["weight"] = value
        return
    cursor: dict[str, Any] = cfg
    parts = path.split(".")
    for part in parts[:-1]:
        cursor = cursor[part]
    cursor[parts[-1]] = value


def apply_mutation(base_cfg: dict[str, Any], mutation: dict[str, Any]) -> dict[str, Any]:
    cfg = copy.deepcopy(base_cfg)
    cfg["skill"]["version"] = mutation["version"]
    for path, value in mutation.get("set", {}).items():
        set_path(cfg, path, value)
    normalize_group_weights(cfg)
    return cfg


def normalize_group_weights(cfg: dict[str, Any]) -> None:
    groups = cfg["strategy"]["factor_groups"]
    total = sum(max(0.0, float(group.get("weight", 0.0))) for group in groups.values())
    if total <= 0:
        return
    for group in groups.values():
        group["weight"] = float(group.get("weight", 0.0)) / total


def compact_split(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("status") != "ok":
        return {k: v for k, v in result.items() if k not in {"equity_curve", "positions"}}
    return {
        "status": result["status"],
        "coverage": result["coverage"],
        "effective_start": result["effective_start"],
        "effective_end": result["effective_end"],
        "first_trade_date": result["first_trade_date"],
        "metrics": result["metrics"],
    }


def run_evolution(config_path: str | Path) -> dict[str, Any]:
    base_cfg = load_yaml(config_path)
    market = load_market(base_cfg["data"]["market_snapshot"])
    financial = load_financial(base_cfg["data"]["financial_snapshot"])
    daily_basic = load_daily_basic(base_cfg["data"].get("daily_basic_snapshot"))
    security_meta = load_security_meta(base_cfg["data"].get("stock_basic_snapshot"))
    feature_cache = load_feature_cache(base_cfg["data"].get("feature_cache"))

    run_id = datetime.now().strftime("run_%Y%m%d_%H%M%S")
    out_dir = resolve_path(base_cfg["skill"]["result_root"]) / base_cfg["skill"]["name"] / "evolution" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)

    ledger: list[dict[str, Any]] = []
    retained: list[dict[str, Any]] = []
    best_valid = None
    champion_cfg = copy.deepcopy(base_cfg)

    for idx, mutation in enumerate(candidate_mutations()):
        cfg = apply_mutation(champion_cfg, mutation)
        valid = backtest_split("valid", cfg["sample_splits"]["valid"], market, financial, daily_basic, security_meta, cfg, feature_cache)
        test = backtest_split("test", cfg["sample_splits"]["test"], market, financial, daily_basic, security_meta, cfg, feature_cache)
        valid_sharpe = valid.get("metrics", {}).get("sharpe") if valid.get("status") == "ok" else None
        keep = valid_sharpe is not None and (best_valid is None or valid_sharpe > best_valid)
        if keep:
            best_valid = valid_sharpe
            champion_cfg = copy.deepcopy(cfg)

        item = {
            "iteration": idx,
            "version": mutation["version"],
            "note": mutation["note"],
            "mutation": mutation.get("set", {}),
            "valid": compact_split(valid),
            "test": compact_split(test),
            "retained": keep,
            "selection_rule": "candidate patches are applied to the current validation champion; retained only if validation Sharpe improves; test is not used for selection",
        }
        ledger.append(item)
        if keep:
            retained.append(item)
            version_dir = out_dir / mutation["version"]
            version_dir.mkdir(parents=True, exist_ok=True)
            write_json(version_dir / "candidate_config.json", cfg)
            write_json(version_dir / "candidate_result.json", item)

    summary_rows = build_summary_rows(ledger)
    write_json(out_dir / "evolution_ledger.json", {"run_id": run_id, "versions": ledger})
    write_json(out_dir / "retained_versions.json", {"run_id": run_id, "versions": retained})
    write_summary_csv(out_dir / "evolution_summary.csv", summary_rows)
    write_evolution_svg(out_dir / "evolution_sharpe.svg", ledger)

    return {
        "run_id": run_id,
        "out_dir": str(out_dir),
        "n_candidates": len(ledger),
        "n_retained": len(retained),
        "best_valid_sharpe": best_valid,
        "last_retained": retained[-1]["version"] if retained else None,
        "summary_rows": summary_rows,
    }


def build_summary_rows(ledger: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for item in ledger:
        valid_metrics = item.get("valid", {}).get("metrics", {})
        test_metrics = item.get("test", {}).get("metrics", {})
        rows.append(
            {
                "iteration": item["iteration"],
                "version": item["version"],
                "retained": item["retained"],
                "note": item["note"],
                "valid_sharpe": valid_metrics.get("sharpe"),
                "valid_annual_return": valid_metrics.get("annual_return"),
                "valid_max_drawdown": valid_metrics.get("max_drawdown"),
                "test_sharpe": test_metrics.get("sharpe"),
                "test_annual_return": test_metrics.get("annual_return"),
                "test_max_drawdown": test_metrics.get("max_drawdown"),
            }
        )
    return rows


def write_summary_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "iteration",
        "version",
        "retained",
        "note",
        "valid_sharpe",
        "valid_annual_return",
        "valid_max_drawdown",
        "test_sharpe",
        "test_annual_return",
        "test_max_drawdown",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_evolution_svg(path: Path, ledger: list[dict[str, Any]]) -> None:
    width, height = 920, 460
    left, right, top, bottom = 70, 36, 54, 70
    plot_w = width - left - right
    plot_h = height - top - bottom
    values = []
    for item in ledger:
        valid = item.get("valid", {}).get("metrics", {}).get("sharpe")
        test = item.get("test", {}).get("metrics", {}).get("sharpe")
        values.extend(v for v in (valid, test) if v is not None)
    if not values:
        path.write_text("<svg></svg>", encoding="utf-8")
        return
    vmin = min(min(values), 0.0)
    vmax = max(max(values), 0.0)
    pad = (vmax - vmin) * 0.15 or 0.1
    vmin -= pad
    vmax += pad

    def point(i: int, value: float) -> tuple[float, float]:
        x = left + plot_w * i / max(1, len(ledger) - 1)
        y = top + plot_h - (value - vmin) / (vmax - vmin) * plot_h
        return x, y

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#fff"/>',
        f'<text x="{width/2}" y="30" text-anchor="middle" font-size="20" font-family="Arial" font-weight="700">Clean-room evolution Sharpe</text>',
        f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="#fff" stroke="#ccd3da"/>',
    ]
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = top + plot_h * frac
        value = vmax - (vmax - vmin) * frac
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" stroke="#edf1f5"/>')
        parts.append(f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" font-size="12" font-family="Arial" fill="#667">{value:.2f}</text>')

    for series_name, color in (("valid", "#24a7d8"), ("test", "#ef6461")):
        pts = []
        for i, item in enumerate(ledger):
            value = item.get(series_name, {}).get("metrics", {}).get("sharpe")
            if value is not None:
                pts.append(point(i, float(value)))
        parts.append(f'<polyline points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}" fill="none" stroke="{color}" stroke-width="2.4"/>')
        for i, item in enumerate(ledger):
            value = item.get(series_name, {}).get("metrics", {}).get("sharpe")
            if value is None:
                continue
            x, y = point(i, float(value))
            r = 5 if item.get("retained") and series_name == "valid" else 3
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="#fff" stroke="{color}" stroke-width="2"/>')

    for i, item in enumerate(ledger):
        x, _ = point(i, 0)
        parts.append(f'<text x="{x:.1f}" y="{height-36}" text-anchor="middle" font-size="11" font-family="Arial" fill="#333">{html.escape(item["version"])}</text>')
    parts.append(f'<text x="{width-180}" y="38" font-size="13" font-family="Arial" fill="#24a7d8">valid Sharpe</text>')
    parts.append(f'<text x="{width-90}" y="38" font-size="13" font-family="Arial" fill="#ef6461">test Sharpe</text>')
    parts.append("</svg>")
    path.write_text("\n".join(parts), encoding="utf-8")


def main() -> None:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(base / "skill_config.yaml"))
    args = parser.parse_args()
    result = run_evolution(args.config)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
