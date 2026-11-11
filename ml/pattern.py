"""Pattern-intelligence research contracts. No similarity cutoffs. No fake moves."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ml.contracts import (
    DECISION_INFLUENCE,
    DRIFT_THRESHOLD,
    MOVE_EVENT_THRESHOLD,
    REGIME_STATUS,
)
from ml.loader import CausalRow


class PatternState(str, Enum):
    PATTERN_MATCH = "PATTERN_MATCH"
    PATTERN_WEAK = "PATTERN_WEAK"
    PATTERN_UNCERTAIN = "PATTERN_UNCERTAIN"
    PATTERN_DRIFT = "PATTERN_DRIFT"
    OUT_OF_DISTRIBUTION = "OUT_OF_DISTRIBUTION"


class PatternLayer(str, Enum):
    DESCRIPTIVE_EVENT_STUDY = "DESCRIPTIVE_EVENT_STUDY"
    FEATURE_STABILITY = "FEATURE_STABILITY"
    SUPERVISED_PREDICTION = "SUPERVISED_PREDICTION"
    LIVE_PATTERN_SIMILARITY = "LIVE_PATTERN_SIMILARITY"
    STRATEGY_DECISION = "STRATEGY_DECISION"


@dataclass(frozen=True)
class EventStudyRow:
    """One labeled observation as a move-magnitude record. No significance cutoff."""
    underlying: str
    label_ts_ms: float
    horizon_ms: int
    return_bps: float
    utc_date: str
    features: Tuple[Tuple[str, float], ...]
    regime_metadata: str
    move_threshold_status: str = MOVE_EVENT_THRESHOLD
    decision_influence: str = DECISION_INFLUENCE


def utc_date_from_ms(ts_ms: float) -> str:
    """Calendar date is research metadata (crypto is 24x7), not a predictive feature."""
    import datetime
    dt = datetime.datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=datetime.timezone.utc)
    return dt.date().isoformat()


def event_study_from_rows(
    rows: Sequence[CausalRow],
    *,
    regime_metadata: str = REGIME_STATUS,
) -> List[EventStudyRow]:
    """Every OK joined row is a magnitude observation. No |return| cutoff."""
    out: List[EventStudyRow] = []
    for row in rows:
        out.append(
            EventStudyRow(
                underlying=row.underlying,
                label_ts_ms=row.label_ts_ms,
                horizon_ms=row.horizon_ms,
                return_bps=row.return_bps,
                utc_date=utc_date_from_ms(row.label_ts_ms),
                features=row.features,
                regime_metadata=regime_metadata,
            )
        )
    return out


def same_day_groups(studies: Sequence[EventStudyRow]) -> Dict[Tuple[str, str], List[EventStudyRow]]:
    """Group by (underlying, utc_date). Does not rank 'major' moves."""
    groups: Dict[Tuple[str, str], List[EventStudyRow]] = {}
    for row in studies:
        groups.setdefault((row.underlying, row.utc_date), []).append(row)
    for key in groups:
        groups[key].sort(key=lambda r: r.label_ts_ms)
    return groups


def same_day_recurrence_status(group: Sequence[EventStudyRow]) -> str:
    if len(group) < 2:
        return "SAME_DAY_SINGLE_OR_EMPTY"
    return "SAME_DAY_MULTI_OBSERVATION_NO_SIMILARITY_THRESHOLD"


def feature_l2_distance(
    a: Mapping[str, float],
    b: Mapping[str, float],
) -> Optional[float]:
    """Descriptive distance only. Not a match decision."""
    keys = set(a) & set(b)
    if not keys:
        return None
    return sum((float(a[k]) - float(b[k])) ** 2 for k in keys) ** 0.5


PATTERN_STATE_VOCABULARY: Tuple[str, ...] = tuple(s.value for s in PatternState)
PATTERN_STATE_NOTE = "labels only; numeric similarity/OOD cutoffs unresolved"

DRIFT_CONTRACT: Dict[str, str] = {
    "feature_distribution_drift": DRIFT_THRESHOLD,
    "residual_drift": DRIFT_THRESHOLD,
    "regime_mismatch": REGIME_STATUS,
    "ood_state": PatternState.OUT_OF_DISTRIBUTION.value,
    "decision": "NONE until threshold justified",
    "reuse": "Phase11 stats when span READY; no PSI/KS cutoff invented",
}

CALENDAR_NOTE = "UTC day/week/month grouping is metadata; not a guaranteed ML feature"

LIVE_PATTERN_PLAN: Dict[str, Any] = {
    "runtime_states": list(PATTERN_STATE_VOCABULARY),
    "thresholds": DRIFT_THRESHOLD,
    "decision_influence": DECISION_INFLUENCE,
    "pre_move": "event_study_from_rows using RAW_RETURN_BPS magnitude",
    "same_day": "same_day_groups; no major-move definition",
    "day_week_month": CALENDAR_NOTE,
    "layers": [p.value for p in PatternLayer],
    "strategy_layer": "blocked this phase",
}
