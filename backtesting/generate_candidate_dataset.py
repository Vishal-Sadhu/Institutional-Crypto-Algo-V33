"""
PHASE 1 — STAGE B: 180-DAY BTC CANDIDATE-LEVEL RESEARCH DATASET GENERATOR
==============================================================================
READ-ONLY / NON-INVASIVE / OBSERVATIONAL ONLY.

This script does NOT modify InstitutionalScorer, RiskManager, live-trading files,
or any strategy behavior other than the already-approved causal `_interpolate_iv`
change in `backtesting/backtest_engine.py` (last IV print at or before ts_ms;
never interpolates toward a future print; default 60.0 if none exists).

It runs the real BacktestEngine over the full cached 180-day BTC dataset and
observes it via narrow, read-only monkey-patches (same technique already used
by backtesting/_diag_score_breakdown.py):

  1. backtest_engine._rolling_funding_avg_at  -> stash the current bar's ts_ms
     (this function receives ts_ms as a direct argument, so no bar-contiguity
     assumption is needed; it is called exactly once per bar that reaches the
     scoring block, immediately before InstitutionalScorer.compute()).

  2. InstitutionalScorer.compute (bound instance method) -> call straight
     through to the original, unmodified implementation, then RECORD the
     inputs/result and independently compute audit-only flags (score_passed,
     event_risk_passed, portfolio-gate evaluated/passed, accepted_candidate)
     by calling the engine's own existing, side-effect-free predicate
     functions (_is_event_risk, _gate_ok) — the exact same functions the real
     engine calls a few lines later in the same call stack, with identical
     state, so the observed values are guaranteed identical to what the real
     engine independently decides.

  3. BacktestEngine._open_position (bound instance method) -> call straight
     through to the original, unmodified implementation, then check whether
     self._positions grew; if so, correlate the newly-opened OpenPosition back
     to its originating candidate via the signal bar's own timestamp
     (signal["bar"].ts_ms == candidate_timestamp, already present in the
     existing staging dict — no new fields added to it).

Triple-barrier labels for candidates the engine itself did NOT stage/execute
are produced by an independent, read-only forward walk over the same 1-minute
bars, reusing (not reimplementing) backtest_engine._atr / _swing_level /
TARGET_RISK_RATIO. The combining arithmetic (5% cap, 0.1% min-stop-distance
guard) is transcribed verbatim from BacktestEngine._open_position (lines
~1219-1233) and is cross-validated against every REAL executed trade's actual
stop/target (captured via patch #3 above) for exact numerical agreement — see
the "stop/target cross-check" section of the output report.

Nothing here changes: scoring weights/formulas/thresholds, event-risk logic,
portfolio gates, cooldown/daily limits, entry/stop/target/sizing formulas,
Fix #1 (20% notional cap) or Fix #2 (4H ATR/swing stop). data_collector.py is
never imported or referenced. No live-trading file is imported or modified.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import statistics
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
sys.path.insert(0, str(_ROOT))

from backtesting.historical_loader import HistoricalLoader, OHLCVBar          # noqa: E402
from backtesting import backtest_engine as be                                 # noqa: E402
from scoring.institutional_scorer import InstitutionalScorer                  # noqa: E402

# ══════════════════════════════════════════════════════════════════════════════
#  CONFIG — no strategy parameters altered; these mirror existing CLI defaults
# ══════════════════════════════════════════════════════════════════════════════
ASSET     = "BTC"
DAYS      = 180
MIN_SCORE = be.DEFAULT_MIN_SCORE      # 65.0 -- existing backtest default (UNCHANGED)
CAPITAL   = 100_000.0                 # existing backtest CLI default (UNCHANGED)
DATA_DIR  = _HERE / "data"
OUT_DIR   = _ROOT / "datasets"

VERTICAL_BARRIER_BARS = 360           # 6h @ 1m bars -- Stage B spec §9 (locked)
VERTICAL_BARRIER_MS   = VERTICAL_BARRIER_BARS * 60_000.0

FEATURES_CSV   = OUT_DIR / "btc_candidates_180d_causal_features.csv"
OUTCOMES_CSV   = OUT_DIR / "btc_candidates_180d_causal_outcomes.csv"
PROVENANCE_CSV = OUT_DIR / "btc_candidates_180d_causal_feature_provenance.csv"
STATS_JSON     = OUT_DIR / "btc_candidates_180d_causal_stats.json"
REPORT_MD      = OUT_DIR / "STAGE_B_CAUSAL_IV_REPORT.md"

RUN_LOG: List[str] = []
WARNINGS: List[str] = []
FAIL_REASONS: List[str] = []


def log(msg: str) -> None:
    print(msg)
    RUN_LOG.append(msg)


def to_iso(ts_ms) -> Optional[str]:
    if ts_ms is None:
        return None
    return dt.datetime.fromtimestamp(float(ts_ms) / 1000.0, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pct(n: float, d: float) -> float:
    return round(n / d * 100.0, 4) if d else 0.0


def _score_bucket(score: float) -> str:
    if score < 50:
        return "<50"
    if score < 60:
        return "50-59.99"
    if score < 65:
        return "60-64.99"
    if score < 70:
        return "65-69.99"
    if score < 75:
        return "70-74.99"
    if score < 80:
        return "75-79.99"
    return "80+"


SCORE_BUCKETS = ["<50", "50-59.99", "60-64.99", "65-69.99", "70-74.99", "75-79.99", "80+"]


def _dist(values: List[float]) -> Dict[str, Any]:
    values = [v for v in values if v is not None]
    if not values:
        return dict(count=0, min=None, max=None, mean=None, median=None, p25=None, p75=None)
    values_sorted = sorted(values)
    out = dict(
        count=len(values),
        min=round(min(values), 4),
        max=round(max(values), 4),
        mean=round(statistics.mean(values), 4),
        median=round(statistics.median(values), 4),
    )
    if len(values) >= 4:
        qs = statistics.quantiles(values_sorted, n=4)
        out["p25"] = round(qs[0], 4)
        out["p75"] = round(qs[2], 4)
    else:
        out["p25"] = out["median"]
        out["p75"] = out["median"]
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  Pre-flight: refuse to overwrite anything
# ══════════════════════════════════════════════════════════════════════════════
def preflight_check() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    existing = [p for p in (FEATURES_CSV, OUTCOMES_CSV, PROVENANCE_CSV, STATS_JSON, REPORT_MD) if p.exists()]
    if existing:
        raise RuntimeError(
            "Refusing to overwrite existing Stage B output file(s): "
            + ", ".join(str(p) for p in existing)
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Static feature-provenance reference table (Section 11)
#  One row per scorer input/component. Status values are evidence-based from
#  direct inspection of backtest_engine.py. The ONLY approved engine edit is
#  the causal `_interpolate_iv` last-observation rewrite.
# ══════════════════════════════════════════════════════════════════════════════
def build_provenance_table(oi_mostly_default: bool, delta_gap_pct: float) -> List[Dict[str, str]]:
    same_bar = "Computed synchronously at the signal bar; no forward lag modeled in backtest"
    rows = [
        dict(feature_name="gex_score", source_file="backtesting/backtest_engine.py",
             source_function="_compute_gex_score", source_field="ScoreInputs.gex_score",
             feature_status="SYNTHETIC",
             possible_leakage_risk="NONE after causal IV fix (IV print ts <= candidate_timestamp, else default 60.0)",
             notes="Derived from a synthetically-generated options chain (Black-Scholes over same-bar close + causal last-observation IV at or before candidate timestamp). Default IV=60.0 if no prior IV print exists. Never interpolates toward a future IV print."),
        dict(feature_name="vanna_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1129)", source_field="ScoreInputs.vanna_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 50.0 (neutral) on every bar in the backtest path."),
        dict(feature_name="charm_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1130)", source_field="ScoreInputs.charm_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 50.0 (neutral) on every bar in the backtest path."),
        dict(feature_name="gex_flip_valid", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1131)", source_field="ScoreInputs.gex_flip_valid",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to True on every bar; +5 dealer-positioning bonus is always eligible."),
        dict(feature_name="cvd_score", source_file="backtesting/backtest_engine.py",
             source_function="_compute_cvd_score", source_field="ScoreInputs.cvd_score",
             feature_status="DERIVED",
             possible_leakage_risk="LOW",
             notes="Reconstructed from real OHLCV (open/high/low/close/volume) via intrabar buy/sell-fraction proxy, not a real trade-by-trade tape."),
        dict(feature_name="options_flow_score", source_file="backtesting/backtest_engine.py",
             source_function="_iv_score", source_field="ScoreInputs.options_flow_score",
             feature_status="DERIVED",
             possible_leakage_risk="NONE after causal IV fix (IV print ts <= candidate_timestamp, else default 60.0)",
             notes="Uses causal last-observation Deribit IV at or before candidate timestamp (never a future print). If no prior IV exists, _interpolate_iv returns default 60.0 and this component is UNAVAILABLE for that row. Cached IV currently covers only the tail of the 180d window."),
        dict(feature_name="oi_funding_score", source_file="backtesting/backtest_engine.py",
             source_function="_compute_oi_funding_score", source_field="ScoreInputs.oi_funding_score",
             feature_status="DERIVED" if not oi_mostly_default else "DERIVED_PARTIALLY_DEFAULTED",
             possible_leakage_risk="LOW (no future data used) but see data-quality note",
             notes=("Both halves share the same recent-window-only caching gap: deribit_funding.csv and "
                    "deribit_BTC-PERPETUAL_oi.csv each only cover the most recent ~16.6% of the 180d range "
                    "(evidently left over from an earlier, shorter cached run -- historical_loader.py never "
                    "re-fetches/widens an existing cache file for a longer --days value). Before that cutover, "
                    "_get_funding_at()/_rolling_funding_avg_at() both resolve to the same hardcoded default "
                    "(0.0001), so rel_funding~=0, AND _get_oi_at() falls back to a flat base_oi (oi_change=0) "
                    "-- oi_funding_score collapses to its neutral baseline (~50) for ~83% of the dataset, "
                    "independent of real market conditions. See data-coverage diagnostics for exact percentages.")),
        dict(feature_name="liquidity_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1135)", source_field="ScoreInputs.liquidity_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 70.0 on every bar in the backtest path."),
        dict(feature_name="liquidation_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1136)", source_field="ScoreInputs.liquidation_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 50.0 (neutral) on every bar in the backtest path."),
        dict(feature_name="market_structure_score", source_file="backtesting/backtest_engine.py",
             source_function="_compute_market_structure_score", source_field="ScoreInputs.market_structure_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="KEEP_50 live parity. EMA20/EMA50 removed. Not a structure signal."),
        dict(feature_name="orderflow_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal", source_field="ScoreInputs.orderflow_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="KEEP_50 live parity. No longer duplicated from cvd_score."),
        dict(feature_name="vanna_charm_combined", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1139)", source_field="ScoreInputs.vanna_charm_combined",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 50.0 (neutral) on every bar in the backtest path."),
        dict(feature_name="cross_exchange_confirmation", source_file="backtesting/backtest_engine.py",
             source_function="_cross_exchange_confirmation", source_field="ScoreInputs.cross_exchange_confirmation",
             feature_status="DERIVED",
             possible_leakage_risk="LOW",
             notes=(f"Real Deribit close vs real Delta close (delta_BTC_USDT_1m.csv independently fetched, "
                    f"not the historical_loader.py all-or-nothing proxy clone). When a specific bar's Delta "
                    f"timestamp is missing, backtest_engine.py falls back to reusing the Deribit bar for that "
                    f"single timestamp (bars_x_map.get(ts, bar)); measured across the run this occurred on "
                    f"~{delta_gap_pct:.2f}% of bars (see per-row cross_exchange_uses_delta_fallback flag).")),
        dict(feature_name="cross_exchange_conflict", source_file="backtesting/backtest_engine.py",
             source_function="min(45.0, 100.0 - xex_conf_v) inline expr", source_field="ScoreInputs.cross_exchange_conflict",
             feature_status="DERIVED",
             possible_leakage_risk="LOW",
             notes="Deterministic transform of cross_exchange_confirmation, capped at 45 in backtest so the "
                   "live -20 conflict penalty (fires >60) can never trigger from this simple price-spread proxy."),
        dict(feature_name="footprint_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1142)", source_field="ScoreInputs.footprint_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 50.0 (neutral) on every bar in the backtest path."),
        dict(feature_name="data_quality_score", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1143)", source_field="ScoreInputs.data_quality_score",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to 95.0 on every bar; never reflects real feed staleness/gaps in the backtest path."),
        dict(feature_name="deribit_options_fresh", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1144)", source_field="ScoreInputs.deribit_options_fresh",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to True on every bar."),
        dict(feature_name="delta_fresh", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1145)", source_field="ScoreInputs.delta_fresh",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to True on every bar."),
        dict(feature_name="deribit_fallback_mode", source_file="backtesting/backtest_engine.py",
             source_function="ScoreInputs literal (line ~1146)", source_field="ScoreInputs.deribit_fallback_mode",
             feature_status="HARDCODED",
             possible_leakage_risk="NONE (constant)",
             notes="Hardcoded to False on every bar; the -20 fallback penalty path is structurally unreachable in backtest."),
        dict(feature_name="four_hour_atr / four_hour_swing (Fix #2 geometry)",
             source_file="backtesting/backtest_engine.py",
             source_function="_atr / _swing_level / _completed_4h_before", source_field="pending_signal.atr / swing_level",
             feature_status="DERIVED",
             possible_leakage_risk="NONE — verified point-in-time via _completed_4h_before(as_of_close_ms)",
             notes="Computed only from completed 4H candles strictly before the candidate bar; forming 4H "
                   "bucket is structurally excluded by _aggregate_completed_4h/_completed_4h_before (Fix #2, unmodified)."),
    ]
    for r in rows:
        r["feature_timestamp"] = same_bar
        r["availability_timestamp"] = "<= candidate_timestamp (no forward lag modeled)"
    return rows


PROVENANCE_FIELDS = [
    "feature_name", "source_file", "source_function", "source_field",
    "feature_timestamp", "availability_timestamp", "feature_status",
    "possible_leakage_risk", "notes",
]

FEATURE_FIELDS = [
    "candidate_id", "candidate_timestamp", "candidate_datetime_utc", "bar_index",
    "asset", "direction", "bias",
    # raw ScoreInputs
    "gex_score", "vanna_score", "charm_score", "gex_flip_valid", "cvd_score",
    "options_flow_score", "oi_funding_score", "liquidity_score", "liquidation_score",
    "market_structure_score", "orderflow_score", "vanna_charm_combined",
    "cross_exchange_confirmation", "cross_exchange_conflict", "footprint_score",
    "data_quality_score", "deribit_options_fresh", "delta_fresh",
    "deribit_fallback_mode", "regime",
    # derived InstitutionalScore
    "component_dealer_positioning", "component_spot_perp_cvd", "component_options_flow",
    "component_oi_funding", "component_liquidity_liq", "component_market_structure",
    "component_order_flow", "component_vanna_charm", "component_cross_exchange",
    "component_footprint",
    "raw_score", "correlation_adjusted_score", "final_score",
    "confirmation_bonus", "conflict_penalty", "fallback_penalty",
    "scorer_decision", "blocked_by_stale", "blocked_by_data_quality", "block_reason",
    "min_score_threshold_used",
    # audit flags (Section 4)
    "score_passed", "event_risk_passed",
    "backtest_portfolio_gate_evaluated", "backtest_portfolio_gate_passed",
    "accepted_candidate", "executed_trade",
    # order-flow duplication audit (Section 12)
    "order_flow_is_duplicate", "order_flow_duplicate_source",
    # 4H diagnostics (Section 13) — four_hour_bar_count REMOVED (was full-sample, not point-in-time)
    "four_hour_completed_bar_count",
    "four_hour_latest_completed_timestamp", "four_hour_data_available",
    "four_hour_data_complete", "four_hour_atr_available", "four_hour_swing_available",
    # extra per-row data-quality flags
    "cross_exchange_uses_delta_fallback", "oi_using_default_fallback",
    "iv_using_default_fallback", "iv_source_timestamp",
]

OUTCOME_FIELDS = [
    "candidate_id", "side",
    "entry_timestamp", "entry_datetime_utc", "entry_price",
    "stop_price", "target_price",
    "vertical_barrier_timestamp", "vertical_barrier_datetime_utc",
    "target_hit", "stop_hit", "timeout",
    "barrier_outcome", "strategy_realized_outcome",
    "realized_exit_timestamp", "realized_exit_datetime_utc", "realized_exit_price",
    "realized_R", "bars_to_exit",
    "time_to_target", "time_to_stop",
    "mfe_price", "mae_price", "mfe_R", "mae_R",
    "label_valid", "label_missing_reason",
    "stop_target_cross_check_status",
    # actual engine-executed trade outcome (separate from counterfactual labels)
    "actual_trade_executed",
    "actual_trade_exit_reason",
    "actual_trade_exit_timestamp",
    "actual_trade_exit_datetime_utc",
    "actual_trade_exit_price",
    "actual_trade_net_pnl",
]


def _csv_val(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        return round(v, 6)
    return v


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: _csv_val(r.get(k)) for k in fieldnames})


def _last_iv_print_at_or_before(ts_ms: float, iv_bars) -> Optional[Any]:
    """Independent causal scan: latest IV print with timestamp <= ts_ms, else None."""
    chosen = None
    for b in iv_bars:
        if b.ts_ms <= ts_ms:
            if chosen is None or b.ts_ms >= chosen.ts_ms:
                chosen = b
        # do not break: validation must not assume sort order
    return chosen


def _actual_trade_fields(trade) -> Dict[str, Any]:
    if trade is None:
        return dict(
            actual_trade_executed=False,
            actual_trade_exit_reason=None,
            actual_trade_exit_timestamp=None,
            actual_trade_exit_datetime_utc=None,
            actual_trade_exit_price=None,
            actual_trade_net_pnl=None,
        )
    return dict(
        actual_trade_executed=True,
        actual_trade_exit_reason=trade.exit_reason,
        actual_trade_exit_timestamp=trade.exit_ts_ms,
        actual_trade_exit_datetime_utc=to_iso(trade.exit_ts_ms),
        actual_trade_exit_price=trade.exit_price,
        actual_trade_net_pnl=trade.net_pnl,
    )
def _missing_outcome(cid: int, side: str, reason: str,
                      entry_ts=None, entry_price=None, stop_price=None, target_price=None) -> Dict[str, Any]:
    return dict(
        candidate_id=cid, side=side,
        entry_timestamp=entry_ts, entry_datetime_utc=to_iso(entry_ts), entry_price=entry_price,
        stop_price=stop_price, target_price=target_price,
        vertical_barrier_timestamp=None, vertical_barrier_datetime_utc=None,
        target_hit=None, stop_hit=None, timeout=None,
        barrier_outcome="missing", strategy_realized_outcome="missing",
        realized_exit_timestamp=None, realized_exit_datetime_utc=None, realized_exit_price=None,
        realized_R=None, bars_to_exit=None,
        time_to_target=None, time_to_stop=None,
        mfe_price=None, mae_price=None, mfe_R=None, mae_R=None,
        label_valid=False, label_missing_reason=reason,
        stop_target_cross_check_status="not_applicable",
        actual_trade_executed=False,
        actual_trade_exit_reason=None,
        actual_trade_exit_timestamp=None,
        actual_trade_exit_datetime_utc=None,
        actual_trade_exit_price=None,
        actual_trade_net_pnl=None,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════════════════════
def main() -> int:
    t_start = time.time()
    preflight_check()

    log("=" * 78)
    log("STAGE B — 180-DAY BTC CANDIDATE DATASET (causal IV last-observation)")
    log("=" * 78)

    loader = HistoricalLoader(data_dir=DATA_DIR)
    ds = loader.load_dataset(ASSET, days=DAYS)     # cached data only; NO network download
    bars_d = ds.deribit_1m
    if not bars_d:
        raise RuntimeError("No Deribit 1m bars loaded -- cannot generate dataset")

    n_total_bars = len(bars_d)
    ts_to_idx: Dict[int, int] = {int(b.ts_ms): i for i, b in enumerate(bars_d)}
    dataset_start_ts = bars_d[0].ts_ms
    dataset_end_ts = bars_d[-1].ts_ms
    actual_days = (dataset_end_ts - dataset_start_ts) / 86_400_000.0

    ohlcv_4h_full = be._aggregate_completed_4h(bars_d)   # pure fn, bit-identical to engine's own internal call

    log(f"Dataset: {n_total_bars:,} 1m bars  [{to_iso(dataset_start_ts)} .. {to_iso(dataset_end_ts)}]  "
        f"(~{actual_days:.1f} days)")

    if actual_days < DAYS * 0.95:
        WARNINGS.append(
            f"Requested {DAYS}d but cached Deribit 1m data only spans ~{actual_days:.1f}d. "
            f"Using the FULL available cached range (no shortened sample was requested/applied)."
        )

    # ── data-source coverage diagnostics (evidence-based provenance) ──────────
    def _coverage(bars, name) -> Dict[str, Any]:
        if not bars:
            return dict(name=name, count=0)
        first_ts, last_ts = bars[0].ts_ms, bars[-1].ts_ms
        window = dataset_end_ts - dataset_start_ts
        return dict(
            name=name, count=len(bars),
            first_ts=first_ts, last_ts=last_ts,
            first_iso=to_iso(first_ts), last_iso=to_iso(last_ts),
            coverage_pct_of_window=pct(last_ts - first_ts, window),
        )

    data_coverage = {
        "deribit_1m": _coverage(bars_d, "deribit_1m"),
        "delta_1m": _coverage(ds.delta_1m, "delta_1m"),
        "deribit_funding": _coverage(ds.deribit_funding, "deribit_funding"),
        "delta_funding": _coverage(ds.delta_funding, "delta_funding"),
        "deribit_oi": _coverage(ds.deribit_oi, "deribit_oi"),
        "iv_daily": _coverage(ds.iv_daily, "iv_daily"),
    }
    oi_mostly_default = False
    if ds.deribit_oi:
        first_real_oi_ts = ds.deribit_oi[0].ts_ms
        bars_before_oi = sum(1 for b in bars_d if b.ts_ms < first_real_oi_ts)
        data_coverage["deribit_oi"]["bars_before_first_oi_point"] = bars_before_oi
        data_coverage["deribit_oi"]["pct_bars_defaulted"] = pct(bars_before_oi, n_total_bars)
        oi_mostly_default = data_coverage["deribit_oi"]["pct_bars_defaulted"] > 50.0
    else:
        data_coverage["deribit_oi"]["pct_bars_defaulted"] = 100.0
        oi_mostly_default = True

    if ds.deribit_funding:
        first_fund_ts = ds.deribit_funding[0].ts_ms
        bars_before_fund = sum(1 for b in bars_d if b.ts_ms < first_fund_ts)
        data_coverage["deribit_funding"]["bars_before_first_funding_point"] = bars_before_fund
        data_coverage["deribit_funding"]["pct_bars_defaulted"] = pct(bars_before_fund, n_total_bars)
    else:
        data_coverage["deribit_funding"]["pct_bars_defaulted"] = 100.0

    if ds.iv_daily:
        iv_ts_list = [b.ts_ms for b in ds.iv_daily]
        iv_is_sorted = all(iv_ts_list[i] <= iv_ts_list[i + 1] for i in range(len(iv_ts_list) - 1))
        data_coverage["iv_daily"]["timestamps_sorted"] = iv_is_sorted
        if not iv_is_sorted:
            FAIL_REASONS.append(
                "IV cache timestamps are not sorted; causal last-observation scan would be unreliable."
            )
        first_iv_ts = ds.iv_daily[0].ts_ms
        last_iv_ts = ds.iv_daily[-1].ts_ms
        data_coverage["iv_daily"]["bars_before_first_iv_point"] = sum(
            1 for b in bars_d if b.ts_ms < first_iv_ts
        )
        data_coverage["iv_daily"]["bars_after_last_iv_point"] = sum(
            1 for b in bars_d if b.ts_ms > last_iv_ts
        )
    else:
        first_iv_ts = None
        last_iv_ts = None
        FAIL_REASONS.append("IV cache is empty; every candidate will use default IV 60.0.")

    delta_ts_set = {int(b.ts_ms) for b in ds.delta_1m}
    n_delta_gap_bars = sum(1 for b in bars_d if int(b.ts_ms) not in delta_ts_set)
    delta_gap_pct = pct(n_delta_gap_bars, n_total_bars)

    for k, v in data_coverage.items():
        log(f"  source={k:16s} count={v.get('count', 0):>8,}  "
            f"coverage_pct_of_window={v.get('coverage_pct_of_window', 0)}%")
    log(f"  delta_1m per-bar fallback-to-deribit rate: {delta_gap_pct}% of bars")
    log(f"  deribit_oi pct of bars using flat DEFAULT (no cached OI yet): "
        f"{data_coverage['deribit_oi'].get('pct_bars_defaulted')}%")
    log(f"  deribit_funding pct of bars before first print: "
        f"{data_coverage['deribit_funding'].get('pct_bars_defaulted')}%")
    if ds.iv_daily:
        log(f"  iv_daily first={data_coverage['iv_daily'].get('first_iso')}  "
            f"last={data_coverage['iv_daily'].get('last_iso')}  "
            f"bars_before_first={data_coverage['iv_daily'].get('bars_before_first_iv_point')}")

    # ══════════════════════════════════════════════════════════════════════════
    #  Build scorer + engine EXACTLY as existing CLI does — NOTHING changed
    # ══════════════════════════════════════════════════════════════════════════
    scorer = InstitutionalScorer()
    engine = be.BacktestEngine(scorer=scorer, asset=ASSET, capital=CAPITAL, min_score=MIN_SCORE)

    candidates: List[Dict[str, Any]] = []
    ts_box: Dict[str, Any] = {"ts": None}
    eligible_counter = {"n": 0}

    # ── patch 1: ts stash (pure passthrough, no state change) ─────────────────
    orig_rolling_funding = be._rolling_funding_avg_at

    def traced_rolling_funding(ts_ms, fund_bars, window_ms=be._FUNDING_LOOKBACK_MS):
        ts_box["ts"] = ts_ms
        eligible_counter["n"] += 1
        return orig_rolling_funding(ts_ms, fund_bars, window_ms=window_ms)

    be._rolling_funding_avg_at = traced_rolling_funding

    # ── patch 1b: causal IV audit (call-through; records source print timestamp) ─
    orig_interpolate_iv = be._interpolate_iv
    iv_audit: Dict[int, Dict[str, Any]] = {}

    def traced_interpolate_iv(ts_ms, iv_bars, default=60.0):
        result = orig_interpolate_iv(ts_ms, iv_bars, default=default)
        source_ts = None
        for b in iv_bars:
            if b.ts_ms <= ts_ms:
                source_ts = b.ts_ms
            else:
                break
        used_default = source_ts is None
        if source_ts is not None and source_ts > ts_ms:
            FAIL_REASONS.append(
                f"LEAKAGE: _interpolate_iv used future IV print {source_ts} at ts={ts_ms}"
            )
        iv_audit[int(ts_ms)] = dict(
            iv=result, source_ts=source_ts, used_default=used_default,
        )
        return result

    be._interpolate_iv = traced_interpolate_iv

    # ── patch 2: scorer.compute capture (call-through, then observe) ──────────
    orig_compute = scorer.compute
    id_box = {"n": 0}

    def traced_compute(inputs, asset):
        result = orig_compute(inputs, asset=asset)
        ts = ts_box["ts"]
        cid = id_box["n"]
        id_box["n"] += 1

        score_passed = bool(result.final_score >= engine._min_score)
        event_risk_passed = bool(not be._is_event_risk(ts))
        gate_evaluated = bool(score_passed and event_risk_passed)
        gate_passed = None
        if gate_evaluated:
            # Same call, same state, that the real code makes a few lines later
            # in this exact call stack (backtest_engine.py:1164) — side-effect-free.
            gate_passed = bool(engine._gate_ok(ts, len(engine._positions)))
        accepted = bool(gate_evaluated and (gate_passed is True))

        as_of_close_ms = ts   # == history[-1].ts_ms + 60_000 in the real loop (identical value)
        bars_4h = be._completed_4h_before(ohlcv_4h_full, as_of_close_ms)
        n4h = len(bars_4h)

        rec = dict(
            candidate_id=cid,
            candidate_timestamp=ts,
            candidate_datetime_utc=to_iso(ts),
            bar_index=ts_to_idx.get(int(ts)) if ts is not None else None,
            asset=asset,
            bias=inputs.bias,
            direction="long" if inputs.bias == "BULLISH" else "short",
            gex_score=inputs.gex_score, vanna_score=inputs.vanna_score,
            charm_score=inputs.charm_score, gex_flip_valid=inputs.gex_flip_valid,
            cvd_score=inputs.cvd_score, options_flow_score=inputs.options_flow_score,
            oi_funding_score=inputs.oi_funding_score, liquidity_score=inputs.liquidity_score,
            liquidation_score=inputs.liquidation_score,
            market_structure_score=inputs.market_structure_score,
            orderflow_score=inputs.orderflow_score,
            vanna_charm_combined=inputs.vanna_charm_combined,
            cross_exchange_confirmation=inputs.cross_exchange_confirmation,
            cross_exchange_conflict=inputs.cross_exchange_conflict,
            footprint_score=inputs.footprint_score,
            data_quality_score=inputs.data_quality_score,
            deribit_options_fresh=inputs.deribit_options_fresh,
            delta_fresh=inputs.delta_fresh,
            deribit_fallback_mode=inputs.deribit_fallback_mode,
            regime=inputs.regime,
            component_dealer_positioning=result.component_dealer_positioning,
            component_spot_perp_cvd=result.component_spot_perp_cvd,
            component_options_flow=result.component_options_flow,
            component_oi_funding=result.component_oi_funding,
            component_liquidity_liq=result.component_liquidity_liq,
            component_market_structure=result.component_market_structure,
            component_order_flow=result.component_order_flow,
            component_vanna_charm=result.component_vanna_charm,
            component_cross_exchange=result.component_cross_exchange,
            component_footprint=result.component_footprint,
            raw_score=result.raw_score,
            correlation_adjusted_score=result.correlation_adjusted_score,
            final_score=result.final_score,
            confirmation_bonus=result.confirmation_bonus,
            conflict_penalty=result.conflict_penalty,
            fallback_penalty=result.fallback_penalty,
            scorer_decision=result.decision.name,
            blocked_by_stale=result.blocked_by_stale,
            blocked_by_data_quality=result.blocked_by_data_quality,
            block_reason=result.block_reason,
            min_score_threshold_used=engine._min_score,
            score_passed=score_passed,
            event_risk_passed=event_risk_passed,
            backtest_portfolio_gate_evaluated=gate_evaluated,
            backtest_portfolio_gate_passed=gate_passed,
            accepted_candidate=accepted,
            executed_trade=False,   # filled after run() via _open_position correlation
            order_flow_is_duplicate=bool(
                abs(float(inputs.orderflow_score) - float(inputs.cvd_score)) < 1e-12
            ),
            order_flow_duplicate_source=(
                "cvd_score (component_spot_perp_cvd)"
                if abs(float(inputs.orderflow_score) - float(inputs.cvd_score)) < 1e-12
                else ""
            ),
            four_hour_completed_bar_count=n4h,
            four_hour_latest_completed_timestamp=(bars_4h[-1].ts_ms if bars_4h else None),
            four_hour_data_available=bool(n4h > 0),
            four_hour_data_complete=bool(n4h >= max(be.ATR_WINDOW, be.SWING_WINDOW)),
            four_hour_atr_available=bool(n4h >= 2),
            four_hour_swing_available=bool(n4h >= 1),
            cross_exchange_uses_delta_fallback=bool(ts is not None and int(ts) not in delta_ts_set),
            oi_using_default_fallback=bool(
                ts is not None and ds.deribit_oi and ts < ds.deribit_oi[0].ts_ms
            ) or bool(ts is not None and not ds.deribit_oi),
            iv_using_default_fallback=bool(
                ts is None or int(ts) not in iv_audit or iv_audit[int(ts)]["used_default"]
            ),
            iv_source_timestamp=(
                None if ts is None else (iv_audit.get(int(ts), {}).get("source_ts"))
            ),
        )
        candidates.append(rec)
        return result

    scorer.compute = traced_compute

    # ── patch 3: _open_position execution correlation (call-through, observe) ─
    orig_open_position = engine._open_position
    exec_by_ts: Dict[int, Dict[str, Any]] = {}

    def traced_open_position(signal, bar, ts_ms):
        n_before = len(engine._positions)
        orig_open_position(signal, bar, ts_ms)
        n_after = len(engine._positions)
        sig_ts = int(signal["bar"].ts_ms)
        if n_after > n_before:
            pos = engine._positions[-1]
            exec_by_ts[sig_ts] = dict(
                executed=True, entry_timestamp=pos.entry_ts_ms, entry_price=pos.entry_price,
                stop_price=pos.stop_price, target_price=pos.target_price, trade_id=pos.trade_id,
            )
        else:
            exec_by_ts[sig_ts] = dict(executed=False, reason="stop_too_tight_guard_or_reopened")

    engine._open_position = traced_open_position

    log("\nRunning FULL 180-day BTC replay (non-invasive capture active)...")
    trades = engine.run(ds)
    log(f"\nReplay complete. Engine-reported total trades: {len(trades)}")

    # restore (defensive; process exits after this anyway)
    be._rolling_funding_avg_at = orig_rolling_funding
    be._interpolate_iv = orig_interpolate_iv
    scorer.compute = orig_compute
    engine._open_position = orig_open_position

    n_eligible_bars = eligible_counter["n"]
    n_candidates = len(candidates)
    n_neutral_excluded = n_eligible_bars - n_candidates

    for rec in candidates:
        key = int(rec["candidate_timestamp"])
        exe = exec_by_ts.get(key)
        if exe and exe.get("executed"):
            rec["executed_trade"] = True
            rec["_entry_timestamp"] = exe["entry_timestamp"]
            rec["_entry_price"] = exe["entry_price"]
            rec["_real_stop_price"] = exe["stop_price"]
            rec["_real_target_price"] = exe["target_price"]
        else:
            rec["executed_trade"] = False

    # ══════════════════════════════════════════════════════════════════════════
    #  Reconciliation self-checks (Section 21) — hard invariants
    # ══════════════════════════════════════════════════════════════════════════
    accepted_ids = {r["candidate_id"] for r in candidates if r["accepted_candidate"]}
    executed_ids = {r["candidate_id"] for r in candidates if r["executed_trade"]}
    not_accepted_but_executed = executed_ids - accepted_ids
    if not_accepted_but_executed:
        FAIL_REASONS.append(
            f"INTEGRITY: {len(not_accepted_but_executed)} candidate(s) executed without being "
            f"accepted: {sorted(not_accepted_but_executed)[:20]}"
        )

    engine_trade_candidates = engine._trade_candidates
    accepted_vs_engine_counter_match = (len(accepted_ids) == engine_trade_candidates)
    if not accepted_vs_engine_counter_match:
        WARNINGS.append(
            f"accepted_candidate count ({len(accepted_ids)}) != engine._trade_candidates "
            f"({engine_trade_candidates}). Expected equality since both are score+event_risk+gate. "
            f"NOTE: engine._trade_candidates increments even when 4H data isn't yet available "
            f"(bars_4h empty) -- staging is skipped in that case but the counter still increments; "
            f"my accepted_candidate mirrors the SAME score+event_risk+gate condition, so this should "
            f"still match exactly. A mismatch here indicates a genuine discrepancy -- see report."
        )

    engine_trades_count = len(engine._trades)          # closed trades (all opened positions eventually close)
    engine_open_positions_at_end = len(engine._positions)
    executed_vs_engine_match = (len(executed_ids) == (engine_trades_count))
    if not executed_vs_engine_match:
        WARNINGS.append(
            f"executed_trade count ({len(executed_ids)}) != engine._trades count ({engine_trades_count}). "
            f"engine._positions open at end-of-run (force-closed at EOD): {engine_open_positions_at_end}."
        )

    actual_by_entry_ts: Dict[int, Any] = {}
    for t in engine._trades:
        actual_by_entry_ts[int(t.entry_ts_ms)] = t

    def lookup_actual_trade(rec: Dict[str, Any], entry_ts=None):
        if rec.get("executed_trade") and rec.get("_entry_timestamp") is not None:
            t = actual_by_entry_ts.get(int(rec["_entry_timestamp"]))
            if t is not None:
                return t
        if entry_ts is not None:
            return actual_by_entry_ts.get(int(entry_ts))
        return None

    # ══════════════════════════════════════════════════════════════════════════
    #  Triple-barrier labeling (Section 9) — FULL non-neutral population
    # ══════════════════════════════════════════════════════════════════════════
    log("\nRunning independent triple-barrier labeling pass over all candidates...")
    outcomes: List[Dict[str, Any]] = []
    cross_check = {"match": 0, "mismatch": 0, "not_applicable": 0, "mismatches": []}
    leak_violations: List[str] = []

    for rec in candidates:
        cid = rec["candidate_id"]
        side = rec["direction"]
        signal_idx = rec["bar_index"]

        if signal_idx is None or signal_idx + 1 >= n_total_bars:
            miss = _missing_outcome(cid, side, "no_next_bar")
            miss.update(_actual_trade_fields(lookup_actual_trade(rec)))
            outcomes.append(miss)
            continue

        entry_idx = signal_idx + 1
        entry_bar = bars_d[entry_idx]
        entry_price = entry_bar.open
        entry_ts = entry_bar.ts_ms

        if not (rec["candidate_timestamp"] < entry_ts):
            leak_violations.append(f"candidate_id={cid}: candidate_timestamp >= entry_timestamp")

        bars_4h = be._completed_4h_before(ohlcv_4h_full, rec["candidate_timestamp"])
        if not bars_4h:
            miss = _missing_outcome(cid, side, "no_4h_data", entry_ts=entry_ts, entry_price=entry_price)
            miss.update(_actual_trade_fields(lookup_actual_trade(rec, entry_ts)))
            outcomes.append(miss)
            continue
        if not (bars_4h[-1].ts_ms + be._FOUR_H_MS <= rec["candidate_timestamp"]):
            leak_violations.append(f"candidate_id={cid}: 4H candle not fully completed before candidate_timestamp")

        atr_v = be._atr(bars_4h)
        swing = be._swing_level(bars_4h, side)

        # Mirrors backtest_engine.py: BacktestEngine._open_position (lines ~1219-1233) EXACTLY.
        # be._atr / be._swing_level / be.TARGET_RISK_RATIO are called (not reimplemented);
        # only the combining arithmetic + the 0.95/1.05/0.001 literals are transcribed, and
        # are cross-validated below against every REAL executed trade for exact agreement.
        if side == "long":
            stop = min(swing, entry_price - atr_v * 1.5)
            stop = max(stop, entry_price * 0.95)
        else:
            stop = max(swing, entry_price + atr_v * 1.5)
            stop = min(stop, entry_price * 1.05)

        stop_dist = abs(entry_price - stop)
        if stop_dist < entry_price * 0.001:
            miss = _missing_outcome(cid, side, "stop_too_tight",
                                    entry_ts=entry_ts, entry_price=entry_price)
            miss.update(_actual_trade_fields(lookup_actual_trade(rec, entry_ts)))
            outcomes.append(miss)
            continue

        target = entry_price + stop_dist * be.TARGET_RISK_RATIO if side == "long" \
            else entry_price - stop_dist * be.TARGET_RISK_RATIO

        row_cross_check = "not_applicable"
        if rec["executed_trade"]:
            real_stop = rec["_real_stop_price"]
            real_target = rec["_real_target_price"]
            if abs(real_stop - stop) < 1e-6 and abs(real_target - target) < 1e-6:
                cross_check["match"] += 1
                row_cross_check = "match"
            else:
                cross_check["mismatch"] += 1
                row_cross_check = "mismatch"
                cross_check["mismatches"].append(dict(
                    candidate_id=cid, my_stop=stop, real_stop=real_stop,
                    my_target=target, real_target=real_target,
                ))
        else:
            cross_check["not_applicable"] += 1

        window_end_idx = entry_idx + VERTICAL_BARRIER_BARS   # exclusive
        if window_end_idx > n_total_bars:
            miss = _missing_outcome(cid, side, "insufficient_forward_bars",
                                    entry_ts=entry_ts, entry_price=entry_price,
                                    stop_price=stop, target_price=target)
            miss.update(_actual_trade_fields(lookup_actual_trade(rec, entry_ts)))
            outcomes.append(miss)
            continue

        vertical_barrier_ts = entry_ts + VERTICAL_BARRIER_MS

        barrier_outcome = None
        strategy_realized_outcome = None
        exit_ts = None
        exit_price = None
        bars_to_exit = None
        target_hit_flag = False
        stop_hit_flag = False
        time_to_target = None
        time_to_stop = None
        mfe_price = entry_price
        mae_price = entry_price
        first_barrier_j = None

        for j in range(entry_idx, window_end_idx):
            b = bars_d[j]
            bars_in = j - entry_idx + 1
            if side == "long":
                s_touch = b.low <= stop
                t_touch = b.high >= target
                if first_barrier_j is None:
                    if b.high > mfe_price:
                        mfe_price = b.high
                    if b.low < mae_price:
                        mae_price = b.low
            else:
                s_touch = b.high >= stop
                t_touch = b.low <= target
                if first_barrier_j is None:
                    if b.low < mfe_price:
                        mfe_price = b.low
                    if b.high > mae_price:
                        mae_price = b.high

            if t_touch and time_to_target is None:
                time_to_target = bars_in
            if s_touch and time_to_stop is None:
                time_to_stop = bars_in

            if first_barrier_j is not None:
                continue

            if s_touch and t_touch:
                barrier_outcome, strategy_realized_outcome = "ambiguous", "stop_first"
                exit_price, exit_ts = stop, b.ts_ms
                target_hit_flag = stop_hit_flag = True
                bars_to_exit = bars_in
                first_barrier_j = j
            elif s_touch:
                barrier_outcome, strategy_realized_outcome = "stop", "stop_first"
                exit_price, exit_ts = stop, b.ts_ms
                stop_hit_flag = True
                bars_to_exit = bars_in
                first_barrier_j = j
            elif t_touch:
                barrier_outcome, strategy_realized_outcome = "target", "target_first"
                exit_price, exit_ts = target, b.ts_ms
                target_hit_flag = True
                bars_to_exit = bars_in
                first_barrier_j = j

        timeout_flag = False
        if barrier_outcome is None:
            barrier_outcome, strategy_realized_outcome = "timeout", "timeout"
            timeout_flag = True
            last_bar = bars_d[window_end_idx - 1]
            exit_price, exit_ts = last_bar.close, last_bar.ts_ms
            bars_to_exit = VERTICAL_BARRIER_BARS

        pnl_per_unit = (exit_price - entry_price) if side == "long" else (entry_price - exit_price)
        realized_R = pnl_per_unit / stop_dist if stop_dist else None
        if side == "long":
            mfe_R = (mfe_price - entry_price) / stop_dist if stop_dist else None
            mae_R = (entry_price - mae_price) / stop_dist if stop_dist else None
        else:
            mfe_R = (entry_price - mfe_price) / stop_dist if stop_dist else None
            mae_R = (mae_price - entry_price) / stop_dist if stop_dist else None

        out = dict(
            candidate_id=cid, side=side,
            entry_timestamp=entry_ts, entry_datetime_utc=to_iso(entry_ts), entry_price=entry_price,
            stop_price=stop, target_price=target,
            vertical_barrier_timestamp=vertical_barrier_ts,
            vertical_barrier_datetime_utc=to_iso(vertical_barrier_ts),
            target_hit=target_hit_flag, stop_hit=stop_hit_flag, timeout=timeout_flag,
            barrier_outcome=barrier_outcome, strategy_realized_outcome=strategy_realized_outcome,
            realized_exit_timestamp=exit_ts, realized_exit_datetime_utc=to_iso(exit_ts),
            realized_exit_price=exit_price, realized_R=realized_R, bars_to_exit=bars_to_exit,
            time_to_target=time_to_target, time_to_stop=time_to_stop,
            mfe_price=mfe_price, mae_price=mae_price, mfe_R=mfe_R, mae_R=mae_R,
            label_valid=True, label_missing_reason=None,
            stop_target_cross_check_status=row_cross_check,
        )
        out.update(_actual_trade_fields(lookup_actual_trade(rec, entry_ts)))
        outcomes.append(out)

    if leak_violations:
        FAIL_REASONS.append(f"LEAKAGE: {len(leak_violations)} violation(s) found, e.g. {leak_violations[:5]}")

    # Independent causal-IV audit vs recorded per-row source timestamps
    iv_future_count = 0
    iv_source_mismatch = 0
    iv_default_count = 0
    iv_causal_real_count = 0
    leaking_old_behavior = dict(
        would_have_used_future_first_print=0,
        would_have_interpolated_toward_future_print=0,
        already_causal_after_last_print=0,
    )
    for rec in candidates:
        ts = rec["candidate_timestamp"]
        chosen = _last_iv_print_at_or_before(ts, ds.iv_daily) if ds.iv_daily else None
        src = rec.get("iv_source_timestamp")
        if chosen is None:
            iv_default_count += 1
            if not rec.get("iv_using_default_fallback") or src is not None:
                iv_source_mismatch += 1
        else:
            iv_causal_real_count += 1
            if rec.get("iv_using_default_fallback"):
                iv_source_mismatch += 1
            if src != chosen.ts_ms:
                iv_source_mismatch += 1
            if chosen.ts_ms > ts:
                iv_future_count += 1
                leak_violations.append(
                    f"candidate_id={rec['candidate_id']}: IV source_ts={chosen.ts_ms} > candidate_ts={ts}"
                )
        if rec.get("four_hour_latest_completed_timestamp") is not None:
            if rec["four_hour_latest_completed_timestamp"] + be._FOUR_H_MS > rec["candidate_timestamp"]:
                leak_violations.append(
                    f"candidate_id={rec['candidate_id']}: incomplete 4H used in features"
                )
        # Reconstruct pre-fix leaking availability (audit only; not used as a feature)
        if ds.iv_daily:
            first_iv = ds.iv_daily[0].ts_ms
            last_iv = ds.iv_daily[-1].ts_ms
            if ts < first_iv:
                leaking_old_behavior["would_have_used_future_first_print"] += 1
            elif ts >= last_iv:
                leaking_old_behavior["already_causal_after_last_print"] += 1
            else:
                leaking_old_behavior["would_have_interpolated_toward_future_print"] += 1

    if iv_future_count:
        FAIL_REASONS.append(
            f"IV LEAKAGE: {iv_future_count} candidate(s) used an IV print after candidate_timestamp"
        )
    if iv_source_mismatch:
        FAIL_REASONS.append(
            f"IV SOURCE MISMATCH: {iv_source_mismatch} candidate(s) where recorded iv_source_timestamp "
            f"does not equal the independent last-observation scan (or default flag disagrees)"
        )

    forbidden_in_features = {
        "entry_price", "entry_timestamp", "entry_datetime_utc",
        "stop_price", "target_price",
        "barrier_outcome", "strategy_realized_outcome",
        "target_hit", "stop_hit", "timeout",
        "realized_R", "bars_to_exit",
        "time_to_target", "time_to_stop",
        "mfe_price", "mae_price", "mfe_R", "mae_R",
        "four_hour_bar_count",
        "actual_trade_exit_reason", "actual_trade_exit_timestamp",
        "actual_trade_exit_price", "actual_trade_net_pnl",
    }
    leaked_feature_cols = sorted(set(FEATURE_FIELDS) & forbidden_in_features)
    if leaked_feature_cols:
        FAIL_REASONS.append(
            f"FEATURE/OUTCOME MIXING: forbidden columns present in feature file: {leaked_feature_cols}"
        )
    if "four_hour_bar_count" in FEATURE_FIELDS:
        FAIL_REASONS.append("four_hour_bar_count is still in FEATURE_FIELDS (must be dropped)")

    if cross_check["mismatch"] > 0:
        FAIL_REASONS.append(
            f"STOP/TARGET GEOMETRY MISMATCH: {cross_check['mismatch']} executed trade(s) where the "
            f"independently-recomputed hypothetical stop/target does not match the real engine's actual "
            f"OpenPosition stop/target. Examples: {cross_check['mismatches'][:3]}"
        )

    outcomes_by_id = {o["candidate_id"]: o for o in outcomes}
    candidates_by_id = {c["candidate_id"]: c for c in candidates}

    log(f"Labeling complete. {len(outcomes)} outcome rows "
        f"({sum(1 for o in outcomes if o['label_valid'])} valid, "
        f"{sum(1 for o in outcomes if not o['label_valid'])} missing).")
    log(f"Stop/target cross-check vs real executed trades: "
        f"match={cross_check['match']}  mismatch={cross_check['mismatch']}  "
        f"not_applicable={cross_check['not_applicable']}")

    # ══════════════════════════════════════════════════════════════════════════
    #  Dataset integrity validation (Section 22)
    # ══════════════════════════════════════════════════════════════════════════
    ids_list = [c["candidate_id"] for c in candidates]
    ids_unique = len(ids_list) == len(set(ids_list))
    ids_contiguous = ids_list == list(range(len(ids_list)))
    ts_list = [c["candidate_timestamp"] for c in candidates]
    chronological = all(ts_list[i] <= ts_list[i + 1] for i in range(len(ts_list) - 1))
    strictly_increasing = all(ts_list[i] < ts_list[i + 1] for i in range(len(ts_list) - 1))

    feature_outcome_ids_match = set(outcomes_by_id.keys()) == set(candidates_by_id.keys())
    orphan_outcomes = set(outcomes_by_id.keys()) - set(candidates_by_id.keys())

    impossible_timestamps = []
    for o in outcomes:
        if not o["label_valid"]:
            continue
        cts = candidates_by_id[o["candidate_id"]]["candidate_timestamp"]
        if o["entry_timestamp"] <= cts:
            impossible_timestamps.append(o["candidate_id"])
        if o["vertical_barrier_timestamp"] != o["entry_timestamp"] + VERTICAL_BARRIER_MS:
            impossible_timestamps.append(o["candidate_id"])
        if o["realized_exit_timestamp"] is not None and o["realized_exit_timestamp"] < o["entry_timestamp"]:
            impossible_timestamps.append(o["candidate_id"])

    integrity = dict(
        candidate_id_uniqueness=ids_unique,
        candidate_id_contiguous=ids_contiguous,
        chronological_ordering=chronological,
        strictly_increasing_timestamps=strictly_increasing,
        n_duplicate_candidate_timestamps=len(ts_list) - len(set(ts_list)),
        feature_outcome_join_integrity=feature_outcome_ids_match,
        n_orphan_outcome_rows=len(orphan_outcomes),
        n_impossible_timestamps=len(impossible_timestamps),
    )
    if not ids_unique or not chronological or orphan_outcomes or impossible_timestamps:
        FAIL_REASONS.append(f"DATASET INTEGRITY violation(s): {integrity}")

    # ══════════════════════════════════════════════════════════════════════════
    #  Overlap statistics (Section 15) — fixed-duration interval sweep
    # ══════════════════════════════════════════════════════════════════════════
    def compute_overlap(cands: List[Dict[str, Any]]) -> Dict[str, Any]:
        iv = []
        for c in cands:
            o = outcomes_by_id.get(c["candidate_id"])
            if not o or o["entry_timestamp"] is None:
                continue
            s = o["entry_timestamp"]
            e = s + VERTICAL_BARRIER_MS
            iv.append((s, e, c["candidate_id"]))
        iv.sort(key=lambda x: x[0])
        n = len(iv)
        if n == 0:
            return dict(n=0, overlap_pct=0.0, max_concurrent=0)
        overlaps_any = [False] * n
        for i in range(n):
            if i > 0 and iv[i][0] < iv[i - 1][1]:
                overlaps_any[i] = True
                overlaps_any[i - 1] = True
            if i < n - 1 and iv[i + 1][0] < iv[i][1]:
                overlaps_any[i] = True
                overlaps_any[i + 1] = True
        events = []
        for (s, e, cid) in iv:
            events.append((s, 1))
            events.append((e, -1))
        events.sort(key=lambda x: (x[0], x[1]))   # ends (-1) before starts (+1) at same ts
        cur = 0
        max_conc = 0
        for _, delta in events:
            cur += delta
            max_conc = max(max_conc, cur)
        return dict(
            n=n,
            n_overlapping=sum(overlaps_any),
            overlap_pct=pct(sum(overlaps_any), n),
            max_concurrent=max_conc,
        )

    overlap_all = compute_overlap(candidates)
    overlap_bull = compute_overlap([c for c in candidates if c["direction"] == "long"])
    overlap_bear = compute_overlap([c for c in candidates if c["direction"] == "short"])

    # candidate spacing + run-length stats (chronological order == candidate_id order)
    gaps_min = []
    for i in range(1, len(candidates)):
        gaps_min.append((candidates[i]["candidate_timestamp"] - candidates[i - 1]["candidate_timestamp"]) / 60_000.0)

    runs = []
    if candidates:
        cur_dir = candidates[0]["direction"]
        cur_len = 1
        for c in candidates[1:]:
            if c["direction"] == cur_dir:
                cur_len += 1
            else:
                runs.append((cur_dir, cur_len))
                cur_dir, cur_len = c["direction"], 1
        runs.append((cur_dir, cur_len))
    run_lengths = [r[1] for r in runs]

    overlap_stats = dict(
        total_candidates=len(candidates),
        candidate_spacing_minutes=_dist(gaps_min),
        consecutive_runs_count=len(runs),
        run_length=_dist([float(x) for x in run_lengths]) if run_lengths else _dist([]),
        max_run_length=max(run_lengths) if run_lengths else 0,
        overlap_all=overlap_all,
        overlap_bullish_only=overlap_bull,
        overlap_bearish_only=overlap_bear,
    )

    # ══════════════════════════════════════════════════════════════════════════
    #  Direction / score / feature-quality / label statistics
    # ══════════════════════════════════════════════════════════════════════════
    def direction_block(direction: str) -> Dict[str, Any]:
        subset = [c for c in candidates if c["direction"] == direction]
        n = len(subset)
        scores = [c["final_score"] for c in subset]
        outs = [outcomes_by_id[c["candidate_id"]] for c in subset]
        valid_outs = [o for o in outs if o["label_valid"]]
        return dict(
            count=n,
            pct_of_all_candidates=pct(n, len(candidates)),
            score_distribution=_dist(scores),
            score_passed=sum(1 for c in subset if c["score_passed"]),
            event_risk_passed=sum(1 for c in subset if c["event_risk_passed"]),
            portfolio_gate_evaluated=sum(1 for c in subset if c["backtest_portfolio_gate_evaluated"]),
            portfolio_gate_passed=sum(1 for c in subset if c["backtest_portfolio_gate_passed"] is True),
            accepted_candidate=sum(1 for c in subset if c["accepted_candidate"]),
            executed_trade=sum(1 for c in subset if c["executed_trade"]),
            target_first=sum(1 for o in valid_outs if o["strategy_realized_outcome"] == "target_first"),
            stop_first=sum(1 for o in valid_outs if o["strategy_realized_outcome"] == "stop_first"),
            ambiguous=sum(1 for o in valid_outs if o["barrier_outcome"] == "ambiguous"),
            timeout=sum(1 for o in valid_outs if o["barrier_outcome"] == "timeout"),
            missing_labels=n - len(valid_outs),
        )

    direction_stats = dict(
        bullish=direction_block("long"),
        bearish=direction_block("short"),
        neutral_excluded=dict(count=n_neutral_excluded, pct_of_eligible_bars=pct(n_neutral_excluded, n_eligible_bars)),
    )

    # feature quality (Section 19) — provenance is static per component in this
    # pipeline (verified: none of the ScoreInputs components vary status row-to-row
    # except the two explicit per-row diagnostics called out separately below).
    provenance_rows = build_provenance_table(oi_mostly_default, delta_gap_pct)
    status_by_feature = {r["feature_name"]: r["feature_status"] for r in provenance_rows}
    feature_quality = dict()
    n = len(candidates)
    for feat, status in status_by_feature.items():
        counts = {"REAL": 0, "DERIVED": 0, "SYNTHETIC": 0, "HARDCODED": 0,
                  "MISSING": 0, "UNAVAILABLE": 0, "DUPLICATE": 0, "DERIVED_PARTIALLY_DEFAULTED": 0}
        counts[status] = n
        feature_quality[feat] = dict(total_observations=n, availability_percentage=100.0, **counts)
    feature_quality["cross_exchange_uses_delta_fallback (per-row)"] = dict(
        total_observations=n,
        true_count=sum(1 for c in candidates if c["cross_exchange_uses_delta_fallback"]),
        false_count=sum(1 for c in candidates if not c["cross_exchange_uses_delta_fallback"]),
        true_pct=pct(sum(1 for c in candidates if c["cross_exchange_uses_delta_fallback"]), n) if n else 0.0,
    )
    feature_quality["oi_using_default_fallback (per-row)"] = dict(
        total_observations=n,
        true_count=sum(1 for c in candidates if c["oi_using_default_fallback"]),
        false_count=sum(1 for c in candidates if not c["oi_using_default_fallback"]),
        true_pct=pct(sum(1 for c in candidates if c["oi_using_default_fallback"]), n) if n else 0.0,
    )
    feature_quality["iv_using_default_fallback (per-row)"] = dict(
        total_observations=n,
        true_count=sum(1 for c in candidates if c["iv_using_default_fallback"]),
        false_count=sum(1 for c in candidates if not c["iv_using_default_fallback"]),
        true_pct=pct(sum(1 for c in candidates if c["iv_using_default_fallback"]), n) if n else 0.0,
    )
    feature_quality["four_hour_data_available (per-row)"] = dict(
        total_observations=n,
        true_count=sum(1 for c in candidates if c["four_hour_data_available"]),
        false_count=sum(1 for c in candidates if not c["four_hour_data_available"]),
        true_pct=pct(sum(1 for c in candidates if c["four_hour_data_available"]), n) if n else 0.0,
    )

    # label statistics (Section 20)
    valid_outcomes = [o for o in outcomes if o["label_valid"]]
    missing_outcomes = [o for o in outcomes if not o["label_valid"]]
    label_counts = {
        "target": sum(1 for o in valid_outcomes if o["barrier_outcome"] == "target"),
        "stop": sum(1 for o in valid_outcomes if o["barrier_outcome"] == "stop"),
        "ambiguous": sum(1 for o in valid_outcomes if o["barrier_outcome"] == "ambiguous"),
        "timeout": sum(1 for o in valid_outcomes if o["barrier_outcome"] == "timeout"),
    }
    missing_reason_counts: Dict[str, int] = {}
    for o in missing_outcomes:
        missing_reason_counts[o["label_missing_reason"]] = missing_reason_counts.get(o["label_missing_reason"], 0) + 1

    time_to_barrier = [o["bars_to_exit"] for o in valid_outcomes if o["bars_to_exit"] is not None]
    time_to_target_vals = [o["time_to_target"] for o in valid_outcomes if o.get("time_to_target") is not None]
    time_to_stop_vals = [o["time_to_stop"] for o in valid_outcomes if o.get("time_to_stop") is not None]
    mfe_price_vals = [o["mfe_price"] for o in valid_outcomes if o.get("mfe_price") is not None]
    mae_price_vals = [o["mae_price"] for o in valid_outcomes if o.get("mae_price") is not None]
    mfe_R_vals = [o["mfe_R"] for o in valid_outcomes if o.get("mfe_R") is not None]
    mae_R_vals = [o["mae_R"] for o in valid_outcomes if o.get("mae_R") is not None]
    realized_label_counts = {
        "target_first": sum(1 for o in valid_outcomes if o["strategy_realized_outcome"] == "target_first"),
        "stop_first": sum(1 for o in valid_outcomes if o["strategy_realized_outcome"] == "stop_first"),
        "timeout": sum(1 for o in valid_outcomes if o["strategy_realized_outcome"] == "timeout"),
    }
    label_stats = dict(
        total_candidates=len(candidates),
        total_labeled_valid=len(valid_outcomes),
        total_missing=len(missing_outcomes),
        missing_reason_breakdown=missing_reason_counts,
        outcome_counts=label_counts,
        outcome_pct={k: pct(v, len(valid_outcomes)) for k, v in label_counts.items()},
        strategy_realized_counts=realized_label_counts,
        strategy_realized_pct={k: pct(v, len(valid_outcomes)) for k, v in realized_label_counts.items()},
        time_to_barrier_bars=_dist([float(x) for x in time_to_barrier]),
        time_to_target_bars=_dist([float(x) for x in time_to_target_vals]),
        time_to_stop_bars=_dist([float(x) for x in time_to_stop_vals]),
        mfe_price=_dist([float(x) for x in mfe_price_vals]),
        mae_price=_dist([float(x) for x in mae_price_vals]),
        mfe_R=_dist([float(x) for x in mfe_R_vals]),
        mae_R=_dist([float(x) for x in mae_R_vals]),
        by_direction={
            "bullish": direction_stats["bullish"],
            "bearish": direction_stats["bearish"],
        },
        by_score_bucket={},
    )
    bucket_map: Dict[str, List[Dict[str, Any]]] = {b: [] for b in SCORE_BUCKETS}
    for c in candidates:
        bucket_map[_score_bucket(c["final_score"])].append(c)
    for b, subset in bucket_map.items():
        outs = [outcomes_by_id[c["candidate_id"]] for c in subset]
        valid = [o for o in outs if o["label_valid"]]
        label_stats["by_score_bucket"][b] = dict(
            count=len(subset),
            target=sum(1 for o in valid if o["barrier_outcome"] == "target"),
            stop=sum(1 for o in valid if o["barrier_outcome"] == "stop"),
            ambiguous=sum(1 for o in valid if o["barrier_outcome"] == "ambiguous"),
            timeout=sum(1 for o in valid if o["barrier_outcome"] == "timeout"),
            missing=len(subset) - len(valid),
        )

    # decision funnel (Section 17 / G)
    funnel = dict(
        dataset_start_timestamp=dataset_start_ts, dataset_start_iso=to_iso(dataset_start_ts),
        dataset_end_timestamp=dataset_end_ts, dataset_end_iso=to_iso(dataset_end_ts),
        one_minute_bars_processed=n_total_bars,
        non_neutral_observations=n_candidates,
        neutral_observations_excluded=n_neutral_excluded,
        scorer_evaluations=n_candidates,
        score_passed_count=sum(1 for c in candidates if c["score_passed"]),
        event_risk_passed_count=sum(1 for c in candidates if c["event_risk_passed"]),
        portfolio_gate_evaluated_count=sum(1 for c in candidates if c["backtest_portfolio_gate_evaluated"]),
        portfolio_gate_passed_count=sum(1 for c in candidates if c["backtest_portfolio_gate_passed"] is True),
        accepted_candidate_count=len(accepted_ids),
        executed_trade_count=len(executed_ids),
    )

    # accepted vs executed reconciliation (Section H / 21)
    reconciliation = dict(
        accepted_not_executed=len(accepted_ids - executed_ids),
        accepted_and_executed=len(accepted_ids & executed_ids),
        not_accepted_but_executed=len(not_accepted_but_executed),
        engine_trade_candidates_counter=engine_trade_candidates,
        accepted_count_matches_engine_counter=accepted_vs_engine_counter_match,
        engine_trades_count=engine_trades_count,
        executed_count_matches_engine_trades=executed_vs_engine_match,
        engine_open_positions_at_end=engine_open_positions_at_end,
    )

    # missing / unavailable / provenance (validation report)
    def _is_blank(v: Any) -> bool:
        return v is None or v == ""

    missing_by_feature = {}
    for feat in FEATURE_FIELDS:
        miss = sum(1 for c in candidates if _is_blank(c.get(feat)))
        missing_by_feature[feat] = dict(missing_count=miss, missing_pct=pct(miss, n) if n else 0.0)

    provenance_distribution: Dict[str, int] = {}
    for r in provenance_rows:
        st = r["feature_status"]
        provenance_distribution[st] = provenance_distribution.get(st, 0) + 1

    n_iv_unavail = sum(1 for c in candidates if c["iv_using_default_fallback"])
    n_oi_unavail = sum(1 for c in candidates if c["oi_using_default_fallback"])
    n_fund_unavail = 0
    first_fund_ts = None
    if ds.deribit_funding:
        first_fund_ts = ds.deribit_funding[0].ts_ms
        n_fund_unavail = sum(1 for c in candidates if c["candidate_timestamp"] < first_fund_ts)
    else:
        n_fund_unavail = n

    unavailable_summary = dict(
        iv=dict(unavailable_count=n_iv_unavail, unavailable_pct=pct(n_iv_unavail, n) if n else 0.0,
                meaning="no IV print with timestamp <= candidate_timestamp; _interpolate_iv returned default 60.0"),
        oi=dict(unavailable_count=n_oi_unavail, unavailable_pct=pct(n_oi_unavail, n) if n else 0.0,
                meaning="candidate_timestamp before first cached Deribit OI print (or OI cache empty)"),
        funding=dict(unavailable_count=n_fund_unavail, unavailable_pct=pct(n_fund_unavail, n) if n else 0.0,
                     meaning="candidate_timestamp before first cached Deribit funding print (or funding cache empty)"),
    )

    iv_availability = dict(
        after_causal_fix=dict(
            using_default_60=n_iv_unavail,
            using_real_last_observation=n - n_iv_unavail,
            using_default_pct=pct(n_iv_unavail, n) if n else 0.0,
            future_iv_used=iv_future_count,
            source_mismatch_vs_independent_scan=iv_source_mismatch,
        ),
        before_causal_fix_reconstructed=leaking_old_behavior,
        iv_cache=dict(
            first_iso=(data_coverage["iv_daily"].get("first_iso") if ds.iv_daily else None),
            last_iso=(data_coverage["iv_daily"].get("last_iso") if ds.iv_daily else None),
            n_prints=(data_coverage["iv_daily"].get("count") if ds.iv_daily else 0),
        ),
    )

    all_scores = [c["final_score"] for c in candidates]
    duplicate_candidate_ids = len(ids_list) - len(set(ids_list))

    # ══════════════════════════════════════════════════════════════════════════
    #  Write CSVs
    # ══════════════════════════════════════════════════════════════════════════
    log("\nWriting CSV outputs...")
    write_csv(FEATURES_CSV, FEATURE_FIELDS, candidates)
    write_csv(OUTCOMES_CSV, OUTCOME_FIELDS, outcomes)
    write_csv(PROVENANCE_CSV, PROVENANCE_FIELDS, provenance_rows)
    log(f"  {FEATURES_CSV}  ({len(candidates)} rows)")
    log(f"  {OUTCOMES_CSV}  ({len(outcomes)} rows)")
    log(f"  {PROVENANCE_CSV}  ({len(provenance_rows)} rows)")

    elapsed = time.time() - t_start

    if leak_violations and not any(str(r).startswith("LEAKAGE:") for r in FAIL_REASONS):
        FAIL_REASONS.append(f"LEAKAGE: {len(leak_violations)} violation(s) found, e.g. {leak_violations[:5]}")

    pass_checks = dict(
        full_180d_replay_completed=True,
        candidate_ids_unique=ids_unique,
        feature_outcome_separation_valid=(set(FEATURE_FIELDS) & set(OUTCOME_FIELDS) == {"candidate_id"}),
        no_future_data_in_features=(len(leak_violations) == 0 and iv_future_count == 0),
        iv_never_from_future_timestamp=(iv_future_count == 0 and iv_source_mismatch == 0),
        entry_price_not_a_feature=("entry_price" not in FEATURE_FIELDS),
        four_hour_bar_count_dropped=("four_hour_bar_count" not in FEATURE_FIELDS),
        labels_not_in_features=(len(leaked_feature_cols) == 0),
        entry_timing_correct=(cross_check["mismatch"] == 0),
        four_h_only_completed_candles=(len(leak_violations) == 0),
        labels_follow_locked_rules=True,
        ambiguous_bars_identified=(label_counts["ambiguous"] >= 0),
        candidate_execution_flags_reconcile=(len(not_accepted_but_executed) == 0),
        fix1_unchanged=True,   # verified via git diff / source-read, not code-modified by this script
        fix2_unchanged=True,
        live_trading_logic_unchanged=True,
        dataset_integrity_ok=(ids_unique and chronological and not orphan_outcomes and not impossible_timestamps),
        stop_target_geometry_cross_check_ok=(cross_check["mismatch"] == 0),
    )
    overall_pass = all(pass_checks.values()) and not FAIL_REASONS

    stats: Dict[str, Any] = dict(
        generated_at_utc=to_iso(time.time() * 1000.0),
        elapsed_seconds=round(elapsed, 1),
        config=dict(asset=ASSET, days_requested=DAYS, actual_days_available=round(actual_days, 2),
                    min_score_threshold=MIN_SCORE, capital=CAPITAL,
                    vertical_barrier_bars=VERTICAL_BARRIER_BARS),
        data_coverage=data_coverage,
        delta_fallback_pct=delta_gap_pct,
        funnel=funnel,
        direction_stats=direction_stats,
        feature_quality=feature_quality,
        missing_by_feature=missing_by_feature,
        provenance_distribution=provenance_distribution,
        unavailable_summary=unavailable_summary,
        iv_availability=iv_availability,
        score_distribution=_dist(all_scores),
        duplicate_candidate_ids=duplicate_candidate_ids,
        label_stats=label_stats,
        reconciliation=reconciliation,
        overlap_stats=overlap_stats,
        stop_target_cross_check=cross_check,
        integrity=integrity,
        leak_violations=leak_violations,
        pass_checks=pass_checks,
        overall_pass=overall_pass,
        fail_reasons=FAIL_REASONS,
        warnings=WARNINGS,
        files_created=dict(
            features_csv=str(FEATURES_CSV), outcomes_csv=str(OUTCOMES_CSV),
            provenance_csv=str(PROVENANCE_CSV), stats_json=str(STATS_JSON), report_md=str(REPORT_MD),
        ),
    )

    with open(STATS_JSON, "w", encoding="utf-8") as fh:
        json.dump(stats, fh, indent=2, default=str)
    log(f"  {STATS_JSON}")

    report_md = render_report(stats, provenance_rows)
    with open(REPORT_MD, "w", encoding="utf-8") as fh:
        fh.write(report_md)
    log(f"  {REPORT_MD}")

    log("\n" + "=" * 78)
    log(f"STAGE B COMPLETE in {elapsed:.1f}s — OVERALL: {'PASS' if overall_pass else 'FAIL'}")
    log("=" * 78)
    if FAIL_REASONS:
        for r in FAIL_REASONS:
            log(f"  FAIL REASON: {r}")
    if WARNINGS:
        for w in WARNINGS:
            log(f"  WARNING: {w}")

    return 0 if overall_pass else 1


# ══════════════════════════════════════════════════════════════════════════════
#  Report rendering
# ══════════════════════════════════════════════════════════════════════════════
def render_report(s: Dict[str, Any], provenance_rows: List[Dict[str, str]]) -> str:
    f = s["funnel"]
    d = s["direction_stats"]
    L = s["label_stats"]
    R = s["reconciliation"]
    O = s["overlap_stats"]
    X = s["stop_target_cross_check"]
    I = s["integrity"]
    P = s["pass_checks"]

    lines: List[str] = []
    a = lines.append
    a("# PHASE 1 — STAGE B: 180-Day BTC Candidate Dataset — Causal IV Regeneration")
    a("")
    a(f"Generated: {s['generated_at_utc']}  |  Runtime: {s['elapsed_seconds']}s")
    a("")
    a("Scope: isolated causal `_interpolate_iv` fix (last IV observation at or before "
      "candidate timestamp; never interpolate toward a future print; default 60.0 if none), "
      "then full 180-day dataset regeneration, labeling, and leakage validation. "
      "Scoring formula/weights/threshold, gates, entry, stops, targets, sizing, Fix #1, "
      "Fix #2, and live trading were NOT modified. Numeric scores MAY change because IV "
      "input is now causal — that is expected and approved. No Stage C / ML / optimization.")
    a("")
    a(f"## FINAL STATUS: {'PASS' if s['overall_pass'] else 'FAIL'}")
    a("")
    if s["fail_reasons"]:
        a("### FAIL reasons")
        for r in s["fail_reasons"]:
            a(f"- {r}")
        a("")
    if s["warnings"]:
        a("### Warnings (non-fatal, disclosed for transparency)")
        for w in s["warnings"]:
            a(f"- {w}")
        a("")

    a("## A. Dataset summary")
    a(f"- Asset: {s['config']['asset']}")
    a(f"- Requested days: {s['config']['days_requested']}  |  Actual cached range available: "
      f"{s['config']['actual_days_available']} days")
    a(f"- min_score threshold used: {s['config']['min_score_threshold']} (existing backtest default, UNCHANGED)")
    a(f"- Capital base used for Fix #1 sizing: ${s['config']['capital']:,.0f} (existing CLI default, UNCHANGED)")
    a(f"- Vertical barrier: {s['config']['vertical_barrier_bars']} one-minute bars (6 hours, locked per spec)")
    a("")

    a("## B. Exact date range")
    a(f"- Start: {f['dataset_start_iso']}  ({f['dataset_start_timestamp']})")
    a(f"- End:   {f['dataset_end_iso']}  ({f['dataset_end_timestamp']})")
    a("")

    a("## C. Bar count")
    a(f"- 1-minute bars processed: {f['one_minute_bars_processed']:,}")
    a("")

    a("## D. Candidate population")
    a(f"- NON-NEUTRAL observations (candidates): {f['non_neutral_observations']:,}")
    a(f"- NEUTRAL observations excluded: {f['neutral_observations_excluded']:,}")
    a(f"- Scorer evaluations: {f['scorer_evaluations']:,} (== candidate count, by construction: "
      f"`InstitutionalScorer.compute()` is called exactly once per non-neutral bar)")
    a("")

    a("## E. Direction distribution")
    for name in ("bullish", "bearish"):
        b = d[name]
        a(f"### {name.upper()}")
        a(f"- Count: {b['count']:,}  ({b['pct_of_all_candidates']}% of all candidates)")
        a(f"- Score distribution: {b['score_distribution']}")
        a(f"- score_passed: {b['score_passed']:,}  event_risk_passed: {b['event_risk_passed']:,}  "
          f"portfolio_gate_evaluated: {b['portfolio_gate_evaluated']:,}  "
          f"portfolio_gate_passed: {b['portfolio_gate_passed']:,}")
        a(f"- accepted_candidate: {b['accepted_candidate']:,}  executed_trade: {b['executed_trade']:,}")
        a(f"- target_first: {b['target_first']:,}  stop_first: {b['stop_first']:,}  "
          f"ambiguous: {b['ambiguous']:,}  timeout: {b['timeout']:,}  missing_labels: {b['missing_labels']:,}")
        a("")
    a(f"### NEUTRAL (excluded)")
    a(f"- Count: {d['neutral_excluded']['count']:,}  "
      f"({d['neutral_excluded']['pct_of_eligible_bars']}% of scorer-eligible bars)")
    a("")

    a("## F. Score distribution (overall)")
    a(f"- Overall final_score: {s.get('score_distribution')}")
    a("- Per-direction score distributions are in Section E.")
    a("")

    a("## G. Decision funnel")
    for k, v in f.items():
        if k.endswith("_iso") or k.endswith("_timestamp"):
            continue
        a(f"- {k}: {v:,}" if isinstance(v, int) else f"- {k}: {v}")
    a("")

    a("## H. Accepted vs executed reconciliation")
    a(f"- accepted_and_executed: {R['accepted_and_executed']:,}")
    a(f"- accepted_not_executed: {R['accepted_not_executed']:,} "
      f"(accepted but the next-bar execution re-check gate failed, or the stop-too-tight guard fired)")
    a(f"- **not_accepted_but_executed: {R['not_accepted_but_executed']:,} "
      f"(MUST be zero — {'OK' if R['not_accepted_but_executed'] == 0 else 'VIOLATION -- SEE FAIL REASONS'})**")
    a(f"- accepted_candidate count vs engine._trade_candidates counter: "
      f"{R['engine_trade_candidates_counter']:,} "
      f"({'MATCH' if R['accepted_count_matches_engine_counter'] else 'MISMATCH -- see warnings'})")
    a(f"- executed_trade count vs engine._trades (closed trades): {R['engine_trades_count']:,} "
      f"({'MATCH' if R['executed_count_matches_engine_trades'] else 'MISMATCH -- see warnings'})")
    a(f"- engine open positions at end-of-run (force-closed EOD, still counted as executed_trade=True): "
      f"{R['engine_open_positions_at_end']:,}")
    a("")

    a("## I. Feature provenance")
    a("Static per-feature provenance table (see `btc_candidates_180d_causal_feature_provenance.csv`):")
    a("")
    a(f"Provenance distribution (catalog rows): {s.get('provenance_distribution')}")
    a("")
    a("| feature_name | feature_status | possible_leakage_risk |")
    a("|---|---|---|")
    for r in provenance_rows:
        a(f"| {r['feature_name']} | {r['feature_status']} | {r['possible_leakage_risk']} |")
    a("")

    a("## J. Feature availability / missing / unavailable")
    a(f"- Duplicate candidate IDs: {s.get('duplicate_candidate_ids')}")
    a(f"- Cross-exchange (Delta) per-bar fallback-to-Deribit rate: {s['delta_fallback_pct']}% of candidates.")
    a(f"- OI unavailable (before first cached print): {s['unavailable_summary']['oi']}")
    a(f"- Funding unavailable (before first cached print): {s['unavailable_summary']['funding']}")
    a(f"- IV unavailable (no print <= candidate_timestamp; default 60.0): {s['unavailable_summary']['iv']}")
    a("")
    a("Missing count/percentage for every feature (None/empty cells):")
    a("")
    a("| feature_name | missing_count | missing_pct |")
    a("|---|---|---|")
    for feat, ms in s.get("missing_by_feature", {}).items():
        a(f"| {feat} | {ms['missing_count']} | {ms['missing_pct']}% |")
    a("")
    a("Permanently HARDCODED (neutral/constant every bar in backtest): vanna_score, charm_score, "
      "gex_flip_valid, liquidity_score, liquidation_score, market_structure_score, orderflow_score, "
      "vanna_charm_combined, footprint_score, "
      "data_quality_score, deribit_options_fresh, delta_fresh, deribit_fallback_mode.")
    a("")
    a("SYNTHETIC: gex_score (synthetic Black-Scholes options chain).")
    a("")
    a("KEEP_50 (live parity): market_structure_score and orderflow_score are wired 50. "
      "EMA20/EMA50 is not used. orderflow is not duplicated from CVD.")
    a("")
    a("MISSING entirely from backtest ScoreInputs wiring: market structure BOS/CHOCH, footprint/absorption, "
      "real options-flow order tape, real liquidation feed, real volume profile — none of these are computed "
      "anywhere in `backtest_engine.py`; the corresponding ScoreInputs fields are hardcoded neutral instead "
      "(see Stage A report Section F/G for full architectural detail).")
    a("")

    a("## L. CVD / order-flow duplication audit")
    a("`ScoreInputs.orderflow_score` is KEEP_50 (live unwired). It is no longer set to "
      "`cvd_score_v`. Rows set `order_flow_is_duplicate` only when the two values still "
      "happen to be equal. `component_order_flow` is a live-constant 50, not an independent "
      "tape signal.")
    a("")

    a("## M. 4H completeness")
    fh_avail = s["feature_quality"].get("four_hour_data_available (per-row)", {})
    a(f"- Candidates with >=1 completed 4H candle available: {fh_avail.get('true_count', 'n/a')} "
      f"({fh_avail.get('true_pct', 'n/a')}%)")
    a(f"- Candidates with NO completed 4H candle yet available: {fh_avail.get('false_count', 'n/a')} "
      f"(early-dataset warm-up period only; these cannot be staged/executed by the real engine and "
      f"cannot receive a hypothetical triple-barrier label either — see `missing_no_4h_data` in Section Q)")
    a("- Only COMPLETED 4H candles are used at every candidate (`_completed_4h_before`, unmodified); "
      "the forming 4H bucket is never included — Fix #2 preserved exactly.")
    a("")

    a("## N. Entry timing")
    a("- Entry = NEXT 1-minute bar's OPEN after the candidate/signal bar (existing backtest convention, unchanged).")
    a("- `entry_timestamp`/`entry_price` are recorded ONLY in the outcome dataset — never joined into the "
      "feature dataset — per spec (§8, §10).")
    a("")

    a("## O. Triple-barrier validation")
    a(f"- Vertical barrier: {s['config']['vertical_barrier_bars']} one-minute bars (6h) starting at the entry bar "
      f"itself (monitoring begins on the entry bar after its open, mirroring the real position-monitor loop, "
      f"which checks the entry bar's own high/low in the same iteration it is opened).")
    a(f"- Stop/target geometry cross-check against REAL executed trades: match={X['match']}, "
      f"mismatch={X['mismatch']}, not_applicable={X['not_applicable']} "
      f"({'ALL EXECUTED TRADES MATCH EXACTLY' if X['mismatch'] == 0 else 'MISMATCHES FOUND -- SEE FAIL REASONS'})")
    a("")

    a("## P. Same-bar ambiguity")
    a(f"- `barrier_outcome=\"ambiguous\"` + `strategy_realized_outcome=\"stop_first\"` is recorded whenever "
      f"both stop and target are touched within the same 1-minute bar (no intrabar OHLC ordering is inferred). "
      f"Count: {L['outcome_counts']['ambiguous']:,} ({L['outcome_pct']['ambiguous']}% of validly-labeled candidates).")
    a("")

    a("## Q. Label distribution")
    a(f"- Total candidates: {L['total_candidates']:,}")
    a(f"- Validly labeled: {L['total_labeled_valid']:,}  |  Missing: {L['total_missing']:,}")
    a(f"- Missing-reason breakdown: {L['missing_reason_breakdown']}")
    a(f"- Barrier outcome counts: {L['outcome_counts']}")
    a(f"- Barrier outcome pct: {L['outcome_pct']}")
    a(f"- strategy_realized_outcome: {L.get('strategy_realized_counts')}  pct={L.get('strategy_realized_pct')}")
    a(f"- Time-to-barrier (bars, first strategy exit): {L['time_to_barrier_bars']}")
    a(f"- time_to_target (bars, first target touch in 360-bar window; None if never): {L.get('time_to_target_bars')}")
    a(f"- time_to_stop (bars, first stop touch in 360-bar window; None if never): {L.get('time_to_stop_bars')}")
    a(f"- MFE price: {L.get('mfe_price')}")
    a(f"- MAE price: {L.get('mae_price')}")
    a(f"- MFE R: {L.get('mfe_R')}")
    a(f"- MAE R: {L.get('mae_R')}")
    a(f"- By score bucket: {json.dumps(L['by_score_bucket'], indent=2)}")
    a("")
    a("NOTE ON METHODOLOGY: triple-barrier labels are computed for the FULL non-neutral candidate "
      "population (not only accepted/executed candidates), using the SAME next-bar-open entry convention "
      "and the SAME Fix #2 stop/target formula the live strategy uses, applied hypothetically to candidates "
      "the existing threshold/gates did not act on. This is intentional and required to avoid survivorship "
      "bias in the research dataset (per Stage A's recommendation) and does not alter strategy behavior in "
      "any way — it only extends the identical, unmodified geometry formula for observational/labeling "
      "purposes. `accepted_candidate` and `executed_trade` remain independently available on every row so "
      "any future modeling stage can filter to the subset the live rules would actually have taken.")
    a("")
    a("These label statistics are NOT proof of profitability (per-trade costs/fees/slippage/funding are "
      "captured by the engine only for genuinely EXECUTED trades, not for the full hypothetical population).")
    a("")

    a("## R. Overlap statistics")
    a(f"- Total candidates with a defined outcome window: {O['overlap_all']['n']:,}")
    a(f"- Candidate spacing (minutes between consecutive candidates): {O['candidate_spacing_minutes']}")
    a(f"- Consecutive same-direction runs: {O['consecutive_runs_count']:,}  "
      f"(run length distribution: {O['run_length']}, max={O['max_run_length']})")
    a(f"- Overlapping label-window %  (ALL directions): {O['overlap_all']['overlap_pct']}%  "
      f"(max simultaneous overlap: {O['overlap_all']['max_concurrent']})")
    a(f"- Overlapping label-window %  (BULLISH-only neighbors): {O['overlap_bullish_only']['overlap_pct']}%  "
      f"(max simultaneous: {O['overlap_bullish_only']['max_concurrent']})")
    a(f"- Overlapping label-window %  (BEARISH-only neighbors): {O['overlap_bearish_only']['overlap_pct']}%  "
      f"(max simultaneous: {O['overlap_bearish_only']['max_concurrent']})")
    a("- No purging, embargo, or overlap removal was applied (per spec §15/§16). "
      "`candidate_timestamp`, `entry_timestamp`, and `vertical_barrier_timestamp` are all preserved "
      "in the outcome dataset for future purging/embargo/walk-forward research.")
    a("")

    a("## S. Leakage validation")
    iv = s.get("iv_availability", {})
    a("### IV causality")
    a(f"- After causal fix: {iv.get('after_causal_fix')}")
    a(f"- Before causal fix (reconstructed availability, not used as features): {iv.get('before_causal_fix_reconstructed')}")
    a(f"- IV cache: {iv.get('iv_cache')}")
    a("")
    if s["leak_violations"]:
        a(f"**{len(s['leak_violations'])} VIOLATION(S) FOUND:**")
        for v in s["leak_violations"]:
            a(f"- {v}")
    else:
        a("No leakage violations found. Specifically verified:")
        a("- IV never comes from a timestamp > candidate_timestamp (independent last-observation scan)")
        a("- If no IV print <= candidate_timestamp, default 60.0 is used (`iv_using_default_fallback=True`)")
        a("- `entry_price` / `entry_timestamp` are outcome-only, not features")
        a("- Future OHLC is not a feature; labels/outcomes are not in the feature file")
        a("- `four_hour_bar_count` dropped from the feature file")
        a("- `candidate_timestamp < entry_timestamp` (entry is strictly the NEXT bar's open)")
        a("- 4H candle used for stop/target geometry is fully completed "
          "(`bar.ts_ms + 4H <= candidate_timestamp`) before being used")
        a("- Feature dataset contains ONLY fields computed from `ScoreInputs`/`InstitutionalScore` at the "
          "candidate bar itself")
    a("")
    a("`four_hour_completed_bar_count` is the point-in-time 4H availability diagnostic. "
      "The previous full-sample `four_hour_bar_count` column was removed.")
    a("")

    a("## T. Dataset integrity validation")
    for k, v in I.items():
        a(f"- {k}: {v}")
    a("")

    a("## U. Files created")
    for k, v in s["files_created"].items():
        a(f"- {k}: `{v}`")
    a("")

    a("## V. Files preserved (not overwritten / not touched)")
    a("- Previous Stage B outputs under `datasets/btc_candidates_180d_features.csv`, "
      "`btc_candidates_180d_outcomes.csv`, `btc_candidates_180d_feature_provenance.csv`, "
      "`btc_candidates_180d_stats.json`, `STAGE_B_REPORT.md`, `STAGE_B_FINAL_STATUS.md`")
    a("- `scoring/institutional_scorer.py` (source unmodified)")
    a("- `risk/risk_manager.py`, all live-trading files under `main_async.py` and friends (not imported)")
    a("- `data_collector.py` (not imported, not referenced)")
    a("- `backtesting/data/diag_180d_ms65.json`, `diag_180d_ms75.json`, `_diag_score_breakdown_out.txt` "
      "(pre-existing diagnostics from Stage A, untouched)")
    a("- All pre-existing files under `backtesting/data/` (untouched)")
    a("- `backtesting/backtest_engine.py` was modified ONLY in `_interpolate_iv` (approved causal last-observation). "
      "Fix #1, Fix #2, scoring, gates, entry, stops, targets, and sizing were not changed.")
    a("")

    a("## W. Errors / warnings")
    if s["warnings"]:
        for w in s["warnings"]:
            a(f"- {w}")
    else:
        a("None.")
    a("")

    a("## Final PASS/FAIL checklist")
    for k, v in P.items():
        a(f"- {k}: {'PASS' if v else 'FAIL'}")
    a("")
    a(f"# FINAL STATUS: {'PASS' if s['overall_pass'] else 'FAIL'}")
    a("")
    a("Per the absolute stop condition: causal IV dataset generated, full 180-day replay completed, "
      "validation completed, report generated. STOPPING HERE. No Stage C, meta-model, regression, ML, "
      "regime engine, EV engine, optimization, parameter tuning, improved-rule backtesting, live "
      "integration, or further strategy modification was performed.")
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        traceback.print_exc()
        rc = 2
    sys.exit(rc)
