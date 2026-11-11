"""Canonical Phase 2 event schema.

All acquired rows are normalized into this contract before they can enter a
derived dataset. Nullable fields stay null: absence is never converted to zero.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
from typing import Any, Dict, Iterable, List, Optional

import pyarrow as pa

SCHEMA_VERSION = "2.0.0"

# Roadmap Phase 2 canonical fields plus provenance/unit fields required to make
# the roadmap fields auditable. Order is stable and is the Parquet column order.
FIELD_TYPES: Dict[str, str] = {
    "source_venue": "string",
    "source_dataset": "string",
    "symbol": "string",
    "instrument_id": "string",
    "instrument_type": "string",
    "event_type": "string",
    "event_timestamp_utc": "int64",
    "receive_timestamp_utc": "int64",
    "local_timestamp_utc": "int64",
    "ingest_timestamp_utc": "int64",
    "publication_timestamp_utc": "int64",
    "sequence_id": "string",
    "trade_id": "string",
    "side": "string",
    "price": "float64",
    "size": "float64",
    "contract_multiplier": "float64",
    "bid_price": "float64",
    "ask_price": "float64",
    "bid_size": "float64",
    "ask_size": "float64",
    "mark_price": "float64",
    "index_price": "float64",
    "spot_price": "float64",
    "open_interest": "float64",
    "open_interest_value": "float64",
    "funding_rate": "float64",
    "funding_rate_1h": "float64",
    "expiry": "int64",
    "strike": "float64",
    "option_type": "string",
    "implied_volatility": "float64",
    "greeks_source": "string",
    "delta": "float64",
    "gamma": "float64",
    "theta": "float64",
    "vega": "float64",
    "open_price": "float64",
    "high_price": "float64",
    "low_price": "float64",
    "close_price": "float64",
    "volume": "float64",
    "notional_usd": "float64",
    "is_snapshot": "bool",
    "source_file": "string",
    "source_row_id": "string",
    "source_endpoint": "string",
    "source_payload_sha256": "string",
    "proxy_only": "bool",
    "live_signal_allowed": "bool",
    "target_venue": "string",
    "target_instrument": "string",
    "mapping_reason": "string",
    "mapping_quality": "string",
    "time_alignment_method": "string",
    "unit_conversion_method": "string",
    "data_quality_flags": "list<string>",
    "data_status": "string",
    "event_time_precision": "string",
    "raw_event_time": "string",
    "underlying": "string",
    "quote_currency": "string",
    "settlement_currency": "string",
    "contract_type_raw": "string",
    "vendor_fields_json": "string",
    "schema_version": "string",
    # P2-17: persisted clock-alignment evidence and the funding settlement grid.
    # Appended so the existing column order stays stable.
    "settlement_timestamp_utc": "int64",
    "event_timestamp_aligned_utc": "int64",
    "receive_timestamp_aligned_utc": "int64",
    "event_guard_timestamp_utc": "int64",
}

CANONICAL_FIELDS: tuple[str, ...] = tuple(FIELD_TYPES)

_ARROW_TYPES = {
    "string": pa.string(),
    "int64": pa.int64(),
    "float64": pa.float64(),
    "bool": pa.bool_(),
    "list<string>": pa.list_(pa.string()),
}

ARROW_SCHEMA = pa.schema(
    [pa.field(name, _ARROW_TYPES[typ]) for name, typ in FIELD_TYPES.items()]
)

INT_FIELDS = {n for n, t in FIELD_TYPES.items() if t == "int64"}
FLOAT_FIELDS = {n for n, t in FIELD_TYPES.items() if t == "float64"}
BOOL_FIELDS = {n for n, t in FIELD_TYPES.items() if t == "bool"}
LIST_FIELDS = {n for n, t in FIELD_TYPES.items() if t == "list<string>"}

REQUIRED_FIELDS = (
    "source_venue",
    "source_dataset",
    "symbol",
    "instrument_type",
    "event_type",
    "receive_timestamp_utc",
    "local_timestamp_utc",
    "is_snapshot",
    "proxy_only",
    "live_signal_allowed",
    "schema_version",
)

INSTRUMENT_TYPES = frozenset({"spot", "perpetual", "future", "option", "index", "unknown"})
EVENT_TYPES = frozenset(
    {
        "ticker",
        "trade",
        "orderbook_snapshot",
        "orderbook_delta",
        "liquidation",
        "funding",
        "open_interest",
        "option_quote",
        "option_instrument",
        "candle",
        "instrument",
    }
)
DATA_STATUSES = frozenset({"REAL", "PARTIAL", "STALE", "MISSING", "INVALID"})

PROXY_VENUES = frozenset({"binance", "okx", "bybit"})
PROXY_REQUIRED_FIELDS = (
    "target_venue",
    "target_instrument",
    "mapping_reason",
    "mapping_quality",
    "time_alignment_method",
    "unit_conversion_method",
)


def empty_row() -> Dict[str, Any]:
    row: Dict[str, Any] = {name: None for name in CANONICAL_FIELDS}
    row["data_quality_flags"] = []
    row["is_snapshot"] = False
    row["proxy_only"] = False
    row["live_signal_allowed"] = True
    row["schema_version"] = SCHEMA_VERSION
    return row


def _finite_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return out


def _int_ms(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        parsed = iso_to_ms(value)
        if parsed is not None:
            return parsed
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def iso_to_ms(value: Any) -> Optional[int]:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = _dt.datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_dt.timezone.utc)
    return int(dt.timestamp() * 1000)


def timestamp_to_ms(value: Any, unit: str) -> Optional[int]:
    """Convert an explicit venue timestamp unit to UTC epoch milliseconds."""
    if value is None or value == "":
        return None
    if unit == "iso":
        return iso_to_ms(value)
    try:
        raw = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(raw) or raw <= 0:
        return None
    multipliers = {"ns": 1e-6, "us": 1e-3, "ms": 1.0, "s": 1_000.0}
    if unit not in multipliers:
        raise ValueError(f"unsupported timestamp unit: {unit}")
    return int(raw * multipliers[unit])


def utc_now_ms() -> int:
    return int(_dt.datetime.now(tz=_dt.timezone.utc).timestamp() * 1000)


def iso_utc(ms: Optional[int]) -> Optional[str]:
    if ms is None:
        return None
    return _dt.datetime.fromtimestamp(ms / 1000.0, tz=_dt.timezone.utc).isoformat()


def coerce_row(row: Dict[str, Any], *, vendor_fields: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Map a source row onto the canonical contract without inventing values."""
    out = empty_row()
    extra: Dict[str, Any] = dict(vendor_fields or {})
    for key, value in row.items():
        if key in FIELD_TYPES:
            out[key] = value
        else:
            extra[key] = value

    for name in INT_FIELDS:
        out[name] = _int_ms(out[name])
    for name in FLOAT_FIELDS:
        out[name] = _finite_float(out[name])
    for name in BOOL_FIELDS:
        raw = out[name]
        out[name] = bool(raw) if raw is not None else False
    for name in LIST_FIELDS:
        raw = out[name]
        out[name] = [str(x) for x in raw] if isinstance(raw, (list, tuple)) else []
    for name in ("source_venue", "source_dataset", "symbol", "instrument_type", "event_type",
                 "event_time_precision", "data_status", "schema_version"):
        if out[name] is not None:
            out[name] = str(out[name])

    if out["is_snapshot"] is None:
        out["is_snapshot"] = False
    if out["proxy_only"] is None:
        out["proxy_only"] = False
    if out["live_signal_allowed"] is None:
        out["live_signal_allowed"] = True
    if not out["schema_version"]:
        out["schema_version"] = SCHEMA_VERSION
    if out["data_status"] is None:
        out["data_status"] = ""

    if extra:
        merged: Dict[str, Any] = {}
        if out.get("vendor_fields_json"):
            try:
                merged = json.loads(out["vendor_fields_json"])
            except (TypeError, ValueError):
                merged = {}
        merged.update(extra)
        out["vendor_fields_json"] = json.dumps(merged, sort_keys=True, default=str)
    return out


def rows_to_table(rows: Iterable[Dict[str, Any]]) -> pa.Table:
    normalized = [coerce_row(dict(r)) for r in rows]
    return pa.Table.from_pylist(normalized, schema=ARROW_SCHEMA)


def null_counts(table: pa.Table) -> Dict[str, int]:
    return {name: int(table.column(name).null_count) for name in table.column_names}
