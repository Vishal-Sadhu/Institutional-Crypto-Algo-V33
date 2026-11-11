"""Phase 6 — the 8-regime classifier and drift analyzer.

Seven regimes come from the roadmap; the eighth (order-book microstructure) is
the AI-thinking addition and is the one that needs real multi-level L2, so its
provenance is tracked separately and it degrades to ``UNKNOWN`` rather than
guessing when only L1 is available.

Regimes
-------
1. ``volatility_regime``            — realised-vol quantile state
2. ``spread_depth_regime``          — quoted spread vs depth state
3. ``order_book_microstructure_regime`` — L1–L5 OBI skew, top-3 replenishment
   vs depletion velocity, quote-flicker/cancel-to-fill spoofing intensity, book
   resilience after sweeps, queue-participation toxicity
4. ``funding_oi_regime``            — 4-quadrant institutional flow state
   (Long Build-up / Short Covering / Short Build-up / Long Flush)
5. ``options_regime``               — GEX / vanna / charm and IV-skew state
6. ``liquidation_regime``           — liquidation intensity state
7. ``data_quality_regime``          — staleness, sequence gaps, warm-up
8. ``exchange_structure_regime``    — 3-pillar basis and lead-lag state

Anti-cherry-picking invariant
-----------------------------
`RegimeAnalyzer` may *label* and *flag drift*. It exposes no method that removes
a period from a reported result. `assert_no_dropped_periods` fails the run if a
reporting path ever covers fewer periods than the window it claims.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

# ── Regime identifiers ───────────────────────────────────────────────────────
R_VOLATILITY = "volatility_regime"
R_SPREAD_DEPTH = "spread_depth_regime"
R_MICROSTRUCTURE = "order_book_microstructure_regime"
R_FUNDING_OI = "funding_oi_regime"
R_OPTIONS = "options_regime"
R_LIQUIDATION = "liquidation_regime"
R_DATA_QUALITY = "data_quality_regime"
R_EXCHANGE_STRUCTURE = "exchange_structure_regime"

ALL_REGIMES: Tuple[str, ...] = (
    R_VOLATILITY,
    R_SPREAD_DEPTH,
    R_MICROSTRUCTURE,
    R_FUNDING_OI,
    R_OPTIONS,
    R_LIQUIDATION,
    R_DATA_QUALITY,
    R_EXCHANGE_STRUCTURE,
)

# ── State vocabularies (closed sets; UNKNOWN is always allowed) ──────────────
UNKNOWN = "UNKNOWN"

VOL_STATES = ("VOL_LOW", "VOL_NORMAL", "VOL_HIGH", "VOL_EXTREME", UNKNOWN)
SPREAD_STATES = ("SPREAD_TIGHT_DEEP", "SPREAD_TIGHT_THIN", "SPREAD_WIDE_DEEP", "SPREAD_WIDE_THIN", UNKNOWN)
MICRO_STATES = (
    "MICRO_BALANCED",
    "MICRO_BID_SKEW",
    "MICRO_ASK_SKEW",
    "MICRO_SPOOFING",
    "MICRO_THIN_FRAGILE",
    "MICRO_RESILIENT",
    UNKNOWN,
)
FUNDING_OI_STATES = ("LONG_BUILDUP", "SHORT_COVERING", "SHORT_BUILDUP", "LONG_FLUSH", UNKNOWN)
OPTIONS_STATES = ("GEX_POS_STABLE", "GEX_NEG_VOLATILE", "IV_SKEW_CALL", "IV_SKEW_PUT", UNKNOWN)
LIQUIDATION_STATES = ("LIQ_QUIET", "LIQ_LONG_SQUEEZE", "LIQ_SHORT_SQUEEZE", "LIQ_CASCADE", UNKNOWN)
DQ_STATES = ("DQ_CLEAN", "DQ_STALE", "DQ_GAPPED", "DQ_WARMUP", UNKNOWN)
STRUCT_STATES = ("STRUCT_CONVERGED", "STRUCT_DERIBIT_LEADS", "STRUCT_DELTA_LEADS", "STRUCT_DIVERGENT", UNKNOWN)

REGIME_STATES: Dict[str, Tuple[str, ...]] = {
    R_VOLATILITY: VOL_STATES,
    R_SPREAD_DEPTH: SPREAD_STATES,
    R_MICROSTRUCTURE: MICRO_STATES,
    R_FUNDING_OI: FUNDING_OI_STATES,
    R_OPTIONS: OPTIONS_STATES,
    R_LIQUIDATION: LIQUIDATION_STATES,
    R_DATA_QUALITY: DQ_STATES,
    R_EXCHANGE_STRUCTURE: STRUCT_STATES,
}

# Declared thresholds — reported with every classification so they are auditable.
THRESHOLDS: Dict[str, Any] = {
    "vol_high_pctile": 0.80,
    "vol_extreme_pctile": 0.95,
    "vol_low_pctile": 0.20,
    "spread_wide_bps": 5.0,
    "depth_thin_usd": 50_000.0,
    "obi_skew": 0.25,
    "spoof_flicker_ratio": 0.60,
    "resilience_fast_ms": 2_000.0,
    "toxicity_high": 0.60,
    "funding_oi_move": 0.005,
    "gex_flip_band": 0.004,
    "iv_skew_call": 0.02,
    "iv_skew_put": -0.02,
    "liq_cascade_mult": 3.0,
    "liq_active_mult": 1.5,
    "stale_ms": 5_000,
    "structure_basis_bps": 5.0,
}


class RegimeError(ValueError):
    """Raised when a regime classification would be fabricated."""


class CherryPickError(AssertionError):
    """Raised when a reporting path drops periods from a claimed window."""


@dataclass(frozen=True)
class RegimeObservation:
    """One classified timestamp across all eight regimes."""

    ts_ms: int
    states: Dict[str, str]
    features: Dict[str, Optional[float]] = field(default_factory=dict)
    provenance: Dict[str, str] = field(default_factory=dict)

    def as_row(self) -> Dict[str, Any]:
        row: Dict[str, Any] = {"ts_ms": self.ts_ms}
        for name in ALL_REGIMES:
            row[name] = self.states.get(name, UNKNOWN)
        for k, v in self.features.items():
            row[f"f_{k}"] = v
        for k, v in self.provenance.items():
            row[f"prov_{k}"] = v
        return row


# ══════════════════════════════════════════════════════════════════════════════
#  Individual regime classifiers — pure functions, past-only inputs
# ══════════════════════════════════════════════════════════════════════════════
def _pctile(values: Sequence[float], q: float) -> Optional[float]:
    arr = np.asarray([v for v in values if v is not None and math.isfinite(float(v))], dtype=float)
    if arr.size == 0:
        return None
    return float(np.quantile(arr, q))


def classify_volatility(
    realized_vol: Optional[float], history: Sequence[float]
) -> str:
    """Volatility state from the current RV against its own past distribution."""
    if realized_vol is None or not math.isfinite(float(realized_vol)):
        return UNKNOWN
    hist = [h for h in history if h is not None and math.isfinite(float(h))]
    if len(hist) < 10:
        return UNKNOWN
    lo = _pctile(hist, THRESHOLDS["vol_low_pctile"])
    hi = _pctile(hist, THRESHOLDS["vol_high_pctile"])
    ex = _pctile(hist, THRESHOLDS["vol_extreme_pctile"])
    v = float(realized_vol)
    if ex is not None and v >= ex:
        return "VOL_EXTREME"
    if hi is not None and v >= hi:
        return "VOL_HIGH"
    if lo is not None and v <= lo:
        return "VOL_LOW"
    return "VOL_NORMAL"


def classify_spread_depth(
    spread_bps: Optional[float], depth_usd: Optional[float]
) -> str:
    """Spread/depth quadrant. Both inputs required, else UNKNOWN."""
    if spread_bps is None or depth_usd is None:
        return UNKNOWN
    if not (math.isfinite(float(spread_bps)) and math.isfinite(float(depth_usd))):
        return UNKNOWN
    wide = float(spread_bps) >= THRESHOLDS["spread_wide_bps"]
    thin = float(depth_usd) < THRESHOLDS["depth_thin_usd"]
    if wide and thin:
        return "SPREAD_WIDE_THIN"
    if wide:
        return "SPREAD_WIDE_DEEP"
    if thin:
        return "SPREAD_TIGHT_THIN"
    return "SPREAD_TIGHT_DEEP"


def order_book_imbalance_skew(
    levels: Sequence[Tuple[float, float]], side: str
) -> Optional[float]:
    """Depth-weighted OBI across L1..L5, distance-weighted by level.

    ``levels`` is [(price, size), ...] best-first. Weight 1/level so L1 dominates
    but L2–L5 still contribute — a spoofed L5 wall cannot flip the sign alone.
    """
    if not levels:
        return None
    total = 0.0
    weighted = 0.0
    for i, (_, size) in enumerate(levels[:5], start=1):
        s = float(size)
        if not math.isfinite(s) or s < 0:
            continue
        w = 1.0 / i
        total += s * w
        weighted += s * w
    if total <= 0:
        return None
    return weighted / total


def multi_level_obi(
    bids: Sequence[Tuple[float, float]], asks: Sequence[Tuple[float, float]]
) -> Optional[float]:
    """Signed L1–L5 OBI in [-1, 1]: +1 all bid, -1 all ask."""
    def _w(levels: Sequence[Tuple[float, float]]) -> float:
        tot = 0.0
        for i, (_, size) in enumerate(levels[:5], start=1):
            s = float(size)
            if math.isfinite(s) and s > 0:
                tot += s / i
        return tot

    b, a = _w(bids), _w(asks)
    if b + a <= 0:
        return None
    return (b - a) / (b + a)


def depth_velocity(
    prev_top3: Optional[float], cur_top3: Optional[float], dt_ms: float
) -> Optional[float]:
    """Top-3 depth change per second. Positive = replenishment, negative = depletion."""
    if prev_top3 is None or cur_top3 is None or dt_ms <= 0:
        return None
    return (float(cur_top3) - float(prev_top3)) / (float(dt_ms) / 1000.0)


def quote_flicker_ratio(
    n_updates: int, n_fills: int
) -> Optional[float]:
    """Cancel-to-fill proxy: updates that never resulted in a fill.

    A high ratio with high update counts is the signature of flickering quotes
    (layering/spoofing intensity proxy). This is a PROXY: it cannot distinguish
    a genuine market maker from a spoofer without order IDs.
    """
    if n_updates <= 0:
        return None
    return max(0.0, 1.0 - (float(n_fills) / float(n_updates)))


def book_resilience_ms(
    pre_sweep_depth: Optional[float],
    post_sweep_depths: Sequence[Tuple[int, float]],
    *,
    recovery_frac: float = 0.8,
) -> Optional[float]:
    """Time for depth to recover to `recovery_frac` of pre-sweep depth.

    ``post_sweep_depths`` is [(ts_ms, depth), ...] after the sweep. Returns None
    when recovery never happens inside the supplied horizon (a fragile book).
    """
    if pre_sweep_depth is None or pre_sweep_depth <= 0 or not post_sweep_depths:
        return None
    target = float(pre_sweep_depth) * float(recovery_frac)
    base_ts = int(post_sweep_depths[0][0])
    for ts, depth in post_sweep_depths:
        if depth is not None and float(depth) >= target:
            return float(int(ts) - base_ts)
    return None


def queue_toxicity(
    fill_count: int, adverse_fill_count: int
) -> Optional[float]:
    """Share of passive fills followed by adverse price movement."""
    if fill_count <= 0:
        return None
    return max(0.0, min(1.0, float(adverse_fill_count) / float(fill_count)))


def classify_microstructure(
    *,
    obi: Optional[float],
    depth_velocity_top3: Optional[float],
    flicker_ratio: Optional[float],
    resilience_ms: Optional[float],
    toxicity: Optional[float],
    n_levels: int,
) -> str:
    """Order-book microstructure state from the five declared microstructure axes.

    Requires genuine multi-level depth (``n_levels >= 2``). With L1 only the
    classifier returns UNKNOWN instead of pretending a book shape exists.
    """
    if n_levels < 2:
        return UNKNOWN
    if obi is None:
        return UNKNOWN
    # Spoofing intensity dominates: flickering quotes with no fills.
    if flicker_ratio is not None and flicker_ratio >= THRESHOLDS["spoof_flicker_ratio"]:
        return "MICRO_SPOOFING"
    # Fragility: depth depleting and/or book failing to recover after a sweep.
    depleting = depth_velocity_top3 is not None and depth_velocity_top3 < 0
    fragile = resilience_ms is None or resilience_ms > THRESHOLDS["resilience_fast_ms"]
    if depleting and fragile:
        return "MICRO_THIN_FRAGILE"
    if toxicity is not None and toxicity >= THRESHOLDS["toxicity_high"]:
        return "MICRO_THIN_FRAGILE"
    if obi >= THRESHOLDS["obi_skew"]:
        return "MICRO_BID_SKEW"
    if obi <= -THRESHOLDS["obi_skew"]:
        return "MICRO_ASK_SKEW"
    if resilience_ms is not None and resilience_ms <= THRESHOLDS["resilience_fast_ms"]:
        return "MICRO_RESILIENT"
    return "MICRO_BALANCED"


def classify_funding_oi(
    price_change: Optional[float],
    oi_change: Optional[float],
    funding_rate: Optional[float] = None,
) -> str:
    """4-quadrant institutional flow state.

    Long Build-up  : price up + OI up      (new longs)
    Short Covering : price up + OI down    (shorts closing)
    Short Build-up : price down + OI up    (new shorts)
    Long Flush     : price down + OI down  (longs liquidating)
    """
    if price_change is None or oi_change is None:
        return UNKNOWN
    if not (math.isfinite(float(price_change)) and math.isfinite(float(oi_change))):
        return UNKNOWN
    move = THRESHOLDS["funding_oi_move"]
    if abs(float(price_change)) < move and abs(float(oi_change)) < move:
        return UNKNOWN
    price_up = float(price_change) > 0
    oi_up = float(oi_change) > 0
    if price_up and oi_up:
        return "LONG_BUILDUP"
    if price_up and not oi_up:
        return "SHORT_COVERING"
    if not price_up and oi_up:
        return "SHORT_BUILDUP"
    return "LONG_FLUSH"


def classify_options(
    *,
    net_gex: Optional[float],
    iv_skew: Optional[float],
    spot: Optional[float],
    gamma_flip: Optional[float],
) -> str:
    """Options state from GEX sign/position and IV skew direction."""
    if net_gex is None and iv_skew is None:
        return UNKNOWN
    if iv_skew is not None and math.isfinite(float(iv_skew)):
        if float(iv_skew) >= THRESHOLDS["iv_skew_call"]:
            return "IV_SKEW_CALL"
        if float(iv_skew) <= THRESHOLDS["iv_skew_put"]:
            return "IV_SKEW_PUT"
    if net_gex is not None and math.isfinite(float(net_gex)):
        if float(net_gex) > 0:
            return "GEX_POS_STABLE"
        return "GEX_NEG_VOLATILE"
    return UNKNOWN


def classify_liquidation(
    liquidation_notional: Optional[float], history: Sequence[float]
) -> str:
    """Liquidation intensity against its own past distribution."""
    if liquidation_notional is None or not math.isfinite(float(liquidation_notional)):
        return UNKNOWN
    hist = [h for h in history if h is not None and math.isfinite(float(h))]
    if len(hist) < 5:
        return UNKNOWN
    med = float(np.median(hist))
    v = float(liquidation_notional)
    if med <= 0:
        return "LIQ_QUIET" if v <= 0 else "LIQ_CASCADE"
    ratio = v / med
    if ratio >= THRESHOLDS["liq_cascade_mult"]:
        return "LIQ_CASCADE"
    if ratio >= THRESHOLDS["liq_active_mult"]:
        return "LIQ_LONG_SQUEEZE"
    return "LIQ_QUIET"


def classify_data_quality(
    *,
    staleness_ms: Optional[float],
    sequence_gaps: int = 0,
    warmup_incomplete: bool = False,
) -> str:
    """Data-quality state. Warm-up outranks gaps, which outrank staleness."""
    if warmup_incomplete:
        return "DQ_WARMUP"
    if sequence_gaps and sequence_gaps > 0:
        return "DQ_GAPPED"
    if staleness_ms is not None and float(staleness_ms) > THRESHOLDS["stale_ms"]:
        return "DQ_STALE"
    if staleness_ms is None:
        return UNKNOWN
    return "DQ_CLEAN"


def classify_exchange_structure(
    *,
    basis_bps: Optional[float],
    lead_lag_corr: Optional[float],
    delta_price: Optional[float],
    deribit_price: Optional[float],
) -> str:
    """3-pillar structure state from basis and lead-lag correlation."""
    if basis_bps is None or not math.isfinite(float(basis_bps)):
        return UNKNOWN
    if abs(float(basis_bps)) >= THRESHOLDS["structure_basis_bps"]:
        return "STRUCT_DIVERGENT"
    if lead_lag_corr is not None and math.isfinite(float(lead_lag_corr)):
        if float(lead_lag_corr) >= 0.5:
            return "STRUCT_DERIBIT_LEADS"
        if float(lead_lag_corr) <= -0.5:
            return "STRUCT_DELTA_LEADS"
    return "STRUCT_CONVERGED"


# ══════════════════════════════════════════════════════════════════════════════
#  Drift detection — river ADWIN, ruptures PELT, hmmlearn
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class DriftPoint:
    ts_ms: int
    detector: str
    regime: str
    magnitude: Optional[float]
    detail: str = ""

    def as_row(self) -> dict:
        return {
            "ts_ms": self.ts_ms,
            "detector": self.detector,
            "regime": self.regime,
            "magnitude": None if self.magnitude is None else round(self.magnitude, 8),
            "detail": self.detail,
        }


def adwin_drift(
    values: Sequence[float],
    timestamps_ms: Sequence[int],
    *,
    regime: str,
    delta: float = 0.002,
) -> List[DriftPoint]:
    """River ADWIN change detection on a scalar series (online, no look-ahead)."""
    from river import drift as _drift

    if len(values) != len(timestamps_ms):
        raise ValueError("values and timestamps_ms must be the same length")
    det = _drift.ADWIN(delta=delta)
    out: List[DriftPoint] = []
    for v, ts in zip(values, timestamps_ms):
        if v is None or not math.isfinite(float(v)):
            continue
        det.update(float(v))
        if det.drift_detected:
            out.append(
                DriftPoint(
                    ts_ms=int(ts),
                    detector="ADWIN",
                    regime=regime,
                    magnitude=float(det.width) if hasattr(det, "width") else None,
                    detail=f"delta={delta}",
                )
            )
    return out


def pelt_changepoints(
    values: Sequence[float],
    timestamps_ms: Sequence[int],
    *,
    regime: str,
    penalty: float = 10.0,
    model: str = "l2",
    max_points: int = 5000,
) -> List[DriftPoint]:
    """Offline PELT changepoint detection (ruptures) on the same series.

    ``max_points`` bounds the series handed to PELT, which is superlinear in
    length. When the series is longer it is reduced by a UNIFORM stride — a
    declared, order-preserving subsample (never a favourable slice). The stride
    is recorded on every returned point so the bound is auditable.
    """
    import ruptures as rpt

    arr = np.asarray(
        [float(v) if v is not None and math.isfinite(float(v)) else np.nan for v in values],
        dtype=float,
    )
    if arr.size < 4 or np.all(np.isnan(arr)):
        return []
    ts = [int(t) for t in timestamps_ms]
    stride = 1
    if max_points and arr.size > int(max_points):
        stride = int(math.ceil(arr.size / float(max_points)))
        keep = np.arange(0, arr.size, stride)
        arr = arr[keep]
        ts = [ts[int(k)] for k in keep]
    # Fill NaN by forward/backward hold so PELT sees a contiguous series.
    idx = np.arange(arr.size)
    good = ~np.isnan(arr)
    if good.sum() < 2:
        return []
    arr = np.interp(idx, idx[good], arr[good])
    algo = rpt.Pelt(model=model, min_size=2, jump=1).fit(arr.reshape(-1, 1))
    try:
        breaks = algo.predict(pen=float(penalty))
    except Exception:  # noqa: BLE001 - ruptures raises on degenerate input
        return []
    out: List[DriftPoint] = []
    for b in breaks:
        if b >= len(ts):
            continue
        out.append(
            DriftPoint(
                ts_ms=int(ts[b]),
                detector="PELT",
                regime=regime,
                magnitude=float(b),
                detail=f"penalty={penalty} model={model} stride={stride}",
            )
        )
    return out


def hmm_state_series(
    values: Sequence[float],
    *,
    n_states: int = 3,
    seed: int = 20261107,
) -> Optional[List[int]]:
    """Gaussian HMM state path over a scalar series (hmmlearn).

    Returns None when the series is too short or degenerate; a fabricated state
    path would be worse than an admitted gap.
    """
    from hmmlearn.hmm import GaussianHMM

    arr = np.asarray(
        [float(v) if v is not None and math.isfinite(float(v)) else np.nan for v in values],
        dtype=float,
    )
    if arr.size < n_states * 5:
        return None
    idx = np.arange(arr.size)
    good = ~np.isnan(arr)
    if good.sum() < n_states * 5:
        return None
    arr = np.interp(idx, idx[good], arr[good])
    if float(np.std(arr)) == 0.0:
        return None
    model = GaussianHMM(
        n_components=int(n_states),
        covariance_type="diag",
        n_iter=200,
        random_state=int(seed),
    )
    try:
        model.fit(arr.reshape(-1, 1))
        return [int(s) for s in model.predict(arr.reshape(-1, 1))]
    except Exception:  # noqa: BLE001 - hmmlearn raises on singular covariance
        return None


# ══════════════════════════════════════════════════════════════════════════════
#  Analyzer
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class RegimeSummary:
    """Per-regime state distribution and per-state performance."""

    regime: str
    counts: Dict[str, int] = field(default_factory=dict)
    coverage: float = 0.0
    n_observations: int = 0
    performance: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    drift_points: int = 0
    provenance: str = "REAL"

    def as_rows(self) -> List[dict]:
        rows: List[dict] = []
        for state, count in sorted(self.counts.items(), key=lambda kv: -kv[1]):
            perf = self.performance.get(state, {})
            rows.append(
                {
                    "regime": self.regime,
                    "state": state,
                    "count": count,
                    "share": round(count / self.n_observations, 6) if self.n_observations else None,
                    "trade_count": perf.get("trade_count"),
                    "expectancy": perf.get("expectancy"),
                    "win_rate": perf.get("win_rate"),
                    "total_net_pnl": perf.get("total_net_pnl"),
                    "drift_points": self.drift_points,
                    "provenance": self.provenance,
                }
            )
        return rows


class RegimeAnalyzer:
    """Classifies all eight regimes and flags drift — never filters results."""

    def __init__(self) -> None:
        self._observations: List[RegimeObservation] = []
        self._drift: List[DriftPoint] = []

    # ── Ingestion ────────────────────────────────────────────────────────────
    def add(self, obs: RegimeObservation) -> None:
        for name, state in obs.states.items():
            if name not in REGIME_STATES:
                raise RegimeError(f"unknown regime {name!r}")
            if state not in REGIME_STATES[name]:
                raise RegimeError(f"{name}: state {state!r} not in declared vocabulary")
        self._observations.append(obs)

    def add_drift(self, points: Iterable[DriftPoint]) -> None:
        self._drift.extend(points)

    # ── Reporting ────────────────────────────────────────────────────────────
    @property
    def observations(self) -> List[RegimeObservation]:
        return list(self._observations)

    def summaries(
        self, trades_by_ts: Optional[Dict[int, List[float]]] = None
    ) -> Dict[str, RegimeSummary]:
        """State distribution per regime, optionally with per-state performance."""
        out: Dict[str, RegimeSummary] = {}
        n = len(self._observations)
        for name in ALL_REGIMES:
            counts: Dict[str, int] = {}
            for obs in self._observations:
                state = obs.states.get(name, UNKNOWN)
                counts[state] = counts.get(state, 0) + 1
            known = sum(c for s, c in counts.items() if s != UNKNOWN)
            summary = RegimeSummary(
                regime=name,
                counts=counts,
                coverage=(known / n) if n else 0.0,
                n_observations=n,
                drift_points=sum(1 for d in self._drift if d.regime == name),
            )
            if trades_by_ts:
                perf: Dict[str, List[float]] = {}
                for obs in self._observations:
                    state = obs.states.get(name, UNKNOWN)
                    pnls = trades_by_ts.get(obs.ts_ms)
                    if pnls:
                        perf.setdefault(state, []).extend(pnls)
                for state, pnls in perf.items():
                    arr = np.asarray(pnls, dtype=float)
                    summary.performance[state] = {
                        "trade_count": int(arr.size),
                        "expectancy": float(np.mean(arr)) if arr.size else None,
                        "win_rate": float(np.mean(arr > 0)) if arr.size else None,
                        "total_net_pnl": float(np.sum(arr)) if arr.size else None,
                    }
            out[name] = summary
        return out

    def drift_summary(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for d in self._drift:
            key = f"{d.regime}:{d.detector}"
            out[key] = out.get(key, 0) + 1
        return out

    def coverage_report(self) -> Dict[str, float]:
        n = len(self._observations)
        if n == 0:
            return {name: 0.0 for name in ALL_REGIMES}
        out: Dict[str, float] = {}
        for name in ALL_REGIMES:
            known = sum(
                1 for obs in self._observations if obs.states.get(name, UNKNOWN) != UNKNOWN
            )
            out[name] = known / n
        return out


def assert_no_dropped_periods(
    reported_ts: Sequence[int], window_ts: Sequence[int], *, what: str = "report"
) -> None:
    """Anti-cherry-picking guard.

    Every timestamp the window contains must appear in the reported set. This is
    what stops a favourable-period-only result from being published: dropping an
    unfavourable slice raises instead of quietly improving the numbers.
    """
    missing = sorted(set(int(t) for t in window_ts) - set(int(t) for t in reported_ts))
    if missing:
        raise CherryPickError(
            f"{what}: {len(missing)} period(s) present in the window are absent from "
            f"the report (first missing ts={missing[0]}); dropping periods is forbidden"
        )
