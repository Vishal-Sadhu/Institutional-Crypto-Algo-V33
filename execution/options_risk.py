"""
Option premium risk and 1R for long options.

This is NOT the futures formula:
  futures size = risk_usd / |entry - stop|
  futures 1R   = |entry - stop| * size  (stop from 1.5% ATR + GEX flip)

Long-option 1R:
  stop_px   = fill_px * (1 - stop_premium_frac)
  1R_usd    = (fill_px - stop_px) * underlying * qty * multiplier
              + entry_fee + estimated_exit_fee + slippage
  target_px = fill_px + target_r * (fill_px - stop_px)

Max theoretical loss on a long option is the premium paid, but 1R uses the
configured stop fraction so stop-loss is distinct from hold-to-zero.
"""
from __future__ import annotations

from typing import List, Optional

from config.settings import OptionsExecutionConfig, RiskConfig
from execution.options_types import OptionCandidate, OptionPaperPosition, OptionRiskPlan
from risk.risk_manager import LIVE_TARGET_R


def option_fee_usd(
    underlying: float,
    quantity: int,
    multiplier: float,
    premium_usd: float,
    cfg: OptionsExecutionConfig,
) -> float:
    notional = abs(underlying) * quantity * multiplier
    raw = notional * (cfg.taker_fee_pct_of_underlying / 100.0)
    cap = abs(premium_usd) * (cfg.fee_cap_pct_of_premium / 100.0)
    if cap <= 0:
        return raw
    return min(raw, cap)


def slippage_usd(premium_usd: float, cfg: OptionsExecutionConfig) -> float:
    return abs(premium_usd) * (cfg.slippage_bps / 10_000.0)


