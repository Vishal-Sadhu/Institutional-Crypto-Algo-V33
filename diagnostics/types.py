"""Shared V3.3 diagnostic types. No scoring or execution imports."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, Optional


class SourceStatus(str, Enum):
    REAL = "REAL"
    PARTIAL = "PARTIAL"
    STALE = "STALE"
    MISSING = "MISSING"


def now_ms(clock: Optional[Callable[[], float]] = None) -> float:
    if clock is not None:
        return float(clock())
    return time.time() * 1000.0


def iso_from_ms(ts_ms: float) -> str:
    import datetime
    if ts_ms <= 0:
        return ""
    return datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).isoformat()


def iso_to_ms(ts: str) -> Optional[float]:
    """Parse ISO-8601 (with offset or Z) to epoch ms. None if empty/unparseable."""
    import datetime
    raw = (ts or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return float(dt.timestamp() * 1000.0)


def env_flag(name: str, default: bool = True) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# Diagnostic freshness (independent of V3.2 kill-switch TTLs).
TAPE_1S_STALE_MS = 1_500.0
TAPE_5S_STALE_MS = 5_500.0
L2_STALE_MS = 1_000.0
L1_STALE_MS = 500.0
EWMA_TAU_S = 30.0
DEFAULT_LARGE_PRINT_USD = 50_000.0
EXCURSION_PCT = 0.30
LEAD_MATCH_MS = 2_000.0
SNAPSHOT_INTERVAL_S = 0.20
BTC_TAPE_SYMBOLS = frozenset({"BTCUSD", "BTCUSDT", "BTC-PERPETUAL"})


@dataclass
class Freshness:
    last_update_ms: float = 0.0
    ttl_ms: float = 1_000.0
    status: SourceStatus = SourceStatus.MISSING

    def age_ms(self, ts_ms: float) -> float:
        if self.last_update_ms <= 0:
            return float("inf")
        return max(0.0, ts_ms - self.last_update_ms)

    def resolve(self, ts_ms: float) -> SourceStatus:
        if self.last_update_ms <= 0:
            self.status = SourceStatus.MISSING
            return self.status
        if self.age_ms(ts_ms) > self.ttl_ms:
            self.status = SourceStatus.STALE
            return self.status
        self.status = SourceStatus.REAL
        return self.status


def fail_closed(status: SourceStatus, value: Any, stale_default: Any = 0.0) -> Any:
    """Never invent evidence: only REAL passes through. PARTIAL/STALE/MISSING use the default."""
    if status is SourceStatus.REAL:
        return value
    return stale_default


def combine_l1_status(st_d: SourceStatus, st_r: SourceStatus) -> SourceStatus:
    """Per-leg L1: both REAL → REAL; one REAL → PARTIAL; both STALE → STALE; both MISSING → MISSING."""
    if st_d is SourceStatus.REAL and st_r is SourceStatus.REAL:
        return SourceStatus.REAL
    if st_d is SourceStatus.REAL or st_r is SourceStatus.REAL:
        return SourceStatus.PARTIAL
    if st_d is SourceStatus.MISSING and st_r is SourceStatus.MISSING:
        return SourceStatus.MISSING
    return SourceStatus.STALE


def snapshot_base(ts_ms: float) -> Dict[str, Any]:
    return {
        "timestamp": iso_from_ms(ts_ms),
        "ts_ms": round(ts_ms, 3),
        "diagnostic_only": True,
        "places_orders": False,
    }
