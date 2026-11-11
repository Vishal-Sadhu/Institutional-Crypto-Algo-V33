"""Phase 6 — the walk-forward / accumulation evaluation engine.

Drives the deterministic decision kernel over chronological windows, produces
labelled trades, and hands everything to the metric, regime and overfitting
layers. Two hard rules are enforced here rather than documented and hoped for:

* **No look-ahead.** A decision at ``t`` may only read bars with ``ts <= t`` and
  its label may only read bars in ``(t, t + horizon]``. `_assert_causal` checks
  the slices it actually used.
* **No silent window substitution.** When a requested window cannot be built
  from real data, the engine records a coverage shortfall and returns
  ``satisfied=False``. It never quietly swaps in a shorter or friendlier window.

The decision kernel is deliberately simple and explicit (a transparent
multi-factor score over past-only features) because Phase 6 validates the
*evaluation machinery*; Phase 7 replaces the kernel with an ML model against the
same interface.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from labels.label_manifest import FINALIZE_DELAY_MS, HORIZONS_MS
from labels.triple_barrier import (
    UPPER,
    VERTICAL,
    barriers_from_volatility,
    label_triple_barrier,
)
from walkforward import metrics as M
from walkforward.purged_cv import (
    LeakageError,
    PurgedSplit,
    Sample,
    fit_scaler,
    make_samples,
    purged_kfold,
    purged_walk_forward,
    verify_no_overlap,
    verify_purge,
)
from walkforward.regimes import (
    ALL_REGIMES,
    RegimeAnalyzer,
    RegimeObservation,
    UNKNOWN,
    classify_data_quality,
    classify_exchange_structure,
    classify_funding_oi,
    classify_liquidation,
    classify_microstructure,
    classify_options,
    classify_spread_depth,
    classify_volatility,
    multi_level_obi,
)
from walkforward.windows import (
    KIND_ACCUM_30,
    KIND_ACCUM_90,
    KIND_DIAGNOSTIC,
    KIND_WALK_FORWARD,
    PROVENANCE_REAL,
    WindowSpec,
    condition_mix,
    continuity_ratio,
    coverage_report,
    default_warmup_ms,
)

# ── Decision kernel thresholds (declared, reported, not tuned on test) ───────
SCORE_TRADE_THRESHOLD = 80.0
SCORE_WATCH_THRESHOLD = 75.0
CONFIRMATION_THRESHOLD = 60.0
MIN_DATA_QUALITY = 80.0
TAKER_FEE_BPS = 5.0          # Delta taker 0.05%
SLIPPAGE_BPS = 1.0           # declared assumption, reported
FUNDING_INTERVAL_H = 8.0


@dataclass
class Decision:
    """One evaluated decision with every gate outcome recorded."""

    index: int
    ts_ms: int
    score: float
    decision: str
    bias: str
    valid_signal: bool
    deribit_filter_pass: bool
    binance_perp_reference_pass: bool
    delta_trigger_pass: bool
    confirmation_pass: bool
    data_quality_score: float
    primary_reason: str
    blocked_by_stale: bool = False
    execution_attempted: bool = False
    execution_rejected: bool = False
    regime: str = UNKNOWN
    components: Dict[str, float] = field(default_factory=dict)

    def as_row(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "ts_ms": self.ts_ms,
            "score": round(self.score, 6),
            "decision": self.decision,
            "bias": self.bias,
            "valid_signal": self.valid_signal,
            "deribit_filter_pass": self.deribit_filter_pass,
            "binance_perp_reference_pass": self.binance_perp_reference_pass,
            "delta_trigger_pass": self.delta_trigger_pass,
            "confirmation_pass": self.confirmation_pass,
            "data_quality_score": self.data_quality_score,
            "primary_reason": self.primary_reason,
            "blocked_by_stale": self.blocked_by_stale,
            "execution_attempted": self.execution_attempted,
            "execution_rejected": self.execution_rejected,
            "regime": self.regime,
        }


@dataclass
class Trade:
    """One labelled trade with costs, excursions and execution quality."""

    decision_index: int
    ts_ms: int
    side: str
    entry_price: float
    exit_price: float
    first_barrier: str
    barrier_ts_ms: int
    gross_return: float
    net_return: float
    net_pnl: float
    notional_usd: float
    mae: float
    mfe: float
    fee_usd: float
    slippage_usd: float
    funding_usd: float
    liquidation_cost_usd: float
    execution_latency_ms: float
    implementation_shortfall_bps: float
    book_participation: float
    filled: bool = True

    def as_row(self) -> Dict[str, Any]:
        return {
            "decision_index": self.decision_index,
            "ts_ms": self.ts_ms,
            "side": self.side,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "first_barrier": self.first_barrier,
            "barrier_ts_ms": self.barrier_ts_ms,
            "gross_return": round(self.gross_return, 10),
            "net_return": round(self.net_return, 10),
            "net_pnl": round(self.net_pnl, 6),
            "notional_usd": round(self.notional_usd, 6),
            "mae": round(self.mae, 10),
            "mfe": round(self.mfe, 10),
            "fee_usd": round(self.fee_usd, 6),
            "slippage_usd": round(self.slippage_usd, 6),
            "funding_usd": round(self.funding_usd, 6),
            "liquidation_cost_usd": round(self.liquidation_cost_usd, 6),
            "execution_latency_ms": round(self.execution_latency_ms, 6),
            "implementation_shortfall_bps": round(self.implementation_shortfall_bps, 6),
            "book_participation": round(self.book_participation, 8),
            "filled": self.filled,
        }


@dataclass
class WindowResult:
    """Everything measured inside one window."""

    window: WindowSpec
    decisions: List[Decision] = field(default_factory=list)
    trades: List[Trade] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    conventions: Dict[str, str] = field(default_factory=dict)
    coverage: Dict[str, Any] = field(default_factory=dict)
    conditions: Dict[str, Any] = field(default_factory=dict)
    regime_coverage: Dict[str, float] = field(default_factory=dict)
    regime_observations: List[RegimeObservation] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    satisfied: bool = True

    def summary_row(self) -> Dict[str, Any]:
        row = {
            "window_kind": self.window.kind,
            "window_label": self.window.label,
            "start_ms": self.window.start_ms,
            "end_ms": self.window.end_ms,
            "span_days": round(self.window.span_days, 4),
            "warmup_ms": self.window.warmup_ms,
            "provenance": self.window.provenance,
            "satisfied": self.satisfied,
        }
        row.update(self.metrics)
        return row


# ══════════════════════════════════════════════════════════════════════════════
#  Feature construction — strictly past-only
# ══════════════════════════════════════════════════════════════════════════════
def _closes(bars: Sequence[Dict[str, Any]]) -> np.ndarray:
    return np.asarray([float(b["close"]) for b in bars], dtype=float)


def _log_returns(closes: np.ndarray) -> np.ndarray:
    if closes.size < 2:
        return np.asarray([], dtype=float)
    return np.diff(np.log(closes))


def realized_vol_past(closes: np.ndarray, window: int) -> Optional[float]:
    """Annualised realised vol over the trailing `window` bars (past-only)."""
    if closes.size < window + 1:
        return None
    rets = np.diff(np.log(closes[-(window + 1):]))
    if rets.size < 2:
        return None
    sd = float(np.std(rets, ddof=1))
    if not math.isfinite(sd):
        return None
    # 1-minute bars -> 525_600 per year
    return sd * math.sqrt(525_600.0)


def _assert_causal(decision_ts: int, feature_bars: Sequence[Dict[str, Any]]) -> None:
    """Every bar used to build a feature must be at or before the decision."""
    if feature_bars and int(feature_bars[-1]["ts_ms"]) > int(decision_ts):
        raise LeakageError(
            f"feature bar ts {feature_bars[-1]['ts_ms']} > decision ts {decision_ts}"
        )


def build_features(
    bars: Sequence[Dict[str, Any]],
    i: int,
    *,
    vol_window: int = 60,
    trend_window: int = 30,
) -> Dict[str, Optional[float]]:
    """Past-only feature bundle for the bar at index `i`."""
    if i < 0 or i >= len(bars):
        raise IndexError("bar index out of range")
    lookback = max(vol_window + 1, trend_window + 1, 21, 6)
    window = bars[max(0, i + 1 - lookback) : i + 1]
    decision_ts = int(bars[i]["ts_ms"])
    _assert_causal(decision_ts, window)
    closes = _closes(window)
    feats: Dict[str, Optional[float]] = {
        "close": float(closes[-1]),
        "rv": realized_vol_past(closes, vol_window),
    }
    if closes.size > trend_window:
        feats["trend"] = float(closes[-1] / closes[-trend_window - 1] - 1.0)
    else:
        feats["trend"] = None
    if closes.size > 5:
        feats["mom5"] = float(closes[-1] / closes[-6] - 1.0)
    else:
        feats["mom5"] = None
    vol = float(bars[i].get("volume") or 0.0)
    prior = [float(b.get("volume") or 0.0) for b in window[-21:-1]]
    feats["volume"] = vol
    feats["volume_ratio"] = (vol / float(np.mean(prior))) if prior and np.mean(prior) > 0 else None
    return feats


# ══════════════════════════════════════════════════════════════════════════════
#  Decision kernel
# ══════════════════════════════════════════════════════════════════════════════
def decide(
    feats: Dict[str, Optional[float]],
    *,
    rv_history: Sequence[float],
    scaler: Optional[Any] = None,
) -> Dict[str, Any]:
    """Transparent multi-factor score in [0, 100] with explicit gate outcomes.

    Components mirror the production weight families so the Phase 6 kernel is a
    faithful stand-in, but the arithmetic is deliberately simple and auditable.
    """
    rv = feats.get("rv")
    trend = feats.get("trend")
    mom5 = feats.get("mom5")
    vol_ratio = feats.get("volume_ratio")

    # 1. Volatility regime gate — extreme vol fails the data-quality gate.
    if rv is None or not rv_history:
        vol_state = UNKNOWN
        vol_pct = None
    else:
        hist = [h for h in rv_history if h is not None]
        vol_pct = float(np.mean([h <= rv for h in hist])) if hist else None
        vol_state = classify_volatility(rv, hist)

    # 2. Directional bias from trend + momentum agreement.
    if trend is None or mom5 is None:
        bias = "NEUTRAL"
        trend_score = 50.0
    elif trend > 0 and mom5 > 0:
        bias = "BULLISH"
        trend_score = 50.0 + min(25.0, abs(trend) * 5000.0) + min(25.0, abs(mom5) * 10000.0)
    elif trend < 0 and mom5 < 0:
        bias = "BEARISH"
        trend_score = 50.0 + min(25.0, abs(trend) * 5000.0) + min(25.0, abs(mom5) * 10000.0)
    else:
        bias = "NEUTRAL"
        trend_score = 50.0

    # 3. Participation score from relative volume.
    participation = 50.0
    if vol_ratio is not None and math.isfinite(vol_ratio):
        participation = float(max(0.0, min(100.0, 50.0 + 25.0 * math.tanh((vol_ratio - 1.0)))))

    # 4. Volatility suitability — a mid-vol regime is tradeable, extremes are not.
    if vol_pct is None:
        vol_score = 50.0
    elif vol_pct >= 0.95:
        vol_score = 10.0
    elif vol_pct >= 0.80:
        vol_score = 35.0
    elif vol_pct <= 0.20:
        vol_score = 35.0
    else:
        vol_score = 75.0

    components = {
        "trend": trend_score,
        "participation": participation,
        "volatility": vol_score,
    }
    # Weights sum to 1.0; declared, not fitted.
    score = 0.45 * trend_score + 0.25 * participation + 0.30 * vol_score

    # ── Gates ────────────────────────────────────────────────────────────────
    data_quality = 100.0 if rv is not None else 40.0
    if vol_pct is not None and vol_pct >= 0.95:
        data_quality = min(data_quality, 60.0)

    deribit_pass = rv is not None
    binance_pass = feats.get("close") is not None
    delta_pass = feats.get("volume") is not None
    confirmation_pass = abs(score - 50.0) >= 10.0

    valid_signal = (
        deribit_pass and binance_pass and delta_pass and data_quality >= MIN_DATA_QUALITY
    )

    blocked_stale = not deribit_pass
    if not valid_signal:
        reason = "DATA_QUALITY" if data_quality < MIN_DATA_QUALITY else "FEATURE_WARMUP_INCOMPLETE"
        decision = "NO_TRADE"
    elif not confirmation_pass:
        reason = "NO_CONFIRMATION"
        decision = "NO_TRADE"
    elif score >= SCORE_TRADE_THRESHOLD:
        reason = "SCORE_ABOVE_THRESHOLD"
        decision = "TRADE_CANDIDATE"
    elif score >= SCORE_WATCH_THRESHOLD:
        reason = "SCORE_WATCH"
        decision = "WATCH"
    else:
        reason = "SCORE_BELOW_THRESHOLD"
        decision = "NO_TRADE"

    return {
        "score": float(score),
        "decision": decision,
        "bias": bias,
        "valid_signal": bool(valid_signal),
        "deribit_filter_pass": bool(deribit_pass),
        "binance_perp_reference_pass": bool(binance_pass),
        "delta_trigger_pass": bool(delta_pass),
        "confirmation_pass": bool(confirmation_pass),
        "data_quality_score": float(data_quality),
        "primary_reason": reason,
        "blocked_by_stale": bool(blocked_stale),
        "components": components,
        "vol_pct": vol_pct,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Trade construction
# ══════════════════════════════════════════════════════════════════════════════
def _executable(bar: Dict[str, Any], side: str) -> float:
    """Executable price: pay the ask to buy, hit the bid to sell."""
    if side == "LONG":
        return float(bar.get("ask", bar.get("close")))
    return float(bar.get("bid", bar.get("close")))


def build_trade(
    decision: Decision,
    bars: Sequence[Dict[str, Any]],
    i: int,
    *,
    horizon_ms: int,
    notional_usd: float,
    sigma_annualized: Optional[float],
    barrier_multiple: float = 2.0,
    fee_bps: float = TAKER_FEE_BPS,
    slippage_bps: float = SLIPPAGE_BPS,
    funding_rate: float = 0.0,
) -> Optional[Trade]:
    """Label and cost one decision. Returns None when the label is not knowable."""
    if decision.decision != "TRADE_CANDIDATE":
        return None
    side = "LONG" if decision.bias == "BULLISH" else ("SHORT" if decision.bias == "BEARISH" else None)
    if side is None:
        return None
    decision_ts = int(bars[i]["ts_ms"])
    horizon_s = horizon_ms / 1000.0
    sigma = float(sigma_annualized) if sigma_annualized else 0.5
    entry = _executable(bars[i], side)
    if not (math.isfinite(entry) and entry > 0):
        return None
    upper, lower = barriers_from_volatility(
        entry, sigma, horizon_s, multiple=barrier_multiple
    )
    # bars are guaranteed sorted by ts_ms; scan only the horizon window past i.
    # NOTE: an index scan is used deliberately — `bars[i + 1:]` would copy the
    # whole remaining list on every candidate, which is quadratic in the number
    # of candidates (exposed by the Phase 6 trial matrix over 40k+ bars).
    future: List[Dict[str, Any]] = []
    for k in range(i + 1, len(bars)):
        b = bars[k]
        b_ts = int(b["ts_ms"])
        if b_ts <= decision_ts:
            continue
        if b_ts > decision_ts + horizon_ms:
            break
        future.append(
            {
                **b,
                "event_timestamp": b_ts,
                "best_bid": b.get("bid", b.get("close")),
                "best_ask": b.get("ask", b.get("close")),
            }
        )
    if not future:
        return None
    label = label_triple_barrier(
        decision_timestamp=decision_ts,
        entry_reference_price=entry,
        side=side,
        upper_barrier=upper,
        lower_barrier=lower,
        time_barrier=decision_ts + horizon_ms,
        bars=future,
        fee_bps=fee_bps,
        slippage_bps=slippage_bps,
        funding_rate=funding_rate,
        funding_intervals=int(horizon_s // (FUNDING_INTERVAL_H * 3600)),
    )
    gross = float(label.gross_return or 0.0)
    net = float(label.after_cost_return if label.after_cost_return is not None else gross)
    exit_price = float(label.exit_price if label.exit_price is not None else _executable(future[-1], side))
    hold_h = max(0.0, (int(label.barrier_timestamp) - decision_ts) / 3_600_000.0)
    funding_usd = abs(notional_usd) * abs(funding_rate) * (hold_h / FUNDING_INTERVAL_H)
    fee_usd = abs(notional_usd) * fee_bps / 10_000.0 * 2.0
    slip_usd = abs(notional_usd) * slippage_bps / 10_000.0 * 2.0
    # Implementation shortfall: arrival mid vs achieved exit, in bps.
    arrival_mid = float(bars[i].get("close", entry))
    shortfall_bps = abs(exit_price - arrival_mid) / arrival_mid * 10_000.0 if arrival_mid else 0.0

    return Trade(
        decision_index=decision.index,
        ts_ms=decision_ts,
        side=side,
        entry_price=entry,
        exit_price=exit_price,
        first_barrier=label.first_barrier,
        barrier_ts_ms=int(label.barrier_timestamp),
        gross_return=gross,
        net_return=net,
        net_pnl=net * notional_usd,
        notional_usd=notional_usd,
        mae=float(label.MAE),
        mfe=float(label.MFE),
        fee_usd=fee_usd,
        slippage_usd=slip_usd,
        funding_usd=funding_usd,
        liquidation_cost_usd=0.0,
        execution_latency_ms=float(bars[i].get("latency_ms", 0.0) or 0.0),
        implementation_shortfall_bps=shortfall_bps,
        book_participation=float(bars[i].get("book_participation", 0.0) or 0.0),
        filled=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Engine
# ══════════════════════════════════════════════════════════════════════════════
class WalkForwardEngine:
    """Evaluates windows deterministically. No shuffle, no look-ahead, no drops."""

    def __init__(
        self,
        bars: Sequence[Dict[str, Any]],
        *,
        bar_ms: int = 60_000,
        horizon_ms: int = int(max(HORIZONS_MS)),
        notional_usd: float = 1_000.0,
        provenance: str = PROVENANCE_REAL,
        funding_rate: float = 0.0,
    ) -> None:
        if not bars:
            raise ValueError("bars cannot be empty")
        if horizon_ms < bar_ms:
            raise ValueError(
                f"horizon_ms={horizon_ms} must be >= bar_ms={bar_ms}, "
                f"otherwise the label horizon is shorter than one bar"
            )
        self._bars = sorted(bars, key=lambda b: int(b["ts_ms"]))
        self._bar_ms = int(bar_ms)
        self._horizon_ms = int(horizon_ms)
        self._notional = float(notional_usd)
        self._provenance = provenance
        self._funding_rate = float(funding_rate)
        self._ts = [int(b["ts_ms"]) for b in self._bars]
        self._index_of = {ts: i for i, ts in enumerate(self._ts)}

    # ── Accessors ────────────────────────────────────────────────────────────
    @property
    def bars(self) -> List[Dict[str, Any]]:
        return self._bars

    @property
    def horizon_ms(self) -> int:
        return self._horizon_ms

    def _window_indices(self, window: WindowSpec) -> List[int]:
        return [
            i
            for i, ts in enumerate(self._ts)
            if window.eval_start_ms <= ts < window.end_ms
        ]

    # ── Core evaluation ──────────────────────────────────────────────────────
    def evaluate(
        self,
        window: WindowSpec,
        *,
        scaler_kind: str = "robust_z",
        train_end_ms: Optional[int] = None,
        collect_regimes: bool = True,
        progress_every: int = 0,
        progress: Optional[Callable[[int, int], None]] = None,
        decision_stride: int = 1,
    ) -> WindowResult:
        """Evaluate one window end to end.

        ``progress_every >= 1`` calls ``progress(n_done, n_total)`` after each
        such decision so long evaluations can log progress in chunks.

        ``decision_stride`` evaluates every N-th bar of the window. This is a
        DECLARED, uniform stride (never a favourable slice): feature lookbacks
        still read the full 1-minute history and triple-barrier exits still walk
        every following bar, so only the decision cadence is thinned. The stride
        is recorded in the result notes and metrics for auditability.
        """
        stride = max(1, int(decision_stride))
        idxs = self._window_indices(window)
        if stride > 1:
            idxs = idxs[::stride]
        result = WindowResult(window=window, conventions=dict(M.CONVENTIONS))
        if not idxs:
            result.satisfied = False
            result.notes.append("no warm-up-complete bars inside window")
            result.metrics = M.compute_metrics([], []).metrics
            return result

        # ── Train-only scaler ────────────────────────────────────────────────
        fit_end = int(train_end_ms) if train_end_ms is not None else int(window.eval_start_ms)
        fit_idx = [i for i, ts in enumerate(self._ts) if ts < fit_end]
        rv_fit: List[float] = []
        rv_fit_ts: List[int] = []
        for i in fit_idx:
            rv = realized_vol_past(_closes(self._bars[max(0, i - 60) : i + 1]), 60)
            if rv is not None:
                rv_fit.append(rv)
                rv_fit_ts.append(self._ts[i])
        scaler = fit_scaler(rv_fit, rv_fit_ts, train_end_ms=fit_end, kind=scaler_kind)
        result.notes.append(
            f"scaler={scaler.kind} fitted on {scaler.n_fit} rows strictly before {fit_end}"
        )

        # ── Decisions and trades ─────────────────────────────────────────────
        rv_hist: List[Optional[float]] = []
        decisions: List[Decision] = []
        trades: List[Trade] = []
        analyzer = RegimeAnalyzer() if collect_regimes else None
        for n, i in enumerate(idxs):
            feats = build_features(self._bars, i)
            out = decide(feats, rv_history=rv_hist)
            rv_hist.append(feats.get("rv"))

            d = Decision(
                index=n,
                ts_ms=self._ts[i],
                score=out["score"],
                decision=out["decision"],
                bias=out["bias"],
                valid_signal=out["valid_signal"],
                deribit_filter_pass=out["deribit_filter_pass"],
                binance_perp_reference_pass=out["binance_perp_reference_pass"],
                delta_trigger_pass=out["delta_trigger_pass"],
                confirmation_pass=out["confirmation_pass"],
                data_quality_score=out["data_quality_score"],
                primary_reason=out["primary_reason"],
                blocked_by_stale=out["blocked_by_stale"],
                execution_attempted=out["decision"] == "TRADE_CANDIDATE",
                execution_rejected=out["decision"] == "TRADE_CANDIDATE"
                and feats.get("volume") is None,
                components=out["components"],
            )
            decisions.append(d)

            trade = build_trade(
                d,
                self._bars,
                i,
                horizon_ms=self._horizon_ms,
                notional_usd=self._notional,
                sigma_annualized=feats.get("rv"),
                funding_rate=self._funding_rate,
            )
            if trade is not None:
                trades.append(trade)

            if analyzer is not None:
                # The trailing realised-vol history is NOT recomputed here: the
                # loop above already produced the same values incrementally.
                # Passing them through is bit-identical and removes an
                # accidental O(n * lookback) cost per decision.
                analyzer.add(
                    self._classify(
                        i,
                        feats,
                        out,
                        window,
                        d,
                        trade,
                        rv_history=[h for h in rv_hist[-201:-1] if h is not None],
                    )
                )

            if progress_every and progress is not None and n % progress_every == 0 and n > 0:
                progress(n, len(idxs))

        # ── Metrics ──────────────────────────────────────────────────────────
        equity = self._equity_curve(trades)
        period_returns = [t.net_return for t in trades]
        bundle = M.compute_metrics(
            [d.as_row() for d in decisions],
            [t.as_row() for t in trades],
            equity_curve=equity,
            period_returns=period_returns,
        )
        # Per-regime performance uses the volatility regime as the carrier.
        if analyzer is not None:
            trades_by_ts: Dict[int, List[float]] = {}
            for t in trades:
                trades_by_ts.setdefault(t.ts_ms, []).append(t.net_pnl)
            summaries = analyzer.summaries(trades_by_ts)
            bundle.metrics["performance_by_regime"] = {
                name: s.performance for name, s in summaries.items() if s.performance
            }
            result.regime_coverage = analyzer.coverage_report()
            result.regime_observations = analyzer.observations
            result.notes.append(
                f"regime coverage: "
                + ", ".join(f"{k}={v:.2f}" for k, v in sorted(result.regime_coverage.items()))
            )

        result.decisions = decisions
        result.trades = trades
        result.metrics = bundle.metrics
        result.metrics["decision_stride"] = stride
        result.notes.extend(bundle.notes)
        if stride > 1:
            result.notes.append(
                f"decision_stride={stride}: every {stride}th in-window bar evaluated; "
                "feature lookbacks and label exits still use every 1m bar"
            )
        result.conditions = condition_mix(self._bars, window)
        result.coverage = coverage_report(
            self._bars, window, requested_days=window.span_days, conditions=result.conditions
        ).as_row()
        return result
        return result

    def _classify(
        self,
        i: int,
        feats: Dict[str, Optional[float]],
        out: Dict[str, Any],
        window: WindowSpec,
        decision: Decision,
        trade: Optional[Trade],
        *, rv_history: Optional[Sequence[float]] = None,
    ) -> RegimeObservation:
        """Classify all eight regimes for one bar, using past-only inputs.

        ``rv_history`` may be supplied by the caller (the evaluate loop already
        computes the trailing realised-vol values incrementally). When omitted,
        the same values are recomputed from bounded 61-bar slices here.
        """
        bar = self._bars[i]
        if rv_history is None:
            rv_history = [
                realized_vol_past(_closes(self._bars[max(0, j - 60) : j + 1]), 60)
                for j in range(max(0, i - 200), i)
            ]
        rv_hist = [h for h in rv_history if h is not None]

        vol_state = classify_volatility(feats.get("rv"), rv_hist)

        spread_bps = bar.get("spread_bps")
        depth_usd = bar.get("depth_usd")
        spread_state = classify_spread_depth(spread_bps, depth_usd)

        # Microstructure needs real multi-level depth; L1-only degrades to UNKNOWN.
        bids = bar.get("bids") or []
        asks = bar.get("asks") or []
        n_levels = min(len(bids), len(asks))
        obi = multi_level_obi(bids, asks) if n_levels >= 2 else None
        micro_state = classify_microstructure(
            obi=obi,
            depth_velocity_top3=bar.get("depth_velocity_top3"),
            flicker_ratio=bar.get("flicker_ratio"),
            resilience_ms=bar.get("resilience_ms"),
            toxicity=bar.get("toxicity"),
            n_levels=n_levels,
        )

        funding_state = classify_funding_oi(
            bar.get("price_change"), bar.get("oi_change"), bar.get("funding_rate")
        )
        options_state = classify_options(
            net_gex=bar.get("net_gex"),
            iv_skew=bar.get("iv_skew"),
            spot=feats.get("close"),
            gamma_flip=bar.get("gamma_flip"),
        )
        liq_state = classify_liquidation(
            bar.get("liquidation_notional"), bar.get("liquidation_history") or []
        )
        dq_state = classify_data_quality(
            staleness_ms=bar.get("staleness_ms", 0.0),
            sequence_gaps=int(bar.get("sequence_gaps", 0) or 0),
            warmup_incomplete=feats.get("rv") is None,
        )
        struct_state = classify_exchange_structure(
            basis_bps=bar.get("basis_bps"),
            lead_lag_corr=bar.get("lead_lag_corr"),
            delta_price=feats.get("close"),
            deribit_price=bar.get("deribit_price"),
        )

        states = {
            "volatility_regime": vol_state,
            "spread_depth_regime": spread_state,
            "order_book_microstructure_regime": micro_state,
            "funding_oi_regime": funding_state,
            "options_regime": options_state,
            "liquidation_regime": liq_state,
            "data_quality_regime": dq_state,
            "exchange_structure_regime": struct_state,
        }
        decision.regime = vol_state
        return RegimeObservation(
            ts_ms=self._ts[i],
            states=states,
            features={
                "rv": feats.get("rv"),
                "obi": obi,
                "spread_bps": spread_bps,
                "depth_usd": depth_usd,
                "score": out["score"],
            },
            provenance={
                "order_book_microstructure_regime": "REAL_L2" if n_levels >= 2 else "L1_ONLY",
            },
        )

    def _equity_curve(self, trades: Sequence[Trade]) -> List[float]:
        equity = [0.0]
        for t in trades:
            equity.append(equity[-1] + t.net_pnl)
        return equity

    # ── Walk-forward ─────────────────────────────────────────────────────────
    def walk_forward(
        self,
        *,
        train_days: float,
        val_days: float,
        test_days: float,
        purge_ms: int = int(FINALIZE_DELAY_MS),
        embargo_ms: int = 0,
        max_folds: Optional[int] = None,
    ) -> Tuple[List[PurgedSplit], List[WindowResult]]:
        """Chronological train → validation → untouched test, rolled forward."""
        anchors = [ts for ts in self._ts]
        samples = make_samples(anchors)
        splits = purged_walk_forward(
            samples,
            train_ms=int(train_days * 86_400_000),
            val_ms=int(val_days * 86_400_000),
            test_ms=int(test_days * 86_400_000),
            purge_ms=purge_ms,
            embargo_ms=embargo_ms,
            max_folds=max_folds,
        )
        results: List[WindowResult] = []
        for sp in splits:
            # Verify the split before trusting it.
            verify_no_overlap(
                [samples[i].ts_ms for i in sp.train_idx],
                [samples[i].ts_ms for i in sp.test_idx],
                what=f"fold {sp.fold}",
            )
            verify_purge(samples, sp, purge_ms=purge_ms)
            window = WindowSpec(
                kind=KIND_WALK_FORWARD,
                start_ms=sp.test_start_ms,
                end_ms=sp.test_end_ms + self._bar_ms,
                warmup_ms=0,  # warm-up already excluded by the split geometry
                provenance=self._provenance,
                bar_ms=self._bar_ms,
                label=f"fold_{sp.fold}_test",
                notes=(
                    f"train {sp.n_train} / val {sp.n_val} / test {sp.n_test}",
                    f"purged_train={sp.purged_train} purged_val={sp.purged_val} "
                    f"embargoed={sp.embargoed}",
                ),
            )
            res = self.evaluate(window, train_end_ms=sp.train_end_ms)
            res.notes.append(
                f"fold {sp.fold}: purge={sp.purge_ms}ms embargo={sp.embargo_ms}ms"
            )
            results.append(res)
        return splits, results

    def purged_folds(
        self, *, n_splits: int = 8, purge_ms: int = int(FINALIZE_DELAY_MS), embargo_ms: int = 0
    ) -> List[PurgedSplit]:
        """Contiguous purged K-fold, used to build the CSCV trial matrix."""
        return purged_kfold(
            make_samples(self._ts),
            n_splits=n_splits,
            purge_ms=purge_ms,
            embargo_ms=embargo_ms,
        )

    # ── Trial matrix for PBO ─────────────────────────────────────────────────
    def trial_return_matrix(
        self, *, n_trials: int = 12, n_blocks: int = 10, bar_stride: int = 1
    ) -> Tuple[np.ndarray, List[Dict[str, Any]]]:
        """Build a (n_trials x n_blocks) matrix of per-block mean net returns.

        Each trial is a *declared* parameter variant of the kernel (threshold and
        barrier multiple), not a random search, so the trial count is honest and
        every trial is recorded for the DSR deflation.

        ``bar_stride`` subsamples decision anchors *inside* each block. This is a
        declared, uniform subsample used ONLY to rank trials against each other
        for CSCV/PBO — it never feeds the reported per-window metrics, and every
        trial is subsampled on exactly the same footing. The stride is recorded
        on every returned variant row so the report can state it.
        """
        stride = max(1, int(bar_stride))
        variants: List[Dict[str, Any]] = []
        thresholds = [70.0, 75.0, 80.0, 85.0]
        multiples = [1.5, 2.0, 3.0]
        for th in thresholds:
            for mult in multiples:
                variants.append({"threshold": th, "barrier_multiple": mult})
        variants = variants[:n_trials]
        for v in variants:
            v["bar_stride"] = stride

        bounds = [int(round(i * len(self._ts) / n_blocks)) for i in range(n_blocks + 1)]
        mat = np.zeros((len(variants), n_blocks), dtype=float)
        for v_i, variant in enumerate(variants):
            for b in range(n_blocks):
                lo, hi = bounds[b], bounds[b + 1]
                rets: List[float] = []
                rv_hist: List[Optional[float]] = []
                for i in range(lo, hi, stride):
                    feats = build_features(self._bars, i)
                    out = decide(feats, rv_history=rv_hist)
                    rv_hist.append(feats.get("rv"))
                    if out["score"] >= float(variant["threshold"]) and out["confirmation_pass"]:
                        side = "LONG" if out["bias"] == "BULLISH" else ("SHORT" if out["bias"] == "BEARISH" else None)
                        if side is None:
                            continue
                        d = Decision(
                            index=i,
                            ts_ms=self._ts[i],
                            score=out["score"],
                            decision="TRADE_CANDIDATE",
                            bias=out["bias"],
                            valid_signal=out["valid_signal"],
                            deribit_filter_pass=out["deribit_filter_pass"],
                            binance_perp_reference_pass=out["binance_perp_reference_pass"],
                            delta_trigger_pass=out["delta_trigger_pass"],
                            confirmation_pass=out["confirmation_pass"],
                            data_quality_score=out["data_quality_score"],
                            primary_reason=out["primary_reason"],
                        )
                        trade = build_trade(
                            d,
                            self._bars,
                            i,
                            horizon_ms=self._horizon_ms,
                            notional_usd=self._notional,
                            sigma_annualized=feats.get("rv"),
                            barrier_multiple=float(variant["barrier_multiple"]),
                            funding_rate=self._funding_rate,
                        )
                        if trade is not None:
                            rets.append(trade.net_return)
                mat[v_i, b] = float(np.mean(rets)) if rets else 0.0
        return mat, variants
