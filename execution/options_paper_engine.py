"""
PAPER-only Deribit options execution.

Never calls Delta create_order or Deribit create_order/place_order.
Fills use live Deribit bid/ask only. No synthetic quotes.
"""
from __future__ import annotations

import csv
import datetime
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from adapters.deribit_adapter import DataStatus, DeribitAdapter, OptionsChainSnapshot, _now_ms
from config.execution_mode import (
    ExecutionMode,
    assert_deribit_order_blocked,
    assert_exchange_order_allowed,
)
from config.settings import AssetConfig, OptionsExecutionConfig, RiskConfig, Settings
from execution.options_risk import (
    open_premium_sum,
    option_fee_usd,
    plan_long_option,
    r_multiple,
    slippage_usd,
)
from execution.options_selector import select_option
from execution.options_types import (
    OptionCandidate,
    OptionExitReason,
    OptionPaperFill,
    OptionPaperPosition,
    OptionRiskPlan,
)
from execution.paper_broker import PaperBroker
from execution.lifecycle_journal import LifecycleJournal
from risk.risk_manager import RiskManager

logger = logging.getLogger(__name__)

OPTION_TRADE_FIELDS = [
    "timestamp", "asset", "instrument", "right", "bias", "quantity",
    "fill_px_coin", "fill_px_usd", "premium_usd", "fee_usd", "spread_pct",
    "stop_px_usd", "target_px_usd", "one_r_usd", "bid", "ask", "paper_id",
    "venue_order_sent", "action", "reason",
]


def _iso(ts_ms: float = 0.0) -> str:
    if ts_ms and ts_ms > 0:
        return datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).isoformat()
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


