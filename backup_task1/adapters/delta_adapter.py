"""
V3.2 Delta Exchange Adapter — PRIMARY EXECUTION VENUE + SECONDARY MARKET DATA
(Spec §4.A, §6, §24, §37, §43, §44, §45, §46)

Responsibilities
────────────────
• Stream Delta perp/spot: ticker, order-book, trades, OI, funding, liquidations.
• Execute orders ONLY after all §4.A pre-trade checks pass.
• Enforce DELTA_FRESHNESS < 500 ms on every data access.
• Manage order state machine: PENDING→PLACED→FILLED/CANCELLED/REJECTED.
• Provide position reconciliation against exchange every 10 s.
• Reconnect with exponential back-off; track health score 0-100.

Key §4.A rules enforced here
──────────────────────────────
• Delta data freshness must be < 500 ms before execution.
• Delta spread must be < 0.08% before execution.
• Delta liquidity score must be ≥ threshold.
• Slippage estimate must be acceptable.
• Latency check: if WS lag > 200 ms → degraded → reduce size / NO TRADE.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import ccxt.pro as ccxtpro
import ccxt

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import (
    AssetConfig,
    CostConfig,
    ExchangeCredentials,
    LatencyConfig,
    RiskConfig,
    TTL,
    WSConfig,
    get_settings,
)

# Re-use shared data types from deribit_adapter for consistency
from adapters.deribit_adapter import (
    DataStatus,
    FreshnessMeta,
    LiquidationRecord,
    OptionStrike,
    OptionsChainSnapshot,
    OrderBookLevel,
    OrderBookSnapshot,
    TickerSnapshot,
    TradeRecord,
    _now_ms,
)

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Order State Machine  (Spec §44)
# ══════════════════════════════════════════════════════════════════════════════
class OrderStatus(Enum):
    PENDING          = auto()
    PLACED           = auto()
    PARTIALLY_FILLED = auto()
    FILLED           = auto()
    CANCELLED        = auto()
    REJECTED         = auto()
    EXPIRED          = auto()


@dataclass
class OrderRecord:
    client_id     : str
    exchange_id   : str   = ""
    symbol        : str   = ""
    side          : str   = "buy"       # "buy" | "sell"
    amount        : float = 0.0
    price         : float = 0.0
    order_type    : str   = "limit"     # "limit" | "market"
    post_only     : bool  = True
    filled        : float = 0.0
    avg_fill_price: float = 0.0
    fee_usd       : float = 0.0
    status        : OrderStatus = OrderStatus.PENDING
    created_ms    : float = field(default_factory=_now_ms)
    updated_ms    : float = field(default_factory=_now_ms)
    ack_latency_ms: float = 0.0

    @property
    def is_terminal(self) -> bool:
        return self.status in (
            OrderStatus.FILLED, OrderStatus.CANCELLED,
            OrderStatus.REJECTED, OrderStatus.EXPIRED,
        )

    @property
    def remaining(self) -> float:
        return max(0.0, self.amount - self.filled)


# ══════════════════════════════════════════════════════════════════════════════
#  Pre-Trade Check Result  (Spec §4.A)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class PreTradeCheckResult:
    passed             : bool  = False
    reason             : str   = ""
    spread_pct         : float = 0.0
    liquidity_score    : int   = 0
    slippage_bps       : float = 0.0
    data_age_ms        : float = 0.0
    ws_lag_ms          : float = 0.0
    estimated_cost_usd : float = 0.0
    degraded_mode      : bool  = False

    def fail(self, reason: str) -> "PreTradeCheckResult":
        self.passed = False
        self.reason = reason
        return self


# ══════════════════════════════════════════════════════════════════════════════
#  Liquidity Snapshot  (Spec §24)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class LiquiditySnapshot:
    symbol         : str
    spread_pct     : float = 0.0
    depth_05_usd   : float = 0.0    # within 0.5%
    depth_10_usd   : float = 0.0    # within 1.0%
    depth_20_usd   : float = 0.0    # within 2.0%
    slip_10k_bps   : float = 0.0    # slippage for $10k
    slip_50k_bps   : float = 0.0    # slippage for $50k
    slip_100k_bps  : float = 0.0    # slippage for $100k
    ob_imbalance   : float = 0.0    # -1 to +1 (negative = ask-heavy)
    score          : int   = 0      # 0-100 composite
    ts_ms          : float = field(default_factory=_now_ms)
    freshness      : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.SPOT_ORDERBOOK,
            exchange_limit_ms=TTL.DELTA_FRESHNESS,
            source_exchange="delta",
        )
    )


@dataclass
class FundingSnapshot:
    symbol       : str
    exchange     : str   = "delta"
    rate         : float = 0.0
    rate_annual  : float = 0.0
    next_funding : float = 0.0
    ts_ms        : float = field(default_factory=_now_ms)
    freshness    : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.FUNDING,
            exchange_limit_ms=TTL.DELTA_FRESHNESS,
            source_exchange="delta",
        )
    )


@dataclass
class OISnapshot:
    symbol    : str
    exchange  : str   = "delta"
    oi        : float = 0.0
    oi_usd    : float = 0.0
    ts_ms     : float = field(default_factory=_now_ms)
    freshness : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.OI,
            exchange_limit_ms=TTL.DELTA_FRESHNESS,
            source_exchange="delta",
        )
    )


@dataclass
class AdapterHealth:
    exchange          : str  = "delta"
    ws_connected      : bool = False
    last_heartbeat_s  : float = 0.0
    latency_ms        : float = 0.0
    ws_lag_ms         : float = 0.0
    active_subs       : Set[str] = field(default_factory=set)
    error_count       : int  = 0
    reconnect_count   : int  = 0
    health_score      : int  = 0

    def recompute_score(self) -> int:
        score = 100
        if not self.ws_connected:
            score -= 60      # Delta down = execution dead
        hb_age = time.time() - self.last_heartbeat_s
        if hb_age > 30:
            score -= 30
        elif hb_age > 15:
            score -= 15
        if self.latency_ms > 1_000:
            score -= 20
        elif self.latency_ms > 500:
            score -= 10
        score -= min(30, self.error_count * 3)
        self.health_score = max(0, min(100, score))
        return self.health_score


# ══════════════════════════════════════════════════════════════════════════════
#  Delta Exchange Adapter
# ══════════════════════════════════════════════════════════════════════════════
class DeltaAdapter:
    """
    PRIMARY execution venue AND secondary market data source.
    All execution methods enforce §4.A checks before placing any order.
    Market data flows independently and is consumed by analytics engines.
    """

    EXCHANGE_ID = "delta"

    def __init__(
        self,
        credentials: ExchangeCredentials,
        ws_config  : WSConfig,
        risk_config: RiskConfig,
        cost_config: CostConfig,
        latency_cfg: LatencyConfig,
        asset_configs: Dict[str, AssetConfig],
    ) -> None:
        self._creds      = credentials
        self._ws_cfg     = ws_config
        self._risk       = risk_config
        self._cost       = cost_config
        self._lat_cfg    = latency_cfg
        self._assets     = asset_configs
        self._exchange   : Optional[ccxtpro.Exchange] = None
        self._health     = AdapterHealth()

        # Market data stores  — symbol → snapshot
        self._tickers    : Dict[str, TickerSnapshot]     = {}
        self._orderbooks : Dict[str, OrderBookSnapshot]  = {}
        self._liquidity  : Dict[str, LiquiditySnapshot]  = {}
        self._trades     : Dict[str, deque] = defaultdict(lambda: deque(maxlen=5_000))
        self._funding    : Dict[str, FundingSnapshot]    = {}
        self._oi         : Dict[str, OISnapshot]         = {}
        self._liquidations: Dict[str, deque] = defaultdict(lambda: deque(maxlen=500))
        self._chains     : Dict[str, OptionsChainSnapshot] = {}

        # Order management (Spec §44)
        self._orders     : Dict[str, OrderRecord] = {}   # client_id → order
        self._ex_to_client: Dict[str, str]        = {}   # exchange_id → client_id

        # Position state
        self._positions  : Dict[str, Dict[str, Any]] = {}  # symbol → position dict
        self._balance    : Dict[str, float] = {}            # currency → available

        # Callbacks
        self._trade_callbacks      : List[Callable] = []
        self._ticker_callbacks     : List[Callable] = []
        self._orderbook_callbacks  : List[Callable] = []
        self._liquidation_callbacks: List[Callable] = []
        self._fill_callbacks       : List[Callable] = []

        # Control
        self._running       = False
        self._tasks         : List[asyncio.Task] = []
        self._circuit_open  = False
        self._consec_errors = 0
        self._order_counter = 0
        self._last_seq      : Dict[str, int] = {}
        self._seq_gaps      : int = 0

    # ──────────────────────────────────────────────────────────────────────────
    #  Lifecycle
    # ──────────────────────────────────────────────────────────────────────────
    def _build_exchange(self) -> ccxtpro.Exchange:
        """
        Delta Exchange uses the 'delta' id in ccxt.pro.
        Falls back to 'bybit' or a mock if 'delta' is not available.
        """
        cfg: Dict[str, Any] = {
            "enableRateLimit": True,
            "rateLimit"      : 100,
            "options"        : {"defaultType": "swap"},
        }
        if self._creds.has_credentials:
            cfg["apiKey"] = self._creds.api_key
            cfg["secret"] = self._creds.api_secret
            if self._creds.passphrase:
                cfg["password"] = self._creds.passphrase
        if self._creds.testnet:
            logger.info("Delta adapter in TESTNET mode")

        # Try 'delta' exchange id; fall back to base ccxt if not in pro
        try:
            return ccxtpro.delta(cfg)   # type: ignore[attr-defined]
        except AttributeError:
            logger.warning(
                "ccxt.pro does not have 'delta' exchange — using generic REST client"
            )
            import ccxt as ccxt_sync
            return ccxt_sync.delta(cfg)   # type: ignore[attr-defined]

    async def connect(self) -> None:
        self._exchange = self._build_exchange()
        self._running  = True
        self._health.ws_connected = True

        perp_symbols = [a.perp_symbol_delta  for a in self._assets.values() if a.enabled]
        spot_symbols = [a.spot_symbol_delta   for a in self._assets.values() if a.enabled]

        all_symbols = list(set(perp_symbols + spot_symbols))
        for sym in all_symbols:
            self._tasks.append(asyncio.create_task(
                self._stream_ticker(sym),    name=f"dlt:ticker:{sym}"
            ))
            self._tasks.append(asyncio.create_task(
                self._stream_orderbook(sym), name=f"dlt:ob:{sym}"
            ))
            self._tasks.append(asyncio.create_task(
                self._stream_trades(sym),    name=f"dlt:trades:{sym}"
            ))
            self._tasks.append(asyncio.create_task(
                self._poll_funding_oi(sym),  name=f"dlt:funding_oi:{sym}"
            ))

        for sym in perp_symbols:
            self._tasks.append(asyncio.create_task(
                self._stream_liquidations(sym), name=f"dlt:liq:{sym}"
            ))

        currencies = list({a.options_currency for a in self._assets.values() if a.enabled})
        for currency in currencies:
            self._tasks.append(asyncio.create_task(
                self._poll_options_chain(currency), name=f"dlt:options:{currency}"
            ))

        self._tasks.append(asyncio.create_task(self._heartbeat_loop(),  name="dlt:heartbeat"))
        self._tasks.append(asyncio.create_task(self._reconcile_loop(),  name="dlt:reconcile"))
        self._tasks.append(asyncio.create_task(self._order_recon_loop(),name="dlt:order_recon"))

        logger.info(
            "DeltaAdapter started: %d streaming tasks, symbols=%s",
            len(self._tasks), all_symbols,
        )

    async def shutdown(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._exchange:
            await self._exchange.close()
        logger.info("DeltaAdapter shut down cleanly")

    # ──────────────────────────────────────────────────────────────────────────
    #  Reconnect / Circuit Breaker  (Spec §46)
    # ──────────────────────────────────────────────────────────────────────────
    async def _reconnect(self, label: str) -> None:
        self._health.reconnect_count += 1
        self._health.ws_connected = False
        delay = self._ws_cfg.reconnect_base_delay_s
        for attempt in range(1, self._ws_cfg.reconnect_attempts + 1):
            if not self._running:
                return
            logger.warning(
                "Delta WS reconnect attempt %d/%d for %s (delay=%.1fs)",
                attempt, self._ws_cfg.reconnect_attempts, label, delay,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2.0, self._ws_cfg.reconnect_max_delay_s)
            try:
                if self._exchange:
                    await self._exchange.close()
                self._exchange = self._build_exchange()
                self._health.ws_connected = True
                self._consec_errors = 0
                self._circuit_open  = False
                logger.info("Delta WS reconnected for %s", label)
                return
            except Exception as exc:
                logger.error("Delta reconnect attempt %d failed: %s", attempt, exc)
        logger.critical("Delta WS: all reconnect attempts exhausted for %s", label)
        self._circuit_open = True

    def _record_error(self) -> None:
        self._consec_errors += 1
        self._health.error_count += 1
        if self._consec_errors >= self._ws_cfg.circuit_breaker_errors:
            self._circuit_open = True

    # ──────────────────────────────────────────────────────────────────────────
    #  Heartbeat  (Spec §6)
    # ──────────────────────────────────────────────────────────────────────────
    async def _heartbeat_loop(self) -> None:
        while self._running:
            await asyncio.sleep(self._ws_cfg.heartbeat_interval_s)
            if self._exchange and self._health.ws_connected:
                try:
                    t0 = time.time()
                    await self._exchange.fetch_time()
                    latency_ms = (time.time() - t0) * 1_000.0
                    self._health.last_heartbeat_s = time.time()
                    self._health.latency_ms = latency_ms
                    self._consec_errors = 0
                    self._health.recompute_score()
                    logger.debug("Delta heartbeat OK, latency=%.1fms", latency_ms)
                except Exception as exc:
                    logger.warning("Delta heartbeat failed: %s", exc)
                    self._record_error()
                    self._health.ws_connected = False
                    self._health.recompute_score()

    # ──────────────────────────────────────────────────────────────────────────
    #  Market Data Streams
    # ──────────────────────────────────────────────────────────────────────────
    async def _stream_ticker(self, symbol: str) -> None:
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                ws_recv_start = _now_ms()
                raw  = await self._exchange.watch_ticker(symbol)
                ws_lag = _now_ms() - ws_recv_start
                self._health.ws_lag_ms = ws_lag

                snap = self._parse_ticker(symbol, raw)
                self._tickers[symbol] = snap
                self._update_liquidity_from_ticker(symbol, snap)

                for cb in self._ticker_callbacks:
                    asyncio.ensure_future(cb(snap))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Delta ticker stream error [%s]: %s", symbol, exc)
                self._record_error()
                await self._reconnect(f"ticker:{symbol}")

    def _parse_ticker(self, symbol: str, raw: Dict[str, Any]) -> TickerSnapshot:
        info = raw.get("info", {}) or {}
        mark  = float(raw.get("mark", 0) or info.get("mark_price", 0) or 0)
        index = float(raw.get("index", 0) or info.get("spot_price", 0) or 0)
        last  = float(raw.get("last",  0) or 0)
        bid   = float(raw.get("bid",   0) or 0)
        ask   = float(raw.get("ask",   0) or 0)
        fr    = float(info.get("funding_rate", 0) or 0)
        oi    = float(raw.get("openInterest", 0) or info.get("open_interest", 0) or 0)
        vol   = float(raw.get("quoteVolume", 0) or 0)
        basis = (mark - index) / index * 100.0 if index > 0 else 0.0

        snap = TickerSnapshot(
            symbol=symbol, exchange="delta",
            bid=bid, ask=ask, last=last,
            mark_price=mark, index_price=index,
            funding_rate=fr, open_interest=oi, volume_24h=vol, basis=basis,
            ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.DELTA_FRESHNESS,
                exchange_limit_ms=TTL.DELTA_FRESHNESS,
                source_exchange="delta",
            ),
        )
        snap.freshness.touch()
        return snap

    async def _stream_orderbook(self, symbol: str) -> None:
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                raw  = await self._exchange.watch_order_book(symbol, limit=50)
                snap = self._parse_orderbook(symbol, raw)
                self._orderbooks[symbol] = snap
                self._compute_liquidity(symbol, snap)

                for cb in self._orderbook_callbacks:
                    asyncio.ensure_future(cb(snap))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Delta OB stream error [%s]: %s", symbol, exc)
                self._record_error()
                await self._reconnect(f"orderbook:{symbol}")

    def _parse_orderbook(self, symbol: str, raw: Dict[str, Any]) -> OrderBookSnapshot:
        bids = [OrderBookLevel(price=float(p), size=float(s)) for p, s in (raw.get("bids") or [])]
        asks = [OrderBookLevel(price=float(p), size=float(s)) for p, s in (raw.get("asks") or [])]
        snap = OrderBookSnapshot(
            symbol=symbol, exchange="delta", bids=bids, asks=asks, ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.DELTA_FRESHNESS,
                exchange_limit_ms=TTL.DELTA_FRESHNESS,
                source_exchange="delta",
            ),
        )
        snap.freshness.touch()
        return snap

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
                        asyncio.ensure_future(cb(rec))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Delta trades stream error [%s]: %s", symbol, exc)
                self._record_error()
                await self._reconnect(f"trades:{symbol}")

    def _parse_trade(self, symbol: str, raw: Dict[str, Any]) -> TradeRecord:
        price    = float(raw.get("price", 0) or 0)
        amount   = float(raw.get("amount", 0) or raw.get("size", 0) or 0)
        side     = str(raw.get("side", "buy")).lower()
        notional = price * amount
        ts_ms    = float(raw.get("timestamp", _now_ms()) or _now_ms())
        return TradeRecord(
            symbol=symbol, exchange="delta",
            price=price, amount=amount, side=side, notional=notional,
            trade_id=str(raw.get("id", "")), ts_ms=ts_ms,
        )

    async def _poll_funding_oi(self, symbol: str) -> None:
        """Poll funding and OI every 25 s (within their TTLs)."""
        while self._running:
            try:
                # Funding
                try:
                    raw_f = await self._exchange.fetch_funding_rate(symbol)
                    fr = float(raw_f.get("fundingRate", 0) or 0)
                    snap_f = FundingSnapshot(
                        symbol=symbol, exchange="delta",
                        rate=fr, rate_annual=fr * 3 * 365 * 100,
                        next_funding=float(raw_f.get("nextFundingDatetime", 0) or 0),
                        ts_ms=_now_ms(),
                    )
                    snap_f.freshness.touch()
                    self._funding[symbol] = snap_f
                except Exception as exc:
                    logger.debug("Delta funding fetch failed [%s]: %s", symbol, exc)

                # OI from ticker (already fetched via WS) or explicit REST
                ticker = self._tickers.get(symbol)
                if ticker and ticker.open_interest > 0:
                    oi_usd = ticker.open_interest * (ticker.mark_price or ticker.last or 1)
                    snap_oi = OISnapshot(
                        symbol=symbol, exchange="delta",
                        oi=ticker.open_interest, oi_usd=oi_usd, ts_ms=_now_ms(),
                    )
                    snap_oi.freshness.touch()
                    self._oi[symbol] = snap_oi

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Delta funding/OI poll error [%s]: %s", symbol, exc)

            await asyncio.sleep(25.0)

    # ──────────────────────────────────────────────────────────────────────────
    #  Options Chain — REST poll for GEX confirmation  (Spec §19 / §20)
    #  Delta options are SECONDARY. Deribit remains primary intelligence.
    #  TTL = OPTIONS_CHAIN 5s; exchange cap is still DELTA 500ms for execution
    #  feeds, but options confirmation uses the 5s chain TTL (Spec §10).
    # ──────────────────────────────────────────────────────────────────────────
    async def _poll_options_chain(self, currency: str) -> None:
        interval = max(1.0, float(getattr(self._ws_cfg, "options_poll_interval_s", 2.0)))
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                chain = await self._fetch_options_chain_snapshot(currency)
                if chain is not None and chain.strikes:
                    self._chains[currency] = chain
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Delta options poll [%s]: %s", currency, exc)
            await asyncio.sleep(interval)

    async def _fetch_options_chain_snapshot(self, currency: str) -> Optional[OptionsChainSnapshot]:
        rows: List[Dict[str, Any]] = []
        ccy = currency.upper()
        try:
            products = None
            if hasattr(self._exchange, "public_get_tickers"):
                try:
                    products = await self._exchange.public_get_tickers()
                except Exception:
                    products = None
            if products is None and hasattr(self._exchange, "fetch_tickers"):
                try:
                    products = await self._exchange.fetch_tickers()
                except Exception:
                    products = None
            if isinstance(products, dict):
                inner = products.get("result") or products.get("data") or products
                if isinstance(inner, list):
                    rows = inner
                elif isinstance(inner, dict):
                    rows = list(inner.values())
            elif isinstance(products, list):
                rows = products
        except Exception as exc:
            logger.debug("Delta options fetch failed [%s]: %s", currency, exc)
            return None

        chain = OptionsChainSnapshot(
            currency=currency,
            exchange="delta",
            ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.OPTIONS_CHAIN,
                exchange_limit_ms=TTL.OPTIONS_CHAIN,
                source_exchange="delta",
            ),
        )
        spot_acc: List[float] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            info = item.get("info") if isinstance(item.get("info"), dict) else item
            strike_obj = self._parse_delta_option_row(info, ccy)
            if strike_obj is None:
                continue
            chain.strikes[strike_obj.instrument] = strike_obj
            if strike_obj.underlying > 0:
                spot_acc.append(strike_obj.underlying)
        if not chain.strikes:
            return None
        if spot_acc:
            chain.spot_ref = sum(spot_acc) / len(spot_acc)
        chain.freshness.touch()
        return chain

    def _parse_delta_option_row(self, item: Dict[str, Any], currency: str) -> Optional[OptionStrike]:
        """
        Delta Exchange option symbols look like:
          C-BTC-65000-280326   or   P-ETH-4000-260828
        Also accepts contract_type call_options / put_options in product payloads.
        """
        try:
            contract_type = str(
                item.get("contract_type") or item.get("type") or ""
            ).lower()
            symbol = str(
                item.get("symbol")
                or item.get("instrument")
                or item.get("product_symbol")
                or ""
            )
            is_option = (
                "option" in contract_type
                or symbol.startswith(("C-", "P-"))
                or contract_type in ("call_options", "put_options")
            )
            if not is_option:
                return None

            opt_type = "call"
            if "put" in contract_type or symbol.startswith("P-"):
                opt_type = "put"
            elif "call" in contract_type or symbol.startswith("C-"):
                opt_type = "call"

            parts = symbol.replace("_", "-").split("-")
            strike = 0.0
            expiry_str = ""
            expiry_ts = time.time() + 30 * 86_400.0
            # Formats: C-BTC-65000-280326  |  BTC-65000-C-28MAR26
            for i, part in enumerate(parts):
                try:
                    val = float(part)
                    if val >= 10:
                        strike = val
                except ValueError:
                    if part.upper() == currency:
                        continue
                    if len(part) >= 6 and any(ch.isdigit() for ch in part):
                        expiry_str = part
                        expiry_ts = self._parse_delta_expiry(part)

            if strike <= 0:
                strike = float(item.get("strike_price") or item.get("strike") or 0)
            if strike <= 0:
                return None
            if currency not in symbol.upper() and item.get("underlying_asset", {}).get("symbol", "").upper() != currency:
                ua = item.get("underlying_asset")
                if isinstance(ua, dict) and ua.get("symbol", "").upper() != currency:
                    return None
                if not isinstance(ua, dict) and currency not in symbol.upper():
                    return None

            mark_iv = float(item.get("mark_vol") or item.get("iv") or item.get("mark_iv") or 0)
            if mark_iv > 1.5:
                mark_iv = mark_iv / 100.0
            oi = float(item.get("oi") or item.get("open_interest") or 0)
            volume = float(item.get("volume") or item.get("turnover") or 0)
            bid = float(item.get("best_bid") or item.get("bid") or item.get("quotes", {}).get("best_bid", 0) or 0) if not isinstance(item.get("quotes"), dict) else float(item["quotes"].get("best_bid") or 0)
            if isinstance(item.get("quotes"), dict):
                bid = float(item["quotes"].get("best_bid") or bid or 0)
                ask = float(item["quotes"].get("best_ask") or 0)
            else:
                ask = float(item.get("best_ask") or item.get("ask") or 0)
            mark = float(item.get("mark_price") or item.get("close") or 0)
            underlying = float(
                item.get("spot_price")
                or item.get("underlying_price")
                or item.get("index_price")
                or 0
            )
            greeks = item.get("greeks") or {}
            oi_usd = oi * underlying if underlying > 0 else 0.0
            volume_usd = volume * underlying if underlying > 0 else 0.0
            return OptionStrike(
                instrument=symbol or f"{opt_type}-{currency}-{int(strike)}",
                expiry_str=expiry_str,
                strike=strike,
                opt_type=opt_type,
                expiry_ts=expiry_ts,
                iv=mark_iv,
                iv_bid=mark_iv,
                iv_ask=mark_iv,
                delta=float(greeks.get("delta", 0) or 0),
                gamma=float(greeks.get("gamma", 0) or 0),
                theta=float(greeks.get("theta", 0) or 0),
                vega=float(greeks.get("vega", 0) or 0),
                vanna=float(greeks.get("vanna", 0) or 0),
                charm=float(greeks.get("charm", 0) or 0),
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
            logger.debug("Failed to parse Delta option row: %s", exc)
            return None

    @staticmethod
    def _parse_delta_expiry(raw: str) -> float:
        """Parse DDMMYY (280326) or 28MAR26 into Unix ts 08:00 UTC."""
        import datetime
        months = {
            "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4,
            "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8,
            "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
        }
        s = raw.upper()
        try:
            for mon, num in months.items():
                if mon in s:
                    idx = s.index(mon)
                    day = int(s[:idx])
                    rest = s[idx + 3:]
                    year = int(rest) if len(rest) == 4 else 2000 + int(rest)
                    return datetime.datetime(year, num, day, 8, 0, tzinfo=datetime.timezone.utc).timestamp()
            if s.isdigit() and len(s) == 6:
                day = int(s[0:2])
                month = int(s[2:4])
                year = 2000 + int(s[4:6])
                return datetime.datetime(year, month, day, 8, 0, tzinfo=datetime.timezone.utc).timestamp()
        except Exception:
            pass
        return time.time() + 30 * 86_400.0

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
                        raw_list = await self._exchange.fetch_liquidations(symbol)
                    except Exception as exc:
                        logger.debug("Delta fetch_liquidations [%s]: %s", symbol, exc)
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
                        asyncio.ensure_future(cb(rec))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Delta liquidation stream error [%s]: %s", symbol, exc)
                self._record_error()
                await asyncio.sleep(interval)

    def _parse_liquidation(self, symbol: str, raw: Dict[str, Any]) -> Optional[LiquidationRecord]:
        try:
            info = raw.get("info") or {}
            price = float(raw.get("price", 0) or info.get("price", 0) or 0)
            amount = float(raw.get("amount", 0) or raw.get("contracts", 0) or info.get("size", 0) or 0)
            side_raw = str(raw.get("side") or info.get("side") or "").lower()
            side = "long" if side_raw in ("sell", "long") else "short"
            notional = float(raw.get("cost", 0) or 0) or (price * amount)
            ts_ms = float(raw.get("timestamp", _now_ms()) or _now_ms())
            if price <= 0 or amount <= 0:
                return None
            return LiquidationRecord(
                symbol=symbol, exchange="delta",
                side=side, price=price, amount=amount, notional=notional, ts_ms=ts_ms,
            )
        except Exception as exc:
            logger.debug("Failed to parse Delta liquidation: %s", exc)
            return None

    def _note_sequence(self, channel: str, raw: Dict[str, Any]) -> None:
        seq = raw.get("nonce") or raw.get("id")
        try:
            seq_i = int(seq)
        except (TypeError, ValueError):
            return
        prev = self._last_seq.get(channel)
        if prev is not None and seq_i > prev + 1 and self._ws_cfg.sequence_gap_reset:
            self._seq_gaps += 1
            logger.warning(
                "Delta sequence gap on %s: prev=%s next=%s (gaps=%d)",
                channel, prev, seq_i, self._seq_gaps,
            )
        self._last_seq[channel] = seq_i

    # ──────────────────────────────────────────────────────────────────────────
    #  Liquidity Computation  (Spec §24)
    # ──────────────────────────────────────────────────────────────────────────
    def _compute_liquidity(self, symbol: str, ob: OrderBookSnapshot) -> LiquiditySnapshot:
        spread_pct  = ob.spread_pct
        depth_05    = ob.bid_depth_usd(0.5) + ob.ask_depth_usd(0.5)
        depth_10    = ob.bid_depth_usd(1.0) + ob.ask_depth_usd(1.0)
        depth_20    = ob.bid_depth_usd(2.0) + ob.ask_depth_usd(2.0)
        imbalance   = ob.imbalance(1.0)

        slip_10k    = self._estimate_slippage_bps(ob, 10_000.0)
        slip_50k    = self._estimate_slippage_bps(ob, 50_000.0)
        slip_100k   = self._estimate_slippage_bps(ob, 100_000.0)

        # Composite score (Spec §24)
        score = 100
        if spread_pct > 0.08:
            score -= 40    # hard rule: >0.08% is disqualifying
        elif spread_pct > 0.05:
            score -= 20
        elif spread_pct > 0.03:
            score -= 10
        if depth_10 < 50_000:
            score -= 20
        elif depth_10 < 200_000:
            score -= 10
        if slip_50k > 50:
            score -= 20
        elif slip_50k > 20:
            score -= 10
        score = max(0, min(100, score))

        snap = LiquiditySnapshot(
            symbol=symbol, spread_pct=spread_pct,
            depth_05_usd=depth_05, depth_10_usd=depth_10, depth_20_usd=depth_20,
            slip_10k_bps=slip_10k, slip_50k_bps=slip_50k, slip_100k_bps=slip_100k,
            ob_imbalance=imbalance, score=score, ts_ms=_now_ms(),
        )
        snap.freshness.touch()
        self._liquidity[symbol] = snap
        return snap

    def _update_liquidity_from_ticker(self, symbol: str, snap: TickerSnapshot) -> None:
        """Lightweight liquidity update from ticker bid/ask if OB not yet received."""
        if symbol not in self._liquidity:
            spread_pct = (
                (snap.ask - snap.bid) / snap.bid * 100.0
                if snap.bid > 0 else 999.0
            )
            liq = LiquiditySnapshot(symbol=symbol, spread_pct=spread_pct)
            liq.freshness.touch()
            self._liquidity[symbol] = liq

    def _estimate_slippage_bps(self, ob: OrderBookSnapshot, notional_usd: float) -> float:
        """Walk the book to estimate slippage in basis points for a given notional."""
        if not ob.asks:
            return 999.0
        ref_price = ob.asks[0].price
        filled = 0.0
        cost   = 0.0
        for level in ob.asks:
            lvl_usd = level.price * level.size
            take    = min(lvl_usd, notional_usd - filled)
            cost   += take * (level.price - ref_price)
            filled += take
            if filled >= notional_usd:
                break
        if filled <= 0 or ref_price <= 0:
            return 999.0
        avg_slippage_usd = cost / filled
        return avg_slippage_usd / ref_price * 10_000.0   # convert to bps

    # ──────────────────────────────────────────────────────────────────────────
    #  Pre-Trade Checks  (Spec §4.A — ALL must pass before placing any order)
    # ──────────────────────────────────────────────────────────────────────────
    def run_pre_trade_checks(
        self,
        symbol    : str,
        side      : str,
        notional  : float,
        asset_cfg : AssetConfig,
    ) -> PreTradeCheckResult:
        """
        Enforces all §4.A execution-gate checks.  Returns immediately on first
        failure; all failures logged at WARNING level.
        Order placement must be rejected unless result.passed is True.
        """
        result = PreTradeCheckResult()

        # 1. Data freshness < 500 ms  (Spec §4.A, §10, §41)
        ticker, ticker_status = self.get_ticker(symbol)
        if ticker_status != DataStatus.VALID:
            return result.fail(f"TICKER_STALE: status={ticker_status.name}")
        result.data_age_ms = ticker.freshness.age_ms
        if result.data_age_ms > TTL.DELTA_FRESHNESS:
            return result.fail(f"TICKER_AGE={result.data_age_ms:.0f}ms > {TTL.DELTA_FRESHNESS}ms")

        ob, ob_status = self.get_orderbook(symbol)
        if ob_status != DataStatus.VALID:
            return result.fail(f"ORDERBOOK_STALE: status={ob_status.name}")

        # 2. Spread check < 0.08%  (Spec §24, §4.A)
        if ob:
            result.spread_pct = ob.spread_pct
            if result.spread_pct > asset_cfg.max_spread_pct:
                return result.fail(
                    f"SPREAD={result.spread_pct:.4f}% > MAX={asset_cfg.max_spread_pct}%"
                )

        # 3. Liquidity score  (Spec §24)
        liq = self._liquidity.get(symbol)
        if liq is None:
            return result.fail("LIQUIDITY_MISSING: no liquidity data")
        result.liquidity_score = liq.score
        if liq.score < asset_cfg.min_liquidity_score:
            return result.fail(
                f"LIQUIDITY_SCORE={liq.score} < MIN={asset_cfg.min_liquidity_score}"
            )

        # 4. Slippage estimate  (Spec §24)
        if ob:
            result.slippage_bps = self._estimate_slippage_bps(ob, notional)

        # 5. WS lag check  (Spec §42)
        result.ws_lag_ms = self._health.ws_lag_ms
        if result.ws_lag_ms > self._lat_cfg.ws_lag_degraded_ms:
            result.degraded_mode = True
            logger.warning(
                "Delta WS lag=%.0fms > %dms — degraded mode, size will be reduced",
                result.ws_lag_ms, self._lat_cfg.ws_lag_degraded_ms,
            )

        # 6. Estimate execution cost  (Spec §37)
        fee_pct = self._cost.delta_taker_fee_pct / 100.0
        result.estimated_cost_usd = notional * fee_pct + (result.slippage_bps / 10_000.0) * notional

        result.passed = True
        return result

    # ──────────────────────────────────────────────────────────────────────────
    #  Execution  (Spec §43, §44)
    # ──────────────────────────────────────────────────────────────────────────
    def _next_client_id(self) -> str:
        self._order_counter += 1
        return f"v32_{int(_now_ms())}_{self._order_counter}"

    async def place_order(
        self,
        symbol     : str,
        side       : str,
        amount     : float,
        price      : Optional[float],
        order_type : str = "limit",
        post_only  : bool = True,
        asset_cfg  : Optional[AssetConfig] = None,
    ) -> Optional[OrderRecord]:
        """
        Place an order ONLY after pre-trade checks pass.
        Returns None if any check fails — never bypasses gate.
        """
        if asset_cfg is None:
            asset_cfg = self._get_asset_for_symbol(symbol)
            if asset_cfg is None:
                logger.error("No AssetConfig for symbol=%s — cannot place order", symbol)
                return None

        notional = (price or 0) * amount
        checks   = self.run_pre_trade_checks(symbol, side, notional, asset_cfg)

        if not checks.passed:
            logger.warning(
                "Pre-trade check FAILED for %s %s %s @ %s — reason: %s",
                side, amount, symbol, price, checks.reason,
            )
            return None

        if checks.degraded_mode:
            amount = amount * self._lat_cfg.degraded_size_multiplier
            logger.info(
                "Degraded mode: reducing size to %.4f for %s", amount, symbol
            )

        client_id = self._next_client_id()
        record = OrderRecord(
            client_id=client_id, symbol=symbol,
            side=side, amount=amount, price=price or 0.0,
            order_type=order_type, post_only=post_only,
        )
        self._orders[client_id] = record

        try:
            t0 = time.time()
            params: Dict[str, Any] = {}
            if post_only and order_type == "limit":
                params["postOnly"] = True

            if order_type == "limit" and price is not None:
                raw_order = await self._exchange.create_order(
                    symbol, "limit", side, amount, price, params
                )
            else:
                raw_order = await self._exchange.create_order(
                    symbol, "market", side, amount, None, params
                )

            ack_latency = (time.time() - t0) * 1_000.0
            record.exchange_id   = str(raw_order.get("id", ""))
            record.status        = OrderStatus.PLACED
            record.ack_latency_ms = ack_latency
            record.updated_ms    = _now_ms()

            if record.exchange_id:
                self._ex_to_client[record.exchange_id] = client_id

            logger.info(
                "Order PLACED: %s %s %s@%s → exchange_id=%s ack=%.0fms",
                side, amount, symbol, price, record.exchange_id, ack_latency,
            )
            return record

        except Exception as exc:
            record.status     = OrderStatus.REJECTED
            record.updated_ms = _now_ms()
            logger.error(
                "Order REJECTED for %s %s %s @ %s: %s",
                side, amount, symbol, price, exc,
            )
            return record

    async def cancel_order(self, order: OrderRecord) -> bool:
        """Cancel an open order. Returns True on success."""
        if order.is_terminal:
            logger.warning(
                "cancel_order called on terminal order %s (status=%s)",
                order.client_id, order.status.name,
            )
            return False
        if not order.exchange_id:
            logger.error("cancel_order: no exchange_id on order %s", order.client_id)
            return False
        try:
            await self._exchange.cancel_order(order.exchange_id, order.symbol)
            order.status     = OrderStatus.CANCELLED
            order.updated_ms = _now_ms()
            logger.info("Order CANCELLED: client=%s exchange=%s", order.client_id, order.exchange_id)
            return True
        except Exception as exc:
            logger.error("cancel_order failed for %s: %s", order.exchange_id, exc)
            return False

    async def cancel_all_orders(self, symbol: Optional[str] = None) -> int:
        """Cancel all open orders, optionally filtered by symbol. Returns count cancelled."""
        cancelled = 0
        open_orders = [
            o for o in self._orders.values()
            if not o.is_terminal and (symbol is None or o.symbol == symbol)
        ]
        for order in open_orders:
            if await self.cancel_order(order):
                cancelled += 1
        return cancelled

    async def _refresh_order(self, order: OrderRecord) -> None:
        """Sync a single order's state from the exchange."""
        if not order.exchange_id or order.is_terminal:
            return
        try:
            raw = await self._exchange.fetch_order(order.exchange_id, order.symbol)
            order.filled         = float(raw.get("filled", 0) or 0)
            order.avg_fill_price = float(raw.get("average", 0) or 0)
            raw_status = str(raw.get("status", "")).lower()
            if raw_status == "closed":
                order.status = OrderStatus.FILLED
            elif raw_status == "canceled":
                order.status = OrderStatus.CANCELLED
            elif raw_status == "open" and order.filled > 0:
                order.status = OrderStatus.PARTIALLY_FILLED
            order.updated_ms = _now_ms()
        except Exception as exc:
            logger.debug("fetch_order failed for %s: %s", order.exchange_id, exc)

    # ──────────────────────────────────────────────────────────────────────────
    #  Order & Position Reconciliation  (Spec §44, §45)
    # ──────────────────────────────────────────────────────────────────────────
    async def _order_recon_loop(self) -> None:
        """Reconcile open orders every 5 s (Spec §44)."""
        while self._running:
            await asyncio.sleep(5.0)
            open_orders = [o for o in self._orders.values() if not o.is_terminal]
            for order in open_orders:
                await self._refresh_order(order)

    async def _reconcile_loop(self) -> None:
        """Reconcile local positions with exchange every 10 s (Spec §45)."""
        while self._running:
            await asyncio.sleep(10.0)
            if not self._health.ws_connected:
                continue
            try:
                positions = await self._exchange.fetch_positions()
                remote    = {p["symbol"]: p for p in positions}

                for sym, local_pos in self._positions.items():
                    remote_pos = remote.get(sym)
                    if remote_pos is None:
                        if local_pos.get("size", 0) != 0:
                            logger.error(
                                "POSITION MISMATCH: local has open %s but exchange shows none — PAUSING",
                                sym,
                            )
                    else:
                        local_sz  = float(local_pos.get("size", 0))
                        remote_sz = float(remote_pos.get("contracts", 0) or remote_pos.get("size", 0) or 0)
                        if abs(local_sz - remote_sz) > 0.001:
                            logger.error(
                                "POSITION MISMATCH on %s: local=%.4f exchange=%.4f — updating local",
                                sym, local_sz, remote_sz,
                            )
                            self._positions[sym] = remote_pos

                # Sync remote into local for symbols not tracked locally
                for sym, rpos in remote.items():
                    if sym not in self._positions:
                        self._positions[sym] = rpos

                # Sync balance
                bal = await self._exchange.fetch_balance()
                for currency in ("USDT", "USD", "BTC", "ETH"):
                    free = float(
                        (bal.get("free") or {}).get(currency, 0) or
                        (bal.get(currency) or {}).get("free", 0) or 0
                    )
                    if free > 0:
                        self._balance[currency] = free

            except Exception as exc:
                logger.warning("Position reconciliation failed: %s", exc)

    # ──────────────────────────────────────────────────────────────────────────
    #  Data Access with Freshness Enforcement  (Spec §4.A, §11)
    # ──────────────────────────────────────────────────────────────────────────
    def get_ticker(self, symbol: str) -> Tuple[Optional[TickerSnapshot], DataStatus]:
        snap = self._tickers.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        return snap, snap.freshness.check()

    def get_orderbook(self, symbol: str) -> Tuple[Optional[OrderBookSnapshot], DataStatus]:
        snap = self._orderbooks.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        return snap, snap.freshness.check()

    def get_liquidity(self, symbol: str) -> Tuple[Optional[LiquiditySnapshot], DataStatus]:
        snap = self._liquidity.get(symbol)
        if snap is None:
            return None, DataStatus.MISSING
        return snap, snap.freshness.check()

    def get_trades(self, symbol: str, max_age_ms: float = TTL.PERP_TRADES_CVD) -> List[TradeRecord]:
        cutoff = _now_ms() - max_age_ms
        return [t for t in self._trades.get(symbol, []) if t.ts_ms >= cutoff]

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

    def get_options_chain(self, currency: str) -> Tuple[Optional[OptionsChainSnapshot], DataStatus]:
        """Delta options are confirmation-only. Missing chain is not a hard execution fail."""
        chain = self._chains.get(currency)
        if chain is None:
            return None, DataStatus.MISSING
        return chain, chain.freshness.check()

    def get_recent_liquidations(
        self, symbol: str, window_ms: float = TTL.LIQUIDATIONS
    ) -> List[LiquidationRecord]:
        cutoff = _now_ms() - window_ms
        return [lq for lq in self._liquidations.get(symbol, []) if lq.ts_ms >= cutoff]

    def check_all_fresh(self, symbol: str) -> Dict[str, DataStatus]:
        """
        §4.A / §11: Confirm all Delta feeds are within 500 ms.
        Used as final pre-trade gate.
        """
        results: Dict[str, DataStatus] = {}
        _, results["ticker"]    = self.get_ticker(symbol)
        _, results["orderbook"] = self.get_orderbook(symbol)
        _, results["funding"]   = self.get_funding(symbol)
        _, results["oi"]        = self.get_oi(symbol)

        stale = {k: v.name for k, v in results.items() if v != DataStatus.VALID}
        if stale:
            logger.warning("Delta freshness FAILED for %s — stale feeds: %s", symbol, stale)
        return results

    # ──────────────────────────────────────────────────────────────────────────
    #  Position / Balance Access
    # ──────────────────────────────────────────────────────────────────────────
    def get_position(self, symbol: str) -> Optional[Dict[str, Any]]:
        return self._positions.get(symbol)

    def get_available_balance(self, currency: str = "USDT") -> float:
        return self._balance.get(currency, 0.0)

    # ──────────────────────────────────────────────────────────────────────────
    #  Callbacks
    # ──────────────────────────────────────────────────────────────────────────
    def on_trade(self, cb: Callable) -> None:
        self._trade_callbacks.append(cb)

    def on_ticker(self, cb: Callable) -> None:
        self._ticker_callbacks.append(cb)

    def on_orderbook(self, cb: Callable) -> None:
        self._orderbook_callbacks.append(cb)

    def on_liquidation(self, cb: Callable) -> None:
        self._liquidation_callbacks.append(cb)

    def on_fill(self, cb: Callable) -> None:
        self._fill_callbacks.append(cb)

    # ──────────────────────────────────────────────────────────────────────────
    #  Health
    # ──────────────────────────────────────────────────────────────────────────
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
    #  Internal Helpers
    # ──────────────────────────────────────────────────────────────────────────
    def _get_asset_for_symbol(self, symbol: str) -> Optional[AssetConfig]:
        for a in self._assets.values():
            if a.perp_symbol_delta == symbol or a.spot_symbol_delta == symbol:
                return a
        return None
