"""Independent Phase 4 cross-checks.

Each function replays the same captured slice through a third-party engine or
compiler and reports its own view of the outcome. None of these functions feed
back into production scoring, risk, or execution semantics.
"""
from __future__ import annotations

import math
import time
from typing import Any, Dict, List, Mapping, Sequence

import numpy as np

QUEUE_MODEL = "RISK_ADVERSE"
LATENCY_NS = 1_000_000
TICK_SIZE = 0.001
LOT_SIZE = 0.0001

# Mirrors hftbacktest.types; kept local so feed construction needs no import.
_DEPTH_EVENT = 1
_TRADE_EVENT = 2
_BUY_EVENT = 1 << 29
_SELL_EVENT = 1 << 28


def _to_ns(value: int) -> int:
    stamp = int(value)
    if stamp >= 10**17:  # already nanoseconds
        return stamp
    if stamp >= 10**14:  # microseconds
        return stamp * 1_000
    return stamp * 1_000_000  # milliseconds


def build_hftbacktest_events(
    book_rows: Sequence[Mapping[str, Any]],
    trade_rows: Sequence[Mapping[str, Any]],
) -> List[tuple]:
    """Expand BBO snapshots into level replacement events, then interleave trades.

    The captured book is top-of-book only, so each snapshot is replayed as a
    delete-then-add pair whenever a price moves. hftbacktest treats a
    DEPTH_EVENT with qty 0 as level removal; DEPTH_CLEAR_EVENT is not used
    because it stalls elapse() on sparse BBO feeds in hftbacktest 2.4.4.
    Timestamps are nanoseconds, rebased to zero, which is the unit elapse()
    advances in.
    """
    events: List[tuple] = []
    prev_bid: float | None = None
    prev_ask: float | None = None
    for row in book_rows:
        exch_ns = _to_ns(row["event_timestamp"])
        local_ns = _to_ns(row.get("receive_timestamp", row["event_timestamp"]))
        bid_px = float(row["best_bid"])
        ask_px = float(row["best_ask"])
        if prev_bid is not None and bid_px != prev_bid:
            events.append((_DEPTH_EVENT | _BUY_EVENT, exch_ns, local_ns, prev_bid, 0.0, 0, 0, 0.0))
        events.append(
            (
                _DEPTH_EVENT | _BUY_EVENT,
                exch_ns,
                local_ns,
                bid_px,
                float(row["bid_size"]),
                0,
                0,
                0.0,
            )
        )
        if prev_ask is not None and ask_px != prev_ask:
            events.append((_DEPTH_EVENT | _SELL_EVENT, exch_ns, local_ns, prev_ask, 0.0, 0, 0, 0.0))
        events.append(
            (
                _DEPTH_EVENT | _SELL_EVENT,
                exch_ns,
                local_ns,
                ask_px,
                float(row["ask_size"]),
                0,
                0,
                0.0,
            )
        )
        prev_bid, prev_ask = bid_px, ask_px
    for row in trade_rows:
        exch_ns = _to_ns(row["event_timestamp"])
        local_ns = _to_ns(row.get("receive_timestamp", row["event_timestamp"]))
        side = _BUY_EVENT if str(row.get("aggressor", "BUY")).upper() == "BUY" else _SELL_EVENT
        events.append(
            (
                _TRADE_EVENT | side,
                exch_ns,
                local_ns,
                float(row["price"]),
                float(row["size"]),
                0,
                0,
                0.0,
            )
        )
    events.sort(key=lambda e: (e[1], e[2]))
    if events:
        base = min(min(e[1], e[2]) for e in events)
        events = [
            (e[0], e[1] - base, e[2] - base, e[3], e[4], e[5], e[6], e[7]) for e in events
        ]
    return events


def _feed_origin_ns(
    book_rows: Sequence[Mapping[str, Any]],
    trade_rows: Sequence[Mapping[str, Any]],
) -> int:
    stamps = [
        stamp
        for row in list(book_rows) + list(trade_rows)
        for stamp in (
            _to_ns(row["event_timestamp"]),
            _to_ns(row.get("receive_timestamp", row["event_timestamp"])),
        )
    ]
    return min(stamps) if stamps else 0


