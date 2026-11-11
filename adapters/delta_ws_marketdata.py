"""
Official Delta Exchange public WebSocket market data.

ccxt.pro does not implement Delta watch_ticker / watch_order_book.
This client uses the documented public sockets:

  Production public: wss://public-socket.india.delta.exchange
  Production legacy: wss://socket.india.delta.exchange
  Global fallback:   wss://socket.delta.exchange
  Testnet public:    wss://socket-ind-pub.testnet.deltaex.org

Channels (freshness-critical):
  ob_l1  — BBO, publish interval 100 ms  (TTL 500 ms)
  ob_l2  — top 15 depth, publish interval 500 ms
  trades — public prints

Public market data does not require API keys. Private order channels are
never subscribed here. This module never places orders.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import aiohttp

from adapters.callback_tasks import CallbackTaskTracker
from adapters.delta_timestamps import (
    FIELD_REST_TICKER_TIMESTAMP,
    FIELD_WS_OB_L1_LTS,
    FIELD_WS_OB_L1_TS,
    FIELD_WS_OB_L2_LTS,
    FIELD_WS_OB_L2_TS,
    FIELD_WS_TICKER_TS,
    FIELD_WS_TRADES_PUBLISH_TS,
    FIELD_WS_TRADES_T,
    apply_timestamp_contract,
    first_defined,
    parse_optional_number,
)

logger = logging.getLogger(__name__)

DELTA_PUBLIC_WS = "wss://public-socket.india.delta.exchange"
DELTA_LEGACY_WS = "wss://socket.india.delta.exchange"
DELTA_GLOBAL_WS = "wss://socket.delta.exchange"
DELTA_TESTNET_PUBLIC_WS = "wss://socket-ind-pub.testnet.deltaex.org"

# Official perpetual symbols required by Phase 10B.
OFFICIAL_PERP_SYMBOLS: Tuple[str, ...] = ("BTCUSD", "ETHUSD")

# Parsed ob_l1 is the market-data liveness signal. Heartbeats do not count.
# Execution freshness remains 500 ms at the adapter/kill-switch layer.
BBO_STALE_RECONNECT_S = 2.0
BBO_CONNECT_GRACE_S = 5.0
BBO_WATCHDOG_INTERVAL_S = 0.25
PING_INTERVAL_S = 15.0
RX_TIMEOUT_S = 45.0

OnTicker = Callable[[str, Dict[str, Any]], Any]
OnBook = Callable[[str, Dict[str, Any]], Any]
OnTrade = Callable[[str, Dict[str, Any]], Any]
OnDisconnect = Callable[[], Any]


def _f(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def official_perp_for_asset(asset_symbol: str) -> str:
    return f"{str(asset_symbol).upper()}USD"


class DeltaOfficialMarketData:
    def __init__(
        self,
        symbols: Sequence[str],
        *,
        testnet: bool = False,
        on_ticker: Optional[OnTicker] = None,
        on_book: Optional[OnBook] = None,
        on_trade: Optional[OnTrade] = None,
        on_disconnect: Optional[OnDisconnect] = None,
        reconnect_base_s: float = 1.0,
        reconnect_max_s: float = 30.0,
        subscribe_channels: Optional[Sequence[str]] = None,
        enable_bbo_watchdog: bool = True,
        enable_l2_watchdog: bool = False,
    ) -> None:
        self._wanted = list(dict.fromkeys([s.upper() for s in symbols if s]))
        self._testnet = bool(testnet)
        self._on_ticker = on_ticker
        self._on_book = on_book
        self._on_trade = on_trade
        self._on_disconnect = on_disconnect
        self._cb_tasks = CallbackTaskTracker("delta_ws")
        self._reconnect_base_s = reconnect_base_s
        self._reconnect_max_s = reconnect_max_s
        self._subscribe_channels = (
            [str(c).strip() for c in subscribe_channels if str(c).strip()]
            if subscribe_channels is not None else None
        )
        self._enable_bbo_watchdog = bool(enable_bbo_watchdog)
        self._enable_l2_watchdog = bool(enable_l2_watchdog)
        self.last_l2_ms: Dict[str, float] = {s.upper(): 0.0 for s in self._wanted}
        self._running = False
        self._ws: Optional[aiohttp.ClientWebSocketResponse] = None
        self._session: Optional[aiohttp.ClientSession] = None
        self.connected = False
        self.url = ""
        self.last_message_ms = 0.0
        self.last_bbo_ms: Dict[str, float] = {s.upper(): 0.0 for s in self._wanted}
        self.last_bbo_any_ms = 0.0
        self.last_trade_ms: Dict[str, float] = {s.upper(): 0.0 for s in self._wanted}
        self.reconnect_count = 0
        self.error_count = 0
        self.subscribe_ack_count = 0
        self.parse_fail_count = 0
        self._connected_at = 0.0

    @property
    def urls(self) -> List[str]:
        if self._testnet:
            return [DELTA_TESTNET_PUBLIC_WS]
        return [DELTA_PUBLIC_WS, DELTA_LEGACY_WS, DELTA_GLOBAL_WS]

    def stop(self) -> None:
        self._running = False

    async def force_close(self) -> None:
        """Test helper: drop the socket so reconnect logic runs."""
        if self._ws is not None and not self._ws.closed:
            await self._ws.close()

    async def close(self) -> None:
        self._running = False
        self.connected = False
        if self._ws is not None and not self._ws.closed:
            try:
                await self._ws.close()
            except Exception:
                pass
        self._ws = None
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None
        await self._cb_tasks.shutdown()

    async def run(self) -> None:
        self._running = True
        delay = self._reconnect_base_s
        while self._running:
            primary_had_data = False
            for url in self.urls:
                if not self._running:
                    return
                if primary_had_data and self._legacy(url):
                    break
                try:
                    await self._run_one(url)
                    delay = self._reconnect_base_s
                    break
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.error_count += 1
                    self.connected = False
                    logger.warning("Delta official WS failed on %s: %s", url, exc)
                    if self.last_message_ms > 0 and not self._legacy(url):
                        primary_had_data = True
            if not self._running:
                return
            self.connected = False
            self.reconnect_count += 1
            logger.warning(
                "Delta official WS reconnect in %.1fs (count=%d)",
                delay, self.reconnect_count,
            )
            await asyncio.sleep(delay)
            delay = min(delay * 2.0, self._reconnect_max_s)

    async def _run_one(self, url: str) -> None:
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=8, sock_read=70)
        self._session = aiohttp.ClientSession(timeout=timeout)
        watchdog: Optional[asyncio.Task] = None
        ping_task: Optional[asyncio.Task] = None
        was_connected = False
        try:
            logger.info("Delta official WS connecting %s symbols=%s", url, self._wanted)
            self._ws = await self._session.ws_connect(url, heartbeat=20.0, autoping=True)
            self.url = url
            self.connected = True
            was_connected = True
            self._connected_at = time.time()
            self.last_bbo_ms = {s.upper(): 0.0 for s in self._wanted}
            self.last_l2_ms = {s.upper(): 0.0 for s in self._wanted}
            await self._subscribe(url)
            await self._send({"type": "enable_heartbeat"})
            ping_task = asyncio.create_task(self._ping_loop(), name="dlt:ping")
            last_hb_check = time.time()
            last_diag = time.time()
            if self._enable_bbo_watchdog:
                watchdog = asyncio.create_task(self._bbo_watchdog(), name="dlt:bbo_watchdog")
            elif self._enable_l2_watchdog:
                watchdog = asyncio.create_task(self._l2_watchdog(), name="dlt:l2_watchdog")
            async for msg in self._ws:
                if not self._running:
                    return
                if msg.type == aiohttp.WSMsgType.TEXT:
                    self.last_message_ms = time.time() * 1000.0
                    self._dispatch(msg.data)
                elif msg.type == aiohttp.WSMsgType.BINARY:
                    self.last_message_ms = time.time() * 1000.0
                    self._dispatch(msg.data.decode("utf-8", errors="ignore"))
                elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                    raise ConnectionError(f"Delta WS closed: {msg.type}")
                if time.time() - last_hb_check > 35.0:
                    age_s = (time.time() * 1000.0 - self.last_message_ms) / 1000.0 if self.last_message_ms else 999.0
                    if age_s > 35.0:
                        raise TimeoutError(f"Delta WS heartbeat timeout age={age_s:.1f}s")
                    last_hb_check = time.time()
                if time.time() - last_diag >= 10.0:
                    logger.info("Delta WS diag %s", self.feed_diagnostics())
                    last_diag = time.time()
            if self._running:
                raise ConnectionError("Delta WS iterator ended unexpectedly")
        finally:
            if ping_task is not None:
                ping_task.cancel()
                await asyncio.gather(ping_task, return_exceptions=True)
            if watchdog is not None:
                watchdog.cancel()
                try:
                    await watchdog
                except (asyncio.CancelledError, Exception):
                    pass
            self.connected = False
            if was_connected and self._on_disconnect is not None:
                try:
                    self._on_disconnect()
                except Exception as exc:
                    logger.warning("Delta WS disconnect callback error: %s", exc)
            if self._ws is not None and not self._ws.closed:
                await self._ws.close()
            self._ws = None
            if self._session is not None and not self._session.closed:
                await self._session.close()
            self._session = None

    def _legacy(self, url: str) -> bool:
        return "public-socket" not in url and "pub.testnet" not in url

    def desired_subscribe_channels(self, url: str = "") -> List[Dict[str, Any]]:
        """Channels this client would subscribe. Isolated L2 uses ob_l2 + one symbol."""
        if self._subscribe_channels is not None:
            return [{"name": name, "symbols": list(self._wanted)} for name in self._subscribe_channels]
        if url and self._legacy(url):
            return [
                {"name": "v2/ticker", "symbols": list(self._wanted)},
                {"name": "l2_orderbook", "symbols": list(self._wanted)},
                {"name": "all_trades", "symbols": list(self._wanted)},
            ]
        return [
            {"name": "ob_l1", "symbols": list(self._wanted)},
            {"name": "ob_l2", "symbols": list(self._wanted)},
            {"name": "trades", "symbols": list(self._wanted)},
        ]

    async def _subscribe(self, url: str) -> None:
        channels = self.desired_subscribe_channels(url)
        await self._send({"type": "subscribe", "payload": {"channels": channels}})

    async def _send(self, payload: Dict[str, Any]) -> None:
        if self._ws is None or self._ws.closed:
            return
        await self._ws.send_str(json.dumps(payload))

    def _dispatch(self, raw_text: str) -> None:
        try:
            raw = json.loads(raw_text)
        except Exception:
            return
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    self._dispatch_one(item)
            return
        if isinstance(raw, dict):
            self._dispatch_one(raw)

    def _dispatch_one(self, raw: Dict[str, Any]) -> None:
        typ = str(raw.get("type") or raw.get("channel") or "").lower()
        if typ in ("heartbeat", "pong", "enable_heartbeat"):
            return
        if typ in ("subscriptions", "subscribe"):
            self.subscribe_ack_count += 1
            logger.info("Delta official WS subscribe ack: %s", json.dumps(raw, default=str)[:500])
            return
        if typ == "error":
            logger.warning("Delta official WS error payload: %s", raw)
            return
        if typ in ("ob_l1", "l1_orderbook"):
            parsed = self._parse_l1(raw)
            if parsed:
                self._note_parsed_bbo(parsed["symbol"])
                self._emit_ticker(parsed["symbol"], parsed)
                self._emit_book(parsed["symbol"], parsed)
            else:
                self.parse_fail_count += 1
            return
        if typ in ("ob_l2", "l2_orderbook"):
            parsed = self._parse_l2(raw)
            if parsed:
                self._note_parsed_l2(parsed["symbol"])
                self._emit_book(parsed["symbol"], parsed)
                if parsed.get("bid") and parsed.get("ask"):
                    self._emit_ticker(parsed["symbol"], parsed)
            else:
                self.parse_fail_count += 1
            return
        if typ in ("ticker", "v2/ticker"):
            rows = raw.get("d") if isinstance(raw.get("d"), list) else [raw]
            for row in rows:
                if not isinstance(row, dict):
                    continue
                parsed = self._parse_ticker(row, raw)
                if parsed:
                    self._emit_ticker(parsed["symbol"], parsed)
                    if parsed.get("bid") and parsed.get("ask"):
                        self._emit_book(parsed["symbol"], parsed)
                        if self._legacy(self.url or ""):
                            self._note_parsed_bbo(parsed["symbol"])
                else:
                    self.parse_fail_count += 1
            return
        if typ in ("trades", "all_trades", "recent_trade"):
            parsed = self._parse_trade(raw)
            if parsed:
                self.last_trade_ms[parsed["symbol"].upper()] = time.time() * 1000.0
                self._emit_trade(parsed["symbol"], parsed)

    async def _ping_loop(self) -> None:
        while self._running and self.connected:
            await asyncio.sleep(PING_INTERVAL_S)
            ws = self._ws
            if ws is None or ws.closed:
                return
            now_ms = time.time() * 1000.0
            if self.last_message_ms and now_ms - self.last_message_ms > RX_TIMEOUT_S * 1000.0:
                await ws.close()
                return
            try:
                await ws.ping()
            except Exception:
                await ws.close()
                return

    def trade_channel_healthy(self, symbol: str) -> bool:
        del symbol
        return bool(self.connected and self.subscribe_ack_count > 0 and self.last_message_ms > 0.0
                    and time.time() * 1000.0 - self.last_message_ms <= RX_TIMEOUT_S * 1000.0)

    def _note_parsed_bbo(self, symbol: str) -> None:
        now_ms = time.time() * 1000.0
        key = str(symbol).upper()
        self.last_bbo_ms[key] = now_ms
        self.last_bbo_any_ms = now_ms

    def _note_parsed_l2(self, symbol: str) -> None:
        now_ms = time.time() * 1000.0
        self.last_l2_ms[str(symbol).upper()] = now_ms

    def l2_age_s(self, symbol: str) -> float:
        last = self.last_l2_ms.get(str(symbol).upper(), 0.0)
        if last <= 0.0:
            return float("inf")
        return max(0.0, (time.time() * 1000.0 - last) / 1000.0)

    async def _l2_watchdog(self) -> None:
        """Reconnect when isolated ob_l2 has no parsed book for >2s."""
        await asyncio.sleep(BBO_CONNECT_GRACE_S)
        while self._running and self.connected:
            missing = [s for s in self._wanted if self.l2_age_s(s) > BBO_STALE_RECONNECT_S]
            if missing:
                ages = {s: round(self.l2_age_s(s), 3) for s in missing}
                logger.warning(
                    "Delta isolated ob_l2 stale %s — forcing reconnect+resubscribe",
                    ages,
                )
                await self.force_close()
                return
            await asyncio.sleep(BBO_WATCHDOG_INTERVAL_S)

    def bbo_age_s(self, symbol: str) -> float:
        last = self.last_bbo_ms.get(str(symbol).upper(), 0.0)
        if last <= 0.0:
            return float("inf")
        return max(0.0, (time.time() * 1000.0 - last) / 1000.0)

    def stale_bbo_symbols(self, max_age_s: float = BBO_STALE_RECONNECT_S) -> List[str]:
        """Symbols whose last parsed ob_l1 BBO is missing or older than max_age_s."""
        stale: List[str] = []
        for sym in self._wanted:
            if self.bbo_age_s(sym) > max_age_s:
                stale.append(sym)
        return stale

    async def _bbo_watchdog(self) -> None:
        """
        Force reconnect+resubscribe when parsed BTC/ETH BBO is absent for >2s,
        even if heartbeat/pong frames keep the socket open.
        """
        await asyncio.sleep(BBO_CONNECT_GRACE_S)
        while self._running and self.connected:
            missing = self.stale_bbo_symbols(BBO_STALE_RECONNECT_S)
            if missing:
                ages = {s: round(self.bbo_age_s(s), 3) for s in missing}
                logger.warning(
                    "Delta parsed ob_l1 BBO stale %s — forcing reconnect+resubscribe (heartbeats ignored)",
                    ages,
                )
                await self.force_close()
                return
            await asyncio.sleep(BBO_WATCHDOG_INTERVAL_S)

    def feed_diagnostics(self) -> Dict[str, Any]:
        ages = {s: (None if self.last_bbo_ms.get(s, 0.0) <= 0 else round(self.bbo_age_s(s) * 1000.0, 1))
                for s in self._wanted}
        return {
            "connected": bool(self.connected),
            "url": self.url,
            "reconnects": int(self.reconnect_count),
            "subscribe_acks": int(self.subscribe_ack_count),
            "parse_fails": int(self.parse_fail_count),
            "bbo_age_ms": ages,
            "l2_age_ms": {
                s: (None if self.last_l2_ms.get(s, 0.0) <= 0 else round(self.l2_age_s(s) * 1000.0, 1))
                for s in self._wanted
            },
            "subscribe_channels": list(self._subscribe_channels) if self._subscribe_channels else None,
            "last_message_age_ms": (
                None if self.last_message_ms <= 0
                else round(time.time() * 1000.0 - self.last_message_ms, 1)
            ),
        }

    def _parse_l1(self, raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        symbol = str(raw.get("sy") or raw.get("symbol") or "").upper()
        bid = parse_optional_number(first_defined(raw.get("bp"), raw.get("bid"), raw.get("best_bid")))
        ask = parse_optional_number(first_defined(raw.get("ap"), raw.get("ask"), raw.get("best_ask")))
        if not symbol or bid is None or ask is None or bid <= 0 or ask <= 0:
            return None
        bid_sz = parse_optional_number(first_defined(raw.get("bs"), raw.get("bid_size")))
        ask_sz = parse_optional_number(first_defined(raw.get("as"), raw.get("ask_size")))
        bid_sz_f = 0.0 if bid_sz is None else bid_sz
        ask_sz_f = 0.0 if ask_sz is None else ask_sz
        ts = apply_timestamp_contract(FIELD_WS_OB_L1_TS, raw["ts"] if "ts" in raw else None)
        lts = apply_timestamp_contract(FIELD_WS_OB_L1_LTS, raw["lts"] if "lts" in raw else None)
        return {
            "symbol": symbol,
            "bid": bid,
            "ask": ask,
            "bid_size": bid_sz_f,
            "ask_size": ask_sz_f,
            "bids": [[bid, bid_sz_f]],
            "asks": [[ask, ask_sz_f]],
            "last": 0.0,
            "mark": 0.0,
            "index": 0.0,
            "funding": 0.0,
            "oi": 0.0,
            "venue_ts_raw": ts.raw,
            "venue_ts_field": ts.field,
            "source_ts_status": ts.status,
            "source_ts_ms": ts.source_ts_ms,
            "source_ts_kind": ts.semantic_kind,
            "lts_raw": lts.raw,
            "lts_field": lts.field,
            "lts_status": lts.status,
            "lts_semantic_kind": lts.semantic_kind,
            "fields_present": {
                "bid": True, "ask": True, "bid_size": True, "ask_size": True,
                "last": False, "mark": False, "index": False, "funding": False, "oi": False,
            },
        }

    def _parse_l2(self, raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        symbol = str(raw.get("sy") or raw.get("symbol") or "").upper()
        bids_raw = raw.get("b") or raw.get("buy") or raw.get("bids") or []
        asks_raw = raw.get("a") or raw.get("sell") or raw.get("asks") or []
        bids = self._levels(bids_raw)
        asks = self._levels(asks_raw)
        if not symbol or not bids or not asks:
            return None
        ts = apply_timestamp_contract(FIELD_WS_OB_L2_TS, raw["ts"] if "ts" in raw else None)
        lts = apply_timestamp_contract(FIELD_WS_OB_L2_LTS, raw["lts"] if "lts" in raw else None)
        return {
            "symbol": symbol,
            "bid": bids[0][0],
            "ask": asks[0][0],
            "bid_size": bids[0][1],
            "ask_size": asks[0][1],
            "bids": bids,
            "asks": asks,
            "last": 0.0,
            "mark": 0.0,
            "index": 0.0,
            "funding": 0.0,
            "oi": 0.0,
            "venue_ts_raw": ts.raw,
            "venue_ts_field": ts.field,
            "source_ts_status": ts.status,
            "source_ts_ms": ts.source_ts_ms,
            "source_ts_kind": ts.semantic_kind,
            "lts_raw": lts.raw,
            "lts_field": lts.field,
            "lts_status": lts.status,
            "lts_semantic_kind": lts.semantic_kind,
            "fields_present": {
                "bid": True, "ask": True, "bid_size": True, "ask_size": True,
                "last": False, "mark": False, "index": False, "funding": False, "oi": False,
            },
        }

    def _parse_ticker(self, row: Dict[str, Any], envelope: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        symbol = str(
            first_defined(row.get("s"), row.get("sy"), row.get("symbol"), envelope.get("sy"), "")
        ).upper()
        quotes = row.get("quotes") if isinstance(row.get("quotes"), dict) else {}
        q = row.get("q") if isinstance(row.get("q"), list) else []
        bid = parse_optional_number(quotes.get("best_bid"))
        ask = parse_optional_number(quotes.get("best_ask"))
        bid_sz = parse_optional_number(quotes.get("bid_size"))
        ask_sz = parse_optional_number(quotes.get("ask_size"))
        if isinstance(q, list) and len(q) >= 4:
            if ask is None:
                ask = parse_optional_number(q[0])
            if ask_sz is None:
                ask_sz = parse_optional_number(q[1])
            if bid is None:
                bid = parse_optional_number(q[2])
            if bid_sz is None:
                bid_sz = parse_optional_number(q[3])
        mark = parse_optional_number(first_defined(row.get("m"), row.get("mark_price"), row.get("close")))
        if not symbol:
            return None
        bid_f = 0.0 if bid is None else bid
        ask_f = 0.0 if ask is None else ask
        mark_f = 0.0 if mark is None else mark
        if bid_f <= 0 and ask_f <= 0 and mark_f <= 0:
            return None
        ohlc = row.get("ohlc") if isinstance(row.get("ohlc"), list) else []
        last = parse_optional_number(first_defined(row.get("close"), ohlc[-1] if ohlc else None))
        oi_raw = row.get("oi")
        if isinstance(oi_raw, list) and oi_raw:
            oi = parse_optional_number(oi_raw[0])
        else:
            oi = parse_optional_number(first_defined(row.get("open_interest"), oi_raw))
        last_f = 0.0 if last is None else last
        oi_f = 0.0 if oi is None else oi
        index = parse_optional_number(first_defined(envelope.get("sp"), row.get("spot_price")))
        funding = parse_optional_number(row.get("funding_rate")) if "funding_rate" in row else None
        if "ts" in envelope and envelope.get("ts") not in (None, ""):
            ts_raw, ts_field = envelope.get("ts"), FIELD_WS_TICKER_TS
        elif "ts" in row and row.get("ts") not in (None, ""):
            ts_raw, ts_field = row.get("ts"), FIELD_WS_TICKER_TS
        elif "timestamp" in row and row.get("timestamp") not in (None, ""):
            ts_raw, ts_field = row.get("timestamp"), FIELD_REST_TICKER_TIMESTAMP
        else:
            ts_raw, ts_field = None, FIELD_WS_TICKER_TS
        ts = apply_timestamp_contract(ts_field, ts_raw)
        bid_sz_f = 0.0 if bid_sz is None else bid_sz
        ask_sz_f = 0.0 if ask_sz is None else ask_sz
        index_f = 0.0 if index is None else index
        funding_f = 0.0 if funding is None else funding
        return {
            "symbol": symbol,
            "bid": bid_f,
            "ask": ask_f,
            "bid_size": bid_sz_f,
            "ask_size": ask_sz_f,
            "bids": [[bid_f, bid_sz_f]] if bid_f > 0 else [],
            "asks": [[ask_f, ask_sz_f]] if ask_f > 0 else [],
            "last": last_f,
            "mark": mark_f,
            "index": index_f,
            "funding": funding_f,
            "oi": oi_f,
            "venue_ts_raw": ts.raw,
            "venue_ts_field": ts.field,
            "source_ts_status": ts.status,
            "source_ts_ms": ts.source_ts_ms,
            "source_ts_kind": ts.semantic_kind,
            "fields_present": {
                "bid": bid is not None,
                "ask": ask is not None,
                "bid_size": bid_sz is not None,
                "ask_size": ask_sz is not None,
                "last": last is not None,
                "mark": mark is not None,
                "index": index is not None,
                "funding": funding is not None,
                "oi": oi is not None,
            },
        }

    def _parse_trade(self, raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        symbol = str(first_defined(raw.get("sy"), raw.get("symbol"), "")).upper()
        price = parse_optional_number(first_defined(raw.get("p"), raw.get("price")))
        amount = parse_optional_number(first_defined(raw.get("s"), raw.get("size"), raw.get("quantity")))
        if not symbol or price is None or amount is None or price <= 0 or amount <= 0:
            return None
        buyer_role = str(first_defined(raw.get("r"), raw.get("buyer_role"), "")).lower()
        side = "buy" if buyer_role in ("t", "taker") else "sell"
        side_raw = raw.get("side")
        if isinstance(side_raw, str) and side_raw.lower() in ("buy", "sell"):
            side = side_raw.lower()
        t_res = apply_timestamp_contract(FIELD_WS_TRADES_T, raw["t"] if "t" in raw else None)
        pub = apply_timestamp_contract(FIELD_WS_TRADES_PUBLISH_TS, raw["ts"] if "ts" in raw else None)
        return {
            "symbol": symbol,
            "price": price,
            "amount": amount,
            "side": side,
            "venue_ts_raw": t_res.raw,
            "venue_ts_field": t_res.field,
            "source_ts_status": t_res.status,
            "source_ts_ms": t_res.source_ts_ms,
            "source_ts_kind": t_res.semantic_kind,
            "publish_ts_raw": pub.raw,
            "publish_ts_status": pub.status,
            "publish_ts_kind": pub.semantic_kind,
            "publish_ts_field": pub.field,
        }

    @staticmethod
    def _levels(raw_levels: Any) -> List[List[float]]:
        out: List[List[float]] = []
        if not isinstance(raw_levels, list):
            return out
        for lvl in raw_levels:
            if isinstance(lvl, (list, tuple)) and len(lvl) >= 2:
                px, sz = _f(lvl[0]), _f(lvl[1])
            elif isinstance(lvl, dict):
                px = _f(lvl.get("price") or lvl.get("p"))
                sz = _f(lvl.get("size") or lvl.get("s") or lvl.get("quantity"))
            else:
                continue
            if px > 0 and sz > 0:
                out.append([px, sz])
        return out

    def _emit_ticker(self, symbol: str, parsed: Dict[str, Any]) -> None:
        if self._on_ticker:
            self._safe_cb(self._on_ticker, symbol, parsed)

    def _emit_book(self, symbol: str, parsed: Dict[str, Any]) -> None:
        if self._on_book:
            self._safe_cb(self._on_book, symbol, parsed)

    def _emit_trade(self, symbol: str, parsed: Dict[str, Any]) -> None:
        if self._on_trade:
            self._safe_cb(self._on_trade, symbol, parsed)

    def _safe_cb(self, cb: Callable, symbol: str, parsed: Dict[str, Any]) -> None:
        self._cb_tasks.schedule(cb, symbol, parsed)
