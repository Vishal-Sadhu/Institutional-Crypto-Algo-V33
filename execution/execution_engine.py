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
from config.execution_mode import (
    ExecutionMode,
    ExecutionModeError,
    emergency_kill_active,
)
from adapters.deribit_adapter import DataStatus, _now_ms
from adapters.delta_adapter import DeltaAdapter, OrderRecord, OrderStatus
from adapters.deribit_adapter import DeribitAdapter
from execution.execution_intelligence import (
    ExecutionGateResult,
    ExecutionIntelligence,
    OrderTypeRecommendation,
)
from execution.paper_broker import PaperBroker
from execution.paper_journal import PaperJournal
from execution.lifecycle_journal import LifecycleJournal
from execution.dynamic_exit import DynamicExitPolicy, ExitObservation
from risk.risk_manager import (
    Position, RiskManager, SizingResult, select_delta_liquidity_level,
)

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
    size_override         : float = 0.0  # dual-planner scaled size (never larger than frozen)
    instrument_type       : str   = "FUTURES"
    ts_ms                 : float = field(default_factory=_now_ms)
    trade_id              : str   = ""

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
    STRUCTURE_EXIT = auto()
    FLOW_EXIT      = auto()
    DISASTER_EXIT  = auto()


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
    fill_sequence  : int   = 0

    @property
    def is_terminal(self) -> bool:
        # FILLED remains active so hidden stop/target can fire.
        return self.outcome not in (
            TradeOutcome.PENDING, TradeOutcome.PARTIAL_FILL, TradeOutcome.FILLED,
        )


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
        paper_journal : Optional[PaperJournal] = None,
        lifecycle_journal: Optional[LifecycleJournal] = None,
    ) -> None:
        cfg = get_settings()
        self._delta        = delta
        self._deribit      = deribit
        self._risk         = risk_manager
        self._asset        = asset_cfg
        self._kill_fn      = kill_switch_fn or (lambda: False)
        self._journal      = paper_journal
        self._lifecycle    = lifecycle_journal
        self._paper        = PaperBroker(
            maker_fee_pct=cfg.cost.delta_maker_fee_pct,
            taker_fee_pct=cfg.cost.delta_taker_fee_pct,
        )

        self._gate = ExecutionIntelligence(
            delta=delta, deribit=deribit, asset_cfg=asset_cfg
        )

        self._active_trades: Dict[str, TradeResult] = {}  # client_id → result
        self._trade_history: List[TradeResult]      = []
        self._fill_callbacks: List[Callable]        = []
        self._close_callbacks: List[Callable]       = []
        self._dynamic_exit = DynamicExitPolicy(
            confirmations_required=cfg.risk.exit_confirmations_required,
            min_breach_ms=cfg.risk.exit_min_break_ms,
            adverse_book_threshold=cfg.risk.exit_adverse_book_threshold,
            adverse_tape_threshold=cfg.risk.exit_adverse_tape_threshold,
            profit_arm_r=cfg.risk.exit_profit_arm_r,
            profit_retrace_fraction=cfg.risk.exit_profit_retrace_fraction,
            disaster_r=cfg.risk.exit_disaster_r,
        )
        self._exit_disaster_r = cfg.risk.exit_disaster_r
        self._protective_stop_attempted: set[str] = set()

        self._running   = False
        self._tasks     : List[asyncio.Task] = []

    def _mode(self) -> ExecutionMode:
        try:
            return get_settings().execution_mode
        except Exception:
            return ExecutionMode.PAPER

    def _lc(self, event_type: str, trade_id: str, **values: Any) -> None:
        """Best-effort lifecycle enqueue; never affects execution."""
        if self._lifecycle is None or not trade_id:
            return
        try:
            self._lifecycle.emit(event_type, trade_id, **values)
        except Exception as exc:
            logger.warning("Lifecycle enqueue skipped: %s", exc)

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
        if not req.trade_id:
            req.trade_id = LifecycleJournal.new_trade_id()
        result = TradeResult(request=req)
        self._lc(
            "SIGNAL_LINKED", req.trade_id, event_ts_ms=int(req.ts_ms),
            symbol=req.symbol, instrument=req.symbol,
            instrument_type=req.instrument_type or "FUTURES", side=req.side,
            entry_price=req.entry_price, entry_ts_ms=int(req.ts_ms),
            score=req.institutional_score, regime=req.regime,
        )
        try:
            result = await self._execute_impl(req, result, t0)
            if result.outcome in (
                TradeOutcome.GATE_BLOCKED, TradeOutcome.SIZE_BLOCKED,
                TradeOutcome.RISK_BLOCKED, TradeOutcome.ERROR,
            ):
                self._lc(
                    "REJECTED", req.trade_id, symbol=req.symbol,
                    instrument=req.symbol, instrument_type=req.instrument_type,
                    side=req.side, entry_price=req.entry_price,
                    entry_ts_ms=int(req.ts_ms), reason=result.block_reason,
                    exit_reason=result.block_reason, score=req.institutional_score,
                )
            return result
        finally:
            try:
                from diagnostics.shadow_sizing import observe_from_engine
                observe_from_engine(risk=self._risk, req=req, result=result)
            except Exception as exc:
                logger.warning("V3.3 shadow_sizing journal failed: %s", exc)

    async def _execute_impl(
        self, req: TradeRequest, result: TradeResult, t0: float
    ) -> TradeResult:
        mode = self._mode()

        if emergency_kill_active():
            result.outcome = TradeOutcome.GATE_BLOCKED
            result.block_reason = "EMERGENCY_KILL_ACTIVE"
            logger.critical("ExecutionEngine: emergency kill — blocked %s", req.symbol)
            return result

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

        if req.size_override > 0 and req.size_override < sizing.size:
            stop_dist = abs(req.entry_price - req.stop_price)
            sizing.size = req.size_override
            sizing.notional_usd = sizing.size * req.entry_price
            sizing.risk_usd = sizing.size * stop_dist
            capital = self._risk._daily_pnl.current_equity
            sizing.risk_pct = (sizing.risk_usd / capital * 100.0) if capital else 0.0
            sizing.leverage = (sizing.notional_usd / capital) if capital else 0.0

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

        # Venue metadata is authoritative for minimum lot and amount precision.
        size, amount_reason = self._delta.normalize_order_amount(req.symbol, size)
        if size <= 0:
            result.outcome = TradeOutcome.SIZE_BLOCKED
            result.block_reason = f"SIZING: {amount_reason}"
            return result
        notional = size * req.entry_price
        sizing.size = size
        sizing.notional_usd = notional
        sizing.risk_usd = size * abs(req.entry_price - req.stop_price)

        # ── Final pre-trade freshness refresh (Spec §11) ──────────────────────
        fresh_check = self._gate.final_freshness_check(req.symbol)
        if self._gate.has_stale_feeds(fresh_check):
            result.outcome     = TradeOutcome.GATE_BLOCKED
            result.block_reason = f"FINAL_FRESHNESS_FAIL: {fresh_check}"
            return result

        # ── Atomic entry reservation (H2) ─────────────────────────────────────
        # Reserve the symbol slot BEFORE the await place_order() boundary so a
        # concurrent signal/pipeline cannot open the same symbol/underlying
        # while this order is in flight.
        reserved, reserve_reason = self._risk.try_reserve_position(
            req.symbol, req.asset, notional,
        )
        if not reserved:
            result.outcome     = TradeOutcome.RISK_BLOCKED
            result.block_reason = f"RISK: {reserve_reason}"
            return result

        # ── Place order ───────────────────────────────────────────────────────
        if mode is ExecutionMode.PAPER:
            logger.info(
                "PAPER mode: recording local order, NOT calling Delta create_order (%s %s)",
                req.side, req.symbol,
            )
            order = await self._place_paper_order(req, size, gate.order_type)
        else:
            order = await self._place_order(
                req=req,
                size=size,
                order_type=gate.order_type,
                post_only_retries=self.POST_ONLY_MAX_RETRIES,
            )

        if order is None:
            self._risk.release_reservation(req.symbol)
            result.outcome     = TradeOutcome.ERROR
            result.block_reason = "ORDER_PLACEMENT_FAILED"
            return result

        result.order      = order
        result.latency_ms = _now_ms() - t0
        fill_px = order.avg_fill_price or req.entry_price
        self._lc(
            "SUBMITTED", req.trade_id, symbol=req.symbol, instrument=req.symbol,
            instrument_type=req.instrument_type, side=req.side, size=size,
            entry_price=req.entry_price, entry_ts_ms=int(req.ts_ms),
            order_id=order.client_id, score=req.institutional_score,
        )

        # ── Register with risk manager (consume reservation) ──────────────────
        pos = self._risk.open_position(
            symbol=req.symbol,
            side=req.side,
            size=size,
            entry_price=fill_px,
            stop_price=req.stop_price,
            target_price=req.target_price,
            conviction_score=req.conviction_score,
            instrument_type=req.instrument_type or "FUTURES",
            underlying=req.asset,
            reserved=True,
            trade_id=req.trade_id,
            entry_fee_usd=order.fee_usd,
        )
        if pos is None:
            self._risk.release_reservation(req.symbol)
            result.outcome     = TradeOutcome.RISK_BLOCKED
            result.block_reason = "RISK: position registration rejected"
            return result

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

    async def _place_paper_order(
        self,
        req: TradeRequest,
        size: float,
        order_type: OrderTypeRecommendation,
    ) -> Optional[OrderRecord]:
        ob, ob_status = self._delta.get_orderbook(req.symbol)
        ticker, t_status = self._delta.get_ticker(req.symbol)
        if ob_status != DataStatus.VALID or ob is None or not ob.bids or not ob.asks:
            logger.warning("PAPER entry blocked: Delta order book unavailable [%s]", req.symbol)
            return None
        bid = ob.bids[0].price
        ask = ob.asks[0].price
        post_only = (order_type == OrderTypeRecommendation.LIMIT_POST_ONLY)
        otype = "limit" if order_type != OrderTypeRecommendation.MARKET else "market"
        rec = self._paper.place(
            symbol=req.symbol,
            side=req.side,
            amount=size,
            price=req.entry_price,
            order_type=otype,
            post_only=post_only,
            bid=bid,
            ask=ask,
            fill_now=True,
        )
        if rec.status == OrderStatus.REJECTED:
            return None
        return rec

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
        mode = self._mode()
        if emergency_kill_active() and mode is ExecutionMode.PAPER:
            logger.critical("PAPER+KILL: stop exit recorded locally, not sent to Delta")
        if mode is ExecutionMode.PAPER:
            ob, ob_status = self._delta.get_orderbook(symbol)
            if ob_status != DataStatus.VALID or ob is None or not ob.bids or not ob.asks:
                logger.warning("PAPER stop blocked: Delta book unavailable [%s]", symbol)
                return None
            return self._paper.place(
                symbol=symbol, side=close_side, amount=size,
                price=None, order_type="market", post_only=False,
                bid=ob.bids[0].price, ask=ob.asks[0].price, fill_now=True,
            )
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

                ticker, t_status = self._delta.get_ticker(req.symbol)

                # ── Fill detection ─────────────────────────────────────────
                if (
                    self._mode() is ExecutionMode.PAPER
                    and order.status == OrderStatus.PLACED
                ):
                    ob_p, ob_st = self._delta.get_orderbook(req.symbol)
                    if ob_st == DataStatus.VALID and ob_p and ob_p.bids and ob_p.asks:
                        last_px = 0.0
                        if ticker:
                            last_px = ticker.last or ticker.mark_price or 0.0
                        self._paper.try_fill_resting(
                            order,
                            bid=ob_p.bids[0].price,
                            ask=ob_p.asks[0].price,
                            last=last_px,
                        )

                if order.status == OrderStatus.FILLED and trade_result.outcome in (
                    TradeOutcome.PENDING, TradeOutcome.PARTIAL_FILL,
                ):
                    trade_result.fill_price = order.avg_fill_price or req.entry_price
                    trade_result.fill_size  = order.filled
                    trade_result.fee_usd    = order.fee_usd
                    trade_result.outcome    = TradeOutcome.FILLED
                    open_pos = self._risk.get_position(req.symbol)
                    if open_pos is not None:
                        open_pos.entry_fee_usd = order.fee_usd
                    trade_result.fill_sequence += 1
                    fill_ts = int(_now_ms())
                    self._lc(
                        "FILLED", req.trade_id, event_ts_ms=fill_ts,
                        fill_sequence=trade_result.fill_sequence,
                        symbol=req.symbol, instrument=req.symbol,
                        instrument_type=req.instrument_type, side=req.side,
                        size=trade_result.fill_size, fill_price=trade_result.fill_price,
                        fill_ts_ms=fill_ts, entry_fee_usd=trade_result.fee_usd,
                        order_id=order.client_id,
                    )
                    self._lc(
                        "OPENED", req.trade_id, event_ts_ms=fill_ts,
                        symbol=req.symbol, instrument=req.symbol,
                        instrument_type=req.instrument_type, side=req.side,
                        size=trade_result.fill_size, entry_price=trade_result.fill_price,
                        entry_ts_ms=int(req.ts_ms), fill_ts_ms=fill_ts,
                        entry_fee_usd=trade_result.fee_usd,
                        risk_usd=open_pos.risk_usd if open_pos else None,
                    )
                    logger.info(
                        "FILL: %s %s @ %.2f size=%.4f",
                        req.side, req.symbol,
                        trade_result.fill_price, trade_result.fill_size,
                    )
                    for cb in self._fill_callbacks:
                        asyncio.ensure_future(cb(trade_result))

                    # PAPER never sends an exchange order. TESTNET/LIVE holds a
                    # distant reduce-only stop at Delta for process/feed failure.
                    if (
                        self._mode() is not ExecutionMode.PAPER
                        and req.trade_id not in self._protective_stop_attempted
                    ):
                        self._protective_stop_attempted.add(req.trade_id)
                        risk_distance = abs(trade_result.fill_price - req.stop_price)
                        disaster_price = (
                            trade_result.fill_price - self._exit_disaster_r * risk_distance
                            if req.side == "buy"
                            else trade_result.fill_price + self._exit_disaster_r * risk_distance
                        )
                        protective = await self._delta.place_protective_stop(
                            req.symbol, req.side, trade_result.fill_size, disaster_price,
                        )
                        if protective is None or protective.status == OrderStatus.REJECTED:
                            logger.critical(
                                "VENUE DISASTER STOP NOT ARMED trade=%s symbol=%s",
                                req.trade_id, req.symbol,
                            )

                # ── Confirmed hidden exit check ─────────────────────────────
                if ticker and t_status == DataStatus.VALID:
                    current_price = ticker.last or ticker.mark_price
                    self._risk.update_unrealised_pnl(req.symbol, current_price)

                    ob, ob_status = self._delta.get_orderbook(req.symbol)
                    book_imbalance = None
                    if ob_status == DataStatus.VALID and ob and ob.bids and ob.asks:
                        book_imbalance = ob.imbalance(1.0)
                    liquidity_level = select_delta_liquidity_level(
                        req.side, ob, current_price
                    ) if ob_status == DataStatus.VALID else 0.0

                    trades = self._delta.get_trades(req.symbol, max_age_ms=2_000.0)
                    buy_notional = sum(t.notional for t in trades if t.side == "buy")
                    sell_notional = sum(t.notional for t in trades if t.side == "sell")
                    tape_total = buy_notional + sell_notional
                    tape_imbalance = (
                        (buy_notional - sell_notional) / tape_total
                        if tape_total > 0 else None
                    )

                    decision = self._dynamic_exit.evaluate(
                        trade_id=req.trade_id or client_id,
                        side=req.side,
                        entry_price=trade_result.fill_price or req.entry_price,
                        invalidation_price=req.stop_price,
                        observation=ExitObservation(
                            price=current_price,
                            book_imbalance=book_imbalance,
                            tape_imbalance=tape_imbalance,
                            ts_ms=_now_ms(),
                        ),
                        liquidity_level=liquidity_level,
                    )
                    pos = self._risk.get_position(req.symbol)
                    if pos is not None and decision.trail_price > 0:
                        tighter = (
                            decision.trail_price > req.stop_price
                            if req.side == "buy"
                            else decision.trail_price < req.stop_price
                        )
                        if tighter:
                            old_stop = req.stop_price
                            req.stop_price = decision.trail_price
                            pos.stop_price = decision.trail_price
                            logger.info(
                                "DYNAMIC TRAIL %s %.2f -> %.2f (Delta L2+flow)",
                                req.symbol, old_stop, decision.trail_price,
                            )
                    if decision.exit_now:
                        outcome = {
                            "STRUCTURE_BREAK_CONFIRMED": TradeOutcome.STRUCTURE_EXIT,
                            "FLOW_REVERSAL_CONFIRMED": TradeOutcome.FLOW_EXIT,
                            "DISASTER_STOP": TradeOutcome.DISASTER_EXIT,
                        }.get(decision.reason, TradeOutcome.STOP_HIT)
                        await self._close_open_trade(
                            trade_result, reason=decision.reason, outcome=outcome
                        )

                if trade_result.is_terminal:
                    self._active_trades.pop(client_id, None)
                    self._trade_history.append(trade_result)

    async def _close_open_trade(
        self,
        trade_result: TradeResult,
        reason: str,
        outcome: TradeOutcome,
    ) -> None:
        req = trade_result.request
        pos = self._risk.get_position(req.symbol)
        if pos is None or not pos.is_open:
            return
        size = pos.size
        mae = pos.mae_usd
        mfe = pos.mfe_usd
        risk = pos.risk_usd
        opened_ms = pos.opened_ms
        stop_order = await self.execute_stop(req.symbol, req.side, size)
        if stop_order is None or stop_order.status == OrderStatus.REJECTED:
            logger.warning(
                "PAPER/LIVE exit not filled (book missing?) — holding %s reason=%s",
                req.symbol, reason,
            )
            return
        exit_px = stop_order.avg_fill_price or 0.0
        exit_fee = stop_order.fee_usd
        if exit_fee <= 0 and exit_px > 0:
            exit_fee = size * exit_px * (get_settings().cost.delta_taker_fee_pct / 100.0)
        entry_fee = pos.entry_fee_usd
        total_cost = entry_fee + exit_fee + pos.slippage_usd
        gross = pos.unrealised_pnl if exit_px <= 0 else (
            (exit_px - pos.avg_entry) * size if pos.side.name == "LONG"
            else (pos.avg_entry - exit_px) * size
        )
        pnl = self._risk.close_position(req.symbol, exit_px, total_cost) or 0.0
        r_mult = (pnl / risk) if risk > 1e-8 else 0.0
        trade_result.outcome = outcome
        trade_result.pnl_usd = pnl
        trade_result.fee_usd = entry_fee + exit_fee
        trade_result.closed_ms = _now_ms()
        self._dynamic_exit.clear(req.trade_id)
        self._protective_stop_attempted.discard(req.trade_id)
        self._paper.record_closed(
            symbol=req.symbol, side=req.side, size=size,
            entry=trade_result.fill_price or req.entry_price, exit_px=exit_px,
            pnl=pnl, fee=total_cost, r_multiple=r_mult, mae_usd=mae, mfe_usd=mfe,
            reason=reason, opened_ms=opened_ms,
        )
        self._lc(
            "CLOSED", req.trade_id, event_ts_ms=int(trade_result.closed_ms),
            symbol=req.symbol, instrument=req.symbol,
            instrument_type=req.instrument_type, side=req.side, size=size,
            entry_price=pos.avg_entry, fill_price=trade_result.fill_price or pos.avg_entry,
            exit_price=exit_px, entry_ts_ms=int(opened_ms),
            fill_ts_ms=int(opened_ms), exit_ts_ms=int(trade_result.closed_ms),
            exit_reason=reason, exit_price_source="PAPER_BROKER_FILL",
            gross_pnl_usd=gross, entry_fee_usd=entry_fee,
            exit_fee_usd=exit_fee, slippage_usd=pos.slippage_usd,
            total_cost_usd=total_cost, net_pnl_usd=pnl,
            risk_usd=risk, r_multiple=r_mult, mae_usd=mae, mfe_usd=mfe,
        )
        if self._journal is not None:
            self._journal.log_trade({
                "symbol": req.symbol, "side": req.side,
                "entry_price": req.entry_price, "fill_price": trade_result.fill_price,
                "stop": req.stop_price, "target": req.target_price,
                "size": trade_result.fill_size, "notional_usd": trade_result.fill_size * (trade_result.fill_price or 0),
                "fee_usd": trade_result.fee_usd, "outcome": outcome.name,
                "exit_price": exit_px, "pnl_usd": pnl, "r_multiple": r_mult,
                "mae_usd": mae, "mfe_usd": mfe, "score": req.institutional_score,
                "bias": "", "net_gex": "", "gamma_flip": "", "reason": reason,
            })
            m = self._paper.metrics(
                equity=self._risk.get_risk_summary().get("current_equity", 0.0),
                drawdown_pct=self._risk.current_drawdown_pct * 100.0,
                open_unrealized=self._risk.daily_pnl_usd,
            )
            m["open_positions"] = self._risk.open_position_count
            self._journal.log_metrics(m)
        logger.warning("%s: %s @ %.2f pnl=%.2f", reason, req.symbol, exit_px, pnl)
        for cb in self._close_callbacks:
            asyncio.ensure_future(cb(trade_result))

    # ──────────────────────────────────────────────────────────────────────────
    #  Emergency close all  (called by kill switch)
    # ──────────────────────────────────────────────────────────────────────────
    async def close_all_positions(self, reason: str = "KILL_SWITCH") -> int:
        """Cancel all orders and close all tracked open positions with market orders."""
        mode = self._mode()
        if mode is ExecutionMode.PAPER:
            logger.critical(
                "PAPER emergency close: local risk close only — Delta cancel/market NOT sent (%s)",
                reason,
            )
            closed = 0
            for pos in list(self._risk.open_positions):
                pos_size = pos.size
                ob, ob_st = self._delta.get_orderbook(pos.symbol)
                close_side = "sell" if pos.side.name == "LONG" else "buy"
                if ob_st == DataStatus.VALID and ob and ob.bids and ob.asks:
                    rec = self._paper.place(
                        symbol=pos.symbol, side=close_side, amount=pos.size,
                        price=None, order_type="market", post_only=False,
                        bid=ob.bids[0].price, ask=ob.asks[0].price, fill_now=True,
                    )
                    exit_price = rec.avg_fill_price or pos.avg_entry
                    fee = rec.fee_usd
                else:
                    ticker, _ = self._delta.get_ticker(pos.symbol)
                    exit_price = ticker.last if ticker else pos.avg_entry
                    fee = pos.size * exit_price * (get_settings().cost.delta_taker_fee_pct / 100.0)
                    logger.warning(
                        "PAPER emergency close without BBO for %s — using last/mark, not synthetic chain",
                        pos.symbol,
                    )
                source = "PAPER_BROKER_FILL" if (
                    ob_st == DataStatus.VALID and ob and ob.bids and ob.asks
                ) else ("TICKER_ESTIMATE" if ticker else "ENTRY_FALLBACK")
                gross = ((exit_price - pos.avg_entry) * pos_size if pos.side.name == "LONG"
                         else (pos.avg_entry - exit_price) * pos_size)
                total_cost = pos.entry_fee_usd + fee + pos.slippage_usd
                pnl = self._risk.close_position(pos.symbol, exit_price, total_cost)
                self._lc(
                    "CLOSED", pos.trade_id, symbol=pos.symbol, instrument=pos.symbol,
                    instrument_type=pos.instrument_type, side=pos.side.name,
                    size=pos_size, entry_price=pos.avg_entry, exit_price=exit_price,
                    entry_ts_ms=int(pos.opened_ms), exit_ts_ms=int(_now_ms()),
                    exit_reason=reason, exit_price_source=source,
                    gross_pnl_usd=gross, entry_fee_usd=pos.entry_fee_usd,
                    exit_fee_usd=fee, slippage_usd=pos.slippage_usd,
                    total_cost_usd=total_cost, net_pnl_usd=pnl,
                    risk_usd=pos.risk_usd,
                )
                closed += 1
            logger.warning("PAPER emergency close: %d positions closed locally — reason=%s", closed, reason)
            return closed

        cancelled = await self._delta.cancel_all_orders()
        logger.warning("Emergency close: cancelled %d orders — reason=%s", cancelled, reason)
        closed = 0
        for pos in self._risk.open_positions:
            pos_size = pos.size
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
            gross = ((exit_price - pos.avg_entry) * pos_size if pos.side.name == "LONG"
                     else (pos.avg_entry - exit_price) * pos_size)
            total_cost = pos.entry_fee_usd + fee + pos.slippage_usd
            pnl = self._risk.close_position(pos.symbol, exit_price, total_cost)
            self._lc(
                "CLOSED", pos.trade_id, symbol=pos.symbol, instrument=pos.symbol,
                instrument_type=pos.instrument_type, side=pos.side.name,
                size=pos_size, entry_price=pos.avg_entry, exit_price=exit_price,
                entry_ts_ms=int(pos.opened_ms), exit_ts_ms=int(_now_ms()),
                exit_reason=reason, exit_price_source="TICKER_ESTIMATE" if ticker else "ENTRY_FALLBACK",
                gross_pnl_usd=gross, entry_fee_usd=pos.entry_fee_usd,
                exit_fee_usd=fee, slippage_usd=pos.slippage_usd,
                total_cost_usd=total_cost, net_pnl_usd=pnl, risk_usd=pos.risk_usd,
            )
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
