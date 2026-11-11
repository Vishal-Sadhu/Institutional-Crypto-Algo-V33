"""
V3.2 Deribit Adapter — PRIMARY OPTIONS / DERIVATIVES INTELLIGENCE SOURCE
(Spec §4.A, §6, §19, §20, §21, §22, §28, §46)

Responsibilities
────────────────
• Stream Deribit perpetual ticker, order-book, trades via ccxt.pro WebSocket.
• Fetch and stream complete options chain (all strikes, all near expiries).
• Expose normalised Greeks: IV, Delta, Gamma, Theta, Vega, Vanna, Charm.
• Track OI, Funding, Liquidations, Index price.
• Enforce DERIBIT_FRESHNESS < 5 000 ms on every data access.
• Reconnect with exponential back-off; track health score 0-100.
• Deribit data MUST NOT directly trigger a Delta order (enforced at engine layer).

Spec §4.A STALE RULE: If Deribit Options Chain STALE > 5 s → NO TRADE.
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import ccxt.pro as ccxtpro

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import (
    AssetConfig,
    ExchangeCredentials,
    TTL,
    WSConfig,
    get_settings,
)
from config.execution_mode import assert_deribit_order_blocked
from adapters.callback_tasks import CallbackTaskTracker

logger = logging.getLogger(__name__)


def extract_deribit_trade_seq(raw: Any) -> Optional[int]:
    """Instrument-contiguous Deribit trade_seq only. Never trade_id / id / nonce."""
    if not isinstance(raw, dict):
        return None
    info = raw.get("info")
    values: List[Any] = []
    if isinstance(info, dict) and "trade_seq" in info:
        values.append(info.get("trade_seq"))
    if "trade_seq" in raw:
        values.append(raw.get("trade_seq"))
    for val in values:
        if val is None or val == "":
            continue
        try:
            return int(val)
        except (TypeError, ValueError):
            continue
    return None


# ══════════════════════════════════════════════════════════════════════════════
#  Data Status (Spec §9)
# ══════════════════════════════════════════════════════════════════════════════
class DataStatus(Enum):
    VALID      = auto()
    STALE      = auto()
    MISSING    = auto()
    INVALID    = auto()
    CONFLICTED = auto()
    DEGRADED   = auto()


# ══════════════════════════════════════════════════════════════════════════════
#  Freshness Metadata — attached to every data object
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class FreshnessMeta:
    """
    Dual-limit freshness (Spec §10 + §4.A / §41):
      ttl_ms             — metric-specific TTL (spot 500ms, options 5s, …)
      exchange_limit_ms  — venue hard cap (Delta 500ms, Deribit 5s)
    A feed is STALE if EITHER limit is exceeded.
    """
    ttl_ms            : int   = TTL.DERIBIT_FRESHNESS
    exchange_limit_ms : int   = TTL.DERIBIT_FRESHNESS
    last_update_ms    : float = 0.0
    status            : DataStatus = DataStatus.MISSING
    source_exchange   : str   = "deribit"

    def touch(self) -> None:
        self.last_update_ms = _now_ms()
        self.status = DataStatus.VALID

    @property
    def age_ms(self) -> float:
        if self.last_update_ms <= 0.0:
            return float("inf")
        return _now_ms() - self.last_update_ms

    def check(self) -> DataStatus:
        if self.last_update_ms == 0.0:
            self.status = DataStatus.MISSING
        elif self.age_ms > self.ttl_ms or self.age_ms > self.exchange_limit_ms:
            self.status = DataStatus.STALE
        else:
            self.status = DataStatus.VALID
        return self.status

    @property
    def is_fresh(self) -> bool:
        return self.check() == DataStatus.VALID

    @property
    def is_stale(self) -> bool:
        return self.check() in (DataStatus.STALE, DataStatus.MISSING)

    def as_dict(self) -> Dict[str, Any]:
        self.check()
        return {
            "ttl_ms": self.ttl_ms,
            "exchange_limit_ms": self.exchange_limit_ms,
            "age_ms": None if self.last_update_ms <= 0.0 else round(self.age_ms, 3),
            "status": self.status.name,
            "source_exchange": self.source_exchange,
            "is_fresh": self.status == DataStatus.VALID,
        }


def _now_ms() -> float:
    return time.time() * 1_000.0


# Options REST is independent of Deribit WS. A hung book-summary must not
# freeze the chain cache; WS reconnect must not close this client.
OPTIONS_REST_TIMEOUT_S = 8.0
OPTIONS_REST_ATTEMPTS = 2


# ══════════════════════════════════════════════════════════════════════════════
#  Normalised Data Structures
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class TickerSnapshot:
    symbol        : str
    exchange      : str   = "deribit"
    bid           : float = 0.0
    ask           : float = 0.0
    last          : float = 0.0
    mark_price    : float = 0.0
    index_price   : float = 0.0
    funding_rate  : float = 0.0
    open_interest : float = 0.0     # in contracts
    open_interest_usd: float = 0.0  # USD-normalised
    volume_24h    : float = 0.0
    basis         : float = 0.0     # (perp - index) / index * 100 %
    ts_ms         : float = field(default_factory=_now_ms)
    source_ts_ms  : Optional[float] = None
    src_ts_kind   : str = ""
    source_ts_status: str = ""
    venue_ts_raw  : Optional[float] = None
    venue_ts_field: str = ""
    transition_break: bool = False
    field_ingest_ts_ms: Dict[str, float] = field(default_factory=dict)
    field_status  : Dict[str, str] = field(default_factory=dict)
    field_age_ms  : Dict[str, Optional[float]] = field(default_factory=dict)
    freshness     : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.PERP_PRICE,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )
    )


@dataclass
class OrderBookLevel:
    price : float
    size  : float   # in base currency


def parse_book_levels(raw_levels: Any) -> List[OrderBookLevel]:
    """
    Accept ccxt/Deribit bid-ask rows with 2+ fields or dicts.
    Only price and size are used; extra fields (orders, timestamp, …) are ignored.
    """
    out: List[OrderBookLevel] = []
    if not raw_levels:
        return out
    for lvl in raw_levels:
        px = 0.0
        sz = 0.0
        try:
            if isinstance(lvl, dict):
                px = float(lvl.get("price") or lvl.get("px") or lvl.get("p") or 0)
                sz = float(
                    lvl.get("size")
                    or lvl.get("amount")
                    or lvl.get("qty")
                    or lvl.get("quantity")
                    or lvl.get("s")
                    or 0
                )
            elif isinstance(lvl, (list, tuple)) and len(lvl) >= 2:
                px = float(lvl[0])
                sz = float(lvl[1])
            else:
                continue
        except (TypeError, ValueError):
            continue
        if px > 0 and sz > 0:
            out.append(OrderBookLevel(price=px, size=sz))
    return out


@dataclass
class OrderBookSnapshot:
    symbol    : str
    exchange  : str = "deribit"
    bids      : List[OrderBookLevel] = field(default_factory=list)
    asks      : List[OrderBookLevel] = field(default_factory=list)
    ts_ms     : float = field(default_factory=_now_ms)
    source_ts_ms  : Optional[float] = None
    src_ts_kind   : str = ""
    source_ts_status: str = ""
    venue_ts_raw  : Optional[float] = None
    venue_ts_field: str = ""
    transition_break: bool = False
    lts_raw       : Optional[float] = None
    lts_status    : str = ""
    lts_semantic_kind: str = ""
    freshness : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.SPOT_ORDERBOOK,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )
    )

    @property
    def mid(self) -> float:
        if self.bids and self.asks:
            return (self.bids[0].price + self.asks[0].price) / 2.0
        return 0.0

    @property
    def spread_pct(self) -> float:
        if self.bids and self.asks and self.bids[0].price > 0:
            return (self.asks[0].price - self.bids[0].price) / self.bids[0].price * 100.0
        return 999.0

    def bid_depth_usd(self, depth_pct: float = 1.0) -> float:
        if not self.bids:
            return 0.0
        ref = self.bids[0].price
        cutoff = ref * (1.0 - depth_pct / 100.0)
        return sum(lvl.price * lvl.size for lvl in self.bids if lvl.price >= cutoff)

    def ask_depth_usd(self, depth_pct: float = 1.0) -> float:
        if not self.asks:
            return 0.0
        ref = self.asks[0].price
        cutoff = ref * (1.0 + depth_pct / 100.0)
        return sum(lvl.price * lvl.size for lvl in self.asks if lvl.price <= cutoff)

    def imbalance(self, depth_pct: float = 1.0) -> float:
        bid = self.bid_depth_usd(depth_pct)
        ask = self.ask_depth_usd(depth_pct)
        total = bid + ask
        return (bid - ask) / total if total > 0 else 0.0


@dataclass
class TradeRecord:
    symbol   : str
    exchange : str   = "deribit"
    price    : float = 0.0
    amount   : float = 0.0      # base currency
    side     : str   = "buy"    # "buy" | "sell"
    notional : float = 0.0      # USD
    trade_id : str   = ""
    ts_ms    : float = field(default_factory=_now_ms)
    source_ts_ms  : Optional[float] = None
    src_ts_kind   : str = ""
    source_ts_status: str = ""
    venue_ts_raw  : Optional[float] = None
    venue_ts_field: str = ""
    transition_break: bool = False
    publish_ts_raw: Optional[float] = None
    publish_ts_status: str = ""


@dataclass
class OptionStrike:
    """Single option instrument row — Deribit normalised."""
    instrument   : str
    expiry_str   : str
    strike       : float
    opt_type     : str    # "call" | "put"
    expiry_ts    : float  # Unix timestamp of expiry
    # Market data
    iv           : float = 0.0
    iv_bid       : float = 0.0
    iv_ask       : float = 0.0
    delta        : float = 0.0
    gamma        : float = 0.0    # per 1 USD move in underlying
    theta        : float = 0.0    # USD per day
    vega         : float = 0.0    # USD per 1% IV move
    vanna        : float = 0.0    # dDelta/dVol  (Spec §21)
    charm        : float = 0.0    # dDelta/dTime (Spec §22)
    oi           : float = 0.0    # contracts
    oi_usd       : float = 0.0    # USD-normalised
    volume       : float = 0.0    # contracts traded today
    volume_usd   : float = 0.0
    bid          : float = 0.0
    ask          : float = 0.0
    mark         : float = 0.0
    underlying   : float = 0.0    # underlying price at time of snapshot
    ts_ms        : float = field(default_factory=_now_ms)

    @property
    def days_to_expiry(self) -> float:
        return max(0.0, (self.expiry_ts - time.time()) / 86_400.0)

    @property
    def hours_to_expiry(self) -> float:
        return self.days_to_expiry * 24.0


@dataclass
class OptionsChainSnapshot:
    currency  : str
    exchange  : str = "deribit"
    spot_ref  : float = 0.0
    strikes   : Dict[str, OptionStrike] = field(default_factory=dict)
    ts_ms     : float = field(default_factory=_now_ms)
    freshness : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.OPTIONS_CHAIN,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )
    )

    def calls(self) -> List[OptionStrike]:
        return [s for s in self.strikes.values() if s.opt_type == "call"]

    def puts(self) -> List[OptionStrike]:
        return [s for s in self.strikes.values() if s.opt_type == "put"]

    def filter_eligible(
        self,
        min_expiry_h: float = 24.0,
        max_expiry_days: float = 90.0,
        min_oi: int = 10,
    ) -> List[OptionStrike]:
        result = []
        for s in self.strikes.values():
            if s.hours_to_expiry < min_expiry_h:
                continue
            if s.days_to_expiry > max_expiry_days:
                continue
            if s.oi < min_oi:
                continue
            result.append(s)
        return result


@dataclass
class LiquidationRecord:
    symbol   : str
    exchange : str   = "deribit"
    side     : str   = "long"    # liquidated position direction
    price    : float = 0.0
    amount   : float = 0.0
    notional : float = 0.0
    ts_ms    : float = field(default_factory=_now_ms)


@dataclass
class FundingSnapshot:
    symbol        : str
    exchange      : str   = "deribit"
    rate          : float = 0.0    # 8-hour funding rate
    rate_annual   : float = 0.0    # annualised
    next_funding  : float = 0.0    # Unix timestamp
    ts_ms         : float = field(default_factory=_now_ms)
    freshness     : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.FUNDING,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )
    )


@dataclass
class OISnapshot:
    symbol    : str
    exchange  : str   = "deribit"
    oi        : float = 0.0        # contracts
    oi_usd    : float = 0.0        # USD
    ts_ms     : float = field(default_factory=_now_ms)
    freshness : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.OI,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )
    )


@dataclass
class AdapterHealth:
    exchange         : str  = "deribit"
    ws_connected     : bool = False
    last_heartbeat_s : float = 0.0
    latency_ms       : float = 0.0
    active_subs      : Set[str] = field(default_factory=set)
    error_count      : int  = 0
    reconnect_count  : int  = 0
    health_score     : int  = 0    # 0-100

    def recompute_score(self) -> int:
        score = 100
        if not self.ws_connected:
            score -= 50
        hb_age = time.time() - self.last_heartbeat_s
        if hb_age > 60:
            score -= 40
        elif hb_age > 30:
            score -= 20
        elif hb_age > 15:
            score -= 10
        if self.latency_ms > 1_000:
            score -= 20
        elif self.latency_ms > 500:
            score -= 10
        score -= min(30, self.error_count * 3)
        self.health_score = max(0, min(100, score))
        return self.health_score


# ══════════════════════════════════════════════════════════════════════════════
#  Deribit Adapter
# ══════════════════════════════════════════════════════════════════════════════
class DeribitAdapter:
    """
    PRIMARY intelligence source.  Read-only from a trade-signal perspective —
    data from this adapter must pass through the delta_vs_deribit_engine before
    influencing execution.

    Spec §4.A: "Deribit data must NOT directly trigger a Delta order."
    """

    EXCHANGE_ID = "deribit"

    def create_order(self, *args: Any, **kwargs: Any) -> None:
        assert_deribit_order_blocked("DeribitAdapter.create_order")

    async def place_order(self, *args: Any, **kwargs: Any) -> None:
        assert_deribit_order_blocked("DeribitAdapter.place_order")

    def __init__(
        self,
        credentials: ExchangeCredentials,
        ws_config: WSConfig,
        asset_configs: Dict[str, AssetConfig],
    ) -> None:
        self._creds      = credentials
        self._ws_cfg     = ws_config
        self._assets     = asset_configs
        self._exchange   : Optional[ccxtpro.deribit] = None
        self._rest_exchange: Optional[ccxtpro.deribit] = None
        self._health     = AdapterHealth()
        self._lock       = asyncio.Lock()
        self._ob_parse_fail_count = 0
        self._options_timeout_count = 0
        self._options_rest_timeout_s = OPTIONS_REST_TIMEOUT_S
        self._options_rest_attempts = OPTIONS_REST_ATTEMPTS

        # Data stores — symbol → snapshot
        self._tickers   : Dict[str, TickerSnapshot]      = {}
        self._orderbooks: Dict[str, OrderBookSnapshot]   = {}
        self._trades    : Dict[str, deque]               = defaultdict(lambda: deque(maxlen=2_000))
        self._chains    : Dict[str, OptionsChainSnapshot] = {}
        self._funding   : Dict[str, FundingSnapshot]     = {}
        self._oi        : Dict[str, OISnapshot]          = {}
        self._liquidations: Dict[str, deque]             = defaultdict(lambda: deque(maxlen=500))

        # Callbacks registered by engines
        self._trade_callbacks      : List[Callable] = []
        self._ticker_callbacks     : List[Callable] = []
        self._orderbook_callbacks  : List[Callable] = []
        self._options_callbacks    : List[Callable] = []
        self._liquidation_callbacks: List[Callable] = []

        # Internal control
        self._running       = False
        self._tasks         : List[asyncio.Task] = []
        self._cb_tasks      = CallbackTaskTracker("deribit")
        self._circuit_open  = False
        self._consec_errors = 0
        self._last_seq      : Dict[str, int] = {}
        self._seq_gaps      : int = 0

    # ──────────────────────────────────────────────────────────────────────────
    #  Setup & Lifecycle
    # ──────────────────────────────────────────────────────────────────────────
    def _build_exchange(self) -> ccxtpro.deribit:
        cfg: Dict[str, Any] = {
            "enableRateLimit": True,
            "rateLimit"      : 50,
            "options"        : {"defaultType": "future"},
        }
        if self._creds.has_credentials:
            cfg["apiKey"] = self._creds.api_key
            cfg["secret"] = self._creds.api_secret
        if self._creds.testnet:
            cfg["urls"] = {"api": {"ws": "wss://test.deribit.com/ws/api/v2"}}
            logger.info("Deribit adapter in TESTNET mode")
        return ccxtpro.deribit(cfg)

    def _rest_client(self) -> Optional[ccxtpro.deribit]:
        """Dedicated REST/options client. Never the WS instance."""
        return self._rest_exchange if self._rest_exchange is not None else self._exchange

    async def _rebuild_rest(self) -> None:
        """Rebuild only the REST client. Does not touch the WS client."""
        old = self._rest_exchange
        self._rest_exchange = self._build_exchange()
        if old is not None and old is not self._exchange:
            try:
                await old.close()
            except Exception as exc:
                logger.debug("Deribit REST close during rebuild: %s", exc)

    async def connect(self) -> None:
        """Initialise exchange, start all background streaming tasks."""
        self._exchange = self._build_exchange()
        self._rest_exchange = self._build_exchange()
        self._running  = True
        self._health.ws_connected = True

        # Determine which symbols to subscribe based on asset configs
        perp_symbols  = [a.perp_symbol_deribit for a in self._assets.values() if a.enabled]
        spot_symbols  = [a.spot_symbol_deribit  for a in self._assets.values() if a.enabled]
        currencies    = list({a.options_currency for a in self._assets.values() if a.enabled})

        for sym in perp_symbols + spot_symbols:
            self._tasks.append(asyncio.create_task(self._stream_ticker(sym),    name=f"drb:ticker:{sym}"))
            self._tasks.append(asyncio.create_task(self._stream_orderbook(sym), name=f"drb:ob:{sym}"))
            self._tasks.append(asyncio.create_task(self._stream_trades(sym),    name=f"drb:trades:{sym}"))

        for sym in perp_symbols:
            self._tasks.append(asyncio.create_task(
                self._stream_liquidations(sym), name=f"drb:liq:{sym}"
            ))

        for currency in currencies:
            self._tasks.append(asyncio.create_task(
                self._stream_options_chain(currency), name=f"drb:options:{currency}"
            ))
            self._tasks.append(asyncio.create_task(
                self._poll_funding(currency),         name=f"drb:funding:{currency}"
            ))

        self._tasks.append(asyncio.create_task(self._heartbeat_loop(), name="drb:heartbeat"))
        logger.info(
            "DeribitAdapter started: %d stream tasks, currencies=%s",
            len(self._tasks), currencies,
        )

    async def shutdown(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._cb_tasks.shutdown()
        if self._exchange:
            try:
                await self._exchange.close()
            except Exception:
                pass
            self._exchange = None
        if self._rest_exchange:
            try:
                await self._rest_exchange.close()
            except Exception:
                pass
            self._rest_exchange = None
        logger.info("DeribitAdapter shut down cleanly")

    # ──────────────────────────────────────────────────────────────────────────
    #  Reconnect / Circuit Breaker  (Spec §46)
    # ──────────────────────────────────────────────────────────────────────────
    async def _reconnect(self, label: str) -> None:
        """
        Rebuild the WS client only. The dedicated REST/options client is left
        open so book-summary polling cannot be killed by one watch_* failure.
        """
        lock = getattr(self, "_lock", None)
        if lock is None:
            await self._reconnect_ws(label)
            return
        async with lock:
            await self._reconnect_ws(label)

    async def _reconnect_ws(self, label: str) -> None:
        self._health.reconnect_count += 1
        delay = self._ws_cfg.reconnect_base_delay_s
        for attempt in range(1, self._ws_cfg.reconnect_attempts + 1):
            if not self._running:
                return
            logger.warning(
                "Deribit WS reconnect attempt %d/%d for %s (delay=%.1fs) — REST client kept",
                attempt, self._ws_cfg.reconnect_attempts, label, delay,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2.0, self._ws_cfg.reconnect_max_delay_s)
            try:
                old_ws = self._exchange
                self._exchange = self._build_exchange()
                if old_ws is not None and old_ws is not self._rest_exchange:
                    try:
                        await old_ws.close()
                    except Exception as exc:
                        logger.debug("Deribit old WS close: %s", exc)
                self._health.ws_connected = True
                self._consec_errors = 0
                self._circuit_open  = False
                logger.info("Deribit WS reconnected for %s (REST client untouched)", label)
                return
            except Exception as exc:
                logger.error("Reconnect attempt %d failed: %s", attempt, exc)
        logger.critical(
            "Deribit WS: all %d reconnect attempts exhausted for %s",
            self._ws_cfg.reconnect_attempts, label,
        )
        self._health.ws_connected = False
        self._circuit_open = True

    def _record_error(self) -> None:
        self._consec_errors += 1
        self._health.error_count += 1
        if self._consec_errors >= self._ws_cfg.circuit_breaker_errors:
            self._circuit_open = True
            logger.error(
                "Deribit circuit breaker OPEN after %d consecutive errors",
                self._consec_errors,
            )

    def _dispatch(self, cb: Callable, *args: Any) -> None:
        """Invoke a callback, scheduling coroutines and running sync callbacks inline.

        Some registered callbacks are plain synchronous functions (e.g. the
        Phase 0 benchmark harness ``on_trade``), which return ``None``. Wrapping
        those in ``asyncio.ensure_future`` would raise
        ``TypeError: An asyncio.Future, a coroutine or an awaitable is required``
        and tear down the surrounding stream loop. Coroutine callbacks are
        scheduled as tracked tasks.
        """
        self._cb_tasks.schedule(cb, *args)

    # ──────────────────────────────────────────────────────────────────────────
    #  Heartbeat  (Spec §6)
    # ──────────────────────────────────────────────────────────────────────────
    async def _heartbeat_loop(self) -> None:
        while self._running:
            await asyncio.sleep(self._ws_cfg.heartbeat_interval_s)
            if self._rest_client() and self._health.ws_connected:
                try:
                    t0 = time.time()
                    await self._rest_client().fetch_time()
                    latency_ms = (time.time() - t0) * 1_000.0
                    self._health.last_heartbeat_s = time.time()
                    self._health.latency_ms = latency_ms
                    self._health.recompute_score()
                    logger.debug("Deribit heartbeat OK, latency=%.1fms", latency_ms)
                except Exception as exc:
                    logger.warning("Deribit heartbeat failed: %s", exc)
                    self._record_error()
                    self._health.recompute_score()

    # ──────────────────────────────────────────────────────────────────────────
    #  Ticker Stream
    # ──────────────────────────────────────────────────────────────────────────
    async def _stream_ticker(self, symbol: str) -> None:
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                raw = await self._exchange.watch_ticker(symbol)
                snap = self._parse_ticker(symbol, raw)
                self._tickers[symbol] = snap
                for cb in self._ticker_callbacks:
                    self._dispatch(cb, snap)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Deribit ticker stream error [%s]: %s", symbol, exc)
                self._record_error()
                await self._reconnect(f"ticker:{symbol}")

    def _parse_ticker(self, symbol: str, raw: Dict[str, Any]) -> TickerSnapshot:
        info = raw.get("info", {})
        mark  = float(raw.get("mark", 0) or info.get("mark_price", 0) or 0)
        index = float(raw.get("index", 0) or info.get("index_price", 0) or 0)
        last  = float(raw.get("last",  0) or 0)
        bid   = float(raw.get("bid",   0) or 0)
        ask   = float(raw.get("ask",   0) or 0)
        fr    = float(info.get("funding_8h", 0) or info.get("current_funding", 0) or 0)
        oi_raw = raw.get("openInterest")
        if oi_raw is None:
            oi_raw = info.get("open_interest")
        try:
            oi = float(oi_raw) if oi_raw is not None else 0.0
        except (TypeError, ValueError):
            oi = 0.0
            oi_raw = None
        vol   = float(raw.get("quoteVolume", 0) or raw.get("baseVolume", 0) or 0)
        basis = (mark - index) / index * 100.0 if index > 0 else 0.0

        snap = TickerSnapshot(
            symbol=symbol, bid=bid, ask=ask, last=last,
            mark_price=mark, index_price=index,
            funding_rate=fr, open_interest=oi, volume_24h=vol, basis=basis,
            ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.PERP_PRICE,
                exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
                source_exchange="deribit",
            ),
        )
        snap.freshness.touch()
        # Official: perpetual/inverse open_interest is USD. Do not × index.
        # RawCapture reads get_oi()/_oi, not ticker.open_interest.
        if symbol.endswith("-PERPETUAL") and oi_raw is not None:
            oi_snap = OISnapshot(
                symbol=symbol, exchange="deribit",
                oi=oi, oi_usd=oi, ts_ms=snap.ts_ms,
            )
            oi_snap.freshness.touch()
            self._oi[symbol] = oi_snap
        return snap

    # ──────────────────────────────────────────────────────────────────────────
    #  Order-Book Stream
    # ──────────────────────────────────────────────────────────────────────────
    async def _stream_orderbook(self, symbol: str) -> None:
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                raw = await self._exchange.watch_order_book(symbol, limit=50)
                snap = self._parse_orderbook(symbol, raw)
                self._orderbooks[symbol] = snap
                for cb in self._orderbook_callbacks:
                    self._dispatch(cb, snap)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Deribit OB stream error [%s]: %s", symbol, exc)
                self._record_error()
                await self._reconnect(f"orderbook:{symbol}")

    def _parse_orderbook(self, symbol: str, raw: Dict[str, Any]) -> OrderBookSnapshot:
        raw_bids = raw.get("bids") or []
        raw_asks = raw.get("asks") or []
        bids = parse_book_levels(raw_bids)
        asks = parse_book_levels(raw_asks)
        skipped = max(0, len(raw_bids) - len(bids)) + max(0, len(raw_asks) - len(asks))
        if skipped:
            self._ob_parse_fail_count = getattr(self, "_ob_parse_fail_count", 0) + skipped
        snap = OrderBookSnapshot(
            symbol=symbol, bids=bids, asks=asks, ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.SPOT_ORDERBOOK,
                exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
                source_exchange="deribit",
            ),
        )
        snap.freshness.touch()
        return snap

    # ──────────────────────────────────────────────────────────────────────────
    #  Trades Stream
    # ──────────────────────────────────────────────────────────────────────────
    async def _stream_trades(self, symbol: str) -> None:
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                raw_trades = await self._exchange.watch_trades(symbol)
                for raw in raw_trades:
                    rec = self._parse_trade(symbol, raw)
                    self._note_sequence(f"trades:{symbol}", raw)
                    self._trades[symbol].append(rec)
                    for cb in self._trade_callbacks:
                        self._dispatch(cb, rec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Deribit trades stream error [%s]: %s", symbol, exc)
                self._record_error()
                await self._reconnect(f"trades:{symbol}")

    def _parse_trade(self, symbol: str, raw: Dict[str, Any]) -> TradeRecord:
        price    = float(raw.get("price", 0) or 0)
        amount   = float(raw.get("amount", 0) or raw.get("size", 0) or 0)
        side     = str(raw.get("side", "buy")).lower()
        notional = price * amount
        ts_ms    = float(raw.get("timestamp", _now_ms()) or _now_ms())
        return TradeRecord(
            symbol=symbol, price=price, amount=amount,
            side=side, notional=notional,
            trade_id=str(raw.get("id", "")),
            ts_ms=ts_ms,
        )

    # ──────────────────────────────────────────────────────────────────────────
    #  Options Chain — REST book-summary poll  (Spec §19, TTL 5 s)
    #  Per-strike WS is intentionally NOT used: BTC has 1k+ instruments and
    #  would exhaust connection budgets. REST get_book_summary_by_currency
    #  returns the full chain in one call; 2 s cadence keeps age << 5 s TTL.
    # ──────────────────────────────────────────────────────────────────────────
    async def _stream_options_chain(self, currency: str) -> None:
        interval = max(1.0, float(getattr(self._ws_cfg, "options_poll_interval_s", 2.0)))
        while self._running:
            # REST options poll is independent of the WS circuit breaker.
            try:
                chain = await self._fetch_options_chain_snapshot(currency)
                if chain is not None and chain.strikes:
                    self._chains[currency] = chain
                    for cb in self._options_callbacks:
                        self._dispatch(cb, chain, None)
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Options chain poll error [%s]: %s", currency, exc)
                self._record_error()
                await asyncio.sleep(min(10.0, interval * 2.0))

    async def _fetch_options_chain_snapshot(self, currency: str) -> Optional[OptionsChainSnapshot]:
        """Fetch Deribit book summary for every option on `currency` and normalise."""
        timeout = float(getattr(self, "_options_rest_timeout_s", OPTIONS_REST_TIMEOUT_S))
        attempts = int(getattr(self, "_options_rest_attempts", OPTIONS_REST_ATTEMPTS))
        rows: List[Dict[str, Any]] = []
        last_exc: Optional[BaseException] = None
        for attempt in range(1, max(1, attempts) + 1):
            client = self._rest_client()
            if client is None:
                last_exc = RuntimeError("Deribit REST client missing")
                break
            try:
                raw = await asyncio.wait_for(
                    client.public_get_get_book_summary_by_currency({
                        "currency": currency,
                        "kind": "option",
                    }),
                    timeout=timeout,
                )
                if isinstance(raw, list):
                    rows = raw
                elif isinstance(raw, dict):
                    rows = raw.get("result") or raw.get("data") or []
                else:
                    rows = []
                if rows:
                    break
            except asyncio.TimeoutError as exc:
                last_exc = exc
                self._options_timeout_count = getattr(self, "_options_timeout_count", 0) + 1
                logger.warning(
                    "Deribit options REST timeout [%s] attempt %d/%d (%.1fs)",
                    currency, attempt, attempts, timeout,
                )
            except Exception as exc:
                last_exc = exc
                logger.debug(
                    "public_get_get_book_summary_by_currency failed [%s] attempt %d: %s — trying fetch_tickers",
                    currency, attempt, exc,
                )
                try:
                    tickers = await asyncio.wait_for(
                        client.fetch_tickers(params={"currency": currency, "kind": "option"}),
                        timeout=timeout,
                    )
                    prefix = f"{currency.upper()}-"
                    rows = []
                    if isinstance(tickers, dict):
                        for inst, ticker in tickers.items():
                            if not isinstance(ticker, dict):
                                continue
                            info = ticker.get("info") or {}
                            name = info.get("instrument_name") or inst
                            if str(name).startswith(prefix) and str(name).count("-") == 3:
                                rows.append(info if info else ticker)
                    if rows:
                        break
                except asyncio.TimeoutError as exc2:
                    last_exc = exc2
                    self._options_timeout_count = getattr(self, "_options_timeout_count", 0) + 1
                    logger.warning(
                        "Deribit options fetch_tickers timeout [%s] attempt %d/%d",
                        currency, attempt, attempts,
                    )
                except Exception as exc2:
                    last_exc = exc2
                    logger.error(
                        "Deribit options fetch failed for %s attempt %d: %s",
                        currency, attempt, exc2,
                    )
                    closed = "closed" in f"{exc} {exc2}".lower()
                    if closed:
                        try:
                            await self._rebuild_rest()
                        except Exception as rebuild_exc:
                            logger.warning("Deribit REST rebuild failed: %s", rebuild_exc)
            if attempt < attempts:
                await asyncio.sleep(0.2)
        if not rows:
            if last_exc is not None:
                logger.warning("Deribit options chain empty after %d attempts [%s]: %s", attempts, currency, last_exc)
            return None

        chain = OptionsChainSnapshot(
            currency=currency,
            exchange="deribit",
            ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.OPTIONS_CHAIN,
                exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
                source_exchange="deribit",
            ),
        )
        spot_acc: List[float] = []
        for item in rows:
            strike_obj = self._parse_option_book_row(item)
            if strike_obj is None:
                continue
            chain.strikes[strike_obj.instrument] = strike_obj
            if strike_obj.underlying > 0:
                spot_acc.append(strike_obj.underlying)
        if spot_acc:
            chain.spot_ref = sum(spot_acc) / len(spot_acc)
        else:
            chain.spot_ref = self.get_spot_ref(currency)
        chain.freshness.touch()
        logger.debug(
            "Deribit options chain %s: %d strikes, spot_ref=%.2f, age_ms will be 0",
            currency, len(chain.strikes), chain.spot_ref,
        )
        return chain

    def _parse_option_book_row(self, item: Dict[str, Any]) -> Optional[OptionStrike]:
        """Parse a Deribit book-summary or ticker-info row into OptionStrike."""
        try:
            instrument = str(
                item.get("instrument_name")
                or item.get("instrument")
                or item.get("symbol")
                or ""
            )
            parts = instrument.split("-")
            if len(parts) != 4:
                return None
            _ccy, expiry_str, strike_str, type_char = parts
            opt_type = "call" if type_char.upper() == "C" else "put"
            strike = float(strike_str)
            expiry_ts = self._parse_deribit_expiry(expiry_str)

            greeks = item.get("greeks") or {}
            stats = item.get("stats") or {}

            mark_iv_raw = item.get("mark_iv", item.get("markIv", 0)) or 0
            iv = float(mark_iv_raw)
            if iv > 1.5:          # Deribit publishes percent (e.g. 55.2)
                iv = iv / 100.0

            bid_iv_raw = float(item.get("bid_iv", 0) or 0)
            ask_iv_raw = float(item.get("ask_iv", 0) or 0)
            iv_bid = bid_iv_raw / 100.0 if bid_iv_raw > 1.5 else bid_iv_raw
            iv_ask = ask_iv_raw / 100.0 if ask_iv_raw > 1.5 else ask_iv_raw

            delta = float(greeks.get("delta", 0) or 0)
            gamma = float(greeks.get("gamma", 0) or 0)
            theta = float(greeks.get("theta", 0) or 0)
            vega = float(greeks.get("vega", 0) or 0)
            vanna = float(greeks.get("vanna", 0) or 0)
            charm = float(greeks.get("charm", 0) or 0)

            oi = float(item.get("open_interest", item.get("openInterest", 0)) or 0)
            volume = float(
                stats.get("volume", 0)
                or item.get("volume", 0)
                or item.get("baseVolume", 0)
                or 0
            )
            bid = float(item.get("bid_price", item.get("bid", 0)) or 0)
            ask = float(item.get("ask_price", item.get("ask", 0)) or 0)
            mark = float(item.get("mark_price", item.get("mark", 0)) or 0)
            underlying = float(
                item.get("underlying_price", item.get("underlyingPrice", 0)) or 0
            )
            oi_usd = oi * underlying if underlying > 0 else 0.0
            volume_usd = volume * underlying if underlying > 0 else 0.0

            return OptionStrike(
                instrument=instrument,
                expiry_str=expiry_str,
                strike=strike,
                opt_type=opt_type,
                expiry_ts=expiry_ts,
                iv=iv,
                iv_bid=iv_bid or iv,
                iv_ask=iv_ask or iv,
                delta=delta,
                gamma=gamma,
                theta=theta,
                vega=vega,
                vanna=vanna,
                charm=charm,
                oi=oi,
                oi_usd=oi_usd,
                volume=volume,
                volume_usd=volume_usd,
                bid=bid,
                ask=ask,
                mark=mark,
                underlying=underlying,
                ts_ms=_now_ms(),
            )
        except Exception as exc:
            logger.debug("Failed to parse option book row: %s", exc)
            return None

    def _parse_option_ticker(self, instrument: str, raw: Dict[str, Any]) -> Optional[OptionStrike]:
        """Parse a Deribit option ticker (WS) — kept for callers that still use it."""
        info = raw.get("info") or {}
        info.setdefault("instrument_name", instrument)
        if "greeks" not in info and "greeks" in raw:
            info["greeks"] = raw["greeks"]
        merged = dict(info)
        merged.setdefault("bid_price", raw.get("bid"))
        merged.setdefault("ask_price", raw.get("ask"))
        merged.setdefault("mark_price", raw.get("mark"))
        merged.setdefault("open_interest", raw.get("openInterest"))
        return self._parse_option_book_row(merged)

    @staticmethod
    def _parse_deribit_expiry(expiry_str: str) -> float:
        """Convert '31DEC21' / '28JUN2024' style strings to Unix timestamp (08:00 UTC)."""
        import datetime
        months = {
            "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4,
            "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8,
            "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
        }
        try:
            s = expiry_str.upper()
            for mon, num in months.items():
                if mon in s:
                    idx = s.index(mon)
                    day = int(s[:idx])
                    rest = s[idx + 3:]
                    year = int(rest) if len(rest) == 4 else 2000 + int(rest)
                    dt = datetime.datetime(year, num, day, 8, 0, tzinfo=datetime.timezone.utc)
                    return dt.timestamp()
            return time.time() + 30 * 86_400.0
        except Exception:
            return time.time() + 30 * 86_400.0

    # ──────────────────────────────────────────────────────────────────────────
    #  Liquidations  (Spec §25, TTL 2 s)
    # ──────────────────────────────────────────────────────────────────────────
    async def _stream_liquidations(self, symbol: str) -> None:
        interval = max(0.5, float(getattr(self._ws_cfg, "liquidation_poll_interval_s", 1.5)))
        use_ws = hasattr(self._exchange, "watch_liquidations")
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                raw_list: List[Dict[str, Any]] = []
                if use_ws:
                    try:
                        raw_list = await self._exchange.watch_liquidations(symbol)
                    except Exception:
                        use_ws = False
                        raw_list = []
                if not use_ws:
                    try:
                        rest = self._rest_client()
                        if rest is None:
                            raw_list = []
                        else:
                            raw_list = await asyncio.wait_for(
                                rest.fetch_liquidations(symbol),
                                timeout=float(getattr(self, "_options_rest_timeout_s", OPTIONS_REST_TIMEOUT_S)),
                            )
                    except Exception as exc:
                        logger.debug("Deribit fetch_liquidations [%s]: %s", symbol, exc)
                        raw_list = []
                    await asyncio.sleep(interval)

                if isinstance(raw_list, dict):
                    raw_list = [raw_list]
                for raw in raw_list or []:
                    rec = self._parse_liquidation(symbol, raw)
                    if rec is None:
                        continue
                    self._liquidations[symbol].append(rec)
                    for cb in self._liquidation_callbacks:
                        self._dispatch(cb, rec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Deribit liquidation stream error [%s]: %s", symbol, exc)
                self._record_error()
                await asyncio.sleep(interval)

    def _parse_liquidation(self, symbol: str, raw: Dict[str, Any]) -> Optional[LiquidationRecord]:
        try:
            info = raw.get("info") or {}
            price = float(raw.get("price", 0) or info.get("price", 0) or 0)
            amount = float(raw.get("amount", 0) or raw.get("contracts", 0) or info.get("amount", 0) or 0)
            side_raw = str(raw.get("side") or info.get("side") or info.get("direction") or "").lower()
            # Deribit: 'buy' liquidation of a short, 'sell' liquidation of a long
            if side_raw in ("sell", "short", "long"):
                side = "long" if side_raw in ("sell", "long") else "short"
            else:
                side = "long"
            notional = float(raw.get("cost", 0) or 0) or (price * amount)
            ts_ms = float(raw.get("timestamp", _now_ms()) or _now_ms())
            if price <= 0 or amount <= 0:
                return None
            return LiquidationRecord(
                symbol=symbol,
                exchange="deribit",
                side=side,
                price=price,
                amount=amount,
                notional=notional,
                ts_ms=ts_ms,
            )
        except Exception as exc:
            logger.debug("Failed to parse Deribit liquidation: %s", exc)
            return None

    def _note_sequence(self, channel: str, raw: Dict[str, Any]) -> None:
        """Instrument trade_seq gaps only. Logs a warning; does not drop the trade."""
        seq_i = extract_deribit_trade_seq(raw)
        if seq_i is None:
            return
        prev = self._last_seq.get(channel)
        if prev is not None and seq_i > prev + 1 and self._ws_cfg.sequence_gap_reset:
            self._seq_gaps += 1
            logger.warning(
                "Deribit trade_seq gap on %s: prev=%s next=%s (gaps=%d)",
                channel, prev, seq_i, self._seq_gaps,
            )
        self._last_seq[channel] = seq_i

    # ──────────────────────────────────────────────────────────────────────────
    #  Funding Rate Poll  (Spec §28, TTL=30 000 ms)
    # ──────────────────────────────────────────────────────────────────────────
    async def _poll_funding(self, currency: str) -> None:
        """Poll funding every 25 s (within 30 s TTL)."""
        perp_symbol = f"{currency}-PERPETUAL"
        while self._running:
            try:
                rest = self._rest_client()
                if rest is None:
                    await asyncio.sleep(25.0)
                    continue
                raw = await asyncio.wait_for(
                    rest.fetch_funding_rate(perp_symbol),
                    timeout=float(getattr(self, "_options_rest_timeout_s", OPTIONS_REST_TIMEOUT_S)),
                )
                snap = FundingSnapshot(
                    symbol=perp_symbol,
                    rate=float(raw.get("fundingRate", 0) or 0),
                    next_funding=float(raw.get("nextFundingDatetime", 0) or 0),
                    ts_ms=_now_ms(),
                    freshness=FreshnessMeta(
                        ttl_ms=TTL.FUNDING,
                        exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
                        source_exchange="deribit",
                    ),
                )
                snap.rate_annual = snap.rate * 3 * 365 * 100   # 3 fundings/day → APR %
                snap.freshness.touch()
                self._funding[perp_symbol] = snap
                # Perp OI is on public/ticker (USD for inverse), not funding.
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Funding poll error [%s]: %s", currency, exc)
                self._record_error()
            await asyncio.sleep(25.0)

    # ──────────────────────────────────────────────────────────────────────────
    #  Public Data-Access API with Freshness Enforcement  (Spec §4.A, §10, §11)
    # ──────────────────────────────────────────────────────────────────────────
    def get_ticker(self, symbol: str) -> Tuple[Optional[TickerSnapshot], DataStatus]:
        snap = self._tickers.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        status = snap.freshness.check()
        return snap, status

    def get_orderbook(self, symbol: str) -> Tuple[Optional[OrderBookSnapshot], DataStatus]:
        snap = self._orderbooks.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        status = snap.freshness.check()
        return snap, status

    def get_trades(self, symbol: str, max_age_ms: float = TTL.SPOT_TRADES_CVD) -> List[TradeRecord]:
        cutoff = _now_ms() - max_age_ms
        return [t for t in self._trades.get(symbol, []) if t.ts_ms >= cutoff]

    def get_options_chain(self, currency: str) -> Tuple[Optional[OptionsChainSnapshot], DataStatus]:
        """
        Spec §4.A STALE RULE: If options chain STALE > 5 s → caller must block trade.
        This method returns the status; caller is responsible for enforcement.
        """
        chain = self._chains.get(currency)
        if chain is None:
            return None, DataStatus.MISSING
        status = chain.freshness.check()
        return chain, status

    def get_funding(self, symbol: str) -> Tuple[Optional[FundingSnapshot], DataStatus]:
        snap = self._funding.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        return snap, snap.freshness.check()

    def get_oi(self, symbol: str) -> Tuple[Optional[OISnapshot], DataStatus]:
        snap = self._oi.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        return snap, snap.freshness.check()

    def get_recent_liquidations(
        self, symbol: str, window_ms: float = TTL.LIQUIDATIONS
    ) -> List[LiquidationRecord]:
        cutoff = _now_ms() - window_ms
        return [lq for lq in self._liquidations.get(symbol, []) if lq.ts_ms >= cutoff]

    # ──────────────────────────────────────────────────────────────────────────
    #  Comprehensive Freshness Check  (Spec §11, §41)
    # ──────────────────────────────────────────────────────────────────────────
    def check_all_fresh(self, currency: str, asset: AssetConfig) -> Dict[str, DataStatus]:
        """
        Returns a dict of data-type → DataStatus.
        Any STALE entry = caller must block trade.
        """
        perp_sym = asset.perp_symbol_deribit
        results: Dict[str, DataStatus] = {}

        _, results["ticker"]       = self.get_ticker(perp_sym)
        _, results["orderbook"]    = self.get_orderbook(perp_sym)
        _, results["options_chain"]= self.get_options_chain(currency)
        _, results["funding"]      = self.get_funding(perp_sym)
        _, results["oi"]           = self.get_oi(perp_sym)

        stale_count = sum(1 for s in results.values() if s in (DataStatus.STALE, DataStatus.MISSING))
        if stale_count > 0:
            logger.warning(
                "Deribit freshness check FAILED: %d stale/missing feeds — %s",
                stale_count,
                {k: v.name for k, v in results.items() if v != DataStatus.VALID},
            )
        return results

    def is_options_chain_fresh(self, currency: str) -> bool:
        """Spec §4.A: STALE RULE shortcut for options chain."""
        chain, status = self.get_options_chain(currency)
        return status == DataStatus.VALID

    # ──────────────────────────────────────────────────────────────────────────
    #  Callback Registration
    # ──────────────────────────────────────────────────────────────────────────
    def on_trade(self, cb: Callable) -> None:
        self._trade_callbacks.append(cb)

    def on_ticker(self, cb: Callable) -> None:
        self._ticker_callbacks.append(cb)

    def on_orderbook(self, cb: Callable) -> None:
        self._orderbook_callbacks.append(cb)

    def on_options(self, cb: Callable) -> None:
        self._options_callbacks.append(cb)

    def on_liquidation(self, cb: Callable) -> None:
        self._liquidation_callbacks.append(cb)

    # ──────────────────────────────────────────────────────────────────────────
    #  Health
    # ──────────────────────────────────────────────────────────────────────────
    def feed_diagnostics(self) -> Dict[str, Any]:
        """Periodic feed snapshot for BTC/ETH chain age and parse/REST failures."""
        chains: Dict[str, Any] = {}
        for ccy, chain in self._chains.items():
            chains[ccy] = {
                "age_ms": None if chain.freshness.last_update_ms <= 0 else round(chain.freshness.age_ms, 1),
                "strikes": len(chain.strikes),
                "spot": round(chain.spot_ref, 4) if chain.spot_ref else 0.0,
                "fresh": bool(chain.freshness.is_fresh),
            }
        return {
            "ws_connected": bool(self._health.ws_connected),
            "reconnects": int(self._health.reconnect_count),
            "ob_parse_fail": int(getattr(self, "_ob_parse_fail_count", 0)),
            "options_timeouts": int(getattr(self, "_options_timeout_count", 0)),
            "circuit_open": bool(self._circuit_open),
            "chains": chains,
        }

    def get_health(self) -> AdapterHealth:
        self._health.recompute_score()
        return self._health

    @property
    def health_score(self) -> int:
        return self._health.recompute_score()

    @property
    def is_healthy(self) -> bool:
        return self._health.recompute_score() >= 50

    # ──────────────────────────────────────────────────────────────────────────
    #  Convenience: Spot reference price from index
    # ──────────────────────────────────────────────────────────────────────────
    def get_spot_ref(self, currency: str) -> float:
        """Best estimate of spot price from Deribit index price."""
        asset = self._get_asset_for_currency(currency)
        if asset is None:
            return 0.0
        ticker, status = self.get_ticker(asset.perp_symbol_deribit)
        if ticker and status == DataStatus.VALID and ticker.index_price > 0:
            return ticker.index_price
        # Fallback to last traded
        if ticker and ticker.last > 0:
            return ticker.last
        return 0.0

    def _get_asset_for_currency(self, currency: str) -> Optional[AssetConfig]:
        for a in self._assets.values():
            if a.options_currency.upper() == currency.upper():
                return a
        return None
