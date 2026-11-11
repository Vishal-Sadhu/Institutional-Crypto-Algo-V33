"""Delta `ob_updates` L2 capture foundation.

Official contract (docs.delta.exchange, WebSocket Feed -> ob_updates, verified
2026-11-01):

* Channel is available only on the new public socket
  ``wss://public-socket.india.delta.exchange``. The legacy ``l2_orderbook``
  channel is deprecated on the old endpoint (final notice 2026-10-31).
* The first message has ``action="snapshot"``; later messages have
  ``action="update"`` with ``["price", "new size"]`` levels. Size ``0`` removes
  the level.
* ``seq`` is a per-symbol sequence number; every message must be exactly the
  previous ``seq`` + 1. A mismatch requires resubscribing and restarting from a
  snapshot.
* ``cs`` is the CRC32 (unsigned 32-bit) of
  ``ask0:size0,...,ask9:size9|bid0:size0,...,bid9:size9`` over the first ten
  levels, asks ascending and bids descending.
* ``ts`` is an epoch-microsecond timestamp; the API states all timestamps are
  in microseconds.

No order, risk, execution, scoring or routing code is imported or changed.
Capture is read-only public market data. Invalid state never becomes a valid
book: the state machine raises, and the caller resubscribes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import zlib
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import aiohttp

log = logging.getLogger(__name__)

DELTA_L2_WS = "wss://public-socket.india.delta.exchange"
DELTA_L2_CHANNEL = "ob_updates"
CHECKSUM_LEVELS = 10
LIVENESS_GAP_MS = 10_000
RECEIVE_POLL_S = 0.5
MAX_RECONNECTS = 3
RECONNECT_BASE_S = 0.5
RECONNECT_MAX_S = 5.0

# Documented epoch-microsecond range (1.4e15 ~ 2014-05, 2.5e15 ~ 2049-03).
_EPOCH_US_MIN = 1_400_000_000_000_000
_EPOCH_US_MAX = 2_500_000_000_000_000


class L2Error(RuntimeError):
    """Base class for fail-closed L2 state errors."""


class L2SnapshotRequired(L2Error):
    """An update arrived before any snapshot."""


class L2SequenceGap(L2Error):
    def __init__(self, symbol: str, expected: int, received: int) -> None:
        super().__init__(f"{symbol}: expected seq {expected}, received {received}")
        self.symbol = symbol
        self.expected = expected
        self.received = received
        self.missing = max(0, received - expected)


class L2ChecksumMismatch(L2Error):
    def __init__(self, symbol: str, sequence: int, expected: int, computed: int) -> None:
        super().__init__(
            f"{symbol}: checksum mismatch at seq {sequence} (venue {expected}, computed {computed})"
        )
        self.symbol = symbol
        self.sequence = sequence
        self.expected = expected
        self.computed = computed


class L2InvalidBook(L2Error):
    """Missing/invalid/crossed book state."""


def epoch_us_to_ms(value: Any) -> Tuple[int, int]:
    """Return (epoch_us, epoch_ms) for a documented epoch-microsecond value."""
    try:
        us = int(value)
    except (TypeError, ValueError) as exc:
        raise L2InvalidBook(f"non-integer timestamp: {value!r}") from exc
    if not (_EPOCH_US_MIN <= us <= _EPOCH_US_MAX):
        raise L2InvalidBook(f"timestamp outside documented epoch-us range: {us}")
    return us, us // 1000


def _normalise_levels(raw_levels: Any, side: str, *, drop_zero: bool) -> Dict[Decimal, Tuple[str, str]]:
    """Validate ``[[price, size], ...]`` and keep the venue strings verbatim.

    Update messages use size ``0`` to remove a level, so zero sizes are kept
    there and applied by ``_apply_levels``.
    """
    if raw_levels is None:
        return {}
    if not isinstance(raw_levels, list):
        raise L2InvalidBook(f"{side} levels are not a list")
    out: Dict[Decimal, Tuple[str, str]] = {}
    for item in raw_levels:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise L2InvalidBook(f"{side} level is not [price, size]: {item!r}")
        price_raw, size_raw = item
        try:
            price = Decimal(str(price_raw))
            size = Decimal(str(size_raw))
        except (InvalidOperation, ValueError) as exc:
            raise L2InvalidBook(f"{side} non-numeric level: {item!r}") from exc
        if not price.is_finite() or price <= 0:
            raise L2InvalidBook(f"{side} invalid price: {price_raw!r}")
        if not size.is_finite() or size < 0:
            raise L2InvalidBook(f"{side} invalid size: {size_raw!r}")
        if size == 0 and drop_zero:
            continue
        out[price] = (str(price_raw), str(size_raw))
    return out


def _sorted_levels(levels: Dict[Decimal, Tuple[str, str]], reverse: bool) -> List[Tuple[Decimal, str, str]]:
    return [(price, raw[0], raw[1]) for price, raw in sorted(levels.items(), reverse=reverse)]


def compute_checksum(bids: Dict[Decimal, Tuple[str, str]], asks: Dict[Decimal, Tuple[str, str]]) -> int:
    ask_part = ",".join(f"{p}:{s}" for _, p, s in _sorted_levels(asks, False)[:CHECKSUM_LEVELS])
    bid_part = ",".join(f"{p}:{s}" for _, p, s in _sorted_levels(bids, True)[:CHECKSUM_LEVELS])
    return zlib.crc32(f"{ask_part}|{bid_part}".encode("utf-8")) & 0xFFFFFFFF


@dataclass(frozen=True)
class BookView:
    symbol: str
    action: str
    sequence: int
    event_ts_us: int
    event_ts_ms: int
    bid_price: Optional[float]
    bid_size: Optional[float]
    ask_price: Optional[float]
    ask_size: Optional[float]
    bid_levels: int
    ask_levels: int
    checksum_ok: Optional[bool]
    changed_levels: int
    bids_top: Tuple[Tuple[str, str], ...]
    asks_top: Tuple[Tuple[str, str], ...]

    @property
    def is_snapshot(self) -> bool:
        return self.action == "snapshot"


class DeltaL2Book:
    """Per-symbol order book with sequence/checksum fail-closed validation."""

    def __init__(self, symbol: str) -> None:
        self.symbol = str(symbol).upper()
        self.bids: Dict[Decimal, Tuple[str, str]] = {}
        self.asks: Dict[Decimal, Tuple[str, str]] = {}
        self.sequence: Optional[int] = None
        self.event_ts_us: Optional[int] = None
        self.snapshot_seen = False

    def reset(self) -> None:
        self.bids = {}
        self.asks = {}
        self.sequence = None
        self.event_ts_us = None
        self.snapshot_seen = False

    def apply(self, message: Dict[str, Any]) -> BookView:
        if str(message.get("type") or "").lower() != DELTA_L2_CHANNEL:
            raise L2InvalidBook(f"unexpected channel: {message.get('type')!r}")
        symbol = str(message.get("sy") or message.get("symbol") or "").upper()
        if symbol != self.symbol:
            raise L2InvalidBook(f"unexpected symbol: {symbol!r}")
        action = str(message.get("action") or "").lower()
        if action not in ("snapshot", "update"):
            raise L2InvalidBook(f"unexpected action: {action!r}")
        try:
            sequence = int(message.get("seq"))
        except (TypeError, ValueError) as exc:
            raise L2InvalidBook("missing sequence") from exc
        if sequence <= 0:
            raise L2InvalidBook(f"invalid sequence: {sequence}")
        event_us, event_ms = epoch_us_to_ms(message.get("ts"))
        is_snapshot = action == "snapshot"
        bids = _normalise_levels(message.get("b"), "bid", drop_zero=is_snapshot)
        asks = _normalise_levels(message.get("a"), "ask", drop_zero=is_snapshot)

        if action == "snapshot":
            if self.snapshot_seen and self.sequence is not None and sequence <= self.sequence:
                raise L2InvalidBook(
                    f"snapshot seq {sequence} is not newer than current seq {self.sequence}"
                )
            book_bids, book_asks = bids, asks
            changed = len(bids) + len(asks)
        else:
            if not self.snapshot_seen or self.sequence is None:
                raise L2SnapshotRequired(f"{self.symbol}: update before snapshot")
            if sequence != self.sequence + 1:
                expected = self.sequence + 1
                self.reset()
                raise L2SequenceGap(self.symbol, expected, sequence)
            book_bids = dict(self.bids)
            book_asks = dict(self.asks)
            _apply_levels(book_bids, bids)
            _apply_levels(book_asks, asks)
            changed = len(bids) + len(asks)

        if not book_bids or not book_asks:
            self.reset()
            raise L2InvalidBook(f"{self.symbol}: one side of the book is empty")
        best_bid = max(book_bids)
        best_ask = min(book_asks)
        if best_bid >= best_ask:
            self.reset()
            raise L2InvalidBook(f"{self.symbol}: crossed/locked book bid={best_bid} ask={best_ask}")

        checksum_ok: Optional[bool] = None
        raw_cs = message.get("cs")
        if raw_cs is not None:
            try:
                expected = int(raw_cs)
            except (TypeError, ValueError) as exc:
                self.reset()
                raise L2InvalidBook(f"{self.symbol}: invalid checksum {raw_cs!r}") from exc
            computed = compute_checksum(book_bids, book_asks)
            checksum_ok = computed == expected
            if not checksum_ok:
                self.reset()
                raise L2ChecksumMismatch(self.symbol, sequence, expected, computed)

        self.bids = book_bids
        self.asks = book_asks
        self.sequence = sequence
        self.event_ts_us = event_us
        self.snapshot_seen = True

        bid_price, bid_raw_size = book_bids[best_bid]
        ask_price, ask_raw_size = book_asks[best_ask]
        return BookView(
            symbol=self.symbol,
            action=action,
            sequence=sequence,
            event_ts_us=event_us,
            event_ts_ms=event_ms,
            bid_price=float(bid_price),
            bid_size=float(bid_raw_size),
            ask_price=float(ask_price),
            ask_size=float(ask_raw_size),
            bid_levels=len(book_bids),
            ask_levels=len(book_asks),
            checksum_ok=checksum_ok,
            changed_levels=changed,
            bids_top=tuple((p, s) for _, p, s in _sorted_levels(book_bids, True)[:CHECKSUM_LEVELS]),
            asks_top=tuple((p, s) for _, p, s in _sorted_levels(book_asks, False)[:CHECKSUM_LEVELS]),
        )


def _apply_levels(book: Dict[Decimal, Tuple[str, str]], updates: Dict[Decimal, Tuple[str, str]]) -> None:
    for price, raw in updates.items():
        if Decimal(raw[1]) == 0:
            book.pop(price, None)
        else:
            book[price] = raw


def l2_row(
    view: BookView,
    *,
    underlying: Optional[str],
    receive_ms: int,
    local_ms: int,
    raw_sequence_message: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Map one accepted message onto the canonical Phase 2 schema."""
    vendor = {
        "action": view.action,
        "seq": view.sequence,
        "ts_us": view.event_ts_us,
        "checksum_ok": view.checksum_ok,
        "checksum_present": bool(raw_sequence_message and raw_sequence_message.get("cs") is not None),
        "book_bid_levels": view.bid_levels,
        "book_ask_levels": view.ask_levels,
        "changed_levels": view.changed_levels,
        "bids_top": [list(x) for x in view.bids_top],
        "asks_top": [list(x) for x in view.asks_top],
    }
    return {
        "source_venue": "delta",
        "source_dataset": "l2_orderbook",
        "symbol": view.symbol,
        "instrument_type": "perpetual",
        "event_type": "orderbook_snapshot" if view.is_snapshot else "orderbook_delta",
        "event_timestamp_utc": view.event_ts_ms,
        "receive_timestamp_utc": receive_ms,
        "local_timestamp_utc": local_ms,
        "ingest_timestamp_utc": local_ms,
        "sequence_id": str(view.sequence),
        "bid_price": view.bid_price,
        "ask_price": view.ask_price,
        "bid_size": view.bid_size,
        "ask_size": view.ask_size,
        "is_snapshot": view.is_snapshot,
        "source_row_id": f"{view.symbol}:{view.sequence}",
        "source_endpoint": "WS ob_updates",
        "proxy_only": False,
        "live_signal_allowed": True,
        "underlying": underlying,
        "raw_event_time": str(view.event_ts_us),
        "event_time_precision": "microsecond",
        "vendor_fields_json": json.dumps(vendor, sort_keys=True),
    }