def plan_long_option(
    cand: OptionCandidate,
    *,
    equity: float,
    risk_cfg: RiskConfig,
    opt_cfg: OptionsExecutionConfig,
    conviction_score: float,
    liquidity_score: float,
    open_premium_usd: float,
    multiplier: float = 1.0,
    existing_positions: int = 0,
    risk_budget_override: Optional[float] = None,
    force_quantity: Optional[int] = None,
    skip_max_positions: bool = False,
) -> OptionRiskPlan:
    fill_coin = cand.ask_coin
    fill_usd = cand.ask_usd
    under = cand.strike.underlying
    stop_coin = fill_coin * (1.0 - opt_cfg.stop_premium_frac)
    target_r = opt_cfg.target_r if opt_cfg.target_r > 0 else LIVE_TARGET_R
    target_coin = fill_coin + target_r * (fill_coin - stop_coin)

    empty = OptionRiskPlan(
        instrument=cand.instrument,
        currency=cand.currency,
        right=cand.right,
        quantity=0,
        multiplier=multiplier,
        fill_px_coin=fill_coin,
        fill_px_usd=fill_usd,
        premium_usd=0.0,
        entry_fee_usd=0.0,
        exit_fee_est_usd=0.0,
        slippage_est_usd=0.0,
        one_r_usd=0.0,
        stop_px_coin=stop_coin,
        stop_px_usd=stop_coin * under,
        target_px_coin=target_coin,
        target_px_usd=target_coin * under,
        max_planned_loss_usd=0.0,
        account_risk_pct=0.0,
        delta_notional_usd=0.0,
        signed_delta_notional_usd=0.0,
        allowed=False,
    )
    if (not skip_max_positions) and existing_positions >= risk_cfg.max_concurrent_positions:
        empty.block_reason = "MAX_POSITIONS"
        return empty
    if fill_coin <= 0 or fill_usd <= 0 or under <= 0:
        empty.block_reason = "NO_FILL_QUOTE"
        return empty
    if equity <= 0:
        empty.block_reason = "NO_EQUITY"
        return empty

    base_risk_pct = max(0.005, min(0.010, risk_cfg.risk_per_trade_pct / 100.0))
    conv = max(0.5, min(1.0, (conviction_score - 60.0) / 40.0))
    liq = max(0.6, min(1.0, liquidity_score / 100.0))
    risk_budget = (
        risk_budget_override
        if risk_budget_override is not None
        else equity * base_risk_pct * conv * liq
    )

    def costs_for(qty: int) -> OptionRiskPlan:
        premium = fill_usd * qty * multiplier
        entry_fee = option_fee_usd(under, qty, multiplier, premium, opt_cfg)
        # Conservative: exit remaining value near stop
        remain = stop_coin * under * qty * multiplier
        exit_fee = option_fee_usd(under, qty, multiplier, remain, opt_cfg)
        slip = slippage_usd(premium, opt_cfg) + slippage_usd(remain, opt_cfg)
        risk_per = (fill_coin - stop_coin) * under * qty * multiplier
        one_r = risk_per + entry_fee + exit_fee + slip
        delta_notional = cand.delta * under * qty * multiplier
        return OptionRiskPlan(
            instrument=cand.instrument,
            currency=cand.currency,
            right=cand.right,
            quantity=qty,
            multiplier=multiplier,
            fill_px_coin=fill_coin,
            fill_px_usd=fill_usd,
            premium_usd=premium,
            entry_fee_usd=entry_fee,
            exit_fee_est_usd=exit_fee,
            slippage_est_usd=slip,
            one_r_usd=one_r,
            stop_px_coin=stop_coin,
            stop_px_usd=stop_coin * under,
            target_px_coin=target_coin,
            target_px_usd=target_coin * under,
            max_planned_loss_usd=one_r,
            account_risk_pct=(one_r / equity) * 100.0 if equity else 0.0,
            delta_notional_usd=abs(delta_notional),
            signed_delta_notional_usd=delta_notional,
            allowed=True,
        )

    if force_quantity is not None:
        qty = int(force_quantity)
        if qty <= 0:
            empty.block_reason = "FORCE_QTY_ZERO"
            return empty
        plan = costs_for(qty)
        if plan.premium_usd > equity * (opt_cfg.max_premium_alloc_pct / 100.0):
            plan.allowed = False
            plan.block_reason = "PREMIUM_ALLOC_CAP"
            return plan
        if open_premium_usd + plan.premium_usd > equity * (opt_cfg.max_open_premium_pct / 100.0):
            plan.allowed = False
            plan.block_reason = "OPEN_PREMIUM_CAP"
            return plan
        if plan.delta_notional_usd > equity * (opt_cfg.delta_notional_cap_pct / 100.0):
            plan.allowed = False
            plan.block_reason = "DELTA_NOTIONAL_CAP"
            return plan
        if plan.one_r_usd > risk_budget + 1e-9:
            plan.allowed = False
            plan.block_reason = "SIZE_EXCEEDS_RISK_BUDGET"
            return plan
        plan.allowed = True
        plan.block_reason = ""
        return plan

    # Max qty from 1R budget, premium cap, 20% delta-notional cap
    qty = 1
    last_ok = None
    while True:
        plan = costs_for(qty)
        if plan.one_r_usd > risk_budget + 1e-9:
            if qty == 1:
                min_lot_cap = equity * (opt_cfg.min_lot_max_risk_pct / 100.0)
                if plan.one_r_usd <= min_lot_cap + 1e-9:
                    if plan.premium_usd <= equity * (opt_cfg.max_premium_alloc_pct / 100.0) \
                            and open_premium_usd + plan.premium_usd <= equity * (opt_cfg.max_open_premium_pct / 100.0) \
                            and plan.delta_notional_usd <= equity * (opt_cfg.delta_notional_cap_pct / 100.0):
                        plan.block_reason = ""
                        plan.allowed = True
                        last_ok = plan
                break
            break
        if plan.premium_usd > equity * (opt_cfg.max_premium_alloc_pct / 100.0):
            plan.allowed = False
            plan.block_reason = "PREMIUM_ALLOC_CAP"
            break
        if open_premium_usd + plan.premium_usd > equity * (opt_cfg.max_open_premium_pct / 100.0):
            plan.allowed = False
            plan.block_reason = "OPEN_PREMIUM_CAP"
            break
        if plan.delta_notional_usd > equity * (opt_cfg.delta_notional_cap_pct / 100.0):
            plan.allowed = False
            plan.block_reason = "DELTA_NOTIONAL_CAP"
            break
        last_ok = plan
        qty += 1
        if qty > 10_000:
            break

    if last_ok is None:
        # Even 1 contract exceeds budget
        one = costs_for(1)
        one.allowed = False
        one.block_reason = one.block_reason or "SIZE_EXCEEDS_RISK_BUDGET"
        return one
    return last_ok


def mark_to_market_usd(mark_coin: float, underlying: float, qty: int, multiplier: float) -> float:
    return max(0.0, mark_coin) * underlying * qty * multiplier


def r_multiple(entry_premium_usd: float, exit_value_usd: float, fees: float, one_r: float) -> float:
    pnl = exit_value_usd - entry_premium_usd - fees
    if one_r <= 1e-12:
        return 0.0
    return pnl / one_r


def open_premium_sum(positions: List[OptionPaperPosition]) -> float:
    return sum(p.premium_usd for p in positions)
