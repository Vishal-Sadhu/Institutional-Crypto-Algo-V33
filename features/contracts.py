"""Phase 3 — strict 17-field feature contracts and post-reset warmup quarantine.

Every feature materialized by the Phase 3 builders must carry the full roadmap
contract before it may reach a decision. Absence is never coerced to zero:
missing, stale, not-yet-knowable, pre-reset and warmup-incomplete values are
classified as INVALID or FEATURE_WARMUP_INCOMPLETE and must fail closed.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import polars as pl
import pandera.polars as pa

CONTRACT_VERSION = "3.0.0"

CONTRACT_FIELDS: Tuple[str, ...] = (
    "feature_name",
    "definition_version",
    "source_venue",
    "instrument_id",
    "raw_fields",
    "unit",
    "sign_convention",
    "normalization",
    "event_timestamp",
    "receive_timestamp",
    "maximum_age",
    "lookback",
    "missing_value_policy",
    "duplicate_policy",
    "contract_multiplier_version",
    "calculation_hash",
    "validation_status",
)

VALID = "VALID"
INVALID = "INVALID"
WARMUP_INCOMPLETE = "FEATURE_WARMUP_INCOMPLETE"
MISSING = "MISSING"

ALLOWED_STATUSES = (VALID, INVALID, WARMUP_INCOMPLETE, MISSING)

_HASH_FIELDS: Tuple[str, ...] = tuple(
    f for f in CONTRACT_FIELDS if f not in ("calculation_hash", "validation_status")
)

_FIELD_TYPES: Dict[str, pl.DataType] = {
    "feature_name": pl.Utf8,
    "definition_version": pl.Utf8,
    "source_venue": pl.Utf8,
    "instrument_id": pl.Utf8,
    "raw_fields": pl.List(pl.Utf8),
    "unit": pl.Utf8,
    "sign_convention": pl.Utf8,
    "normalization": pl.Utf8,
    "event_timestamp": pl.Int64,
    "receive_timestamp": pl.Int64,
    "maximum_age": pl.Int64,
    "lookback": pl.Int64,
    "missing_value_policy": pl.Utf8,
    "duplicate_policy": pl.Utf8,
    "contract_multiplier_version": pl.Utf8,
    "calculation_hash": pl.Utf8,
    "validation_status": pl.Utf8,
}

FEATURE_CONTRACT_SCHEMA = pa.DataFrameSchema(
    {name: pa.Column(dtype) for name, dtype in _FIELD_TYPES.items()},
    strict=True,
    coerce=False,
    name="phase3_feature_contract_17",
)


class FeatureContractError(ValueError):
    """Raised when a feature record violates the 17-field contract."""


@dataclass(frozen=True)
class FeatureCheck:
    feature_name: str
    value: Optional[float]
    status: str
    reason: str = ""

    @property
    def is_valid(self) -> bool:
        return self.status == VALID


def calculation_hash(record: Mapping[str, Any]) -> str:
    """Stable definition hash over every contract field except status/hash."""
    payload = {key: record.get(key) for key in _HASH_FIELDS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _initial_status(
    *, event_timestamp: int, last_reset_ts: int, lookback: int
) -> str:
    if last_reset_ts and event_timestamp < last_reset_ts:
        return INVALID
    if last_reset_ts and event_timestamp < last_reset_ts + lookback:
        return WARMUP_INCOMPLETE
    return VALID


def make_contract_row(
    *,
    feature_name: str,
    definition_version: str,
    source_venue: str,
    instrument_id: str,
    raw_fields: Sequence[str],
    unit: str,
    sign_convention: str,
    normalization: str,
    event_timestamp: int,
    receive_timestamp: int,
    maximum_age: int,
    lookback: int,
    missing_value_policy: str = "INVALID",
    duplicate_policy: str = "KEEP_FIRST",
    contract_multiplier_version: str = "1.0",
    last_reset_ts: int = 0,
) -> Dict[str, Any]:
    row: Dict[str, Any] = {
        "feature_name": feature_name,
        "definition_version": definition_version,
        "source_venue": source_venue,
        "instrument_id": instrument_id,
        "raw_fields": list(raw_fields),
        "unit": unit,
        "sign_convention": sign_convention,
        "normalization": normalization,
        "event_timestamp": int(event_timestamp),
        "receive_timestamp": int(receive_timestamp),
        "maximum_age": int(maximum_age),
        "lookback": int(lookback),
        "missing_value_policy": missing_value_policy,
        "duplicate_policy": duplicate_policy,
        "contract_multiplier_version": contract_multiplier_version,
        "calculation_hash": "",
        "validation_status": _initial_status(
            event_timestamp=int(event_timestamp),
            last_reset_ts=int(last_reset_ts),
            lookback=int(lookback),
        ),
    }
    row["calculation_hash"] = calculation_hash(row)
    return row


def _check_semantics(frame: pl.DataFrame) -> None:
    for row in frame.iter_rows(named=True):
        name = row["feature_name"]
        if not name:
            raise FeatureContractError("feature_name must be non-empty")
        raw_fields = row["raw_fields"]
        if not raw_fields or any(not str(f) for f in raw_fields):
            raise FeatureContractError(f"{name}: raw_fields must be a non-empty list")
        for key in ("unit", "sign_convention", "normalization", "definition_version"):
            if not row[key]:
                raise FeatureContractError(f"{name}: {key} must be non-empty")
        if row["receive_timestamp"] < row["event_timestamp"]:
            raise FeatureContractError(f"{name}: receive_timestamp precedes event_timestamp")
        if row["maximum_age"] < 0 or row["lookback"] < 0:
            raise FeatureContractError(f"{name}: maximum_age/lookback must be >= 0")
        if row["validation_status"] not in ALLOWED_STATUSES:
            raise FeatureContractError(f"{name}: unknown validation_status {row['validation_status']!r}")
        expected = calculation_hash(row)
        if row["calculation_hash"] != expected:
            raise FeatureContractError(f"{name}: calculation_hash mismatch")


def validate_contract(frame: pl.DataFrame) -> pl.DataFrame:
    """Validate schema and semantics; returns the validated frame or raises."""
    try:
        validated = FEATURE_CONTRACT_SCHEMA.validate(frame)
    except Exception as exc:  # pandera SchemaError
        raise FeatureContractError(str(exc)) from exc
    _check_semantics(validated)
    return validated


def contract_frame(
    rows: Iterable[Mapping[str, Any]],
    *,
    validate: bool = True,
) -> pl.DataFrame:
    """Build a contract frame from rows. Missing/extra fields are hard errors."""
    materialized: List[Dict[str, Any]] = []
    allowed_extras = {"last_reset_ts"}
    for index, row in enumerate(rows):
        keys = set(row)
        missing = set(CONTRACT_FIELDS) - keys
        extra = keys - set(CONTRACT_FIELDS) - allowed_extras
        if missing:
            raise FeatureContractError(f"row {index}: missing contract fields {sorted(missing)}")
        if extra:
            raise FeatureContractError(f"row {index}: unexpected fields {sorted(extra)}")
        materialized.append({key: row[key] for key in CONTRACT_FIELDS})
    if not materialized:
        empty = pl.DataFrame(schema=_FIELD_TYPES)
        return validate_contract(empty) if validate else empty
    frame = pl.DataFrame(materialized, schema=_FIELD_TYPES).select(list(CONTRACT_FIELDS))
    return validate_contract(frame) if validate else frame


def apply_warmup_quarantine(
    frame: pl.DataFrame,
    *,
    last_reset_ts: int,
) -> pl.DataFrame:
    """Apply ``valid_after_ts = last_reset_ts + lookback`` to every row.

    Rows before the reset are INVALID; rows inside the lookback window are
    FEATURE_WARMUP_INCOMPLETE; rows after the window keep their status.
    """
    reset = int(last_reset_ts)
    out = frame.with_columns(
        (pl.lit(reset) + pl.col("lookback")).alias("valid_after_ts"),
        (pl.col("event_timestamp") < pl.lit(reset)).alias("pre_reset"),
        (pl.col("event_timestamp") < pl.lit(reset) + pl.col("lookback")).alias("warmup_excluded"),
    ).with_columns(
        pl.when(pl.col("pre_reset"))
        .then(pl.lit(INVALID))
        .when(pl.col("warmup_excluded"))
        .then(pl.lit(WARMUP_INCOMPLETE))
        .otherwise(pl.col("validation_status"))
        .alias("validation_status")
    )
    return out


def classify_feature(
    value: Optional[float],
    *,
    event_timestamp: int,
    receive_timestamp: int,
    decision_timestamp: int,
    maximum_age: int,
    last_reset_ts: int = 0,
    lookback: int = 0,
    feature_name: str = "",
) -> FeatureCheck:
    """Point-in-time classification for one feature value.

    Never returns a guessed value: invalid states keep ``value=None``.
    """
    if value is None:
        return FeatureCheck(feature_name, None, INVALID, "MISSING_VALUE")
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return FeatureCheck(feature_name, None, INVALID, "NON_NUMERIC")
    if not math.isfinite(numeric):
        return FeatureCheck(feature_name, None, INVALID, "NON_FINITE")
    if event_timestamp > decision_timestamp:
        return FeatureCheck(feature_name, numeric, INVALID, "FUTURE_EVENT")
    if receive_timestamp > decision_timestamp:
        return FeatureCheck(feature_name, numeric, INVALID, "NOT_KNOWABLE_AT_DECISION")
    if decision_timestamp - event_timestamp > maximum_age:
        return FeatureCheck(feature_name, numeric, INVALID, "STALE")
    if last_reset_ts and event_timestamp < last_reset_ts:
        return FeatureCheck(feature_name, numeric, INVALID, "PRE_RESET")
    if last_reset_ts and event_timestamp < last_reset_ts + lookback:
        return FeatureCheck(feature_name, numeric, WARMUP_INCOMPLETE, "WARMUP_INCOMPLETE")
    return FeatureCheck(feature_name, numeric, VALID, "")
