"""Phase 5 — canonical deterministic hashes for events, features and decisions.

A parity hash is only meaningful when both pipelines hash the same fields in the
same canonical order. Every helper here therefore:

* takes an explicit column/field list (never "all columns in whatever order"),
* sorts rows by a declared key (never input order),
* serialises with sorted JSON keys and a fixed separator, and
* rejects NaN/Inf instead of letting ``json`` emit non-standard tokens.

``blake3`` is the primary digest (Phase 5 tooling) and ``sha256`` remains
available so a hash can be re-derived in an environment without ``blake3``.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

import polars as pl

try:  # blake3 is installed in the D: runtime; hashing must not hard-depend on it.
    import blake3 as _blake3
except ImportError:  # pragma: no cover - exercised only on a stripped runtime
    _blake3 = None

PRIMARY_ALGORITHM = "blake3" if _blake3 is not None else "sha256"
LEGACY_ALGORITHM = "sha256"
SUPPORTED_ALGORITHMS = ("blake3", "sha256")

_EMPTY_MARKER = b"\x00phase5-empty"


def _blake3_hex(data: bytes) -> str:
    if _blake3 is None:  # pragma: no cover - guarded by PRIMARY_ALGORITHM
        raise RuntimeError("blake3 is not installed")
    return _blake3.blake3(data).hexdigest()


def hash_bytes(data: bytes, *, algorithm: str = PRIMARY_ALGORITHM) -> str:
    if algorithm == "blake3":
        return _blake3_hex(data)
    if algorithm == "sha256":
        return hashlib.sha256(data).hexdigest()
    raise ValueError(f"unsupported hash algorithm {algorithm!r}")


def _jsonable(value: Any) -> Any:
    """Convert a value to a canonical-JSON-safe primitive.

    ``ts_ms`` fields default to wall-clock time in the scorer, so callers must
    never include them; this function does not silently drop anything.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            return "NONFINITE"
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(item) for item in value)
    return str(value)


def canonical_json(value: Any) -> bytes:
    return json.dumps(
        _jsonable(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _normalise_row(row: Mapping[str, Any], columns: Sequence[str]) -> dict:
    return {column: _jsonable(row.get(column)) for column in columns}


def _sort_key(row: Mapping[str, Any], sort_by: Sequence[str]) -> tuple:
    return tuple((row.get(column) is None, canonical_json(row.get(column))) for column in sort_by)


def hash_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    columns: Sequence[str],
    sort_by: Sequence[str] | None = None,
    algorithm: str = PRIMARY_ALGORITHM,
) -> str:
    """Hash rows over ``columns`` in a canonical order.

    Row order is irrelevant: the payload is sorted by ``sort_by`` (defaults to
    every hashed column). Two permutations of the same rows hash identically.
    """
    if not columns:
        raise ValueError("hash_rows requires at least one column")
    keys = tuple(sort_by or columns)
    materialized = [_normalise_row(row, columns) for row in rows]
    if not materialized:
        return hash_bytes(_EMPTY_MARKER, algorithm=algorithm)
    materialized.sort(key=lambda row: _sort_key(row, keys))
    if algorithm == "blake3":
        hasher = _blake3.blake3()
    elif algorithm == "sha256":
        hasher = hashlib.sha256()
    else:
        raise ValueError(f"unsupported hash algorithm {algorithm!r}")
    for row in materialized:
        hasher.update(canonical_json(row))
        hasher.update(b"\n")
    return hasher.hexdigest()


def hash_frame(
    frame: pl.DataFrame,
    *,
    columns: Sequence[str],
    sort_by: Sequence[str] | None = None,
    algorithm: str = PRIMARY_ALGORITHM,
) -> str:
    if frame.height == 0:
        return hash_bytes(_EMPTY_MARKER, algorithm=algorithm)
    missing = [column for column in columns if column not in frame.columns]
    if missing:
        raise KeyError(f"frame missing hash columns: {missing}")
    keys = tuple(sort_by or columns)
    ordered = frame.sort(list(keys))
    return hash_rows(
        ordered.select(list(columns)).iter_rows(named=True),
        columns=columns,
        sort_by=keys,
        algorithm=algorithm,
    )


def hash_record(record: Mapping[str, Any], *, columns: Sequence[str]) -> str:
    return hash_rows([record], columns=columns)


def hash_event(event: Any) -> str:
    """Stable identity hash for one canonical event.

    The receive clock is part of the identity: two rows with the same venue
    payload but different receipt times were not available at the same moment.
    """
    payload = {
        "event_timestamp": int(event.event_timestamp),
        "receive_timestamp": int(event.receive_timestamp),
        "venue": str(event.venue),
        "instrument": str(event.instrument),
        "event_type": str(event.event_type),
        "sequence_id": int(event.sequence_id),
        "source_row_id": str(event.source_row_id),
        "payload": dict(event.payload),
    }
    return hash_bytes(canonical_json(payload))


def hash_event_stream(events: Iterable[Any]) -> str:
    """Order-independent hash of a knowable event set."""
    digests = sorted(hash_event(event) for event in events)
    hasher = (
        _blake3.blake3()
        if PRIMARY_ALGORITHM == "blake3"
        else hashlib.sha256()
    )
    for digest in digests:
        hasher.update(digest.encode("ascii"))
    return hasher.hexdigest()


def combine_hashes(*digests: str, algorithm: str = PRIMARY_ALGORITHM) -> str:
    if not digests:
        return hash_bytes(_EMPTY_MARKER, algorithm=algorithm)
    return hash_bytes("|".join(digests).encode("utf-8"), algorithm=algorithm)
