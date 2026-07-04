from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from replication_core import (
    PROJECT_ROOT,
    backtest_split,
    compare_to_reference,
    daily_basic_summary,
    financial_summary,
    load_daily_basic,
    load_feature_cache,
    load_financial,
    load_market,
    load_security_meta,
    load_yaml,
    market_summary,
    read_json,
    render_figures,
    resolve_path,
    write_csv,
    write_json,
    write_jsonl,
)


def result_dir_for(cfg: dict) -> Path:
    root = resolve_path(cfg["skill"]["result_root"])
    return root / cfg["skill"]["name"] / cfg["skill"]["version"]


def run_backtest(config_path: str | Path) -> dict:
    cfg = load_yaml(config_path)
    reference = read_json(cfg["data"]["reference_claims"])
    market = load_market(cfg["data"]["market_snapshot"])
    financial = load_financial(cfg["data"]["financial_snapshot"])
    daily_basic = load_daily_basic(cfg["data"].get("daily_basic_snapshot"))
    security_meta = load_security_meta(cfg["data"].get("stock_basic_snapshot"))
    feature_cache = load_feature_cache(cfg["data"].get("feature_cache"))
    result_dir = result_dir_for(cfg)
    result_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(resolve_path(config_path), result_dir / "skill_config.yaml")
    shutil.copy2(resolve_path(cfg["data"]["reference_claims"]), result_dir / "reference_claims.json")

    split_results: dict[str, dict] = {}
    metrics_rows: list[dict] = []
    for split_name, split_cfg in cfg["sample_splits"].items():
        result = backtest_split(split_name, split_cfg, market, financial, daily_basic, security_meta, cfg, feature_cache)
        split_results[split_name] = result
        if result.get("status") == "ok":
            write_csv(
                result_dir / f"equity_curve_{split_name}.csv",
                result["equity_curve"],
                ["date", "equity", "return"],
            )
            write_jsonl(result_dir / f"positions_{split_name}.jsonl", result["positions"])
            metrics_rows.append(
                {
                    "split": split_name,
                    "coverage": result["coverage"],
                    "effective_start": result["effective_start"],
                    "effective_end": result["effective_end"],
                    **result["metrics"],
                }
            )
        else:
            metrics_rows.append({"split": split_name, "status": result.get("status")})

    metrics = {
        "skill_name": cfg["skill"]["name"],
        "version": cfg["skill"]["version"],
        "splits": {
            name: {
                key: value
                for key, value in result.items()
                if key not in {"equity_curve", "positions"}
            }
            for name, result in split_results.items()
        },
    }
    write_json(result_dir / "metrics.json", metrics)
    if metrics_rows:
        fieldnames = sorted({key for row in metrics_rows for key in row})
        write_csv(result_dir / "metrics_table.csv", metrics_rows, fieldnames)

    figure_status = render_figures(result_dir, split_results)
    if "all_a_pilot" in cfg["skill"]["name"]:
        pool_gap = "当前使用中证500+200只非中证500分层样本作为全A代理池，尚未使用完整历史全A可交易股票池。"
    else:
        pool_gap = "当前使用中证500现成成员近似华泰全A基础池，尚未使用历史全A可交易股票池。"
    validation = {
        "replication_status": "partial_clean_room_replication",
        "local_smoke_status": "completed" if any(r.get("status") == "ok" for r in split_results.values()) else "failed",
        "data_inventory": {
            "market": market_summary(market),
            "financial": financial_summary(financial),
            "daily_basic": daily_basic_summary(daily_basic),
            "stock_basic": {"symbol_count": len(security_meta)},
            "feature_cache": {
                "configured": bool(cfg["data"].get("feature_cache")),
                "loaded": feature_cache is not None,
                "date_count": len(feature_cache.features_by_date) if feature_cache else 0,
            },
        },
        "known_gaps": [
            pool_gap,
            "行业分组来自Tushare当前stock_basic元数据，尚未做历史行业变更回溯。",
            "ROIC、收入规模和利润增长稳定性已进入近似实现，但仍需与华泰精确定义逐项校验。",
            "股息防御已使用Tushare daily_basic两年均值近似；仍需与华泰两年平均股息收益和股利价格比精确定义做一致性校验。",
            "已加入上市时长过滤；费用、停牌、涨跌停、ST、行业豁免和成交口径仍需按原报告或代码补齐。",
            "当前36个候选为clean-room近似路径；尚未取得华泰内部候选生成逻辑和每轮变更原始文本。",
        ],
        "split_results": metrics["splits"],
        "comparison_to_reported_initial_version": compare_to_reference(metrics, reference, cfg),
        "figure_status": figure_status,
    }
    write_json(result_dir / "validation_report.json", validation)
    return {"result_dir": str(result_dir), "validation": validation}


def main() -> None:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(base / "skill_config.yaml"))
    args = parser.parse_args()
    result = run_backtest(args.config)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
