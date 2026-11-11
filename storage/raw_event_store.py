"""
Phase 5 — SQLite raw event store.

Immutable append-only store for normalized raw events. Single writer,
thread-guarded connection, WAL journal mode.

Invariants:
  * `seq_global` is the ONLY replay ordering key (AUTOINCREMENT, strictly
    increasing, never reused even after deletes).
  * `event_ts_ms` is stored explicitly but is reserved for temporal alignment
    / feature joins. It is NEVER used to order raw history.
  * Four time columns are kept separate and distinct:
      source_ts_ms  — venue time (nullable)
      ingest_ts_ms  — local wall clock at store receipt
      ingest_mono_ms— local monotonic at store receipt (ordering guard)
      event_ts_ms   — canonical event time (Phase 5: = ingest_ts_ms)
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 1

_COLUMNS = [
    "schema_version", "seq_global", "exchange", "channel", "kind",
    "symbol", "underlying", "src_ts_kind", "source_ts_ms",
    "ingest_ts_ms", "ingest_mono_ms", "event_ts_ms", "src_lag_ms",
    "seq_id", "alias_group", "is_possible_alias", "payload",
]

_CREATE = """
CREATE TABLE IF NOT EXISTS events (
  schema_version    INTEGER NOT NULL,
  seq_global        INTEGER PRIMARY KEY AUTOINCREMENT,
  exchange          TEXT NOT NULL,
  channel           TEXT NOT NULL,
  kind              TEXT NOT NULL,
  symbol            TEXT NOT NULL,
  underlying        TEXT NOT NULL,
  src_ts_kind       TEXT NOT NULL,
  source_ts_ms      REAL,
  ingest_ts_ms      REAL NOT NULL,
  ingest_mono_ms    REAL NOT NULL,
  event_ts_ms       REAL NOT NULL,
  src_lag_ms        REAL,
  seq_id            TEXT NOT NULL DEFAULT '',
  alias_group       TEXT,
  is_possible_alias INTEGER NOT NULL DEFAULT 0,
  payload           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_key ON events (exchange, channel, symbol, seq_global);
CREATE INDEX IF NOT EXISTS idx_events_alias ON events (is_possible_alias);
"""

_INSERT_SQL = (
    "INSERT INTO events (schema_version, exchange, channel, kind, symbol, underlying, "
    "src_ts_kind, source_ts_ms, ingest_ts_ms, ingest_mono_ms, event_ts_ms, src_lag_ms, "
    "seq_id, alias_group, is_possible_alias, payload) VALUES ("
    ":schema_version, :exchange, :channel, :kind, :symbol, :underlying, "
    ":src_ts_kind, :source_ts_ms, :ingest_ts_ms, :ingest_mono_ms, :event_ts_ms, :src_lag_ms, "
    ":seq_id, :alias_group, :is_possible_alias, :payload)"
)

_REQUIRED = ("exchange", "channel", "kind", "symbol", "underlying", "payload")


class RawEventStore:
    def __init__(self, db_path: Path, schema_version: int = SCHEMA_VERSION) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.isolation_level = None  # autocommit (WAL)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA wal_autocheckpoint=1000")
        self._ensure_schema(schema_version)

    @property
    def db_path(self) -> Path:
        return self._db_path

    def checkpoint_truncate(self) -> tuple:
        """Checkpoint every WAL frame or raise; used before sealing a shard."""
        with self._lock:
            return tuple(self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone())

    def quick_check(self) -> str:
        with self._lock:
            return str(self._conn.execute("PRAGMA quick_check").fetchone()[0])

    def _ensure_schema(self, schema_version: int) -> None:
        cur = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if cur == 0:
            self._conn.executescript(_CREATE)
            self._conn.execute(f"PRAGMA user_version = {int(schema_version)}")
            self._conn.commit()
        elif cur != schema_version:
            raise RuntimeError(
                f"raw_events.sqlite3 schema_version={cur} != {schema_version}; "
                "migration required (not in Phase 5)"
            )

    def _coerce(self, event: Dict[str, Any]) -> Dict[str, Any]:
        missing = [k for k in _REQUIRED if k not in event]
        if missing:
            raise ValueError(f"raw event missing required fields: {missing}")
        row = {k: event.get(k) for k in _COLUMNS if k != "seq_global"}
        row["schema_version"] = int(row.get("schema_version") or SCHEMA_VERSION)
        row["is_possible_alias"] = int(bool(row.get("is_possible_alias")))
        row["src_ts_kind"] = row.get("src_ts_kind") or "LOCAL"
        row["seq_id"] = row.get("seq_id") or ""
        return row

    def insert(self, event: Dict[str, Any]) -> int:
        """Append one event. Returns its assigned seq_global."""
        row = self._coerce(event)
        with self._lock:
            cur = self._conn.execute(_INSERT_SQL, row)
            return int(cur.lastrowid)

    def mark_alias(self, seq_global: int, alias_group: str) -> None:
        """Retroactively tag a previously inserted row as a possible alias."""
        with self._lock:
            self._conn.execute(
                "UPDATE events SET alias_group = ?, is_possible_alias = 1 "
                "WHERE seq_global = ?",
                (alias_group, int(seq_global)),
            )

    def replay(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        """Return rows ordered strictly by seq_global (raw history order)."""
        cols = ", ".join(_COLUMNS)
        sql = f"SELECT {cols} FROM events ORDER BY seq_global ASC"
        params: tuple = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (int(limit),)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(zip(_COLUMNS, r)) for r in rows]

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self._conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            by_ec = self._conn.execute(
                "SELECT exchange, channel, COUNT(*) FROM events "
                "GROUP BY exchange, channel ORDER BY exchange, channel"
            ).fetchall()
            by_ecs = self._conn.execute(
                "SELECT exchange, channel, symbol, COUNT(*) FROM events "
                "GROUP BY exchange, channel, symbol ORDER BY exchange, channel, symbol"
            ).fetchall()
            alias_rows = self._conn.execute(
                "SELECT COUNT(*) FROM events WHERE is_possible_alias = 1"
            ).fetchone()[0]
            alias_groups = self._conn.execute(
                "SELECT COUNT(DISTINCT alias_group) FROM events WHERE alias_group IS NOT NULL"
            ).fetchone()[0]
            gap_rows = self._conn.execute(
                "SELECT COUNT(*) FROM events WHERE kind = 'gap'"
            ).fetchone()[0]
        return {
            "total_rows": int(total),
            "by_exchange_channel": [
                {"exchange": e, "channel": c, "count": int(n)} for e, c, n in by_ec
            ],
            "by_exchange_channel_symbol": [
                {"exchange": e, "channel": c, "symbol": s, "count": int(n)}
                for e, c, s, n in by_ecs
            ],
            "alias_rows": int(alias_rows),
            "alias_groups": int(alias_groups),
            "gap_rows": int(gap_rows),
            "db_bytes": int(self._db_path.stat().st_size) if self._db_path.exists() else 0,
        }

    def health(self) -> Dict[str, Any]:
        with self._lock:
            quick_check = self._conn.execute("PRAGMA quick_check").fetchone()[0]
            journal_mode = self._conn.execute("PRAGMA journal_mode").fetchone()[0]
            user_version = self._conn.execute("PRAGMA user_version").fetchone()[0]
            try:
                wal_size = int(self._conn.execute("PRAGMA wal_size").fetchone()[0])
            except Exception:
                wal_size = None
        wal_path = Path(str(self._db_path) + "-wal")
        return {
            "quick_check": str(quick_check),
            "journal_mode": str(journal_mode),
            "user_version": int(user_version),
            "db_bytes": int(self._db_path.stat().st_size) if self._db_path.exists() else 0,
            "wal_bytes": int(wal_path.stat().st_size) if wal_path.exists() else 0,
            "wal_size_pages": wal_size,
        }

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except Exception:
                pass
            try:
                self._conn.close()
            except Exception:
                pass

    def __enter__(self) -> "RawEventStore":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
