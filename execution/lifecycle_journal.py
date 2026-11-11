"""Failure-isolated PAPER trade lifecycle journal.

Disabled unless ``V33_LIFECYCLE=1``. Producers only perform non-blocking queue
operations; SQLite work happens on one dedicated writer thread.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

EVENT_TYPES = frozenset({
    "SIGNAL_LINKED", "SUBMITTED", "PARTIAL_FILL", "FILLED", "OPENED",
    "REJECTED", "CLOSED",
})
EXIT_SOURCES = frozenset({
    "PAPER_BROKER_FILL", "TICKER_ESTIMATE", "ENTRY_FALLBACK", "UNAVAILABLE",
})


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class LifecycleEvent:
    trade_id: str
    event_type: str
    event_ts_ms: int = field(default_factory=_now_ms)
    event_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    fill_sequence: Optional[int] = None
    symbol: Optional[str] = None
    instrument: Optional[str] = None
    instrument_type: Optional[str] = None
    side: Optional[str] = None
    size: Optional[float] = None
    entry_price: Optional[float] = None
    fill_price: Optional[float] = None
    exit_price: Optional[float] = None
    entry_ts_ms: Optional[int] = None
    fill_ts_ms: Optional[int] = None
    exit_ts_ms: Optional[int] = None
    exit_reason: Optional[str] = None
    exit_price_source: Optional[str] = None
    gross_pnl_usd: Optional[float] = None
    entry_fee_usd: Optional[float] = None
    exit_fee_usd: Optional[float] = None
    slippage_usd: Optional[float] = None
    total_cost_usd: Optional[float] = None
    net_pnl_usd: Optional[float] = None
    risk_usd: Optional[float] = None
    r_multiple: Optional[float] = None
    mae_usd: Optional[float] = None
    mfe_usd: Optional[float] = None
    score: Optional[float] = None
    bias: Optional[str] = None
    regime: Optional[str] = None
    decision: Optional[str] = None
    reason: Optional[str] = None
    order_id: Optional[str] = None
    extra_json: str = "{}"


_COLUMNS = tuple(LifecycleEvent.__dataclass_fields__)
_INSERT = (
    f"INSERT OR IGNORE INTO lifecycle_events ({','.join(_COLUMNS)}) "
    f"VALUES ({','.join(':'+c for c in _COLUMNS)})"
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS lifecycle_meta (
    key TEXT PRIMARY KEY, value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS lifecycle_events (
    trade_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    event_ts_ms INTEGER NOT NULL,
    event_id TEXT PRIMARY KEY,
    fill_sequence INTEGER,
    symbol TEXT, instrument TEXT, instrument_type TEXT, side TEXT, size REAL,
    entry_price REAL, fill_price REAL, exit_price REAL,
    entry_ts_ms INTEGER, fill_ts_ms INTEGER, exit_ts_ms INTEGER,
    exit_reason TEXT, exit_price_source TEXT,
    gross_pnl_usd REAL, entry_fee_usd REAL, exit_fee_usd REAL,
    slippage_usd REAL, total_cost_usd REAL, net_pnl_usd REAL,
    risk_usd REAL, r_multiple REAL, mae_usd REAL, mfe_usd REAL,
    score REAL, bias TEXT, regime TEXT, decision TEXT, reason TEXT,
    order_id TEXT, extra_json TEXT NOT NULL DEFAULT '{}'
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_lifecycle_single_event
ON lifecycle_events(trade_id, event_type)
WHERE event_type IN ('SIGNAL_LINKED','SUBMITTED','OPENED','REJECTED','CLOSED');
CREATE UNIQUE INDEX IF NOT EXISTS uq_lifecycle_fill
ON lifecycle_events(trade_id, event_type, fill_sequence)
WHERE event_type IN ('PARTIAL_FILL','FILLED');
CREATE INDEX IF NOT EXISTS ix_lifecycle_trade_time
ON lifecycle_events(trade_id, event_ts_ms);
CREATE INDEX IF NOT EXISTS ix_lifecycle_symbol_time
ON lifecycle_events(symbol, event_ts_ms);
"""


