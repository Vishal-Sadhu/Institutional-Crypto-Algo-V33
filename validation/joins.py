"""Causal Phase 6 → Phase 7 joins. No kNN, no forward-fill, no invented emit_ts."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional

from diagnostics.types import SourceStatus

from validation.semantics import GRID_1S_MS, JoinStatus, one_second_left_edge

_OK_STATUS = SourceStatus.REAL.value


@dataclass(frozen=True)
class JoinResult:
    status: JoinStatus
    snapshot: Optional[Dict[str, Any]]
    expected_bucket_ts_ms: Optional[float]
    reason: str = ""
    event_age_ms: Optional[float] = None


def bucket_end_ms(bucket_ts_ms: float, grid_ms: int) -> float:
    if grid_ms <= 0:
        raise ValueError("grid_ms must be positive")
    return float(bucket_ts_ms) + float(grid_ms)


def join_one_second_feature(
    anchor_ts_ms: float,
    snapshot: Optional[Dict[str, Any]],
) -> JoinResult:
    """
    Exact 1s join: feature.bucket_ts_ms == T - 1000.
    Rejects bucket_ts_ms == T ([T, T+1000) lookahead).
    Missing/stale/non-REAL → MISSING/INVALID, never filled.
    """
    expected = one_second_left_edge(anchor_ts_ms)
    if snapshot is None:
        return JoinResult(JoinStatus.MISSING, None, expected, "MISSING_REQUIRED_1S_BUCKET")

    grid = int(snapshot.get("grid_ms") or 0)
    if grid != GRID_1S_MS:
        return JoinResult(JoinStatus.INVALID, None, expected, "FEATURE_GRID_IS_NOT_1S")

    b = float(snapshot["bucket_ts_ms"])
    if b != expected:
        reason = "REJECTED_FUTURE_BUCKET" if b == float(anchor_ts_ms) else "WRONG_1S_BUCKET"
        return JoinResult(JoinStatus.INVALID, None, expected, reason)

    status = str(snapshot.get("status") or "")
    if status != _OK_STATUS:
        return JoinResult(JoinStatus.INVALID, None, expected, f"FEATURE_STATUS_{status or 'EMPTY'}")

    if snapshot.get("value") is None:
        return JoinResult(JoinStatus.MISSING, None, expected, "FEATURE_VALUE_NULL")

    return JoinResult(JoinStatus.JOINED, snapshot, expected, "")


def select_closed_bucket(
    anchor_ts_ms: float,
    snapshots: Iterable[Dict[str, Any]],
) -> JoinResult:
    """Latest bucket with interval end <= T. Future-ending buckets excluded."""
    t = float(anchor_ts_ms)
    candidates = []
    for s in snapshots:
        grid = int(s.get("grid_ms") or 0)
        if grid <= 0:
            continue
        end = bucket_end_ms(float(s["bucket_ts_ms"]), grid)
        if end <= t:
            candidates.append((end, float(s["bucket_ts_ms"]), s))
    if not candidates:
        return JoinResult(
            JoinStatus.MISSING, None, None, "NO_BUCKET_ENDING_AT_OR_BEFORE_ANCHOR",
        )
    candidates.sort(key=lambda x: (x[0], x[1]))
    _end, b, selected = candidates[-1]
    status = str(selected.get("status") or "")
    if status != _OK_STATUS:
        return JoinResult(JoinStatus.INVALID, None, b, f"FEATURE_STATUS_{status or 'EMPTY'}")
    if selected.get("value") is None:
        return JoinResult(JoinStatus.MISSING, None, b, "FEATURE_VALUE_NULL")
    return JoinResult(JoinStatus.JOINED, selected, b, "")


def _event_ts_ms(snapshot: Dict[str, Any]) -> Optional[float]:
    """Event-driven rows store event_ts_ms == bucket_ts_ms (feature_builder). Units: ms."""
    for key in ("event_ts_ms", "bucket_ts_ms"):
        raw = snapshot.get(key)
        if raw is None or raw == "":
            continue
        try:
            return float(raw)
        except (TypeError, ValueError):
            continue
    return None


def join_event_driven_asof(
    anchor_ts_ms: float,
    snapshots: Iterable[Dict[str, Any]],
    ttl_ms: int,
) -> JoinResult:
    """
    Causal last-event-at-or-before-T join for grid_ms=0 features.

    TTL is FeatureSpec.ttl_ms (already declared: funding 30s, OI 10s), not invented.
    Latest event with ts <= T is selected. STALE/GAP is not skipped for an older REAL.
    Age > ttl → INVALID (not treated as current). Future ts excluded. No fill.
    """
    if int(ttl_ms) <= 0:
        raise ValueError("ttl_ms must be FeatureSpec.ttl_ms > 0")
    t = float(anchor_ts_ms)
    past = []
    for snap in snapshots:
        ts = _event_ts_ms(snap)
        if ts is None or ts > t:
            continue
        past.append((ts, snap))
    if not past:
        return JoinResult(JoinStatus.MISSING, None, None, "NO_EVENT_AT_OR_BEFORE_ANCHOR")
    past.sort(key=lambda x: x[0])
    ts, selected = past[-1]
    age = t - ts
    status = str(selected.get("status") or "")
    if status != _OK_STATUS:
        return JoinResult(
            JoinStatus.INVALID, selected, ts,
            f"FEATURE_STATUS_{status or 'EMPTY'}", event_age_ms=age,
        )
    if selected.get("value") is None:
        return JoinResult(
            JoinStatus.MISSING, selected, ts, "FEATURE_VALUE_NULL", event_age_ms=age,
        )
    if age > float(ttl_ms):
        return JoinResult(
            JoinStatus.INVALID, selected, ts, "EVENT_OLDER_THAN_TTL", event_age_ms=age,
        )
    return JoinResult(JoinStatus.JOINED, selected, ts, "", event_age_ms=age)
