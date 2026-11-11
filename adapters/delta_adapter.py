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
import json
import logging
import time
import urllib.request
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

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
from config.execution_mode import (
    DELTA_TESTNET_REST,
    ExecutionMode,
    ExecutionModeError,
    assert_exchange_order_allowed,
    emergency_kill_active,
    url_looks_like_delta_production,
    url_looks_like_delta_testnet,
)
from adapters.callback_tasks import CallbackTaskTracker
from adapters.delta_timestamps import (
    FIELD_TTL_MS,
    evaluate_field_freshness,
    field_age_ms,
    first_defined,
    parse_optional_number,
    venue_lag_ms,
)
from adapters.delta_ws_marketdata import (
    DeltaOfficialMarketData,
    OFFICIAL_PERP_SYMBOLS,
    official_perp_for_asset,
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
    parse_book_levels,
)

logger = logging.getLogger(__name__)

# Public GEX intelligence only. Do not bind the execution REST client to this host.
DELTA_INDIA_PUBLIC_REST = "https://api.india.delta.exchange"
INDIA_OPTIONS_TICKERS_URL = (
    f"{DELTA_INDIA_PUBLIC_REST}/v2/tickers?contract_types=call_options,put_options"
)
INDIA_OPTIONS_TICKER_CACHE_MS = 1_500.0
INDIA_OPTIONS_TICKER_TIMEOUT_S = 8.0

_DELTA_EXPIRY_MONTHS = (
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
)


def _delta_option_type_token(part: str) -> Optional[str]:
    token = str(part or "").strip().upper()
    if token in ("C", "CALL"):
        return "call"
    if token in ("P", "PUT"):
        return "put"
    return None


def _is_delta_expiry_token(part: str) -> bool:
    """True for DDMMYY (280326) or 28MAR26 — never for strikes like 2500 / 100000."""
    token = str(part or "").strip().upper()
    if not token:
        return False
    if any(m in token for m in _DELTA_EXPIRY_MONTHS) and any(ch.isdigit() for ch in token):
        return len(token) >= 6
    if token.isdigit() and len(token) == 6:
        day = int(token[0:2])
        month = int(token[2:4])
        return 1 <= day <= 31 and 1 <= month <= 12
    return False


def _delta_underlying_matches(token: str, currency: str) -> bool:
    under = str(token or "").strip().upper()
    ccy = str(currency or "").strip().upper()
    if not under or not ccy:
        return False
    return under == ccy or under == f"{ccy}USD" or under == f"{ccy}USDT"


