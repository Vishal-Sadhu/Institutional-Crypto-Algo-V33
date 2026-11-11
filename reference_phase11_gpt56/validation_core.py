from __future__ import annotations

from collections.abc import Iterable, Sequence
from math import isnan
from typing import Optional

from .models import (
    CurvePoint,
    FeatureSnapshot,
    HistoryDecision,
    JoinResult,
    JoinStatus,
    LabelRow,
    ValidationSample,
    ValidationStatus,
)

PURGE_MS = 62_000
DEFAULT_SETTLE_MS = 2_000
DEFAULT_MIN_HISTORY_MS = 14 * 24 * 60 * 60 * 1000


def require_positive_ms(value: int, name: str) -> None:
    if value <= 0:
        raise ValueError(f"{name} must be positive")


def one_second_feature_bucket(anchor_ts_ms: int) -> int:
    """Return the left edge B for a right-edge 1-second label at T."""
    return anchor_ts_ms - 1_000


def bucket_end_ms(bucket_ts_ms: int, grid_ms: int) -> int:
    require_positive_ms(grid_ms, "grid_ms")
    return bucket_ts_ms + grid_ms


def select_closed_bucket(
    anchor_ts_ms: int,
    features: Iterable[FeatureSnapshot],
) -> JoinResult:
    """
    Latest bucket whose interval ends at or before T.
    Not nearest-neighbor; never selects a future-ending bucket.
    """
    candidates = [
        f for f in features
        if f.grid_ms > 0 and bucket_end_ms(f.bucket_ts_ms, f.grid_ms) <= anchor_ts_ms
    ]

    if not candidates:
        return JoinResult(
            status=JoinStatus.MISSING,
            feature=None,
            expected_bucket_ts_ms=None,
            reason="NO_BUCKET_ENDING_AT_OR_BEFORE_ANCHOR",
        )

    selected = max(
        candidates,
        key=lambda f: (bucket_end_ms(f.bucket_ts_ms, f.grid_ms), f.bucket_ts_ms),
    )

    return JoinResult(
        status=JoinStatus.JOINED,
        feature=selected,
        expected_bucket_ts_ms=selected.bucket_ts_ms,
    )


def join_one_second_feature(
    anchor_ts_ms: int,
    feature: Optional[FeatureSnapshot],
) -> JoinResult:
    """
    Exact 1-second causal join: B = T - 1000.
    bucket_ts_ms == T is [T, T+1000) and is rejected.
    """
    expected = one_second_feature_bucket(anchor_ts_ms)

    if feature is None:
        return JoinResult(
            status=JoinStatus.MISSING,
            feature=None,
            expected_bucket_ts_ms=expected,
            reason="MISSING_REQUIRED_1S_BUCKET",
        )

    if feature.grid_ms != 1_000:
        return JoinResult(
            status=JoinStatus.INVALID,
            feature=None,
            expected_bucket_ts_ms=expected,
            reason="FEATURE_GRID_IS_NOT_1S",
        )

    if feature.bucket_ts_ms != expected:
        reason = (
            "REJECTED_FUTURE_BUCKET"
            if feature.bucket_ts_ms == anchor_ts_ms
            else "WRONG_1S_BUCKET"
        )
        return JoinResult(
            status=JoinStatus.INVALID,
            feature=None,
            expected_bucket_ts_ms=expected,
            reason=reason,
        )

    return JoinResult(
        status=JoinStatus.JOINED,
        feature=feature,
        expected_bucket_ts_ms=expected,
    )


def path_complete_at(
    anchor_ts_ms: int,
    horizon_ms: int,
    settle_ms: int = DEFAULT_SETTLE_MS,
) -> int:
    require_positive_ms(horizon_ms, "horizon_ms")
    if settle_ms < 0:
        raise ValueError("settle_ms cannot be negative")
    return anchor_ts_ms + horizon_ms + settle_ms


def all_horizons_persist_ready_at(
    anchor_ts_ms: int,
    max_horizon_ms: int = 60_000,
    settle_ms: int = DEFAULT_SETTLE_MS,
) -> int:
    return path_complete_at(anchor_ts_ms, max_horizon_ms, settle_ms)


def is_raw_return_valid(label: LabelRow) -> bool:
    return (
        label.return_bps is not None
        and not isnan(label.return_bps)
        and label.status == "OK"
    )


