"""Phase 11 timing constants — imported from Phase 7, not re-invented."""
from __future__ import annotations

from enum import Enum

from labels.label_manifest import FINALIZE_DELAY_MS, HORIZONS_MS, SETTLE_MS
from features.feature_manifest import GRID_FAST_MS, GRID_OPTIONS_MS

PURGE_MS = int(FINALIZE_DELAY_MS)  # max horizon + settle = 62_000
DEFAULT_EMBARGO_MS = 0
OPTIONAL_EMBARGO_SENSITIVITY_MS = 300_000  # configurable sensitivity only; not empirical
MIN_HISTORY_MS = 14 * 24 * 60 * 60 * 1000
GRID_1S_MS = int(GRID_FAST_MS)
GRID_OPT_MS = int(GRID_OPTIONS_MS)


class JoinStatus(str, Enum):
    JOINED = "JOINED"
    MISSING = "MISSING"
    INVALID = "INVALID"


class ValidationStatus(str, Enum):
    READY = "READY"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    BLOCKED = "BLOCKED"


def path_complete_at(anchor_ts_ms: float, horizon_ms: int, settle_ms: int = SETTLE_MS) -> float:
    if horizon_ms <= 0:
        raise ValueError("horizon_ms must be positive")
    if settle_ms < 0:
        raise ValueError("settle_ms cannot be negative")
    return float(anchor_ts_ms) + float(horizon_ms) + float(settle_ms)


def all_horizons_persist_ready_at(anchor_ts_ms: float) -> float:
    return float(anchor_ts_ms) + float(FINALIZE_DELAY_MS)


def purge_until_ms(anchor_ts_ms: float, purge_ms: int = PURGE_MS) -> float:
    if purge_ms < 0:
        raise ValueError("purge_ms cannot be negative")
    return float(anchor_ts_ms) + float(purge_ms)


def embargo_until_ms(anchor_ts_ms: float, embargo_ms: int = DEFAULT_EMBARGO_MS) -> float:
    if embargo_ms < 0:
        raise ValueError("embargo_ms cannot be negative")
    return float(anchor_ts_ms) + float(embargo_ms)


def one_second_left_edge(anchor_ts_ms: float) -> float:
    """Phase 6 left-edge bucket for a Phase 7 1s right-edge label T."""
    return float(anchor_ts_ms) - float(GRID_1S_MS)


def last_closed_grid_right_edge(anchor_ts_ms: float, grid_ms: int = GRID_1S_MS) -> float:
    """Largest grid right-edge G with G <= T. Grid size is declared, not invented."""
    g = int(grid_ms)
    if g <= 0:
        raise ValueError("grid_ms must be positive")
    return float((int(anchor_ts_ms) // g) * g)
