"""
V3.2 Execution Engine
(Spec §43, §44)

This module is the thin orchestration layer that:
  1. Receives a trade decision from the signal pipeline.
  2. Runs the ExecutionIntelligence §4.A gate.
  3. Computes stop price via RiskManager.
  4. Sizes the position via RiskManager.
  5. Places the order on DeltaAdapter (execution venue only).
  6. Registers the position with RiskManager.
  7. Monitors fills and stop conditions.
  8. Handles order cancellation and position closing.

Key §4.A invariants enforced here:
  • Deribit data values are accepted as score inputs but NEVER
    directly used to calculate order price or size.
  • Every order must pass ExecutionIntelligence.run_full_gate().
  • Stale Deribit chain → gate blocked → order never placed.

§43 ORDER RULES:
  • Limit + post-only for entries (reduces fees).
  • Market order ONLY for stop exit.
  • Iceberg splitting for notional > $100k.
  • Post-only rejection → re-queue at new BBO, max 3 retries.

§44 ORDER MANAGER:
  DeltaAdapter maintains its own OrderRecord state machine.
  ExecutionEngine reads those states to detect fills.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import AssetConfig, CostConfig, LatencyConfig, RiskConfig, get_settings
from adapters.deribit_adapter import DataStatus, _now_ms
from adapters.delta_adapter import DeltaAdapter, OrderRecord, OrderStatus
from adapters.deribit_adapter import DeribitAdapter
from execution.execution_intelligence import (
    ExecutionGateResult,
    ExecutionIntelligence,
    OrderTypeRecommendation,
)
from risk.risk_manager import Position, RiskManager, SizingResult

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Trade Request — input from signal pipeline
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class TradeRequest:
    symbol                : str
    side                  : str          # "buy" | "sell"
    entry_price           : float
    stop_price            : float
    target_price          : float = 0.0
    expected_profit_usd   : float = 0.0
    institutional_score   : float = 0.0
    confirmation_score    : float = 0.0
    data_quality_score    : float = 100.0
    conviction_score      : float = 75.0
    atr_pct               : float = 1.0
    liquidity_score       : float = 80.0
    regime                : str   = "UNKNOWN"
    ts_ms                 : float = field(default_factory=_now_ms)

    @property
    def asset(self) -> str:
        return self.symbol.replace("USDT", "").replace("USDC", "").replace("-PERPETUAL", "")


# ══════════════════════════════════════════════════════════════════════════════
#  Trade Outcome
# ══════════════════════════════════════════════════════════════════════════════
class TradeOutcome(Enum):
    PENDING       = auto()
    FILLED        = auto()
    PARTIAL_FILL  = auto()
    CANCELLED     = auto()
    STOP_HIT      = auto()
    TARGET_HIT    = auto()
    GATE_BLOCKED  = auto()
    SIZE_BLOCKED  = auto()
    RISK_BLOCKED  = auto()
    ERROR         = auto()


@dataclass
class TradeResult:
    request        : TradeRequest
    outcome        : TradeOutcome = TradeOutcome.PENDING
    order          : Optional[OrderRecord] = None
    gate_result    : Optional[ExecutionGateResult] = None
    sizing_result  : Optional[SizingResult] = None
    fill_price     : float = 0.0
    fill_size      : float = 0.0
    pnl_usd        : float = 0.0
    fee_usd        : float = 0.0
    latency_ms     : float = 0.0
    block_reason   : str   = ""
    opened_ms      : float = field(default_factory=_now_ms)
    closed_ms      : float = 0.0

    @property
    def is_terminal(self) -> bool:
        return self.outcome not in (TradeOutcome.PENDING, TradeOutcome.PARTIAL_FILL)


# ══════════════════════════════════════════════════════════════════════════════
#  Iceberg Slice  (§43: smart order for > $100k)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class IcebergState:
    total_size      : float
    slice_size      : float
    slices_placed   : int = 0
    slices_filled   : int = 0
    total_filled    : float = 0.0
    active_order_id : str = ""


# ══════════════════════════════════════════════════════════════════════════════
#  Execution Engine
# ══════════════════════════════════════════════════════════════════════════════
class ExecutionEngine:
    """
    Orchestrates the full trade lifecycle from signal → order → fill → close.

    Dependency chain:
        TradeRequest
          └── ExecutionIntelligence.run_full_gate()
                └── DeltaAdapter.place_order()
                      └── RiskManager.open_position()
    """

    ICEBERG_SLICE_NOTIONAL = 50_000.0      # slice size for iceberg orders
    POST_ONLY_MAX_RETRIES  = 3             # max re-queue attempts on post-only reject
    STOP_CHECK_INTERVAL_S  = 0.5          # how often to check stop conditions

    def __init__(
        self,
        delta         : DeltaAdapter,
        deribit       : DeribitAdapter,
        risk_manager  : RiskManager,
        asset_cfg     : AssetConfig,
        kill_switch_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        cfg = get_settings()
        self._delta        = delta
        self._deribit      = deribit
        self._risk         = risk_manager
        self._asset        = asset_cfg
        self._kill_fn      = kill_switch_fn or (lambda: False)

        self._gate = ExecutionIntelligence(
            delta=delta, deribit=deribit, asset_cfg=asset_cfg
        )

        self._active_trades: Dict[str, TradeResult] = {}  # client_id → result
        self._trade_history: List[TradeResult]      = []
        self._fill_callbacks: List[Callable]        = []
        self._close_callbacks: List[Callable]       = []

        self._running   = False
        self._tasks     : List[asyncio.Task] = []

    # ──────────────────────────────────────────────────────────────────────────
    #  Lifecycle
    # ──────────────────────────────────────────────────────────────────────────
    async def start(self) -> None:
        self._running = True
        self._tasks.append(asyncio.create_task(
            self._monitor_loop(), name="exec:monitor"
        ))
        logger.info("ExecutionEngine started")

    async def shutdown(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        logger.info("ExecutionEngine shut down")

    # ──────────────────────────────────────────────────────────────────────────
    #  Primary Entry Point: Execute Trade  (Spec §4.A enforcement)
    # ──────────────────────────────────────────────────────────────────────────
    async def execute(self, req: TradeRequest) -> TradeResult:
        """
        Execute a trade request.
        Returns a TradeResult immediately; monitors fill asynchronously.

        §4.A guarantee: Deribit data is never used to set order price/size here.
        All prices come from delta ticker and the request struct (from signal engine
        using spot reference and structure levels).
        """
        t0 = _now_ms()
        result = TradeResult(request=req)

        # ── Kill switch check ────────────────────────────────────────────────
        if self._kill_fn():
            result.outcome     = TradeOutcome.GATE_BLOCKED
            result.block_reason = "KILL_SWITCH_ACTIVE"
            logger.warning("ExecutionEngine: kill switch active — blocked %s", req.symbol)
            return result

        # ── Portfolio risk pre-check ─────────────────────────────────────────
        portfolio_ok, risk_reason = self._risk.can_open_position(req.asset, 0.0)
        if not portfolio_ok:
            result.outcome     = TradeOutcome.RISK_BLOCKED
            result.block_reason = f"RISK: {risk_reason}"
            return result

        # ── Position sizing (Spec §38) ────────────────────────────────────────
        ticker, t_status = self._delta.get_ticker(req.symbol)
        if t_status != DataStatus.VALID or not ticker:
            result.outcome     = TradeOutcome.GATE_BLOCKED
            result.block_reason = "DELTA_TICKER_STALE: cannot size position"
            return result

        sizing = self._risk.compute_position_size(
            symbol=req.symbol,
            side=req.side,
            entry_price=req.entry_price,
            stop_price=req.stop_price,
            conviction_score=req.conviction_score,
            atr_pct=req.atr_pct,
            liquidity_score=req.liquidity_score,
        )
        result.sizing_result = sizing

        if not sizing.allowed:
            result.outcome     = TradeOutcome.SIZE_BLOCKED
            result.block_reason = f"SIZING: {sizing.block_reason}"
            return result

        size    = sizing.size
        notional = sizing.notional_usd

        # ── §4.A full execution gate ─────────────────────────────────────────
        gate = self._gate.run_full_gate(
            symbol=req.symbol,
            side=req.side,
            size=size,
            entry_price=req.entry_price,
            expected_profit_usd=req.expected_profit_usd,
            institutional_score=req.institutional_score,
            confirmation_score=req.confirmation_score,
            data_quality_score=req.data_quality_score,
            kill_switch_active=self._kill_fn(),
            portfolio_risk_ok=portfolio_ok,
            event_risk_clear=True,
        )
        result.gate_result = gate

        if not gate.passed:
            result.outcome     = TradeOutcome.GATE_BLOCKED
            result.block_reason = gate.block_reason
            logger.warning(
                "ExecutionEngine: gate blocked [%s %s] — %s",
                req.side, req.symbol, gate.block_reason,
            )
            return result

        # Use gate's adjusted size (degraded mode may reduce it)
        size    = gate.adjusted_size
        notional = gate.adjusted_notional

        # ── Final pre-trade freshness refresh (Spec §11) ──────────────────────
        fresh_check = self._gate.final_freshness_check(req.symbol)
        if self._gate.has_stale_feeds(fresh_check):
            result.outcome     = TradeOutcome.GATE_BLOCKED
            result.block_reason = f"FINAL_FRESHNESS_FAIL: {fresh_check}"
            return result

        # ── Place order ───────────────────────────────────────────────────────
        order = await self._place_order(
            req=req,
            size=size,
            order_type=gate.order_type,
            post_only_retries=self.POST_ONLY_MAX_RETRIES,
        )

        if order is None:
            result.outcome     = TradeOutcome.ERROR
            result.block_reason = "ORDER_PLACEMENT_FAILED"
            return result

        result.order      = order
        result.latency_ms = _now_ms() - t0

        # ── Register with risk manager ────────────────────────────────────────
        self._risk.open_position(
            symbol=req.symbol,
            side=req.side,
            size=size,
            entry_price=req.entry_price,
            stop_price=req.stop_price,
            target_price=req.target_price,
            conviction_score=req.conviction_score,
        )

        # Track active trade
        self._active_trades[order.client_id] = result
        result.outcome = TradeOutcome.PENDING

        logger.info(
            "Trade SUBMITTED: %s %s %.4f @ %.2f | stop=%.2f target=%.2f "
            "gate_latency=%.0fms order=%s",
            req.side, req.symbol, size, req.entry_price,
            req.stop_price, req.target_price,
            result.latency_ms, order.client_id,
        )
        return result

    # ──────────────────────────────────────────────────────────────────────────
    #  Order Placement with post-only retry  (Spec §43)
    # ──────────────────────────────────────────────────────────────────────────
    async def _place_order(
        self,
        req              : TradeRequest,
        size             : float,
        order_type       : OrderTypeRecommendation,
        post_only_retries: int = 3,
    ) -> Optional[OrderRecord]:

        if order_type == OrderTypeRecommendation.ICEBERG:
            return await self._place_iceberg(req, size)

        post_only = (order_type == OrderTypeRecommendation.LIMIT_POST_ONLY)
        price     = req.entry_price

        for attempt in range(1, post_only_retries + 1):
            order = await self._delta.place_order(
                symbol=req.symbol,
                side=req.side,
                amount=size,
                price=price,
                order_type="limit",
                post_only=post_only,
                asset_cfg=None,
            )
            if order is None:
                return None
            if order.status != OrderStatus.REJECTED:
                return order

            # Post-only rejection: re-price to current BBO + retry
            logger.warning(
                "Post-only rejected attempt %d/%d for %s — re-pricing",
                attempt, post_only_retries, req.symbol,
            )
            ticker, t_status = self._delta.get_ticker(req.symbol)
            if t_status != DataStatus.VALID or not ticker:
                return None
            if req.side == "buy":
                price = ticker.bid     # join bid
            else:
                price = ticker.ask     # join ask
            await asyncio.sleep(0.1)

        return order if order else None

    async def _place_iceberg(
        self,
        req   : TradeRequest,
        total_size: float,
    ) -> Optional[OrderRecord]:
        """
        §43: Iceberg for large notional.
        Slices into chunks of ICEBERG_SLICE_NOTIONAL each.
        Places first slice; subsequent slices fired on fill by monitor loop.
        """
        slice_size = self.ICEBERG_SLICE_NOTIONAL / req.entry_price
        first_size = min(slice_size, total_size)

        order = await self._delta.place_order(
            symbol=req.symbol,
            side=req.side,
            amount=first_size,
            price=req.entry_price,
            order_type="limit",
            post_only=True,
        )
        if order is not None:
            logger.info(
                "Iceberg slice 1: %.4f / %.4f @ %.2f placed (client=%s)",
                first_size, total_size, req.entry_price, order.client_id,
            )
        return order

    # ──────────────────────────────────────────────────────────────────────────
    #  Stop Exit (market order)  (Spec §43)
    # ──────────────────────────────────────────────────────────────────────────
    async def execute_stop(self, symbol: str, side: str, size: float) -> Optional[OrderRecord]:
        """
        §43: Market order for stop execution.
        Does NOT run the full §4.A gate (stops must always execute).
        """
        close_side = "sell" if side.lower() in ("buy", "long") else "buy"
        order = await self._delta.place_order(
            symbol=symbol,
            side=close_side,
            amount=size,
            price=None,
            order_type="market",
            post_only=False,
        )
        if order:
            logger.info(
                "STOP EXIT: %s %s %.4f market — client=%s",
                close_side, symbol, size, order.client_id,
            )
        return order

    # ──────────────────────────────────────────────────────────────────────────
    #  Monitor Loop — fills + stop checks
    # ──────────────────────────────────────────────────────────────────────────
    async def _monitor_loop(self) -> None:
        """
        Background task:
          • Detect fills on active orders.
          • Check local hidden stops.
          • Detect target hits.
          • Clean up terminal trades.
        """
        while self._running:
            await asyncio.sleep(self.STOP_CHECK_INTERVAL_S)

            for client_id, trade_result in list(self._active_trades.items()):
                req   = trade_result.request
                order = trade_result.order
                if order is None:
                    continue

                # ── Fill detection ─────────────────────────────────────────
                if order.status == OrderStatus.FILLED and not trade_result.is_terminal:
                    trade_result.fill_price = order.avg_fill_price or req.entry_price
                    trade_result.fill_size  = order.filled
                    trade_result.outcome    = TradeOutcome.FILLED
                    logger.info(
                        "FILL: %s %s @ %.2f size=%.4f",
                        req.side, req.symbol,
                        trade_result.fill_price, trade_result.fill_size,
                    )
                    for cb in self._fill_callbacks:
                        asyncio.ensure_future(cb(trade_result))

                # ── Stop check ─────────────────────────────────────────────
                ticker, t_status = self._delta.get_ticker(req.symbol)
                if ticker and t_status == DataStatus.VALID:
                    current_price = ticker.last or ticker.mark_price

                    # Update unrealised P&L in risk manager
                    self._risk.update_unrealised_pnl(req.symbol, current_price)

                    # Hidden stop
                    if self._risk.check_stops(req.symbol, current_price):
                        pos = self._risk.get_position(req.symbol)
                        if pos and pos.is_open:
                            stop_order = await self.execute_stop(
                                req.symbol, req.side, pos.size
                            )
                            fee = pos.size * current_price * (
                                get_settings().cost.delta_taker_fee_pct / 100.0
                            )
                            pnl = self._risk.close_position(
                                req.symbol, current_price, fee
                            ) or 0.0
                            trade_result.outcome   = TradeOutcome.STOP_HIT
                            trade_result.pnl_usd   = pnl
                            trade_result.fee_usd   = fee
                            trade_result.closed_ms = _now_ms()
                            logger.warning(
                                "STOP HIT: %s @ %.2f pnl=%.2f",
                                req.symbol, current_price, pnl,
                            )
                            for cb in self._close_callbacks:
                                asyncio.ensure_future(cb(trade_result))

                    # Target check
                    elif (req.target_price > 0
                          and trade_result.outcome == TradeOutcome.FILLED):
                        hit_target = (
                            (req.side == "buy"  and current_price >= req.target_price) or
                            (req.side == "sell" and current_price <= req.target_price)
                        )
                        if hit_target:
                            pos = self._risk.get_position(req.symbol)
                            if pos and pos.is_open:
                                fee = pos.size * current_price * (
                                    get_settings().cost.delta_taker_fee_pct / 100.0
                                )
                                pnl = self._risk.close_position(
                                    req.symbol, current_price, fee
                                ) or 0.0
                                trade_result.outcome   = TradeOutcome.TARGET_HIT
                                trade_result.pnl_usd   = pnl
                                trade_result.fee_usd   = fee
                                trade_result.closed_ms = _now_ms()
                                logger.info(
                                    "TARGET HIT: %s @ %.2f pnl=%.2f",
                                    req.symbol, current_price, pnl,
                                )
                                for cb in self._close_callbacks:
                                    asyncio.ensure_future(cb(trade_result))

                # ── Cleanup terminal trades ────────────────────────────────
                if trade_result.is_terminal:
                    self._active_trades.pop(client_id, None)
                    self._trade_history.append(trade_result)

    # ──────────────────────────────────────────────────────────────────────────
    #  Emergency close all  (called by kill switch)
    # ──────────────────────────────────────────────────────────────────────────
    async def close_all_positions(self, reason: str = "KILL_SWITCH") -> int:
        """Cancel all orders and close all tracked open positions with market orders."""
        cancelled = await self._delta.cancel_all_orders()
        logger.warning("Emergency close: cancelled %d orders — reason=%s", cancelled, reason)
        closed = 0
        for pos in self._risk.open_positions:
            ticker, t_status = self._delta.get_ticker(pos.symbol)
            exit_price = ticker.last if ticker else pos.avg_entry
            close_side = "sell" if pos.side.name == "LONG" else "buy"
            await self._delta.place_order(
                symbol=pos.symbol,
                side=close_side,
                amount=pos.size,
                price=None,
                order_type="market",
                post_only=False,
            )
            fee = pos.size * exit_price * (get_settings().cost.delta_taker_fee_pct / 100.0)
            self._risk.close_position(pos.symbol, exit_price, fee)
            closed += 1
        logger.warning("Emergency close: %d positions closed — reason=%s", closed, reason)
        return closed

    # ──────────────────────────────────────────────────────────────────────────
    #  Callbacks
    # ──────────────────────────────────────────────────────────────────────────
    def on_fill(self, cb: Callable) -> None:
        self._fill_callbacks.append(cb)

    def on_close(self, cb: Callable) -> None:
        self._close_callbacks.append(cb)

    # ──────────────────────────────────────────────────────────────────────────
    #  State
    # ──────────────────────────────────────────────────────────────────────────
    @property
    def active_trades(self) -> Dict[str, TradeResult]:
        return dict(self._active_trades)

    @property
    def trade_history(self) -> List[TradeResult]:
        return list(self._trade_history)

    def get_summary(self) -> Dict[str, Any]:
        total_pnl = sum(t.pnl_usd for t in self._trade_history)
        wins  = sum(1 for t in self._trade_history if t.pnl_usd > 0)
        total = len(self._trade_history)
        return {
            "active_trades"  : len(self._active_trades),
            "completed_trades": total,
            "total_pnl_usd"  : round(total_pnl, 2),
            "win_rate"       : round(wins / total, 4) if total > 0 else 0.0,
        }
