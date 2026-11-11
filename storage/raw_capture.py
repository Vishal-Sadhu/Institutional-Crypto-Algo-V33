"""
Phase 5 — RawCapture: additive/passive async capture coordinator.

Subscribes to the public `on_*` callbacks of the Delta and Deribit adapters
and writes normalized events to the RawEventStore. Never touches adapter
internals, WebSocket loops, scoring, risk, routing, or execution.

Lossless Delta dedup mandate:
  * Delta trade aliases (same venue print emitted under multiple symbols by
    the adapter's `_store_keys` alias mapping) are PRESERVED, never dropped,
    and TAGGED with `alias_group` + `is_possible_alias`.
  * Grouping is keyed on (price, amount, side, notional, ts_ms) and requires
    >= 2 DISTINCT symbols — so genuine identical prints on the SAME symbol
    are never suppressed, and no time-window heuristic is used to drop rows.
  * Deribit trades carry a venue source identity (`trade_id`); duplicate
    `trade_id` re-deliveries (reconnect replay) are de-duplicated to avoid
    store-induced duplicates. Missing-count is NEVER fabricated.

Gap detection is liveness-based only (no integer-continuity assumption):
  * A `kind='gap'` marker is emitted when a channel/symbol goes silent longer
    than its TTL. The marker records duration, never a fabricated count.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from diagnostics.types import env_flag, now_ms
from storage.event_normalizer import (
    normalize_funding,
    normalize_liquidation,
    normalize_oi,
    normalize_options,
    normalize_orderbook,
    normalize_ticker,
    normalize_trade,
    underlying_for,
)
from storage.raw_event_store import SCHEMA_VERSION
from storage.shard_writer import ShardWriter

logger = logging.getLogger(__name__)

_STOP = object()

# Liveness TTLs (ms) for gap detection. Conservative; no fabricated counts.
GAP_TTL_MS = {
    "trade": 60_000,
    "ticker": 10_000,
    "orderbook": 10_000,
    "liquidation": 300_000,
    "options": 60_000,
    "funding": 60_000,
    "oi": 60_000,
}

DELTA_ALIAS_WINDOW_S = 0.025   # debounce window to group a Delta alias burst
GAP_CHECK_S = 5.0
SNAPSHOT_POLL_S = 25.0
DERIBIT_DEDUP_MAXLEN = 100_000
QUEUE_MAXSIZE = 8_000
QUEUE_WARN_DEPTH = 6_000
QUEUE_POLICY = "BOUNDED_DROP_ON_FULL"
_WARN_INTERVAL_S = 5.0

# (exchange, symbol) pairs polled for funding/OI snapshots via getters.
_POLL_SYMBOLS: Tuple[Tuple[str, str], ...] = (
    ("delta", "BTCUSDT"),
    ("delta", "ETHUSDT"),
    ("deribit", "BTC-PERPETUAL"),
    ("deribit", "ETH-PERPETUAL"),
)


class RawCapture:
    is_sharded = True

    def __init__(
        self,
        datasets_dir: Path,
        *,
        delta: Any = None,
        deribit: Any = None,
        clock: Any = None,
        queue_warn_depth: int = QUEUE_WARN_DEPTH,
        queue_maxsize: Optional[int] = None,
        shard_writer: Any = None,
    ) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "raw_spool"
        self._store = shard_writer or ShardWriter(self.db_path)
        self._delta = delta
        self._deribit = deribit
        self._clock = clock
        self._queue_warn_depth = int(queue_warn_depth)
        self.events_enqueued = 0
        self.events_dropped = 0

        configured_max = queue_maxsize
        if configured_max is None:
            try:
                configured_max = int(os.environ.get("V33_RAW_QUEUE_MAXSIZE", QUEUE_MAXSIZE))
            except ValueError:
                configured_max = QUEUE_MAXSIZE
        self._queue: asyncio.Queue = asyncio.Queue(maxsize=max(1, configured_max))
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="raw-shard")
        self._storage_available = False
        self._running = False
        self._writer_task: Optional[asyncio.Task] = None
        self._watchdog_task: Optional[asyncio.Task] = None
        self._poller_task: Optional[asyncio.Task] = None

        # Metrics
        self.rows_written = 0
        self.write_errors = 0
        self.duplicates_dropped = 0
        self.max_queue_depth = 0
        self._started_mono: Optional[float] = None

        # Liveness gap tracking
        self._last_event_mono: Dict[Tuple[str, str, str], float] = {}
        self._gap_open: Dict[Tuple[str, str, str], bool] = {}

        # Delta alias grouping (lossless)
        self._delta_batch: List[Dict[str, Any]] = []
        self._delta_flush_task: Optional[asyncio.Task] = None
        self._alias_counter = 0

        self._norm_warn_mono = 0.0
        self._queue_warn_mono = 0.0

        # Deribit trade dedup on venue source identity (trade_id)
        self._deribit_seen: "OrderedDict[Tuple[str, str], None]" = OrderedDict()

    @staticmethod
    def enabled() -> bool:
        return env_flag("V32_RAW_STORE", False)

    # ── Registration ──────────────────────────────────────────────────────────
    def register_callbacks(self, delta: Any, deribit: Any) -> None:
        delta.on_trade(self.on_delta_trade)
        delta.on_ticker(self.on_delta_ticker)
        delta.on_orderbook(self.on_delta_orderbook)
        delta.on_liquidation(self.on_delta_liquidation)
        deribit.on_trade(self.on_deribit_trade)
        deribit.on_ticker(self.on_deribit_ticker)
        deribit.on_orderbook(self.on_deribit_orderbook)
        deribit.on_liquidation(self.on_deribit_liquidation)
        deribit.on_options(self.on_deribit_options)

    # ── Stamping / enqueue ────────────────────────────────────────────────────
    def _stamp(self, ev: Dict[str, Any]) -> Dict[str, Any]:
        ingest_ts = now_ms(self._clock)
        ingest_mono = time.monotonic() * 1000.0
        out = dict(ev)
        out["schema_version"] = SCHEMA_VERSION
        out["ingest_ts_ms"] = ingest_ts
        out["ingest_mono_ms"] = ingest_mono
        out["event_ts_ms"] = ingest_ts   # Phase 5 canonical = ingest time
        src = out.get("source_ts_ms")
        out["src_lag_ms"] = round(ingest_ts - src, 3) if src is not None else None
        out.setdefault("alias_group", None)
        out.setdefault("is_possible_alias", 0)
        return out

    def _warn_limited(self, attr: str, msg: str, *args: Any) -> None:
        now = time.monotonic()
        last = float(getattr(self, attr, 0.0) or 0.0)
        if now - last >= _WARN_INTERVAL_S:
            setattr(self, attr, now)
            logger.warning(msg, *args)
        else:
            logger.debug(msg, *args)

    def _enqueue(self, ev: Dict[str, Any]) -> None:
        try:
            self._queue.put_nowait(ev)
        except asyncio.QueueFull:
            self.events_dropped += 1
            self._warn_limited(
                "_queue_warn_mono",
                "raw capture queue FULL depth=%d; event dropped; PAPER unaffected",
                self._queue.qsize(),
            )
            return
        self.events_enqueued += 1
        depth = self._queue.qsize()
        if depth > self.max_queue_depth:
            self.max_queue_depth = depth
        if depth >= self._queue_warn_depth:
            self._warn_limited(
                "_queue_warn_mono",
                "raw capture queue depth=%d policy=%s",
                depth,
                QUEUE_POLICY,
            )

    def _submit_event(self, ev: Dict[str, Any]) -> None:
        stamped = self._stamp(ev)
        self._enqueue(stamped)
        key = (stamped["exchange"], stamped["channel"], stamped["symbol"])
        self._last_event_mono[key] = stamped["ingest_mono_ms"]
        self._gap_open[key] = False

    def _submit_gap(self, ev: Dict[str, Any]) -> None:
        self._enqueue(self._stamp(ev))

    def _guard(self, fn, *args: Any, **kwargs: Any) -> None:
        try:
            self._submit_event(fn(*args, **kwargs))
        except Exception as exc:
            self._warn_limited(
                "_norm_warn_mono",
                "raw store normalize/submit failed: %s",
                exc,
            )

    # ── Delta trades: lossless alias tagging ─────────────────────────────────
    @staticmethod
    def _delta_fingerprint(payload: Dict[str, Any]) -> str:
        return (
            f"{payload.get('price')!r}|{payload.get('amount')!r}|{payload.get('side')!r}"
            f"|{payload.get('notional')!r}|{payload.get('ts_ms')!r}"
        )

    async def on_delta_trade(self, trade: Any) -> None:
        try:
            ev = normalize_trade(trade)
        except Exception as exc:
            self._warn_limited(
                "_norm_warn_mono",
                "raw store delta trade normalize failed: %s",
                exc,
            )
            return
        self._delta_batch.append(ev)
        if self._delta_flush_task is not None and not self._delta_flush_task.done():
            self._delta_flush_task.cancel()
        self._delta_flush_task = asyncio.create_task(self._flush_delta_batch())

    async def _flush_delta_batch(self) -> None:
        try:
            await asyncio.sleep(DELTA_ALIAS_WINDOW_S)
        except asyncio.CancelledError:
            return  # a newer trade rescheduled the flush
        batch = self._delta_batch
        self._delta_batch = []
        self._flush_delta(batch)

    def _flush_delta(self, batch: List[Dict[str, Any]]) -> None:
        if not batch:
            return
        groups: Dict[str, List[Dict[str, Any]]] = {}
        order: List[Tuple[str, Dict[str, Any]]] = []
        for ev in batch:
            payload = json.loads(ev["payload"])
            fp = self._delta_fingerprint(payload)
            groups.setdefault(fp, []).append(ev)
            order.append((fp, ev))
        for fp, evs in groups.items():
            symbols = {e["symbol"] for e in evs}
            if len(evs) >= 2 and len(symbols) >= 2:
                self._alias_counter += 1
                gid = f"dlt-{self._alias_counter}"
                for e in evs:
                    e["alias_group"] = gid
                    e["is_possible_alias"] = 1
        for _fp, ev in order:
            self._submit_event(ev)

    # ── Deribit trades: source-identity dedup ────────────────────────────────
    def _dedup_deribit(self, key: Tuple[str, str]) -> bool:
        """True if key is new (insert), False if already seen (skip)."""
        if key in self._deribit_seen:
            return False
        self._deribit_seen[key] = None
        if len(self._deribit_seen) > DERIBIT_DEDUP_MAXLEN:
            self._deribit_seen.popitem(last=False)
        return True

    async def on_deribit_trade(self, trade: Any) -> None:
        try:
            ev = normalize_trade(trade)
        except Exception as exc:
            self._warn_limited(
                "_norm_warn_mono",
                "raw store deribit trade normalize failed: %s",
                exc,
            )
            return
        tid = ev.get("seq_id") or ""
        sym = ev.get("symbol") or ""
        if tid and not self._dedup_deribit((sym, tid)):
            self.duplicates_dropped += 1
            return
        self._submit_event(ev)

    # ── Other streaming callbacks ─────────────────────────────────────────────
    async def on_delta_ticker(self, snap: Any) -> None:
        self._guard(normalize_ticker, snap)

    async def on_deribit_ticker(self, snap: Any) -> None:
        self._guard(normalize_ticker, snap)

    async def on_delta_orderbook(self, snap: Any) -> None:
        self._guard(normalize_orderbook, snap)

    async def on_deribit_orderbook(self, snap: Any) -> None:
        self._guard(normalize_orderbook, snap)

    async def on_delta_liquidation(self, rec: Any) -> None:
        self._guard(normalize_liquidation, rec)

    async def on_deribit_liquidation(self, rec: Any) -> None:
        self._guard(normalize_liquidation, rec)

    async def on_deribit_options(self, chain: Any, _aux: Any = None) -> None:
        self._guard(normalize_options, chain)

    # ── Gap watchdog (liveness only) ──────────────────────────────────────────
    def _gap_event(
        self,
        exchange: str,
        channel: str,
        symbol: str,
        duration_ms: float,
        ttl_ms: int,
    ) -> Dict[str, Any]:
        return {
            "exchange": exchange,
            "channel": channel,
            "kind": "gap",
            "symbol": symbol,
            "underlying": underlying_for(symbol),
            "src_ts_kind": "LOCAL",
            "source_ts_ms": None,
            "seq_id": "",
            "payload": json.dumps({
                "reason": "LIVENESS_GAP",
                "duration_ms": round(duration_ms, 3),
                "ttl_ms": ttl_ms,
            }, sort_keys=True),
        }

    async def _gap_watchdog(self) -> None:
        while self._running:
            await asyncio.sleep(GAP_CHECK_S)
            now_mono = time.monotonic() * 1000.0
            for key, last in list(self._last_event_mono.items()):
                exchange, channel, symbol = key
                ttl = GAP_TTL_MS.get(channel, 60_000)
                if now_mono - last > ttl and not self._gap_open.get(key, False):
                    self._gap_open[key] = True
                    self._submit_gap(self._gap_event(
                        exchange, channel, symbol,
                        duration_ms=now_mono - last, ttl_ms=ttl,
                    ))

    # ── Funding / OI snapshot poller (getters only) ───────────────────────────
    async def _poll_snapshots(self) -> None:
        while self._running:
            await asyncio.sleep(SNAPSHOT_POLL_S)
            for exchange, symbol in _POLL_SYMBOLS:
                adapter = self._delta if exchange == "delta" else self._deribit
                if adapter is None:
                    continue
                try:
                    snap, _st = adapter.get_funding(symbol)
                    if snap is not None:
                        self._guard(normalize_funding, snap)
                except Exception:
                    pass
                try:
                    snap, _st = adapter.get_oi(symbol)
                    if snap is not None:
                        self._guard(normalize_oi, snap)
                except Exception:
                    pass

    # ── Writer ────────────────────────────────────────────────────────────────
    async def _writer(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            ev = await self._queue.get()
            if ev is _STOP:
                self._queue.task_done()
                break
            ok = False
            for attempt in range(3):
                try:
                    if not self._storage_available:
                        self.events_dropped += 1
                        ok = True
                        break
                    persisted = await loop.run_in_executor(self._executor, self._store.insert, ev)
                    if persisted:
                        self.rows_written += 1
                    else:
                        self.events_dropped += 1
                    ok = True
                    break
                except Exception as exc:
                    logger.error("raw store write attempt %d failed: %s", attempt + 1, exc)
                    await asyncio.sleep(0.05 * (attempt + 1))
            if not ok:
                self.write_errors += 1
                logger.critical(
                    "raw store write FAILED after retries (store-induced loss): %s/%s/%s",
                    ev.get("exchange"), ev.get("channel"), ev.get("symbol"),
                )
            self._queue.task_done()

    # ── Lifecycle ─────────────────────────────────────────────────────────────
    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._started_mono = time.monotonic()
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(self._executor, self._store.start)
            self._storage_available = True
        except Exception as exc:
            self._storage_available = False
            logger.critical("Raw shard storage disabled; PAPER continues: %s", exc)
        self._writer_task = asyncio.create_task(self._writer(), name="raw:writer")
        self._watchdog_task = asyncio.create_task(self._gap_watchdog(), name="raw:gap_watchdog")
        self._poller_task = asyncio.create_task(self._poll_snapshots(), name="raw:poll_snapshots")
        logger.info("Raw event store STARTED db=%s", self.db_path)

    async def shutdown(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._delta_flush_task is not None and not self._delta_flush_task.done():
            self._delta_flush_task.cancel()
        pending = self._delta_batch
        self._delta_batch = []
        self._flush_delta(pending)

        if self._poller_task is not None:
            self._poller_task.cancel()
        if self._watchdog_task is not None:
            self._watchdog_task.cancel()
        await self._queue.put(_STOP)
        if self._writer_task is not None:
            await asyncio.gather(self._writer_task, return_exceptions=True)
        for t in (self._poller_task, self._watchdog_task):
            if t is not None:
                await asyncio.gather(t, return_exceptions=True)
        loop = asyncio.get_running_loop()
        try:
            await loop.run_in_executor(self._executor, self._store.close)
        finally:
            self._executor.shutdown(wait=True)
        logger.info(
            "Raw event store STOPPED rows=%d errors=%d dedup=%d",
            self.rows_written, self.write_errors, self.duplicates_dropped,
        )

    def close(self) -> None:
        """Synchronous store close. Idempotent; safe with or without shutdown()."""
        self._store.close()
        self._executor.shutdown(wait=True)

    # ── Metrics ───────────────────────────────────────────────────────────────
    def stats(self) -> Dict[str, Any]:
        s = self._store.stats()
        elapsed = max(0.001, time.monotonic() - (self._started_mono or time.monotonic()))
        s["queue_depth"] = self._queue.qsize()
        s["queue_maxsize_configured"] = self._queue.maxsize
        s["max_queue_depth"] = self.max_queue_depth
        s["rows_written"] = self.rows_written
        s["write_errors"] = self.write_errors
        s["duplicates_dropped"] = self.duplicates_dropped
        s["events_enqueued"] = self.events_enqueued
        s["events_dropped"] = self.events_dropped
        s["queue_policy"] = QUEUE_POLICY
        s["write_rate_rps"] = round(self.rows_written / elapsed, 3)
        return s
