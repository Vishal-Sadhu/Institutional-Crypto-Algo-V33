"""
V3.2 Market Data Event Bus
(Spec §7 — Event-Driven Market Data Bus for Async Communication)

Event types: TRADE, ORDERBOOK_UPDATE, TICKER, OPTIONS_UPDATE, OI_UPDATE,
             FUNDING_UPDATE, LIQUIDATION, MARKET_STATUS, SIGNAL,
             RISK_EVENT, EXECUTION_EVENT, CROSS_EXCHANGE_ANALYSIS,
             DATA_QUALITY, KILL_SWITCH

Every event carries: timestamp, exchange, asset, market_type, symbol,
                     sequence_id, payload, received_timestamp.

Architecture:
  - Async pub/sub: publishers emit events, subscribers receive via async queue.
  - Per-topic filtered subscriptions supported.
  - Backpressure via bounded queues (configurable max_queue_size).
  - Dead-letter queue for undelivered events (subscriber lag).
  - Health: tracks event counts, lag, dead-letter count.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Coroutine, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Event Types  (Spec §7)
# ══════════════════════════════════════════════════════════════════════════════
class EventType(Enum):
    TRADE                   = auto()
    ORDERBOOK_UPDATE        = auto()
    TICKER                  = auto()
    OPTIONS_UPDATE          = auto()
    OI_UPDATE               = auto()
    FUNDING_UPDATE          = auto()
    LIQUIDATION             = auto()
    MARKET_STATUS           = auto()
    SIGNAL                  = auto()
    RISK_EVENT              = auto()
    EXECUTION_EVENT         = auto()
    CROSS_EXCHANGE_ANALYSIS = auto()
    DATA_QUALITY            = auto()
    KILL_SWITCH             = auto()
    CVD_UPDATE              = auto()
    GEX_UPDATE              = auto()
    HEALTH_UPDATE           = auto()


def _now_ms() -> float:
    return time.time() * 1_000.0


# ══════════════════════════════════════════════════════════════════════════════
#  Market Event Envelope  (Spec §7)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class MarketEvent:
    """
    Universal event envelope — every event published on the bus carries these
    fields regardless of the underlying payload type.
    """
    event_type        : EventType
    exchange          : str
    asset             : str
    market_type       : str          # "spot" | "perp" | "option" | "system"
    symbol            : str
    payload           : Any
    sequence_id       : int   = 0
    timestamp_ms      : float = field(default_factory=_now_ms)  # source timestamp
    received_ms       : float = field(default_factory=_now_ms)  # ingestion timestamp

    @property
    def latency_ms(self) -> float:
        """Processing latency from source to bus ingest."""
        return self.received_ms - self.timestamp_ms

    def __repr__(self) -> str:
        return (
            f"MarketEvent({self.event_type.name} "
            f"{self.exchange}/{self.asset}/{self.symbol} "
            f"seq={self.sequence_id} lag={self.latency_ms:.1f}ms)"
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Subscriber Handle
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class Subscription:
    subscriber_id  : str
    event_types    : Optional[Set[EventType]]  # None = subscribe to all
    asset_filter   : Optional[Set[str]]        # None = all assets
    exchange_filter: Optional[Set[str]]        # None = all exchanges
    queue          : asyncio.Queue
    max_queue_size : int = 1_000

    def matches(self, event: MarketEvent) -> bool:
        if self.event_types and event.event_type not in self.event_types:
            return False
        if self.asset_filter and event.asset not in self.asset_filter:
            return False
        if self.exchange_filter and event.exchange not in self.exchange_filter:
            return False
        return True


# ══════════════════════════════════════════════════════════════════════════════
#  Bus Health
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class BusHealth:
    events_published  : int   = 0
    events_delivered  : int   = 0
    dead_letters      : int   = 0
    subscriber_count  : int   = 0
    avg_latency_ms    : float = 0.0
    _latency_samples  : List[float] = field(default_factory=list)

    def record_latency(self, ms: float) -> None:
        self._latency_samples.append(ms)
        if len(self._latency_samples) > 1_000:
            self._latency_samples = self._latency_samples[-500:]
        if self._latency_samples:
            self.avg_latency_ms = sum(self._latency_samples) / len(self._latency_samples)


# ══════════════════════════════════════════════════════════════════════════════
#  Event Bus
# ══════════════════════════════════════════════════════════════════════════════
class EventBus:
    """
    Async pub/sub event bus.

    Usage:
        bus = EventBus()
        sub = bus.subscribe("my_engine",
                            event_types={EventType.TICKER, EventType.TRADE})
        # In publisher:
        await bus.publish(MarketEvent(...))
        # In subscriber loop:
        event = await sub.queue.get()
    """

    def __init__(self, max_queue_size: int = 1_000) -> None:
        self._subscriptions: Dict[str, Subscription] = {}
        self._default_queue_size = max_queue_size
        self._health = BusHealth()
        self._seq = 0
        self._lock = asyncio.Lock()

    # ──────────────────────────────────────────────────────────────────────────
    #  Subscription Management
    # ──────────────────────────────────────────────────────────────────────────
    def subscribe(
        self,
        subscriber_id    : str,
        event_types      : Optional[Set[EventType]] = None,
        asset_filter     : Optional[Set[str]]       = None,
        exchange_filter  : Optional[Set[str]]       = None,
        max_queue_size   : Optional[int]            = None,
    ) -> Subscription:
        """
        Register a subscriber.  Returns a Subscription whose .queue the caller
        should read from in an async loop.
        """
        qsize = max_queue_size or self._default_queue_size
        sub = Subscription(
            subscriber_id=subscriber_id,
            event_types=set(event_types) if event_types else None,
            asset_filter=set(asset_filter) if asset_filter else None,
            exchange_filter=set(exchange_filter) if exchange_filter else None,
            queue=asyncio.Queue(maxsize=qsize),
            max_queue_size=qsize,
        )
        self._subscriptions[subscriber_id] = sub
        self._health.subscriber_count = len(self._subscriptions)
        logger.info(
            "EventBus: subscriber '%s' registered (types=%s assets=%s)",
            subscriber_id,
            [e.name for e in event_types] if event_types else "ALL",
            list(asset_filter) if asset_filter else "ALL",
        )
        return sub

    def unsubscribe(self, subscriber_id: str) -> None:
        self._subscriptions.pop(subscriber_id, None)
        self._health.subscriber_count = len(self._subscriptions)
        logger.info("EventBus: subscriber '%s' removed", subscriber_id)

    # ──────────────────────────────────────────────────────────────────────────
    #  Publishing
    # ──────────────────────────────────────────────────────────────────────────
    async def publish(self, event: MarketEvent) -> None:
        """
        Fanout the event to all matching subscribers.
        Non-blocking: if a subscriber queue is full, the event is dead-lettered
        for that subscriber (logged at WARNING).
        """
        self._seq += 1
        event.sequence_id = self._seq
        event.received_ms = _now_ms()

        self._health.events_published += 1
        self._health.record_latency(event.latency_ms)

        for sub in list(self._subscriptions.values()):
            if not sub.matches(event):
                continue
            try:
                sub.queue.put_nowait(event)
                self._health.events_delivered += 1
            except asyncio.QueueFull:
                self._health.dead_letters += 1
                logger.warning(
                    "EventBus dead-letter: subscriber '%s' queue full (size=%d) "
                    "— dropped %s",
                    sub.subscriber_id, sub.max_queue_size, event,
                )

    def publish_sync(self, event: MarketEvent) -> None:
        """
        Fire-and-forget publish from a synchronous context.
        Uses asyncio.ensure_future; requires a running event loop.
        """
        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                loop.call_soon_threadsafe(
                    lambda: asyncio.ensure_future(self.publish(event))
                )
            else:
                loop.run_until_complete(self.publish(event))
        except Exception as exc:
            logger.error("EventBus publish_sync failed: %s", exc)

    # ──────────────────────────────────────────────────────────────────────────
    #  Convenience Factory
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def make_event(
        event_type  : EventType,
        exchange    : str,
        asset       : str,
        symbol      : str,
        payload     : Any,
        market_type : str = "perp",
        timestamp_ms: Optional[float] = None,
    ) -> MarketEvent:
        return MarketEvent(
            event_type=event_type,
            exchange=exchange,
            asset=asset,
            market_type=market_type,
            symbol=symbol,
            payload=payload,
            timestamp_ms=timestamp_ms or _now_ms(),
        )

    # ──────────────────────────────────────────────────────────────────────────
    #  Async iterator helper for subscriber loops
    # ──────────────────────────────────────────────────────────────────────────
    async def iter_events(
        self,
        subscription: Subscription,
        timeout_s: float = 1.0,
    ):
        """
        Async generator over a subscription queue.
        Yields MarketEvent instances; yields None on timeout (allows caller to
        check shutdown conditions without blocking forever).
        """
        while True:
            try:
                event = await asyncio.wait_for(
                    subscription.queue.get(), timeout=timeout_s
                )
                yield event
            except asyncio.TimeoutError:
                yield None

    # ──────────────────────────────────────────────────────────────────────────
    #  Health
    # ──────────────────────────────────────────────────────────────────────────
    @property
    def health(self) -> BusHealth:
        return self._health

    def get_health_dict(self) -> Dict[str, Any]:
        h = self._health
        return {
            "events_published" : h.events_published,
            "events_delivered" : h.events_delivered,
            "dead_letters"     : h.dead_letters,
            "subscriber_count" : h.subscriber_count,
            "avg_latency_ms"   : round(h.avg_latency_ms, 3),
        }

    def reset_counters(self) -> None:
        self._health.events_published = 0
        self._health.events_delivered = 0
        self._health.dead_letters     = 0


# ══════════════════════════════════════════════════════════════════════════════
#  Global singleton (created once in main_async.py, imported elsewhere)
# ══════════════════════════════════════════════════════════════════════════════
_BUS: Optional[EventBus] = None


def get_event_bus() -> EventBus:
    global _BUS
    if _BUS is None:
        _BUS = EventBus()
    return _BUS


def set_event_bus(bus: EventBus) -> None:
    global _BUS
    _BUS = bus
