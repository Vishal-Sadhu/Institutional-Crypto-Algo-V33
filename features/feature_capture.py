"""Phase 6 — FeatureCapture: additive async coordinator for the feature store.

Tails the Phase 5 raw store through an INDEPENDENT read-only SQLite connection
(`raw_db_path`), never through `RawCapture._store`. Consumes only the documented
Phase 5 `events` schema (seq_global, event_ts_ms, ...). Does not touch adapters,
scoring, risk, execution, or the benchmark harness.

Default OFF (`V32_FEATURE_STORE=1` to enable).
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from diagnostics.types import env_flag, now_ms

from features.feature_builder import FeatureBuilder
from features.feature_manifest import MANIFEST
from features.feature_store import FeatureStore

logger = logging.getLogger(__name__)

_RAW_COLUMNS = [
    "schema_version", "seq_global", "exchange", "channel", "kind",
    "symbol", "underlying", "src_ts_kind", "source_ts_ms",
    "ingest_ts_ms", "ingest_mono_ms", "event_ts_ms", "src_lag_ms",
    "seq_id", "alias_group", "is_possible_alias", "payload",
]

_POLL_S = 1.0
_BATCH = 5000
_RAW_SCHEMA_VERSION = 1


class FeatureCapture:
    def __init__(self, datasets_dir: Path, raw_db_path: Path, clock: Any = None) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "features.sqlite3"
        self.raw_db_path = Path(raw_db_path)
        self._clock = clock
        self._store = FeatureStore(self.db_path)
        self._store.insert_manifests(MANIFEST)
        self._builder = FeatureBuilder()
        self._raw_conn: Optional[sqlite3.Connection] = None
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._last_seq = 0
        self._last_event_ts = 0.0
        self.rows_written = 0
        self.late_rows_written = 0
        self.tail_lag_ms = 0.0
        self.max_backlog = 0
        self.write_errors = 0
        self._latest_lock = threading.Lock()
        self._latest: Dict[Tuple[str, str], Dict[str, Any]] = {}

    @staticmethod
    def enabled() -> bool:
        return env_flag("V32_FEATURE_STORE", False)

    def _open_raw_ro(self) -> sqlite3.Connection:
        uri = self.raw_db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
        conn.execute("PRAGMA query_only=ON")
        conn.row_factory = sqlite3.Row
        return conn

    def _load_meta(self) -> int:
        v = self._store.get_meta("last_seq_global")
        return int(v) if v else 0

    def _persist_meta(self) -> None:
        self._store.set_meta("last_seq_global", str(self._last_seq))

    def _write(self, snaps: List[Dict[str, Any]], late: List[Dict[str, Any]]) -> None:
        if snaps:
            self._store.insert_snapshots(snaps)
            self.rows_written += len(snaps)
            with self._latest_lock:
                for s in snaps:
                    u = str(s.get("underlying") or "")
                    k = str(s.get("feature_key") or "")
                    if not u or not k:
                        continue
                    self._latest[(u, k)] = {
                        "feature_key": k,
                        "underlying": u,
                        "bucket_ts_ms": s.get("bucket_ts_ms"),
                        "value": s.get("value"),
                        "status": s.get("status"),
                        "status_reason": s.get("status_reason") or "",
                    }
        if late:
            self._store.insert_late(late)
            self.late_rows_written += len(late)
        self._store.insert_seen(self._builder.seen_keys())

    def latest_snapshots(self, underlying: str) -> Dict[str, Dict[str, Any]]:
        """Closed-bucket cache for SHADOW observability. Not a scorer input."""
        with self._latest_lock:
            return {
                k: dict(row)
                for (u, k), row in self._latest.items()
                if u == underlying
            }

    async def _tail_once(self) -> None:
        if self._raw_conn is None:
            self._raw_conn = self._open_raw_ro()
        cur = self._raw_conn.execute(
            f"SELECT {', '.join(_RAW_COLUMNS)} FROM events "
            "WHERE seq_global > ? ORDER BY seq_global ASC LIMIT ?",
            (self._last_seq, _BATCH),
        )
        rows = [dict(r) for r in cur.fetchall()]
        if not rows:
            self.tail_lag_ms = round(now_ms(self._clock) - self._last_event_ts, 3) if self._last_event_ts else 0.0
            return
        self.max_backlog = max(self.max_backlog, len(rows))
        snaps, late = self._builder.consume(rows)
        self._write(snaps, late)
        self._last_seq = int(rows[-1]["seq_global"])
        self._last_event_ts = max(float(r["event_ts_ms"] or 0.0) for r in rows)
        self.tail_lag_ms = round(now_ms(self._clock) - self._last_event_ts, 3)
        self._persist_meta()

    def _flush(self) -> None:
        # Close trailing buckets only up to the DATA watermark (last consumed
        # event_ts_ms), never wall clock. Using wall clock here would advance
        # the open bucket past the still-unconsumed backlog and misclassify
        # those events as "late" (and pre-close their buckets as MISSING).
        snaps, late = self._builder.consume([], flush_ts=self._builder.watermark())
        self._write(snaps, late)

    def _flush_final(self) -> None:
        # Final drain at shutdown: force-close the trailing open buckets with
        # wall clock so the last in-flight bucket is materialized.
        snaps, late = self._builder.consume([], flush_ts=now_ms(self._clock))
        self._write(snaps, late)

    async def _loop(self) -> None:
        while self._running:
            try:
                await self._tail_once()
                self._flush()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.write_errors += 1
                logger.error("feature store loop error: %s", exc)
            await asyncio.sleep(_POLL_S)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._raw_conn = self._open_raw_ro()
        uv = self._raw_conn.execute("PRAGMA user_version").fetchone()[0]
        if uv != _RAW_SCHEMA_VERSION:
            logger.error(
                "feature store raw schema user_version=%s != %s (unexpected)",
                uv, _RAW_SCHEMA_VERSION,
            )
        self._last_seq = self._load_meta()
        self._task = asyncio.create_task(self._loop(), name="feature:loop")
        logger.info(
            "Feature store STARTED db=%s raw=%s last_seq=%d",
            self.db_path, self.raw_db_path, self._last_seq,
        )

    async def shutdown(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        try:
            await self._tail_once()
            self._flush_final()
        except Exception as exc:
            logger.debug("feature store final drain: %s", exc)
        if self._raw_conn is not None:
            try:
                self._raw_conn.close()
            except Exception:
                pass
            self._raw_conn = None
        self._store.close()
        logger.info(
            "Feature store STOPPED rows=%d late=%d errors=%d lag_ms=%.1f",
            self.rows_written, self.late_rows_written, self.write_errors, self.tail_lag_ms,
        )

    def stats(self) -> Dict[str, Any]:
        s = self._store.stats()
        s["rows_written"] = self.rows_written
        s["late_rows_written"] = self.late_rows_written
        s["tail_lag_ms"] = self.tail_lag_ms
        s["max_backlog"] = self.max_backlog
        s["write_errors"] = self.write_errors
        return s
