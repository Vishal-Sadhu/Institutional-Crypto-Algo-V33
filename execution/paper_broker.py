"""
In-process paper broker.

PAPER mode never calls Delta/ccxt create_order. Fills are local records only.

Fill model (documented, not optimized):
  JOIN_BBO_MAKER
    * Post-only buy  fills at Delta bid  (maker fee).
    * Post-only sell fills at Delta ask  (maker fee).
    * Immediate fill only if a real BBO exists. No synthetic price.
  MARKET_PAY_SPREAD (stops / targets / emergency)
    * Buy  (cover short / buy-to-close) fills at ask + slippage_bps.
    * Sell (exit long) fills at bid − slippage_bps.
    * Taker fee.

This is a safety adapter with explicit fill assumptions, not a claim of
queue-position realism.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from adapters.delta_adapter import OrderRecord, OrderStatus
from adapters.deribit_adapter import _now_ms

logger = logging.getLogger(__name__)

FILL_MODEL = "JOIN_BBO_MAKER"
DEFAULT_MARKET_SLIPPAGE_BPS = 1.0


@dataclass
class PaperPosition:
    symbol: str
    side: str
    size: float = 0.0
    avg_entry: float = 0.0
    stop: float = 0.0
    target: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    fees: float = 0.0
    mae_usd: float = 0.0
    mfe_usd: float = 0.0
    risk_usd: float = 0.0
    opened_ms: float = field(default_factory=_now_ms)

    @property
    def is_open(self) -> bool:
        return self.size > 1e-12


@dataclass
class PaperClosedTrade:
    symbol: str
    side: str
    size: float
    entry: float
    exit: float
    pnl: float
    fee: float
    r_multiple: float
    mae_usd: float
    mfe_usd: float
    reason: str
    opened_ms: float
    closed_ms: float


class PaperBroker:
    """Local order ledger. No network. No exchange."""

    def __init__(
        self,
        maker_fee_pct: float = 0.02,
        taker_fee_pct: float = 0.05,
        market_slippage_bps: float = DEFAULT_MARKET_SLIPPAGE_BPS,
    ) -> None:
        self._orders: Dict[str, OrderRecord] = {}
        self._counter = 0
        self.maker_fee_pct = maker_fee_pct
        self.taker_fee_pct = taker_fee_pct
        self.market_slippage_bps = market_slippage_bps
        self.fill_model = FILL_MODEL
        self.positions: Dict[str, PaperPosition] = {}
        self.closed: List[PaperClosedTrade] = []
        self.equity_start: float = 0.0
        self.fees_total: float = 0.0

    def _next_id(self) -> str:
        self._counter += 1
        return f"paper_{int(_now_ms())}_{self._counter}"

    @staticmethod
    def _require_bbo(bid: Optional[float], ask: Optional[float]) -> Tuple[float, float]:
        b = float(bid or 0.0)
        a = float(ask or 0.0)
        if b <= 0.0 or a <= 0.0 or a < b:
            raise ValueError("PAPER_BBO_UNAVAILABLE")
        return b, a

    def _fee(self, notional: float, taker: bool) -> float:
        pct = self.taker_fee_pct if taker else self.maker_fee_pct
        return abs(notional) * (pct / 100.0)

    def _apply_slippage(self, price: float, side: str, taker: bool) -> float:
        if not taker or self.market_slippage_bps <= 0:
            return price
        slip = price * (self.market_slippage_bps / 10_000.0)
        if side.lower() in ("buy", "long"):
            return price + slip
        return max(0.0, price - slip)

    def simulate_entry_px(
        self,
        side: str,
        bid: Optional[float],
        ask: Optional[float],
        post_only: bool,
    ) -> float:
        b, a = self._require_bbo(bid, ask)
        if post_only:
            return b if side.lower() in ("buy", "long") else a
        return a if side.lower() in ("buy", "long") else b

    def simulate_exit_px(
        self,
        close_side: str,
        bid: Optional[float],
        ask: Optional[float],
    ) -> float:
        b, a = self._require_bbo(bid, ask)
        raw = a if close_side.lower() in ("buy", "long") else b
        return self._apply_slippage(raw, close_side, taker=True)

    def place(
        self,
        symbol: str,
        side: str,
        amount: float,
        price: Optional[float],
        order_type: str,
        post_only: bool,
        bid: Optional[float] = None,
        ask: Optional[float] = None,
        fill_now: bool = True,
    ) -> OrderRecord:
        client_id = self._next_id()
        rec = OrderRecord(
            client_id=client_id,
            exchange_id=f"PAPER-{client_id}",
            symbol=symbol,
            side=side,
            amount=amount,
            price=float(price or 0.0),
            order_type=order_type,
            post_only=post_only,
            status=OrderStatus.PLACED,
        )
        taker = order_type == "market" or not post_only
        try:
            if order_type == "market":
                fill_px = self.simulate_exit_px(side, bid, ask)
            elif fill_now:
                fill_px = self.simulate_entry_px(side, bid, ask, post_only=post_only)
                if rec.price <= 0:
                    rec.price = fill_px
            else:
                fill_px = 0.0
        except ValueError:
            rec.status = OrderStatus.REJECTED
            rec.updated_ms = _now_ms()
            self._orders[client_id] = rec
            logger.warning(
                "PAPER order REJECTED (no real Delta BBO): %s %s %.6f",
                side, symbol, amount,
            )
            return rec

        if fill_px > 0:
            rec.status = OrderStatus.FILLED
            rec.filled = amount
            rec.avg_fill_price = fill_px
            rec.fee_usd = self._fee(fill_px * amount, taker=taker)
            rec.updated_ms = _now_ms()
            self.fees_total += rec.fee_usd

        self._orders[client_id] = rec
        logger.info(
            "PAPER order recorded (NOT sent to Delta): %s %s %.6f %s @ %s "
            "fill=%s fee=%.4f model=%s id=%s",
            side, symbol, amount, order_type, rec.price,
            rec.avg_fill_price, rec.fee_usd, self.fill_model, client_id,
        )
        return rec

    def try_fill_resting(
        self,
        order: OrderRecord,
        bid: Optional[float],
        ask: Optional[float],
        last: Optional[float] = None,
    ) -> bool:
        """Fill a resting post-only order if last/mid touches the limit."""
        if order.status != OrderStatus.PLACED or order.order_type == "market":
            return False
        try:
            b, a = self._require_bbo(bid, ask)
        except ValueError:
            return False
        last_px = float(last or 0.0) or (b + a) / 2.0
        if order.side.lower() in ("buy", "long"):
            touched = last_px <= order.price or b <= order.price
        else:
            touched = last_px >= order.price or a >= order.price
        if not touched:
            return False
        order.status = OrderStatus.FILLED
        order.filled = order.amount
        order.avg_fill_price = order.price
        order.fee_usd = self._fee(order.price * order.amount, taker=False)
        order.updated_ms = _now_ms()
        self.fees_total += order.fee_usd
        return True

    def cancel(self, order: OrderRecord) -> bool:
        if order.client_id in self._orders and not order.is_terminal:
            order.status = OrderStatus.CANCELLED
            order.updated_ms = _now_ms()
            return True
        return False

    def get(self, client_id: str) -> Optional[OrderRecord]:
        return self._orders.get(client_id)

    def record_closed(
        self,
        symbol: str,
        side: str,
        size: float,
        entry: float,
        exit_px: float,
        pnl: float,
        fee: float,
        r_multiple: float,
        mae_usd: float,
        mfe_usd: float,
        reason: str,
        opened_ms: float,
    ) -> None:
        self.closed.append(PaperClosedTrade(
            symbol=symbol, side=side, size=size, entry=entry, exit=exit_px,
            pnl=pnl, fee=fee, r_multiple=r_multiple, mae_usd=mae_usd,
            mfe_usd=mfe_usd, reason=reason, opened_ms=opened_ms,
            closed_ms=_now_ms(),
        ))

    def metrics(self, equity: float, drawdown_pct: float, open_unrealized: float) -> Dict[str, float]:
        n = len(self.closed)
        wins = [t for t in self.closed if t.pnl > 0]
        losses = [t for t in self.closed if t.pnl <= 0]
        gross_win = sum(t.pnl for t in wins)
        gross_loss = abs(sum(t.pnl for t in losses))
        r_vals = [t.r_multiple for t in self.closed if abs(t.r_multiple) < 1e6]
        return {
            "n_trades": n,
            "n_wins": len(wins),
            "win_rate": (len(wins) / n) if n else 0.0,
            "expectancy": (sum(t.pnl for t in self.closed) / n) if n else 0.0,
            "profit_factor": (gross_win / gross_loss) if gross_loss > 0 else (float("inf") if gross_win > 0 else 0.0),
            "avg_r": (sum(r_vals) / len(r_vals)) if r_vals else 0.0,
            "avg_mae_usd": (sum(t.mae_usd for t in self.closed) / n) if n else 0.0,
            "avg_mfe_usd": (sum(t.mfe_usd for t in self.closed) / n) if n else 0.0,
            "realized_pnl": sum(t.pnl for t in self.closed),
            "unrealized_pnl": open_unrealized,
            "fees": self.fees_total,
            "equity": equity,
            "drawdown_pct": drawdown_pct,
        }