@dataclass
class L2CaptureStats:
    messages: int = 0
    raw_records: int = 0
    snapshots: int = 0
    updates: int = 0
    rows: int = 0
    sequence_gaps: int = 0
    checksum_mismatches: int = 0
    checksum_missing: int = 0
    invalid_books: int = 0
    updates_before_snapshot: int = 0
    liveness_gaps: int = 0
    reconnects: int = 0
    subscribe_acks: int = 0
    venue_errors: int = 0
    transport_errors: int = 0
    missing_level_counts: int = 0
    per_symbol: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def symbol(self, symbol: str) -> Dict[str, int]:
        return self.per_symbol.setdefault(
            symbol.upper(),
            {"messages": 0, "snapshots": 0, "updates": 0, "sequence_gaps": 0, "liveness_gaps": 0},
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "messages": self.messages,
            "raw_records": self.raw_records,
            "snapshots": self.snapshots,
            "updates": self.updates,
            "rows": self.rows,
            "sequence_gaps": self.sequence_gaps,
            "checksum_mismatches": self.checksum_mismatches,
            "checksum_missing": self.checksum_missing,
            "invalid_books": self.invalid_books,
            "updates_before_snapshot": self.updates_before_snapshot,
            "liveness_gaps": self.liveness_gaps,
            "reconnects": self.reconnects,
            "subscribe_acks": self.subscribe_acks,
            "venue_errors": self.venue_errors,
            "transport_errors": self.transport_errors,
            "missing_level_counts": self.missing_level_counts,
            "per_symbol": dict(sorted(self.per_symbol.items())),
        }


