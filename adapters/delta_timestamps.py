"""Delta timestamp contracts — verified field/channel units only.

No magnitude-based unit guessing (if ts > 1e15 assume µs elif > 1e12 assume ms).
Units come from official Delta docs + research/exchange_docs/DELTA/DELTA_TIMESTAMP_UNIT_MATRIX.md.

Verified production conversion:
  WS compact ticker field `ts` — documented microseconds (HIGH).

Unresolved (do not convert; source_ts_ms stays unavailable):
  WS ob_l1/ob_l2 `ts` / `lts` — meaning named, unit not named
  WS trades `t` / publish `ts` — meaning named, unit not named
  REST ticker `timestamp` — example vs global rule conflict
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass
from typing import Any, Dict, NamedTuple, Optional

logger = logging.getLogger(__name__)

STATUS_VENUE = "VENUE"
STATUS_UNRESOLVED = "UNRESOLVED"
STATUS_MISSING = "MISSING"
STATUS_MALFORMED = "MALFORMED"

KIND_EVENT = "EVENT_TIME"
KIND_PUBLISH = "PUBLISH_TIME"
KIND_LAST_UPDATE = "LAST_UPDATE"
KIND_UNKNOWN = "UNKNOWN"

# Compact public MD has no venue sequence/update id. Book clocks are unresolved.
# Coalesced snapshots (ob_l1 ~100ms, ob_l2 ~500ms) are not event-complete.
# Future BBO transitions may use ingest order only, as an explicit PROXY.
DELTA_MD_ORDERING = "INGEST_ORDERED_PROXY"

# Documented WS ticker `ts` is microseconds. Plausibility band is a *check*
# that the value is an epoch-µs integer, not a unit chooser.
# 1.4e15 ≈ 2014-05; 2.5e15 ≈ 2049-03.
_WS_TICKER_TS_US_MIN = 1.4e15
_WS_TICKER_TS_US_MAX = 2.5e15

_MALFORMED_LOG_INTERVAL_S = 5.0
_last_malformed_log_mono = 0.0

FIELD_WS_TICKER_TS = "ws_ticker_ts"
FIELD_WS_OB_L1_TS = "ws_ob_l1_ts"
FIELD_WS_OB_L1_LTS = "ws_ob_l1_lts"
FIELD_WS_OB_L2_TS = "ws_ob_l2_ts"
FIELD_WS_OB_L2_LTS = "ws_ob_l2_lts"
FIELD_WS_OB_LTS = "ws_ob_lts"
FIELD_WS_TRADES_T = "ws_trades_t"
FIELD_WS_TRADES_PUBLISH_TS = "ws_trades_publish_ts"
FIELD_REST_TICKER_TIMESTAMP = "rest_ticker_timestamp"

# Per-field TTLs are UNCALIBRATED: channel publish cadence ≠ field expiry.
# Do not invent STALE from these Nones.
FIELD_TTL_MS: Dict[str, Optional[float]] = {
    "bid": None,
    "ask": None,
    "last": None,
    "mark_price": None,
    "index_price": None,
    "funding_rate": None,
    "open_interest": None,
}


@dataclass(frozen=True)
class TimestampFieldContract:
    channel: str
    field: str
    unit: Optional[str]
    semantic_kind: str
    verification: str  # VERIFIED | UNRESOLVED
    evidence: str
    converter_field: str


CONTRACTS: Dict[str, TimestampFieldContract] = {
    FIELD_WS_TICKER_TS: TimestampFieldContract(
        channel="ws.ticker",
        field="ts",
        unit="microseconds",
        semantic_kind=KIND_PUBLISH,
        verification="VERIFIED",
        evidence="Official compact ticker sample comment: timestamp of the data (in microseconds).",
        converter_field=FIELD_WS_TICKER_TS,
    ),
    FIELD_WS_OB_L1_TS: TimestampFieldContract(
        channel="ws.ob_l1",
        field="ts",
        unit=None,
        semantic_kind=KIND_PUBLISH,
        verification="UNRESOLVED",
        evidence="Official sample has ts with no unit caption (unlike ticker). Global µs rule conflicts with other fields.",
        converter_field=FIELD_WS_OB_L1_TS,
    ),
    FIELD_WS_OB_L1_LTS: TimestampFieldContract(
        channel="ws.ob_l1",
        field="lts",
        unit=None,
        semantic_kind=KIND_LAST_UPDATE,
        verification="UNRESOLVED",
        evidence="ob_l2 names lts as last orderbook updated timestamp; ob_l1 sample has lts with no unit.",
        converter_field=FIELD_WS_OB_L1_LTS,
    ),
    FIELD_WS_OB_L2_TS: TimestampFieldContract(
        channel="ws.ob_l2",
        field="ts",
        unit=None,
        semantic_kind=KIND_PUBLISH,
        verification="UNRESOLVED",
        evidence="Official comment: publish timestamp — unit not named.",
        converter_field=FIELD_WS_OB_L2_TS,
    ),
    FIELD_WS_OB_L2_LTS: TimestampFieldContract(
        channel="ws.ob_l2",
        field="lts",
        unit=None,
        semantic_kind=KIND_LAST_UPDATE,
        verification="UNRESOLVED",
        evidence="Official comment: last orderbook updated timestamp — unit not named.",
        converter_field=FIELD_WS_OB_L2_LTS,
    ),
    FIELD_WS_TRADES_T: TimestampFieldContract(
        channel="ws.trades",
        field="t",
        unit=None,
        semantic_kind=KIND_EVENT,
        verification="UNRESOLVED",
        evidence="Official comment: time of the trade — unit not named. Must not conflate with publish ts.",
        converter_field=FIELD_WS_TRADES_T,
    ),
    FIELD_WS_TRADES_PUBLISH_TS: TimestampFieldContract(
        channel="ws.trades",
        field="ts",
        unit=None,
        semantic_kind=KIND_PUBLISH,
        verification="UNRESOLVED",
        evidence="Official comment: publish from server timestamps — distinct from t.",
        converter_field=FIELD_WS_TRADES_PUBLISH_TS,
    ),
    FIELD_REST_TICKER_TIMESTAMP: TimestampFieldContract(
        channel="rest.tickers",
        field="timestamp",
        unit=None,
        semantic_kind=KIND_UNKNOWN,
        verification="UNRESOLVED",
        evidence="Example 1609459200 looks like seconds; global rule says microseconds.",
        converter_field=FIELD_REST_TICKER_TIMESTAMP,
    ),
}


class TimestampResult(NamedTuple):
    status: str
    source_ts_ms: Optional[float]
    raw: Optional[float]
    field: str
    semantic_kind: str = KIND_UNKNOWN


def parse_optional_number(val: Any) -> Optional[float]:
    """Parse a numeric field. Does not use truthiness (`a or b`)."""
    if val is None or val == "":
        return None
    try:
        x = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def _log_malformed(field: str, raw: Any) -> None:
    global _last_malformed_log_mono
    now = time.monotonic()
    if now - _last_malformed_log_mono < _MALFORMED_LOG_INTERVAL_S:
        logger.debug("Delta malformed timestamp field=%s raw=%r", field, raw)
        return
    _last_malformed_log_mono = now
    logger.warning("Delta malformed timestamp field=%s raw=%r", field, raw)


def _convert_documented_us(raw: Any, field: str, kind: str) -> TimestampResult:
    if raw is None or raw == "":
        return TimestampResult(STATUS_MISSING, None, None, field, kind)
    parsed = parse_optional_number(raw)
    if parsed is None:
        _log_malformed(field, raw)
        return TimestampResult(STATUS_MALFORMED, None, None, field, kind)
    if _WS_TICKER_TS_US_MIN <= parsed <= _WS_TICKER_TS_US_MAX:
        return TimestampResult(STATUS_VENUE, parsed / 1000.0, parsed, field, kind)
    return TimestampResult(STATUS_UNRESOLVED, None, parsed, field, kind)


def convert_ws_ticker_ts_us_to_ms(raw: Any) -> TimestampResult:
    """WS ticker `ts` only: documented microseconds → ms.

    Out-of-band values are UNRESOLVED (not reinterpreted as ms/seconds).
    """
    c = CONTRACTS[FIELD_WS_TICKER_TS]
    return _convert_documented_us(raw, c.converter_field, c.semantic_kind)


def apply_timestamp_contract(converter_field: str, raw: Any) -> TimestampResult:
    """Deterministic conversion from the field contract. Never guesses units."""
    c = CONTRACTS.get(converter_field)
    if c is None:
        return unresolved_field(converter_field, raw)
    if c.verification != "VERIFIED" or c.unit is None:
        res = unresolved_field(c.converter_field, raw)
        return TimestampResult(res.status, res.source_ts_ms, res.raw, res.field, c.semantic_kind)
    if c.unit == "microseconds":
        return _convert_documented_us(raw, c.converter_field, c.semantic_kind)
    return unresolved_field(c.converter_field, raw)


def unresolved_field(field: str, raw: Any) -> TimestampResult:
    """Named field whose unit is not proven. Never guess."""
    kind = KIND_UNKNOWN
    c = CONTRACTS.get(field)
    if c is not None:
        kind = c.semantic_kind
    if raw is None or raw == "":
        return TimestampResult(STATUS_MISSING, None, None, field, kind)
    parsed = parse_optional_number(raw)
    if parsed is None:
        _log_malformed(field, raw)
        return TimestampResult(STATUS_MALFORMED, None, None, field, kind)
    return TimestampResult(STATUS_UNRESOLVED, None, parsed, field, kind)


def venue_lag_ms(source_ts_ms: Optional[float], ingest_ts_ms: float) -> Optional[float]:
    """Fail-closed: unknown source time is None, never 0.0 (unknown ≠ fresh).

    Negative lag (source after ingest) is preserved. No TTL / future clamp.
    """
    if source_ts_ms is None:
        return None
    return float(ingest_ts_ms) - float(source_ts_ms)


def first_defined(*vals: Any) -> Any:
    """Return the first value that is present (None/'' skipped). Zero is valid."""
    for v in vals:
        if v is None or v == "":
            continue
        return v
    return None


def field_age_ms(field_ingest_ts_ms: Optional[float], now_ms: float) -> Optional[float]:
    if field_ingest_ts_ms is None:
        return None
    return float(now_ms) - float(field_ingest_ts_ms)


def evaluate_field_freshness(
    provenance: str,
    field_ingest_ts_ms: Optional[float],
    now_ms: float,
    ttl_ms: Optional[float],
) -> str:
    """STALE only when a TTL is calibrated. Uncalibrated TTL never invents STALE."""
    if provenance == "MISSING":
        return "MISSING"
    if ttl_ms is None:
        return provenance
    age = field_age_ms(field_ingest_ts_ms, now_ms)
    if age is not None and age > ttl_ms:
        return "STALE"
    return provenance


def venue_sequence_id(_payload: Any) -> Optional[int]:
    """Public compact ob_l1/ob_l2/trades samples have no sequence/update id."""
    return None
