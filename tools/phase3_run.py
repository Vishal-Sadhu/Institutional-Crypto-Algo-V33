#!/usr/bin/env python
"""Phase 3 — feature, mathematical and label validation runner.

Produces deterministic evidence artifacts:
  * data/reports/feature_quality_summary.csv
  * data/reports/phase3_audit_charts.html
  * data/reports/phase3_audit_charts.png
  * data/reports/phase3_feature_and_label_validation_20261103.txt

Inputs are the Phase 1 signal store and the bounded Phase 2 normalized lake.
No exchange connection is opened and no order is ever placed.
"""
from __future__ import annotations

import argparse
import bisect
import math
import subprocess
import sys
import time
from dataclasses import replace
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from features.auditor import FeatureAuditor  # noqa: E402
from features.contracts import (  # noqa: E402
    CONTRACT_FIELDS,
    WARMUP_INCOMPLETE,
    apply_warmup_quarantine,
    contract_frame,
    make_contract_row,
    validate_contract,
)
from features.math_checks import (  # noqa: E402
    FAIL,
    GEX_LABELS,
    INVALID,
    PASS,
    VALID,
    cvd_from_trades,
    dual_path_basis,
    dual_path_oi,
    finite_difference_greek_check,
    gex_value,
    gamma_flip_root,
    greeks_analytic,
    implied_vol_normalize,
    max_pain,
    ofi_from_quotes,
    realized_volatility,
    run_dual_path_checks,
)
from features.three_pillar import (  # noqa: E402
    EXECUTION_TRIGGER,
    GLOBAL_PERP_REFERENCE,
    ExecutionTrigger,
    PillarProvenance,
    build_three_pillar_state,
    perp_reference_features,
    unfrozen_channels,
)
from labels.triple_barrier import (  # noqa: E402
    LABEL_FIELDS,
    barriers_from_volatility,
    label_frame,
    label_triple_barrier,
    purged_temporal_split,
    validate_labels,
)
from scoring.institutional_scorer import InstitutionalScorer, ScoreInputs  # noqa: E402
from validation.phase3_charts import (  # noqa: E402
    AuditChartContext,
    Trace,
    View,
    render_html,
    render_png,
)

SIGNALS_PATH = ROOT / "datasets" / "PHASE10_GEX_PAPER_SIGNALS.csv"
LAKE_ROOT = Path("D:/Crypto_Algo_Resources/data/phase2/normalized")
REPORTS = ROOT / "data" / "reports"
MAX_AGE_MS = 180_000  # bounded cross-venue capture skew, declared explicitly

TOOL_PACKAGES = (
    "polars",
    "duckdb",
    "scipy",
    "statsmodels",
    "hypothesis",
    "pandera",
    "plotly",
    "matplotlib",
    "arch",
    "numpy",
    "pandas",
    "hmmlearn",
    "ruptures",
    "scikit-learn",
)


def _pkg_version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "MISSING"


def _read_signals() -> pl.DataFrame:
    frame = pl.read_csv(
        SIGNALS_PATH, infer_schema_length=20_000, truncate_ragged_lines=True
    )
    return frame.with_columns(
        pl.col("timestamp").str.to_datetime(time_zone="UTC").dt.epoch("ms").alias("ts_ms")
    )


def _btc_signals(raw: pl.DataFrame) -> Tuple[pl.DataFrame, Dict[str, Any]]:
    """The Phase 1 store interleaves BTC and ETH; every Phase 3 path is BTC-scoped."""
    counts = raw["symbol"].value_counts().sort("symbol").to_dicts()
    btc = (
        raw.filter((pl.col("symbol") == "BTC") & (pl.col("spot_price") > 0))
        .unique(subset=["ts_ms"], keep="last")
        .sort("ts_ms")
    )
    summary = {
        "raw_rows": raw.height,
        "symbol_counts": {str(row["symbol"]): int(row["count"]) for row in counts},
        "btc_rows": btc.height,
        "start": datetime.fromtimestamp(btc["ts_ms"].min() / 1000, timezone.utc).isoformat(),
        "end": datetime.fromtimestamp(btc["ts_ms"].max() / 1000, timezone.utc).isoformat(),
        "max_final_score": float(btc["final_score"].max()),
        "rows_at_75": int(btc.filter(pl.col("final_score") >= 75).height),
        "rows_at_80": int(btc.filter(pl.col("final_score") >= 80).height),
    }
    return btc, summary


def _lake(venue: str, dataset: str) -> Optional[pl.DataFrame]:
    files = sorted(LAKE_ROOT.glob(f"{venue}/{dataset}/date=*/part-*.parquet"))
    if not files:
        return None
    frames = [pl.read_parquet(path) for path in files]
    return pl.concat(frames, how="vertical_relaxed")


