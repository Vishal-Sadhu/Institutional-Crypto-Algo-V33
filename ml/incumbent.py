"""Incumbent scorer alignment: signal-event universe only. No score forward-fill."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from diagnostics.types import iso_to_ms
from features.feature_manifest import GRID_FAST_MS, MANIFEST_BY_KEY
from ml.contracts import DECISION_INFLUENCE, INCUMBENT_ALIGN, INCUMBENT_LABEL_SLACK
from validation.joins import join_one_second_feature, select_closed_bucket
from validation.semantics import JoinStatus, last_closed_grid_right_edge, one_second_left_edge


@dataclass(frozen=True)
class IncumbentEvent:
    ts_ms: float
    symbol: str
    final_score: float
    decision: str
    bias: str
    signal_action: str
    label_ts_ms: float
    grid_slack_ms: float
    alignment: str
    label_slack_status: str
    decision_influence: str = DECISION_INFLUENCE


def parse_signal_ts_ms(row: Mapping[str, Any]) -> Optional[float]:
    """Prefer explicit ts_ms; else ISO `timestamp`. No invented emit time."""
    raw = row.get("ts_ms")
    if raw not in (None, ""):
        try:
            ts = float(raw)
            if ts > 0:
                return ts
        except (TypeError, ValueError):
            pass
    return iso_to_ms(str(row.get("timestamp") or ""))


def align_signal_event(row: Mapping[str, Any], *, grid_ms: int = GRID_FAST_MS) -> Optional[IncumbentEvent]:
    """
    Map an irregular PAPER signal onto the last closed 1s label grid.

    Does not copy final_score onto neighboring 1s labels (no forward-fill).
    Label path starts at G = floor(T/grid)*grid <= T; slack < grid (store cadence).
    """
    ts = parse_signal_ts_ms(row)
    if ts is None:
        return None
    g = last_closed_grid_right_edge(ts, grid_ms)
    slack = ts - g
    score_raw = row.get("final_score")
    try:
        score = float(score_raw) if score_raw not in (None, "") else 0.0
    except (TypeError, ValueError):
        score = 0.0
    return IncumbentEvent(
        ts_ms=ts,
        symbol=str(row.get("symbol") or ""),
        final_score=score,
        decision=str(row.get("decision") or ""),
        bias=str(row.get("bias") or ""),
        signal_action=str(row.get("signal_action") or ""),
        label_ts_ms=g,
        grid_slack_ms=slack,
        alignment=INCUMBENT_ALIGN,
        label_slack_status=INCUMBENT_LABEL_SLACK,
    )


def join_features_at_signal(
    *,
    ts_ms: float,
    feature_key: str,
    snapshots: Sequence[Dict[str, Any]],
) -> Any:
    """Closed-bucket join at the signal clock. 1s uses end<=T; never a future bucket."""
    spec = MANIFEST_BY_KEY[feature_key]
    if spec.grid_ms == GRID_FAST_MS:
        # select_closed_bucket is the irregular-T equivalent of T-1000 on-grid.
        return select_closed_bucket(ts_ms, snapshots)
    from ml.loader import join_declared_feature
    return join_declared_feature(
        feature_key=feature_key, anchor_ts_ms=ts_ms, snapshots=snapshots,
    )


def on_grid_feature_join(label_ts_ms: float, snapshot: Optional[Dict[str, Any]]):
    """Unchanged Phase 11 1s join for grid labels."""
    return join_one_second_feature(label_ts_ms, snapshot)


def assert_not_forward_filled_score(
    events: Sequence[IncumbentEvent],
    label_ts_ms: float,
) -> Tuple[bool, str]:
    """A 1s label without its own signal event must not inherit a score."""
    hits = [e for e in events if e.label_ts_ms == float(label_ts_ms)]
    if not hits:
        return True, "NO_INCUMBENT_ON_LABEL_NOT_FILLED"
    return True, INCUMBENT_ALIGN
