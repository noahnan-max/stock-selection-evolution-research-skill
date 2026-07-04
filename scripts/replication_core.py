from __future__ import annotations

import csv
import html
import json
import math
from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class SymbolSeries:
    dates: list[int]
    closes: list[float]
    amounts: list[float]
    close_by_date: dict[int, float]


@dataclass
class DailyBasicSeries:
    dates: list[int]
    rows: list[dict[str, Any]]


@dataclass
class SecurityMeta:
    symbol: str
    name: str | None
    industry: str | None
    market: str | None
    list_date: str | None


@dataclass
class FeatureCache:
    signature: dict[str, Any]
    features_by_date: dict[int, dict[str, dict[str, Any]]]


_TRAILING_ADV_CACHE: dict[tuple[int, int, int], float | None] = {}
_TRAILING_VOL_CACHE: dict[tuple[int, int, int, int], float | None] = {}
_TRAILING_DOWNSIDE_VOL_CACHE: dict[tuple[int, int, int, int], float | None] = {}
_DAILY_BASIC_MEAN_CACHE: dict[tuple[int, int, str, int, int], float | None] = {}


def load_yaml(path: str | Path) -> dict[str, Any]:
    import yaml

    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def resolve_path(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else PROJECT_ROOT / p


def parse_date(value: Any) -> int:
    text = str(value)
    if "-" in text:
        return int(text[:10].replace("-", ""))
    if "T" in text:
        return int(text[:10].replace("-", ""))
    return int(text[:8])


def date_iso(value: int) -> str:
    text = str(value)
    return f"{text[:4]}-{text[4:6]}-{text[6:8]}"


def read_json(path: str | Path) -> dict[str, Any]:
    with open(resolve_path(path), "r", encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with open(resolve_path(path), "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_json(path: str | Path, payload: dict[str, Any]) -> None:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_csv(path: str | Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_jsonl(path: str | Path, rows: list[dict[str, Any]]) -> None:
    target = resolve_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False))
            f.write("\n")


def load_market(path: str | Path) -> dict[str, SymbolSeries]:
    grouped: dict[str, list[tuple[int, float, float]]] = {}
    for row in read_jsonl(path):
        close = row.get("close")
        symbol = row.get("symbol")
        if symbol is None or close is None:
            continue
        date = parse_date(row["trade_date"])
        amount = row.get("amount")
        grouped.setdefault(str(symbol), []).append((date, float(close), float(amount or 0.0)))

    out: dict[str, SymbolSeries] = {}
    for symbol, values in grouped.items():
        values.sort(key=lambda x: x[0])
        dates = [v[0] for v in values]
        closes = [v[1] for v in values]
        amounts = [v[2] for v in values]
        out[symbol] = SymbolSeries(
            dates=dates,
            closes=closes,
            amounts=amounts,
            close_by_date={d: c for d, c, _ in values},
        )
    return out


def load_financial(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in read_jsonl(path):
        symbol = row.get("symbol")
        ann_date = row.get("ann_date")
        if symbol is None or ann_date is None:
            continue
        item = dict(row)
        item["_ann_date_int"] = parse_date(ann_date)
        grouped.setdefault(str(symbol), []).append(item)
    for rows in grouped.values():
        rows.sort(key=lambda r: (r["_ann_date_int"], parse_date(r.get("end_date", r["_ann_date_int"]))))
    return grouped


def load_daily_basic(path: str | Path | None) -> dict[str, DailyBasicSeries]:
    if not path:
        return {}
    resolved = resolve_path(path)
    if not resolved.exists():
        return {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in read_jsonl(resolved):
        symbol = row.get("symbol")
        trade_date = row.get("trade_date")
        if symbol is None or trade_date is None:
            continue
        item = dict(row)
        item["_trade_date_int"] = parse_date(trade_date)
        grouped.setdefault(str(symbol), []).append(item)
    out: dict[str, DailyBasicSeries] = {}
    for symbol, rows in grouped.items():
        rows.sort(key=lambda r: r["_trade_date_int"])
        out[symbol] = DailyBasicSeries(dates=[r["_trade_date_int"] for r in rows], rows=rows)
    return out


def load_security_meta(path: str | Path | None) -> dict[str, SecurityMeta]:
    if not path:
        return {}
    resolved = resolve_path(path)
    if not resolved.exists():
        return {}
    out: dict[str, SecurityMeta] = {}
    for row in read_jsonl(resolved):
        symbol = str(row.get("symbol") or "")
        if not symbol:
            continue
        out[symbol] = SecurityMeta(
            symbol=symbol,
            name=row.get("name"),
            industry=row.get("industry") or "unknown",
            market=row.get("market"),
            list_date=row.get("list_date"),
        )
    return out


def feature_cache_signature(cfg: dict[str, Any]) -> dict[str, Any]:
    strategy = cfg["strategy"]
    data = cfg.get("data", {})
    return {
        "market_snapshot": data.get("market_snapshot"),
        "financial_snapshot": data.get("financial_snapshot"),
        "daily_basic_snapshot": data.get("daily_basic_snapshot"),
        "stock_basic_snapshot": data.get("stock_basic_snapshot"),
        "min_history_days": int(strategy.get("min_history_days", 0)),
        "min_listed_days": int(strategy.get("min_listed_days", 0)),
        "vol_lookback_days": int(strategy.get("vol_lookback_days", 0)),
        "adv_lookback_days": int(strategy.get("adv_lookback_days", 0)),
        "dividend_lookback_days": int(strategy.get("dividend_lookback_days", 0)),
        "dividend_min_observations": int(strategy.get("dividend_min_observations", 0)),
    }


def load_feature_cache(path: str | Path | None) -> FeatureCache | None:
    if not path:
        return None
    resolved = resolve_path(path)
    if not resolved.exists():
        return None
    meta_path = resolved.with_suffix(".meta.json")
    if not meta_path.exists():
        return None
    metadata = read_json(meta_path)
    features_by_date: dict[int, dict[str, dict[str, Any]]] = {}
    with resolved.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            as_of = parse_date(row.pop("as_of"))
            symbol = str(row.pop("symbol"))
            features_by_date.setdefault(as_of, {})[symbol] = row
    return FeatureCache(signature=metadata.get("signature", {}), features_by_date=features_by_date)


def cache_matches_config(cache: FeatureCache | None, cfg: dict[str, Any]) -> bool:
    return cache is not None and cache.signature == feature_cache_signature(cfg)


def market_summary(market: dict[str, SymbolSeries]) -> dict[str, Any]:
    all_dates = sorted({d for series in market.values() for d in series.dates})
    row_count = sum(len(series.dates) for series in market.values())
    return {
        "row_count": row_count,
        "symbol_count": len(market),
        "date_start": date_iso(all_dates[0]) if all_dates else None,
        "date_end": date_iso(all_dates[-1]) if all_dates else None,
    }


def financial_summary(financial: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    dates = sorted(row["_ann_date_int"] for rows in financial.values() for row in rows)
    row_count = sum(len(rows) for rows in financial.values())
    return {
        "row_count": row_count,
        "symbol_count": len(financial),
        "ann_date_start": date_iso(dates[0]) if dates else None,
        "ann_date_end": date_iso(dates[-1]) if dates else None,
    }


def daily_basic_summary(daily_basic: dict[str, DailyBasicSeries]) -> dict[str, Any]:
    dates = sorted(d for series in daily_basic.values() for d in series.dates)
    row_count = sum(len(series.dates) for series in daily_basic.values())
    return {
        "row_count": row_count,
        "symbol_count": len(daily_basic),
        "date_start": date_iso(dates[0]) if dates else None,
        "date_end": date_iso(dates[-1]) if dates else None,
    }


def latest_financial(rows: list[dict[str, Any]], as_of: int) -> dict[str, Any] | None:
    selected = None
    for row in rows:
        if row["_ann_date_int"] <= as_of:
            selected = row
        else:
            break
    return selected


def latest_daily_basic(series: DailyBasicSeries | None, as_of: int) -> dict[str, Any] | None:
    if series is None:
        return None
    idx = bisect_right(series.dates, as_of) - 1
    if idx < 0:
        return None
    return series.rows[idx]


def trailing_daily_basic_mean(
    series: DailyBasicSeries | None,
    as_of: int,
    key: str,
    lookback: int,
    min_observations: int,
) -> float | None:
    if series is None:
        return None
    cache_key = (id(series), as_of, key, lookback, min_observations)
    if cache_key in _DAILY_BASIC_MEAN_CACHE:
        return _DAILY_BASIC_MEAN_CACHE[cache_key]
    end = bisect_right(series.dates, as_of)
    if end <= 0:
        return None
    start = max(0, end - lookback)
    values = [_num(row.get(key)) for row in series.rows[start:end]]
    clean = [value for value in values if value is not None]
    if len(clean) < min_observations:
        _DAILY_BASIC_MEAN_CACHE[cache_key] = None
        return None
    result = _mean(clean)
    _DAILY_BASIC_MEAN_CACHE[cache_key] = result
    return result


def trailing_financial_values(rows: list[dict[str, Any]], as_of: int, key: str, count: int) -> list[float]:
    values: list[float] = []
    for row in reversed(rows):
        if row["_ann_date_int"] > as_of:
            continue
        value = _num(row.get(key))
        if value is not None:
            values.append(value)
        if len(values) >= count:
            break
    return values


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def trailing_values(series: SymbolSeries, as_of: int, lookback: int) -> tuple[list[int], list[float], list[float]]:
    end = bisect_right(series.dates, as_of)
    start = max(0, end - lookback)
    return series.dates[start:end], series.closes[start:end], series.amounts[start:end]


def trailing_volatility(series: SymbolSeries, as_of: int, lookback: int, min_days: int) -> float | None:
    cache_key = (id(series), as_of, lookback, min_days)
    if cache_key in _TRAILING_VOL_CACHE:
        return _TRAILING_VOL_CACHE[cache_key]
    _, closes, _ = trailing_values(series, as_of, lookback + 1)
    if len(closes) < min_days:
        _TRAILING_VOL_CACHE[cache_key] = None
        return None
    returns = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes)) if closes[i - 1]]
    if len(returns) < 2:
        _TRAILING_VOL_CACHE[cache_key] = None
        return None
    mean = sum(returns) / len(returns)
    var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
    result = math.sqrt(var) * math.sqrt(252)
    _TRAILING_VOL_CACHE[cache_key] = result
    return result


def trailing_downside_volatility(series: SymbolSeries, as_of: int, lookback: int, min_days: int) -> float | None:
    cache_key = (id(series), as_of, lookback, min_days)
    if cache_key in _TRAILING_DOWNSIDE_VOL_CACHE:
        return _TRAILING_DOWNSIDE_VOL_CACHE[cache_key]
    _, closes, _ = trailing_values(series, as_of, lookback + 1)
    if len(closes) < min_days:
        _TRAILING_DOWNSIDE_VOL_CACHE[cache_key] = None
        return None
    returns = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes)) if closes[i - 1]]
    downside = [min(0.0, r) for r in returns]
    if len(downside) < 2:
        _TRAILING_DOWNSIDE_VOL_CACHE[cache_key] = None
        return None
    mean = sum(downside) / len(downside)
    var = sum((r - mean) ** 2 for r in downside) / (len(downside) - 1)
    result = math.sqrt(var) * math.sqrt(252)
    _TRAILING_DOWNSIDE_VOL_CACHE[cache_key] = result
    return result


