"""
V3.3 tape velocity — diagnostic only.

Rolling 1s / 5s signed notional, aggressor ratio, trade count, large prints.
Uses existing Delta/Deribit perp TradeRecord objects. Fail-closed on stale tape.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Deque, Dict, Optional, Tuple

from diagnostics.types import (
    BTC_TAPE_SYMBOLS,
    DEFAULT_LARGE_PRINT_USD,
    TAPE_1S_STALE_MS,
    TAPE_5S_STALE_MS,
    SourceStatus,
    fail_closed,
    now_ms,
    snapshot_base,
)


@dataclass
class _Print:
    ts_ms: float
    signed: float
    notional: float
    side: str
    venue: str


class TapeVelocity:
    def __init__(
        self,
        *,
        large_print_usd: float = DEFAULT_LARGE_PRINT_USD,
        clock: Optional[Callable[[], float]] = None,
        symbols: Optional[set] = None,
    ) -> None:
        self.large_print_usd = float(large_print_usd)
        self._clock = clock
        self._symbols = {s.upper() for s in (symbols or BTC_TAPE_SYMBOLS)}
        self._prints: Deque[_Print] = deque()
        self.last_trade_ms = 0.0
        self.last_delta_ms = 0.0
        self.last_deribit_ms = 0.0
        self._last_fp: Optional[Tuple[str, float, float, str]] = None

    def _now(self) -> float:
        return now_ms(self._clock)

    @staticmethod
    def _canon_symbol(symbol: str) -> Optional[str]:
        s = str(symbol or "").upper()
        if s in ("BTCUSD", "BTCUSDT"):
            return "BTCUSDT"
        if s == "BTC-PERPETUAL":
            return "BTC-PERPETUAL"
        return None

    def ingest(self, trade: Any, venue: str) -> bool:
        symbol = self._canon_symbol(getattr(trade, "symbol", "") or "")
        if symbol is None:
            return False
        allowed = {self._canon_symbol(s) or s.upper() for s in self._symbols}
        if symbol not in allowed:
            return False
        ts = float(getattr(trade, "ts_ms", 0.0) or 0.0) or self._now()
        side = str(getattr(trade, "side", "buy") or "buy").lower()
        notional = float(getattr(trade, "notional", 0.0) or 0.0)
        if notional <= 0:
            price = float(getattr(trade, "price", 0.0) or 0.0)
            amount = float(getattr(trade, "amount", 0.0) or 0.0)
            notional = price * amount
        if notional <= 0:
            return False
        # Delta aliases BTCUSD onto BTCUSDT; one print must not count twice.
        fp = (venue, round(ts, 0), round(notional, 2), side)
        if fp == self._last_fp:
            return False
        self._last_fp = fp
        signed = notional if side == "buy" else -notional
        rec = _Print(ts_ms=ts, signed=signed, notional=notional, side=side, venue=venue)
        self._prints.append(rec)
        self.last_trade_ms = ts
        if venue == "delta":
            self.last_delta_ms = ts
        elif venue == "deribit":
            self.last_deribit_ms = ts
        self._expire(ts)
        return True

    def _expire(self, ts_ms: float) -> None:
        cutoff = ts_ms - 5_500.0
        while self._prints and self._prints[0].ts_ms < cutoff:
            self._prints.popleft()

    def _window(self, ts_ms: float, window_ms: float) -> Tuple[float, float, float, int, int]:
        lo = ts_ms - window_ms
        signed = buy = sell = 0.0
        n = large = 0
        for p in self._prints:
            if p.ts_ms < lo or p.ts_ms > ts_ms:
                continue
            signed += p.signed
            n += 1
            if p.notional >= self.large_print_usd:
                large += 1
            if p.signed >= 0:
                buy += p.notional
            else:
                sell += p.notional
        return signed, buy, sell, n, large

    def _status(self, last_ms: float, ts_ms: float, ttl_ms: float) -> SourceStatus:
        if last_ms <= 0:
            return SourceStatus.MISSING
        if ts_ms - last_ms > ttl_ms:
            return SourceStatus.STALE
        return SourceStatus.REAL

    def snapshot(self, ts_ms: Optional[float] = None) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else self._now())
        self._expire(ts)
        st_1s = self._status(self.last_trade_ms, ts, TAPE_1S_STALE_MS)
        st_5s = self._status(self.last_trade_ms, ts, TAPE_5S_STALE_MS)
        s1, b1, e1, n1, l1 = self._window(ts, 1_000.0)
        s5, b5, e5, n5, l5 = self._window(ts, 5_000.0)
        tot1 = b1 + e1
        tot5 = b5 + e5
        row = snapshot_base(ts)
        row.update({
            "module": "tape_velocity",
            "status_1s": st_1s.value,
            "status_5s": st_5s.value,
            "status_delta": self._status(self.last_delta_ms, ts, TAPE_1S_STALE_MS).value,
            "status_deribit": self._status(self.last_deribit_ms, ts, TAPE_1S_STALE_MS).value,
            "last_trade_age_ms": "" if self.last_trade_ms <= 0 else round(ts - self.last_trade_ms, 1),
            "signed_notional_1s": fail_closed(st_1s, round(s1, 2)),
            "signed_notional_5s": fail_closed(st_5s, round(s5, 2)),
            "aggressor_buy_ratio_1s": fail_closed(st_1s, round(b1 / tot1, 4) if tot1 > 0 else 0.0),
            "aggressor_buy_ratio_5s": fail_closed(st_5s, round(b5 / tot5, 4) if tot5 > 0 else 0.0),
            "aggressor_sell_ratio_1s": fail_closed(st_1s, round(e1 / tot1, 4) if tot1 > 0 else 0.0),
            "aggressor_sell_ratio_5s": fail_closed(st_5s, round(e5 / tot5, 4) if tot5 > 0 else 0.0),
            "trade_count_1s": fail_closed(st_1s, n1, 0),
            "trade_count_5s": fail_closed(st_5s, n5, 0),
            "large_print_count_1s": fail_closed(st_1s, l1, 0),
            "large_print_count_5s": fail_closed(st_5s, l5, 0),
            "large_print_usd": self.large_print_usd,
            "fail_closed": st_1s is not SourceStatus.REAL or st_5s is not SourceStatus.REAL,
        })
        return row
