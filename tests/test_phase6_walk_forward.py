"""Phase 6 — walk-forward, purged CV, PBO/DSR/bootstrap, 8-regime and checklist tests.

Everything here is deterministic (seeded generators, hypothesis with a fixed
deadline/seed) and fast: no real data files are read and every engine uses
small synthetic series. The full-scale execution lives in tools/phase6_run.py.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from walkforward.data import BACKTEST_DATA, PROVENANCE_REAL, BarSeries

BACKTEST_CSV = BACKTEST_DATA / "deribit_BTC-PERPETUAL_1m.csv"
REPO_FILE = BACKTEST_CSV if BACKTEST_CSV.exists() else Path(__file__).resolve()
from walkforward.engine import (
    MIN_DATA_QUALITY,
    SCORE_TRADE_THRESHOLD,
    SCORE_WATCH_THRESHOLD,
    Decision,
    WalkForwardEngine,
    build_features,
    build_trade,
    decide,
)
from walkforward.overfitting import (
    InsufficientSample,
    block_bootstrap_ci,
    bootstrap_report,
    deflated_sharpe_ratio,
    optimal_block_length,
    probability_of_backtest_overfitting,
    stationary_bootstrap_indices,
)
from walkforward.purged_cv import (
    LeakageError,
    make_samples,
    purged_kfold,
    purged_walk_forward,
    verify_no_overlap,
    verify_purge,
)
from walkforward.regimes import (
    ALL_REGIMES,
    R_MICROSTRUCTURE,
    R_VOLATILITY,
    RegimeAnalyzer,
    RegimeError,
    RegimeObservation,
    UNKNOWN,
    adwin_drift,
    classify_funding_oi,
    classify_microstructure,
    classify_volatility,
    multi_level_obi,
    pelt_changepoints,
)
from walkforward.runner import (
    CHECKLIST_ITEMS,
    assert_real_provenance,
    evaluate_checklist,
    promotion_decision,
)

from walkforward.runner import _select_accumulation  # noqa: E402  (white-box helper)
from walkforward.windows import KIND_ACCUM_30, KIND_WALK_FORWARD, WindowSpec

BAR_MS = 60_000
HOUR_MS = 3_600_000
DAY_MS = 86_400_000


# ── synthetic series helpers ─────────────────────────────────────────────────
def make_bars(
    n: int,
    *,
    start_ms: int = 1_785_000_000_000,
    bar_ms: int = BAR_MS,
    seed: int = 7,
    start_price: float = 65_000.0,
) -> List[Dict[str, Any]]:
    """Deterministic 1-minute-style bars: sine drift + seeded noise."""
    rng = np.random.default_rng(seed)
    bars: List[Dict[str, Any]] = []
    price = start_price
    for k in range(n):
        drift = 2.0 * math.sin(2.0 * math.pi * k / 240.0)
        step = drift + float(rng.normal(0.0, 8.0))
        o = price
        price = max(1.0, price + step)
        c = price
        bars.append(
            {
                "ts_ms": start_ms + k * bar_ms,
                "open": o,
                "high": max(o, c) + 2.0,
                "low": min(o, c) - 2.0,
                "close": c,
                "volume": float(rng.uniform(10.0, 200.0)),
                "bid": c - 0.5,
                "ask": c + 0.5,
            }
        )
    return bars


def make_feats(
    *,
    rv: float | None = 0.5,
    trend: float | None = 0.001,
    mom5: float | None = 0.0005,
    volume_ratio: float | None = 1.5,
    close: float | None = 65_000.0,
    volume: float | None = 100.0,
    rv_history: List[float] | None = None,
) -> Dict[str, Any]:
    if rv_history is None:
        rv_history = [0.4, 0.5, 0.6, 0.55, 0.45]
    return {
        "rv": rv,
        "trend": trend,
        "mom5": mom5,
        "volume_ratio": volume_ratio,
        "close": close,
        "volume": volume,
    }, rv_history


# ══════════════════════════════════════════════════════════════════════════════
#  1. Decision kernel — 3-pillar flags
# ══════════════════════════════════════════════════════════════════════════════
class TestDecideKernel:
    def test_all_pillars_pass_when_inputs_present(self):
        feats, hist = make_feats()
        out = decide(feats, rv_history=hist)
        assert out["deribit_filter_pass"] is True
        assert out["binance_perp_reference_pass"] is True
        assert out["delta_trigger_pass"] is True
        assert out["valid_signal"] is True
        assert out["data_quality_score"] == 100.0
        assert not out["blocked_by_stale"]

    def test_missing_rv_blocks_stale_and_fails_closed(self):
        feats, hist = make_feats(rv=None)
        out = decide(feats, rv_history=hist)
        assert out["deribit_filter_pass"] is False
        assert out["blocked_by_stale"] is True
        assert out["valid_signal"] is False
        assert out["decision"] == "NO_TRADE"
        assert out["data_quality_score"] < MIN_DATA_QUALITY

    def test_extreme_vol_pct_degrades_data_quality(self):
        # rv above every history element -> vol_pct == 1.0 >= 0.95 extreme band.
        feats, _ = make_feats(rv=0.9, rv_history=[0.1, 0.2, 0.3])
        out = decide(feats, rv_history=[0.1, 0.2, 0.3])
        assert out["data_quality_score"] <= 60.0
        assert out["vol_pct"] == 1.0

    def test_no_confirmation_is_a_terminal_reason(self):
        # Flat trend/momentum (50) + neutral participation (50) + normal vol (75)
        # -> score 57.5, inside the +/-10 dead band around 50.
        feats, hist = make_feats(trend=0.0, mom5=0.0, volume_ratio=None, rv=0.5)
        out = decide(feats, rv_history=hist)
        assert out["score"] == pytest.approx(0.45 * 50 + 0.25 * 50 + 0.30 * 75)
        assert out["confirmation_pass"] is False
        assert out["primary_reason"] == "NO_CONFIRMATION"
        assert out["decision"] == "NO_TRADE"

    def test_bias_requires_trend_momentum_agreement(self):
        feats, hist = make_feats(trend=0.01, mom5=-0.01)
        out = decide(feats, rv_history=hist)
        assert out["bias"] == "NEUTRAL"
        assert out["components"]["trend"] == 50.0

    def test_score_thresholds_declared_and_reachable(self):
        feats, hist = make_feats(trend=0.02, mom5=0.01, volume_ratio=3.0, rv=0.5)
        out = decide(feats, rv_history=hist)
        assert out["score"] > 50.0
        if out["score"] >= SCORE_TRADE_THRESHOLD:
            assert out["decision"] == "TRADE_CANDIDATE"
        elif out["score"] >= SCORE_WATCH_THRESHOLD:
            assert out["decision"] == "WATCH"
        else:
            assert out["decision"] == "NO_TRADE"

    @settings(max_examples=25, deadline=None)
    @given(
        trend=st.floats(-0.05, 0.05, allow_nan=False),
        mom5=st.floats(-0.05, 0.05, allow_nan=False),
        vol_ratio=st.floats(0.0, 5.0, allow_nan=False),
        rv=st.floats(0.05, 2.0, allow_nan=False),
    )
    def test_score_is_bounded_and_decision_vocabulary_is_closed(self, trend, mom5, vol_ratio, rv):
        hist = [0.3, 0.5, 0.7, 0.9, 1.1]
        feats, _ = make_feats(trend=trend, mom5=mom5, volume_ratio=vol_ratio, rv=rv)
        out = decide(feats, rv_history=hist)
        assert 0.0 <= out["score"] <= 100.0
        assert out["decision"] in {"NO_TRADE", "WATCH", "TRADE_CANDIDATE"}
        if out["valid_signal"]:
            assert out["deribit_filter_pass"]
            assert out["binance_perp_reference_pass"]
            assert out["delta_trigger_pass"]


# ══════════════════════════════════════════════════════════════════════════════
#  2. Features and trade construction — causality and costs
# ══════════════════════════════════════════════════════════════════════════════
class TestFeaturesAndTrades:
    def test_build_features_are_past_only(self):
        bars = make_bars(120)
        for i in (60, 100, 119):
            feats = build_features(bars, i)
            assert feats["close"] == bars[i]["close"]
            # Trailing 61-bar realised vol reproduced independently.
            closes = np.asarray([b["close"] for b in bars[i - 60 : i + 1]])
            sd = float(np.std(np.diff(np.log(closes)), ddof=1))
            assert math.isclose(feats["rv"], sd * math.sqrt(525_600.0), rel_tol=1e-9)

    def test_build_trade_pays_costs_on_both_legs(self):
        bars = make_bars(120, seed=3)
        eng = WalkForwardEngine(bars, notional_usd=1_000.0)
        w = WindowSpec(
            kind=KIND_WALK_FORWARD, start_ms=bars[80]["ts_ms"],
            end_ms=bars[110]["ts_ms"] + BAR_MS, warmup_ms=0,
            provenance=PROVENANCE_REAL, bar_ms=BAR_MS, label="t",
        )
        res = eng.evaluate(w, collect_regimes=False)
        if res.trades:
            t = res.trades[0]
            assert t.fee_usd == pytest.approx(2 * 1_000.0 * 5.0 / 10_000.0)
            assert t.slippage_usd == pytest.approx(2 * 1_000.0 * 1.0 / 10_000.0)
            assert t.gross_return != 0.0 or t.net_return != 0.0

    def test_build_trade_returns_none_for_non_candidates(self):
        bars = make_bars(120, seed=3)
        d = Decision(
            index=0, ts_ms=int(bars[0]["ts_ms"]), score=10.0, decision="NO_TRADE",
            bias="NEUTRAL", valid_signal=False, deribit_filter_pass=True,
            binance_perp_reference_pass=True, delta_trigger_pass=True,
            confirmation_pass=False, data_quality_score=100.0,
            primary_reason="SCORE_BELOW_THRESHOLD",
        )
        assert build_trade(d, bars, 0, horizon_ms=60_000, notional_usd=1_000.0,
                           sigma_annualized=0.5) is None


# ══════════════════════════════════════════════════════════════════════════════
#  3. evaluate() — window integrity and regime coverage
# ══════════════════════════════════════════════════════════════════════════════
class TestEvaluate:
    def _window(self, bars, lo: int, hi: int) -> WindowSpec:
        return WindowSpec(
            kind=KIND_WALK_FORWARD, start_ms=bars[lo]["ts_ms"],
            end_ms=bars[hi]["ts_ms"] + BAR_MS, warmup_ms=0,
            provenance=PROVENANCE_REAL, bar_ms=BAR_MS, label=f"t{lo}_{hi}",
        )

    def test_every_window_bar_is_reported(self):
        bars = make_bars(400, seed=11)
        eng = WalkForwardEngine(bars)
        res = eng.evaluate(self._window(bars, 80, 300))
        ts = [int(b["ts_ms"]) for b in bars[80:301]]
        reported = [d.ts_ms for d in res.decisions]
        assert reported == ts  # chronological, complete, nothing dropped

    def test_metrics_and_regime_coverage_present(self):
        bars = make_bars(400, seed=11)
        eng = WalkForwardEngine(bars)
        res = eng.evaluate(self._window(bars, 80, 300))
        for key in ("decision_count", "trade_count", "expectancy_after_costs", "var_95"):
            assert key in res.metrics
        assert set(res.regime_coverage) == set(ALL_REGIMES)
        assert res.satisfied is True

    def test_scaler_note_records_train_only_fit(self):
        bars = make_bars(400, seed=11)
        eng = WalkForwardEngine(bars)
        res = eng.evaluate(self._window(bars, 80, 300), train_end_ms=int(bars[80]["ts_ms"]))
        assert any("strictly before" in n for n in res.notes)

    def test_empty_window_is_a_recorded_not_satisfied_result(self):
        bars = make_bars(400, seed=11)
        eng = WalkForwardEngine(bars)
        gap_window = WindowSpec(
            kind=KIND_WALK_FORWARD,
            start_ms=int(bars[-1]["ts_ms"]) + DAY_MS,
            end_ms=int(bars[-1]["ts_ms"]) + DAY_MS + BAR_MS,
            warmup_ms=0, provenance=PROVENANCE_REAL, bar_ms=BAR_MS, label="gap",
        )
        res = eng.evaluate(gap_window)
        assert res.satisfied is False
        assert res.decisions == []


# ══════════════════════════════════════════════════════════════════════════════
#  4. walk_forward() — purging, embargo, untouched test, determinism
# ══════════════════════════════════════════════════════════════════════════════
class TestWalkForward:
    def _engine(self):
        bars = make_bars(144, bar_ms=HOUR_MS, seed=5)  # 6 days of hourly bars
        return WalkForwardEngine(
            bars, bar_ms=HOUR_MS, horizon_ms=HOUR_MS, provenance=PROVENANCE_REAL
        )

    def test_folds_are_purged_embargoed_and_chronological(self):
        eng = self._engine()
        splits, results = eng.walk_forward(
            train_days=2.0, val_days=1.0, test_days=1.0, embargo_ms=HOUR_MS,
        )
        assert splits and len(splits) == len(results)
        samples = make_samples([int(b["ts_ms"]) for b in eng.bars], horizon_ms=HOUR_MS)
        for sp in splits:
            assert sp.n_train > 0 and sp.n_val > 0 and sp.n_test > 0
            verify_no_overlap(
                [samples[i].ts_ms for i in sp.train_idx],
                [samples[i].ts_ms for i in sp.test_idx],
                what="fold",
            )
            verify_purge(samples, sp, purge_ms=sp.purge_ms)
            assert sp.embargoed > 0  # the declared embargo band actually excluded bars
            # Test blocks advance strictly forward — no fold reuses an earlier test span.
        test_starts = [sp.test_start_ms for sp in splits]
        assert test_starts == sorted(test_starts)
        assert len(set(test_starts)) == len(test_starts)

    def test_walk_forward_is_deterministic(self):
        eng = self._engine()
        _, r1 = eng.walk_forward(train_days=2.0, val_days=1.0, test_days=1.0)
        _, r2 = eng.walk_forward(train_days=2.0, val_days=1.0, test_days=1.0)
        rows1 = [res.summary_row() for res in r1]
        rows2 = [res.summary_row() for res in r2]
        assert rows1 == rows2

    def test_final_test_is_untouched_by_train(self):
        eng = self._engine()
        splits, _ = eng.walk_forward(
            train_days=2.0, val_days=1.0, test_days=1.0, embargo_ms=HOUR_MS,
        )
        samples = make_samples([int(b["ts_ms"]) for b in eng.bars], horizon_ms=HOUR_MS)
        for sp in splits:
            train_ts = {samples[i].ts_ms for i in sp.train_idx}
            val_ts = {samples[i].ts_ms for i in sp.val_idx}
            test_ts = [samples[i].ts_ms for i in sp.test_idx]
            assert not (train_ts & set(test_ts))
            assert not (val_ts & set(test_ts))
            # nothing from the test span may appear in train/val
            assert max(train_ts) < sp.test_start_ms
            assert max(val_ts) < sp.test_start_ms


class TestPurgedCVGuards:
    def test_verify_no_overlap_raises_on_leakage(self):
        with pytest.raises(LeakageError):
            verify_no_overlap([1, 2, 3], [3, 4, 5], what="x")

    def test_verify_purge_raises_when_declared_purge_was_not_applied(self):
        samples = make_samples([k * HOUR_MS for k in range(48)], horizon_ms=HOUR_MS)
        split = purged_walk_forward(
            samples, train_ms=24 * HOUR_MS, val_ms=2 * HOUR_MS, test_ms=2 * HOUR_MS,
            purge_ms=0, embargo_ms=0,
        )[0]
        assert split.n_train > 0 and split.n_val > 0 and split.n_test > 0
        verify_purge(samples, split, purge_ms=0)  # consistent: nothing declared, nothing applied
        # Declaring a purge band the split never applied must raise.
        with pytest.raises(LeakageError):
            verify_purge(samples, split, purge_ms=10 * HOUR_MS)

    def test_purged_kfold_assigns_every_sample_to_test_exactly_once(self):
        samples = make_samples([k * HOUR_MS for k in range(48)], horizon_ms=HOUR_MS)
        folds = purged_kfold(samples, n_splits=4, purge_ms=HOUR_MS, embargo_ms=0)
        assert len(folds) == 4
        test_union = sorted(i for f in folds for i in f.test_idx)
        assert test_union == list(range(48))  # contiguous CSCV blocks tile the series
        for f in folds:
            assert not (set(f.train_idx) & set(f.test_idx))
            # CSCV folds keep train on BOTH sides of the test block, so the
            # walk-forward-only verify_purge (train strictly before test) does
            # not apply here; the tiling + no-overlap checks are the guards.


# ══════════════════════════════════════════════════════════════════════════════
#  5. PBO / DSR / block bootstrap
# ══════════════════════════════════════════════════════════════════════════════
class TestOverfittingControls:
    def test_pbo_zero_when_is_winner_dominates_oos(self):
        rng = np.random.default_rng(7)
        n_trials, n_blocks, block = 4, 6, 30
        mat = rng.normal(0.0, 0.01, size=(n_trials, n_blocks * block))
        mat[0] += 0.05  # trial 0 wins in-sample AND out-of-sample everywhere
        res = probability_of_backtest_overfitting(mat, n_blocks=n_blocks)
        assert res.supported and res.pbo == 0.0

    def test_pbo_is_bounded_and_supported_on_noise(self):
        rng = np.random.default_rng(11)
        mat = rng.normal(0.0, 0.01, size=(12, 120))
        res = probability_of_backtest_overfitting(mat, n_blocks=10)
        assert res.supported and 0.0 <= res.pbo <= 1.0

    def test_pbo_rejects_degenerate_inputs(self):
        with pytest.raises(InsufficientSample):
            probability_of_backtest_overfitting(np.zeros(10))  # not a 2-D matrix
        res = probability_of_backtest_overfitting(np.zeros((3, 5)), n_blocks=10)
        assert not res.supported  # too few periods for the requested blocks
        res = probability_of_backtest_overfitting(np.zeros((1, 100)), n_blocks=10)
        assert not res.supported

    def test_dsr_deflates_with_trial_count(self):
        rng = np.random.default_rng(13)
        rets = list(rng.normal(0.001, 0.01, size=500))
        small = deflated_sharpe_ratio(rets, n_trials=2)
        big = deflated_sharpe_ratio(rets, n_trials=10_000)
        assert small.supported and big.supported
        assert big.dsr < small.dsr  # more trials -> harsher deflation

    def test_dsr_unsupported_on_short_series(self):
        res = deflated_sharpe_ratio([0.01, 0.02], n_trials=12)
        assert not res.supported

    def test_block_bootstrap_ci_contains_point(self):
        rng = np.random.default_rng(17)
        rets = list(rng.normal(0.001, 0.01, size=300))
        res = block_bootstrap_ci(rets, n_boot=200, seed=20261107)
        assert res.supported
        assert res.ci_low <= res.point <= res.ci_high
        assert res.method == "stationary"
        circ = block_bootstrap_ci(rets, n_boot=200, method="circular", seed=20261107)
        assert circ.method == "circular" and circ.ci_low <= circ.point <= circ.ci_high

    def test_stationary_indices_preserve_length_and_values(self):
        rng = np.random.default_rng(19)
        idx = stationary_bootstrap_indices(100, 7, rng)
        assert idx.size == 100
        assert set(idx.tolist()) <= set(range(100))
        assert optimal_block_length(list(rng.normal(0, 0.01, 200))) <= 200 // 4 + 1

    def test_bootstrap_report_runs_end_to_end(self):
        rng = np.random.default_rng(23)
        rets = list(rng.normal(0.002, 0.01, size=250))
        rep = bootstrap_report(rets, n_boot=200, seed=1)
        assert rep["block_length"] >= 1
        for key in ("expectancy_stationary", "expectancy_circular", "expectancy_iid",
                    "sharpe_stationary", "sharpe_circular", "sharpe_iid"):
            assert rep[key]["supported"]
            assert rep[key]["statistic"] in {"expectancy", "sharpe"}
            assert rep[key]["ci_low"] <= rep[key]["point"] <= rep[key]["ci_high"]


# ══════════════════════════════════════════════════════════════════════════════
#  6. Eight regimes — including order-book microstructure — and drift
# ══════════════════════════════════════════════════════════════════════════════
class TestRegimes:
    def test_all_eight_regimes_are_declared(self):
        assert len(ALL_REGIMES) == 8
        assert R_MICROSTRUCTURE in ALL_REGIMES
        assert R_VOLATILITY in ALL_REGIMES

    def test_microstructure_requires_real_multi_level_depth(self):
        assert classify_microstructure(obi=None, depth_velocity_top3=None,
                                       flicker_ratio=None, resilience_ms=None,
                                       toxicity=None, n_levels=1) == UNKNOWN
        state = classify_microstructure(obi=0.5, depth_velocity_top3=None,
                                        flicker_ratio=None, resilience_ms=None,
                                        toxicity=None, n_levels=3)
        assert state == "MICRO_BID_SKEW"
        state = classify_microstructure(obi=-0.5, depth_velocity_top3=None,
                                        flicker_ratio=None, resilience_ms=None,
                                        toxicity=None, n_levels=3)
        assert state == "MICRO_ASK_SKEW"

    def test_multi_level_obi_uses_depth_not_price_alone(self):
        bids = [(100.0, 5.0), (99.0, 5.0), (98.0, 5.0)]
        asks = [(101.0, 1.0), (102.0, 1.0), (103.0, 1.0)]
        obi = multi_level_obi(bids, asks)
        assert obi is not None and obi > 0  # deep bid side

    def test_funding_oi_quadrants(self):
        assert classify_funding_oi(0.01, 0.01) == "LONG_BUILDUP"
        assert classify_funding_oi(0.01, -0.01) == "SHORT_COVERING"
        assert classify_funding_oi(-0.01, 0.01) == "SHORT_BUILDUP"
        assert classify_funding_oi(-0.01, -0.01) == "LONG_FLUSH"
        assert classify_funding_oi(0.0, 0.0) == UNKNOWN

    def test_volatility_percentile_bands(self):
        hist = [0.1] * 10 + [1.0]
        assert classify_volatility(1.5, hist) == "VOL_EXTREME"
        assert classify_volatility(0.05, hist) == "VOL_LOW"
        assert classify_volatility(0.5, hist) in {"VOL_NORMAL", "VOL_HIGH", UNKNOWN}

    def test_analyzer_rejects_undeclared_states(self):
        obs = RegimeObservation(ts_ms=1, states={R_VOLATILITY: "NOT_A_STATE"})
        with pytest.raises(RegimeError):
            RegimeAnalyzer().add(obs)

    def test_adwin_detects_a_real_mean_shift_and_ignores_constant(self):
        ts = [k * 1_000 for k in range(600)]
        shift = [0.0] * 300 + [5.0] * 300
        assert len(adwin_drift(shift, ts, regime=R_VOLATILITY)) >= 1
        assert adwin_drift([1.0] * 300, ts[:300], regime=R_VOLATILITY) == []

    def test_pelt_runs_and_is_deterministic(self):
        ts = [k * 1_000 for k in range(200)]
        vals = [0.0] * 100 + [3.0] * 100
        cps1 = pelt_changepoints(vals, ts, regime=R_VOLATILITY)
        cps2 = pelt_changepoints(vals, ts, regime=R_VOLATILITY)
        assert [c.ts_ms for c in cps1] == [c.ts_ms for c in cps2]
        assert any(90_000 <= c.ts_ms <= 110_000 for c in cps1)

    def test_evaluate_surfaces_microstructure_from_real_l2_bars(self):
        # Real multi-level depth attached to synthetic bars -> non-UNKNOWN micro state.
        bars = make_bars(300, seed=29)
        for k, b in enumerate(bars):
            bids = [(b["close"] - 1.0, 3.0), (b["close"] - 2.0, 3.0)]
            asks = [(b["close"] + 1.0, 1.0), (b["close"] + 2.0, 1.0)]
            b["bids"], b["asks"] = bids, asks
            b["spread_bps"] = 2.0 / b["close"] * 10_000.0
            b["depth_usd"] = 200_000.0
        eng = WalkForwardEngine(bars)
        w = WindowSpec(
            kind=KIND_WALK_FORWARD, start_ms=bars[80]["ts_ms"],
            end_ms=bars[200]["ts_ms"] + BAR_MS, warmup_ms=0,
            provenance=PROVENANCE_REAL, bar_ms=BAR_MS, label="l2",
        )
        res = eng.evaluate(w)
        assert res.regime_coverage[R_MICROSTRUCTURE] > 0.0
        states = {obs.states[R_MICROSTRUCTURE] for obs in res.regime_observations}
        assert states <= {"MICRO_BALANCED", "MICRO_BID_SKEW", "MICRO_ASK_SKEW",
                          "MICRO_SPOOFING", "MICRO_THIN_FRAGILE", "MICRO_RESILIENT"}
        assert UNKNOWN not in states


# ══════════════════════════════════════════════════════════════════════════════
#  7. Runner helpers — shortfall honesty, checklist, promotion gates
# ══════════════════════════════════════════════════════════════════════════════
class TestRealProvenanceInvariant:
    """GATE 2 — Phase 6 must refuse synthetic sources outright."""

    def _series(self, provenance: str, source: str, bars=None) -> BarSeries:
        return BarSeries(
            name="s", bars=bars if bars is not None else make_bars(5),
            provenance=provenance, source_path=source,
        )

    def test_synthetic_provenance_is_rejected(self):
        bad = self._series("SYNTHETIC_SMOKE", str(REPO_FILE))
        with pytest.raises(ValueError):
            assert_real_provenance({"s": bad})

    def test_missing_source_file_is_rejected(self):
        bad = self._series(PROVENANCE_REAL, "E:/V33_Complete_Download/V 3.3/nope.csv")
        with pytest.raises(FileNotFoundError):
            assert_real_provenance({"s": bad})

    def test_empty_series_map_is_rejected(self):
        with pytest.raises(ValueError):
            assert_real_provenance({})

    def test_real_backtest_csv_is_accepted(self):
        real = BACKTEST_CSV
        assert real.exists(), f"real bar file missing: {real}"
        good = self._series(PROVENANCE_REAL, str(real))
        rows = assert_real_provenance({"deribit_BTC-PERPETUAL_1m": good})
        assert rows[0]["provenance"] == PROVENANCE_REAL
        assert rows[0]["n_bars"] > 0


class TestRunnerHelpers:
    def test_accumulation_shortfall_is_reported_never_fabricated(self):
        bars = make_bars(3 * 24 * 60, seed=31)  # only 3 continuous days
        window, res, shortfall = _select_accumulation(
            bars, {}, 30.0, KIND_ACCUM_30, "accumulation_30d"
        )
        assert window is None and res is None
        assert shortfall["satisfied"] is False
        assert shortfall["shortfall_days"] > 26.0
        assert "NOT fabricated" in shortfall["reason"]

    def test_accumulation_builds_when_data_supports_it(self):
        bars = make_bars(31 * 24, bar_ms=HOUR_MS, seed=37)  # 31 continuous hourly-bar days
        window, res, shortfall = _select_accumulation(
            bars, {"bar_ms": HOUR_MS, "horizon_ms": HOUR_MS},
            30.0, KIND_ACCUM_30, "accumulation_30d",
        )
        assert shortfall is None and window is not None and res is not None
        assert window.span_days >= 29.9
        assert res.satisfied is True

    def _mini_run(self) -> Dict[str, Any]:
        """A small but structurally complete run dict for the checklist."""
        fold_row = {
            "fold": 0, "n_train": 48, "n_val": 24, "n_test": 24,
            "purged_train": 1, "purged_val": 1, "embargoed": 1,
            "embargo_ms": 0, "satisfied": True, "decision_count": 24,
            "trade_count": 2, "expectancy_after_costs": 1.5,
        }
        return {
            "walk_forward_rows": [fold_row],
            "trials": [{"trial": i, "threshold": 70.0 + 5 * i,
                        "barrier_multiple": 2.0, "mean_block_return": 0.001}
                       for i in range(12)],
            "pbo": {"pbo": 0.25, "supported": True, "interpretation": "elevated overfitting risk",
                    "n_trials": 12, "n_blocks": 10},
            "dsr": {"dsr": 0.97, "supported": True, "interpretation": "significant after deflation",
                    "n_trials": 12},
            "bootstrap": {"supported": True, "statistic": "expectancy", "point": 0.001,
                          "ci_low": -0.001, "ci_high": 0.003, "level": 0.95,
                          "method": "stationary", "block_length": 5, "n_boot": 200},
            "accum30_rows": [{"satisfied": True, "decision_count": 100, "trade_count": 5,
                              "expectancy_after_costs": 2.0}],
            "accum90_rows": [{"satisfied": False, "evaluated": False,
                              "requested_days": 90.0, "available_continuous_days": 30.0,
                              "shortfall_days": 60.0, "reason": "no continuous run"}],
            "diagnostic_rows": [{"window_label": "utc_day_1", "decision_count": 10}],
            "microstructure": {"n_l2_bars": 500, "evaluated": True,
                               "state_counts": {"MICRO_BID_SKEW": 10}},
        }

    def test_checklist_scores_all_eleven_items(self):
        run = self._mini_run()
        rows = evaluate_checklist(run)
        assert len(rows) == 11
        assert [c["n"] for c in rows] == list(range(1, 12))
        assert all(c["result"] == "PASS" for c in rows)
        assert all(c["evidence"] for c in rows)
        assert [c["item"] for c in rows] == list(CHECKLIST_ITEMS)

    def test_checklist_fails_when_purge_missing(self):
        run = self._mini_run()
        run["walk_forward_rows"] = [{**run["walk_forward_rows"][0],
                                     "purged_train": 0, "purged_val": 0}]
        rows = evaluate_checklist(run)
        assert rows[0]["result"] == "FAIL"

    def test_promotion_defaults_to_not_promoted_on_weak_numbers(self):
        run = self._mini_run()
        run["accum30_rows"] = [{"satisfied": True, "expectancy_after_costs": -1.5}]
        run["pbo"] = {"pbo": 0.7, "supported": True, "interpretation": "overfit"}
        run["dsr"] = {"dsr": 0.4, "supported": True, "interpretation": "not significant"}
        decision = promotion_decision(run)
        assert decision["verdict"] == "NOT_PROMOTED"
        assert len(decision["reasons"]) >= 3

    def test_promotion_requires_every_gate(self):
        run = self._mini_run()
        decision = promotion_decision(run)
        # Even with the healthy mini numbers the multi-gate bar is explicit.
        assert decision["verdict"] in {"NOT_PROMOTED", "PROMOTABLE_FOR_PHASE7_EVALUATION"}
        assert {"pbo_ok", "dsr_ok", "accum30_satisfied"} <= set(decision["gates"])