def trailing_adv(series: SymbolSeries, as_of: int, lookback: int) -> float | None:
    cache_key = (id(series), as_of, lookback)
    if cache_key in _TRAILING_ADV_CACHE:
        return _TRAILING_ADV_CACHE[cache_key]
    _, _, amounts = trailing_values(series, as_of, lookback)
    result = _mean(amounts)
    _TRAILING_ADV_CACHE[cache_key] = result
    return result


def days_between(start: int, end: int) -> int | None:
    try:
        start_dt = datetime.strptime(date_iso(start), "%Y-%m-%d")
        end_dt = datetime.strptime(date_iso(end), "%Y-%m-%d")
    except ValueError:
        return None
    return (end_dt - start_dt).days


def zscores(items: list[tuple[str, float]]) -> dict[str, float]:
    if not items:
        return {}
    values = [v for _, v in items]
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    sd = math.sqrt(var)
    if sd == 0:
        return {k: 0.0 for k, _ in items}
    return {k: (v - mean) / sd for k, v in items}


def score_universe(
    market: dict[str, SymbolSeries],
    financial: dict[str, list[dict[str, Any]]],
    daily_basic: dict[str, DailyBasicSeries],
    security_meta: dict[str, SecurityMeta],
    as_of: int,
    cfg: dict[str, Any],
    feature_cache: FeatureCache | None = None,
) -> list[dict[str, Any]]:
    if cache_matches_config(feature_cache, cfg) and feature_cache is not None:
        cached = feature_cache.features_by_date.get(as_of)
        if cached is not None:
            return rank_feature_map({symbol: dict(values) for symbol, values in cached.items()}, cfg)
    return rank_feature_map(build_feature_map(market, financial, daily_basic, security_meta, as_of, cfg), cfg)