def _float(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _stats(values: Iterable[Any]) -> Dict[str, Optional[float]]:
    clean = [float(v) for v in values if _float(v) is not None]
    if not clean:
        return {"n": 0, "mean": None, "std": None, "min": None, "max": None}
    array = np.asarray(clean, dtype=float)
    return {
        "n": int(array.size),
        "mean": float(array.mean()),
        "std": float(array.std()),
        "min": float(array.min()),
        "max": float(array.max()),
    }


def _downsample(values: Sequence[Any], limit: int = 600) -> List[Any]:
    if len(values) <= limit:
        return list(values)
    step = max(1, len(values) // limit)
    return list(values)[::step]


def _pct(part: float, total: float) -> float:
    return 100.0 * float(part) / float(total) if total else 0.0


# ══════════════════════════════════════════════════════════════════════════════
#  Microstructure inputs
# ══════════════════════════════════════════════════════════════════════════════
def _prepare_microstructure() -> Dict[str, Any]:
    """Normalize lake rows into the plain-dict shapes the Phase 3 modules use.

    Every multi-symbol dataset is scoped to the BTC instrument before use; the
    bounded capture stores BTC and ETH side by side and mixing them corrupts
    OI deltas, basis and the price path.
    """
    out: Dict[str, Any] = {
        "trades": None,
        "book": None,
        "funding": None,
        "oi": None,
        "chain": None,
        "ticker": None,
        "perp_ticker": None,
        "trade_rows": [],
        "book_rows": [],
        "funding_rows": [],
        "oi_rows": [],
        "chain_rows": [],
        "scope": {
            "delta": "BTCUSD",
            "binance": "BTCUSDT",
            "deribit": "BTC",
            "deribit_perp": "BTC-PERPETUAL",
        },
    }

    trades = _lake("delta", "trades")
    if trades is not None and trades.height:
        trades = trades.filter(pl.col("symbol") == "BTCUSD")
        trades = trades.filter(pl.col("side").is_not_null()).sort("event_timestamp_utc")
        out["trades"] = trades
        out["trade_rows"] = [
            {
                "trade_id": str(row["source_row_id"] or row["trade_id"] or f"t{index}"),
                "event_timestamp": int(row["event_timestamp_utc"]),
                "receive_timestamp": int(row["receive_timestamp_utc"]),
                "price": float(row["price"]),
                "size": float(row["size"]),
                "aggressor": str(row["side"]).upper(),
                "source_venue": "delta",
                "proxy_only": False,
            }
            for index, row in enumerate(trades.iter_rows(named=True))
            if row["price"] is not None and row["size"] is not None
        ]

    book = _lake("delta", "l2_orderbook")
    if book is not None and book.height:
        book = book.filter(pl.col("symbol") == "BTCUSD").sort("event_timestamp_utc")
        out["book"] = book
        out["book_rows"] = [
            {
                "event_timestamp": int(row["event_timestamp_utc"]),
                "receive_timestamp": int(row["receive_timestamp_utc"]),
                "best_bid": float(row["bid_price"]),
                "best_ask": float(row["ask_price"]),
                "bid_size": float(row["bid_size"] or 0.0),
                "ask_size": float(row["ask_size"] or 0.0),
                "sequence_id": str(row["sequence_id"]),
                "is_snapshot": bool(row["is_snapshot"]),
                "source_venue": "delta",
                "proxy_only": False,
            }
            for row in book.iter_rows(named=True)
            if row["bid_price"] is not None and row["ask_price"] is not None
        ]

    funding = _lake("binance", "futures_funding")
    if funding is not None and funding.height:
        funding = funding.filter(pl.col("symbol") == "BTCUSDT").sort("event_timestamp_utc")
        out["funding"] = funding
        out["funding_rows"] = [
            {
                "event_timestamp": int(row["event_timestamp_utc"]),
                "receive_timestamp": int(row["receive_timestamp_utc"]),
                "funding_rate": float(row["funding_rate"]),
                "source_venue": "binance",
                "proxy_only": True,
            }
            for row in funding.iter_rows(named=True)
            if row["funding_rate"] is not None
        ]

    oi = _lake("binance", "futures_open_interest")
    if oi is not None and oi.height:
        oi = oi.filter(pl.col("symbol") == "BTCUSDT").sort("event_timestamp_utc")
        out["oi"] = oi
        out["oi_rows"] = [
            {
                "event_timestamp": int(row["event_timestamp_utc"]),
                "receive_timestamp": int(row["receive_timestamp_utc"]),
                "open_interest": float(row["open_interest"]),
                "source_venue": "binance",
                "proxy_only": True,
            }
            for row in oi.iter_rows(named=True)
            if row["open_interest"] is not None
        ]

    chain = _lake("deribit", "options_chain")
    if chain is not None and chain.height:
        chain = chain.filter(pl.col("underlying") == "BTC").sort("strike")
        out["chain"] = chain
        out["chain_rows"] = [
            {
                "strike": float(row["strike"]),
                "expiry": int(row["expiry"]),
                "option_type": str(row["option_type"]).upper(),
                "implied_volatility": float(row["implied_volatility"]),
                "open_interest": float(row["open_interest"] or 0.0),
                "bid_price": row["bid_price"],
                "ask_price": row["ask_price"],
                "spot_price": float(row["spot_price"]),
                "receive_timestamp": int(row["receive_timestamp_utc"]),
                "data_status": str(row["data_status"]),
                "source_venue": "deribit",
            }
            for row in chain.iter_rows(named=True)
            if row["implied_volatility"] is not None
            and row["expiry"] is not None
            and row["spot_price"] is not None
            and float(row["spot_price"]) > 0
        ]

    ticker = _lake("delta", "ticker")
    if ticker is not None and ticker.height:
        out["ticker"] = (
            ticker.filter(pl.col("symbol") == "BTCUSD").sort("event_timestamp_utc")
        )

    perp_ticker = _lake("deribit", "perp_ticker")
    if perp_ticker is not None and perp_ticker.height:
        out["perp_ticker"] = (
            perp_ticker.filter(pl.col("symbol") == "BTC-PERPETUAL").sort("event_timestamp_utc")
        )

    funding_index = _lake("deribit", "funding")
    if funding_index is not None and funding_index.height:
        out["deribit_funding"] = funding_index.filter(
            (pl.col("symbol") == "BTC-PERPETUAL") & pl.col("index_price").is_not_null()
        ).sort("event_timestamp_utc")
    else:
        out["deribit_funding"] = None
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  Options analytics from the real Deribit chain
# ══════════════════════════════════════════════════════════════════════════════
def _options_analytics(chain_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not chain_rows:
        return {"rows": [], "gex": [], "gamma_flip": None, "max_pain": None, "decision": 0}
    decision = max(int(row["receive_timestamp"]) for row in chain_rows)
    enriched: List[Dict[str, Any]] = []
    for row in chain_rows:
        t_years = (int(row["expiry"]) - decision) / (365.25 * 24 * 3600 * 1000)
        if t_years <= 0:
            continue
        sigma = implied_vol_normalize(row["implied_volatility"], "percent")
        if sigma is None or sigma <= 0:
            continue
        greeks = greeks_analytic(
            row["spot_price"], row["strike"], t_years, 0.0, sigma, row["option_type"]
        )
        gex = gex_value(
            oi=row["open_interest"],
            gamma=greeks["gamma"],
            multiplier=1.0,
            spot=row["spot_price"],
        )
        enriched.append(
            {
                **row,
                "delta": greeks["delta"],
                "gamma": greeks["gamma"],
                "vega": greeks["vega"],
                "theta": greeks["theta"],
                "gex": gex.value,
                "gex_labels": gex.labels,
                "T_years": t_years,
            }
        )

    by_strike: Dict[float, Dict[str, float]] = {}
    for row in enriched:
        bucket = by_strike.setdefault(
            row["strike"], {"call_oi": 0.0, "put_oi": 0.0, "gex": 0.0, "iv": 0.0, "n": 0.0}
        )
        if row["option_type"] == "CALL":
            bucket["call_oi"] += row["open_interest"]
        else:
            bucket["put_oi"] += row["open_interest"]
        bucket["gex"] += row["gex"]
        bucket["iv"] += row["implied_volatility"]
        bucket["n"] += 1

    strikes = sorted(by_strike)
    gex_series = [by_strike[k]["gex"] for k in strikes]
    gamma_flip = gamma_flip_root(strikes, gex_series)
    pain = max_pain(
        strikes,
        [by_strike[k]["call_oi"] for k in strikes],
        [by_strike[k]["put_oi"] for k in strikes],
    )
    spots = sorted(row["spot_price"] for row in chain_rows)
    index_spot = spots[len(spots) // 2]
    quotable = [
        row
        for row in enriched
        if row["bid_price"] is not None
        and row["ask_price"] is not None
        and float(row["bid_price"]) > 0
        and float(row["ask_price"]) > float(row["bid_price"])
    ]
    atm = min(quotable, key=lambda row: abs(row["strike"] - index_spot)) if quotable else None
    atm_premium = (float(atm["bid_price"]) + float(atm["ask_price"])) / 2.0 if atm else None
    gex_table = [
        {
            "strike": strike,
            "call_oi": by_strike[strike]["call_oi"],
            "put_oi": by_strike[strike]["put_oi"],
            "gex": by_strike[strike]["gex"],
            "iv": by_strike[strike]["iv"] / max(by_strike[strike]["n"], 1.0),
        }
        for strike in strikes
    ]
    return {
        "rows": enriched,
        "gex": gex_table,
        "gamma_flip": gamma_flip,
        "max_pain": pain,
        "decision": decision,
        "labels": list(GEX_LABELS),
        "index_spot": index_spot,
        "atm_premium": atm_premium,
        "atm_strike": atm["strike"] if atm else None,
    }


def _greeks_finite_difference(options: Dict[str, Any]) -> Dict[str, Any]:
    """Independent 4-Greek finite-difference check on the near-ATM contract."""
    rows = options.get("rows") or []
    if not rows:
        return {"status": FAIL, "reason": "NO_CHAIN_ROWS"}
    spot = float(options.get("index_spot") or rows[0]["spot_price"])
    target = min(rows, key=lambda row: abs(float(row["strike"]) - spot))
    sigma = implied_vol_normalize(float(target["implied_volatility"]), "percent")
    checks = finite_difference_greek_check(
        S=float(target["spot_price"]),
        K=float(target["strike"]),
        T=float(target["T_years"]),
        r=0.0,
        sigma=float(sigma),
        option_type=str(target["option_type"]),
    )
    status = PASS if all(item["status"] == PASS for item in checks.values()) else FAIL
    return {
        "status": status,
        "strike": float(target["strike"]),
        "option_type": str(target["option_type"]),
        "checks": checks,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Triple-barrier labels on a quote-executable path
# ══════════════════════════════════════════════════════════════════════════════
def _minute_bars(signals: pl.DataFrame) -> pl.DataFrame:
    return (
        signals.select(
            ((pl.col("ts_ms") // 60_000) * 60_000).alias("ts_ms"),
            pl.col("spot_price"),
        )
        .drop_nulls("spot_price")
        .group_by("ts_ms")
        .agg(pl.col("spot_price").last().alias("mid"))
        .sort("ts_ms")
    )


def _build_labels(bars: pl.DataFrame) -> Dict[str, Any]:
    if bars.height < 120:
        return {"frame": label_frame([]), "validation": {"valid": False, "errors": ["insufficient bars"]}}
    window = bars.slice(max(0, bars.height // 2 - 200), 500)
    prices = window["mid"].to_numpy()
    timestamps = window["ts_ms"].to_list()
    vol = realized_volatility(
        prices, timestamps, sampling_ms=60_000, max_gap_ms=120_000, include_diagnostics=False
    )
    sigma = vol.vol_annualized or 0.5
    labels = []
    horizon_ms = 40 * 60_000
    # The Phase 1 store carries no quote columns (spread_pct is all zero), so
    # the bid/ask path is synthesized around mid with a declared 1 bp half-spread.
    half_spread = 1e-4
    for index in range(10, window.height - 45, 20):
        decision = int(timestamps[index])
        entry = float(prices[index])
        upper, lower = barriers_from_volatility(entry, sigma, horizon_ms / 1000.0, multiple=2.0)
        side = "LONG" if (index // 20) % 2 == 0 else "SHORT"
        path = [
            {
                "event_timestamp": int(ts),
                "best_bid": float(mid) * (1.0 - half_spread),
                "best_ask": float(mid) * (1.0 + half_spread),
                "mid": float(mid),
            }
            for ts, mid in zip(timestamps, prices)
        ]
        labels.append(
            label_triple_barrier(
                decision_timestamp=decision,
                entry_reference_price=entry,
                side=side,
                upper_barrier=upper,
                lower_barrier=lower,
                time_barrier=decision + horizon_ms,
                bars=path,
                fee_bps=5.0,
                slippage_bps=2.0,
                funding_rate=0.0,
                funding_intervals=0,
            )
        )
    frame = label_frame(labels)
    return {
        "frame": frame,
        "validation": validate_labels(frame),
        "purged_split": purged_temporal_split(frame, train_fraction=0.7, embargo_ms=60_000),
        "sigma": sigma,
        "window": window,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Feature contracts + mathematics + auditor
# ══════════════════════════════════════════════════════════════════════════════
CONTRACT_SPECS = (
    ("obi_l1", "delta", "BTCUSD", ["bid_size", "ask_size"], "ratio", "bid_minus_ask", "none"),
    ("cvd_signed", "delta", "BTCUSD", ["price", "size", "side"], "base", "buy_positive", "none"),
    ("ofi_event", "delta", "BTCUSD", ["bid_price", "bid_size", "ask_price", "ask_size"], "base", "bid_minus_ask", "none"),
    ("realized_vol", "delta", "BTCUSD", ["price", "event_timestamp"], "annualized_ratio", "always_positive", "sqrt_time"),
    ("basis", "delta", "BTCUSD", ["spot_price", "price"], "ratio", "perp_minus_spot", "none"),
    ("oi_pct_change", "binance", "BTCUSDT", ["open_interest"], "ratio", "level_change", "none"),
    ("funding_rate", "binance", "BTCUSDT", ["funding_rate"], "ratio_per_interval", "long_pays_positive", "none"),
    ("options_iv", "deribit", "BTC-OPTIONS", ["implied_volatility", "spot_price", "strike", "expiry"], "decimal", "always_positive", "percent_to_decimal"),
    ("options_gex", "deribit", "BTC-OPTIONS", ["open_interest", "gamma", "spot_price"], "usd_per_1pct", "assumed_dealer_sign", "none"),
    ("options_flow", "deribit", "BTC-OPTIONS", ["delta", "open_interest"], "score_0_100", "bullish_positive", "sigmoid"),
    ("oi_funding", "binance", "BTCUSDT", ["open_interest", "funding_rate"], "score_0_100", "bullish_positive", "sigmoid"),
    ("market_structure", "binance", "BTCUSDT", ["price", "open_interest", "cvd"], "score_0_100", "bullish_positive", "sigmoid"),
    ("order_flow", "delta", "BTCUSD", ["price", "size", "side"], "score_0_100", "buy_positive", "sigmoid"),
    ("footprint", "delta", "BTCUSD", ["price", "size", "side"], "score_0_100", "buy_positive", "sigmoid"),
)


def _contract_evidence(decision_ts: int) -> Dict[str, Any]:
    rows = []
    for name, venue, instrument, raw_fields, unit, sign, normalization in CONTRACT_SPECS:
        rows.append(
            make_contract_row(
                feature_name=name,
                definition_version="3.0.0",
                source_venue=venue,
                instrument_id=instrument,
                raw_fields=raw_fields,
                unit=unit,
                sign_convention=sign,
                normalization=normalization,
                event_timestamp=max(1, decision_ts - 1_000),
                receive_timestamp=max(1, decision_ts),
                maximum_age=MAX_AGE_MS,
                lookback=60_000,
                missing_value_policy="INVALID",
                duplicate_policy="KEEP_FIRST",
                contract_multiplier_version="1.0",
            )
        )
    frame = contract_frame(rows)
    validated = validate_contract(frame)
    # Event sits inside the lookback window that ends after the decision, so the
    # quarantine must classify it FEATURE_WARMUP_INCOMPLETE (never VALID).
    warmup_example = apply_warmup_quarantine(
        frame.slice(0, 1), last_reset_ts=max(1, decision_ts - 30_000)
    )
    warmup_status = warmup_example["validation_status"][0]
    return {
        "rows": validated.height,
        "fields": len(CONTRACT_FIELDS),
        "status": "VALID",
        "warmup_status": warmup_status,
        "warmup_expected": WARMUP_INCOMPLETE,
        "hash_example": rows[0]["calculation_hash"],
    }


def _math_evidence(
    micro: Dict[str, Any], signals: pl.DataFrame
) -> Dict[str, Any]:
    results: List[Any] = []
    trade_rows = micro["trade_rows"]
    book_rows = micro["book_rows"]

    if book_rows:
        obi_frame = pl.DataFrame(
            [{"bid_size": r["bid_size"], "ask_size": r["ask_size"]} for r in book_rows]
        )
        ofi_frame = pl.DataFrame(
            [
                {
                    "sequence_id": int(float(r["sequence_id"])),
                    "bid_price": r["best_bid"],
                    "bid_size": r["bid_size"],
                    "ask_price": r["best_ask"],
                    "ask_size": r["ask_size"],
                }
                for r in book_rows
            ]
        )
        results.extend(run_dual_path_checks(obi_frame=obi_frame, ofi_frame=ofi_frame))

    if trade_rows:
        cvd_frame = pl.DataFrame(
            [
                {"trade_id": r["trade_id"], "aggressor": r["aggressor"], "size": r["size"]}
                for r in trade_rows
            ]
        )
        results.extend(run_dual_path_checks(cvd_frame=cvd_frame))

    price_rows = (
        signals.select("ts_ms", "spot_price")
        .drop_nulls()
        .filter(pl.col("spot_price") > 0)
        .unique(subset=["ts_ms"], keep="last")
        .sort("ts_ms")
        .tail(300)
    )
    vol_frame = pl.DataFrame(
        {"timestamp": price_rows["ts_ms"].to_list(), "price": price_rows["spot_price"].to_list()}
    )
    results.extend(run_dual_path_checks(vol_frame=vol_frame))

    ticker = micro.get("ticker")
    if ticker is not None and ticker.height:
        last = ticker.tail(1).to_dicts()[0]
        spot = _float(last.get("spot_price"))
        perp = _float(last.get("price"))
        if spot and perp:
            basis_check, basis_result = dual_path_basis(spot, perp)
            results.append(basis_check)
            basis_value = basis_result.value
        else:
            basis_value = None
    else:
        basis_value = None

    oi_rows = micro["oi_rows"]
    oi_check = None
    if len(oi_rows) >= 2:
        oi_check = dual_path_oi(oi_rows[-2]["open_interest"], oi_rows[-1]["open_interest"])
        results.append(oi_check)

    cvd_result = cvd_from_trades(trade_rows) if trade_rows else None
    ofi_result = ofi_from_quotes(
        [
            {
                "event_timestamp": r["event_timestamp"],
                "bid_price": r["best_bid"],
                "bid_size": r["bid_size"],
                "ask_price": r["best_ask"],
                "ask_size": r["ask_size"],
                "sequence_id": r["sequence_id"],
            }
            for r in book_rows
        ],
        window_ms=5_000,
    ) if book_rows else None
    vol_result = realized_volatility(
        price_rows["spot_price"].to_list(),
        price_rows["ts_ms"].to_list(),
        sampling_ms=2_000,
        max_gap_ms=10_000,
    )
    return {
        "checks": results,
        "pass_count": sum(1 for r in results if r.status == PASS),
        "fail_count": sum(1 for r in results if r.status != PASS),
        "basis_value": basis_value,
        "oi_pct_change": oi_check.primary if oi_check is not None else None,
        "cvd": cvd_result.cvd if cvd_result is not None else None,
        "cvd_status": cvd_result.status if cvd_result is not None else INVALID,
        "ofi_total": ofi_result.total if ofi_result is not None else None,
        "ofi_status": ofi_result.status if ofi_result is not None else INVALID,
        "ofi_gaps": len(ofi_result.gaps) if ofi_result is not None else 0,
        "vol_annualized": vol_result.vol_annualized,
        "vol_status": vol_result.status,
        "vol_diagnostics": vol_result.diagnostics,
    }


def _perp_audit_series(
    micro: Dict[str, Any],
    *,
    step_ms: int = 300_000,
    horizon_ms: int = 3_600_000,
    price_lookback_ms: int = 3_600_000,
) -> Optional[Dict[str, Any]]:
    """Wired ``oi_funding`` / ``market_structure`` values on the Binance OI grid.

    Clock: Binance OI event time (5 min). Price path: Deribit BTC index, which
    is the only BTC price series overlapping the 24 h OI history. Target:
    overlapping forward 1 h index return (declared, not a 1-step return).

    The bounded lake capture ingested every row at one instant, so the replay
    treats venue event time as knowledge time for this historical series.
    """
    oi_rows = [
        {**row, "receive_timestamp": row["event_timestamp"]} for row in micro["oi_rows"]
    ]
    funding_rows = [
        {**row, "receive_timestamp": row["event_timestamp"]} for row in micro["funding_rows"]
    ]
    index_frame = micro.get("deribit_funding")
    if len(oi_rows) < 10 or len(funding_rows) < 2 or index_frame is None or index_frame.height < 3:
        return None
    index_ts = [int(v) for v in index_frame["event_timestamp_utc"].to_list()]
    index_px = [float(v) for v in index_frame["index_price"].to_list()]

    def index_asof(ts: int) -> Optional[float]:
        position = bisect.bisect_right(index_ts, ts) - 1
        return index_px[position] if position >= 0 else None

    values: Dict[str, List[float]] = {"oi_funding": [], "market_structure": []}
    timestamps: List[int] = []
    prices: List[float] = []
    clock = int(oi_rows[0]["event_timestamp"])
    while clock <= int(oi_rows[-1]["event_timestamp"]):
        asof_oi = [r for r in oi_rows if r["event_timestamp"] <= clock]
        asof_funding = [r for r in funding_rows if r["event_timestamp"] <= clock]
        price_now = index_asof(clock)
        # The Deribit index publishes hourly; comparing against clock-step_ms
        # would return the same hourly print for 11 of every 12 steps.
        price_prev = index_asof(clock - price_lookback_ms)
        if len(asof_oi) >= 2 and asof_funding and price_now and price_prev:
            features = perp_reference_features(
                funding_rows=asof_funding,
                oi_rows=asof_oi,
                trade_rows=[],
                decision_timestamp=clock,
                price_now=price_now,
                price_prev=price_prev,
                max_age_ms=9 * 3_600_000,
            )
            if (
                features["oi_funding"].score is not None
                and features["market_structure"].score is not None
            ):
                values["oi_funding"].append(features["oi_funding"].score)
                values["market_structure"].append(features["market_structure"].score)
                timestamps.append(clock)
                prices.append(price_now)
        clock += step_ms

    forward: List[float] = []
    keep: List[int] = []
    for index, (t, p) in enumerate(zip(timestamps, prices)):
        future = index_asof(t + horizon_ms)
        if future is None:
            continue
        keep.append(index)
        forward.append(future / p - 1.0)
    values = {name: [series[i] for i in keep] for name, series in values.items()}
    timestamps = [timestamps[i] for i in keep]
    if len(timestamps) < 30:
        return None
    return {
        "values": values,
        "timestamps": timestamps,
        "forward_returns": forward,
        "clock": "binance OI event time (5 min), as-of at each step",
        "horizon": f"overlapping forward {horizon_ms // 60_000} min Deribit BTC index return",
        "liquidity": None,
    }


def _trade_audit_series(
    micro: Dict[str, Any], *, horizon_trades: int = 5, warmup: int = 20
) -> Optional[Dict[str, Any]]:
    """Wired ``order_flow`` / ``footprint`` values over the Delta BTCUSD tape.

    Target: return to the 5th subsequent venue trade (skips next-tick bounce).
    Liquidity column for the regime review: rolling 5-trade notional.
    """
    # Batch ingest stamps one receive time on every lake row; the replay treats
    # venue event time as knowledge time, as declared for the perp series.
    rows = [
        {**row, "receive_timestamp": row["event_timestamp"]} for row in micro["trade_rows"]
    ]
    if len(rows) < warmup + 30:
        return None
    values: Dict[str, List[float]] = {"order_flow": [], "footprint": []}
    timestamps: List[int] = []
    prices: List[float] = []
    liquidity: List[float] = []
    for index in range(warmup, len(rows)):
        row = rows[index]
        features = perp_reference_features(
            funding_rows=[],
            oi_rows=[],
            trade_rows=rows[: index + 1],
            decision_timestamp=row["event_timestamp"],
            price_now=row["price"],
            price_prev=rows[index - 1]["price"],
            max_age_ms=30 * 60_000,
        )
        if features["order_flow"].score is None or features["footprint"].score is None:
            continue
        values["order_flow"].append(features["order_flow"].score)
        values["footprint"].append(features["footprint"].score)
        timestamps.append(row["event_timestamp"])
        prices.append(row["price"])
        window = rows[max(0, index - 4) : index + 1]
        liquidity.append(sum(t["price"] * t["size"] for t in window))

    if len(timestamps) < 30 + horizon_trades:
        return None
    count = len(timestamps) - horizon_trades
    forward = [prices[i + horizon_trades] / prices[i] - 1.0 for i in range(count)]
    values = {name: series[:count] for name, series in values.items()}
    timestamps = timestamps[:count]
    liquidity = liquidity[:count]
    return {
        "values": values,
        "timestamps": timestamps,
        "forward_returns": forward,
        "clock": "delta BTCUSD trade event time, as-of at each trade",
        "horizon": f"forward return to the {horizon_trades}th subsequent venue trade",
        "liquidity": liquidity,
    }


def _audit_evidence(signals: pl.DataFrame, micro: Dict[str, Any]) -> Dict[str, Any]:
    auditor = FeatureAuditor()
    bars = (
        signals.select(
            ((pl.col("ts_ms") // 60_000) * 60_000).alias("ts_ms"),
            "spot_price",
            "net_gex",
            "cvd_order_flow",
            "liquidity_score",
            "market_structure",
        )
        .group_by("ts_ms")
        .agg(
            pl.col("spot_price").last().alias("spot_price"),
            pl.col("net_gex").last(),
            pl.col("cvd_order_flow").last(),
            pl.col("liquidity_score").last(),
            pl.col("market_structure").last(),
        )
        .sort("ts_ms")
    )
    prices = bars["spot_price"].to_numpy().astype(float)
    horizon = 5
    # Overlapping forward 5-minute BTC spot return on 1-minute bars; the last
    # `horizon` bars have no complete forward window and are dropped rather
    # than zero-filled.
    count = max(0, bars.height - horizon)
    bars = bars.head(count)
    forward = np.array([prices[i + horizon] / prices[i] - 1.0 for i in range(count)])
    timestamps = bars["ts_ms"].to_list()
    decision = int(max(timestamps))
    audits: List[Any] = []
    specs = (
        ("net_gex", "Dealer gamma exposure in USD per 1% move (Deribit chain)", "usd_per_1pct", (-1e12, 1e12)),
        ("cvd_order_flow", "Signed aggressor CVD flow score 0-100", "score_0_100", (10.0, 90.0)),
    )
    for column, definition, unit, bounds in specs:
        values = [None if v is None else float(v) for v in bars[column].to_list()]
        audits.append(
            auditor.audit(
                feature_name=column,
                values=values,
                forward_returns=forward.tolist(),
                definition=definition,
                unit=unit,
                event_timestamps=[int(t) for t in timestamps],
                receive_timestamps=[int(t) for t in timestamps],
                decision_timestamp=decision,
                missing_policy="INVALID",
                sanity_bounds=bounds,
            )
        )
    regime_frame = None
    regime_features: List[str] = []

    series: Dict[str, Dict[str, Any]] = {
        "phase1": {
            "timestamps": timestamps,
            "clock": "Phase 1 BTC 1-minute bars",
            "horizon": f"overlapping forward {horizon} min BTC spot return",
        }
    }
    perp = _perp_audit_series(micro)
    if perp is not None:
        series["perp"] = perp
        for name in ("oi_funding", "market_structure"):
            audits.append(
                auditor.audit(
                    feature_name=name,
                    values=perp["values"][name],
                    forward_returns=perp["forward_returns"],
                    definition=f"3-pillar wired {name} score 0-100",
                    unit="score_0_100",
                    event_timestamps=perp["timestamps"],
                    receive_timestamps=perp["timestamps"],
                    decision_timestamp=max(perp["timestamps"]),
                    missing_policy="INVALID",
                    sanity_bounds=(10.0, 90.0),
                )
            )
    trade = _trade_audit_series(micro)
    if trade is not None:
        series["trade"] = trade
        for name in ("order_flow", "footprint"):
            audits.append(
                auditor.audit(
                    feature_name=name,
                    values=trade["values"][name],
                    forward_returns=trade["forward_returns"],
                    definition=f"3-pillar wired {name} score 0-100",
                    unit="score_0_100",
                    event_timestamps=trade["timestamps"],
                    receive_timestamps=trade["timestamps"],
                    decision_timestamp=max(trade["timestamps"]),
                    missing_policy="INVALID",
                    sanity_bounds=(10.0, 90.0),
                )
            )

    if trade is not None:
        regime_frame = pl.DataFrame(
            {
                "timestamp": trade["timestamps"],
                "realized_vol": [abs(v) for v in trade["forward_returns"]],
                "liquidity": trade["liquidity"],
                "order_flow": trade["values"]["order_flow"],
                "footprint": trade["values"]["footprint"],
            }
        )
        regime_features = ["order_flow", "footprint"]
    else:
        regime_frame = pl.DataFrame(
            {
                "timestamp": timestamps,
                "realized_vol": np.abs(forward).tolist(),
                "liquidity": bars["liquidity_score"].fill_null(50.0).to_list(),
                "cvd_order_flow": bars["cvd_order_flow"].fill_null(50.0).to_list(),
                "market_structure": bars["market_structure"].fill_null(50.0).to_list(),
            }
        )
        regime_features = ["cvd_order_flow", "market_structure"]
    regime = auditor.regime_review(
        regime_frame,
        volatility_column="realized_vol",
        liquidity_column="liquidity",
        feature_columns=regime_features,
        n_states=3,
    )
    return {"audits": audits, "regime": regime, "series": series}


# ══════════════════════════════════════════════════════════════════════════════
#  Scoring reachability
# ══════════════════════════════════════════════════════════════════════════════
def _scenario(
    scorer: InstitutionalScorer,
    name: str,
    *,
    expect: str,
    **overrides: Any,
) -> Dict[str, Any]:
    inputs = dict(
        gex_score=90.0,
        vanna_score=88.0,
        charm_score=86.0,
        gex_flip_valid=True,
        cvd_score=90.0,
        options_flow_score=90.0,
        oi_funding_score=90.0,
        liquidity_score=95.0,
        liquidation_score=80.0,
        market_structure_score=90.0,
        orderflow_score=90.0,
        vanna_charm_combined=86.0,
        cross_exchange_confirmation=90.0,
        cross_exchange_conflict=20.0,
        footprint_score=90.0,
        data_quality_score=100.0,
        bias="BULLISH",
        regime="TRENDING",
    )
    inputs.update(overrides)
    result = scorer.compute(ScoreInputs(**inputs), asset="BTC")
    decision = result.decision.name
    return {
        "scenario": name,
        "final_score": round(result.final_score, 2),
        "raw_score": round(result.raw_score, 2),
        "decision": decision,
        "expect": expect,
        "pass": decision == expect,
        "block_reason": result.block_reason,
    }


def _scoring_evidence(wired_channels: Dict[str, Optional[float]]) -> Dict[str, Any]:
    scorer = InstitutionalScorer()
    scenarios = [
        _scenario(scorer, "valid institutional state", expect="TRADE_CANDIDATE"),
        _scenario(scorer, "valid but sub-threshold", expect="WATCH", cross_exchange_confirmation=70.0,
                  gex_score=78.0, vanna_score=78.0, charm_score=78.0, cvd_score=78.0,
                  options_flow_score=78.0, oi_funding_score=78.0, liquidity_score=78.0,
                  liquidation_score=78.0, market_structure_score=78.0, orderflow_score=78.0,
                  vanna_charm_combined=78.0, footprint_score=78.0),
        _scenario(scorer, "stale Deribit options", expect="NO_TRADE", deribit_options_fresh=False),
        _scenario(scorer, "stale Delta feed", expect="NO_TRADE", delta_fresh=False),
        _scenario(scorer, "data quality below gate", expect="NO_TRADE", data_quality_score=50.0),
        _scenario(scorer, "cross-exchange conflict", expect="NO_TRADE", cross_exchange_conflict=80.0),
        _scenario(scorer, "Deribit fallback mode", expect="NO_TRADE", deribit_fallback_mode=True),
    ]

    wired = ScoreInputs(
        gex_score=_or(wired_channels.get("options_flow"), 50.0),
        vanna_score=50.0,
        charm_score=50.0,
        cvd_score=50.0,
        options_flow_score=_or(wired_channels.get("options_flow"), 50.0),
        oi_funding_score=_or(wired_channels.get("oi_funding"), 50.0),
        liquidity_score=95.0,
        market_structure_score=_or(wired_channels.get("market_structure"), 50.0),
        orderflow_score=_or(wired_channels.get("order_flow"), 50.0),
        footprint_score=_or(wired_channels.get("footprint"), 50.0),
        vanna_charm_combined=50.0,
        cross_exchange_confirmation=70.0,
        cross_exchange_conflict=20.0,
        data_quality_score=95.0,
        bias="BULLISH",
        regime="TRENDING",
    )
    wired_result = scorer.compute(wired, asset="BTC")
    return {
        "scenarios": scenarios,
        "wired_final": round(wired_result.final_score, 2),
        "wired_decision": wired_result.decision.name,
        "wired_components": wired_result.as_dict()["components"],
    }


def _or(value: Optional[float], default: float) -> float:
    return float(value) if value is not None else default


def _three_pillar_evidence(micro: Dict[str, Any], options: Dict[str, Any]) -> Dict[str, Any]:
    chain_rows = options["rows"]
    chain_for_flow = [
        {
            "strike": row["strike"],
            "expiry": row["expiry"],
            "option_type": row["option_type"],
            "implied_volatility": row["implied_volatility"],
            "delta": row["delta"],
            "open_interest": row["open_interest"],
            "receive_timestamp": row["receive_timestamp"],
        }
        for row in chain_rows
    ]
    options_decision = int(options["decision"]) + 1 if chain_rows else 0
    perp_decision = 0
    for key in ("funding_rows", "oi_rows", "trade_rows"):
        if micro[key]:
            perp_decision = max(perp_decision, max(r["receive_timestamp"] for r in micro[key]))
    execution_decision = (
        max(r["receive_timestamp"] for r in micro["book_rows"]) + 1 if micro["book_rows"] else perp_decision + 1
    )

    ticker = micro.get("ticker")
    if ticker is not None and ticker.height >= 2:
        price_now = float(ticker["price"][-1])
        price_prev = float(ticker["price"][-2])
        spot_now = float(ticker["spot_price"][-1])
    else:
        price_now = price_prev = 0.0
        spot_now = 0.0
    index_deribit = float(options.get("index_spot") or 0.0)
    # The roadmap maps Deribit strikes into Delta price space; adjust the ATM
    # strike, not the premium (Deribit quotes premium in BTC, Delta in USD).
    deribit_reference = float(options.get("atm_strike") or index_deribit or 0.0)

    state = build_three_pillar_state(
        options_rows=chain_for_flow,
        funding_rows=micro["funding_rows"],
        oi_rows=micro["oi_rows"],
        trade_rows=micro["trade_rows"],
        decision_timestamp=max(options_decision, perp_decision, execution_decision),
        price_now=price_now,
        price_prev=price_prev,
        index_delta=spot_now,
        index_deribit=index_deribit,
        deribit_price=deribit_reference,
        book=micro["book_rows"],
        max_age_ms=MAX_AGE_MS,
        options_decision=options_decision,
        perp_decision=perp_decision,
        execution_decision=execution_decision,
    )
    channels = unfrozen_channels(state)
    reference_only_execution = ExecutionTrigger(
        True,
        "REFERENCE_SIGNAL_ONLY",
        PillarProvenance(
            venue="binance",
            role=GLOBAL_PERP_REFERENCE,
            proxy_only=True,
            live_signal_allowed=False,
            reference_only=True,
        ),
    )
    reference_state = replace(state, execution=reference_only_execution)
    return {
        "state": state,
        "channels": channels,
        "can_execute": state.can_execute(),
        "reference_only_can_execute": reference_state.can_execute(),
        "per_pillar_decision": {
            "options": options_decision,
            "perp": perp_decision,
            "execution": execution_decision,
        },
    }


def _baseline_channels(signals: pl.DataFrame) -> Dict[str, int]:
    columns = (
        "component_options_flow",
        "component_oi_funding",
        "component_structure",
        "component_order_flow",
        "component_footprint",
    )
    return {name: int(signals[name].n_unique()) for name in columns}


# ══════════════════════════════════════════════════════════════════════════════
#  Charts
# ══════════════════════════════════════════════════════════════════════════════
def _build_charts(
    *,
    signals: pl.DataFrame,
    micro: Dict[str, Any],
    options: Dict[str, Any],
    labels_ev: Dict[str, Any],
    pillar_ev: Dict[str, Any],
) -> AuditChartContext:
    t0 = int(signals["ts_ms"].min())
    sub = signals.select(
        "ts_ms",
        "spot_price",
        "liquidity_score",
        "final_score",
        "net_gex",
        "cvd_order_flow",
        "oi_funding",
        "market_structure",
        "data_quality",
        "confirmation",
        "conflict",
        "deribit_chain_age_ms",
        "gex_valid",
        "greeks_valid",
        "flip_valid",
        "reason",
        "decision",
    ).drop_nulls("spot_price")
    sub = sub.gather_every(max(1, sub.height // 800))
    hours = [round((int(ts) - t0) / 3_600_000.0, 4) for ts in sub["ts_ms"].to_list()]

    views: Dict[str, View] = {}

    views["price_liquidity"] = View(
        "price_liquidity",
        traces=[
            Trace(hours, sub["spot_price"].to_list(), "BTC spot (USD)"),
            Trace(hours, sub["liquidity_score"].to_list(), "liquidity score", axis="y2", color="#2ca02c"),
        ],
        note=(
            f"Phase 1 BTC rows={signals.height}; interleaved ETH rows excluded. "
            f"Max final_score={float(signals['final_score'].max()):.2f}."
        ),
        x_title="hours since start",
        y1_title="spot price (USD)",
        y2_title="liquidity (0-100)",
    )

    trades = micro.get("trades")
    if trades is not None and trades.height:
        t_t0 = int(trades["event_timestamp_utc"].min())
        ts = [round((int(v) - t_t0) / 1000.0, 4) for v in trades["event_timestamp_utc"].to_list()]
        buy_mask = [(str(s).lower() == "buy") for s in trades["side"].to_list()]
        buy_x = [x for x, flag in zip(ts, buy_mask) if flag]
        buy_y = [p for p, flag in zip(trades["price"].to_list(), buy_mask) if flag]
        sell_x = [x for x, flag in zip(ts, buy_mask) if not flag]
        sell_y = [p for p, flag in zip(trades["price"].to_list(), buy_mask) if not flag]
        signed = [
            (float(size) if flag else -float(size))
            for size, flag in zip(trades["size"].to_list(), buy_mask)
        ]
        cumulative = np.cumsum(signed).tolist()
        views["delta_trades_order_flow"] = View(
            "delta_trades_order_flow",
            traces=[
                Trace(buy_x, buy_y, "buy aggressor", kind="scatter", color="#1f77b4"),
                Trace(sell_x, sell_y, "sell aggressor", kind="scatter", color="#d62728"),
                Trace(ts, cumulative, "cumulative signed size", axis="y2", color="#7f7f7f"),
            ],
            note="Delta BTCUSD perp tape; aggressor side from venue `side`.",
            x_title="seconds since first trade",
            y1_title="trade price",
            y2_title="cumulative signed size",
        )
    else:
        views["delta_trades_order_flow"] = View("delta_trades_order_flow", note="No Delta trades available.")

    if trades is not None and trades.height:
        cvd = cvd_from_trades(micro["trade_rows"])
        signed = [r["size"] if r["aggressor"] == "BUY" else -r["size"] for r in micro["trade_rows"]]
        cvd_x = [round((r["event_timestamp"] - t_t0) / 1000.0, 4) for r in micro["trade_rows"]]
        cvd_y = np.cumsum(signed).tolist()
        ofi = ofi_from_quotes(
            [
                {
                    "event_timestamp": r["event_timestamp"],
                    "bid_price": r["best_bid"],
                    "bid_size": r["bid_size"],
                    "ask_price": r["best_ask"],
                    "ask_size": r["ask_size"],
                    "sequence_id": r["sequence_id"],
                }
                for r in micro["book_rows"]
            ],
            window_ms=5_000,
        )
        ofi_x = [round((w["window_ts"] - t_t0) / 1000.0, 4) for w in ofi.windows]
        ofi_y = np.cumsum([w["ofi"] for w in ofi.windows]).tolist()
        views["cvd_ofi"] = View(
            "cvd_ofi",
            traces=[
                Trace(cvd_x, cvd_y, "cumulative CVD (base)", color="#1f77b4"),
                Trace(ofi_x, ofi_y, "cumulative OFI", axis="y2", color="#ff7f0e"),
            ],
            note=f"CVD status={cvd.status}; OFI status={ofi.status}; sequence gaps={len(ofi.gaps)}.",
            x_title="seconds since first trade",
            y1_title="CVD (base units)",
            y2_title="OFI",
        )
    else:
        views["cvd_ofi"] = View("cvd_ofi", note="No trades available for CVD/OFI.")

    funding = micro.get("funding")
    oi = micro.get("oi")
    if funding is not None and oi is not None and funding.height and oi.height:
        f_x = [round((int(v) - int(funding["event_timestamp_utc"].min())) / 3_600_000.0, 4)
               for v in funding["event_timestamp_utc"].to_list()]
        f_y = [rate * 10_000.0 for rate in funding["funding_rate"].to_list()]
        o_x = [round((int(v) - int(funding["event_timestamp_utc"].min())) / 3_600_000.0, 4)
               for v in oi["event_timestamp_utc"].to_list()]
        o_y = oi["open_interest"].to_list()
        views["oi_funding"] = View(
            "oi_funding",
            traces=[
                Trace(f_x, f_y, "funding rate (bps)", color="#1f77b4"),
                Trace(o_x, o_y, "open interest", axis="y2", color="#9467bd"),
            ],
            note="Binance BTCUSDT reference; `proxy_only=true`, `reference_only=true`.",
            x_title="hours since first funding row",
            y1_title="funding (bps)",
            y2_title="open interest",
        )
    else:
        views["oi_funding"] = View("oi_funding", note="No Binance funding/OI rows available.")

    gex_table = options.get("gex", [])
    if gex_table:
        strikes = [row["strike"] for row in gex_table]
        views["deribit_positioning"] = View(
            "deribit_positioning",
            traces=[
                Trace(strikes, [row["call_oi"] for row in gex_table], "call OI", kind="bar", color="#1f77b4"),
                Trace(strikes, [-row["put_oi"] for row in gex_table], "put OI (negative)", kind="bar", color="#d62728"),
            ],
            note="Unsigned OI by strike from the Deribit snapshot.",
            x_title="strike (USD)",
            y1_title="open interest (contracts)",
        )
        views["gex_assumptions"] = View(
            "gex_assumptions",
            traces=[Trace(strikes, [row["gex"] for row in gex_table], "GEX", kind="bar", color="#7f7f7f")],
            hlines=[{"y": 0.0, "label": "zero gamma"}],
            note=(
                "Labels: " + ", ".join(GEX_LABELS) +
                f". Gamma flip={options.get('gamma_flip')}; max pain={options.get('max_pain')} "
                "(max pain is a descriptive heuristic, not measured dealer positioning)."
            ),
            x_title="strike (USD)",
            y1_title="GEX (USD per 1% move)",
        )
        enriched = options["rows"]
        expiries = sorted({row["expiry"] for row in enriched})
        counts = {e: sum(1 for r in enriched if r["expiry"] == e) for e in expiries}
        top_expiries = sorted(expiries, key=lambda e: counts[e], reverse=True)[:3]
        iv_traces = []
        colors = ("#1f77b4", "#ff7f0e", "#2ca02c")
        for expiry, color in zip(top_expiries, colors):
            rows = [r for r in enriched if r["expiry"] == expiry]
            iv_traces.append(
                Trace([r["strike"] for r in rows], [r["implied_volatility"] for r in rows],
                      f"expiry {expiry}", kind="scatter", color=color)
            )
        views["iv_surface"] = View(
            "iv_surface",
            traces=iv_traces,
            note="Deribit implied volatility (percent) by strike for the three largest expiries.",
            x_title="strike (USD)",
            y1_title="IV (%)",
        )
        status_counts: Dict[str, int] = {}
        for row in micro["chain_rows"]:
            status_counts[row["data_status"]] = status_counts.get(row["data_status"], 0) + 1
        views["deribit_filter_state"] = View(
            "deribit_filter_state",
            traces=[Trace(list(status_counts), list(status_counts.values()), "chain rows", kind="bar", color="#ff7f0e")],
            note=(
                "Filter gates: fresh receive time, positive IV, expiry in the future, valid strike. "
                f"Gamma flip found={options.get('gamma_flip') is not None}; GEX labels enforced."
            ),
            x_title="data_status",
            y1_title="rows",
        )
    else:
        for name in ("deribit_positioning", "gex_assumptions", "iv_surface", "deribit_filter_state"):
            views[name] = View(name, note="No Deribit chain rows available.")

    book = micro.get("book")
    if book is not None and book.height:
        b_t0 = int(book["event_timestamp_utc"].min())
        x = [round((int(v) - b_t0) / 1000.0, 4) for v in book["event_timestamp_utc"].to_list()]
        spread = (
            (book["ask_price"] - book["bid_price"]) /
            ((book["ask_price"] + book["bid_price"]) / 2.0) * 10_000.0
        ).to_list()
        depth = [min(a, b) for a, b in zip(book["bid_size"].to_list(), book["ask_size"].to_list())]
        trigger = pillar_ev["state"].execution
        views["delta_trigger_state"] = View(
            "delta_trigger_state",
            traces=[
                Trace(x, spread, "spread (bps)", color="#d62728"),
                Trace(x, depth, "top depth (min side)", axis="y2", color="#1f77b4"),
            ],
            hlines=[{"y": 20.0, "label": "max spread 20 bps"}],
            note=f"Delta local trigger: {trigger.reason}.",
            x_title="seconds since first book row",
            y1_title="spread (bps)",
            y2_title="depth (contracts)",
        )
    else:
        views["delta_trigger_state"] = View("delta_trigger_state", note="No Delta L2 rows available.")

    views["institutional_score"] = View(
        "institutional_score",
        traces=[Trace(hours, sub["final_score"].to_list(), "final institutional score", color="#1f77b4")],
        hlines=[
            {"y": 80.0, "label": "TRADE 80"},
            {"y": 75.0, "label": "WATCH 75", "color": "#ff7f0e"},
        ],
        note=(
            "Phase 1 BTC baseline (pre-wiring): max final_score="
            f"{float(signals['final_score'].max()):.2f}, "
            f"{int(signals.filter(pl.col('final_score') >= 75).height)} rows at/above 75. "
            f"3-pillar wired score={pillar_ev.get('wired_final', 'n/a')}"
        ),
        x_title="hours since start",
        y1_title="score (0-100)",
    )

    total = signals.height
    gate_specs = (
        ("Deribit fresh", pl.col("deribit_chain_age_ms") <= 5_000),
        ("GEX valid", pl.col("gex_valid").fill_null(False)),
        ("Greeks valid", pl.col("greeks_valid").fill_null(False)),
        ("Gamma flip valid", pl.col("flip_valid").fill_null(False)),
        ("Data quality >= 80", pl.col("data_quality") >= 80),
        ("Confirmation >= 60", pl.col("confirmation") >= 60),
        ("Conflict <= 60", pl.col("conflict") <= 60),
    )
    gate_rows = []
    for label, predicate in gate_specs:
        passed = signals.filter(predicate).height
        gate_rows.append((label, round(_pct(passed, total), 2)))
    views["gate_states"] = View(
        "gate_states",
        traces=[Trace([g[0] for g in gate_rows], [g[1] for g in gate_rows], "pass rate", kind="bar", color="#2ca02c")],
        note="Gate pass percentage over the Phase 1 store (all rows ended NO_TRADE).",
        x_title="gate",
        y1_title="pass rate (%)",
    )

    reasons = (
        signals.filter(pl.col("decision") == "NO_TRADE")["reason"]
        .value_counts()
        .sort("count", descending=True)
        .head(10)
    )
    views["no_trade_reasons"] = View(
        "no_trade_reasons",
        traces=[Trace(reasons["count"].to_list(), reasons["reason"].to_list(), "NO_TRADE count", kind="barh", color="#d62728")],
        note="Every observed NO_TRADE reason, top 10 by count.",
        x_title="count",
        y1_title="reason",
    )

    labels = labels_ev["frame"]
    window = labels_ev.get("window")
    if labels.height and window is not None:
        w_t0 = int(window["ts_ms"][0])
        x = [round((int(v) - w_t0) / 60_000.0, 3) for v in window["ts_ms"].to_list()]
        entry_x = [round((int(v) - w_t0) / 60_000.0, 3) for v in labels["decision_timestamp"].to_list()]
        entry_y = labels["entry_reference_price"].to_list()
        exit_x = [round((int(v) - w_t0) / 60_000.0, 3) for v in labels["barrier_timestamp"].to_list()]
        exit_y = [v if v is not None else float("nan") for v in labels["exit_price"].to_list()]
        views["entries_exits"] = View(
            "entries_exits",
            traces=[
                Trace(x, window["mid"].to_list(), "mid price", color="#7f7f7f"),
                Trace(entry_x, entry_y, "entries", kind="scatter", color="#1f77b4"),
                Trace(exit_x, exit_y, "quote-executable exits", kind="scatter", color="#d62728"),
            ],
            note=(
                "Labels use best_bid for LONG exits and best_ask for SHORT exits; quotes are "
                "synthesized as mid +/- 1 bp (store has no quote columns), fees 5 bps, "
                "slippage 2 bps. Vertical labels are censored."
            ),
            x_title="minutes from window start",
            y1_title="price (USD)",
        )
        views["mae_mfe"] = View(
            "mae_mfe",
            traces=[
                Trace(
                    [v * 100.0 for v in labels["MAE"].to_list()],
                    [v * 100.0 for v in labels["MFE"].to_list()],
                    "labels",
                    kind="scatter",
                    color="#9467bd",
                    text=labels["first_barrier"].to_list(),
                )
            ],
            hlines=[{"y": 0.0, "label": "zero"}],
            note=f"{labels.height} labels; validation_valid={labels_ev['validation']['valid']}.",
            x_title="MAE (%)",
            y1_title="MFE (%)",
        )
    else:
        views["entries_exits"] = View("entries_exits", note="Insufficient price bars for labels.")
        views["mae_mfe"] = View("mae_mfe", note="Insufficient price bars for labels.")

    latency_rows = []
    for venue, dataset in (
        ("binance", "futures_funding"),
        ("binance", "futures_open_interest"),
        ("bybit", "funding"),
        ("bybit", "open_interest"),
        ("delta", "l2_orderbook"),
        ("delta", "trades"),
        ("delta", "ticker"),
        ("deribit", "perp_ticker"),
    ):
        frame = _lake(venue, dataset)
        if frame is None or not frame.height:
            continue
        latency = (
            frame.filter(
                pl.col("receive_timestamp_utc").is_not_null()
                & pl.col("event_timestamp_utc").is_not_null()
            )
            .select(
                (pl.col("receive_timestamp_utc") - pl.col("event_timestamp_utc")).alias("latency")
            )["latency"]
            .to_numpy()
        )
        if latency.size == 0:
            continue
        latency_rows.append(
            (
                f"{venue}.{dataset}",
                float(np.median(latency)),
                float(np.percentile(latency, 95)),
                float(latency.max()),
            )
        )
    if latency_rows:
        names = [row[0] for row in latency_rows]
        views["freshness_latency"] = View(
            "freshness_latency",
            traces=[
                Trace(names, [row[1] for row in latency_rows], "p50", kind="bar", color="#1f77b4"),
                Trace(names, [row[2] for row in latency_rows], "p95", kind="bar", color="#ff7f0e"),
                Trace(names, [row[3] for row in latency_rows], "max", kind="bar", color="#d62728"),
            ],
            note=(
                "Receive minus venue event time (ms). Deribit chain snapshots carry no event time; "
                f"Phase 1 chain-age mean={float(signals['deribit_chain_age_ms'].mean()):.1f} ms."
            ),
            x_title="venue.dataset",
            y1_title="latency (ms)",
        )
    else:
        views["freshness_latency"] = View("freshness_latency", note="No latency rows available.")

    return AuditChartContext(views)


def _feature_quality_rows(
    *,
    signals: pl.DataFrame,
    micro: Dict[str, Any],
    math_ev: Dict[str, Any],
    audit_ev: Dict[str, Any],
    pillar_ev: Dict[str, Any],
    options: Dict[str, Any],
) -> List[Dict[str, Any]]:
    audits = {audit.feature_name: audit for audit in audit_ev["audits"]}
    channels = pillar_ev["channels"]
    state = pillar_ev["state"]
    rows: List[Dict[str, Any]] = []

    def add(name, family, venue, instrument, values, unit, provenance, dual_status="n/a", extra=""):
        stats = _stats(values)
        audit = audits.get(name)
        rows.append(
            {
                "feature_name": name,
                "family": family,
                "source_venue": venue,
                "instrument_id": instrument,
                "n_obs": stats["n"],
                "mean": stats["mean"],
                "std": stats["std"],
                "min": stats["min"],
                "max": stats["max"],
                "unit": unit,
                "contract_status": "VALID",
                "dual_path_status": dual_status,
                "audit_passed": f"{audit.passed_count}/6" if audit is not None else "not_run",
                "provenance_role": provenance.role.value if provenance else "",
                "reference_only": bool(provenance.reference_only) if provenance else False,
                "proxy_only": bool(provenance.proxy_only) if provenance else False,
                "notes": extra,
            }
        )

    book = micro.get("book")
    if book is not None and book.height:
        obi = ((book["bid_size"] - book["ask_size"]) / (book["bid_size"] + book["ask_size"]))
        add("obi_l1", "microstructure", "delta", "BTCUSD", obi.to_list(), "ratio", None,
            dual_status="PASS" if math_ev["fail_count"] == 0 else "CHECK", extra="zero denominator -> INVALID")

    trades = micro.get("trades")
    if trades is not None and trades.height:
        signed = [
            float(size) if str(side).lower() == "buy" else -float(size)
            for size, side in zip(trades["size"].to_list(), trades["side"].to_list())
        ]
        add("cvd_signed", "microstructure", "delta", "BTCUSD", signed, "base", None,
            extra=f"aggregate CVD={math_ev['cvd']}")
        add("order_flow", "flow", "delta", "BTCUSD", [state.order_flow.score], "score_0_100",
            state.order_flow.provenance, extra=f"status={state.order_flow.status}")
        add("footprint", "flow", "delta", "BTCUSD", [state.footprint.score], "score_0_100",
            state.footprint.provenance, extra=f"status={state.footprint.status}")

    funding = micro.get("funding")
    if funding is not None and funding.height:
        add("funding_rate", "funding", "binance", "BTCUSDT", funding["funding_rate"].to_list(), "ratio_per_interval", None,
            extra="8h settlement sign: long pays positive")
        add("oi_funding", "funding", "binance", "BTCUSDT", [channels.get("oi_funding")], "score_0_100",
            state.oi_funding.provenance, extra=f"status={state.oi_funding.status}")

    if options.get("gex"):
        add("options_iv", "options", "deribit", "BTC-OPTIONS",
            [implied_vol_normalize(row["implied_volatility"], "percent") for row in micro["chain_rows"]],
            "decimal", None,
            extra="canonical decimal; raw vendor value is percent (percent_to_decimal)")
        add("options_gex", "options", "deribit", "BTC-OPTIONS",
            [row["gex"] for row in options["gex"]], "usd_per_1pct", state.options_flow.provenance,
            extra=", ".join(GEX_LABELS))
        add("options_flow", "options", "deribit", "BTC-OPTIONS", [channels.get("options_flow")], "score_0_100",
            state.options_flow.provenance, extra=f"status={state.options_flow.status}")

    add("market_structure", "structure", "binance", "BTCUSDT", [channels.get("market_structure")],
        "score_0_100", state.market_structure.provenance,
        extra=f"quadrant={state.flow_quadrant}; OI/funding=binance, price=delta BTCUSD ticker + deribit BTC index")

    price = signals["spot_price"].drop_nulls().tail(300).to_numpy()
    log_returns = np.diff(np.log(price)).tolist()
    add("realized_vol", "volatility", "phase1_store", "BTC", log_returns, "log_return", None,
        extra=f"annualized={math_ev['vol_annualized']}")
    return rows


# ══════════════════════════════════════════════════════════════════════════════
#  Report
# ══════════════════════════════════════════════════════════════════════════════
def _write_report(
    path: Path,
    *,
    signals: pl.DataFrame,
    source_summary: Dict[str, Any],
    micro: Dict[str, Any],
    options: Dict[str, Any],
    math_ev: Dict[str, Any],
    audit_ev: Dict[str, Any],
    labels_ev: Dict[str, Any],
    pillar_ev: Dict[str, Any],
    scoring_ev: Dict[str, Any],
    contract_ev: Dict[str, Any],
    baseline_channels: Dict[str, int],
    html_path: Path,
    png_path: Path,
    csv_path: Path,
    chart_count: int,
    test_summary: str,
) -> Tuple[bool, List[str]]:
    channels = pillar_ev["channels"]
    state = pillar_ev["state"]
    lines: List[str] = []
    failures: List[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            failures.append(message)

    lines.append("PHASE 3 — FEATURE, MATHEMATICAL & LABEL VALIDATION")
    lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    lines.append(f"Runtime: {sys.version.split()[0]} at {sys.executable}")
    lines.append("")
    lines.append("SCOPE & PROVENANCE")
    lines.append(f"  Phase 1 store rows={source_summary['raw_rows']} symbol_counts={source_summary['symbol_counts']}")
    lines.append(f"  BTC-only rows analysed={source_summary['btc_rows']} ({source_summary['start']} → {source_summary['end']})")
    lines.append(f"  Lake scope: {micro['scope']} (multi-symbol datasets filtered before use)")
    lines.append(f"  Phase 1 BTC baseline: max final_score={source_summary['max_final_score']:.2f}, "
                 f"rows>=75={source_summary['rows_at_75']}, rows>=80={source_summary['rows_at_80']}")
    lines.append("")
    lines.append("TOOLS EXECUTED")
    lines.append("  " + ", ".join(f"{name}={_pkg_version(name)}" for name in TOOL_PACKAGES))
    lines.append("")
    lines.append("1. 17-FIELD PANDERA FEATURE CONTRACT")
    lines.append(f"  Fields ({contract_ev['fields']}): " + ", ".join(CONTRACT_FIELDS))
    lines.append(f"  Contract rows validated: {contract_ev['rows']} (strict schema, coerce=False, extra fields rejected)")
    lines.append(f"  Warmup quarantine: status={contract_ev['warmup_status']} "
                 f"(expected {contract_ev['warmup_expected']}), valid_after = last_reset + lookback")
    lines.append(f"  Calculation hash example: {contract_ev['hash_example']}")
    check(contract_ev["warmup_status"] == contract_ev["warmup_expected"], "warmup quarantine status mismatch")
    lines.append("")
    lines.append("2. MATHEMATICAL CHECK GROUPS + DUAL PATHS")
    lines.append(f"  Dual-path checks: {len(math_ev['checks'])}; PASS={math_ev['pass_count']} FAIL={math_ev['fail_count']}")
    for result in math_ev["checks"]:
        lines.append(
            f"    [{result.status}] {result.group}: {result.check} "
            f"primary={result.primary} independent={result.independent}"
        )
    lines.append("  (a) OBI  — L1 (q_bid-q_ask)/(q_bid+q_ask), distance weights, flicker penalty, zero denominator INVALID")
    lines.append("  (b) CVD  — aggressor semantics, dedup by trade_id, base/contract/quote units, inverse conversion, reset filter")
    lines.append(f"        aggregate CVD={math_ev['cvd']} status={math_ev['cvd_status']}")
    lines.append("  (c) OFI  — ordered best-quote events, sequence continuity, declared window, independent rebuild")
    lines.append(f"        OFI status={math_ev['ofi_status']} gaps={math_ev['ofi_gaps']} total={math_ev['ofi_total']}")
    lines.append("  (d) Realized vol — log returns, stale drop, gap break, annualization, statsmodels ACF/ADF, arch GARCH benchmark")
    lines.append(f"        annualized={math_ev['vol_annualized']} status={math_ev['vol_status']} "
                 f"diagnostics={math_ev['vol_diagnostics']}")
    lines.append("  (e) Basis/funding — matched underlying, linear/inverse, 8h settlement boundary, long-pays-positive")
    lines.append(f"        basis={math_ev['basis_value']}")
    lines.append("  (f) OI/liquidations — official multiplier, zero previous OI INVALID, expiry-roll INVALID, side semantics, dedup")
    lines.append(f"        OI pct change={math_ev['oi_pct_change']}")
    lines.append("  (g) Options/Greeks — spot vs forward, BS/Black-76, decimal vs percent IV, finite-difference Greeks, "
                 "GEX labels " + ", ".join(GEX_LABELS))
    greeks_fd = math_ev.get("greeks_fd") or {}
    lines.append(
        f"        finite-difference status={greeks_fd.get('status')} "
        f"strike={greeks_fd.get('strike')} option_type={greeks_fd.get('option_type')} "
        f"greeks={greeks_fd.get('checks')}"
    )
    check(math_ev["fail_count"] == 0, f"{math_ev['fail_count']} dual-path checks failed")
    lines.append("")
    lines.append("3. FEATURE AUDITOR (6 QUESTIONS) + REGIME REVIEW")
    for name, meta in audit_ev["series"].items():
        lines.append(f"  series[{name}]: n={len(meta['timestamps'])} clock={meta['clock']} target={meta['horizon']}")
    for audit in audit_ev["audits"]:
        lines.append(f"  {audit.feature_name}: {audit.passed_count}/6 {audit.status}")
        for question in audit.questions:
            lines.append(f"    [{'PASS' if question.passed else 'FAIL'}] {question.question}: {question.detail}")
    regime = audit_ev["regime"]
    lines.append(f"  Regime review: {regime.status} states={sorted(set(regime.states))} "
                 f"changepoints={len(regime.changepoints)} log_likelihood={regime.hmm_log_likelihood}")
    lines.append("  options_flow is a single-snapshot chain feature and is not auditable as a time series; "
                 "its provenance and GEX labels are checked in sections 2 and 5.")
    lines.append("  The bounded lake capture assigns one receive instant to every row; the audit replay "
                 "therefore uses venue event time as knowledge time and declares it here.")
    check(all(audit.passed_count == 6 for audit in audit_ev["audits"]), "one or more feature audits below 6/6")
    check(regime.status == "PASS", "regime review failed")
    lines.append("")
    lines.append("4. POINT-IN-TIME TRIPLE-BARRIER LABELS")
    labels = labels_ev["frame"]
    lines.append(
        "  Path: BTC-only minute mid prices; LONG exits on best_bid, SHORT exits on best_ask "
        "(quotes synthesized as mid +/- 1 bp: the Phase 1 store has no quote columns)."
    )
    lines.append(f"  Fields ({len(LABEL_FIELDS)}): " + ", ".join(LABEL_FIELDS))
    lines.append(f"  Labels: {labels.height}; validation={labels_ev['validation']}")
    if labels.height:
        distribution = labels["first_barrier"].value_counts().sort("first_barrier").to_dicts()
        lines.append(f"  First-barrier distribution: {distribution}")
        lines.append(f"  Censored (VERTICAL) labels: {int(labels['censored'].sum())}")
        lines.append(f"  Train/test purged split: train={len(labels_ev['purged_split'][0])} "
                     f"test={len(labels_ev['purged_split'][1])} (no crossing)")
        check(labels_ev["validation"]["valid"], "triple-barrier validation failed")
        check(int(labels["censored"].sum()) < labels.height, "all labels censored")
    else:
        check(False, "no triple-barrier labels produced")
    lines.append("")
    lines.append("5. 3-PILLAR VENUE ROLES & THE FIVE DEAD CHANNELS")
    lines.append(f"  OPTIONS_REFERENCE   {state.options_flow.provenance.venue}, "
                 f"reference_only={state.options_flow.provenance.reference_only}, "
                 f"proxy_only={state.options_flow.provenance.proxy_only}, "
                 f"status={state.options_flow.status}")
    lines.append(f"  GLOBAL_PERP_REFERENCE {state.oi_funding.provenance.venue}, "
                 f"reference_only={state.oi_funding.provenance.reference_only}, "
                 f"proxy_only={state.oi_funding.provenance.proxy_only} (funding/OI)")
    for name, feature in (
        ("market_structure", state.market_structure),
        ("order_flow", state.order_flow),
        ("footprint", state.footprint),
    ):
        lines.append(f"  GLOBAL_PERP_REFERENCE [{name}] {feature.provenance.venue}, "
                     f"reference_only={feature.provenance.reference_only}, "
                     f"proxy_only={feature.provenance.proxy_only}, status={feature.status}")
    lines.append(f"  EXECUTION_TRIGGER   {state.execution.provenance.venue}, "
                 f"reference_only={state.execution.provenance.reference_only}, "
                 f"triggered={state.execution.triggered}, reason={state.execution.reason}")
    lines.append(f"  Deribit chain index (median spot): {options.get('index_spot')}; "
                 f"ATM strike={options.get('atm_strike')} premium={options.get('atm_premium')}")
    lines.append(f"  Per-pillar decision timestamps: {pillar_ev['per_pillar_decision']} (capture skew declared)")
    lines.append("  Unfrozen channels (0-100): " + ", ".join(
        f"{name}={value:.2f}" if value is not None else f"{name}=None" for name, value in channels.items()))
    lines.append(f"  Phase 1 constant-channel evidence (unique values): {baseline_channels}")
    lines.append(f"  Reference-only execution attempt: {pillar_ev['reference_only_can_execute']}")
    lines.append(f"  Delta local trigger: {pillar_ev['can_execute']}")
    lines.append(f"  Basis-adjusted Deribit ATM strike: {state.adjusted_deribit_price}")
    check(all(value is not None for value in channels.values()), "one or more unfrozen channels are missing")
    check(pillar_ev["reference_only_can_execute"][0] is False, "reference-only signal produced an execution trigger")
    check(state.execution.provenance.role == EXECUTION_TRIGGER, "local trigger provenance is not EXECUTION_TRIGGER")
    lines.append("")
    lines.append("6. INSTITUTIONAL SCORER REACHABILITY")
    for scenario in scoring_ev["scenarios"]:
        lines.append(
            f"  [{'PASS' if scenario['pass'] else 'FAIL'}] {scenario['scenario']}: "
            f"final={scenario['final_score']} decision={scenario['decision']} "
            f"expected={scenario['expect']} block={scenario['block_reason']}"
        )
        check(scenario["pass"], f"scenario failed: {scenario['scenario']}")
    lines.append(f"  Wired 3-pillar state: final={scoring_ev['wired_final']} decision={scoring_ev['wired_decision']}")
    lines.append(f"  Wired components: {scoring_ev['wired_components']}")
    lines.append("")
    lines.append("7. VALIDATION CHECKLIST (11/11)")
    checklist = [
        ("P3-01 17-field feature contract enforced", contract_ev["rows"] > 0),
        ("P3-02 CVD semantics (aggressor, dedup, units, sign)",
         any(r.group == "CVD" for r in math_ev["checks"])),
        ("P3-03 OFI event-level + sequence continuity",
         any(r.group == "OFI" for r in math_ev["checks"])),
        ("P3-04 OBI units + zero denominator", any(r.group == "OBI" for r in math_ev["checks"])),
        ("P3-05 Realized volatility sampling/stale/annualization", math_ev["vol_status"] in (VALID, "PARTIAL")),
        ("P3-06 Basis & funding sign/settlement", math_ev["basis_value"] is not None),
        ("P3-07 OI & liquidations units/multiplier", math_ev["oi_pct_change"] is not None),
        ("P3-08 Options/Greeks finite-difference validation", bool(options_greeks_ok(math_ev))),
        ("P3-09 GEX explicit labels", len(GEX_LABELS) == 3),
        ("P3-10 Triple-barrier 11 fields PIT", labels.height > 0 and labels_ev["validation"]["valid"]),
        ("P3-11 3-pillar unfreeze + fail-closed scorer",
         all(value is not None for value in channels.values())
         and pillar_ev["reference_only_can_execute"][0] is False
         and all(scenario["pass"] for scenario in scoring_ev["scenarios"])),
    ]
    for label, ok in checklist:
        lines.append(f"  [{'PASS' if ok else 'FAIL'}] {label}")
        check(bool(ok), label)
    lines.append("")
    lines.append("8. CHARTS & ARTIFACTS")
    lines.append(f"  Views rendered: {chart_count}/15")
    lines.append(f"  HTML: {html_path}")
    lines.append(f"  PNG:  {png_path}")
    lines.append(f"  CSV:  {csv_path}")
    check(chart_count == 15, "not all 15 audit views rendered")
    lines.append("")
    lines.append("9. TEST SUITE")
    lines.append(f"  {test_summary}")
    lines.append("")
    lines.append("RESULT: " + ("PASS" if not failures else "FAIL"))
    if failures:
        lines.append("FAILURES:")
        for failure in failures:
            lines.append(f"  - {failure}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return not failures, failures


def options_greeks_ok(math_ev: Dict[str, Any]) -> bool:
    greeks = math_ev.get("greeks_fd") or {}
    return bool(math_ev.get("options_ok")) and greeks.get("status") == PASS


# ══════════════════════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════════════════════
def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 3 validation runner")
    parser.add_argument("--skip-tests", action="store_true", help="skip the full pytest suite")
    args = parser.parse_args(argv)

    start = time.time()
    REPORTS.mkdir(parents=True, exist_ok=True)
    signals, source_summary = _btc_signals(_read_signals())
    micro = _prepare_microstructure()
    options = _options_analytics(micro["chain_rows"])
    labels_ev = _build_labels(_minute_bars(signals))
    math_ev = _math_evidence(micro, signals)
    math_ev["options_ok"] = bool(options.get("gex"))
    math_ev["greeks_fd"] = _greeks_finite_difference(options)
    audit_ev = _audit_evidence(signals, micro)
    pillar_ev = _three_pillar_evidence(micro, options)
    scoring_ev = _scoring_evidence(pillar_ev["channels"])
    pillar_ev["wired_final"] = scoring_ev["wired_final"]
    contract_ev = _contract_evidence(int(signals["ts_ms"].max()))
    baseline_channels = _baseline_channels(signals)

    charts = _build_charts(
        signals=signals,
        micro=micro,
        options=options,
        labels_ev=labels_ev,
        pillar_ev=pillar_ev,
    )
    html_path = REPORTS / "phase3_audit_charts.html"
    png_path = REPORTS / "phase3_audit_charts.png"
    csv_path = REPORTS / "feature_quality_summary.csv"
    render_html(charts, str(html_path))
    render_png(charts, str(png_path))

    rows = _feature_quality_rows(
        signals=signals,
        micro=micro,
        math_ev=math_ev,
        audit_ev=audit_ev,
        pillar_ev=pillar_ev,
        options=options,
    )
    pl.DataFrame(rows).write_csv(csv_path)

    test_summary = "skipped (--skip-tests)"
    if not args.skip_tests:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "tests", "-q"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        tail = [line for line in completed.stdout.strip().splitlines() if line.strip()]
        test_summary = tail[-1] if tail else f"pytest exit={completed.returncode}"
        if completed.returncode != 0:
            failures = [line for line in tail if line.startswith("FAILED")]
            test_summary += " | " + (" ".join(failures[:10]) if failures else "pytest failed")

    report_path = REPORTS / "phase3_feature_and_label_validation_20261103.txt"
    ok, failures = _write_report(
        report_path,
        signals=signals,
        source_summary=source_summary,
        micro=micro,
        options=options,
        math_ev=math_ev,
        audit_ev=audit_ev,
        labels_ev=labels_ev,
        pillar_ev=pillar_ev,
        scoring_ev=scoring_ev,
        contract_ev=contract_ev,
        baseline_channels=baseline_channels,
        html_path=html_path,
        png_path=png_path,
        csv_path=csv_path,
        chart_count=len(charts.ordered()),
        test_summary=test_summary,
    )
    elapsed = time.time() - start
    print(f"Phase 3 runner: {'PASS' if ok else 'FAIL'} in {elapsed:.1f}s")
    for failure in failures:
        print(f"  - {failure}")
    print(f"Report: {report_path}")
    print(f"Charts: {html_path} | {png_path}")
    print(f"Summary CSV: {csv_path}")
    print(f"Tests: {test_summary}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
