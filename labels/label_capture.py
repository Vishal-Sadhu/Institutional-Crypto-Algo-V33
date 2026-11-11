"""Phase 7 — LabelCapture: additive async coordinator for the delayed label store.

Tails the Phase 5 raw store through an INDEPENDENT read-only SQLite connection
(`raw_db_path`), never through `RawCapture._store`. Consumes only the documented
Phase 5 `events` schema. Does not touch adapters, scoring, risk, execution, or
the benchmark harness.

Default OFF (`V32_LABEL_STORE=1` to enable). Requires the Phase 5 raw store.

Finalization is driven ONLY by the raw data watermark (max consumed
`event_ts_ms`), never wall clock. A label is emitted once, and only once the
watermark has advanced past `label_ts + max_horizon + settle`.
"""
from __future__ import annotations

import asyncio
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from diagnostics.types import env_flag, now_ms

from labels.label_builder import LabelBuilder
from labels.label_manifest import (
    HORIZONS_MS,
    LABEL_VERSION,
    MARK_SOURCE,
    MFE_MAE_CONVENTION,
    SETTLE_MS,
    definition_hash,
)
from labels.label_store import LabelStore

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


class LabelCapture:
    def __init__(self, datasets_dir: Path, raw_db_path: Path, clock: Any = None) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "labels.sqlite3"
        self.raw_db_path = Path(raw_db_path)
        self._clock = clock
        self._store = LabelStore(self.db_path)
        self._store.insert_manifests(
            LABEL_VERSION, HORIZONS_MS, SETTLE_MS, MARK_SOURCE, definition_hash()
        )
        self._store.set_meta("mfe_mae_convention", MFE_MAE_CONVENTION)
        self._builder = LabelBuilder()
        self._raw_conn: Optional[sqlite3.Connection] = None
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._last_seq = 0
        self._last_event_ts = 0.0
        self.anchors_written = 0
        self.horizons_written = 0
        self.late_rows_written = 0
        self.dup_ignored = 0
        self.tail_lag_ms = 0.0
        self.max_backlog = 0
        self.write_errors = 0

    @staticmethod
    def enabled() -> bool:
        return env_flag("V32_LABEL_STORE", False)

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
        self._store.set_meta("data_watermark_ms", str(self._builder.watermark()))

    def _write(
        self,
        anchors: List[Dict[str, Any]],
        horizons: List[Dict[str, Any]],
        late: List[Dict[str, Any]],
    ) -> None:
        if anchors:
            before = self._store.stats()["total_anchors"]
            self._store.insert_anchors(anchors)
            self.anchors_written += len(anchors)
            self.dup_ignored += max(0, len(anchors) - (self._store.stats()["total_anchors"] - before))
        if horizons:
            self._store.insert_horizons(horizons)
            self.horizons_written += len(horizons)
        if late:
            self._store.insert_late(late)
            self.late_rows_written += len(late)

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
        anchors, horizons, late = self._builder.consume(rows)
        self._write(anchors, horizons, late)
        self._last_seq = int(rows[-1]["seq_global"])
        self._last_event_ts = max(float(r["event_ts_ms"] or 0.0) for r in rows)
        self.tail_lag_ms = round(now_ms(self._clock) - self._last_event_ts, 3)
        self._persist_meta()

    def _flush(self) -> None:
        # Finalize only up to the DATA watermark (never wall clock).
        anchors, horizons, late = self._builder.consume([], flush_ts=self._builder.watermark())
        self._write(anchors, horizons, late)

    async def _loop(self) -> None:
        while self._running:
            try:
                await self._tail_once()
                self._flush()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.write_errors += 1
                logger.error("label store loop error: %s", exc)
            await asyncio.sleep(_POLL_S)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._raw_conn = self._open_raw_ro()
        uv = self._raw_conn.execute("PRAGMA user_version").fetchone()[0]
        if uv != _RAW_SCHEMA_VERSION:
            logger.error(
                "label store raw schema user_version=%s != %s (unexpected)",
                uv, _RAW_SCHEMA_VERSION,
            )
        self._last_seq = self._load_meta()
        self._task = asyncio.create_task(self._loop(), name="label:loop")
        logger.info(
            "Label store STARTED db=%s raw=%s last_seq=%d",
            self.db_path, self.raw_db_path, self._last_seq,
        )

    async def shutdown(self) -> None:
        # No wall-clock final flush: trailing anchors whose full window has not
        # elapsed remain un-finalized (delayed availability, fail-closed).
        if not self._running:
            return
        self._running = False
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        try:
            await self._tail_once()
            self._flush()
        except Exception as exc:
            logger.debug("label store final drain: %s", exc)
        if self._raw_conn is not None:
            try:
                self._raw_conn.close()
            except Exception:
                pass
            self._raw_conn = None
        self._store.close()
        logger.info(
            "Label store STOPPED anchors=%d horizons=%d late=%d errors=%d lag_ms=%.1f",
            self.anchors_written, self.horizons_written, self.late_rows_written,
            self.write_errors, self.tail_lag_ms,
        )

    def stats(self) -> Dict[str, Any]:
        s = self._store.stats()
        s["anchors_written"] = self.anchors_written
        s["horizons_written"] = self.horizons_written
        s["late_rows_written"] = self.late_rows_written
        s["tail_lag_ms"] = self.tail_lag_ms
        s["max_backlog"] = self.max_backlog
        s["write_errors"] = self.write_errors
        return s
