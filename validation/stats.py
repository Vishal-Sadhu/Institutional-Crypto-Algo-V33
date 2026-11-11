"""Narrow feature-level stats. Not tradable P&L. Not Batch-1 scorer IC."""
from __future__ import annotations

from dataclasses import dataclass
from math import isnan
from typing import List, Optional, Sequence

from validation.semantics import MIN_HISTORY_MS, ValidationStatus


@dataclass(frozen=True)
class ValidationSample:
    anchor_ts_ms: float
    horizon_ms: int
    signal: float
    return_bps: float
    feature_key: str


@dataclass(frozen=True)
class CurvePoint:
    anchor_ts_ms: float
    horizon_ms: int
    edge: float
    cumulative_edge: float


@dataclass(frozen=True)
class HistoryDecision:
    status: ValidationStatus
    valid_observations: int
    first_ts_ms: Optional[float]
    last_ts_ms: Optional[float]
    span_ms: float
    required_span_ms: int
    reason: str


def make_sample(
    *,
    anchor_ts_ms: float,
    horizon_ms: int,
    signal: Optional[float],
    return_bps: Optional[float],
    label_status: str,
    feature_key: str,
) -> Optional[ValidationSample]:
    if signal is None or (isinstance(signal, float) and isnan(signal)):
        return None
    if return_bps is None or (isinstance(return_bps, float) and isnan(return_bps)):
        return None
    if str(label_status) != "OK":
        return None
    return ValidationSample(
        anchor_ts_ms=float(anchor_ts_ms),
        horizon_ms=int(horizon_ms),
        signal=float(signal),
        return_bps=float(return_bps),
        feature_key=feature_key,
    )


def pearson_ic(samples: Sequence[ValidationSample]) -> Optional[float]:
    """NARROW FEATURE-LEVEL: corr(signed_feature, raw return_bps)."""
    if len(samples) < 2:
        return None
    x = [s.signal for s in samples]
    y = [s.return_bps for s in samples]
    n = len(x)
    x_mean = sum(x) / n
    y_mean = sum(y) / n
    num = sum((a - x_mean) * (b - y_mean) for a, b in zip(x, y))
    x_var = sum((a - x_mean) ** 2 for a in x)
    y_var = sum((b - y_mean) ** 2 for b in y)
    if x_var == 0.0 or y_var == 0.0:
        return None
    return num / (x_var * y_var) ** 0.5


def non_overlapping_samples(samples: Sequence[ValidationSample]) -> List[ValidationSample]:
    """Confirmatory sampling: stride = horizon, independently per horizon."""
    output: List[ValidationSample] = []
    for horizon in sorted({s.horizon_ms for s in samples}):
        group = sorted(
            (s for s in samples if s.horizon_ms == horizon),
            key=lambda s: s.anchor_ts_ms,
        )
        next_allowed: Optional[float] = None
        for sample in group:
            if next_allowed is None or sample.anchor_ts_ms >= next_allowed:
                output.append(sample)
                next_allowed = sample.anchor_ts_ms + horizon
    return sorted(output, key=lambda s: (s.anchor_ts_ms, s.horizon_ms))


def history_sufficiency(
    samples: Sequence[ValidationSample],
    minimum_history_ms: int = MIN_HISTORY_MS,
) -> HistoryDecision:
    if minimum_history_ms < 0:
        raise ValueError("minimum_history_ms cannot be negative")
    timestamps = sorted({s.anchor_ts_ms for s in samples})
    if not timestamps:
        return HistoryDecision(
            status=ValidationStatus.INSUFFICIENT_HISTORY,
            valid_observations=0,
            first_ts_ms=None,
            last_ts_ms=None,
            span_ms=0.0,
            required_span_ms=minimum_history_ms,
            reason="NO_VALID_JOINED_OBSERVATIONS",
        )
    span = timestamps[-1] - timestamps[0]
    ready = span >= minimum_history_ms
    return HistoryDecision(
        status=ValidationStatus.READY if ready else ValidationStatus.INSUFFICIENT_HISTORY,
        valid_observations=len(samples),
        first_ts_ms=timestamps[0],
        last_ts_ms=timestamps[-1],
        span_ms=span,
        required_span_ms=minimum_history_ms,
        reason="SUFFICIENT_SPAN" if ready else "VALID_SPAN_BELOW_REQUIRED_MINIMUM",
    )


def signal_edge_curve(samples: Sequence[ValidationSample]) -> List[CurvePoint]:
    """signed feature × raw forward return. Not P&L, equity, or tradable return."""
    ordered = sorted(samples, key=lambda s: (s.anchor_ts_ms, s.horizon_ms))
    cumulative = 0.0
    out: List[CurvePoint] = []
    for sample in ordered:
        edge = sample.signal * sample.return_bps
        cumulative += edge
        out.append(
            CurvePoint(
                anchor_ts_ms=sample.anchor_ts_ms,
                horizon_ms=sample.horizon_ms,
                edge=edge,
                cumulative_edge=cumulative,
            )
        )
    return out
