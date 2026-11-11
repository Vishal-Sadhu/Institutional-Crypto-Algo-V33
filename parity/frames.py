"""Phase 5 — the canonical per-decision parity frame.

Both pipelines normalise into this frame before anything is compared. The frame
carries every field the seven parity levels inspect plus three per-row hashes
so a level can be compared either field-by-field or as one digest.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import polars as pl

from parity.hashes import hash_record
from parity.taxonomy import DiffClass

PIPELINE_REPLAY = "REPLAY_ENGINE"
PIPELINE_PAPER = "PAPER_LIVE_ADAPTER"

LEVEL_NAMES: Mapping[int, str] = {
    1: "Raw event parity",
    2: "Market-state parity",
    3: "Feature parity",
    4: "Score parity",
    5: "Gate parity",
    6: "Decision parity",
    7: "Simulated execution parity",
}

LEVEL_FIELDS: Mapping[int, Tuple[str, ...]] = {
    1: ("event_stream_hash", "n_events_known", "last_receive_ts"),
    2: (
        "market_state_hash",
        "last_price",
        "best_bid",
        "best_ask",
        "spread_bps",
        "liquidity_state",
        "regime_state",
        "option_state_id",
    ),
    3: (
        "feature_hash",
        "cvd",
        "cvd_age_ms",
        "ofi",
        "ofi_age_ms",
        "oi",
        "oi_age_ms",
        "funding",
        "funding_age_ms",
    ),
    4: (
        "score_hash",
        "institutional_score",
        "raw_score",
        "correlation_adjusted_score",
        "component_json",
    ),
    5: (
        "freshness_gate",
        "feature_validity_gate",
        "risk_gate",
        "execution_gate",
        "kill_switch_state",
    ),
    6: ("final_decision", "primary_reason", "secondary_reasons", "confirmation_state"),
    7: (
        "sim_entry",
        "sim_exit",
        "sim_fee",
        "sim_slippage",
        "sim_latency",
        "sim_fill_status",
    ),
}

MARKET_STATE_FIELDS: Tuple[str, ...] = (
    "last_price",
    "best_bid",
    "best_ask",
    "spread_bps",
    "liquidity_state",
    "regime_state",
    "option_state_id",
)
FEATURE_FIELDS: Tuple[str, ...] = (
    "cvd",
    "cvd_age_ms",
    "ofi",
    "ofi_age_ms",
    "oi",
    "oi_age_ms",
    "funding",
    "funding_age_ms",
)
SCORE_FIELDS: Tuple[str, ...] = (
    "institutional_score",
    "raw_score",
    "correlation_adjusted_score",
    "component_json",
)

PARITY_COLUMNS: Tuple[str, ...] = (
    "decision_id",
    "timestamp_ms",
    "symbol",
    # level 1
    "event_stream_hash",
    "n_events_known",
    "last_receive_ts",
    # level 2
    "market_state_hash",
    "last_price",
    "best_bid",
    "best_ask",
    "spread_bps",
    "liquidity_state",
    "regime_state",
    "option_state_id",
    # level 3
    "feature_hash",
    "cvd",
    "cvd_age_ms",
    "ofi",
    "ofi_age_ms",
    "oi",
    "oi_age_ms",
    "funding",
    "funding_age_ms",
    # level 4
    "score_hash",
    "institutional_score",
    "raw_score",
    "correlation_adjusted_score",
    "component_json",
    # level 5
    "freshness_gate",
    "feature_validity_gate",
    "risk_gate",
    "execution_gate",
    "kill_switch_state",
    # level 6
    "final_decision",
    "primary_reason",
    "secondary_reasons",
    "confirmation_state",
    # level 7
    "sim_entry",
    "sim_exit",
    "sim_fee",
    "sim_slippage",
    "sim_latency",
    "sim_fill_status",
    # provenance
    "pipeline",
    "config_hash",
    "model_version",
)

PARITY_SCHEMA: Dict[str, pl.DataType] = {
    "decision_id": pl.Utf8,
    "timestamp_ms": pl.Int64,
    "symbol": pl.Utf8,
    "event_stream_hash": pl.Utf8,
    "n_events_known": pl.Int64,
    "last_receive_ts": pl.Int64,
    "market_state_hash": pl.Utf8,
    "last_price": pl.Float64,
    "best_bid": pl.Float64,
    "best_ask": pl.Float64,
    "spread_bps": pl.Float64,
    "liquidity_state": pl.Utf8,
    "regime_state": pl.Utf8,
    "option_state_id": pl.Utf8,
    "feature_hash": pl.Utf8,
    "cvd": pl.Float64,
    "cvd_age_ms": pl.Int64,
    "ofi": pl.Float64,
    "ofi_age_ms": pl.Int64,
    "oi": pl.Float64,
    "oi_age_ms": pl.Int64,
    "funding": pl.Float64,
    "funding_age_ms": pl.Int64,
    "score_hash": pl.Utf8,
    "institutional_score": pl.Float64,
    "raw_score": pl.Float64,
    "correlation_adjusted_score": pl.Float64,
    "component_json": pl.Utf8,
    "freshness_gate": pl.Utf8,
    "feature_validity_gate": pl.Utf8,
    "risk_gate": pl.Utf8,
    "execution_gate": pl.Utf8,
    "kill_switch_state": pl.Utf8,
    "final_decision": pl.Utf8,
    "primary_reason": pl.Utf8,
    "secondary_reasons": pl.List(pl.Utf8),
    "confirmation_state": pl.Utf8,
    "sim_entry": pl.Float64,
    "sim_exit": pl.Float64,
    "sim_fee": pl.Float64,
    "sim_slippage": pl.Float64,
    "sim_latency": pl.Float64,
    "sim_fill_status": pl.Utf8,
    "pipeline": pl.Utf8,
    "config_hash": pl.Utf8,
    "model_version": pl.Utf8,
}

#: Fields excluded from every level comparison (provenance + identity).
NON_COMPARABLE = frozenset({"decision_id", "timestamp_ms", "symbol", "pipeline"})
GATE_VALUES = ("PASS", "FAIL")
KILL_SWITCH_VALUES = ("ARMED", "TRIGGERED")
DECISION_VALUES = ("TRADE", "NO_TRADE")
SIM_STATUSES = ("FILLED", "PARTIAL", "REJECTED", "CANCELED", "NOT_SIMULATED")
CONFIRMATION_VALUES = ("CONFIRMED", "NOT_CONFIRMED")


class ParityFrameError(ValueError):
    """Raised when a parity frame violates its contract."""


def component_json(components: Mapping[str, Any]) -> str:
    cleaned = {
        str(key): (None if value is None else round(float(value), 12))
        for key, value in components.items()
    }
    return json.dumps(cleaned, sort_keys=True, separators=(",", ":"))


def compute_row_hashes(row: Mapping[str, Any]) -> Dict[str, str]:
    return {
        "event_stream_hash": str(row["event_stream_hash"]),
        "market_state_hash": hash_record(row, columns=MARKET_STATE_FIELDS),
        "feature_hash": hash_record(row, columns=FEATURE_FIELDS),
        "score_hash": hash_record(row, columns=SCORE_FIELDS),
    }


def build_parity_frame(
    rows: Iterable[Mapping[str, Any]], *, validate: bool = True
) -> pl.DataFrame:
    materialized: List[Dict[str, Any]] = []
    for index, row in enumerate(rows):
        missing = [column for column in PARITY_COLUMNS if column not in row]
        extra = [column for column in row if column not in PARITY_SCHEMA]
        if missing:
            raise ParityFrameError(f"row {index}: missing parity columns {missing}")
        if extra:
            raise ParityFrameError(f"row {index}: unexpected parity columns {extra}")
        item = {column: row[column] for column in PARITY_COLUMNS}
        item.update(compute_row_hashes(item))
        if isinstance(item["secondary_reasons"], str):
            item["secondary_reasons"] = [item["secondary_reasons"]]
        materialized.append(item)
    if not materialized:
        frame = pl.DataFrame(schema=PARITY_SCHEMA).select(list(PARITY_COLUMNS))
        return frame
    try:
        frame = pl.DataFrame(materialized, schema=PARITY_SCHEMA).select(list(PARITY_COLUMNS))
    except Exception as exc:  # polars type errors are contract errors here
        raise ParityFrameError(str(exc)) from exc
    frame = frame.sort("decision_id")
    return _validate(frame) if validate else frame


def _fail(message: str) -> None:
    raise ParityFrameError(message)


def _validate(frame: pl.DataFrame) -> pl.DataFrame:
    if tuple(frame.columns) != PARITY_COLUMNS:
        _fail(f"parity columns mismatch: {frame.columns}")
    if frame["decision_id"].n_unique() != frame.height:
        _fail("decision_id must be unique in a parity frame")
    for row in frame.iter_rows(named=True):
        decision_id = row["decision_id"]
        for gate in ("freshness_gate", "feature_validity_gate", "risk_gate", "execution_gate"):
            if row[gate] not in GATE_VALUES:
                _fail(f"{decision_id}: invalid {gate}={row[gate]!r}")
        if row["kill_switch_state"] not in KILL_SWITCH_VALUES:
            _fail(f"{decision_id}: invalid kill_switch_state={row['kill_switch_state']!r}")
        if row["confirmation_state"] not in CONFIRMATION_VALUES:
            _fail(f"{decision_id}: invalid confirmation_state={row['confirmation_state']!r}")
        if row["final_decision"] not in DECISION_VALUES:
            _fail(f"{decision_id}: invalid final_decision={row['final_decision']!r}")
        if row["sim_fill_status"] not in SIM_STATUSES:
            _fail(f"{decision_id}: invalid sim_fill_status={row['sim_fill_status']!r}")
        if row["final_decision"] == "TRADE" and row["execution_gate"] != "PASS":
            _fail(f"{decision_id}: TRADE requires execution_gate=PASS")
        if row["final_decision"] == "NO_TRADE" and row["sim_fill_status"] != "NOT_SIMULATED":
            _fail(f"{decision_id}: NO_TRADE must not be simulated")
        if row["n_events_known"] < 0:
            _fail(f"{decision_id}: n_events_known must be >= 0")
        for column in ("config_hash", "model_version", "pipeline"):
            if not row[column]:
                _fail(f"{decision_id}: {column} must be non-empty")
    return frame


@dataclass(frozen=True)
class LevelDefinition:
    level: int
    name: str
    fields: Tuple[str, ...]


def level_definitions() -> Tuple[LevelDefinition, ...]:
    return tuple(
        LevelDefinition(level=level, name=LEVEL_NAMES[level], fields=fields)
        for level, fields in sorted(LEVEL_FIELDS.items())
    )


def level_field_class(level: int, field: str) -> Optional[DiffClass]:
    """Expose the declared class without importing the taxonomy at call sites."""
    from parity.taxonomy import classify_field

    return classify_field(level, field)