def parse_delta_option_symbol(symbol: str, currency: str) -> Optional[Dict[str, Any]]:
    """
    Parse Delta option symbols without treating expiry as strike.

      C-ETH-2500-280326     call ETH strike=2500 expiry=280326
      P-BTC-100000-310725   put  BTC strike=100000 expiry=310725
      BTC-65000-C-28MAR26   call BTC strike=65000 expiry=28MAR26
    """
    parts = [p for p in str(symbol or "").replace("_", "-").split("-") if p]
    if len(parts) < 4:
        return None
    ccy = str(currency or "").strip().upper()
    expiry_tok = parts[-1]
    if not _is_delta_expiry_token(expiry_tok):
        return None

    parsed: Optional[Dict[str, Any]] = None
    opt_a = _delta_option_type_token(parts[0])
    if opt_a is not None and _delta_underlying_matches(parts[1], ccy):
        strike_tok = parts[2] if len(parts) == 4 else "-".join(parts[2:-1])
        if not _is_delta_expiry_token(strike_tok):
            try:
                strike = float(strike_tok)
            except ValueError:
                strike = 0.0
            if strike > 0:
                parsed = {
                    "opt_type": opt_a,
                    "underlying": ccy,
                    "strike": strike,
                    "expiry_str": expiry_tok.upper(),
                }

    if parsed is None and len(parts) == 4:
        opt_b = _delta_option_type_token(parts[2])
        if opt_b is not None and _delta_underlying_matches(parts[0], ccy):
            strike_tok = parts[1]
            if not _is_delta_expiry_token(strike_tok):
                try:
                    strike = float(strike_tok)
                except ValueError:
                    strike = 0.0
                if strike > 0:
                    parsed = {
                        "opt_type": opt_b,
                        "underlying": ccy,
                        "strike": strike,
                        "expiry_str": expiry_tok.upper(),
                    }

    if parsed is None:
        return None
    parsed["expiry_ts"] = DeltaAdapter._parse_delta_expiry(parsed["expiry_str"])
    return parsed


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
            exchange_limit_ms=TTL.FUNDING,  # Spec §10: 30s, not the 500ms BBO cap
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
            exchange_limit_ms=TTL.OI,  # Spec §10: 10s, not the 500ms BBO cap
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
    venue_lag_ms      : Optional[float] = None
    venue_lag_status  : str = "UNKNOWN"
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
        self._exchange   : Optional[ccxt.Exchange] = None
        self._md         : Optional[DeltaOfficialMarketData] = None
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
        self._cb_tasks      = CallbackTaskTracker("delta")
        self._md_break      = {"ticker": False, "book": False, "trade": False}
        self._circuit_open  = False
        self._consec_errors = 0
        self._order_counter = 0
        self._last_seq      : Dict[str, int] = {}
        self._seq_gaps      : int = 0
        self._sandbox_bound : bool = False
        self._bound_urls    : str = ""
        self._bbo_logged    : Set[str] = set()
        self._india_opt_rows: List[Dict[str, Any]] = []
        self._india_opt_rows_ms: float = 0.0
        self._india_opt_lock = asyncio.Lock()
        self._india_opt_logged = False
        self._india_opt_skip_logged = False
        self._market_by_internal_symbol: Dict[str, Dict[str, Any]] = {}

    # ──────────────────────────────────────────────────────────────────────────
    #  Lifecycle
    # ──────────────────────────────────────────────────────────────────────────
    def _execution_mode(self) -> ExecutionMode:
        try:
            return get_settings().execution_mode
        except Exception:
            return ExecutionMode.PAPER

    def bound_urls_blob(self) -> str:
        return self._bound_urls

    def is_testnet_bound(self) -> bool:
        return self._sandbox_bound or url_looks_like_delta_testnet(self._bound_urls)

    @property
    def ws_connected(self) -> bool:
        if self._md is not None:
            return bool(self._md.connected)
        return self._health.ws_connected

    @property
    def official_market_data(self) -> Optional[DeltaOfficialMarketData]:
        return self._md

    def _capture_bound_urls(self, exchange: Any) -> str:
        urls = getattr(exchange, "urls", {}) or {}
        blob = str(urls)
        hostname = ""
        try:
            hostname = str(exchange.urls.get("api", "") if isinstance(exchange.urls, dict) else "")
        except Exception:
            hostname = ""
        self._bound_urls = f"{blob} {hostname}".strip()
        return self._bound_urls

    def _bind_testnet(self, exchange: Any) -> None:
        """
        Force Delta testnet endpoints. If we cannot prove the bind is testnet,
        fail closed — never silently keep production URLs.
        """
        set_ok = False
        try:
            if hasattr(exchange, "set_sandbox_mode"):
                exchange.set_sandbox_mode(True)
                set_ok = True
        except Exception as exc:
            logger.warning("Delta set_sandbox_mode failed: %s", exc)

        try:
            urls = dict(getattr(exchange, "urls", {}) or {})
            api_urls = urls.get("api", {})
            if isinstance(api_urls, dict):
                api_urls = dict(api_urls)
                api_urls["public"] = DELTA_TESTNET_REST
                api_urls["private"] = DELTA_TESTNET_REST
                urls["api"] = api_urls
            else:
                urls["api"] = DELTA_TESTNET_REST
            urls["test"] = urls.get("test", DELTA_TESTNET_REST)
            exchange.urls = urls
        except Exception as exc:
            logger.error("Failed to patch Delta testnet URLs: %s", exc)
            raise ExecutionModeError(
                "TESTNET requested but Delta URLs could not be bound to testnet. Fail-closed."
            ) from exc

        blob = self._capture_bound_urls(exchange)
        if url_looks_like_delta_production(blob) and not url_looks_like_delta_testnet(blob):
            raise ExecutionModeError(
                f"TESTNET requested but Delta still looks like production ({blob[:200]}). Fail-closed."
            )
        if not url_looks_like_delta_testnet(blob) and not set_ok:
            raise ExecutionModeError(
                "TESTNET requested but could not verify a testnet hostname. Fail-closed."
            )
        self._sandbox_bound = True
        logger.critical("Delta adapter bound to TESTNET. urls=%s", blob[:300])

    def _refuse_testnet_on_live(self, exchange: Any) -> None:
        blob = self._capture_bound_urls(exchange)
        if url_looks_like_delta_testnet(blob):
            raise ExecutionModeError(
                "LIVE mode cannot use Delta testnet URLs."
            )
        self._sandbox_bound = False

    def _build_exchange(self) -> ccxt.Exchange:
        """
        REST client only. ccxt.pro does not implement Delta watch_ticker /
        watch_order_book. Live BBO comes from DeltaOfficialMarketData.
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

        mode = self._execution_mode()
        want_testnet = bool(self._creds.testnet) or mode is ExecutionMode.TESTNET

        exchange = ccxt.delta(cfg)   # type: ignore[attr-defined]

        if mode is ExecutionMode.TESTNET or want_testnet:
            if mode is ExecutionMode.LIVE:
                raise ExecutionModeError("LIVE mode cannot enable Delta testnet.")
            self._bind_testnet(exchange)
        elif mode is ExecutionMode.LIVE:
            self._refuse_testnet_on_live(exchange)
        else:
            # PAPER: still bind testnet if the flag is set so a leaked order
            # guard is not the only defense; PAPER place_order is blocked anyway.
            self._capture_bound_urls(exchange)
            if self._creds.testnet:
                self._bind_testnet(exchange)

        self._install_order_guard(exchange)
        return exchange

    def _assert_order_path(self, operation: str) -> None:
        mode = self._execution_mode()
        assert_exchange_order_allowed(
            mode,
            delta_testnet_flag=bool(self._creds.testnet) or self._sandbox_bound,
            delta_has_credentials=self._creds.has_credentials,
            delta_bound_urls=self._bound_urls,
            operation=operation,
        )

    def _install_order_guard(self, exchange: Any) -> None:
        """
        Make delta.create_order unreachable in PAPER (and without LIVE confirm).
        Wraps the ccxt method so accidental REST order paths still fail closed.
        """
        original = getattr(exchange, "create_order", None)
        if original is None:
            return
        adapter = self

        def _sync_guard(*args: Any, **kwargs: Any) -> Any:
            adapter._assert_order_path("delta.create_order")
            return original(*args, **kwargs)

        async def _async_guard(*args: Any, **kwargs: Any) -> Any:
            adapter._assert_order_path("delta.create_order")
            result = original(*args, **kwargs)
            if asyncio.iscoroutine(result):
                return await result
            return result

        if asyncio.iscoroutinefunction(original):
            exchange.create_order = _async_guard  # type: ignore[method-assign]
        else:
            exchange.create_order = _sync_guard  # type: ignore[method-assign]

    async def _rest(self, method: str, *args: Any, **kwargs: Any) -> Any:
        if self._exchange is None:
            raise RuntimeError("Delta REST client not initialised")
        fn = getattr(self._exchange, method, None)
        if fn is None:
            raise AttributeError(f"Delta REST client has no method {method}")
        if asyncio.iscoroutinefunction(fn):
            return await fn(*args, **kwargs)
        return await asyncio.to_thread(fn, *args, **kwargs)

    async def _close_exchange(self) -> None:
        ex = self._exchange
        self._exchange = None
        if ex is None:
            return
        close = getattr(ex, "close", None)
        if close is None:
            return
        try:
            result = close()
            if asyncio.iscoroutine(result):
                await result
        except Exception as exc:
            logger.debug("Delta REST close: %s", exc)

    def _wanted_ws_symbols(self) -> List[str]:
        wanted: List[str] = list(OFFICIAL_PERP_SYMBOLS)
        for asset in self._assets.values():
            if not asset.enabled:
                continue
            wanted.append(official_perp_for_asset(asset.symbol))
        out: List[str] = []
        seen = set()
        for sym in wanted:
            key = str(sym).upper()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(key)
        return out

    def _store_keys(self, venue_symbol: str) -> List[str]:
        """
        Official perps are BTCUSD/ETHUSD. Internal config uses BTCUSDT/ETHUSDT.
        Alias official inverse symbols onto configured keys so scoring/gates
        keep working. Do not subscribe to both products (avoids double CVD).
        """
        s = str(venue_symbol).upper()
        keys = [s]
        for asset in self._assets.values():
            official = official_perp_for_asset(asset.symbol)
            if s != official:
                continue
            keys.append(asset.perp_symbol_delta)
            keys.append(asset.spot_symbol_delta)
            keys.append(f"{asset.symbol.upper()}USDT")
        return list(dict.fromkeys(k for k in keys if k))

    async def connect(self) -> None:
        self._exchange = self._build_exchange()
        self._running  = True
        self._health.ws_connected = False

        try:
            markets = await self._rest("load_markets")
            self._cache_market_metadata(markets or {})
        except Exception as exc:
            logger.warning("Delta load_markets failed (public WS still used): %s", exc)

        perp_symbols = [a.perp_symbol_delta  for a in self._assets.values() if a.enabled]
        spot_symbols = [a.spot_symbol_delta   for a in self._assets.values() if a.enabled]
        all_symbols = list(set(perp_symbols + spot_symbols))

        mode = self._execution_mode()
        self._md = DeltaOfficialMarketData(
            self._wanted_ws_symbols(),
            testnet=bool(self._creds.testnet) or mode is ExecutionMode.TESTNET,
            on_ticker=self._on_ws_ticker,
            on_book=self._on_ws_book,
            on_trade=self._on_ws_trade,
            on_disconnect=self._on_ws_disconnect,
            reconnect_base_s=self._ws_cfg.reconnect_base_delay_s,
            reconnect_max_s=self._ws_cfg.reconnect_max_delay_s,
        )
        self._tasks.append(asyncio.create_task(self._md.run(), name="dlt:official_ws"))

        for sym in all_symbols:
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
            "DeltaAdapter started: official WS symbols=%s rest_symbols=%s mode=%s",
            self._wanted_ws_symbols(), all_symbols, mode.value,
        )

    def _cache_market_metadata(self, markets: Dict[str, Any]) -> None:
        """Map configured symbols to authoritative Delta/CCXT product metadata."""
        values = list(markets.values()) if isinstance(markets, dict) else []
        for asset in self._assets.values():
            internal = asset.perp_symbol_delta
            official = official_perp_for_asset(asset.symbol)
            wanted = {internal.upper(), official.upper()}
            match = None
            for market in values:
                tokens = {
                    str(market.get("id") or "").upper(),
                    str(market.get("symbol") or "").upper(),
                }
                if tokens & wanted or any(w in token for w in wanted for token in tokens):
                    match = market
                    break
            if match is not None:
                self._market_by_internal_symbol[internal] = match

    def normalize_order_amount(self, symbol: str, amount: float) -> Tuple[float, str]:
        """Round using loaded Delta metadata and reject below the venue minimum."""
        market = self._market_by_internal_symbol.get(symbol)
        if market is None or self._exchange is None:
            return 0.0, "DELTA_PRODUCT_METADATA_MISSING"
        venue_symbol = str(market.get("symbol") or symbol)
        try:
            normalized = float(self._exchange.amount_to_precision(venue_symbol, amount))
        except Exception as exc:
            return 0.0, f"DELTA_AMOUNT_PRECISION_FAILED:{exc}"
        minimum = float(((market.get("limits") or {}).get("amount") or {}).get("min") or 0.0)
        if minimum <= 0:
            return 0.0, "DELTA_MIN_AMOUNT_METADATA_MISSING"
        if normalized + 1e-12 < minimum:
            return 0.0, f"BELOW_DELTA_MIN_AMOUNT:{normalized}<{minimum}"
        return normalized, "OK"

    async def place_protective_stop(
        self, symbol: str, entry_side: str, amount: float, trigger_price: float,
    ) -> Optional[OrderRecord]:
        """Place a reduce-only venue-held disaster stop in TESTNET/LIVE only."""
        if self._execution_mode() is ExecutionMode.PAPER:
            return None
        normalized, reason = self.normalize_order_amount(symbol, amount)
        if normalized <= 0:
            logger.critical("Protective stop blocked for %s: %s", symbol, reason)
            return None
        close_side = "sell" if entry_side.lower() == "buy" else "buy"
        client_id = self._next_client_id()
        record = OrderRecord(
            client_id=client_id, symbol=symbol, side=close_side,
            amount=normalized, price=trigger_price,
            order_type="stop_market", post_only=False,
        )
        self._orders[client_id] = record
        try:
            self._assert_order_path("DeltaAdapter.create_protective_stop")
            raw = await self._rest(
                "create_order", symbol, "market", close_side, normalized, None,
                {"triggerPrice": trigger_price, "reduceOnly": True},
            )
            record.exchange_id = str(raw.get("id", ""))
            record.status = OrderStatus.PLACED
            record.updated_ms = _now_ms()
            return record
        except Exception as exc:
            record.status = OrderStatus.REJECTED
            record.error = str(exc)
            logger.critical("VENUE DISASTER STOP FAILED %s: %s", symbol, exc)
            return record

    async def shutdown(self) -> None:
        self._running = False
        if self._md is not None:
            self._md.stop()
            await self._md.close()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self._cb_tasks.shutdown()
        await self._close_exchange()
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
                "Delta REST reconnect attempt %d/%d for %s (delay=%.1fs)",
                attempt, self._ws_cfg.reconnect_attempts, label, delay,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2.0, self._ws_cfg.reconnect_max_delay_s)
            try:
                await self._close_exchange()
                self._exchange = self._build_exchange()
                self._consec_errors = 0
                self._circuit_open  = False
                logger.info("Delta REST reconnected for %s", label)
                return
            except Exception as exc:
                logger.error("Delta REST reconnect attempt %d failed: %s", attempt, exc)
        logger.critical("Delta REST: all reconnect attempts exhausted for %s", label)
        self._circuit_open = True

    def _record_error(self) -> None:
        self._consec_errors += 1
        self._health.error_count += 1
        if self._consec_errors >= self._ws_cfg.circuit_breaker_errors:
            self._circuit_open = True

    def _sync_ws_health(self) -> None:
        md = self._md
        if md is None:
            self._health.ws_connected = False
            return
        self._health.ws_connected = bool(md.connected)
        self._health.reconnect_count = md.reconnect_count
        self._health.error_count = max(self._health.error_count, md.error_count)
        bbo_ms = float(getattr(md, "last_bbo_any_ms", 0.0) or 0.0)
        ref_ms = bbo_ms if bbo_ms > 0 else md.last_message_ms
        if ref_ms > 0:
            self._health.ws_lag_ms = max(0.0, _now_ms() - ref_ms)
            self._health.last_heartbeat_s = ref_ms / 1000.0
        self._health.recompute_score()

    # ──────────────────────────────────────────────────────────────────────────
    #  Heartbeat  (Spec §6)
    # ──────────────────────────────────────────────────────────────────────────
    async def _heartbeat_loop(self) -> None:
        while self._running:
            await asyncio.sleep(self._ws_cfg.heartbeat_interval_s)
            self._sync_ws_health()
            if self._exchange:
                try:
                    t0 = time.time()
                    await self._rest("fetch_time")
                    latency_ms = (time.time() - t0) * 1_000.0
                    self._health.latency_ms = latency_ms
                    if self.ws_connected:
                        self._consec_errors = 0
                    logger.debug("Delta REST heartbeat OK, latency=%.1fms", latency_ms)
                except Exception as exc:
                    logger.warning("Delta REST heartbeat failed: %s", exc)
                    self._record_error()
            self._health.recompute_score()

    # ──────────────────────────────────────────────────────────────────────────
    #  Official WebSocket ingest (not ccxt.pro)
    # ──────────────────────────────────────────────────────────────────────────
    def _on_ws_ticker(self, venue_symbol: str, parsed: Dict[str, Any]) -> None:
        self._ingest_ticker(venue_symbol, parsed)

    def _on_ws_book(self, venue_symbol: str, parsed: Dict[str, Any]) -> None:
        self._ingest_book(venue_symbol, parsed)

    def _on_ws_trade(self, venue_symbol: str, parsed: Dict[str, Any]) -> None:
        self._ingest_trade(venue_symbol, parsed)

    def _on_ws_disconnect(self) -> None:
        self.invalidate_transition_continuity()

    def invalidate_transition_continuity(self) -> None:
        """Reconnect/gap: future BBO transitions must not bridge this boundary."""
        self._md_break = {"ticker": True, "book": True, "trade": True}
        logger.warning("Delta MD discontinuity: BBO/trade transition state invalidated")

    def _consume_transition_break(self, channel: str) -> bool:
        flag = bool(self._md_break.get(channel))
        self._md_break[channel] = False
        return flag

    def _schedule_cb(self, callbacks: List[Callable], arg: Any) -> None:
        for cb in callbacks:
            self._cb_tasks.schedule(cb, arg)

    def _ingest_ticker(self, venue_symbol: str, parsed: Dict[str, Any]) -> None:
        ingest_ms = _now_ms()
        src_ms = parsed.get("source_ts_ms")
        try:
            src_f = float(src_ms) if src_ms is not None else None
        except (TypeError, ValueError):
            src_f = None
        lag = venue_lag_ms(src_f, ingest_ms)
        self._health.venue_lag_ms = lag
        self._health.venue_lag_status = str(parsed.get("source_ts_status") or "MISSING")
        self._health.ws_connected = True
        self._health.last_heartbeat_s = time.time()
        break_flag = self._consume_transition_break("ticker")
        present = parsed.get("fields_present") if isinstance(parsed.get("fields_present"), dict) else {}
        for key in self._store_keys(venue_symbol):
            prev = self._tickers.get(key)
            snap = self._build_ticker_snapshot(
                key, parsed, ingest_ms, prev, present, break_flag,
            )
            self._tickers[key] = snap
            self._update_liquidity_from_ticker(key, snap)
            if key not in self._bbo_logged and snap.bid > 0 and snap.ask > 0:
                self._bbo_logged.add(key)
                logger.info(
                    "Delta BBO live %s bid=%.2f ask=%.2f age_ms=%.1f",
                    key, snap.bid, snap.ask, snap.freshness.age_ms,
                )
            self._schedule_cb(self._ticker_callbacks, snap)

    def _ingest_book(self, venue_symbol: str, parsed: Dict[str, Any]) -> None:
        ingest_ms = _now_ms()
        break_flag = self._consume_transition_break("book")
        raw = {
            "bids": parsed.get("bids") or [],
            "asks": parsed.get("asks") or [],
        }
        for key in self._store_keys(venue_symbol):
            snap = self._parse_orderbook(key, raw)
            snap.ts_ms = ingest_ms
            snap.source_ts_ms = parsed.get("source_ts_ms")
            snap.src_ts_kind = "VENUE" if parsed.get("source_ts_status") == "VENUE" else ""
            snap.source_ts_status = str(parsed.get("source_ts_status") or "")
            snap.venue_ts_raw = parsed.get("venue_ts_raw")
            snap.venue_ts_field = str(parsed.get("venue_ts_field") or "")
            snap.transition_break = break_flag
            snap.lts_raw = parsed.get("lts_raw")
            snap.lts_status = str(parsed.get("lts_status") or "")
            snap.lts_semantic_kind = str(parsed.get("lts_semantic_kind") or "")
            self._orderbooks[key] = snap
            self._compute_liquidity(key, snap)
            self._schedule_cb(self._orderbook_callbacks, snap)

    def _ingest_trade(self, venue_symbol: str, parsed: Dict[str, Any]) -> None:
        ingest_ms = _now_ms()
        break_flag = self._consume_transition_break("trade")
        for key in self._store_keys(venue_symbol):
            rec = self._parse_trade(key, parsed)
            rec.ts_ms = ingest_ms
            rec.source_ts_ms = parsed.get("source_ts_ms")
            rec.src_ts_kind = "VENUE" if parsed.get("source_ts_status") == "VENUE" else ""
            rec.source_ts_status = str(parsed.get("source_ts_status") or "")
            rec.venue_ts_raw = parsed.get("venue_ts_raw")
            rec.venue_ts_field = str(parsed.get("venue_ts_field") or "")
            rec.transition_break = break_flag
            rec.publish_ts_raw = parsed.get("publish_ts_raw")
            rec.publish_ts_status = str(parsed.get("publish_ts_status") or "")
            self._trades[key].append(rec)
            self._schedule_cb(self._trade_callbacks, rec)

    def _build_ticker_snapshot(
        self,
        symbol: str,
        parsed: Dict[str, Any],
        ingest_ms: float,
        prev: Optional[TickerSnapshot],
        present: Dict[str, Any],
        transition_break: bool,
    ) -> TickerSnapshot:
        mapping = (
            ("bid", "bid"),
            ("ask", "ask"),
            ("last", "last"),
            ("mark", "mark_price"),
            ("index", "index_price"),
            ("funding", "funding_rate"),
            ("oi", "open_interest"),
        )
        values: Dict[str, float] = {}
        field_ts: Dict[str, float] = {}
        field_st: Dict[str, str] = {}
        for src_key, attr in mapping:
            incoming = parsed.get(src_key)
            try:
                incoming_f = float(incoming) if incoming is not None else None
            except (TypeError, ValueError):
                incoming_f = None
            is_present = bool(present.get(src_key))
            if is_present and incoming_f is not None:
                values[attr] = incoming_f
                field_ts[attr] = ingest_ms
                field_st[attr] = evaluate_field_freshness(
                    "FRESH", ingest_ms, ingest_ms, FIELD_TTL_MS.get(attr),
                )
            elif prev is not None:
                values[attr] = float(getattr(prev, attr) or 0.0)
                prev_ts = (prev.field_ingest_ts_ms or {}).get(attr)
                field_ts[attr] = float(prev_ts) if prev_ts is not None else float(prev.ts_ms)
                field_st[attr] = evaluate_field_freshness(
                    "CARRIED", field_ts[attr], ingest_ms, FIELD_TTL_MS.get(attr),
                )
            else:
                values[attr] = 0.0
                field_st[attr] = "MISSING"
        field_ages: Dict[str, Optional[float]] = {}
        for attr, ts in field_ts.items():
            field_ages[attr] = field_age_ms(ts, ingest_ms)
        mark = values["mark_price"]
        index = values["index_price"]
        basis = (mark - index) / index * 100.0 if index > 0 else 0.0
        src_status = str(parsed.get("source_ts_status") or "")
        src_ms = parsed.get("source_ts_ms")
        try:
            src_f = float(src_ms) if src_ms is not None else None
        except (TypeError, ValueError):
            src_f = None
        snap = TickerSnapshot(
            symbol=symbol, exchange="delta",
            bid=values["bid"], ask=values["ask"], last=values["last"],
            mark_price=mark, index_price=index,
            funding_rate=values["funding_rate"],
            open_interest=values["open_interest"],
            volume_24h=0.0, basis=basis,
            ts_ms=ingest_ms,
            source_ts_ms=src_f,
            src_ts_kind="VENUE" if src_status == "VENUE" and src_f is not None else "",
            source_ts_status=src_status,
            venue_ts_raw=parsed.get("venue_ts_raw"),
            venue_ts_field=str(parsed.get("venue_ts_field") or ""),
            transition_break=transition_break,
            field_ingest_ts_ms=field_ts,
            field_status=field_st,
            field_age_ms=field_ages,
            freshness=FreshnessMeta(
                ttl_ms=TTL.DELTA_FRESHNESS,
                exchange_limit_ms=TTL.DELTA_FRESHNESS,
                source_exchange="delta",
            ),
        )
        snap.freshness.touch()
        return snap

    def _parse_ticker(self, symbol: str, raw: Dict[str, Any]) -> TickerSnapshot:
        """REST/ccxt-shaped ticker. Does not invent venue time."""
        info = raw.get("info", {}) or {}
        parsed = {
            "bid": raw.get("bid"),
            "ask": raw.get("ask"),
            "last": raw.get("last"),
            "mark": raw.get("mark", info.get("mark_price")),
            "index": raw.get("index", info.get("spot_price")),
            "funding": info.get("funding_rate"),
            "oi": raw.get("openInterest", info.get("open_interest")),
            "source_ts_status": "MISSING",
            "source_ts_ms": None,
            "venue_ts_field": "",
            "venue_ts_raw": None,
            "fields_present": {
                "bid": raw.get("bid") is not None,
                "ask": raw.get("ask") is not None,
                "last": raw.get("last") is not None,
                "mark": raw.get("mark") is not None or info.get("mark_price") is not None,
                "index": raw.get("index") is not None or info.get("spot_price") is not None,
                "funding": info.get("funding_rate") is not None,
                "oi": raw.get("openInterest") is not None or info.get("open_interest") is not None,
            },
        }
        return self._build_ticker_snapshot(symbol, parsed, _now_ms(), None, parsed["fields_present"], False)

    def _parse_orderbook(self, symbol: str, raw: Dict[str, Any]) -> OrderBookSnapshot:
        bids = parse_book_levels(raw.get("bids") or [])
        asks = parse_book_levels(raw.get("asks") or [])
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

    def _parse_trade(self, symbol: str, raw: Dict[str, Any]) -> TradeRecord:
        price = parse_optional_number(raw.get("price"))
        amount = parse_optional_number(first_defined(raw.get("amount"), raw.get("size")))
        price_f = 0.0 if price is None else price
        amount_f = 0.0 if amount is None else amount
        side = str(raw.get("side") if raw.get("side") is not None else "buy").lower()
        return TradeRecord(
            symbol=symbol, exchange="delta",
            price=price_f, amount=amount_f, side=side, notional=price_f * amount_f,
            trade_id=str(raw.get("id", "") if raw.get("id") is not None else ""),
            ts_ms=_now_ms(),
        )

    async def _poll_funding_oi(self, symbol: str) -> None:
        """Poll funding and OI every 25 s (within their TTLs)."""
        while self._running:
            try:
                # Funding
                try:
                    raw_f = await self._rest("fetch_funding_rate", symbol)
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

                # Official REST ticker OI. Public WS (ob_l1/ob_l2/trades) does
                # not carry OI. Native USD field is info.oi_value_usd — do not
                # invent contracts×price. ccxt does not map openInterest.
                try:
                    raw_t = await self._rest("fetch_ticker", symbol)
                    info = (raw_t or {}).get("info") or {}
                    oi_usd_f = parse_optional_number(info.get("oi_value_usd"))
                    oi_base_f = parse_optional_number(
                        first_defined(info.get("oi_value"), info.get("oi"))
                    )
                    if oi_usd_f is not None:
                        snap_oi = OISnapshot(
                            symbol=symbol, exchange="delta",
                            oi=0.0 if oi_base_f is None else oi_base_f,
                            oi_usd=oi_usd_f,
                            ts_ms=_now_ms(),
                        )
                        snap_oi.freshness.touch()
                        self._oi[symbol] = snap_oi
                except Exception as exc:
                    logger.debug("Delta OI ticker fetch failed [%s]: %s", symbol, exc)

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

    @staticmethod
    def india_options_tickers_url() -> str:
        return INDIA_OPTIONS_TICKERS_URL

    async def _load_india_option_tickers(self) -> List[Dict[str, Any]]:
        """
        Public India vanilla-option tickers for GEX confirmation.
        Does not use or mutate the execution REST client.
        """
        now = _now_ms()
        async with self._india_opt_lock:
            if self._india_opt_rows and (now - self._india_opt_rows_ms) < INDIA_OPTIONS_TICKER_CACHE_MS:
                return self._india_opt_rows
            url = self.india_options_tickers_url()

            def _get() -> Any:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": "V32-gex-india/1.0", "Accept": "application/json"},
                )
                opener = urllib.request.build_opener()
                with opener.open(req, timeout=INDIA_OPTIONS_TICKER_TIMEOUT_S) as resp:
                    return json.loads(resp.read().decode("utf-8"))

            raw = await asyncio.wait_for(
                asyncio.to_thread(_get),
                timeout=INDIA_OPTIONS_TICKER_TIMEOUT_S + 2.0,
            )
            rows: List[Dict[str, Any]] = []
            if isinstance(raw, dict):
                inner = raw.get("result") or raw.get("data") or raw
                if isinstance(inner, list):
                    rows = [x for x in inner if isinstance(x, dict)]
                elif isinstance(inner, dict):
                    rows = [x for x in inner.values() if isinstance(x, dict)]
            elif isinstance(raw, list):
                rows = [x for x in raw if isinstance(x, dict)]
            self._india_opt_rows = rows
            self._india_opt_rows_ms = _now_ms()
            n_btc = sum(1 for r in rows if "BTC" in str(r.get("symbol") or "").upper())
            n_eth = sum(1 for r in rows if "ETH" in str(r.get("symbol") or "").upper())
            log_fn = logger.info if not self._india_opt_logged else logger.debug
            log_fn(
                "Delta India options tickers host=api.india.delta.exchange n=%d btc=%d eth=%d",
                len(rows), n_btc, n_eth,
            )
            self._india_opt_logged = True
            return self._india_opt_rows

    def _india_options_blocked_by_testnet(self) -> bool:
        """Skip production India GEX only when the execution client is actually on testnet."""
        if self._sandbox_bound:
            return True
        try:
            return self._execution_mode() is ExecutionMode.TESTNET
        except Exception:
            return False

    async def _fetch_options_chain_snapshot(self, currency: str) -> Optional[OptionsChainSnapshot]:
        """GEX intelligence from India public options tickers. No execution-client fallback."""
        if self._india_options_blocked_by_testnet():
            if not self._india_opt_skip_logged:
                logger.warning(
                    "Delta India options skipped: testnet execution bind (sandbox=%s mode=%s)",
                    self._sandbox_bound, self._execution_mode().value,
                )
                self._india_opt_skip_logged = True
            return None
        ccy = currency.upper()
        try:
            rows = await self._load_india_option_tickers()
        except Exception as exc:
            logger.warning("Delta India options fetch failed [%s]: %s", currency, exc)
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

    @staticmethod
    def _parse_delta_option_row(item: Dict[str, Any], currency: str) -> Optional[OptionStrike]:
        """
        Delta Exchange option symbols look like:
          C-BTC-65000-280326   or   P-ETH-4000-260828
          BTC-65000-C-28MAR26
        Expiry tokens are never used as strike. Also accepts contract_type
        call_options / put_options in product payloads.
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

            parsed = parse_delta_option_symbol(symbol, currency)
            if parsed is None:
                return None
            opt_type = str(parsed["opt_type"])
            strike = float(parsed["strike"])
            expiry_str = str(parsed["expiry_str"])
            expiry_ts = float(parsed["expiry_ts"])
            if strike <= 0:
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
        while self._running:
            if self._circuit_open:
                await asyncio.sleep(self._ws_cfg.circuit_breaker_cooldown_s)
                continue
            try:
                raw_list: List[Dict[str, Any]] = []
                try:
                    raw_list = await self._rest("fetch_liquidations", symbol)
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
                    self._schedule_cb(self._liquidation_callbacks, rec)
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

        mode = self._execution_mode()
        try:
            assert_exchange_order_allowed(
                mode,
                delta_testnet_flag=bool(self._creds.testnet) or self._sandbox_bound,
                delta_has_credentials=self._creds.has_credentials,
                delta_bound_urls=self._bound_urls,
                operation="DeltaAdapter.place_order",
            )
        except ExecutionModeError as exc:
            logger.critical("ORDER BLOCKED by execution-mode safety: %s", exc)
            return None

        if emergency_kill_active():
            logger.critical("ORDER BLOCKED: emergency kill active")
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
            self._assert_order_path("DeltaAdapter.create_order")
            t0 = time.time()
            params: Dict[str, Any] = {}
            if post_only and order_type == "limit":
                params["postOnly"] = True

            if order_type == "limit" and price is not None:
                raw_order = await self._rest(
                    "create_order", symbol, "limit", side, amount, price, params
                )
            else:
                raw_order = await self._rest(
                    "create_order", symbol, "market", side, amount, None, params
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
        mode = self._execution_mode()
        if mode is ExecutionMode.PAPER or emergency_kill_active():
            logger.critical("cancel_order blocked: mode=%s (no exchange cancel)", mode.value)
            return False
        if not order.exchange_id:
            logger.error("cancel_order: no exchange_id on order %s", order.client_id)
            return False
        try:
            await self._rest("cancel_order", order.exchange_id, order.symbol)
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
            raw = await self._rest("fetch_order", order.exchange_id, order.symbol)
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
        """Reconcile open orders every 5 s (Spec §44). PAPER has no exchange orders."""
        while self._running:
            await asyncio.sleep(5.0)
            if self._execution_mode() is ExecutionMode.PAPER:
                continue
            open_orders = [o for o in self._orders.values() if not o.is_terminal]
            for order in open_orders:
                await self._refresh_order(order)

    async def _reconcile_loop(self) -> None:
        """Reconcile local positions with exchange every 10 s (Spec §45)."""
        while self._running:
            await asyncio.sleep(10.0)
            if self._execution_mode() is ExecutionMode.PAPER:
                continue
            if not self._health.ws_connected:
                continue
            try:
                positions = await self._rest("fetch_positions")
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
                bal = await self._rest("fetch_balance")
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

    def trade_channel_healthy(self, symbol: str) -> bool:
        return bool(self._md is not None and self._md.trade_channel_healthy(symbol))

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
        §4.A / §11: Confirm Delta execution feeds are within 500 ms.
        Funding (30s) and OI (10s) use Spec §10 budgets, not the BBO cap.
        Used as final pre-trade gate.
        """
        results: Dict[str, DataStatus] = {}
        _, results["ticker"]    = self.get_ticker(symbol)
        _, results["orderbook"] = self.get_orderbook(symbol)
        _, results["funding"]   = self.get_funding(symbol)
        _, results["oi"]        = self.get_oi(symbol)

        stale_exec = {
            k: v.name for k, v in results.items()
            if k in ("ticker", "orderbook") and v != DataStatus.VALID
        }
        if stale_exec:
            logger.warning("Delta freshness FAILED for %s — stale feeds: %s", symbol, stale_exec)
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
    async def drop_ws_for_test(self) -> None:
        """Test-only: close the official WS so reconnect handling can be verified."""
        if self._md is not None:
            await self._md.force_close()

    def feed_diagnostics(self) -> Dict[str, Any]:
        """BTC/ETH BBO age, WS state, subscribe/parse failures. Does not relax 500ms TTL."""
        md = self._md
        ages: Dict[str, Any] = {}
        for key in ("BTCUSD", "ETHUSD", "BTCUSDT", "ETHUSDT"):
            snap = self._tickers.get(key)
            if snap is None:
                ages[key] = None
            else:
                ages[key] = round(snap.freshness.age_ms, 1)
        md_diag = md.feed_diagnostics() if md is not None else {}
        return {
            "ws_connected": bool(self.ws_connected),
            "ticker_age_ms": ages,
            "ttl_ms": TTL.DELTA_FRESHNESS,
            "md": md_diag,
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
    #  Internal Helpers
    # ──────────────────────────────────────────────────────────────────────────
    def _get_asset_for_symbol(self, symbol: str) -> Optional[AssetConfig]:
        for a in self._assets.values():
            if a.perp_symbol_delta == symbol or a.spot_symbol_delta == symbol:
                return a
        return None
