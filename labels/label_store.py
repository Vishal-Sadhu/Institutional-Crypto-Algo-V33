"""Phase 7 — SQLite label store.

Append-oriented storage for the delayed label store. Mirrors the Phase 5/6
durability posture (WAL, single writer, thread-guarded connection).

Invariants:
  * Finalized labels are IMMUTABLE: `label_anchor` / `label_horizon` rows are
    written with INSERT OR IGNORE (first write wins) and are never updated in
    place. Composite primary keys are the authoritative dedup.
  * Late-arriving marks are written ONLY to `label_late_updates`.
  * `label_version` is the reproducibility key; a redefinition is a NEW
    `label_version`, never an in-place edit.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

LABEL_SCHEMA_VERSION = 1

_CREATE = """
CREATE TABLE IF NOT EXISTS label_manifest (
  label_version   INTEGER NOT NULL,
  horizon_ms      INTEGER NOT NULL,
  settle_ms       INTEGER NOT NULL,
  mark_source     TEXT NOT NULL,
  definition_hash TEXT NOT NULL,
  active          INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (label_version, horizon_ms)
);
CREATE TABLE IF NOT EXISTS label_anchor (
  label_version    INTEGER NOT NULL,
  underlying       TEXT NOT NULL,
  label_ts_ms      REAL NOT NULL,
  entry_price      REAL,
  entry_seq_global INTEGER,
  entry_src_lag_ms REAL,
  anchor_status    TEXT NOT NULL,
  PRIMARY KEY (label_version, underlying, label_ts_ms)
);
CREATE TABLE IF NOT EXISTS label_horizon (
  label_version     INTEGER NOT NULL,
  underlying        TEXT NOT NULL,
  label_ts_ms       REAL NOT NULL,
  horizon_ms        INTEGER NOT NULL,
  return_bps        REAL,
  high_bps          REAL,
  low_bps           REAL,
  n_samples         INTEGER NOT NULL DEFAULT 0,
  last_price_ts_ms  REAL,
  status            TEXT NOT NULL,
  reason            TEXT NOT NULL,
  PRIMARY KEY (label_version, underlying, label_ts_ms, horizon_ms)
);
CREATE TABLE IF NOT EXISTS label_late_updates (
  seq_global   INTEGER NOT NULL,
  underlying   TEXT NOT NULL,
  label_ts_ms  REAL NOT NULL,
  event_ts_ms  REAL NOT NULL,
  payload      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_label_late_seq ON label_late_updates (seq_global);
CREATE TABLE IF NOT EXISTS label_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

_INSERT_MANIFEST = (
    "INSERT OR IGNORE INTO label_manifest ("
    "label_version, horizon_ms, settle_ms, mark_source, definition_hash, active"
    ") VALUES ("
    ":label_version, :horizon_ms, :settle_ms, :mark_source, :definition_hash, :active)"
)

_INSERT_ANCHOR = (
    "INSERT OR IGNORE INTO label_anchor ("
    "label_version, underlying, label_ts_ms, entry_price, entry_seq_global, "
    "entry_src_lag_ms, anchor_status"
    ") VALUES ("
    ":label_version, :underlying, :label_ts_ms, :entry_price, :entry_seq_global, "
    ":entry_src_lag_ms, :anchor_status)"
)

_INSERT_HORIZON = (
    "INSERT OR IGNORE INTO label_horizon ("
    "label_version, underlying, label_ts_ms, horizon_ms, return_bps, high_bps, "
    "low_bps, n_samples, last_price_ts_ms, status, reason"
    ") VALUES ("
    ":label_version, :underlying, :label_ts_ms, :horizon_ms, :return_bps, :high_bps, "
    ":low_bps, :n_samples, :last_price_ts_ms, :status, :reason)"
)

_INSERT_LATE = (
    "INSERT INTO label_late_updates ("
    "seq_global, underlying, label_ts_ms, event_ts_ms, payload"
    ") VALUES ("
    ":seq_global, :underlying, :label_ts_ms, :event_ts_ms, :payload)"
)


class LabelStore:
    def __init__(self, db_path: Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        self._conn.isolation_level = None  # autocommit (WAL)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA wal_autocheckpoint=1000")
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        cur = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if cur == 0:
            self._conn.executescript(_CREATE)
            self._conn.execute(f"PRAGMA user_version = {int(LABEL_SCHEMA_VERSION)}")
            self._conn.commit()
        elif cur != LABEL_SCHEMA_VERSION:
            raise RuntimeError(
                f"labels.sqlite3 schema_version={cur} != {LABEL_SCHEMA_VERSION}; "
                "migration required (not in Phase 7)"
            )

    # ── Manifest ──────────────────────────────────────────────────────────────
    def insert_manifests(
        self,
        label_version: int,
        horizons: Iterable[int],
        settle_ms: int,
        mark_source: str,
        definition_hash: str,
    ) -> None:
        rows = [
            {
                "label_version": int(label_version),
                "horizon_ms": int(h),
                "settle_ms": int(settle_ms),
                "mark_source": mark_source,
                "definition_hash": definition_hash,
                "active": 1,
            }
            for h in horizons
        ]
        with self._lock:
            self._conn.executemany(_INSERT_MANIFEST, rows)

    # ── Anchors (immutable once written) ──────────────────────────────────────
    def insert_anchors(self, rows: Iterable[Dict[str, Any]]) -> None:
        prepared = list(rows)
        if not prepared:
            return
        with self._lock:
            self._conn.executemany(_INSERT_ANCHOR, prepared)

    # ── Horizons (immutable once written) ─────────────────────────────────────
    def insert_horizons(self, rows: Iterable[Dict[str, Any]]) -> None:
        prepared = list(rows)
        if not prepared:
            return
        with self._lock:
            self._conn.executemany(_INSERT_HORIZON, prepared)

    # ── Late updates (append-only) ────────────────────────────────────────────
    def insert_late(self, rows: Iterable[Dict[str, Any]]) -> None:
        prepared = [
            {**r, "payload": r.get("payload")
             if isinstance(r.get("payload"), str) else json.dumps(r.get("payload") or {}, sort_keys=True)}
            for r in rows
        ]
        if not prepared:
            return
        with self._lock:
            self._conn.executemany(_INSERT_LATE, prepared)

    # ── Meta (tail watermark + convention) ────────────────────────────────────
    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO label_meta (key, value) VALUES (?, ?)",
                (key, value),
            )

    def get_meta(self, key: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM label_meta WHERE key = ?", (key,)
            ).fetchone()
        return row[0] if row else None

    # ── Stats / health ────────────────────────────────────────────────────────
    def stats(self) -> Dict[str, Any]:
        with self._lock:
            anchors = self._conn.execute("SELECT COUNT(*) FROM label_anchor").fetchone()[0]
            horizons = self._conn.execute("SELECT COUNT(*) FROM label_horizon").fetchone()[0]
            by_status = self._conn.execute(
                "SELECT status, COUNT(*) FROM label_horizon GROUP BY status ORDER BY status"
            ).fetchall()
            late = self._conn.execute("SELECT COUNT(*) FROM label_late_updates").fetchone()[0]
            dup_ignored = int(self.get_meta_unlocked("label_dup_ignored") or 0)
        return {
            "total_anchors": int(anchors),
            "total_horizons": int(horizons),
            "by_status": {k: int(n) for k, n in by_status},
            "late_updates": int(late),
            "dup_ignored": dup_ignored,
            "db_bytes": int(self._db_path.stat().st_size) if self._db_path.exists() else 0,
        }

    def get_meta_unlocked(self, key: str) -> Optional[str]:
        row = self._conn.execute(
            "SELECT value FROM label_meta WHERE key = ?", (key,)
        ).fetchone()
        return row[0] if row else None

    def health(self) -> Dict[str, Any]:
        with self._lock:
            quick_check = self._conn.execute("PRAGMA quick_check").fetchone()[0]
            journal_mode = self._conn.execute("PRAGMA journal_mode").fetchone()[0]
            user_version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        wal_path = Path(str(self._db_path) + "-wal")
        return {
            "quick_check": str(quick_check),
            "journal_mode": str(journal_mode),
            "user_version": int(user_version),
            "db_bytes": int(self._db_path.stat().st_size) if self._db_path.exists() else 0,
            "wal_bytes": int(wal_path.stat().st_size) if wal_path.exists() else 0,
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

    def __enter__(self) -> "LabelStore":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
