"""Phase 6 — SQLite feature store.

Append-oriented storage for materialized feature rows. Mirrors the Phase 5
RawEventStore durability posture (WAL, single writer, thread-guarded).

Invariants:
  * Closed feature buckets are IMMUTABLE: `feature_snapshot` rows are written
    with INSERT OR IGNORE (first write wins) and are never updated in place.
  * Late-arriving raw events are written ONLY to `feature_late_updates`.
  * Feature versioning lives in `feature_manifest`; a redefinition is a NEW
    feature_version, never an in-place edit.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

FEATURE_SCHEMA_VERSION = 1

_CREATE = """
CREATE TABLE IF NOT EXISTS feature_manifest (
  feature_key     TEXT NOT NULL,
  feature_version INTEGER NOT NULL,
  grid_ms         INTEGER NOT NULL,
  ttl_ms          INTEGER NOT NULL,
  precedence      TEXT NOT NULL,
  sources         TEXT NOT NULL,
  definition_hash TEXT NOT NULL,
  active          INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (feature_key, feature_version)
);
CREATE TABLE IF NOT EXISTS feature_snapshot (
  feature_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  feature_key     TEXT NOT NULL,
  feature_version INTEGER NOT NULL,
  underlying      TEXT NOT NULL,
  exchange        TEXT NOT NULL,
  bucket_ts_ms    REAL NOT NULL,
  event_ts_ms     REAL NOT NULL,
  seq_global      INTEGER NOT NULL,
  value           REAL,
  value_text      TEXT,
  status          TEXT NOT NULL,
  status_reason   TEXT NOT NULL,
  src_lag_ms      REAL,
  source_ts_ms    REAL,
  payload         TEXT NOT NULL,
  updated_by_seq  INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_fs_bucket
  ON feature_snapshot (feature_key, feature_version, underlying, bucket_ts_ms);
CREATE INDEX IF NOT EXISTS idx_fs_key
  ON feature_snapshot (feature_key, feature_version, underlying, bucket_ts_ms);
CREATE INDEX IF NOT EXISTS idx_fs_seq ON feature_snapshot (seq_global);
CREATE TABLE IF NOT EXISTS feature_late_updates (
  seq_global    INTEGER NOT NULL,
  feature_key   TEXT NOT NULL,
  underlying    TEXT NOT NULL,
  target_bucket REAL NOT NULL,
  event_ts_ms   REAL NOT NULL,
  payload       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_late_seq ON feature_late_updates (seq_global);
CREATE TABLE IF NOT EXISTS feature_seen_keys (
  feature_key  TEXT NOT NULL,
  underlying   TEXT NOT NULL,
  PRIMARY KEY (feature_key, underlying)
);
CREATE TABLE IF NOT EXISTS feature_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""

_INSERT_SNAP = (
    "INSERT OR IGNORE INTO feature_snapshot ("
    "feature_key, feature_version, underlying, exchange, bucket_ts_ms, event_ts_ms, "
    "seq_global, value, value_text, status, status_reason, src_lag_ms, source_ts_ms, "
    "payload, updated_by_seq) VALUES ("
    ":feature_key, :feature_version, :underlying, :exchange, :bucket_ts_ms, :event_ts_ms, "
    ":seq_global, :value, :value_text, :status, :status_reason, :src_lag_ms, :source_ts_ms, "
    ":payload, :updated_by_seq)"
)

_INSERT_MANIFEST = (
    "INSERT OR IGNORE INTO feature_manifest ("
    "feature_key, feature_version, grid_ms, ttl_ms, precedence, sources, "
    "definition_hash, active) VALUES ("
    ":feature_key, :feature_version, :grid_ms, :ttl_ms, :precedence, :sources, "
    ":definition_hash, :active)"
)

_INSERT_LATE = (
    "INSERT INTO feature_late_updates ("
    "seq_global, feature_key, underlying, target_bucket, event_ts_ms, payload) VALUES ("
    ":seq_global, :feature_key, :underlying, :target_bucket, :event_ts_ms, :payload)"
)

_INSERT_SEEN = (
    "INSERT OR IGNORE INTO feature_seen_keys (feature_key, underlying) VALUES (?, ?)"
)


class FeatureStore:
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
            self._conn.execute(f"PRAGMA user_version = {int(FEATURE_SCHEMA_VERSION)}")
            self._conn.commit()
        elif cur != FEATURE_SCHEMA_VERSION:
            raise RuntimeError(
                f"features.sqlite3 schema_version={cur} != {FEATURE_SCHEMA_VERSION}; "
                "migration required"
            )

    # ── Manifest ──────────────────────────────────────────────────────────────
    def insert_manifests(self, specs: Iterable[Any]) -> None:
        rows = [
            {
                "feature_key": s.feature_key,
                "feature_version": s.feature_version,
                "grid_ms": int(s.grid_ms),
                "ttl_ms": int(s.ttl_ms),
                "precedence": s.precedence,
                "sources": json.dumps(list(s.sources), sort_keys=True),
                "definition_hash": s.definition_hash,
                "active": int(bool(s.active)),
            }
            for s in specs
        ]
        with self._lock:
            self._conn.executemany(_INSERT_MANIFEST, rows)

    # ── Snapshots (immutable once written) ───────────────────────────────────
    def insert_snapshots(self, rows: Iterable[Dict[str, Any]]) -> None:
        prepared = [
            {**r, "payload": json.dumps(r.get("payload") or {}, sort_keys=True)}
            for r in rows
        ]
        if not prepared:
            return
        with self._lock:
            self._conn.executemany(_INSERT_SNAP, prepared)

    # ── Late updates (append-only) ───────────────────────────────────────────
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

    # ── Seen keys ────────────────────────────────────────────────────────────
    def insert_seen(self, seen: Iterable[Any]) -> None:
        pairs = [(fk, underlying) for fk, underlying in seen]
        if not pairs:
            return
        with self._lock:
            self._conn.executemany(_INSERT_SEEN, pairs)

    # ── Meta (tail watermark) ────────────────────────────────────────────────
    def set_meta(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO feature_meta (key, value) VALUES (?, ?)",
                (key, value),
            )

    def get_meta(self, key: str) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM feature_meta WHERE key = ?", (key,)
            ).fetchone()
        return row[0] if row else None

    # ── Stats / health ───────────────────────────────────────────────────────
    def stats(self) -> Dict[str, Any]:
        with self._lock:
            total = self._conn.execute(
                "SELECT COUNT(*) FROM feature_snapshot"
            ).fetchone()[0]
            by_feature = self._conn.execute(
                "SELECT feature_key, COUNT(*) FROM feature_snapshot "
                "GROUP BY feature_key ORDER BY feature_key"
            ).fetchall()
            by_status = self._conn.execute(
                "SELECT status, COUNT(*) FROM feature_snapshot "
                "GROUP BY status ORDER BY status"
            ).fetchall()
            late = self._conn.execute(
                "SELECT COUNT(*) FROM feature_late_updates"
            ).fetchone()[0]
        return {
            "total_snapshots": int(total),
            "by_feature": {k: int(n) for k, n in by_feature},
            "by_status": {k: int(n) for k, n in by_status},
            "late_updates": int(late),
            "db_bytes": int(self._db_path.stat().st_size) if self._db_path.exists() else 0,
        }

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

    def __enter__(self) -> "FeatureStore":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