class LifecycleJournal:
    """Non-blocking producer API backed by one SQLite writer thread."""

    _STOP = object()

    def __init__(
        self,
        datasets_dir: Path,
        *,
        enabled: Optional[bool] = None,
        capacity: int = 4096,
        batch_size: int = 64,
    ) -> None:
        self.enabled = (
            os.environ.get("V33_LIFECYCLE", "0").strip() == "1"
            if enabled is None else bool(enabled)
        )
        self.db_path = Path(datasets_dir) / "trade_lifecycle.sqlite3"
        self.queue_full_drops = 0
        self.sqlite_error_drops = 0
        self.shutdown_drops = 0
        self._warn_at = 0.0
        self._batch_size = max(1, int(batch_size))
        self._queue: Optional[queue.Queue[Any]] = None
        self._thread: Optional[threading.Thread] = None
        self._ready = threading.Event()
        self._closed = False
        self._startup_error: Optional[BaseException] = None
        if not self.enabled:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._queue = queue.Queue(maxsize=max(1, int(capacity)))
        self._thread = threading.Thread(
            target=self._writer_main, name="v33-lifecycle-writer", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=5.0)
        if self._startup_error is not None or not self._ready.is_set():
            self.enabled = False
            logger.warning("Lifecycle journal disabled: %s", self._startup_error or "startup timeout")

    @staticmethod
    def new_trade_id() -> str:
        return uuid.uuid4().hex

    def emit(self, event_type: str, trade_id: str, **values: Any) -> bool:
        if not self.enabled or self._closed or self._queue is None:
            return False
        try:
            if event_type not in EVENT_TYPES:
                raise ValueError(f"unknown lifecycle event: {event_type}")
            source = values.get("exit_price_source")
            if source is not None and source not in EXIT_SOURCES:
                raise ValueError(f"unknown exit price source: {source}")
            payload = values.pop("extra", None)
            if payload is not None:
                values["extra_json"] = json.dumps(payload, separators=(",", ":"), default=str)
            event = LifecycleEvent(trade_id=trade_id, event_type=event_type, **values)
            self._queue.put_nowait(event)
            return True
        except queue.Full:
            self.queue_full_drops += 1
            self._warn("queue full", self.queue_full_drops)
        except Exception as exc:
            self.queue_full_drops += 1
            self._warn(f"event rejected: {exc}", self.queue_full_drops)
        return False

    def flush(self, timeout_s: float = 5.0) -> bool:
        if not self.enabled or self._closed or self._queue is None:
            return True
        done = threading.Event()
        try:
            self._queue.put(("BARRIER", done), timeout=max(0.0, timeout_s))
        except queue.Full:
            return False
        return done.wait(timeout=max(0.0, timeout_s))

    def close(self, timeout_s: float = 10.0) -> bool:
        if not self.enabled or self._closed:
            return True
        self._closed = True
        q, thread = self._queue, self._thread
        if q is None or thread is None:
            return True
        try:
            q.put(self._STOP, timeout=max(0.0, timeout_s))
        except queue.Full:
            self.shutdown_drops += q.qsize()
            return False
        thread.join(timeout=max(0.0, timeout_s))
        return not thread.is_alive()

    def snapshot(self, destination: Path) -> bool:
        """Create a consistent online backup after flushing queued events."""
        if not self.enabled or not self.flush(10.0):
            return False
        try:
            destination = Path(destination)
            destination.parent.mkdir(parents=True, exist_ok=True)
            src = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, timeout=5.0)
            dst = sqlite3.connect(str(destination), timeout=5.0)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            return True
        except Exception as exc:
            logger.warning("Lifecycle snapshot failed: %s", exc)
            return False

    def _writer_main(self) -> None:
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(str(self.db_path), timeout=5.0)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA wal_autocheckpoint=1000")
            conn.executescript(_SCHEMA)
            conn.execute("INSERT OR IGNORE INTO lifecycle_meta VALUES ('schema_version','1')")
            conn.execute("INSERT OR IGNORE INTO lifecycle_meta VALUES ('created_at_ms',?)", (str(_now_ms()),))
            conn.commit()
        except BaseException as exc:
            self._startup_error = exc
            self._ready.set()
            if conn is not None:
                conn.close()
            return
        self._ready.set()
        batch: list[LifecycleEvent] = []
        assert self._queue is not None
        while True:
            item = self._queue.get()
            if item is self._STOP:
                self._write_batch(conn, batch)
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.close()
                return
            if isinstance(item, tuple) and item and item[0] == "BARRIER":
                self._write_batch(conn, batch)
                batch.clear()
                item[1].set()
                continue
            batch.append(item)
            if len(batch) >= self._batch_size or self._queue.empty():
                self._write_batch(conn, batch)
                batch.clear()

    def _write_batch(self, conn: sqlite3.Connection, batch: list[LifecycleEvent]) -> None:
        if not batch:
            return
        try:
            conn.executemany(_INSERT, [asdict(event) for event in batch])
            conn.commit()
        except Exception as exc:
            conn.rollback()
            self.sqlite_error_drops += len(batch)
            self._warn(f"SQLite write failed: {exc}", self.sqlite_error_drops)

    def _warn(self, reason: str, count: int) -> None:
        now = time.monotonic()
        if now >= self._warn_at:
            logger.warning("Lifecycle journal %s; dropped=%d", reason, count)
            self._warn_at = now + 5.0
