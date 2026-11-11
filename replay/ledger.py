"""Phase 4 — canonical decision ledger with 43 mandatory columns.

The ledger is the auditable record of every replay decision.  It is built from
explicit rows, validated before it can be written, and hashed in a canonical
row order so two independent replay runs can be compared byte-for-byte.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

import polars as pl

from replay.reasons import NO_TRADE, REASON_PRECEDENCE, TRADE, TRADE_CONFIRMED

LEDGER_COLUMNS: Tuple[str, ...] = (
    "decision_id",
    "timestamp_utc",
    "symbol",
    "deribit_reference_state",
    "binance_perp_reference_state",
    "delta_trigger_state",
    "confirmation_state",
    "last_price",
    "best_bid",
    "best_ask",
    "spread_bps",
    "cvd",
    "cvd_age_ms",
    "ofi",
    "ofi_age_ms",
    "oi",
    "oi_age_ms",
    "funding",
    "funding_age_ms",
    "liquidity_state",
    "regime_state",
    "option_state_id",
    "gex",
    "vanna",
    "charm",
    "gamma_flip",
    "institutional_score",
    "location_state",
    "freshness_gate",
    "feature_validity_gate",
    "risk_gate",
    "execution_gate",
    "kill_switch_state",
    "final_decision",
    "primary_reason",
    "secondary_reasons",
    "distance_to_trigger_json",
    "sim_entry",
    "sim_exit",
    "sim_fee",
    "sim_slippage",
    "sim_latency",
    "sim_fill_status",
)

LEDGER_FRAME_COLUMNS: Tuple[str, ...] = LEDGER_COLUMNS + ("replay_source",)

FEATURE_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("cvd", "cvd_age_ms"),
    ("ofi", "ofi_age_ms"),
    ("oi", "oi_age_ms"),
    ("funding", "funding_age_ms"),
)

NEAR_MISS_KEYS: Tuple[str, ...] = (
    "score_shortfall",
    "trigger_distance_bps",
    "nearest_trigger",
    "blocking_gates",
    "components_at_threshold",
)

GATE_VALUES = ("PASS", "FAIL")
KILL_SWITCH_VALUES = ("ARMED", "TRIGGERED")
DECISION_VALUES = (TRADE, NO_TRADE)
SIM_STATUSES = ("FILLED", "PARTIAL", "REJECTED", "CANCELED", "NOT_SIMULATED")
CONFIRMATION_VALUES = ("CONFIRMED", "NOT_CONFIRMED")

_LEDGER_SCHEMA: Dict[str, pl.DataType] = {
    "decision_id": pl.Utf8,
    "timestamp_utc": pl.Utf8,
    "symbol": pl.Utf8,
    "deribit_reference_state": pl.Utf8,
    "binance_perp_reference_state": pl.Utf8,
    "delta_trigger_state": pl.Utf8,
    "confirmation_state": pl.Utf8,
    "last_price": pl.Float64,
    "best_bid": pl.Float64,
    "best_ask": pl.Float64,
    "spread_bps": pl.Float64,
    "cvd": pl.Float64,
    "cvd_age_ms": pl.Int64,
    "ofi": pl.Float64,
    "ofi_age_ms": pl.Int64,
    "oi": pl.Float64,
    "oi_age_ms": pl.Int64,
    "funding": pl.Float64,
    "funding_age_ms": pl.Int64,
    "liquidity_state": pl.Utf8,
    "regime_state": pl.Utf8,
    "option_state_id": pl.Utf8,
    "gex": pl.Float64,
    "vanna": pl.Float64,
    "charm": pl.Float64,
    "gamma_flip": pl.Float64,
    "institutional_score": pl.Float64,
    "location_state": pl.Utf8,
    "freshness_gate": pl.Utf8,
    "feature_validity_gate": pl.Utf8,
    "risk_gate": pl.Utf8,
    "execution_gate": pl.Utf8,
    "kill_switch_state": pl.Utf8,
    "final_decision": pl.Utf8,
    "primary_reason": pl.Utf8,
    "secondary_reasons": pl.List(pl.Utf8),
    "distance_to_trigger_json": pl.Utf8,
    "sim_entry": pl.Float64,
    "sim_exit": pl.Float64,
    "sim_fee": pl.Float64,
    "sim_slippage": pl.Float64,
    "sim_latency": pl.Float64,
    "sim_fill_status": pl.Utf8,
    "replay_source": pl.Utf8,
}


class LedgerError(ValueError):
    """Raised when a decision ledger violates its contract."""


def iso_utc(timestamp_ms: int) -> str:
    stamp = datetime.fromtimestamp(int(timestamp_ms) / 1000.0, tz=timezone.utc)
    return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def make_decision_id(symbol: str, timestamp_ms: int, replay_source: str) -> str:
    return f"{symbol}:{int(timestamp_ms)}:{replay_source}"


def default_near_miss(
    *,
    score_shortfall: float = 10.0,
    trigger_distance_bps: float = 0.0,
    nearest_trigger: str = "DELTA_LOCAL_TRIGGER_CONFIRMED",
    blocking_gates: Sequence[str] = ("execution_gate",),
    components_at_threshold: Mapping[str, float] | None = None,
) -> str:
    payload = {
        "score_shortfall": float(score_shortfall),
        "trigger_distance_bps": float(trigger_distance_bps),
        "nearest_trigger": nearest_trigger,
        "blocking_gates": list(blocking_gates),
        "components_at_threshold": dict(components_at_threshold or {"options_flow": 50.0}),
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def make_ledger_row(**overrides: Any) -> Dict[str, Any]:
    timestamp = int(overrides.get("timestamp_ms", 1_700_000_000_000))
    source = str(overrides.get("replay_source", "PHASE2_REPLAY"))
    row: Dict[str, Any] = {
        "decision_id": make_decision_id("BTCUSD", timestamp, source),
        "timestamp_utc": iso_utc(timestamp),
        "symbol": "BTCUSD",
        "deribit_reference_state": "OPTIONS_REFERENCE:VALID",
        "binance_perp_reference_state": "GLOBAL_PERP_REFERENCE:VALID;reference_only=True;proxy_only=False",
        "delta_trigger_state": "EXECUTION_TRIGGER:DELTA_LOCAL_TRIGGER_CONFIRMED;reference_only=False",
        "confirmation_state": "NOT_CONFIRMED",
        "last_price": 100.0,
        "best_bid": 99.95,
        "best_ask": 100.05,
        "spread_bps": 10.0,
        "cvd": 1.0,
        "cvd_age_ms": 10,
        "ofi": 0.5,
        "ofi_age_ms": 10,
        "oi": 1000.0,
        "oi_age_ms": 10,
        "funding": 0.0001,
        "funding_age_ms": 10,
        "liquidity_state": "DEPTH_OK",
        "regime_state": "RANGE",
        "option_state_id": "OPT-DEFAULT",
        "gex": 0.0,
        "vanna": None,
        "charm": None,
        "gamma_flip": 100.0,
        "institutional_score": 70.0,
        "location_state": "AWAY_FROM_TRIGGER",
        "freshness_gate": "PASS",
        "feature_validity_gate": "PASS",
        "risk_gate": "PASS",
        "execution_gate": "FAIL",
        "kill_switch_state": "ARMED",
        "final_decision": NO_TRADE,
        "primary_reason": "SCORE_BELOW_ENTRY",
        "secondary_reasons": [],
        "distance_to_trigger_json": default_near_miss(),
        "sim_entry": None,
        "sim_exit": None,
        "sim_fee": None,
        "sim_slippage": None,
        "sim_latency": None,
        "sim_fill_status": "NOT_SIMULATED",
        "replay_source": source,
    }
    ignored = {"timestamp_ms"}
    for key, value in overrides.items():
        if key in ignored:
            continue
        if key not in row:
            raise LedgerError(f"unknown ledger field {key!r}")
        row[key] = value
    return row


def empty_ledger() -> pl.DataFrame:
    return pl.DataFrame(schema=_LEDGER_SCHEMA).select(list(LEDGER_FRAME_COLUMNS))


def ledger_frame(rows: Iterable[Mapping[str, Any]], *, validate: bool = True) -> pl.DataFrame:
    materialized: List[Dict[str, Any]] = []
    expected = set(LEDGER_FRAME_COLUMNS)
    for index, row in enumerate(rows):
        keys = set(row)
        missing = expected - keys
        extra = keys - expected
        if missing:
            raise LedgerError(f"row {index}: missing ledger columns {sorted(missing)}")
        if extra:
            raise LedgerError(f"row {index}: unexpected ledger columns {sorted(extra)}")
        materialized.append({column: row[column] for column in LEDGER_FRAME_COLUMNS})
    if not materialized:
        frame = empty_ledger()
        return validate_ledger(frame) if validate else frame
    try:
        frame = pl.DataFrame(materialized, schema=_LEDGER_SCHEMA).select(list(LEDGER_FRAME_COLUMNS))
    except Exception as exc:  # polars type error
        raise LedgerError(str(exc)) from exc
    return validate_ledger(frame) if validate else frame


def _fail(message: str) -> None:
    raise LedgerError(message)


def validate_ledger(frame: pl.DataFrame) -> pl.DataFrame:
    """Strict schema + semantic validation; returns the frame or raises."""
    columns = tuple(frame.columns)
    if columns != LEDGER_FRAME_COLUMNS:
        missing = [c for c in LEDGER_FRAME_COLUMNS if c not in columns]
        extra = [c for c in columns if c not in LEDGER_FRAME_COLUMNS]
        _fail(f"ledger columns mismatch (missing={missing}, extra={extra})")
    for row in frame.iter_rows(named=True):
        decision_id = row["decision_id"]
        if not decision_id:
            _fail("decision_id must be non-empty")
        for gate in ("freshness_gate", "feature_validity_gate", "risk_gate", "execution_gate"):
            if row[gate] not in GATE_VALUES:
                _fail(f"{decision_id}: invalid {gate}={row[gate]!r}")
        if row["kill_switch_state"] not in KILL_SWITCH_VALUES:
            _fail(f"{decision_id}: invalid kill_switch_state={row['kill_switch_state']!r}")
        decision = row["final_decision"]
        if decision not in DECISION_VALUES:
            _fail(f"{decision_id}: invalid final_decision={decision!r}")
        primary = row["primary_reason"] or ""
        secondary = list(row["secondary_reasons"] or [])
        if decision == NO_TRADE:
            if not primary:
                _fail(f"{decision_id}: NO_TRADE requires exactly one primary_reason")
            if row["sim_fill_status"] != "NOT_SIMULATED":
                _fail(f"{decision_id}: NO_TRADE must not be simulated")
        elif decision == TRADE:
            if primary != TRADE_CONFIRMED:
                _fail(f"{decision_id}: TRADE primary_reason must be {TRADE_CONFIRMED}")
            if row["sim_fill_status"] in (None, "NOT_SIMULATED"):
                _fail(f"{decision_id}: TRADE requires a simulated fill status")
        if primary and primary in secondary:
            _fail(f"{decision_id}: primary_reason repeated in secondary_reasons")
        if row["sim_fill_status"] not in SIM_STATUSES:
            _fail(f"{decision_id}: invalid sim_fill_status={row['sim_fill_status']!r}")
        if row["confirmation_state"] not in CONFIRMATION_VALUES:
            _fail(
                f"{decision_id}: invalid confirmation_state={row['confirmation_state']!r}"
            )
        if primary and primary.split(":", 1)[0] not in REASON_PRECEDENCE:
            _fail(f"{decision_id}: unknown primary_reason={primary!r}")
        if decision == TRADE and row["execution_gate"] != "PASS":
            _fail(f"{decision_id}: TRADE requires execution_gate=PASS")
        for value_key, age_key in FEATURE_PAIRS:
            value = row[value_key]
            age = row[age_key]
            if (value is None) != (age is None):
                _fail(f"{decision_id}: {value_key} and {age_key} must be null together")
            if age is not None and int(age) < 0:
                _fail(f"{decision_id}: {age_key} must be >= 0")
        payload_text = row["distance_to_trigger_json"] or ""
        try:
            payload = json.loads(payload_text)
        except (TypeError, ValueError) as exc:
            _fail(f"{decision_id}: distance_to_trigger_json is not valid JSON: {exc}")
        if not isinstance(payload, dict):
            _fail(f"{decision_id}: distance_to_trigger_json must be an object")
        missing_keys = [key for key in NEAR_MISS_KEYS if key not in payload]
        if missing_keys:
            _fail(f"{decision_id}: near-miss matrix missing {missing_keys}")
    if frame["decision_id"].n_unique() != frame.height:
        _fail("decision_id must be unique")
    return frame


def ledger_hash(frame: pl.DataFrame) -> str:
    """Canonical hash: fixed column order, rows sorted by decision_id."""
    canonical = (
        frame.select(list(LEDGER_FRAME_COLUMNS))
        .sort("decision_id")
        .write_ndjson()
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
