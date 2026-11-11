from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping, Optional


class ReconstructionClass(str, Enum):
    EXACT = "EXACT"
    DERIVED = "DERIVED"
    PROXY = "PROXY"
    BLOCKED = "BLOCKED"


class JoinStatus(str, Enum):
    JOINED = "JOINED"
    MISSING = "MISSING"
    INVALID = "INVALID"


class ValidationStatus(str, Enum):
    READY = "READY"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    BLOCKED = "BLOCKED"


class EventRiskState(str, Enum):
    """Reference states. V3.2 EventRiskGate uses CLEAR / BLOCK / UNKNOWN."""

    LOW = "LOW"
    HIGH = "HIGH"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"


class FundingUnit(str, Enum):
    MILLISECONDS = "ms"
    SECONDS = "s"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class FeatureSnapshot:
    bucket_ts_ms: int
    grid_ms: int
    values: Mapping[str, float]
    status: str = "OK"
    src_lag_ms: Optional[int] = None


@dataclass(frozen=True)
class LabelRow:
    label_ts_ms: int
    horizon_ms: int
    return_bps: Optional[float]
    high_bps: Optional[float] = None
    low_bps: Optional[float] = None
    status: str = "OK"


@dataclass(frozen=True)
class FundingRecord:
    event_ts_ms: int
    rate: float
    next_funding_raw: int | float | None
    next_funding_unit: FundingUnit


@dataclass(frozen=True)
class JoinResult:
    status: JoinStatus
    feature: Optional[FeatureSnapshot]
    expected_bucket_ts_ms: Optional[int]
    reason: Optional[str] = None


@dataclass(frozen=True)
class ValidationSample:
    anchor_ts_ms: int
    horizon_ms: int
    feature: FeatureSnapshot
    label: LabelRow
    signal: float


@dataclass(frozen=True)
class CurvePoint:
    anchor_ts_ms: int
    horizon_ms: int
    edge: float
    cumulative_edge: float


@dataclass(frozen=True)
class HistoryDecision:
    status: ValidationStatus
    valid_observations: int
    first_ts_ms: Optional[int]
    last_ts_ms: Optional[int]
    span_ms: int
    required_span_ms: int
    reason: str


@dataclass(frozen=True)
class EventRiskResult:
    state: EventRiskState
    asof_ts_ms: int
    funding: Optional[FundingRecord]
    reason: str
