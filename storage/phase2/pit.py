"""Point-in-time as-of joins with explicit staleness and leakage outcomes.

The right-hand record is selected by availability time (receive timestamp) at
or before the decision time. No interpolation and no forward fill. A record
whose event time is after the decision is never treated as usable.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence

import duckdb
import pyarrow as pa

from storage.phase2 import clock
from storage.phase2.schema import coerce_row

ALIGNED_EVENT = "event_timestamp_aligned_utc"
ALIGNED_RECEIVE = "receive_timestamp_aligned_utc"
GUARD = "event_guard_timestamp_utc"
UNAVAILABLE_BY_VENUE = "UNAVAILABLE_BY_VENUE"
VENUE_NO_EVENT_TIMESTAMP = "VENUE_NO_EVENT_TIMESTAMP"

OPTION_IDENTITY_FIELDS = (
    "contract_multiplier",
    "expiry",
    "strike",
    "option_type",
    "quote_currency",
    "settlement_currency",
)


def _q(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def rows_to_generic_table(rows: Iterable[Dict[str, Any]]) -> pa.Table:
    data = [dict(r) for r in rows]
    return pa.Table.from_pylist(data)


def asof_join(
    left: pa.Table,
    right: pa.Table,
    *,
    left_time: str = "decision_timestamp_utc",
    right_time: str = "receive_timestamp_utc",
    keys: Sequence[str] = (),
    max_age_ms: int,
    right_event_time: Optional[str] = "event_timestamp_utc",
) -> pa.Table:
    if max_age_ms < 0:
        raise ValueError("max_age_ms must be non-negative")
    left_names = set(left.column_names)
    right_names = set(right.column_names)
    for name in (left_time, *keys):
        if name not in left_names:
            raise KeyError(f"left table missing column: {name}")
    for name in (right_time, *keys):
        if name not in right_names:
            raise KeyError(f"right table missing column: {name}")
    if right_event_time and right_event_time not in right_names:
        raise KeyError(f"right table missing column: {right_event_time}")

    projections = ["l.*"]
    taken = set(left.column_names) | {"right_age_ms", "join_status"}
    for name in right.column_names:
        if name in keys:
            continue
        alias = f"r_{name}"
        while alias in taken:
            alias = "_" + alias
        taken.add(alias)
        projections.append(f"r.{_q(name)} AS {_q(alias)}")
    projections.append(f"(l.{_q(left_time)} - r.{_q(right_time)}) AS right_age_ms")

    event_check = (
        f"WHEN r.{_q(right_event_time)} IS NOT NULL "
        f"AND r.{_q(right_event_time)} > l.{_q(left_time)} THEN 'FUTURE_EVENT_TIME'"
        if right_event_time
        else ""
    )
    projections.append(
        "CASE "
        f"WHEN r.{_q(right_time)} IS NULL THEN 'MISSING' "
        f"{event_check} "
        f"WHEN l.{_q(left_time)} - r.{_q(right_time)} > {int(max_age_ms)} THEN 'STALE' "
        "ELSE 'JOINED' END AS join_status"
    )

    on_parts = [f"l.{_q(k)} = r.{_q(k)}" for k in keys]
    on_parts.append(f"l.{_q(left_time)} >= r.{_q(right_time)}")
    sql = (
        f"SELECT {', '.join(projections)} "
        f"FROM left_tbl AS l ASOF LEFT JOIN right_tbl AS r ON {' AND '.join(on_parts)} "
        f"ORDER BY l.{_q(left_time)}"
    )
    con = duckdb.connect()
    try:
        con.register("left_tbl", left)
        con.register("right_tbl", right)
        return con.execute(sql).to_arrow_table()
    finally:
        con.close()


def join_summary(table: pa.Table) -> Dict[str, Any]:
    if "join_status" not in table.column_names:
        return {"error": "join_status column absent"}
    statuses = table.column("join_status").to_pylist()
    counts: Dict[str, int] = {}
    for status in statuses:
        key = status or "NULL"
        counts[key] = counts.get(key, 0) + 1
    ages = [a for a in table.column("right_age_ms").to_pylist() if a is not None]
    return {
        "rows": table.num_rows,
        "status_counts": counts,
        "age_ms_min": min(ages) if ages else None,
        "age_ms_max": max(ages) if ages else None,
        "leakage_rows": counts.get("FUTURE_EVENT_TIME", 0),
    }


def assert_no_leakage(table: pa.Table) -> None:
    summary = join_summary(table)
    if summary.get("leakage_rows", 0):
        raise AssertionError(f"point-in-time leakage detected: {summary['leakage_rows']} rows")


def normalize_join_output(table: pa.Table) -> pa.Table:
    """Coerce any r_* columns carrying canonical event rows into stable names."""
    return table


def canonical_right_rows(rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [coerce_row(dict(r)) for r in rows]


def align_rows(
    rows: Iterable[Dict[str, Any]],
    *,
    event: Optional[clock.OffsetEstimate] = None,
    receive: Optional[clock.OffsetEstimate] = None,
) -> List[Dict[str, Any]]:
    """Persist ``clock.align_table`` output onto canonical rows.

    Raw timestamps are never rewritten. The derived columns are canonical
    fields, so they survive normalization into Parquet and remain auditable in
    the manifest.
    """
    prepared = [coerce_row(dict(r)) for r in rows]
    if not prepared:
        return []
    table, _meta = clock.align_table(
        pa.Table.from_pylist(prepared), event=event, receive=receive
    )
    method = None
    if event is not None:
        method = (
            f"{event.label}: event_offset_ms={event.offset_ms}, mad_ms={event.mad_ms}, "
            f"guard_margin_ms={event.guard_margin_ms}"
        )
    out: List[Dict[str, Any]] = []
    for record in table.to_pylist():
        row = coerce_row(record)
        if method:
            row["time_alignment_method"] = method
        out.append(row)
    return out


def flag_missing_event_time(
    rows: Iterable[Dict[str, Any]],
    *,
    event_types: Sequence[str] = ("option_quote",),
    flag: str = VENUE_NO_EVENT_TIMESTAMP,
) -> List[Dict[str, Any]]:
    """Mark snapshot rows a venue publishes without any event timestamp."""
    wanted = set(event_types)
    out: List[Dict[str, Any]] = []
    for source in rows:
        row = dict(source)
        flags = list(row.get("data_quality_flags") or [])
        if (
            row.get("event_timestamp_utc") is None
            and (not wanted or row.get("event_type") in wanted)
            and flag not in flags
        ):
            flags.append(flag)
        row["data_quality_flags"] = flags
        out.append(row)
    return out


def pit_join(
    left: Any,
    right: Any,
    *,
    keys: Sequence[str] = (),
    max_age_ms: int,
    left_time: str = "decision_timestamp_utc",
    right_time: str = ALIGNED_RECEIVE,
    right_event_time: Optional[str] = GUARD,
) -> pa.Table:
    """As-of join that refuses unaligned timestamps.

    ``right`` must already carry the persisted alignment columns
    (:func:`align_rows`). The default right-side event check uses the
    conservative guard, so a measured offset can never expose a future event.
    """
    left_table = left if isinstance(left, pa.Table) else rows_to_generic_table(left)
    right_table = right if isinstance(right, pa.Table) else rows_to_generic_table(right)
    required = [right_time]
    if right_event_time:
        required.append(right_event_time)
    for name in required:
        if name not in right_table.column_names:
            raise KeyError(
                f"right table missing aligned column: {name}; call pit.align_rows first"
            )
    return asof_join(
        left_table,
        right_table,
        left_time=left_time,
        right_time=right_time,
        keys=keys,
        max_age_ms=max_age_ms,
        right_event_time=right_event_time,
    )


def join_option_instruments(
    rows: Iterable[Dict[str, Any]],
    instruments: Iterable[Dict[str, Any]],
    *,
    venue: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Attach official expiry/strike/multiplier from the venue instrument spec.

    Identity is never inferred from a symbol or a price. A missing spec or an
    incomplete one is flagged and left null.
    """
    specs: Dict[str, Dict[str, Any]] = {}
    for instrument in instruments:
        if instrument.get("instrument_type") != "option":
            continue
        if venue and instrument.get("source_venue") != venue:
            continue
        specs[str(instrument.get("symbol") or "")] = instrument

    out: List[Dict[str, Any]] = []
    for source in rows:
        row = dict(source)
        flags = list(row.get("data_quality_flags") or [])
        spec = specs.get(str(row.get("symbol") or ""))
        if spec is None:
            if "INSTRUMENT_SPEC_MISSING" not in flags:
                flags.append("INSTRUMENT_SPEC_MISSING")
        else:
            for field in OPTION_IDENTITY_FIELDS:
                if row.get(field) in (None, "") and spec.get(field) not in (None, ""):
                    row[field] = spec.get(field)
            if row.get("contract_multiplier") is not None:
                row["multiplier_source"] = f"{spec.get('source_venue')}_instrument_spec"
            identity_incomplete = any(
                row.get(field) is None for field in ("contract_multiplier", "expiry", "strike")
            )
            if identity_incomplete and "OPTION_IDENTITY_INCOMPLETE" not in flags:
                flags.append("OPTION_IDENTITY_INCOMPLETE")
        row["data_quality_flags"] = flags
        out.append(coerce_row(row))
    return out


def unavailable_join_status(venue: str, dataset: str, reason: str) -> Dict[str, Any]:
    """Explicit status for a side a venue does not publish at all."""
    return {
        "venue": venue,
        "dataset": dataset,
        "status": UNAVAILABLE_BY_VENUE,
        "rows": 0,
        "reason": reason,
    }