def make_sample(
    anchor_ts_ms: int,
    horizon_ms: int,
    feature: FeatureSnapshot,
    label: LabelRow,
    signal: float,
) -> Optional[ValidationSample]:
    """Return None rather than filling missing labels or features."""
    if label.label_ts_ms != anchor_ts_ms:
        return None
    if label.horizon_ms != horizon_ms:
        return None
    if not is_raw_return_valid(label):
        return None
    if isnan(signal):
        return None

    return ValidationSample(
        anchor_ts_ms=anchor_ts_ms,
        horizon_ms=horizon_ms,
        feature=feature,
        label=label,
        signal=signal,
    )


def pearson_ic(samples: Sequence[ValidationSample]) -> Optional[float]:
    """corr(signed_feature, raw_return_bps). No sign-adjusted y, MFE, or final_score."""
    if len(samples) < 2:
        return None

    x = [s.signal for s in samples]
    y = [s.label.return_bps for s in samples]

    if any(v is None or isnan(v) for v in y):
        return None

    x_mean = sum(x) / len(x)
    y_mean = sum(y) / len(y)

    numerator = sum((a - x_mean) * (b - y_mean) for a, b in zip(x, y))
    x_var = sum((a - x_mean) ** 2 for a in x)
    y_var = sum((b - y_mean) ** 2 for b in y)

    if x_var == 0 or y_var == 0:
        return None

    return numerator / (x_var * y_var) ** 0.5


def non_overlapping_samples(
    samples: Sequence[ValidationSample],
) -> list[ValidationSample]:
    """Confirmatory sampling: one sample every horizon, per horizon independently."""
    output: list[ValidationSample] = []

    for horizon in sorted({s.horizon_ms for s in samples}):
        group = sorted(
            (s for s in samples if s.horizon_ms == horizon),
            key=lambda s: s.anchor_ts_ms,
        )
        next_allowed: Optional[int] = None

        for sample in group:
            if next_allowed is None or sample.anchor_ts_ms >= next_allowed:
                output.append(sample)
                next_allowed = sample.anchor_ts_ms + horizon

    return sorted(output, key=lambda s: (s.anchor_ts_ms, s.horizon_ms))


def purge_until_ms(anchor_ts_ms: int, purge_ms: int = PURGE_MS) -> int:
    if purge_ms < 0:
        raise ValueError("purge_ms cannot be negative")
    return anchor_ts_ms + purge_ms


def embargo_until_ms(
    anchor_ts_ms: int,
    embargo_ms: int = 0,
) -> int:
    if embargo_ms < 0:
        raise ValueError("embargo_ms cannot be negative")
    return anchor_ts_ms + embargo_ms


def history_sufficiency(
    samples: Sequence[ValidationSample],
    minimum_history_ms: int = DEFAULT_MIN_HISTORY_MS,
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
            span_ms=0,
            required_span_ms=minimum_history_ms,
            reason="NO_VALID_JOINED_OBSERVATIONS",
        )

    span = timestamps[-1] - timestamps[0]
    status = (
        ValidationStatus.READY
        if span >= minimum_history_ms
        else ValidationStatus.INSUFFICIENT_HISTORY
    )

    return HistoryDecision(
        status=status,
        valid_observations=len(samples),
        first_ts_ms=timestamps[0],
        last_ts_ms=timestamps[-1],
        span_ms=span,
        required_span_ms=minimum_history_ms,
        reason="SUFFICIENT_SPAN" if status == ValidationStatus.READY
        else "VALID_SPAN_BELOW_REQUIRED_MINIMUM",
    )


def signal_edge_curve(
    samples: Sequence[ValidationSample],
) -> list[CurvePoint]:
    """Diagnostic cumulative signed-signal × raw-return. Not P&L."""
    ordered = sorted(samples, key=lambda s: (s.anchor_ts_ms, s.horizon_ms))
    cumulative = 0.0
    output: list[CurvePoint] = []

    for sample in ordered:
        assert sample.label.return_bps is not None
        edge = sample.signal * sample.label.return_bps
        cumulative += edge
        output.append(
            CurvePoint(
                anchor_ts_ms=sample.anchor_ts_ms,
                horizon_ms=sample.horizon_ms,
                edge=edge,
                cumulative_edge=cumulative,
            )
        )

    return output
