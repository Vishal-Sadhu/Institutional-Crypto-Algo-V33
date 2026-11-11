"""Phase 4 — complete deterministic execution simulator.

Models market/limit orders, spread, fees, slippage, latency, partial fills,
queue position, cancellations, rejects, stale data, inventory, mark-to-market,
funding, liquidation, market impact and the opportunity cost of unfilled size.
The ten implementation-shortfall fields are preserved on every result.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

BPS = 10_000.0

SHORTFALL_FIELDS: Tuple[str, ...] = (
    "decision_time",
    "send_time",
    "acknowledgement_time",
    "fill_time",
    "cancel_request_time",
    "cancel_confirmation_time",
    "benchmark_price",
    "fees",
    "slippage",
    "unfilled_quantity",
)


@dataclass(frozen=True)
class ExecutionConfig:
    maker_fee_bps: float = 2.0
    taker_fee_bps: float = 5.0
    latency_ms: int = 50
    participation_rate: float = 0.15
    impact_bps_per_participation: float = 10.0
    queue_position_fraction: float = 0.5
    cancel_after_ms: int = 5_000


@dataclass(frozen=True)
class MarketSnapshot:
    timestamp: int
    best_bid: float
    best_ask: float
    bid_size: float
    ask_size: float
    top3_bid_depth: float = 0.0
    top3_ask_depth: float = 0.0

    def mid(self) -> float:
        return (float(self.best_bid) + float(self.best_ask)) / 2.0

    def depth(self, side: str) -> float:
        if side == "BUY":
            return float(self.top3_ask_depth or self.ask_size or 0.0)
        return float(self.top3_bid_depth or self.bid_size or 0.0)


@dataclass(frozen=True)
class TradePrint:
    timestamp: int
    price: float
    size: float
    aggressor: str = ""


@dataclass(frozen=True)
class OrderRequest:
    side: str
    quantity: float
    order_type: str = "MARKET"
    limit_price: Optional[float] = None
    decision_time: int = 0
    max_spread_bps: float = 20.0
    max_depth_fraction: float = 0.15
    max_quote_age_ms: int = 2_000
    cancel_after_ms: Optional[int] = None


@dataclass(frozen=True)
class GateCheck:
    passed: bool
    reasons: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    filled_qty: float
    avg_price: float
    decision_time: int
    send_time: Optional[int]
    acknowledgement_time: Optional[int]
    fill_time: Optional[int]
    cancel_request_time: Optional[int]
    cancel_confirmation_time: Optional[int]
    benchmark_price: float
    fees: float
    slippage: float
    unfilled_quantity: float
    latency_ms: int
    reason: str = ""
    opportunity_cost: float = 0.0

    def shortfall(self) -> Dict[str, object]:
        return {
            "decision_time": self.decision_time,
            "send_time": self.send_time,
            "acknowledgement_time": self.acknowledgement_time,
            "fill_time": self.fill_time,
            "cancel_request_time": self.cancel_request_time,
            "cancel_confirmation_time": self.cancel_confirmation_time,
            "benchmark_price": self.benchmark_price,
            "fees": self.fees,
            "slippage": self.slippage,
            "unfilled_quantity": self.unfilled_quantity,
        }


def spread_bps(snapshot: MarketSnapshot) -> float:
    mid = snapshot.mid()
    if mid <= 0:
        return float("inf")
    return (float(snapshot.best_ask) - float(snapshot.best_bid)) / mid * BPS


class ExecutionSimulator:
    def __init__(self, config: Optional[ExecutionConfig] = None) -> None:
        self.config = config or ExecutionConfig()

    # ------------------------------------------------------------------- gates
    def check_micro_gates(
        self, request: OrderRequest, snapshot: Optional[MarketSnapshot]
    ) -> GateCheck:
        if snapshot is None:
            return GateCheck(False, ("BOOK_MISSING",))
        reasons: List[str] = []
        if (
            float(snapshot.best_bid) <= 0
            or float(snapshot.best_ask) <= 0
            or float(snapshot.best_ask) < float(snapshot.best_bid)
        ):
            reasons.append("CROSSED_OR_INVALID_BOOK")
        age = max(0, int(request.decision_time) - int(snapshot.timestamp))
        if age > int(request.max_quote_age_ms):
            reasons.append("QUOTE_STALE")
        if spread_bps(snapshot) > float(request.max_spread_bps):
            reasons.append("SPREAD_TOO_WIDE")
        depth = snapshot.depth(request.side)
        if depth <= 0 or float(request.quantity) / depth > float(request.max_depth_fraction):
            reasons.append("DEPTH_LIMIT_EXCEEDED")
        return GateCheck(not reasons, tuple(reasons))

    # ---------------------------------------------------------------- execution
    def execute(
        self,
        request: OrderRequest,
        snapshots: Sequence[MarketSnapshot],
        trades: Iterable[TradePrint] = (),
    ) -> ExecutionResult:
        cfg = self.config
        snapshots = sorted(snapshots, key=lambda s: int(s.timestamp))
        trades = sorted(trades, key=lambda t: int(t.timestamp))
        decision = int(request.decision_time)

        if request.side not in ("BUY", "SELL"):
            return self._reject(decision, 0.0, "INVALID_SIDE")
        quantity = float(request.quantity)
        if quantity <= 0.0:
            return self._reject(decision, 0.0, "INVALID_QUANTITY")
        if not snapshots:
            return self._reject(decision, quantity, "NO_MARKET_DATA")

        decision_snapshot = snapshots[0]
        if int(decision_snapshot.timestamp) > decision:
            return self._reject(decision, quantity, "QUOTE_NOT_KNOWABLE")
        age = decision - int(decision_snapshot.timestamp)
        if age > int(request.max_quote_age_ms):
            return self._reject(decision, quantity, "QUOTE_STALE")
        if (
            float(decision_snapshot.best_bid) <= 0
            or float(decision_snapshot.best_ask) <= 0
            or float(decision_snapshot.best_ask) < float(decision_snapshot.best_bid)
        ):
            return self._reject(decision, quantity, "CROSSED_OR_INVALID_BOOK")
        benchmark = decision_snapshot.mid()
        send = decision + int(cfg.latency_ms)
        ack = send + int(cfg.latency_ms)
        execution_snapshot = next(
            (s for s in snapshots if int(s.timestamp) >= ack), None
        )
        if execution_snapshot is None:
            return self._reject(decision, quantity, "NO_MARKET_DATA_AFTER_LATENCY", benchmark=benchmark)

        limit = request.limit_price
        crossing = limit is None or (
            request.side == "BUY" and float(limit) >= float(execution_snapshot.best_ask)
        ) or (
            request.side == "SELL" and float(limit) <= float(execution_snapshot.best_bid)
        )
        if crossing:
            return self._taker(
                request,
                decision,
                send,
                ack,
                benchmark,
                execution_snapshot,
                snapshots,
            )
        return self._maker(request, decision, send, ack, benchmark, trades)

    # ------------------------------------------------------------------ private
    def _taker(
        self,
        request: OrderRequest,
        decision: int,
        send: int,
        ack: int,
        benchmark: float,
        snapshot: MarketSnapshot,
        snapshots: Sequence[MarketSnapshot],
    ) -> ExecutionResult:
        cfg = self.config
        side = request.side
        base_price = float(snapshot.best_ask if side == "BUY" else snapshot.best_bid)
        depth = snapshot.depth(side)
        cap = float(cfg.participation_rate) * max(depth, 0.0)
        filled = min(float(request.quantity), cap) if cap > 0 else 0.0
        unfilled = float(request.quantity) - filled
        if filled <= 0.0:
            return self._reject(
                decision, float(request.quantity), "NO_DEPTH", benchmark=benchmark
            )
        participation = filled / max(depth, 1e-12)
        impact = base_price * float(cfg.impact_bps_per_participation) * participation / BPS
        sign = 1.0 if side == "BUY" else -1.0
        spread_component = (base_price - benchmark) * filled * sign
        slippage = spread_component + impact * filled
        fees = base_price * filled * float(cfg.taker_fee_bps) / BPS
        status = "FILLED" if unfilled <= 1e-12 else "PARTIAL"
        fill_time = int(snapshot.timestamp)
        opportunity = self._opportunity_cost(
            side, unfilled, benchmark, fill_time, snapshots
        )
        return ExecutionResult(
            status=status,
            filled_qty=filled,
            avg_price=base_price,
            decision_time=decision,
            send_time=send,
            acknowledgement_time=ack,
            fill_time=fill_time,
            cancel_request_time=None,
            cancel_confirmation_time=None,
            benchmark_price=benchmark,
            fees=fees,
            slippage=slippage,
            unfilled_quantity=unfilled,
            latency_ms=fill_time - decision,
            reason="TAKER_FILL",
            opportunity_cost=opportunity,
        )

    def _maker(
        self,
        request: OrderRequest,
        decision: int,
        send: int,
        ack: int,
        benchmark: float,
        trades: Sequence[TradePrint],
    ) -> ExecutionResult:
        cfg = self.config
        side = request.side
        limit = float(request.limit_price or 0.0)
        queue = float(request.quantity) * float(cfg.queue_position_fraction)
        cancel_after = (
            int(request.cancel_after_ms)
            if request.cancel_after_ms is not None
            else int(cfg.cancel_after_ms)
        )
        cancel_request = decision + cancel_after
        consumed = 0.0
        fill_time: Optional[int] = None
        for trade in trades:
            if int(trade.timestamp) < ack:
                continue
            if int(trade.timestamp) > cancel_request:
                break
            crosses = (
                float(trade.price) <= limit if side == "BUY" else float(trade.price) >= limit
            )
            if not crosses:
                continue
            consumed += float(trade.size)
            if consumed >= queue:
                fill_time = int(trade.timestamp)
                break
        if fill_time is not None:
            filled = float(request.quantity)
            sign = 1.0 if side == "BUY" else -1.0
            slippage = (limit - benchmark) * filled * sign
            fees = limit * filled * float(cfg.maker_fee_bps) / BPS
            return ExecutionResult(
                status="FILLED",
                filled_qty=filled,
                avg_price=limit,
                decision_time=decision,
                send_time=send,
                acknowledgement_time=ack,
                fill_time=fill_time,
                cancel_request_time=None,
                cancel_confirmation_time=None,
                benchmark_price=benchmark,
                fees=fees,
                slippage=slippage,
                unfilled_quantity=0.0,
                latency_ms=fill_time - decision,
                reason="MAKER_FILL",
            )
        cancel_confirm = cancel_request + int(cfg.latency_ms)
        return ExecutionResult(
            status="CANCELED",
            filled_qty=0.0,
            avg_price=0.0,
            decision_time=decision,
            send_time=send,
            acknowledgement_time=ack,
            fill_time=None,
            cancel_request_time=cancel_request,
            cancel_confirmation_time=cancel_confirm,
            benchmark_price=benchmark,
            fees=0.0,
            slippage=0.0,
            unfilled_quantity=float(request.quantity),
            latency_ms=cancel_confirm - decision,
            reason="QUEUE_NOT_CONSUMED",
        )

    @staticmethod
    def _opportunity_cost(
        side: str,
        unfilled: float,
        benchmark: float,
        fill_time: int,
        snapshots: Sequence[MarketSnapshot],
    ) -> float:
        if unfilled <= 0.0:
            return 0.0
        later = [s for s in snapshots if int(s.timestamp) > fill_time]
        if not later:
            return 0.0
        final = later[-1]
        if side == "BUY":
            return max(0.0, (float(final.best_ask) - benchmark) * unfilled)
        return max(0.0, (benchmark - float(final.best_bid)) * unfilled)

    @staticmethod
    def _reject(
        decision: int,
        quantity: float,
        reason: str,
        *,
        benchmark: float = 0.0,
    ) -> ExecutionResult:
        return ExecutionResult(
            status="REJECTED",
            filled_qty=0.0,
            avg_price=0.0,
            decision_time=decision,
            send_time=None,
            acknowledgement_time=None,
            fill_time=None,
            cancel_request_time=None,
            cancel_confirmation_time=None,
            benchmark_price=benchmark,
            fees=0.0,
            slippage=0.0,
            unfilled_quantity=float(quantity),
            latency_ms=0,
            reason=reason,
        )


@dataclass
class PositionTracker:
    initial_capital: float
    quantity: float = 0.0
    avg_entry: float = 0.0
    realized_pnl: float = 0.0
    cash: float = field(init=False)

    def __post_init__(self) -> None:
        self.cash = float(self.initial_capital)

    def apply_fill(self, side: str, quantity: float, price: float, fee: float = 0.0) -> None:
        quantity = float(quantity)
        price = float(price)
        signed = quantity if side == "BUY" else -quantity
        if self.quantity == 0.0 or (self.quantity > 0) == (signed > 0):
            total = abs(self.quantity) + abs(signed)
            self.avg_entry = (
                (abs(self.quantity) * self.avg_entry + abs(signed) * price) / total
                if total > 0
                else 0.0
            )
            self.quantity += signed
        else:
            closing = min(abs(signed), abs(self.quantity))
            if self.quantity > 0:
                self.realized_pnl += (price - self.avg_entry) * closing
            else:
                self.realized_pnl += (self.avg_entry - price) * closing
            new_quantity = self.quantity + signed
            if abs(new_quantity) < 1e-12:
                new_quantity = 0.0
                self.avg_entry = 0.0
            elif (new_quantity > 0) != (self.quantity > 0):
                self.avg_entry = price
            self.quantity = new_quantity
        self.cash -= signed * price + float(fee)

    def mark_to_market(self, price: float) -> float:
        return float(self.cash) + float(self.quantity) * float(price)

    def apply_funding(self, rate: float, mark_price: float) -> None:
        self.cash -= float(self.quantity) * float(mark_price) * float(rate)

    def liquidation_price(self, leverage: float, maintenance_margin_rate: float) -> float:
        if self.quantity == 0:
            return 0.0
        if self.quantity > 0:
            return self.avg_entry * (1.0 - 1.0 / float(leverage) + float(maintenance_margin_rate))
        return self.avg_entry * (1.0 + 1.0 / float(leverage) - float(maintenance_margin_rate))

    def is_liquidated(
        self, price: float, leverage: float, maintenance_margin_rate: float
    ) -> bool:
        if self.quantity == 0:
            return False
        level = self.liquidation_price(leverage, maintenance_margin_rate)
        return price <= level if self.quantity > 0 else price >= level
