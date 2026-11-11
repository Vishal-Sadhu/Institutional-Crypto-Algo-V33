"""
V3.3 BTCUSD L2 depth — diagnostic only.

Bid/ask notional inside 0.3% / 0.5% / 1%, imbalance, depletion vs 30s EWMA.
Fed by an isolated Delta ob_l2 socket. Fail-closed on stale book.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from diagnostics.types import (
    EWMA_TAU_S,
    L2_STALE_MS,
    SourceStatus,
    fail_closed,
    now_ms,
    snapshot_base,
)

BANDS = (0.3, 0.5, 1.0)
BAND_TAGS = ((0.3, "0p3"), (0.5, "0p5"), (1.0, "1p0"))


def _levels(raw: Any) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    if not isinstance(raw, (list, tuple)):
        return out
    for lvl in raw:
        if isinstance(lvl, (list, tuple)) and len(lvl) >= 2:
            px, sz = float(lvl[0] or 0), float(lvl[1] or 0)
        elif isinstance(lvl, dict):
            px = float(lvl.get("price") or lvl.get("p") or 0)
            sz = float(lvl.get("size") or lvl.get("s") or lvl.get("quantity") or 0)
        else:
            continue
        if px > 0 and sz > 0:
            out.append((px, sz))
    return out


def band_notional(levels: Sequence[Tuple[float, float]], mid: float, pct: float, side: str) -> float:
    if mid <= 0:
        return 0.0
    if side == "bid":
        lo = mid * (1.0 - pct / 100.0)
        return sum(px * sz for px, sz in levels if px >= lo)
    hi = mid * (1.0 + pct / 100.0)
    return sum(px * sz for px, sz in levels if px <= hi)


class L2Depth:
    def __init__(self, *, clock: Optional[Callable[[], float]] = None, ewma_tau_s: float = EWMA_TAU_S) -> None:
        self._clock = clock
        self._tau_ms = float(ewma_tau_s) * 1000.0
        self.last_book_ms = 0.0
        self.mid = 0.0
        self.bids: List[Tuple[float, float]] = []
        self.asks: List[Tuple[float, float]] = []
        self._ewma: Dict[str, Optional[float]] = {}
        self._ewma_ts = 0.0
        for pct in BANDS:
            self._ewma[f"bid_{pct}"] = None
            self._ewma[f"ask_{pct}"] = None

    def _now(self) -> float:
        return now_ms(self._clock)

    def ingest_book(self, parsed: Dict[str, Any], ts_ms: Optional[float] = None) -> bool:
        symbol = str(parsed.get("symbol") or "").upper()
        if symbol and symbol not in ("BTCUSD", "BTCUSDT"):
            return False
        bids = _levels(parsed.get("bids") or parsed.get("b") or [])
        asks = _levels(parsed.get("asks") or parsed.get("a") or [])
        if not bids or not asks:
            return False
        ts = float(ts_ms if ts_ms is not None else self._now())
        self.bids = bids
        self.asks = asks
        self.mid = (bids[0][0] + asks[0][0]) / 2.0
        self.last_book_ms = ts
        self._update_ewma(ts)
        return True

    def _band_values(self) -> Dict[str, float]:
        out: Dict[str, float] = {}
        for pct in BANDS:
            out[f"bid_{pct}"] = band_notional(self.bids, self.mid, pct, "bid")
            out[f"ask_{pct}"] = band_notional(self.asks, self.mid, pct, "ask")
        return out

    def _update_ewma(self, ts_ms: float) -> None:
        vals = self._band_values()
        if self._ewma_ts <= 0:
            for k, v in vals.items():
                self._ewma[k] = v
            self._ewma_ts = ts_ms
            return
        dt = max(0.0, ts_ms - self._ewma_ts)
        alpha = 1.0 - pow(2.718281828, -dt / self._tau_ms) if self._tau_ms > 0 else 1.0
        alpha = min(1.0, max(0.0, alpha))
        for k, v in vals.items():
            prev = self._ewma.get(k)
            self._ewma[k] = v if prev is None else (1.0 - alpha) * prev + alpha * v
        self._ewma_ts = ts_ms

    def _status(self, ts_ms: float) -> SourceStatus:
        if self.last_book_ms <= 0:
            return SourceStatus.MISSING
        if ts_ms - self.last_book_ms > L2_STALE_MS:
            return SourceStatus.STALE
        return SourceStatus.REAL

    def snapshot(self, ts_ms: Optional[float] = None) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else self._now())
        st = self._status(ts)
        vals = self._band_values() if self.mid > 0 else {}
        row = snapshot_base(ts)
        row.update({
            "module": "l2_depth",
            "symbol": "BTCUSD",
            "status": st.value,
            "book_age_ms": "" if self.last_book_ms <= 0 else round(ts - self.last_book_ms, 1),
            "mid": fail_closed(st, round(self.mid, 4), 0.0),
            "fail_closed": st is not SourceStatus.REAL,
        })
        for pct, tag in BAND_TAGS:
            bid = float(vals.get(f"bid_{pct}", 0.0))
            ask = float(vals.get(f"ask_{pct}", 0.0))
            tot = bid + ask
            imb = (bid - ask) / tot if tot > 0 else 0.0
            e_bid = self._ewma.get(f"bid_{pct}")
            e_ask = self._ewma.get(f"ask_{pct}")
            dep_bid = ((e_bid - bid) / e_bid) if e_bid and e_bid > 0 else 0.0
            dep_ask = ((e_ask - ask) / e_ask) if e_ask and e_ask > 0 else 0.0
            row[f"bid_notional_{tag}pct"] = fail_closed(st, round(bid, 2))
            row[f"ask_notional_{tag}pct"] = fail_closed(st, round(ask, 2))
            row[f"imbalance_{tag}pct"] = fail_closed(st, round(imb, 4))
            row[f"bid_depletion_{tag}pct"] = fail_closed(st, round(dep_bid, 4))
            row[f"ask_depletion_{tag}pct"] = fail_closed(st, round(dep_ask, 4))
            row[f"bid_ewma_{tag}pct"] = fail_closed(st, round(e_bid or 0.0, 2))
            row[f"ask_ewma_{tag}pct"] = fail_closed(st, round(e_ask or 0.0, 2))
        return row
