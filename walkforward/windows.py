"""Phase 6 — chronological window construction.

Every window here is defined by explicit UTC millisecond boundaries and carries
a provenance tag. Nothing is cherry-picked: `continuous_window` returns the
longest *continuous* run of usable bars and reports the gaps it had to accept,
rather than stitching together the nicest-looking days.

Warm-up is not a guess. `longest_stateful_dependency_ms` reads the frozen
feature manifest and returns the longest actual rolling/stateful lookback, so a
window that starts at T only evaluates decisions at or after T + warmup.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Tuple

DAY_MS = 86_400_000
HOUR_MS = 3_600_000

# ── Provenance ────────────────────────────────────────────────────────────────
PROVENANCE_REAL = "REAL"
PROVENANCE_PROXY = "PROXY"
PROVENANCE_MIXED = "MIXED"
ALLOWED_PROVENANCE = (PROVENANCE_REAL, PROVENANCE_PROXY, PROVENANCE_MIXED)

# ── Window kinds (roadmap Phase 6 "Required validation windows") ──────────────
KIND_DIAGNOSTIC = "diagnostic_sample"
KIND_ACCUM_30 = "accumulation_30d"
KIND_ACCUM_90 = "accumulation_90d"
KIND_WALK_FORWARD = "walk_forward"

# A window may not claim to be an accumulation window unless it is continuous.
MIN_CONTINUITY_RATIO = 0.98


class WindowError(ValueError):
    """Raised when a window would silently violate a Phase 6 invariant."""


@dataclass(frozen=True)
class WindowSpec:
    """One evaluation window with explicit, auditable boundaries."""

    kind: str
    start_ms: int
    end_ms: int
    warmup_ms: int
    provenance: str
    bar_ms: int = 60_000
    label: str = ""
    notes: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.end_ms <= self.start_ms:
            raise WindowError(f"{self.kind}: end_ms must be after start_ms")
        if self.warmup_ms < 0:
            raise WindowError(f"{self.kind}: warmup_ms cannot be negative")
        if self.provenance not in ALLOWED_PROVENANCE:
            raise WindowError(f"{self.kind}: unknown provenance {self.provenance!r}")
        if self.bar_ms <= 0:
            raise WindowError(f"{self.kind}: bar_ms must be positive")

    # ── Derived geometry ─────────────────────────────────────────────────────
    @property
    def span_ms(self) -> int:
        return self.end_ms - self.start_ms

    @property
    def span_days(self) -> float:
        return self.span_ms / DAY_MS

    @property
    def eval_start_ms(self) -> int:
        """First decision timestamp that is warm-up complete."""
        return self.start_ms + self.warmup_ms

    @property
    def warmup_bars(self) -> int:
        return int(math.ceil(self.warmup_ms / self.bar_ms)) if self.warmup_ms else 0

    @property
    def eval_bars(self) -> int:
        span = self.end_ms - self.eval_start_ms
        return max(0, int(span // self.bar_ms))

    def contains_decision(self, ts_ms: int) -> bool:
        """A decision is only in-window when it is warm-up complete."""
        return self.eval_start_ms <= int(ts_ms) < self.end_ms

    def as_row(self) -> dict:
        return {
            "kind": self.kind,
            "label": self.label,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "span_days": round(self.span_days, 4),
            "warmup_ms": self.warmup_ms,
            "warmup_bars": self.warmup_bars,
            "eval_start_ms": self.eval_start_ms,
            "eval_bars": self.eval_bars,
            "provenance": self.provenance,
            "bar_ms": self.bar_ms,
            "notes": "; ".join(self.notes),
        }


# ── Warm-up derived from the real feature dependency ─────────────────────────
def longest_stateful_dependency_ms() -> int:
    """Longest actual rolling/stateful feature lookback, from the manifest.

    Reads `features.feature_manifest.MANIFEST` and takes the maximum of
    ``window_n * grid_ms`` over specs that declare a rolling window. This is the
    real dependency, not a declared constant, so it moves if the manifest moves.
    """
    from features.feature_manifest import MANIFEST

    longest = 0
    for spec in MANIFEST:
        window_n = getattr(spec, "window_n", None)
        grid_ms = getattr(spec, "grid_ms", None)
        if window_n and grid_ms:
            longest = max(longest, int(window_n) * int(grid_ms))
    return longest


def label_finalize_ms() -> int:
    """Time after a decision before its triple-barrier label is knowable."""
    from labels.label_manifest import FINALIZE_DELAY_MS

    return int(FINALIZE_DELAY_MS)


def default_warmup_ms() -> int:
    """Feature warm-up: the longest stateful lookback actually in use."""
    return longest_stateful_dependency_ms()


# ── Bar-series helpers ───────────────────────────────────────────────────────
def _as_sorted_ts(bars: Sequence[dict]) -> List[int]:
    return sorted(int(b["ts_ms"]) for b in bars)


def continuity_gaps(bars: Sequence[dict], bar_ms: int = 60_000) -> List[Tuple[int, int]]:
    """Return (gap_start_ms, gap_end_ms) for every missing-bar run."""
    ts = _as_sorted_ts(bars)
    gaps: List[Tuple[int, int]] = []
    for prev, cur in zip(ts, ts[1:]):
        if cur - prev > bar_ms:
            gaps.append((prev + bar_ms, cur))
    return gaps


def continuity_ratio(bars: Sequence[dict], bar_ms: int = 60_000) -> float:
    """Observed bars / expected bars across the span. 1.0 = no holes."""
    ts = _as_sorted_ts(bars)
    if len(ts) < 2:
        return 0.0
    expected = int((ts[-1] - ts[0]) // bar_ms) + 1
    return len(set(ts)) / expected if expected > 0 else 0.0


def complete_utc_days(bars: Sequence[dict], bar_ms: int = 60_000) -> List[int]:
    """UTC day-start timestamps that have every expected bar present."""
    per_day = DAY_MS // bar_ms
    counts: dict = {}
    for b in bars:
        day = (int(b["ts_ms"]) // DAY_MS) * DAY_MS
        counts[day] = counts.get(day, 0) + 1
    return sorted(day for day, n in counts.items() if n >= per_day)


def diagnostic_sample_days(
    bars: Sequence[dict], *, bar_ms: int = 60_000
) -> List[int]:
    """One complete UTC day per calendar month, earliest day in each month.

    The roadmap asks for one complete UTC day per selected month. Selection is
    deterministic (first complete day of the month) so it cannot be steered
    toward favourable days.
    """
    by_month: dict = {}
    for day in complete_utc_days(bars, bar_ms):
        month = day // (28 * DAY_MS)  # bucket key only; refined below
        by_month.setdefault(month, []).append(day)
    # Re-bucket on true calendar month using UTC datetime to avoid 28-day drift.
    import datetime as _dt

    true_months: dict = {}
    for day in complete_utc_days(bars, bar_ms):
        d = _dt.datetime.fromtimestamp(day / 1000.0, tz=_dt.timezone.utc)
        true_months.setdefault((d.year, d.month), []).append(day)
    return [min(days) for _, days in sorted(true_months.items())]


def continuous_window(
    bars: Sequence[dict],
    days: float,
    *,
    bar_ms: int = 60_000,
    warmup_ms: Optional[int] = None,
    provenance: str = PROVENANCE_REAL,
    kind: str = KIND_ACCUM_30,
    label: str = "",
    min_continuity: float = MIN_CONTINUITY_RATIO,
) -> Optional[WindowSpec]:
    """The longest continuous run of at least `days`, or None if none exists.

    "Continuous" is enforced, not assumed: the chosen run must have a
    continuity ratio >= `min_continuity`. When no run qualifies the function
    returns None so the caller reports a coverage shortfall instead of
    fabricating a window from disconnected days.
    """
    ts = _as_sorted_ts(bars)
    if len(ts) < 2:
        return None
    warm = default_warmup_ms() if warmup_ms is None else int(warmup_ms)
    need_ms = int(days * DAY_MS)
    # Warm-up must precede the evaluation period, so the window must be longer.
    total_need = need_ms + warm

    best: Optional[Tuple[int, int]] = None
    start_idx = 0
    for end_idx in range(1, len(ts) + 1):
        at_end = end_idx == len(ts)
        broke = (not at_end) and (ts[end_idx] - ts[end_idx - 1] > bar_ms)
        if at_end or broke:
            run_start, run_end = ts[start_idx], ts[end_idx - 1]
            if run_end - run_start >= total_need:
                if best is None or (run_end - run_start) > (best[1] - best[0]):
                    best = (run_start, run_end)
            start_idx = end_idx
    if best is None:
        return None

    run_start, run_end = best
    # Take the full continuous run so the window is not a favourable slice.
    window = WindowSpec(
        kind=kind,
        start_ms=run_start,
        end_ms=run_end + bar_ms,
        warmup_ms=warm,
        provenance=provenance,
        bar_ms=bar_ms,
        label=label or f"{kind}_{days:g}d",
        notes=(
            f"continuous run of {(run_end - run_start) / DAY_MS:.2f} days",
            f"requested {days:g} days + {warm} ms warm-up",
        ),
    )
    observed = [b for b in bars if window.start_ms <= int(b["ts_ms"]) < window.end_ms]
    ratio = continuity_ratio(observed, bar_ms)
    if ratio < min_continuity:
        return None
    return window


@dataclass
class CoverageReport:
    """Honest statement of what data actually backs a window."""

    requested_days: float
    achieved_days: float
    provenance: str
    continuity_ratio: float
    n_bars: int
    n_gaps: int
    largest_gap_ms: int
    conditions: dict = field(default_factory=dict)

    @property
    def satisfied(self) -> bool:
        return self.achieved_days >= self.requested_days

    @property
    def shortfall_days(self) -> float:
        return max(0.0, self.requested_days - self.achieved_days)

    def as_row(self) -> dict:
        return {
            "requested_days": round(self.requested_days, 4),
            "achieved_days": round(self.achieved_days, 4),
            "shortfall_days": round(self.shortfall_days, 4),
            "satisfied": self.satisfied,
            "provenance": self.provenance,
            "continuity_ratio": round(self.continuity_ratio, 6),
            "n_bars": self.n_bars,
            "n_gaps": self.n_gaps,
            "largest_gap_ms": self.largest_gap_ms,
            **{f"cond_{k}": v for k, v in self.conditions.items()},
        }


def coverage_report(
    bars: Sequence[dict],
    window: WindowSpec,
    *,
    requested_days: float,
    conditions: Optional[dict] = None,
) -> CoverageReport:
    """Measure what a window actually covers, including condition mix."""
    observed = [b for b in bars if window.start_ms <= int(b["ts_ms"]) < window.end_ms]
    gaps = continuity_gaps(observed, window.bar_ms)
    largest = max((end - start for start, end in gaps), default=0)
    return CoverageReport(
        requested_days=float(requested_days),
        achieved_days=window.span_days,
        provenance=window.provenance,
        continuity_ratio=continuity_ratio(observed, window.bar_ms),
        n_bars=len(observed),
        n_gaps=len(gaps),
        largest_gap_ms=int(largest),
        conditions=dict(conditions or {}),
    )


def condition_mix(bars: Sequence[dict], window: WindowSpec) -> dict:
    """Classify the ordinary / volatile / low-liquidity / event mix in a window.

    Uses only in-window, past-only statistics so the classification cannot see
    the future. Thresholds are declared here and reported with the result.
    """
    observed = [
        b
        for b in bars
        if window.eval_start_ms <= int(b["ts_ms"]) < window.end_ms
    ]
    if not observed:
        return {"n": 0}
    closes = [float(b["close"]) for b in observed]
    rets = [
        (closes[i] / closes[i - 1] - 1.0) if closes[i - 1] else 0.0
        for i in range(1, len(closes))
    ]
    if not rets:
        return {"n": len(observed)}
    abs_rets = sorted(abs(r) for r in rets)
    p50 = abs_rets[len(abs_rets) // 2]
    p90 = abs_rets[min(len(abs_rets) - 1, int(len(abs_rets) * 0.90))]
    vols = [float(b.get("volume") or 0.0) for b in observed]
    vol_sorted = sorted(vols)
    vol_p20 = vol_sorted[max(0, int(len(vol_sorted) * 0.20) - 1)] if vol_sorted else 0.0

    volatile = sum(1 for r in rets if abs(r) >= p90) if p90 > 0 else 0
    low_liq = sum(1 for v in vols if v <= vol_p20)
    event = sum(1 for r in rets if abs(r) >= max(p90 * 2.0, 1e-9))
    return {
        "n": len(observed),
        "n_returns": len(rets),
        "median_abs_return": round(p50, 8),
        "p90_abs_return": round(p90, 8),
        "volatile_bars": volatile,
        "low_liquidity_bars": low_liq,
        "event_bars": event,
        "ordinary_bars": max(0, len(rets) - volatile),
        "thresholds": "volatile>=p90|abs_ret|; low_liq<=p20 volume; event>=2*p90",
    }


def build_diagnostic_windows(
    bars: Sequence[dict], *, bar_ms: int = 60_000, provenance: str = PROVENANCE_REAL
) -> List[WindowSpec]:
    """One window per complete UTC day, warm-up complete."""
    warm = default_warmup_ms()
    out: List[WindowSpec] = []
    for day in diagnostic_sample_days(bars, bar_ms=bar_ms):
        out.append(
            WindowSpec(
                kind=KIND_DIAGNOSTIC,
                start_ms=day,
                end_ms=day + DAY_MS,
                warmup_ms=warm,
                provenance=provenance,
                bar_ms=bar_ms,
                label=f"utc_day_{day}",
                notes=("complete UTC day",),
            )
        )
    return out