def run_hftbacktest_slice(
    book_rows: Sequence[Mapping[str, Any]],
    trade_rows: Sequence[Mapping[str, Any]],
    *,
    order_qty: float = 1.0,
    submit_index: int = 5,
) -> Dict[str, Any]:
    import hftbacktest as hbt
    from hftbacktest import BacktestAsset, GTC, LIMIT, HashMapMarketDepthBacktest
    from hftbacktest.data.validation import correct_event_order

    events = build_hftbacktest_events(book_rows, trade_rows)
    if not events or not book_rows:
        return {"status": "NO_FEED", "exec_qty": 0.0, "n_feed_rows": 0}

    arr = np.array(events, dtype=hbt.event_dtype)
    arr = correct_event_order(
        arr,
        np.argsort(arr["exch_ts"], kind="stable"),
        np.argsort(arr["local_ts"], kind="stable"),
    )
    asset = (
        BacktestAsset()
        .data([arr])
        .constant_order_latency(LATENCY_NS, LATENCY_NS)
        .risk_adverse_queue_model()
        .tick_size(TICK_SIZE)
        .lot_size(LOT_SIZE)
        .linear_asset(1.0)
        .last_trades_capacity(64)
    )
    backtest = HashMapMarketDepthBacktest([asset])

    idx = min(max(int(submit_index), 0), len(book_rows) - 1)
    origin_ns = _feed_origin_ns(book_rows, trade_rows)
    submit_ns = max(
        0,
        _to_ns(book_rows[idx].get("receive_timestamp", book_rows[idx]["event_timestamp"])) - origin_ns,
    )
    if submit_ns > 0:
        backtest.elapse(submit_ns)

    # Aggressive order: priced one handle through the ask so the fill tests the
    # latency assumption. Passive order: resting at the bid so its queue status
    # is visible under the risk-adverse model.
    aggressive_px = float(book_rows[idx]["best_ask"]) + 1.0
    passive_px = float(book_rows[idx]["best_bid"])
    submit_rc = backtest.submit_buy_order(0, 1, aggressive_px, float(order_qty), GTC, LIMIT, False)
    passive_rc = backtest.submit_buy_order(0, 2, passive_px, float(order_qty), GTC, LIMIT, False)

    names = {
        int(hbt.NEW): "NEW",
        int(hbt.EXPIRED): "EXPIRED",
        int(hbt.FILLED): "FILLED",
        int(hbt.CANCELED): "CANCELED",
    }
    terminal = {int(hbt.FILLED), int(hbt.CANCELED), int(hbt.EXPIRED)}
    status_code = {1: -1, 2: -1}
    exec_qty = {1: 0.0, 2: 0.0}
    last_ns = int(arr["local_ts"].max())
    step_ns = max(1, min(1_000_000_000, max(last_ns // 50, 1)))
    steps = 0
    for _ in range(200):
        now = int(backtest.current_timestamp)
        if now >= last_ns:
            break
        backtest.elapse(min(step_ns, last_ns - now))
        steps += 1
        for oid in (1, 2):
            order = backtest.orders(0).get(oid)
            if order is not None:
                status_code[oid] = int(order.status)
                exec_qty[oid] = float(order.exec_qty)
        if status_code[1] in terminal and status_code[2] in terminal:
            break

    depth = backtest.depth(0)
    last_bid = float(depth.best_bid)
    last_ask = float(depth.best_ask)
    if math.isnan(last_bid) or math.isnan(last_ask):
        last_bid = float(book_rows[-1]["best_bid"])
        last_ask = float(book_rows[-1]["best_ask"])

    return {
        "status": names.get(status_code[1], "MISSING"),
        "exec_qty": exec_qty[1],
        "aggressive_limit_px": aggressive_px,
        "passive_status": names.get(status_code[2], "MISSING"),
        "passive_exec_qty": exec_qty[2],
        "passive_limit_px": passive_px,
        "submit_rc": int(submit_rc),
        "passive_submit_rc": int(passive_rc),
        "n_feed_rows": int(arr.shape[0]),
        "n_elapse_steps": steps,
        "final_best_bid": last_bid,
        "final_best_ask": last_ask,
        "assumptions": {
            "queue_model": QUEUE_MODEL,
            "latency_ns": LATENCY_NS,
            "tick_size": TICK_SIZE,
            "lot_size": LOT_SIZE,
            "depth_source": "BBO_LEVEL_REPLACE",
            "feed_rows": int(arr.shape[0]),
            "elapse_step_ns": int(step_ns),
        },
    }


def _num(value: Any) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (list, tuple)):
        return float(sum(_num(item) for item in value))
    if hasattr(value, "as_double"):
        return float(value.as_double())
    if isinstance(value, str):
        return float(value.split(" ")[0])
    return float(value)


def run_nautilus_slice(
    book_rows: Sequence[Mapping[str, Any]],
    *,
    buy_index: int = 2,
    sell_index: int = 10,
    qty: float = 1.0,
) -> Dict[str, Any]:
    from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
    from nautilus_trader.config import LoggingConfig
    from nautilus_trader.model.data import QuoteTick
    from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
    from nautilus_trader.model.identifiers import Venue
    from nautilus_trader.model.objects import Money, Price, Quantity
    from nautilus_trader.test_kit.providers import TestInstrumentProvider
    from nautilus_trader.trading.strategy import Strategy

    instrument = TestInstrumentProvider.btcusdt_perp_binance()
    instrument_id = instrument.id
    quantity = f"{float(qty):.3f}"

    quotes = [
        QuoteTick(
            instrument_id,
            Price.from_str(f"{float(r['best_bid']):.1f}"),
            Price.from_str(f"{float(r['best_ask']):.1f}"),
            Quantity.from_str(f"{float(r['bid_size']):.3f}"),
            Quantity.from_str(f"{float(r['ask_size']):.3f}"),
            _to_ns(r["event_timestamp"]),
            _to_ns(r["event_timestamp"]),
        )
        for r in book_rows
    ]
    buy_at = int(buy_index) + 1
    sell_at = int(sell_index) + 1

    class RoundTrip(Strategy):
        def __init__(self) -> None:
            super().__init__()
            self.qn = 0

        def on_start(self) -> None:
            self.subscribe_quote_ticks(instrument_id)

        def on_quote_tick(self, quote: QuoteTick) -> None:
            self.qn += 1
            if self.qn == buy_at:
                self.submit_order(
                    self.order_factory.market(
                        instrument_id=instrument_id,
                        order_side=OrderSide.BUY,
                        quantity=Quantity.from_str(quantity),
                    )
                )
            elif self.qn == sell_at:
                self.submit_order(
                    self.order_factory.market(
                        instrument_id=instrument_id,
                        order_side=OrderSide.SELL,
                        quantity=Quantity.from_str(quantity),
                    )
                )

    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR")))
    engine.add_venue(
        venue=Venue("BINANCE"),
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        base_currency=None,
        starting_balances=[Money.from_str("1000000 USDT")],
    )
    engine.add_instrument(instrument)
    engine.add_data(quotes)
    engine.add_strategy(RoundTrip())
    engine.run()

    fills = engine.trader.generate_order_fills_report()
    account = engine.trader.generate_account_report(Venue("BINANCE"))
    positions = engine.trader.generate_positions_report()

    fees = sum(_num(v) for v in fills["commissions"]) if len(fills) else 0.0
    realized = (
        sum(_num(v) for v in positions["realized_pnl"]) if len(positions) else 0.0
    )
    buy_px = 0.0
    sell_px = 0.0
    if len(fills):
        sides = [str(s).upper() for s in fills["side"]]
        px = [_num(v) for v in fills["avg_px"]]
        for side, price in zip(sides, px):
            if "BUY" in side:
                buy_px = price
            elif "SELL" in side:
                sell_px = price

    expected = (sell_px - buy_px) * float(qty) - fees
    residual = realized - expected
    account_total = _num(account["total"].iloc[-1]) if len(account) else 0.0

    result = {
        "instrument_id": str(instrument_id),
        "n_quotes": len(quotes),
        "n_fills": int(len(fills)),
        "buy_px": buy_px,
        "sell_px": sell_px,
        "fees": fees,
        "realized_pnl": realized,
        "expected_pnl": expected,
        "round_trip_identity_residual": residual,
        "account_total": account_total,
        "maker_fee": _num(instrument.maker_fee),
        "taker_fee": _num(instrument.taker_fee),
    }
    engine.dispose()
    return result


def _py_ofi(
    bid_px: np.ndarray,
    bid_sz: np.ndarray,
    ask_px: np.ndarray,
    ask_sz: np.ndarray,
) -> np.ndarray:
    out = np.zeros(len(bid_px), dtype=np.float64)
    prev_bid_px = 0.0
    prev_bid_sz = 0.0
    prev_ask_px = 0.0
    prev_ask_sz = 0.0
    acc = 0.0
    for i in range(len(bid_px)):
        b = 0.0
        a = 0.0
        if bid_px[i] > prev_bid_px:
            b = bid_sz[i]
        elif bid_px[i] == prev_bid_px:
            b = bid_sz[i] - prev_bid_sz
        if ask_px[i] < prev_ask_px:
            a = ask_sz[i]
        elif ask_px[i] == prev_ask_px:
            a = ask_sz[i] - prev_ask_sz
        acc += b - a
        out[i] = acc
        prev_bid_px = bid_px[i]
        prev_bid_sz = bid_sz[i]
        prev_ask_px = ask_px[i]
        prev_ask_sz = ask_sz[i]
    return out


def numba_ofi_parity(book_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    from numba import njit

    bid_px = np.array([float(r["best_bid"]) for r in book_rows], dtype=np.float64)
    bid_sz = np.array([float(r["bid_size"]) for r in book_rows], dtype=np.float64)
    ask_px = np.array([float(r["best_ask"]) for r in book_rows], dtype=np.float64)
    ask_sz = np.array([float(r["ask_size"]) for r in book_rows], dtype=np.float64)

    @njit(cache=False, fastmath=False)
    def njit_ofi(bid_px, bid_sz, ask_px, ask_sz):  # pragma: no cover - compiled
        out = np.zeros(len(bid_px), dtype=np.float64)
        prev_bid_px = 0.0
        prev_bid_sz = 0.0
        prev_ask_px = 0.0
        prev_ask_sz = 0.0
        acc = 0.0
        for i in range(len(bid_px)):
            b = 0.0
            a = 0.0
            if bid_px[i] > prev_bid_px:
                b = bid_sz[i]
            elif bid_px[i] == prev_bid_px:
                b = bid_sz[i] - prev_bid_sz
            if ask_px[i] < prev_ask_px:
                a = ask_sz[i]
            elif ask_px[i] == prev_ask_px:
                a = ask_sz[i] - prev_ask_sz
            acc += b - a
            out[i] = acc
            prev_bid_px = bid_px[i]
            prev_bid_sz = bid_sz[i]
            prev_ask_px = ask_px[i]
            prev_ask_sz = ask_sz[i]
        return out

    start = time.perf_counter()
    pure = _py_ofi(bid_px, bid_sz, ask_px, ask_sz)
    pure_s = time.perf_counter() - start

    njit_ofi(bid_px, bid_sz, ask_px, ask_sz)
    start = time.perf_counter()
    compiled = njit_ofi(bid_px, bid_sz, ask_px, ask_sz)
    jit_s = time.perf_counter() - start

    identical = bool(np.array_equal(pure, compiled))
    max_abs_diff = float(np.max(np.abs(pure - compiled))) if len(pure) else 0.0
    speedup = (pure_s / jit_s) if jit_s > 0 else 0.0
    return {
        "bit_identical": identical,
        "max_abs_diff": max_abs_diff,
        "n_rows": int(len(pure)),
        "parity_checked": True,
        "pure_ms": pure_s * 1e3,
        "njit_ms": jit_s * 1e3,
        "speedup": speedup,
        "applied": bool(identical and speedup > 1.0),
    }
