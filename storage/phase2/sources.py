"""Venue payload normalizers for Phase 2.

Pure transforms: each function receives an already-fetched payload plus the
receive timestamp and returns canonical rows. No network access happens here,
so every normalizer is deterministic and testable from fixtures.

Provenance rules enforced in this module:
  * A venue event timestamp is used only when the venue actually published one.
  * Snapshot endpoints without per-row timestamps leave ``event_timestamp_utc``
    null (the receive timestamp is the availability time used for PIT joins).
  * Delta ``spot_price`` is not relabelled as ``index_price``; Delta publishes no
    index field in its ticker payload.
  * Binance/OKX/Bybit rows are permanently tagged ``proxy_only=True`` and
    ``live_signal_allowed=False``.
  * Missing values stay null; nothing is filled with zero.
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Dict, Iterable, List, Optional, Sequence

from storage.phase2.schema import coerce_row, empty_row, timestamp_to_ms

DELTA_PROXY_META = {
    "target_venue": "delta",
    "mapping_quality": "LOW",
    "time_alignment_method": (
        "UTC venue event timestamp aligned to Delta decision time by exact epoch "
        "comparison; no interpolation"
    ),
    "unit_conversion_method": (
        "source contract size retained; not converted to a Delta contract multiplier"
    ),
}

_DELTA_OPTION_TYPE = {"call_options": "call", "put_options": "put", "C": "call", "P": "put"}


def _common(
    *,
    venue: str,
    dataset: str,
    symbol: str,
    instrument_type: str,
    event_type: str,
    event_ts: Optional[int],
    receive_ts: int,
    published_ts: Optional[int] = None,
    precision: str = "ms",
    snapshot: bool = False,
) -> Dict[str, Any]:
    row = empty_row()
    row.update(
        {
            "source_venue": venue,
            "source_dataset": dataset,
            "symbol": symbol,
            "instrument_type": instrument_type,
            "event_type": event_type,
            "event_timestamp_utc": event_ts,
            "receive_timestamp_utc": int(receive_ts),
            "local_timestamp_utc": int(receive_ts),
            "ingest_timestamp_utc": int(receive_ts),
            "publication_timestamp_utc": published_ts,
            "is_snapshot": bool(snapshot),
            "event_time_precision": precision,
            "data_status": "",
        }
    )
    return row


def _proxy(row: Dict[str, Any], *, target_symbol: str) -> Dict[str, Any]:
    row["proxy_only"] = True
    row["live_signal_allowed"] = False
    row["source_venue"] = row["source_venue"].lower()
    row["target_venue"] = DELTA_PROXY_META["target_venue"]
    row["target_instrument"] = target_symbol
    row["mapping_reason"] = (
        f"{row['source_venue']} {row['symbol']} is a research/backtest proxy for "
        f"Delta {target_symbol}; it is not Delta execution truth"
    )
    row["mapping_quality"] = DELTA_PROXY_META["mapping_quality"]
    row["time_alignment_method"] = DELTA_PROXY_META["time_alignment_method"]
    row["unit_conversion_method"] = DELTA_PROXY_META["unit_conversion_method"]
    return row


def _ms_from(value: Any, unit: str) -> Optional[int]:
    return timestamp_to_ms(value, unit)


def auto_ms(value: Any) -> Optional[int]:
    """Epoch timestamp with unit inferred from magnitude (archives vary by year)."""
    if value is None or value == "":
        return None
    try:
        raw = int(float(value))
    except (TypeError, ValueError):
        return None
    if raw <= 0:
        return None
    if raw > 100_000_000_000_000_000:
        return raw // 1_000_000
    if raw > 100_000_000_000_000:
        return raw // 1_000
    if raw > 100_000_000_000:
        return raw
    return raw * 1_000


def _float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out


# ---------------------------------------------------------------- settlement grid

FUNDING_SETTLEMENT_GRID_HOURS = 8


def funding_settlement_ms(
    ts_ms: Optional[int], *, interval_hours: int = FUNDING_SETTLEMENT_GRID_HOURS
) -> Optional[int]:
    """Snap a funding timestamp to its UTC settlement boundary.

    Binance and Bybit settle on fixed 8 h UTC boundaries (00/08/16). A history
    row that lands milliseconds off the boundary belongs to the boundary it is
    nearest to; the raw vendor timestamp is kept in ``vendor_fields_json`` so the
    snap is auditable.
    """
    if ts_ms is None:
        return None
    step = int(interval_hours) * 3_600_000
    if step <= 0:
        raise ValueError("interval_hours must be positive")
    return ((int(ts_ms) + step // 2) // step) * step


def _apply_settlement(
    row: Dict[str, Any],
    vendor_ts: Optional[int],
    *,
    interval_hours: int = FUNDING_SETTLEMENT_GRID_HOURS,
    tolerance_ms: int = 60_000,
) -> None:
    """Attach a settlement boundary only when the row actually is a settlement.

    Venues that also publish intra-interval observations (Deribit's hourly
    series) must not have those rows snapped onto a boundary hours away: an
    observation is not a settlement, so it keeps a null settlement time.
    """
    if vendor_ts is None:
        row["settlement_timestamp_utc"] = None
        return
    settled = funding_settlement_ms(vendor_ts, interval_hours=interval_hours)
    row["vendor_settlement_timestamp_utc"] = int(vendor_ts)
    if settled is None or abs(int(vendor_ts) - settled) > int(tolerance_ms):
        row["settlement_timestamp_utc"] = None
        row["data_quality_flags"] = list(row.get("data_quality_flags") or []) + [
            "SETTLEMENT_OFF_GRID"
        ]
        return
    row["settlement_timestamp_utc"] = settled
    if int(vendor_ts) != settled:
        row["data_quality_flags"] = list(row.get("data_quality_flags") or []) + [
            "SETTLEMENT_TIME_GRID_SNAPPED"
        ]


def _interval_hours(value: Any) -> int:
    try:
        hours = int(float(value))
    except (TypeError, ValueError):
        return FUNDING_SETTLEMENT_GRID_HOURS
    return hours if hours > 0 else FUNDING_SETTLEMENT_GRID_HOURS


def _apply_interval_publication(
    row: Dict[str, Any], event_ts: Optional[int], interval_ms: Optional[int]
) -> None:
    """An interval-bucketed sample is only public at the end of its bucket."""
    if interval_ms is None:
        return
    if event_ts is None:
        row["publication_timestamp_utc"] = None
        return
    row["publication_timestamp_utc"] = int(event_ts) + int(interval_ms)
    row["publication_time_basis"] = "interval_end"
    row["data_quality_flags"] = list(row.get("data_quality_flags") or []) + ["PROXY_ONLY"]


# ---------------------------------------------------------------- Delta


def normalize_delta_ticker(
    payload: Dict[str, Any],
    *,
    symbol: str,
    underlying: str,
    receive_ts: int,
) -> List[Dict[str, Any]]:
    if isinstance(payload, dict) and "result" in payload:
        items = payload["result"]
        if isinstance(items, dict):
            items = [items]
    elif isinstance(payload, list):
        items = payload
    else:
        items = [payload]
    rows: List[Dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict) or str(item.get("symbol") or "") != symbol:
            continue
        quotes = item.get("quotes") or {}
        event_ts = _ms_from(item.get("timestamp"), "us")
        if event_ts is None:
            event_ts = _ms_from(item.get("time"), "iso")
        row = _common(
            venue="delta",
            dataset="ticker",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="ticker",
            event_ts=event_ts,
            receive_ts=receive_ts,
            published_ts=event_ts,
            precision="us" if item.get("timestamp") is not None else "iso_ns",
            snapshot=False,
        )
        row.update(
            {
                "instrument_id": str(item.get("product_id") or ""),
                "price": _float(item.get("close")),
                "mark_price": _float(item.get("mark_price")),
                "spot_price": _float(item.get("spot_price")),
                "funding_rate": _float(item.get("funding_rate")),
                "open_interest": _float(item.get("oi_contracts")),
                "open_interest_value": _float(item.get("oi_value_usd")),
                "contract_multiplier": _float(item.get("contract_value")),
                "bid_price": _float(quotes.get("best_bid")),
                "ask_price": _float(quotes.get("best_ask")),
                "bid_size": _float(quotes.get("bid_size")),
                "ask_size": _float(quotes.get("ask_size")),
                "quote_currency": str(item.get("turnover_symbol") or "USD"),
                "settlement_currency": str(item.get("settling_asset") or underlying),
                "underlying": underlying,
                "contract_type_raw": str(item.get("contract_type") or ""),
                "source_endpoint": "GET /v2/tickers",
                "source_row_id": f"{symbol}:{item.get('timestamp')}",
                "raw_event_time": str(item.get("timestamp") or item.get("time") or ""),
            }
        )
        rows.append(coerce_row(row))
    return rows


def delta_trade_side(item: Dict[str, Any]) -> Optional[str]:
    """Aggressor side from Delta role fields; unknown roles stay null."""
    buyer, seller = str(item.get("buyer_role") or ""), str(item.get("seller_role") or "")
    if seller == "taker" and buyer != "taker":
        return "sell"
    if buyer == "taker" and seller != "taker":
        return "buy"
    return None


def normalize_delta_trades(
    payload: Dict[str, Any],
    *,
    symbol: str,
    underlying: str,
    receive_ts: int,
    seen: Optional[set] = None,
) -> List[Dict[str, Any]]:
    if isinstance(payload, dict) and "result" in payload:
        items = payload["result"]
    elif isinstance(payload, list):
        items = payload
    else:
        items = [payload]
    rows: List[Dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("timestamp"), "us")
        key = (symbol, item.get("timestamp"), str(item.get("price")), str(item.get("size")))
        if seen is not None:
            if key in seen:
                continue
            seen.add(key)
        row = _common(
            venue="delta",
            dataset="trades",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="trade",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="us",
        )
        row.update(
            {
                "instrument_id": symbol,
                "price": _float(item.get("price")),
                "size": _float(item.get("size")),
                "side": delta_trade_side(item),
                "notional_usd": (
                    _float(item.get("price")) * _float(item.get("size"))
                    if _float(item.get("price")) is not None and _float(item.get("size")) is not None
                    else None
                ),
                "underlying": underlying,
                "source_endpoint": "GET /v2/trades/{symbol}",
                "source_row_id": f"{symbol}:{item.get('timestamp')}:{item.get('price')}:{item.get('size')}",
                "raw_event_time": str(item.get("timestamp") or ""),
            }
        )
        rows.append(coerce_row(row))
    return rows


def normalize_delta_candles(
    payload: Dict[str, Any],
    *,
    symbol: str,
    underlying: str,
    resolution_ms: int,
    receive_ts: int,
) -> List[Dict[str, Any]]:
    result = payload.get("result") if isinstance(payload, dict) else payload
    rows: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("time"), "s")
        row = _common(
            venue="delta",
            dataset="candles",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="candle",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="s",
        )
        row.update(
            {
                "instrument_id": symbol,
                "open_price": _float(item.get("open")),
                "high_price": _float(item.get("high")),
                "low_price": _float(item.get("low")),
                "close_price": _float(item.get("close")),
                "price": _float(item.get("close")),
                "volume": _float(item.get("volume")),
                "underlying": underlying,
                "source_endpoint": "GET /v2/history/candles",
                "source_row_id": f"{symbol}:{item.get('time')}",
                "raw_event_time": str(item.get("time") or ""),
                "bar_resolution_ms": resolution_ms,
            }
        )
        rows.append(coerce_row(row))
    return rows


def normalize_delta_products(
    payload: Dict[str, Any],
    *,
    receive_ts: int,
) -> List[Dict[str, Any]]:
    result = payload.get("result") if isinstance(payload, dict) else payload
    if isinstance(result, dict):
        result = [result]
    rows: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict):
            continue
        ctype = str(item.get("contract_type") or "")
        if "option" in ctype:
            itype = "option"
            etype = "option_instrument"
        elif ctype == "perpetual_futures":
            itype = "perpetual"
            etype = "instrument"
        elif "futures" in ctype:
            itype = "future"
            etype = "instrument"
        else:
            itype = "unknown"
            etype = "instrument"
        settlement = _ms_from(item.get("settlement_time"), "iso")
        row = _common(
            venue="delta",
            dataset="products",
            symbol=str(item.get("symbol") or ""),
            instrument_type=itype,
            event_type=etype,
            event_ts=None,
            receive_ts=receive_ts,
            snapshot=True,
            precision="none",
        )
        row.update(
            {
                "instrument_id": str(item.get("id") or item.get("product_id") or ""),
                "contract_multiplier": _float(item.get("contract_value")),
                "expiry": settlement,
                "strike": _float(item.get("strike_price")),
                "option_type": _DELTA_OPTION_TYPE.get(ctype, ""),
                "quote_currency": str(item.get("quoting_asset") or ""),
                "settlement_currency": str(item.get("settling_asset") or ""),
                "underlying": str(item.get("underlying_asset_symbol") or ""),
                "contract_type_raw": ctype,
                "source_endpoint": "GET /v2/products",
                "source_row_id": str(item.get("symbol") or ""),
                "vendor_state": str(item.get("state") or ""),
                "tick_size": item.get("tick_size"),
            }
        )
        rows.append(coerce_row(row))
    return rows


def normalize_delta_option_chain(
    payload: Dict[str, Any],
    *,
    underlyings: Sequence[str],
    receive_ts: int,
    products_meta: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    result = payload.get("result") if isinstance(payload, dict) else payload
    metas = products_meta or {}
    rows: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict) or "option" not in str(item.get("contract_type") or ""):
            continue
        underlying = str(item.get("underlying_asset_symbol") or "")
        if underlyings and underlying not in underlyings:
            continue
        symbol = str(item.get("symbol") or "")
        meta = metas.get(symbol, {})
        quotes = item.get("quotes") or {}
        greeks = item.get("greeks") or {}
        row = _common(
            venue="delta",
            dataset="options_chain",
            symbol=symbol,
            instrument_type="option",
            event_type="option_quote",
            event_ts=None,
            receive_ts=receive_ts,
            snapshot=True,
            precision="none",
        )
        row.update(
            {
                "instrument_id": str(item.get("product_id") or meta.get("id") or ""),
                "price": _float(item.get("close")),
                "mark_price": _float(item.get("mark_price")),
                "spot_price": _float(item.get("spot_price")),
                "bid_price": _float(quotes.get("best_bid")),
                "ask_price": _float(quotes.get("best_ask")),
                "bid_size": _float(quotes.get("bid_size")),
                "ask_size": _float(quotes.get("ask_size")),
                "implied_volatility": _float(quotes.get("mark_iv")),
                "open_interest": _float(item.get("oi_contracts")),
                "open_interest_value": _float(item.get("oi_value_usd")),
                "contract_multiplier": _float(
                    item.get("contract_value") or meta.get("contract_value")
                ),
                "strike": _float(item.get("strike_price") or meta.get("strike_price")),
                "expiry": _ms_from(meta.get("settlement_time"), "iso"),
                "option_type": _DELTA_OPTION_TYPE.get(
                    str(item.get("contract_type") or ""), ""
                ),
                "underlying": underlying,
                "contract_type_raw": str(item.get("contract_type") or ""),
                "delta": _float(greeks.get("delta")),
                "gamma": _float(greeks.get("gamma")),
                "theta": _float(greeks.get("theta")),
                "vega": _float(greeks.get("vega")),
                "greeks_source": "delta_ticker" if greeks else "",
                "source_endpoint": "GET /v2/tickers?contract_types=call_options,put_options",
                "source_row_id": f"{symbol}:snapshot",
                "raw_event_time": str(item.get("time") or ""),
                "vendor_venue_time": str(item.get("time") or ""),
            }
        )
        rows.append(coerce_row(row))
    return rows


# ---------------------------------------------------------------- Deribit


def normalize_deribit_ticker(
    result: Dict[str, Any],
    *,
    contract_size: Optional[float],
    receive_ts: int,
) -> List[Dict[str, Any]]:
    if not isinstance(result, dict):
        return []
    symbol = str(result.get("instrument_name") or "")
    event_ts = _ms_from(result.get("timestamp"), "ms")
    row = _common(
        venue="deribit",
        dataset="perp_ticker",
        symbol=symbol,
        instrument_type="perpetual",
        event_type="ticker",
        event_ts=event_ts,
        receive_ts=receive_ts,
        published_ts=event_ts,
        precision="ms",
    )
    row.update(
        {
            "instrument_id": symbol,
            "price": _float(result.get("last_price")),
            "mark_price": _float(result.get("mark_price")),
            "index_price": _float(result.get("index_price")),
            "open_interest": _float(result.get("open_interest")),
            "contract_multiplier": contract_size,
            "funding_rate": _float(result.get("current_funding")),
            "bid_price": _float(result.get("best_bid_price")),
            "ask_price": _float(result.get("best_ask_price")),
            "bid_size": _float(result.get("best_bid_amount")),
            "ask_size": _float(result.get("best_ask_amount")),
            "settlement_currency": "USD",
            "underlying": symbol.split("-")[0],
            "source_endpoint": "GET /public/ticker",
            "source_row_id": f"{symbol}:{result.get('timestamp')}",
            "raw_event_time": str(result.get("timestamp") or ""),
            "vendor_funding_8h": result.get("funding_8h"),
            "vendor_interest_value": result.get("interest_value"),
        }
    )
    return [coerce_row(row)]


def normalize_deribit_trades(
    result: Dict[str, Any],
    *,
    receive_ts: int,
    instrument_type: str = "perpetual",
    source_endpoint: str = "GET /public/get_last_trades_by_instrument",
) -> List[Dict[str, Any]]:
    trades = result.get("trades") if isinstance(result, dict) else None
    rows: List[Dict[str, Any]] = []
    for item in trades or []:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("instrument_name") or "")
        ts = _ms_from(item.get("timestamp"), "ms")
        amount = _float(item.get("amount"))
        price = _float(item.get("price"))
        row = _common(
            venue="deribit",
            dataset="trades",
            symbol=symbol,
            instrument_type=instrument_type,
            event_type="trade",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "price": price,
                "size": _float(item.get("contracts")),
                "notional_usd": amount,
                "side": str(item.get("direction") or "") or None,
                "trade_id": str(item.get("trade_id") or ""),
                "sequence_id": str(item.get("trade_seq") or ""),
                "mark_price": _float(item.get("mark_price")),
                "index_price": _float(item.get("index_price")),
                "implied_volatility": _float(item.get("iv")),
                "settlement_currency": "USD",
                "underlying": symbol.split("-")[0],
                "source_endpoint": source_endpoint,
                "source_row_id": str(item.get("trade_id") or ""),
                "raw_event_time": str(item.get("timestamp") or ""),
                "vendor_tick_direction": item.get("tick_direction"),
            }
        )
        rows.append(coerce_row(row))
    return rows


def normalize_deribit_funding(
    result: Iterable[Dict[str, Any]],
    *,
    symbol: str,
    receive_ts: int,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("timestamp"), "ms")
        row = _common(
            venue="deribit",
            dataset="funding",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="funding",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "funding_rate": _float(item.get("interest_8h")),
                "funding_rate_1h": _float(item.get("interest_1h")),
                "index_price": _float(item.get("index_price")),
                "underlying": symbol.split("-")[0],
                "source_endpoint": "GET /public/get_funding_rate_history",
                "source_row_id": f"{symbol}:{item.get('timestamp')}",
                "raw_event_time": str(item.get("timestamp") or ""),
                "vendor_prev_index_price": item.get("prev_index_price"),
            }
        )
        _apply_settlement(row, ts)
        rows.append(coerce_row(row))
    return rows


def normalize_deribit_instruments(
    result: Iterable[Dict[str, Any]],
    *,
    receive_ts: int,
    kind: str,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("instrument_name") or "")
        if kind == "option":
            itype, etype = "option", "option_instrument"
        elif kind == "future":
            itype, etype = "future", "instrument"
        else:
            itype, etype = "perpetual", "instrument"
        row = _common(
            venue="deribit",
            dataset=f"instruments_{kind}",
            symbol=symbol,
            instrument_type=itype,
            event_type=etype,
            event_ts=None,
            receive_ts=receive_ts,
            snapshot=True,
            precision="none",
        )
        row.update(
            {
                "instrument_id": str(item.get("instrument_id") or symbol),
                "contract_multiplier": _float(item.get("contract_size")),
                "expiry": _ms_from(item.get("expiration_timestamp"), "ms"),
                "strike": _float(item.get("strike")),
                "option_type": str(item.get("option_type") or ""),
                "quote_currency": str(item.get("quote_currency") or ""),
                "settlement_currency": str(item.get("settlement_currency") or ""),
                "underlying": str(item.get("base_currency") or ""),
                "contract_type_raw": str(item.get("instrument_type") or ""),
                "source_endpoint": "GET /public/get_instruments",
                "source_row_id": symbol,
                "vendor_state": str(item.get("state") or ""),
                "vendor_tick_size": item.get("tick_size"),
                "vendor_min_trade_amount": item.get("min_trade_amount"),
            }
        )
        rows.append(coerce_row(row))
    return rows


def normalize_deribit_book_summary(
    result: Iterable[Dict[str, Any]],
    *,
    underlying: str,
    receive_ts: int,
    instruments_meta: Optional[Dict[str, Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    metas = instruments_meta or {}
    rows: List[Dict[str, Any]] = []
    for item in result or []:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("instrument_name") or "")
        if not symbol.startswith(f"{underlying}-"):
            continue
        meta = metas.get(symbol, {})
        row = _common(
            venue="deribit",
            dataset="options_chain",
            symbol=symbol,
            instrument_type="option",
            event_type="option_quote",
            event_ts=None,
            receive_ts=receive_ts,
            snapshot=True,
            precision="none",
        )
        row.update(
            {
                "instrument_id": str(meta.get("instrument_id") or symbol),
                "price": _float(item.get("last")),
                "mark_price": _float(item.get("mark_price")),
                "spot_price": _float(item.get("underlying_price")),
                "bid_price": _float(item.get("bid_price")),
                "ask_price": _float(item.get("ask_price")),
                "implied_volatility": _float(item.get("mark_iv")),
                "open_interest": _float(item.get("open_interest")),
                "contract_multiplier": _float(meta.get("contract_size")),
                "strike": _float(meta.get("strike")),
                "expiry": _ms_from(meta.get("expiration_timestamp"), "ms"),
                "option_type": str(meta.get("option_type") or ""),
                "quote_currency": str(meta.get("quote_currency") or item.get("quote_currency") or ""),
                "settlement_currency": str(meta.get("settlement_currency") or ""),
                "underlying": underlying,
                "source_endpoint": "GET /public/get_book_summary_by_currency",
                "source_row_id": f"{symbol}:snapshot",
                "raw_event_time": "",
                "vendor_underlying_index": str(item.get("underlying_index") or ""),
                "vendor_interest_rate": item.get("interest_rate"),
                "vendor_volume": item.get("volume"),
                "vendor_volume_usd": item.get("volume_usd"),
            }
        )
        rows.append(coerce_row(row))
    return rows


def normalize_deribit_option_ticker(
    result: Dict[str, Any],
    *,
    receive_ts: int,
    instrument_meta: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    if not isinstance(result, dict):
        return []
    symbol = str(result.get("instrument_name") or "")
    meta = instrument_meta or {}
    greeks = result.get("greeks") or {}
    ts = _ms_from(result.get("timestamp"), "ms")
    row = _common(
        venue="deribit",
        dataset="option_ticker",
        symbol=symbol,
        instrument_type="option",
        event_type="option_quote",
        event_ts=ts,
        receive_ts=receive_ts,
        published_ts=ts,
        precision="ms",
    )
    row.update(
        {
            "instrument_id": str(meta.get("instrument_id") or symbol),
            "price": _float(result.get("last_price")),
            "mark_price": _float(result.get("mark_price")),
            "index_price": _float(result.get("index_price")),
            "spot_price": _float(result.get("underlying_price")),
            "bid_price": _float(result.get("best_bid_price")),
            "ask_price": _float(result.get("best_ask_price")),
            "bid_size": _float(result.get("best_bid_amount")),
            "ask_size": _float(result.get("best_ask_amount")),
            "implied_volatility": _float(result.get("mark_iv")),
            "open_interest": _float(result.get("open_interest")),
            "contract_multiplier": _float(meta.get("contract_size")),
            "strike": _float(meta.get("strike")),
            "expiry": _ms_from(meta.get("expiration_timestamp"), "ms"),
            "option_type": str(meta.get("option_type") or ""),
            "quote_currency": str(meta.get("quote_currency") or ""),
            "settlement_currency": str(meta.get("settlement_currency") or ""),
            "delta": _float(greeks.get("delta")),
            "gamma": _float(greeks.get("gamma")),
            "theta": _float(greeks.get("theta")),
            "vega": _float(greeks.get("vega")),
            "greeks_source": "deribit_ticker" if greeks else "",
            "underlying": symbol.split("-")[0],
            "source_endpoint": "GET /public/ticker",
            "source_row_id": f"{symbol}:{result.get('timestamp')}",
            "raw_event_time": str(result.get("timestamp") or ""),
            "vendor_underlying_index": str(result.get("underlying_index") or ""),
        }
    )
    return [coerce_row(row)]


def normalize_deribit_chart(
    result: Dict[str, Any],
    *,
    symbol: str,
    underlying: str,
    resolution_ms: int,
    receive_ts: int,
) -> List[Dict[str, Any]]:
    ticks = result.get("ticks") or []
    rows: List[Dict[str, Any]] = []
    for idx, raw_ts in enumerate(ticks):
        ts = _ms_from(raw_ts, "ms")
        if ts is None:
            continue
        row = _common(
            venue="deribit",
            dataset="candles",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="candle",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )

        def pick(name: str) -> Optional[float]:
            values = result.get(name) or []
            return float(values[idx]) if idx < len(values) and values[idx] is not None else None

        row.update(
            {
                "instrument_id": symbol,
                "open_price": pick("open"),
                "high_price": pick("high"),
                "low_price": pick("low"),
                "close_price": pick("close"),
                "price": pick("close"),
                "volume": pick("volume"),
                "underlying": underlying,
                "source_endpoint": "GET /public/get_tradingview_chart_data",
                "source_row_id": f"{symbol}:{raw_ts}",
                "raw_event_time": str(raw_ts),
                "bar_resolution_ms": resolution_ms,
            }
        )
        rows.append(coerce_row(row))
    return rows


# ---------------------------------------------------------------- proxies


def normalize_binance_klines(
    rows: Iterable[Sequence[Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    resolution_ms: int,
    endpoint: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if len(item) < 7:
            continue
        ts = auto_ms(item[0])
        row = _common(
            venue="binance",
            dataset="futures_klines",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="candle",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "open_price": _float(item[1]),
                "high_price": _float(item[2]),
                "low_price": _float(item[3]),
                "close_price": _float(item[4]),
                "price": _float(item[4]),
                "volume": _float(item[5]),
                "notional_usd": _float(item[7]),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": f"{symbol}:{item[0]}",
                "raw_event_time": str(item[0]),
                "bar_resolution_ms": resolution_ms,
                "vendor_trade_count": item[8] if len(item) > 8 else None,
            }
        )
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


def normalize_binance_aggtrades(
    rows: Iterable[Sequence[Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    endpoint: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if len(item) < 6:
            continue
        ts = auto_ms(item[5])
        is_buyer_maker = str(item[6]).lower() == "true" if len(item) > 6 else None
        row = _common(
            venue="binance",
            dataset="futures_aggtrades",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="trade",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "price": _float(item[1]),
                "size": _float(item[2]),
                "trade_id": str(item[0]),
                "side": None if is_buyer_maker is None else ("sell" if is_buyer_maker else "buy"),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": str(item[0]),
                "raw_event_time": str(item[5]),
                "vendor_first_trade_id": item[3] if len(item) > 3 else None,
                "vendor_last_trade_id": item[4] if len(item) > 4 else None,
            }
        )
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


def normalize_binance_funding(
    rows: Iterable[Sequence[Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    endpoint: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if len(item) < 3:
            continue
        ts = auto_ms(item[0])
        row = _common(
            venue="binance",
            dataset="futures_funding",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="funding",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "funding_rate": _float(item[2]),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": f"{symbol}:{item[0]}",
                "raw_event_time": str(item[0]),
                "vendor_funding_interval_hours": item[1] if len(item) > 1 else None,
            }
        )
        _apply_settlement(
            row, ts, interval_hours=_interval_hours(item[1] if len(item) > 1 else None)
        )
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


def normalize_binance_oi(
    rows: Iterable[Dict[str, Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    endpoint: str,
    interval_ms: Optional[int] = None,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("timestamp"), "ms")
        row = _common(
            venue="binance",
            dataset="futures_open_interest",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="open_interest",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "open_interest": _float(item.get("sumOpenInterest")),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": f"{symbol}:{item.get('timestamp')}",
                "raw_event_time": str(item.get("timestamp") or ""),
                "vendor_open_interest_value": item.get("sumOpenInterestValue"),
            }
        )
        _apply_interval_publication(row, ts, interval_ms)
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


def normalize_bybit_trades(
    rows: Iterable[Dict[str, Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    endpoint: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("time"), "ms")
        row = _common(
            venue="bybit",
            dataset="perp_trades",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="trade",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "price": _float(item.get("price")),
                "size": _float(item.get("size")),
                "side": str(item.get("side") or "").lower() or None,
                "trade_id": str(item.get("execId") or ""),
                "sequence_id": str(item.get("seq") or ""),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": str(item.get("execId") or ""),
                "raw_event_time": str(item.get("time") or ""),
                "vendor_tick_direction": item.get("tickDirection"),
                "vendor_block_trade": item.get("isBlockTrade"),
            }
        )
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


def normalize_bybit_funding(
    rows: Iterable[Dict[str, Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    endpoint: str,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("fundingRateTimestamp"), "ms")
        row = _common(
            venue="bybit",
            dataset="funding",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="funding",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "funding_rate": _float(item.get("fundingRate")),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": f"{symbol}:{item.get('fundingRateTimestamp')}",
                "raw_event_time": str(item.get("fundingRateTimestamp") or ""),
            }
        )
        _apply_settlement(row, ts)
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


def normalize_bybit_oi(
    rows: Iterable[Dict[str, Any]],
    *,
    symbol: str,
    target_symbol: str,
    receive_ts: int,
    endpoint: str,
    interval_ms: Optional[int] = None,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        ts = _ms_from(item.get("timestamp"), "ms")
        row = _common(
            venue="bybit",
            dataset="open_interest",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="open_interest",
            event_ts=ts,
            receive_ts=receive_ts,
            published_ts=ts,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "open_interest": _float(item.get("openInterest")),
                "underlying": "BTC" if "BTC" in symbol else ("ETH" if "ETH" in symbol else ""),
                "source_endpoint": endpoint,
                "source_row_id": f"{symbol}:{item.get('timestamp')}",
                "raw_event_time": str(item.get("timestamp") or ""),
                "vendor_single_open_interest": item.get("singleOpenInterest"),
            }
        )
        _apply_interval_publication(row, ts, interval_ms)
        _proxy(row, target_symbol=target_symbol)
        out.append(coerce_row(row))
    return out


# ---------------------------------------------------------------- liquidations


def _first_float(*values: Any) -> Optional[float]:
    for value in values:
        out = _float(value)
        if out is not None:
            return out
    return None


def _ms_or(value: Any, default: int) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return int(default)


def _underlying_of(symbol: str) -> Optional[str]:
    if symbol.startswith("BTC"):
        return "BTC"
    if symbol.startswith("ETH"):
        return "ETH"
    return None


def _liquidation_proxy(row: Dict[str, Any], *, target_symbol: str, reason: str) -> Dict[str, Any]:
    row["proxy_only"] = True
    row["live_signal_allowed"] = False
    row["source_venue"] = row["source_venue"].lower()
    row["target_venue"] = "delta"
    row["target_instrument"] = target_symbol
    row["mapping_reason"] = reason
    row["mapping_quality"] = "proxy"
    row["time_alignment_method"] = (
        "venue liquidation event time kept; PIT availability uses the aligned receive timestamp"
    )
    row["unit_conversion_method"] = "venue price x venue size; no contract multiplier applied"
    return row


def normalize_binance_liquidations(
    payload: Any,
    *,
    target_symbol: str,
    receive_ts: int,
    endpoint: str = "GET /fapi/v1/allForceOrders",
) -> List[Dict[str, Any]]:
    """Canonical rows from a Binance forceOrder REST list or WS envelope.

    Binance ``S`` is the side of the liquidation order, which is already the
    aggressor side, so it is kept unchanged.
    """
    if isinstance(payload, dict) and "o" in payload:
        items = [payload]
    elif isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("result"), list):
        items = payload["result"]
    elif isinstance(payload, dict):
        items = [payload]
    else:
        items = []
    rows: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        order = item.get("o") if isinstance(item.get("o"), dict) else item
        symbol = str(order.get("s") or order.get("symbol") or "")
        if not symbol:
            continue
        event_ms = _ms_or(order.get("T") or order.get("time") or item.get("E"), receive_ts)
        published_ms = _ms_or(
            item.get("E") or order.get("updateTime") or order.get("time"), event_ms
        )
        price = _first_float(order.get("ap"), order.get("avgPrice"), order.get("p"), order.get("price"))
        size = _first_float(
            order.get("z"), order.get("executedQty"), order.get("q"), order.get("origQty")
        )
        raw_side = str(order.get("S") or order.get("side") or "")
        side = raw_side.lower() if raw_side.lower() in ("buy", "sell") else None
        row_id = (
            f"{symbol}:{order.get('orderId')}"
            if order.get("orderId") is not None
            else f"{symbol}:{event_ms}:{size}:{price}"
        )
        row = _common(
            venue="binance",
            dataset="liquidations",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="liquidation",
            event_ts=event_ms,
            receive_ts=receive_ts,
            published_ts=published_ms,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "price": price,
                "size": size,
                "side": side,
                "notional_usd": price * size if price is not None and size is not None else None,
                "underlying": _underlying_of(symbol),
                "source_endpoint": endpoint,
                "source_row_id": row_id,
                "raw_event_time": str(order.get("T") or order.get("time") or ""),
                "vendor_side": raw_side or None,
                "vendor_position_side": order.get("positionSide"),
            }
        )
        _liquidation_proxy(
            row,
            target_symbol=target_symbol,
            reason=f"Binance forceOrder {symbol} is a liquidation print, not Delta execution truth",
        )
        rows.append(coerce_row(row))
    return rows


def normalize_bybit_liquidations(
    payload: Any,
    *,
    target_symbol: str,
    receive_ts: int,
    endpoint: str = "WS allLiquidation",
) -> List[Dict[str, Any]]:
    """Canonical rows from a Bybit v5 ``allLiquidation`` message or data list.

    Bybit documents ``S`` as the side of the taker in the liquidation, where a
    ``Buy`` value means the sell-side taker, so the canonical aggressor side is
    flipped.
    """
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        items = payload["data"]
    elif isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        items = [payload["data"]]
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    topic = payload.get("topic") if isinstance(payload, dict) else None
    envelope_ts = payload.get("ts") if isinstance(payload, dict) else None
    rows: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("s") or item.get("symbol") or "")
        if not symbol:
            continue
        event_ms = _ms_or(item.get("T") or envelope_ts, receive_ts)
        price = _float(item.get("p") if "p" in item else item.get("price"))
        size = _float(item.get("v") if "v" in item else item.get("size"))
        raw_side = str(item.get("S") or item.get("side") or "").lower() or None
        side = {"buy": "sell", "sell": "buy"}.get(raw_side or "")
        row = _common(
            venue="bybit",
            dataset="liquidations",
            symbol=symbol,
            instrument_type="perpetual",
            event_type="liquidation",
            event_ts=event_ms,
            receive_ts=receive_ts,
            published_ts=event_ms,
            precision="ms",
        )
        row.update(
            {
                "instrument_id": symbol,
                "price": price,
                "size": size,
                "side": side or None,
                "notional_usd": price * size if price is not None and size is not None else None,
                "underlying": _underlying_of(symbol),
                "source_endpoint": endpoint,
                "source_row_id": (
                    f"{symbol}:{item.get('T')}:{item.get('v')}:{item.get('p')}"
                    if item.get("T") is not None
                    else f"{symbol}:{event_ms}:{size}:{price}"
                ),
                "raw_event_time": str(item.get("T") or ""),
                "vendor_side": raw_side,
                "vendor_topic": topic,
            }
        )
        _liquidation_proxy(
            row,
            target_symbol=target_symbol,
            reason=(
                f"Bybit allLiquidation {symbol} is a liquidation print with flipped "
                "taker-side semantics, not Delta execution truth"
            ),
        )
        rows.append(coerce_row(row))
    return rows


def parse_simple_csv(text: str, *, expected_columns: Sequence[str] = ()) -> List[List[str]]:
    """Minimal CSV reader for venue archive files (no quoting edge cases used)."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        return []
    header = [h.strip() for h in lines[0].split(",")]
    if expected_columns:
        missing = [c for c in expected_columns if c not in header]
        if missing:
            raise ValueError(f"archive header missing columns: {missing}")
    return [[v.strip() for v in ln.split(",")] for ln in lines[1:]]


def iso_day(ms: int) -> str:
    return _dt.datetime.fromtimestamp(ms / 1000.0, tz=_dt.timezone.utc).strftime("%Y-%m-%d")
