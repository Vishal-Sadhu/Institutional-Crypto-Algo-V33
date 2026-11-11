"""Phase 5 — DuckDB parity joins across journals, capture and replay ledgers.

Every join is expressed as SQL against registered frames so the evidence is
reproducible and auditable.  The joins answer three questions:

* exact: does every PAPER decision id exist in the replay ledger (and vice versa)?
* temporal: does each journal row land on the decision timestamp it claims?
* event-id: did the decision consume the captured book row its age field names?
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence

import polars as pl

from replay.events import CanonicalEvent


@dataclass(frozen=True)
class JoinEvidence:
    name: str
    sql: str
    left_rows: int
    right_rows: int
    matched: int
    unmatched_left: int
    unmatched_right: int
    detail: Dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "left_rows": self.left_rows,
            "right_rows": self.right_rows,
            "matched": self.matched,
            "unmatched_left": self.unmatched_left,
            "unmatched_right": self.unmatched_right,
            "detail": self.detail,
            "sql": self.sql,
        }


def connect(path: str = ":memory:"):
    try:
        import duckdb
    except ImportError as exc:  # pragma: no cover - runtime dependency
        raise RuntimeError("duckdb is required for parity joins") from exc
    return duckdb.connect(path)


def register(con: Any, name: str, frame: pl.DataFrame) -> None:
    con.register(name, frame)


def read_parquet(con: Any, name: str, pattern: str) -> None:
    con.execute(
        f"CREATE OR REPLACE VIEW {name} AS "
        f"SELECT * FROM read_parquet('{_escape(pattern)}')"
    )


def read_csv(con: Any, name: str, path: Path) -> None:
    con.execute(
        f"CREATE OR REPLACE VIEW {name} AS "
        f"SELECT * FROM read_csv('{_escape(str(path))}', header=true, all_varchar=true)"
    )


def _escape(text: str) -> str:
    return str(text).replace("'", "''")


def events_frame(events: Iterable[CanonicalEvent]) -> pl.DataFrame:
    rows = [
        {
            "event_id": str(event.source_row_id),
            "event_timestamp": int(event.event_timestamp),
            "receive_timestamp": int(event.receive_timestamp),
            "venue": str(event.venue),
            "event_type": str(event.event_type),
            "instrument": str(event.instrument),
            "best_bid": _float(event.payload.get("best_bid")),
            "best_ask": _float(event.payload.get("best_ask")),
        }
        for event in events
    ]
    return pl.DataFrame(
        rows,
        schema={
            "event_id": pl.Utf8,
            "event_timestamp": pl.Int64,
            "receive_timestamp": pl.Int64,
            "venue": pl.Utf8,
            "event_type": pl.Utf8,
            "instrument": pl.Utf8,
            "best_bid": pl.Float64,
            "best_ask": pl.Float64,
        },
    )


def _float(value: Any) -> Optional[float]:
    return None if value is None else float(value)


def exact_join(con: Any, *, left: str, right: str, name: str) -> JoinEvidence:
    sql = f"""
        WITH ids AS (
            SELECT l.decision_id AS lid, r.decision_id AS rid
            FROM {left} l FULL OUTER JOIN {right} r USING (decision_id)
        )
        SELECT count(*) AS total,
               count(lid) AS left_rows,
               count(rid) AS right_rows,
               count(*) FILTER (WHERE lid IS NOT NULL AND rid IS NOT NULL) AS matched,
               count(*) FILTER (WHERE lid IS NOT NULL AND rid IS NULL) AS unmatched_left,
               count(*) FILTER (WHERE lid IS NULL AND rid IS NOT NULL) AS unmatched_right
        FROM ids
    """
    row = con.execute(sql).fetchone()
    return JoinEvidence(
        name=name,
        sql=_clean(sql),
        left_rows=int(row[1]),
        right_rows=int(row[2]),
        matched=int(row[3]),
        unmatched_left=int(row[4]),
        unmatched_right=int(row[5]),
        detail={"union_rows": int(row[0])},
    )


def asof_book_join(
    con: Any, *, replay: str = "replay", events: str = "events", name: str = "asof_book"
) -> JoinEvidence:
    """Join each decision to the latest captured Delta book at or before it."""
    sql = f"""
        WITH books AS (
            SELECT event_id, receive_timestamp, best_bid, best_ask
            FROM {events}
            WHERE event_type = 'BOOK' AND venue = 'delta'
        ), joined AS (
            SELECT r.decision_id, r.timestamp_ms, r.ofi_age_ms, r.best_bid, r.best_ask,
                   b.event_id, b.receive_timestamp AS book_receive,
                   b.best_bid AS book_bid, b.best_ask AS book_ask
            FROM {replay} r
            ASOF LEFT JOIN books b ON r.timestamp_ms >= b.receive_timestamp
        )
        SELECT count(*) AS total,
               count(book_receive) AS matched,
               count(*) FILTER (WHERE ofi_age_ms IS NOT NULL) AS age_checked,
               count(*) FILTER (WHERE book_receive IS NOT NULL
                                 AND timestamp_ms - book_receive = ofi_age_ms) AS age_matched,
               count(*) FILTER (WHERE book_bid IS NOT NULL
                                 AND best_bid = book_bid AND best_ask = book_ask) AS quote_matched
        FROM joined
    """
    row = con.execute(sql).fetchone()
    total, matched, age_checked, age_matched, quote_matched = (int(value) for value in row)
    return JoinEvidence(
        name=name,
        sql=_clean(sql),
        left_rows=total,
        right_rows=matched,
        matched=matched,
        unmatched_left=total - matched,
        unmatched_right=0,
        detail={
            "age_checked": age_checked,
            "age_matched": age_matched,
            "quote_matched": quote_matched,
        },
    )


def journal_asof_join(
    con: Any,
    journal_path: Path,
    *,
    replay: str = "replay",
    name: str = "journal_asof",
) -> JoinEvidence:
    read_csv(con, "journal", Path(journal_path))
    sql = f"""
        WITH j AS (
            SELECT j.timestamp, j.decision, j.reason, j.final_score,
                   epoch_ms(CAST(j.timestamp AS TIMESTAMPTZ)) AS ts_ms,
                   r.decision_id, r.final_decision, r.timestamp_ms
            FROM journal j
            ASOF LEFT JOIN {replay} r ON epoch_ms(CAST(j.timestamp AS TIMESTAMPTZ)) >= r.timestamp_ms
            WHERE epoch_ms(CAST(j.timestamp AS TIMESTAMPTZ))
                  BETWEEN (SELECT min(timestamp_ms) FROM {replay})
                      AND (SELECT max(timestamp_ms) FROM {replay})
        )
        SELECT count(*) AS total,
               count(decision_id) AS matched,
               count(*) FILTER (WHERE ts_ms = timestamp_ms) AS exact_time,
               count(*) FILTER (WHERE decision = final_decision) AS decision_consistent
        FROM j
    """
    row = con.execute(sql).fetchone()
    total, matched, exact_time, decision_consistent = (int(value) for value in row)
    return JoinEvidence(
        name=name,
        sql=_clean(sql),
        left_rows=total,
        right_rows=matched,
        matched=matched,
        unmatched_left=total - matched,
        unmatched_right=0,
        detail={
            "exact_time": exact_time,
            "decision_consistent": decision_consistent,
        },
    )


def phase4_temporal_overlap(
    con: Any, phase4_path: Path, *, replay: str = "replay", name: str = "phase4_overlap"
) -> JoinEvidence:
    """Match the new replay ledger to the Phase 4 ledger by decision timestamp."""
    if not Path(phase4_path).exists():
        return JoinEvidence(
            name=name,
            sql="",
            left_rows=0,
            right_rows=0,
            matched=0,
            unmatched_left=0,
            unmatched_right=0,
            detail={"available": False, "path": str(phase4_path)},
        )
    read_parquet(con, "phase4", str(phase4_path))
    sql = f"""
        WITH p AS (
            SELECT decision_id,
                   CAST(split_part(decision_id, ':', 2) AS BIGINT) AS ts_ms
            FROM phase4
        )
        SELECT count(*) AS total,
               count(p.decision_id) AS left_rows,
               count(r.decision_id) AS right_rows,
               count(*) FILTER (WHERE p.decision_id IS NOT NULL
                                 AND r.decision_id IS NOT NULL) AS matched
        FROM p FULL OUTER JOIN {replay} r ON p.ts_ms = r.timestamp_ms
    """
    row = con.execute(sql).fetchone()
    total, left, right, matched = (int(value) for value in row)
    return JoinEvidence(
        name=name,
        sql=_clean(sql),
        left_rows=left,
        right_rows=right,
        matched=matched,
        unmatched_left=left - matched,
        unmatched_right=right - matched,
        detail={"available": True, "path": str(phase4_path), "union_rows": total},
    )


def query_frame(con: Any, sql: str) -> pl.DataFrame:
    return con.execute(sql).pl()


def _clean(sql: str) -> str:
    return " ".join(sql.split())


def evidence_frame(evidence: Sequence[JoinEvidence]) -> pl.DataFrame:
    rows = [
        {
            **item.as_dict(),
            "detail": json.dumps(item.detail, sort_keys=True),
        }
        for item in evidence
    ]
    return pl.DataFrame(
        rows,
        schema={
            "name": pl.Utf8,
            "left_rows": pl.Int64,
            "right_rows": pl.Int64,
            "matched": pl.Int64,
            "unmatched_left": pl.Int64,
            "unmatched_right": pl.Int64,
            "detail": pl.Utf8,
            "sql": pl.Utf8,
        },
    )
