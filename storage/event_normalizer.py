"""
Phase 5 — raw event normalizer.

Pure, side-effect-free transforms from the passive-callback normalized
objects (TradeRecord, TickerSnapshot, OrderBookSnapshot, LiquidationRecord,
OptionsChainSnapshot, FundingSnapshot, OISnapshot) into JSON-safe raw-event
dicts.

Isolation / correctness constraints honored here:
  * No adapter internals or WebSocket loops are touched. These functions
    consume only public callback objects and getter return values (duck-typed
    via getattr, so no heavy imports are required).
  * `source_ts_ms` is populated ONLY where a venue timestamp is *verified*
    (Deribit trades via ``ts_ms``; Delta WS ticker ``ts`` when converted
    under the documented-µs contract and attached as ``src_ts_kind='VENUE'``).
    Unresolved Delta book/trade times stay LOCAL with ``source_ts_ms = NULL``.
  * The canonical event time (`event_ts_ms`) is decided by the caller —
    Phase 5 resolves it to `ingest_ts_ms` — NOT here.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

# (exchange, channel) pairs whose callback object's `ts_ms` is a VENUE time.
_VENUE_TS = {
    ("deribit", "trade"),
}

_UNDERLYING_TOKENS = ("BTC", "ETH")


def underlying_for(symbol: str) -> str:
    """Best-effort underlying ('BTC'/'ETH') from a venue symbol string."""
    s = str(symbol or "").upper()
    for tok in _UNDERLYING_TOKENS:
        if tok in s:
            return tok
    return "UNKNOWN"


def _f(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _src_ts(exchange: str, channel: str, ts_ms: float, obj: Any = None) -> Tuple[str, Optional[float]]:
    """Return (src_ts_kind, source_ts_ms) for a given event.

    Explicit ``src_ts_kind='VENUE'`` + ``source_ts_ms`` on the callback object
    wins. Unresolved/missing venue time is LOCAL with source_ts_ms NULL —
    never invent a venue clock from ingest wall-clock ``ts_ms``.
    """
    kind = str(getattr(obj, "src_ts_kind", "") or "")
    src = getattr(obj, "source_ts_ms", None)
    if kind == "VENUE" and src is not None:
        try:
            src_f = float(src)
        except (TypeError, ValueError):
            src_f = None
        if src_f is not None and src_f > 0:
            return "VENUE", src_f
    if (exchange, channel) in _VENUE_TS and ts_ms and ts_ms > 0:
        return "VENUE", float(ts_ms)
    return "LOCAL", None


def _base(
    exchange: str,
    channel: str,
    kind: str,
    symbol: str,
    payload: Dict[str, Any],
    ts_ms: float,
    seq_id: str = "",
    obj: Any = None,
) -> Dict[str, Any]:
    src_kind, source_ts = _src_ts(exchange, channel, ts_ms, obj)
    return {
        "exchange": exchange,
        "channel": channel,
        "kind": kind,
        "symbol": symbol,
        "underlying": underlying_for(symbol),
        "src_ts_kind": src_kind,
        "source_ts_ms": source_ts,
        "seq_id": seq_id,
        "payload": json.dumps(payload, sort_keys=True),
    }


def normalize_trade(rec: Any) -> Dict[str, Any]:
    exchange = str(getattr(rec, "exchange", "") or "")
    symbol = str(getattr(rec, "symbol", "") or "")
    ts_ms = _f(getattr(rec, "ts_ms", 0))
    payload = {
        "price": _f(getattr(rec, "price", 0)),
        "amount": _f(getattr(rec, "amount", 0)),
        "side": str(getattr(rec, "side", "") or ""),
        "notional": _f(getattr(rec, "notional", 0)),
        "trade_id": str(getattr(rec, "trade_id", "") or ""),
        "ts_ms": ts_ms,
        "source_ts_status": str(getattr(rec, "source_ts_status", "") or ""),
        "venue_ts_field": str(getattr(rec, "venue_ts_field", "") or ""),
        "venue_ts_raw": getattr(rec, "venue_ts_raw", None),
        "transition_break": bool(getattr(rec, "transition_break", False)),
        "publish_ts_raw": getattr(rec, "publish_ts_raw", None),
        "publish_ts_status": str(getattr(rec, "publish_ts_status", "") or ""),
        "source_ts_kind": str(getattr(rec, "source_ts_kind", "") or ""),
    }
    return _base(
        exchange, "trade", "event", symbol, payload, ts_ms,
        seq_id=str(getattr(rec, "trade_id", "") or ""),
        obj=rec,
    )


def normalize_ticker(snap: Any) -> Dict[str, Any]:
    exchange = str(getattr(snap, "exchange", "") or "")
    symbol = str(getattr(snap, "symbol", "") or "")
    ts_ms = _f(getattr(snap, "ts_ms", 0))
    payload = {
        "bid": _f(getattr(snap, "bid", 0)),
        "ask": _f(getattr(snap, "ask", 0)),
        "last": _f(getattr(snap, "last", 0)),
        "mark_price": _f(getattr(snap, "mark_price", 0)),
        "index_price": _f(getattr(snap, "index_price", 0)),
        "funding_rate": _f(getattr(snap, "funding_rate", 0)),
        "open_interest": _f(getattr(snap, "open_interest", 0)),
        "open_interest_usd": _f(getattr(snap, "open_interest_usd", 0)),
        "volume_24h": _f(getattr(snap, "volume_24h", 0)),
        "basis": _f(getattr(snap, "basis", 0)),
        "ts_ms": ts_ms,
        "source_ts_status": str(getattr(snap, "source_ts_status", "") or ""),
        "venue_ts_field": str(getattr(snap, "venue_ts_field", "") or ""),
        "venue_ts_raw": getattr(snap, "venue_ts_raw", None),
        "transition_break": bool(getattr(snap, "transition_break", False)),
        "field_status": getattr(snap, "field_status", None) or {},
        "field_ingest_ts_ms": getattr(snap, "field_ingest_ts_ms", None) or {},
        "field_age_ms": getattr(snap, "field_age_ms", None) or {},
    }
    return _base(exchange, "ticker", "event", symbol, payload, ts_ms, obj=snap)


def normalize_orderbook(snap: Any) -> Dict[str, Any]:
    exchange = str(getattr(snap, "exchange", "") or "")
    symbol = str(getattr(snap, "symbol", "") or "")
    ts_ms = _f(getattr(snap, "ts_ms", 0))
    bids = [
        [float(lvl.price), float(lvl.size)]
        for lvl in (getattr(snap, "bids", None) or [])
        if getattr(lvl, "price", 0) and getattr(lvl, "size", 0)
    ]
    asks = [
        [float(lvl.price), float(lvl.size)]
        for lvl in (getattr(snap, "asks", None) or [])
        if getattr(lvl, "price", 0) and getattr(lvl, "size", 0)
    ]
    payload = {
        "bids": bids,
        "asks": asks,
        "ts_ms": ts_ms,
        "source_ts_status": str(getattr(snap, "source_ts_status", "") or ""),
        "venue_ts_field": str(getattr(snap, "venue_ts_field", "") or ""),
        "venue_ts_raw": getattr(snap, "venue_ts_raw", None),
        "transition_break": bool(getattr(snap, "transition_break", False)),
        "lts_raw": getattr(snap, "lts_raw", None),
        "lts_status": str(getattr(snap, "lts_status", "") or ""),
        "lts_semantic_kind": str(getattr(snap, "lts_semantic_kind", "") or ""),
    }
    return _base(exchange, "orderbook", "event", symbol, payload, ts_ms, obj=snap)


def normalize_liquidation(rec: Any) -> Dict[str, Any]:
    exchange = str(getattr(rec, "exchange", "") or "")
    symbol = str(getattr(rec, "symbol", "") or "")
    ts_ms = _f(getattr(rec, "ts_ms", 0))
    payload = {
        "side": str(getattr(rec, "side", "") or ""),
        "price": _f(getattr(rec, "price", 0)),
        "amount": _f(getattr(rec, "amount", 0)),
        "notional": _f(getattr(rec, "notional", 0)),
        "ts_ms": ts_ms,
    }
    return _base(exchange, "liquidation", "event", symbol, payload, ts_ms)


def normalize_options(chain: Any) -> Dict[str, Any]:
    exchange = "deribit"
    currency = str(getattr(chain, "currency", "") or "")
    symbol = currency.upper() if currency else "UNKNOWN"
    ts_ms = _f(getattr(chain, "ts_ms", 0))
    strikes: List[Dict[str, Any]] = []
    for inst, s in (getattr(chain, "strikes", None) or {}).items():
        strikes.append({
            "instrument": str(getattr(s, "instrument", inst) or inst),
            "opt_type": str(getattr(s, "opt_type", "") or ""),
            "strike": _f(getattr(s, "strike", 0)),
            "expiry_ts": _f(getattr(s, "expiry_ts", 0)),
            "expiry_str": str(getattr(s, "expiry_str", "") or ""),
            "iv": _f(getattr(s, "iv", 0)),
            "delta": _f(getattr(s, "delta", 0)),
            "gamma": _f(getattr(s, "gamma", 0)),
            "vega": _f(getattr(s, "vega", 0)),
            "vanna": _f(getattr(s, "vanna", 0)),
            "charm": _f(getattr(s, "charm", 0)),
            "oi": _f(getattr(s, "oi", 0)),
            "oi_usd": _f(getattr(s, "oi_usd", 0)),
            "volume": _f(getattr(s, "volume", 0)),
            "volume_usd": _f(getattr(s, "volume_usd", 0)),
            "bid": _f(getattr(s, "bid", 0)),
            "ask": _f(getattr(s, "ask", 0)),
            "mark": _f(getattr(s, "mark", 0)),
            "underlying": _f(getattr(s, "underlying", 0)),
        })
    payload = {
        "currency": currency,
        "spot_ref": _f(getattr(chain, "spot_ref", 0)),
        "strike_count": len(strikes),
        "strikes": strikes,
        "ts_ms": ts_ms,
    }
    return _base(exchange, "options", "snapshot", symbol, payload, ts_ms)


def normalize_funding(snap: Any) -> Dict[str, Any]:
    exchange = str(getattr(snap, "exchange", "") or "")
    symbol = str(getattr(snap, "symbol", "") or "")
    ts_ms = _f(getattr(snap, "ts_ms", 0))
    payload = {
        "rate": _f(getattr(snap, "rate", 0)),
        "rate_annual": _f(getattr(snap, "rate_annual", 0)),
        "next_funding": _f(getattr(snap, "next_funding", 0)),
        "ts_ms": ts_ms,
    }
    return _base(exchange, "funding", "snapshot", symbol, payload, ts_ms)


def normalize_oi(snap: Any) -> Dict[str, Any]:
    exchange = str(getattr(snap, "exchange", "") or "")
    symbol = str(getattr(snap, "symbol", "") or "")
    ts_ms = _f(getattr(snap, "ts_ms", 0))
    payload = {
        "oi": _f(getattr(snap, "oi", 0)),
        "oi_usd": _f(getattr(snap, "oi_usd", 0)),
        "ts_ms": ts_ms,
    }
    return _base(exchange, "oi", "snapshot", symbol, payload, ts_ms)