def reconnect_delay(attempt: int) -> float:
    return min(RECONNECT_MAX_S, RECONNECT_BASE_S * (2 ** max(0, attempt)))


def _subscription(symbols: Sequence[str]) -> Dict[str, Any]:
    return {
        "type": "subscribe",
        "payload": {"channels": [{"name": DELTA_L2_CHANNEL, "symbols": list(symbols)}]},
    }


def _handle_message(
    message: Dict[str, Any],
    books: Dict[str, DeltaL2Book],
    stats: L2CaptureStats,
    rows: List[Dict[str, Any]],
    *,
    underlying_by_symbol: Dict[str, str],
    receive_ms: int,
    local_ms: int,
) -> bool:
    """Return True when the caller must resubscribe."""
    kind = str(message.get("type") or "").lower()
    stats.messages += 1
    if kind == "subscriptions":
        stats.subscribe_acks += 1
        return False
    if kind in ("heartbeat", "pong", "enable_heartbeat"):
        return False
    if kind == "error":
        stats.venue_errors += 1
        return False
    if kind != DELTA_L2_CHANNEL:
        return False

    symbol = str(message.get("sy") or message.get("symbol") or "").upper()
    book = books.get(symbol)
    if book is None:
        return False
    stats.symbol(symbol)["messages"] += 1
    try:
        view = book.apply(message)
    except L2SnapshotRequired:
        stats.updates_before_snapshot += 1
        return False
    except L2SequenceGap as exc:
        stats.sequence_gaps += 1
        stats.symbol(symbol)["sequence_gaps"] += 1
        log.warning("Delta L2 sequence gap, resubscribing: %s", exc)
        return True
    except L2ChecksumMismatch as exc:
        stats.checksum_mismatches += 1
        log.warning("Delta L2 checksum mismatch, resubscribing: %s", exc)
        return True
    except L2InvalidBook as exc:
        stats.invalid_books += 1
        log.warning("Delta L2 invalid book, resubscribing: %s", exc)
        return True

    if view.is_snapshot:
        stats.snapshots += 1
        stats.symbol(symbol)["snapshots"] += 1
    else:
        stats.updates += 1
        stats.symbol(symbol)["updates"] += 1
    if view.checksum_ok is None:
        stats.checksum_missing += 1
    rows.append(
        l2_row(
            view,
            underlying=underlying_by_symbol.get(symbol),
            receive_ms=receive_ms,
            local_ms=local_ms,
            raw_sequence_message=message,
        )
    )
    stats.rows += 1
    return False


