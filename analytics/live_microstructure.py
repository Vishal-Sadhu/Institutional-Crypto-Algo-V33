"""Causal live microstructure features; unavailable data is never fabricated."""
from __future__ import annotations
import math, time
from collections import deque
from dataclasses import dataclass
from typing import Dict, Iterable, Optional, Tuple
from adapters.deribit_adapter import DataStatus, OptionsChainSnapshot, OrderBookSnapshot

def _score(x: float, scale: float) -> float:
    return max(0.0, min(100.0, 50.0 + 50.0 * math.tanh(x / max(scale, 1e-12))))

@dataclass(frozen=True)
class LiveFeature:
    score: float = 50.0
    available: bool = False
    status: str = "UNAVAILABLE"

class LiveMicrostructureFeatures:
    def __init__(self) -> None:
        self._last_book: Optional[Tuple[float, float, float, float]] = None
        self._last_chain_volume: Dict[str, float] = {}
        self._mid = deque(maxlen=600)

    def _order_flow(self, book: Optional[OrderBookSnapshot], status: DataStatus) -> LiveFeature:
        if status != DataStatus.VALID or book is None or not book.bids or not book.asks:
            self._last_book = None
            return LiveFeature(status=f"ORDERBOOK_{status.name}")
        bid, ask = book.bids[0], book.asks[0]
        cur = (bid.price, bid.size, ask.price, ask.size)
        prev, self._last_book = self._last_book, cur
        if prev is None:
            return LiveFeature(status="ORDER_FLOW_WARMUP")
        pb, qb, pa, qa = prev
        ofi = ((bid.size if bid.price >= pb else 0.0) - (qb if bid.price <= pb else 0.0)
               + (qa if ask.price >= pa else 0.0) - (ask.size if ask.price <= pa else 0.0))
        depth = max(bid.size + ask.size + qb + qa, 1e-12)
        return LiveFeature(_score(ofi / depth, 0.12), True, "REAL_OFI_L1")

    def _structure(self, book: Optional[OrderBookSnapshot], status: DataStatus) -> LiveFeature:
        if status != DataStatus.VALID or book is None or book.mid <= 0:
            return LiveFeature(status=f"STRUCTURE_{status.name}")
        now = time.time() * 1000.0
        self._mid.append((now, book.mid))
        while len(self._mid) > 2 and self._mid[0][0] < now - 60_000.0:
            self._mid.popleft()
        prices = [p for _, p in self._mid]
        if len(prices) < 10:
            return LiveFeature(status="STRUCTURE_WARMUP")
        ret = [math.log(prices[i] / prices[i-1]) for i in range(1, len(prices))]
        rv = math.sqrt(sum(x*x for x in ret) / len(ret))
        return LiveFeature(_score(math.log(prices[-1] / prices[0]), max(rv * math.sqrt(len(ret)), 1e-8)), True, "REAL_PRICE_IMPACT")

    @staticmethod
    def _footprint(trades: Iterable[object]) -> LiveFeature:
        signed = gross = 0.0; count = 0
        for t in trades:
            n = float(getattr(t, "notional", 0.0) or 0.0)
            if n <= 0: continue
            count += 1; gross += n
            signed += n if str(getattr(t, "side", "")).lower() == "buy" else -n
        return (LiveFeature(_score(signed/gross, .35), True, "REAL_TRADE_FOOTPRINT")
                if count >= 3 and gross > 0 else LiveFeature(status="FOOTPRINT_INSUFFICIENT_TRADES"))

    @staticmethod
    def _liquidations(records: Iterable[object]) -> LiveFeature:
        long_liq = short_liq = 0.0; count = 0
        for r in records:
            n = float(getattr(r, "notional", 0.0) or 0.0)
            if n <= 0: continue
            count += 1
            if str(getattr(r, "side", "")).lower() == "long": long_liq += n
            else: short_liq += n
        total = long_liq + short_liq
        return (LiveFeature(_score((short_liq-long_liq)/total, .40), True, "REAL_LIQUIDATIONS")
                if count and total > 0 else LiveFeature(status="LIQUIDATION_NO_EVENTS"))

    def _options(self, chain: Optional[OptionsChainSnapshot], status: DataStatus) -> LiveFeature:
        if status != DataStatus.VALID or chain is None or not chain.strikes:
            self._last_chain_volume.clear(); return LiveFeature(status=f"OPTIONS_{status.name}")
        calls = puts = 0.0; seen = 0; nxt = {}
        for name, s in chain.strikes.items():
            volume = max(0.0, float(s.volume_usd or s.volume or 0.0)); nxt[name] = volume
            old = self._last_chain_volume.get(name)
            if old is None: continue
            change = max(0.0, volume-old)
            if change <= 0: continue
            seen += 1; value = change * abs(float(s.delta or 0.0))
            if s.opt_type == "call": calls += value
            else: puts += value
        self._last_chain_volume = nxt; total = calls + puts
        return (LiveFeature(_score((calls-puts)/total, .35), True, "REAL_OPTIONS_VOLUME_DELTA")
                if seen and total > 0 else LiveFeature(status="OPTIONS_FLOW_WARMUP_OR_NO_CHANGE"))

    def compute(self, delta: object, deribit: object, asset: str, delta_perp: str, currency: str):
        book, bst = delta.get_orderbook(delta_perp)
        chain, cst = deribit.get_options_chain(currency)
        trades = delta.get_trades(delta_perp, max_age_ms=10_000.0)
        liq = delta.get_recent_liquidations(delta_perp, 60_000.0)
        liq += deribit.get_recent_liquidations(f"{asset}-PERPETUAL", 60_000.0)
        return {"order_flow": self._order_flow(book, bst), "market_structure": self._structure(book, bst),
                "footprint": self._footprint(trades), "liquidation": self._liquidations(liq),
                "options_flow": self._options(chain, cst)}