def build_feature_map(
    market: dict[str, SymbolSeries],
    financial: dict[str, list[dict[str, Any]]],
    daily_basic: dict[str, DailyBasicSeries],
    security_meta: dict[str, SecurityMeta],
    as_of: int,
    cfg: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    strategy = cfg["strategy"]
    features: dict[str, dict[str, Any]] = {}

    for symbol, series in market.items():
        if bisect_right(series.dates, as_of) < strategy["min_history_days"]:
            continue
        adv = trailing_adv(series, as_of, strategy["adv_lookback_days"])
        if adv is None:
            continue
        latest = latest_financial(financial.get(symbol, []), as_of)
        if latest is None:
            continue
        fin_rows = financial.get(symbol, [])
        basic = latest_daily_basic(daily_basic.get(symbol), as_of)
        row: dict[str, Any] = {}
        row["adv_20d"] = adv
        meta = security_meta.get(symbol)
        min_listed_days = int(strategy.get("min_listed_days", 0))
        if min_listed_days > 0 and meta and meta.list_date:
            listed_for = days_between(parse_date(meta.list_date), as_of)
            if listed_for is not None and listed_for < min_listed_days:
                continue
        industry = meta.industry if meta and meta.industry else "unknown"
        for key in ("roe_dt", "roe", "roe_yearly", "grossprofit_margin", "netprofit_yoy", "debt_to_assets", "ocf_to_profit", "roic", "or_yoy", "q_sales_yoy", "q_profit_yoy"):
            value = _num(latest.get(key))
            if value is not None:
                row[key] = value
        row["industry"] = industry  # type: ignore[assignment]
        if "or_yoy" in row:
            row["revenue_scale"] = row["or_yoy"]
        elif "q_sales_yoy" in row:
            row["revenue_scale"] = row["q_sales_yoy"]
        growth_values = trailing_financial_values(fin_rows, as_of, "netprofit_yoy", 8)
        if len(growth_values) >= 3:
            row["profit_growth_stability"] = -stdev(growth_values)
        if basic is not None:
            pe_ttm = _num(basic.get("pe_ttm"))
            pb = _num(basic.get("pb"))
            if pe_ttm is not None and pe_ttm > 0:
                row["pe_ttm"] = pe_ttm
                row["earnings_yield"] = 1.0 / pe_ttm
            if pb is not None and pb > 0:
                row["pb"] = pb
            for key in ("total_mv", "circ_mv", "dv_ratio", "dv_ttm"):
                value = _num(basic.get(key))
                if value is not None:
                    row[key] = value
            dividend = row.get("dv_ttm", row.get("dv_ratio"))
            if dividend is not None:
                row["dividend_yield"] = dividend
            dividend_lookback = int(strategy.get("dividend_lookback_days", 504))
            dividend_min_obs = int(strategy.get("dividend_min_observations", 60))
            dv_ttm_2y = trailing_daily_basic_mean(daily_basic.get(symbol), as_of, "dv_ttm", dividend_lookback, dividend_min_obs)
            if dv_ttm_2y is not None:
                row["dividend_yield_2y_avg"] = dv_ttm_2y
            dv_ratio_2y = trailing_daily_basic_mean(daily_basic.get(symbol), as_of, "dv_ratio", dividend_lookback, dividend_min_obs)
            if dv_ratio_2y is not None:
                row["dividend_price_ratio_2y_avg"] = dv_ratio_2y
        vol = trailing_volatility(
            series,
            as_of,
            strategy["vol_lookback_days"],
            strategy["min_history_days"],
        )
        if vol is not None:
            row["volatility"] = vol
        down_vol = trailing_downside_volatility(
            series,
            as_of,
            strategy["vol_lookback_days"],
            strategy["min_history_days"],
        )
        if down_vol is not None:
            row["downside_volatility"] = down_vol
        if row:
            features[symbol] = row

    return features


def rank_feature_map(features: dict[str, dict[str, Any]], cfg: dict[str, Any]) -> list[dict[str, Any]]:
    strategy = cfg["strategy"]
    factor_groups = strategy["factor_groups"]
    features = apply_base_pool_filters(features, strategy)

    composite = {symbol: 0.0 for symbol in features}
    completeness = {symbol: 0 for symbol in features}
    for group_name, group in factor_groups.items():
        weight = float(group.get("weight", 0.0))
        if weight == 0:
            continue
        group_sum = {symbol: 0.0 for symbol in features}
        group_count = {symbol: 0 for symbol in features}
        for factor in group["factors"]:
            name = factor["name"]
            direction = int(factor.get("direction", 1))
            items = []
            for symbol, vals in features.items():
                value = vals.get(name)
                if isinstance(value, (int, float)) and value is not None:
                    items.append((symbol, value * direction))
            scores = grouped_zscores(items, features) if strategy.get("industry_grouping") else zscores(items)
            for symbol, z in scores.items():
                group_sum[symbol] += z
                group_count[symbol] += 1
                completeness[symbol] += 1
        for symbol in features:
            if group_count[symbol] > 0:
                composite[symbol] += weight * group_sum[symbol] / group_count[symbol]

    ranked = []
    for symbol, score in composite.items():
        if completeness[symbol] == 0:
            continue
        item = {
            "symbol": symbol,
            "score": round(score, 8),
            "factor_count": completeness[symbol],
        }
        item.update({k: (round(v, 8) if isinstance(v, (int, float)) else v) for k, v in features[symbol].items()})
        ranked.append(item)
    ranked.sort(key=lambda r: r["score"], reverse=True)
    return ranked


def apply_base_pool_filters(features: dict[str, dict[str, float]], strategy: dict[str, Any]) -> dict[str, dict[str, float]]:
    if not features:
        return {}

    adv_floor = quantile([v["adv_20d"] for v in features.values() if "adv_20d" in v], float(strategy.get("adv_quantile_floor", 0.0)))
    mv_values = [v.get("circ_mv", v.get("total_mv")) for v in features.values()]
    mv_floor = quantile([v for v in mv_values if v is not None], float(strategy.get("market_cap_quantile_floor", 0.0)))
    if adv_floor is None:
        adv_floor = float(strategy.get("min_adv_20d", 0.0))

    filtered: dict[str, dict[str, float]] = {}
    for symbol, vals in features.items():
        if vals.get("adv_20d", 0.0) < max(adv_floor, float(strategy.get("min_adv_20d", 0.0))):
            continue
        market_cap = vals.get("circ_mv", vals.get("total_mv"))
        if mv_floor is not None and (market_cap is None or market_cap < mv_floor):
            continue
        if vals.get("roe_dt", vals.get("roe", -1e9)) <= float(strategy.get("min_roe", 0.0)):
            continue
        pe = vals.get("pe_ttm")
        if pe is None or pe <= 0 or pe > float(strategy.get("max_pe_ttm", 1e9)):
            continue
        if vals.get("pb") is None:
            continue
        filtered[symbol] = vals

    if not filtered:
        return {}

    residuals = value_residuals_by_group(filtered) if strategy.get("industry_grouping") else value_residuals(filtered)
    keep_q = float(strategy.get("value_residual_keep_quantile", 0.0))
    floor = quantile(list(residuals.values()), keep_q)
    if floor is None:
        return filtered
    kept = {symbol: vals for symbol, vals in filtered.items() if residuals.get(symbol, -1e9) >= floor}
    min_needed = int(strategy.get("buffer_n", strategy.get("hold_n", 30)))
    if len(kept) < min_needed:
        fallback_q = float(strategy.get("fallback_value_residual_keep_quantile", keep_q))
        floor = quantile(list(residuals.values()), fallback_q)
        kept = {symbol: vals for symbol, vals in filtered.items() if residuals.get(symbol, -1e9) >= (floor or -1e9)}
    for symbol in kept:
        kept[symbol]["value_residual"] = residuals.get(symbol, 0.0)
    return kept


def value_residuals(features: dict[str, dict[str, float]]) -> dict[str, float]:
    pairs = [
        (symbol, vals["roe_dt"], vals["earnings_yield"])
        for symbol, vals in features.items()
        if "roe_dt" in vals and "earnings_yield" in vals
    ]
    if len(pairs) < 3:
        return {symbol: vals.get("earnings_yield", 0.0) for symbol, vals in features.items()}
    xs = [x for _, x, _ in pairs]
    ys = [y for _, _, y in pairs]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denom = sum((x - x_mean) ** 2 for x in xs)
    beta = 0.0 if denom == 0 else sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denom
    alpha = y_mean - beta * x_mean
    return {symbol: y - (alpha + beta * x) for symbol, x, y in pairs}


def value_residuals_by_group(features: dict[str, dict[str, float]]) -> dict[str, float]:
    grouped: dict[str, dict[str, dict[str, float]]] = {}
    for symbol, vals in features.items():
        grouped.setdefault(str(vals.get("industry") or "unknown"), {})[symbol] = vals
    out: dict[str, float] = {}
    pooled = value_residuals(features)
    for group_features in grouped.values():
        if len(group_features) >= 8:
            out.update(value_residuals(group_features))
        else:
            for symbol in group_features:
                out[symbol] = pooled.get(symbol, 0.0)
    return out


def grouped_zscores(items: list[tuple[str, float]], features: dict[str, dict[str, Any]]) -> dict[str, float]:
    grouped: dict[str, list[tuple[str, float]]] = {}
    for symbol, value in items:
        industry = str(features.get(symbol, {}).get("industry") or "unknown")
        grouped.setdefault(industry, []).append((symbol, value))
    pooled = zscores(items)
    out: dict[str, float] = {}
    for group_items in grouped.values():
        if len(group_items) >= 5:
            out.update(zscores(group_items))
        else:
            for symbol, _ in group_items:
                out[symbol] = pooled.get(symbol, 0.0)
    return out


def stdev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def quantile(values: list[float], q: float) -> float | None:
    clean = sorted(v for v in values if math.isfinite(v))
    if not clean:
        return None
    q = min(1.0, max(0.0, q))
    idx = int(round((len(clean) - 1) * q))
    return clean[idx]


def trading_dates(market: dict[str, SymbolSeries]) -> list[int]:
    return sorted({d for series in market.values() for d in series.dates})


def rebalance_schedule(dates: list[int], step: int) -> list[int]:
    if not dates:
        return []
    return dates[:: max(1, step)]


def daily_portfolio_return(weights: dict[str, float], market: dict[str, SymbolSeries], d0: int, d1: int) -> float | None:
    total = 0.0
    used_weight = 0.0
    for symbol, weight in weights.items():
        series = market.get(symbol)
        if series is None:
            continue
        c0 = series.close_by_date.get(d0)
        c1 = series.close_by_date.get(d1)
        if c0 is None or c1 is None or c0 == 0:
            continue
        total += weight * (c1 / c0 - 1.0)
        used_weight += weight
    if used_weight == 0:
        return None
    return total / used_weight


def one_way_turnover(prev: dict[str, float], new: dict[str, float]) -> float:
    keys = set(prev) | set(new)
    return 0.5 * sum(abs(new.get(k, 0.0) - prev.get(k, 0.0)) for k in keys)


def backtest_split(
    split_name: str,
    split_cfg: dict[str, Any],
    market: dict[str, SymbolSeries],
    financial: dict[str, list[dict[str, Any]]],
    daily_basic: dict[str, DailyBasicSeries],
    security_meta: dict[str, SecurityMeta],
    cfg: dict[str, Any],
    feature_cache: FeatureCache | None = None,
) -> dict[str, Any]:
    all_dates = trading_dates(market)
    if not all_dates:
        return {"split": split_name, "status": "no_market_data"}

    requested_start = parse_date(split_cfg["start"])
    requested_end = parse_date(split_cfg["end"])
    effective_start = max(requested_start, all_dates[0])
    effective_end = min(requested_end, all_dates[-1])
    dates = [d for d in all_dates if effective_start <= d <= effective_end]

    if len(dates) < 2:
        return {
            "split": split_name,
            "status": "missing_window",
            "requested_start": date_iso(requested_start),
            "requested_end": date_iso(requested_end),
            "available_start": date_iso(all_dates[0]),
            "available_end": date_iso(all_dates[-1]),
        }

    strategy = cfg["strategy"]
    hold_n = int(strategy["hold_n"])
    buffer_n = int(strategy.get("buffer_n", hold_n))
    rebalance_dates = set(rebalance_schedule(dates, int(strategy["rebalance_days"])))
    weights: dict[str, float] = {}
    equity = 1.0
    daily_rows: list[dict[str, Any]] = []
    position_rows: list[dict[str, Any]] = []
    returns: list[float] = []
    turnovers: list[float] = []

    for idx, d0 in enumerate(dates[:-1]):
        cost = 0.0
        if idx == 0 or d0 in rebalance_dates:
            ranked = score_universe(market, financial, daily_basic, security_meta, d0, cfg, feature_cache)
            selected = select_with_buffer(ranked, list(weights), hold_n, buffer_n)
            if not selected:
                if not weights:
                    continue
                selected = list(weights)
            new_weights = build_portfolio_weights(selected, ranked, market, d0, cfg)
            turnover = one_way_turnover(weights, new_weights) if weights else 1.0
            cost = turnover * float(strategy["cost_bps_per_side"]) / 10000.0
            turnovers.append(turnover)
            weights = new_weights
            position_rows.append(
                {
                    "split": split_name,
                    "as_of": date_iso(d0),
                    "turnover": round(turnover, 6),
                    "n_universe_scored": len(ranked),
                    "n_holdings": len(selected),
                    "holdings": selected,
                    "weights": {k: round(v, 8) for k, v in new_weights.items()},
                    "top_scores": ranked[: min(10, len(ranked))],
                }
            )

        d1 = dates[idx + 1]
        ret = daily_portfolio_return(weights, market, d0, d1)
        if ret is None:
            ret = 0.0
        ret -= cost
        if not daily_rows:
            daily_rows.append({"date": date_iso(d0), "equity": equity, "return": 0.0})
        returns.append(ret)
        equity *= 1.0 + ret
        daily_rows.append({"date": date_iso(d1), "equity": round(equity, 10), "return": round(ret, 10)})

    if not daily_rows:
        return {
            "split": split_name,
            "status": "no_selected_symbols",
            "effective_start": date_iso(effective_start),
            "effective_end": date_iso(effective_end),
        }

    metrics = compute_metrics(returns, daily_rows, turnovers, int(cfg["evaluation"]["annualization_days"]))
    coverage = "full" if effective_start == requested_start and effective_end == requested_end else "partial"
    return {
        "split": split_name,
        "status": "ok",
        "coverage": coverage,
        "requested_start": date_iso(requested_start),
        "requested_end": date_iso(requested_end),
        "effective_start": date_iso(effective_start),
        "effective_end": date_iso(effective_end),
        "first_trade_date": daily_rows[0]["date"],
        "permission": split_cfg.get("permission"),
        "metrics": metrics,
        "equity_curve": daily_rows,
        "positions": position_rows,
    }


def select_with_buffer(ranked: list[dict[str, Any]], previous_symbols: list[str], hold_n: int, buffer_n: int) -> list[str]:
    if not ranked:
        return []
    top = [row["symbol"] for row in ranked[:hold_n]]
    buffer_set = {row["symbol"] for row in ranked[: max(buffer_n, hold_n)]}
    selected = [symbol for symbol in previous_symbols if symbol in buffer_set]
    for symbol in top:
        if symbol not in selected:
            selected.append(symbol)
        if len(selected) >= hold_n:
            break
    if len(selected) < hold_n:
        for row in ranked:
            symbol = row["symbol"]
            if symbol not in selected:
                selected.append(symbol)
            if len(selected) >= hold_n:
                break
    return selected[:hold_n]


def build_portfolio_weights(
    selected: list[str],
    ranked: list[dict[str, Any]],
    market: dict[str, SymbolSeries],
    as_of: int,
    cfg: dict[str, Any],
) -> dict[str, float]:
    if not selected:
        return {}
    strategy = cfg["strategy"]
    max_weight = float(strategy.get("max_weight_per_stock", 1.0))
    by_symbol = {row["symbol"]: row for row in ranked}
    raw: dict[str, float] = {}
    for symbol in selected:
        value = by_symbol.get(symbol, {}).get("downside_volatility")
        if value is None:
            value = trailing_downside_volatility(
                market[symbol],
                as_of,
                int(strategy["vol_lookback_days"]),
                int(strategy["min_history_days"]),
            )
        raw[symbol] = 1.0 / max(float(value or 0.2), 0.03)
    return cap_and_normalize(raw, max_weight)


def cap_and_normalize(raw: dict[str, float], cap: float) -> dict[str, float]:
    remaining = set(raw)
    weights = {k: 0.0 for k in raw}
    remaining_weight = 1.0
    while remaining:
        denom = sum(raw[k] for k in remaining)
        if denom <= 0:
            equal = remaining_weight / len(remaining)
            for k in remaining:
                weights[k] = min(cap, equal)
            break
        capped = []
        for k in list(remaining):
            proposed = remaining_weight * raw[k] / denom
            if proposed > cap:
                weights[k] = cap
                capped.append(k)
        if not capped:
            for k in remaining:
                weights[k] = remaining_weight * raw[k] / denom
            break
        for k in capped:
            remaining.remove(k)
            remaining_weight -= weights[k]
    total = sum(weights.values())
    if total <= 0:
        equal = 1.0 / len(weights)
        return {k: equal for k in weights}
    return {k: v / total for k, v in weights.items()}


def compute_metrics(
    returns: list[float],
    equity_curve: list[dict[str, Any]],
    turnovers: list[float],
    annualization_days: int,
) -> dict[str, Any]:
    n = len(returns)
    if n < 2:
        return {"n_days": n}
    mean = sum(returns) / n
    var = sum((r - mean) ** 2 for r in returns) / (n - 1)
    sd = math.sqrt(var)
    annual_return = (equity_curve[-1]["equity"] ** (annualization_days / n) - 1.0) if equity_curve[-1]["equity"] > 0 else -1.0
    annual_volatility = sd * math.sqrt(annualization_days)
    sharpe = 0.0 if sd == 0 else mean / sd * math.sqrt(annualization_days)
    max_drawdown = abs(max_drawdown_from_curve(equity_curve))
    calmar = None if max_drawdown == 0 else annual_return / max_drawdown
    years = n / annualization_days
    annual_turnover = sum(turnovers) / years if years else None
    return {
        "n_days": n,
        "cumulative_return": round(equity_curve[-1]["equity"] - 1.0, 6),
        "annual_return": round(annual_return, 6),
        "annual_volatility": round(annual_volatility, 6),
        "sharpe": round(sharpe, 6),
        "max_drawdown": round(max_drawdown, 6),
        "calmar": round(calmar, 6) if calmar is not None else None,
        "annual_turnover": round(annual_turnover, 6) if annual_turnover is not None else None,
        "monthly_win_rate": win_rate_by_period(equity_curve, "month"),
        "quarterly_win_rate": win_rate_by_period(equity_curve, "quarter"),
        "semiannual_win_rate": win_rate_by_period(equity_curve, "half"),
        "annual_win_rate": win_rate_by_period(equity_curve, "year"),
        "rebalance_count": len(turnovers),
    }


def max_drawdown_from_curve(equity_curve: list[dict[str, Any]]) -> float:
    peak = float(equity_curve[0]["equity"])
    worst = 0.0
    for row in equity_curve:
        equity = float(row["equity"])
        peak = max(peak, equity)
        if peak:
            worst = min(worst, equity / peak - 1.0)
    return worst


def _period_key(date_text: str, mode: str) -> str:
    dt = datetime.strptime(date_text, "%Y-%m-%d")
    if mode == "month":
        return f"{dt.year}-{dt.month:02d}"
    if mode == "quarter":
        return f"{dt.year}-Q{((dt.month - 1) // 3) + 1}"
    if mode == "half":
        return f"{dt.year}-H{1 if dt.month <= 6 else 2}"
    return str(dt.year)


def win_rate_by_period(equity_curve: list[dict[str, Any]], mode: str) -> float | None:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for row in equity_curve:
        buckets.setdefault(_period_key(row["date"], mode), []).append(row)
    wins = 0
    total = 0
    for rows in buckets.values():
        if len(rows) < 2:
            continue
        start = float(rows[0]["equity"])
        end = float(rows[-1]["equity"])
        if start == 0:
            continue
        total += 1
        if end / start - 1.0 > 0:
            wins += 1
    return round(wins / total, 6) if total else None


def compare_to_reference(results: dict[str, Any], reference: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    target_version = cfg["evaluation"].get("compare_reported_initial_version")
    target = None
    for item in reference.get("reported_test_metrics", []):
        if item.get("version") == target_version:
            target = item
            break
    test = results.get("splits", {}).get("test", {})
    comparison: dict[str, Any] = {
        "target_version": target_version,
        "exact_reproduction_claim": False,
        "reason": "当前长样本已覆盖训练/验证/测试窗口，但股票池、行业分组、部分因子和交易约束仍未与华泰原报告完全一致。",
    }
    if target and test.get("status") == "ok":
        actual = test["metrics"]
        comparison["initial_version_metric_delta"] = {
            "annual_return": round(actual["annual_return"] - target["annual_return"], 6),
            "annual_volatility": round(actual["annual_volatility"] - target["annual_volatility"], 6),
            "sharpe": round(actual["sharpe"] - target["sharpe"], 6),
            "max_drawdown": round(actual["max_drawdown"] - target["max_drawdown"], 6),
            "annual_turnover": round(actual["annual_turnover"] - target["annual_turnover"], 6)
            if actual.get("annual_turnover") is not None
            else None,
        }
    return comparison


def render_figures(result_dir: Path, split_results: dict[str, Any]) -> dict[str, Any]:
    try:
        import matplotlib.pyplot as plt
    except Exception as exc:  # pragma: no cover - optional reporting dependency
        return render_svg_figures(result_dir, split_results, f"matplotlib unavailable: {exc}")

    fig_dir = result_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    names = []
    sharpes = []
    for split_name, result in split_results.items():
        if result.get("status") == "ok":
            names.append(split_name)
            sharpes.append(result["metrics"]["sharpe"])
    if names:
        plt.figure(figsize=(7, 4))
        plt.bar(names, sharpes, color=["#245f9f", "#24a7d8", "#ef6461"][: len(names)])
        plt.axhline(0, color="#888888", linewidth=0.8)
        plt.title("Sharpe by split")
        plt.tight_layout()
        path = fig_dir / "sharpe_by_split.png"
        plt.savefig(path, dpi=180)
        plt.close()
        created.append(str(path))

    test = split_results.get("test")
    if test and test.get("status") == "ok":
        rows = test["equity_curve"]
        plt.figure(figsize=(8, 4))
        plt.plot([r["date"] for r in rows], [r["equity"] for r in rows], color="#245f9f", linewidth=1.4)
        step = max(1, len(rows) // 8)
        plt.xticks(range(0, len(rows), step), [rows[i]["date"] for i in range(0, len(rows), step)], rotation=45)
        plt.title("Test equity curve")
        plt.tight_layout()
        path = fig_dir / "test_equity_curve.png"
        plt.savefig(path, dpi=180)
        plt.close()
        created.append(str(path))

    return {"status": "created", "files": created}


def render_svg_figures(result_dir: Path, split_results: dict[str, Any], reason: str) -> dict[str, Any]:
    fig_dir = result_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    names = []
    sharpes = []
    for split_name, result in split_results.items():
        if result.get("status") == "ok":
            names.append(split_name)
            sharpes.append(float(result["metrics"]["sharpe"]))
    if names:
        path = fig_dir / "sharpe_by_split.svg"
        _write_svg(path, _svg_bar_chart("Sharpe by split", names, sharpes))
        created.append(str(path))

    test = split_results.get("test")
    if test and test.get("status") == "ok":
        path = fig_dir / "test_equity_curve.svg"
        _write_svg(path, _svg_line_chart("Test equity curve", test["equity_curve"]))
        created.append(str(path))
        path = fig_dir / "test_metrics_panel.svg"
        _write_svg(path, _svg_metrics_panel("Test metrics", test["metrics"]))
        created.append(str(path))

    return {"status": "created_svg_fallback", "reason": reason, "files": created}


def _write_svg(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _svg_bar_chart(title: str, labels: list[str], values: list[float]) -> str:
    width, height = 760, 420
    left, right, top, bottom = 72, 32, 64, 64
    plot_w = width - left - right
    plot_h = height - top - bottom
    vmin = min(0.0, min(values))
    vmax = max(0.0, max(values))
    if vmax == vmin:
        vmax += 1.0
    zero_y = top + plot_h - (0.0 - vmin) / (vmax - vmin) * plot_h
    bar_w = plot_w / max(1, len(values)) * 0.48
    parts = [_svg_header(width, height), _svg_title(title, width)]
    parts.append(f'<line x1="{left}" y1="{zero_y:.1f}" x2="{width-right}" y2="{zero_y:.1f}" stroke="#777" stroke-width="1"/>')
    for i, (label, value) in enumerate(zip(labels, values)):
        cx = left + plot_w * (i + 0.5) / len(values)
        y = top + plot_h - (value - vmin) / (vmax - vmin) * plot_h
        rect_y = min(y, zero_y)
        rect_h = abs(zero_y - y)
        color = "#245f9f" if value >= 0 else "#ef6461"
        parts.append(f'<rect x="{cx-bar_w/2:.1f}" y="{rect_y:.1f}" width="{bar_w:.1f}" height="{rect_h:.1f}" fill="{color}"/>')
        parts.append(_svg_text(cx, height - 28, label, 14, "#222", anchor="middle"))
        parts.append(_svg_text(cx, rect_y - 8, f"{value:.2f}", 13, "#222", anchor="middle"))
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_line_chart(title: str, rows: list[dict[str, Any]]) -> str:
    width, height = 900, 420
    left, right, top, bottom = 72, 32, 64, 72
    plot_w = width - left - right
    plot_h = height - top - bottom
    sampled = rows[:: max(1, len(rows) // 420)]
    values = [float(r["equity"]) for r in sampled]
    vmin = min(values)
    vmax = max(values)
    pad = (vmax - vmin) * 0.08 or 0.1
    vmin -= pad
    vmax += pad
    points = []
    for i, row in enumerate(sampled):
        x = left + plot_w * i / max(1, len(sampled) - 1)
        y = top + plot_h - (float(row["equity"]) - vmin) / (vmax - vmin) * plot_h
        points.append(f"{x:.1f},{y:.1f}")
    parts = [_svg_header(width, height), _svg_title(title, width)]
    parts.append(f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="#ffffff" stroke="#ccd3da"/>')
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        y = top + plot_h * frac
        value = vmax - (vmax - vmin) * frac
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" stroke="#edf1f5" stroke-width="1"/>')
        parts.append(_svg_text(left - 10, y + 4, f"{value:.2f}", 12, "#667", anchor="end"))
    parts.append(f'<polyline points="{" ".join(points)}" fill="none" stroke="#245f9f" stroke-width="2.4"/>')
    for idx in (0, len(sampled) // 2, len(sampled) - 1):
        row = sampled[idx]
        x = left + plot_w * idx / max(1, len(sampled) - 1)
        parts.append(_svg_text(x, height - 34, str(row["date"]), 12, "#333", anchor="middle"))
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_metrics_panel(title: str, metrics: dict[str, Any]) -> str:
    rows = [
        ("Annual return", _fmt_pct(metrics.get("annual_return"))),
        ("Annual volatility", _fmt_pct(metrics.get("annual_volatility"))),
        ("Sharpe", _fmt_num(metrics.get("sharpe"))),
        ("Max drawdown", _fmt_pct(metrics.get("max_drawdown"))),
        ("Calmar", _fmt_num(metrics.get("calmar"))),
        ("Annual turnover", _fmt_num(metrics.get("annual_turnover"))),
        ("Monthly win", _fmt_pct(metrics.get("monthly_win_rate"))),
        ("Quarterly win", _fmt_pct(metrics.get("quarterly_win_rate"))),
        ("Semiannual win", _fmt_pct(metrics.get("semiannual_win_rate"))),
        ("Annual win", _fmt_pct(metrics.get("annual_win_rate"))),
    ]
    width, height = 900, 360
    parts = [_svg_header(width, height), _svg_title(title, width)]
    x0, y0 = 72, 82
    cell_w, cell_h = 152, 56
    for i, (label, value) in enumerate(rows):
        col = i % 5
        row = i // 5
        x = x0 + col * cell_w
        y = y0 + row * (cell_h + 18)
        color = "#f3f7fb" if row == 0 else "#fff4f4"
        parts.append(f'<rect x="{x}" y="{y}" width="{cell_w-14}" height="{cell_h}" fill="{color}" stroke="#ccd3da"/>')
        parts.append(_svg_text(x + 12, y + 22, label, 12, "#667"))
        parts.append(_svg_text(x + 12, y + 44, value, 17, "#111"))
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_header(width: int, height: int) -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="#fff"/>'


def _svg_title(title: str, width: int) -> str:
    return _svg_text(width / 2, 34, title, 20, "#111", anchor="middle", weight="700")


def _svg_text(x: float, y: float, text: str, size: int, fill: str, anchor: str = "start", weight: str = "400") -> str:
    escaped = html.escape(text)
    return f'<text x="{x:.1f}" y="{y:.1f}" font-family="Arial, sans-serif" font-size="{size}" font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{escaped}</text>'


def _fmt_pct(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.2f}%"


def _fmt_num(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):.2f}"