async def capture_delta_l2(
    *,
    symbols: Sequence[str],
    seconds: float,
    raw_writer: Any = None,
    underlying_by_symbol: Optional[Dict[str, str]] = None,
    url: str = DELTA_L2_WS,
    clock_ms: Optional[Any] = None,
    max_reconnects: int = MAX_RECONNECTS,
) -> Tuple[List[Dict[str, Any]], L2CaptureStats]:
    """Bounded read-only capture of Delta ``ob_updates``.

    Every received frame is appended to ``raw_writer`` before parsing. Only
    accepted snapshot/update states become normalized rows; gaps and invalid
    books force a resubscribe and never emit derived state.
    """
    symbols = [str(s).upper() for s in symbols if str(s).strip()]
    if not symbols:
        raise ValueError("at least one symbol is required")
    if seconds < 10:
        raise ValueError("L2 capture must be at least 10 seconds")
    underlying_by_symbol = {k.upper(): v for k, v in (underlying_by_symbol or {}).items()}
    now_ms = clock_ms or (lambda: int(time.time() * 1000))
    books = {s: DeltaL2Book(s) for s in symbols}
    stats = L2CaptureStats()
    rows: List[Dict[str, Any]] = []
    deadline = time.monotonic() + float(seconds)
    last_activity = {s: time.monotonic() for s in symbols}
    attempt = 0

    while time.monotonic() < deadline and attempt <= max_reconnects:
        resubscribe = False
        try:
            timeout = aiohttp.ClientTimeout(total=None, sock_connect=15, sock_read=None)
            async with (
                aiohttp.ClientSession(timeout=timeout) as session,
                session.ws_connect(url, heartbeat=15, max_msg_size=0) as ws,
            ):
                    await ws.send_str(json.dumps(_subscription(symbols)))
                    while time.monotonic() < deadline:
                        try:
                            msg = await asyncio.wait_for(ws.receive(), timeout=RECEIVE_POLL_S)
                        except asyncio.TimeoutError:
                            now = time.monotonic()
                            for symbol in symbols:
                                if (now - last_activity[symbol]) * 1000.0 > LIVENESS_GAP_MS:
                                    stats.liveness_gaps += 1
                                    stats.symbol(symbol)["liveness_gaps"] += 1
                                    log.warning("Delta L2 liveness gap for %s; resubscribing", symbol)
                                    last_activity[symbol] = now
                                    resubscribe = True
                                    break
                            if resubscribe:
                                break
                            continue
                        if msg.type == aiohttp.WSMsgType.TEXT:
                            local = int(now_ms())
                            try:
                                message = json.loads(msg.data)
                            except json.JSONDecodeError:
                                stats.transport_errors += 1
                                continue
                            if raw_writer is not None:
                                raw_writer.append_json(
                                    message,
                                    endpoint=f"WS {DELTA_L2_CHANNEL}",
                                    fetched_at_ms=local,
                                    meta={"url": url, "symbols": symbols},
                                )
                                stats.raw_records += 1
                            if not isinstance(message, dict):
                                continue
                            symbol = str(message.get("sy") or "").upper()
                            if symbol in last_activity:
                                last_activity[symbol] = time.monotonic()
                            if _handle_message(
                                message,
                                books,
                                stats,
                                rows,
                                underlying_by_symbol=underlying_by_symbol,
                                receive_ms=local,
                                local_ms=local,
                            ):
                                resubscribe = True
                                break
                        elif msg.type in (
                            aiohttp.WSMsgType.CLOSED,
                            aiohttp.WSMsgType.CLOSING,
                            aiohttp.WSMsgType.ERROR,
                        ):
                            stats.transport_errors += 1
                            break
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
            stats.transport_errors += 1
            log.warning("Delta L2 transport error: %s", exc)

        if time.monotonic() >= deadline:
            break
        if resubscribe:
            for book in books.values():
                book.reset()
        attempt += 1
        if attempt > max_reconnects:
            break
        stats.reconnects += 1
        await asyncio.sleep(reconnect_delay(attempt - 1))
    return rows, stats


def row_counts(rows: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts = {"snapshot": 0, "update": 0}
    for row in rows:
        key = "snapshot" if row.get("event_type") == "orderbook_snapshot" else "update"
        counts[key] += 1
    return counts