class OptionsPaperEngine:
    def __init__(
        self,
        *,
        deribit: DeribitAdapter,
        paper: PaperBroker,
        settings: Settings,
        asset_cfg: AssetConfig,
        datasets_dir: Optional[Path] = None,
        equity: float = 25_000.0,
        risk_manager: Optional[RiskManager] = None,
        lifecycle_journal: Optional[LifecycleJournal] = None,
    ) -> None:
        self._deribit = deribit
        self._paper = paper
        self._settings = settings
        self._asset = asset_cfg
        self._opt_cfg: OptionsExecutionConfig = settings.options_execution
        self._risk_cfg: RiskConfig = settings.risk
        self.equity = equity
        self._risk_mgr = risk_manager
        self._lifecycle = lifecycle_journal
        self.positions: Dict[str, OptionPaperPosition] = {}
        self.fills: List[OptionPaperFill] = []
        self.closed: List[Dict[str, Any]] = []
        self._order_attempts = 0
        root = Path(datasets_dir) if datasets_dir else Path(__file__).resolve().parent.parent / "datasets"
        root.mkdir(parents=True, exist_ok=True)
        self._trades_path = root / "PHASE11_OPTIONS_PAPER_TRADES.csv"
        if not self._trades_path.exists() or self._trades_path.stat().st_size == 0:
            with self._trades_path.open("w", encoding="utf-8", newline="") as fh:
                csv.DictWriter(fh, fieldnames=OPTION_TRADE_FIELDS).writeheader()

    def _assert_no_real_orders(self) -> None:
        if self._settings.execution_mode is not ExecutionMode.PAPER:
            raise RuntimeError("OptionsPaperEngine is PAPER-only")
        self._order_attempts += 1

    def probe_real_orders_blocked(self) -> Tuple[bool, str]:
        """Test helper: prove venue order endpoints cannot execute."""
        delta_blocked = False
        deribit_blocked = False
        try:
            assert_exchange_order_allowed(
                ExecutionMode.PAPER,
                delta_testnet_flag=False,
                delta_has_credentials=True,
                operation="options_paper.delta.create_order",
            )
        except Exception as exc:
            delta_blocked = "PAPER" in str(exc) or "create_order" in str(exc)
        try:
            self._deribit.create_order("BTC-PERPETUAL", "limit", "buy", 1)
        except Exception as exc:
            deribit_blocked = True
            _ = exc
        try:
            assert_deribit_order_blocked("probe")
        except Exception:
            deribit_blocked = True
        ok = delta_blocked and deribit_blocked
        return ok, f"delta_blocked={delta_blocked} deribit_blocked={deribit_blocked}"

    def evaluate(
        self,
        bias: str,
        chain: Optional[OptionsChainSnapshot],
        chain_status: DataStatus,
        conviction_score: float,
        liquidity_score: float,
        existing_positions: Optional[int] = None,
        skip_max_positions: bool = False,
        risk_budget_override: Optional[float] = None,
    ) -> Tuple[Optional[OptionCandidate], Optional[OptionRiskPlan], str]:
        currency = self._asset.options_currency
        best, evaluated, why = select_option(
            chain, chain_status, currency, bias, self._opt_cfg,
            asset_cfg=self._asset,
            risk_free_rate=self._settings.analytics.risk_free_rate,
        )
        if why != "OK" or best is None:
            return None, None, why
        eligible = [c for c in evaluated if not c.reject_reason]
        eligible.sort(key=lambda c: (-c.rank_score, c.spread_pct, -c.oi))
        open_prem = open_premium_sum(list(self.positions.values()))
        n_open = existing_positions
        if n_open is None:
            n_open = (
                self._risk_mgr.open_position_count
                if self._risk_mgr is not None
                else len(self.positions)
            )
        last_plan = None
        for cand in eligible:
            plan = plan_long_option(
                cand,
                equity=self.equity,
                risk_cfg=self._risk_cfg,
                opt_cfg=self._opt_cfg,
                conviction_score=conviction_score,
                liquidity_score=liquidity_score,
                open_premium_usd=open_prem,
                multiplier=self._asset.contract_multiplier or 1.0,
                existing_positions=n_open,
                skip_max_positions=skip_max_positions,
                risk_budget_override=risk_budget_override,
            )
            last_plan = plan
            if plan.allowed:
                return cand, plan, "OK"
        if last_plan is not None:
            return eligible[0] if eligible else best, last_plan, last_plan.block_reason
        return best, None, why

    def enter(
        self,
        cand: OptionCandidate,
        plan: OptionRiskPlan,
        bias: str,
        conviction_score: float = 75.0,
        trade_id: str = "",
    ) -> Optional[OptionPaperFill]:
        self._assert_no_real_orders()
        trade_id = trade_id or LifecycleJournal.new_trade_id()
        if self._settings.execution_mode is not ExecutionMode.PAPER:
            logger.critical("OptionsPaperEngine refuses non-PAPER mode")
            return None
        if cand.ask_coin <= 0 or cand.bid_coin <= 0:
            return None
        rec = self._paper.place(
            symbol=cand.instrument,
            side="buy",
            amount=float(plan.quantity),
            price=plan.fill_px_usd,
            order_type="limit",
            post_only=False,
            bid=cand.bid_usd,
            ask=cand.ask_usd,
            fill_now=True,
        )
        if rec.status.name != "FILLED":
            logger.warning("Options PAPER fill rejected: %s", rec.status.name)
            return None
        fee = plan.entry_fee_usd
        fill = OptionPaperFill(
            instrument=cand.instrument,
            side="buy",
            quantity=plan.quantity,
            fill_px_coin=plan.fill_px_coin,
            fill_px_usd=plan.fill_px_usd,
            premium_usd=plan.premium_usd,
            fee_usd=fee,
            spread_pct=cand.spread_pct,
            bid=cand.bid_coin,
            ask=cand.ask_coin,
            ts_ms=_now_ms(),
            paper_id=rec.client_id,
            venue_order_sent=False,
            trade_id=trade_id,
        )
        self.fills.append(fill)
        signed = cand.delta * cand.strike.underlying * plan.quantity * (self._asset.contract_multiplier or 1.0)
        self.positions[cand.instrument] = OptionPaperPosition(
            instrument=cand.instrument,
            currency=cand.currency,
            right=cand.right,
            quantity=plan.quantity,
            fill_px_coin=plan.fill_px_coin,
            fill_px_usd=plan.fill_px_usd,
            premium_usd=plan.premium_usd,
            fee_usd=fee,
            stop_px_usd=plan.stop_px_usd,
            target_px_usd=plan.target_px_usd,
            one_r_usd=plan.one_r_usd,
            spread_pct=cand.spread_pct,
            bias_at_entry=bias,
            provenance=dict(cand.provenance),
            delta=cand.delta,
            underlying_px=cand.strike.underlying,
            slippage_usd=plan.slippage_est_usd,
            risk_allocated=plan.one_r_usd,
            portfolio_exposure=signed,
            trade_id=trade_id,
        )
        if self._risk_mgr is not None:
            opened = self._risk_mgr.open_position(
                symbol=cand.instrument,
                side="buy",
                size=float(plan.quantity) * (self._asset.contract_multiplier or 1.0),
                entry_price=plan.fill_px_usd,
                stop_price=plan.stop_px_usd,
                target_price=plan.target_px_usd,
                conviction_score=conviction_score,
                instrument_type="OPTIONS",
                underlying=cand.currency,
                delta_notional_usd=signed,
                risk_usd=plan.one_r_usd,
                slippage_usd=plan.slippage_est_usd,
                trade_id=trade_id,
                entry_fee_usd=fee,
            )
            if opened is None:
                self.positions.pop(cand.instrument, None)
                logger.warning("OPTIONS PAPER fill rolled back: risk manager rejected %s", cand.instrument)
                return None
        if self._lifecycle is not None:
            self._lifecycle.emit(
                "SIGNAL_LINKED", trade_id, event_ts_ms=int(fill.ts_ms),
                symbol=cand.currency, instrument=cand.instrument,
                instrument_type="OPTIONS", side="buy", size=float(plan.quantity),
                entry_price=plan.fill_px_usd, entry_ts_ms=int(fill.ts_ms),
                score=conviction_score, bias=bias,
            )
            self._lifecycle.emit(
                "SUBMITTED", trade_id, event_ts_ms=int(fill.ts_ms),
                symbol=cand.currency, instrument=cand.instrument,
                instrument_type="OPTIONS", side="buy", size=float(plan.quantity),
                entry_price=plan.fill_px_usd, order_id=rec.client_id,
            )
            self._lifecycle.emit(
                "FILLED", trade_id, event_ts_ms=int(fill.ts_ms), fill_sequence=1,
                symbol=cand.currency, instrument=cand.instrument,
                instrument_type="OPTIONS", side="buy", size=float(plan.quantity),
                fill_price=plan.fill_px_usd, fill_ts_ms=int(fill.ts_ms),
                entry_fee_usd=fee, order_id=rec.client_id,
            )
            self._lifecycle.emit(
                "OPENED", trade_id, event_ts_ms=int(fill.ts_ms),
                symbol=cand.currency, instrument=cand.instrument,
                instrument_type="OPTIONS", side="buy", size=float(plan.quantity),
                entry_price=plan.fill_px_usd, entry_ts_ms=int(fill.ts_ms),
                fill_ts_ms=int(fill.ts_ms), entry_fee_usd=fee,
                risk_usd=plan.one_r_usd, bias=bias,
            )
        self._log_row({
            "timestamp": _iso(fill.ts_ms),
            "asset": cand.currency,
            "instrument": cand.instrument,
            "right": cand.right,
            "bias": bias,
            "quantity": plan.quantity,
            "fill_px_coin": plan.fill_px_coin,
            "fill_px_usd": plan.fill_px_usd,
            "premium_usd": plan.premium_usd,
            "fee_usd": fee,
            "spread_pct": cand.spread_pct,
            "stop_px_usd": plan.stop_px_usd,
            "target_px_usd": plan.target_px_usd,
            "one_r_usd": plan.one_r_usd,
            "bid": cand.bid_coin,
            "ask": cand.ask_coin,
            "paper_id": rec.client_id,
            "venue_order_sent": False,
            "action": "ENTER",
            "reason": "PAPER_FILL_ASK",
        })
        logger.info(
            "OPTIONS PAPER ENTER %s %s qty=%d premium=%.2f 1R=%.2f (NOT sent to venue)",
            cand.right, cand.instrument, plan.quantity, plan.premium_usd, plan.one_r_usd,
        )
        return fill

    def poll_exits(
        self,
        chain: Optional[OptionsChainSnapshot],
        chain_status: DataStatus,
        current_bias: str,
        gex_valid: bool,
        kill_active: bool,
    ) -> List[Dict[str, Any]]:
        exits: List[Dict[str, Any]] = []
        for inst, pos in list(self.positions.items()):
            reason = self._exit_reason(
                pos, chain, chain_status, current_bias, gex_valid, kill_active
            )
            if reason is None:
                continue
            closed = self._exit_position(pos, chain, reason)
            if closed:
                exits.append(closed)
        return exits

    def close_all(self, reason: OptionExitReason = OptionExitReason.KILL_SWITCH) -> List[Dict[str, Any]]:
        chain, st = self._deribit.get_options_chain(self._asset.options_currency)
        out = []
        for pos in list(self.positions.values()):
            closed = self._exit_position(pos, chain if st == DataStatus.VALID else None, reason)
            if closed:
                out.append(closed)
        return out

    def _exit_reason(
        self,
        pos: OptionPaperPosition,
        chain: Optional[OptionsChainSnapshot],
        chain_status: DataStatus,
        current_bias: str,
        gex_valid: bool,
        kill_active: bool,
    ) -> Optional[OptionExitReason]:
        if kill_active:
            return OptionExitReason.KILL_SWITCH
        if not gex_valid:
            return OptionExitReason.SIGNAL_INVALIDATION
        expected = "BULLISH" if pos.right == "call" else "BEARISH"
        if current_bias != expected:
            return OptionExitReason.SIGNAL_INVALIDATION

        quote = None
        if chain is not None and chain_status == DataStatus.VALID:
            quote = chain.strikes.get(pos.instrument)

        if quote is None or quote.bid <= 0 or quote.ask <= 0:
            return OptionExitReason.LIQUIDITY_FAILURE
        spread = (quote.ask - quote.bid) / quote.bid * 100.0 if quote.bid > 0 else 999.0
        if spread > self._opt_cfg.max_spread_pct:
            return OptionExitReason.LIQUIDITY_FAILURE
        if quote.hours_to_expiry < self._opt_cfg.time_exit_hours:
            return OptionExitReason.EXPIRY_TIME_RISK

        mark_coin = quote.mark if quote.mark > 0 else (quote.bid + quote.ask) / 2.0
        per_contract_mark = mark_coin * quote.underlying
        if per_contract_mark <= pos.stop_px_usd:
            return OptionExitReason.STOP_LOSS
        if per_contract_mark >= pos.target_px_usd:
            return OptionExitReason.TARGET_1_5R
        return None

    def _exit_position(
        self,
        pos: OptionPaperPosition,
        chain: Optional[OptionsChainSnapshot],
        reason: OptionExitReason,
    ) -> Optional[Dict[str, Any]]:
        self._assert_no_real_orders()
        quote = chain.strikes.get(pos.instrument) if chain is not None else None
        under = quote.underlying if quote and quote.underlying > 0 else 0.0
        bid_coin = quote.bid if quote else 0.0
        ask_coin = quote.ask if quote else 0.0
        if bid_coin <= 0 or under <= 0:
            # Fail-closed liquidity exit: mark remaining value zero, still no venue order
            exit_coin = 0.0
            exit_usd = 0.0
            bid_usd = 0.0
            ask_usd = 0.0
        else:
            exit_coin = bid_coin
            exit_usd = bid_coin * under
            bid_usd = bid_coin * under
            ask_usd = ask_coin * under
        qty = pos.quantity
        mult = self._asset.contract_multiplier or 1.0
        proceeds = exit_usd * qty * mult
        exit_fee = option_fee_usd(under or 1.0, qty, mult, proceeds, self._opt_cfg) if proceeds > 0 else 0.0
        slip = slippage_usd(proceeds, self._opt_cfg) if proceeds > 0 else 0.0
        fees = pos.fee_usd + exit_fee + slip
        pnl = proceeds - pos.premium_usd - fees
        r_mult = r_multiple(pos.premium_usd, proceeds, fees, pos.one_r_usd)
        rec = self._paper.place(
            symbol=pos.instrument,
            side="sell",
            amount=float(qty),
            price=exit_usd if exit_usd > 0 else pos.fill_px_usd,
            order_type="market",
            post_only=False,
            bid=bid_usd if bid_usd > 0 else None,
            ask=ask_usd if ask_usd > 0 else None,
            fill_now=True,
        )
        if bid_usd <= 0:
            rec.status.name  # keep record; may be REJECTED — still close locally
        self.positions.pop(pos.instrument, None)
        if self._risk_mgr is not None:
            self._risk_mgr.close_position(pos.instrument, exit_usd, fee_usd=fees)
        exit_ts = int(_now_ms())
        if self._lifecycle is not None:
            source = "PAPER_BROKER_FILL" if bid_usd > 0 and rec.status.name == "FILLED" else "UNAVAILABLE"
            self._lifecycle.emit(
                "CLOSED", pos.trade_id, event_ts_ms=exit_ts,
                symbol=pos.currency, instrument=pos.instrument,
                instrument_type="OPTIONS", side=pos.side, size=float(qty),
                entry_price=pos.fill_px_usd,
                exit_price=exit_usd if source == "PAPER_BROKER_FILL" else None,
                entry_ts_ms=int(pos.opened_ms), fill_ts_ms=int(pos.opened_ms),
                exit_ts_ms=exit_ts, exit_reason=reason.value,
                exit_price_source=source,
                gross_pnl_usd=proceeds - pos.premium_usd,
                entry_fee_usd=pos.fee_usd, exit_fee_usd=exit_fee,
                slippage_usd=slip, total_cost_usd=fees,
                net_pnl_usd=pnl, risk_usd=pos.one_r_usd,
                r_multiple=r_mult,
            )
        row = {
            "timestamp": _iso(),
            "asset": pos.currency,
            "instrument": pos.instrument,
            "right": pos.right,
            "bias": pos.bias_at_entry,
            "quantity": qty,
            "fill_px_coin": exit_coin,
            "fill_px_usd": exit_usd,
            "premium_usd": pos.premium_usd,
            "fee_usd": fees,
            "spread_pct": pos.spread_pct,
            "stop_px_usd": pos.stop_px_usd,
            "target_px_usd": pos.target_px_usd,
            "one_r_usd": pos.one_r_usd,
            "bid": bid_coin,
            "ask": ask_coin,
            "paper_id": rec.client_id,
            "venue_order_sent": False,
            "action": "EXIT",
            "reason": reason.value,
            "pnl_usd": pnl,
            "r_multiple": r_mult,
        }
        self.closed.append(row)
        self._log_row(row)
        logger.info(
            "OPTIONS PAPER EXIT %s reason=%s pnl=%.2f R=%.2f (NOT sent to venue)",
            pos.instrument, reason.value, pnl, r_mult,
        )
        return row

    def _log_row(self, row: Dict[str, Any]) -> None:
        clean = {k: row.get(k, "") for k in OPTION_TRADE_FIELDS}
        with self._trades_path.open("a", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=OPTION_TRADE_FIELDS).writerow(clean)
