"""
Independent futures + options evaluation and portfolio allocation.

Architecture:
  SIGNAL (frozen V3.2 gates already passed)
    → evaluate FUTURES candidate independently
    → evaluate OPTIONS candidate independently
    → apply portfolio-level 1R, slot, daily, cooldown, drawdown, exposure limits
    → approve NO_TRADE | FUTURES_ONLY | OPTIONS_ONLY | FUTURES_AND_OPTIONS

Futures and options of the same underlying share one per-trade 1R budget and
a combined signed-delta exposure cap. They are not two full independent bets.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

from config.execution_mode import ExecutionMode
from config.settings import Settings
from execution.futures_candidate import FuturesCandidate
from execution.options_risk import plan_long_option
from execution.options_types import DualOutcome, OptionCandidate, OptionRiskPlan
from risk.risk_manager import RiskManager

logger = logging.getLogger(__name__)

MIN_FUTURES_SCALE = 0.25


@dataclass
class DualPlan:
    outcome: DualOutcome
    reason: str
    futures: Optional[FuturesCandidate] = None
    options_cand: Optional[OptionCandidate] = None
    options_plan: Optional[OptionRiskPlan] = None
    options_reason: str = ""
    futures_approved: bool = False
    options_approved: bool = False
    combined_risk_usd: float = 0.0
    open_risk_usd: float = 0.0
    signal_budget_usd: float = 0.0
    remaining_portfolio_1r: float = 0.0
    combined_signed_delta_usd: float = 0.0
    exposure_cap_usd: float = 0.0
    remaining_slots: int = 0
    futures_scaled: bool = False
    options_scaled: bool = False
    notes: list = field(default_factory=list)

    @property
    def any_approved(self) -> bool:
        return self.futures_approved or self.options_approved


def _exposure_scale_k(open_s: float, other_s: float, fut_s: float, cap: float) -> float:
    """Largest k in [0, 1] such that abs(open + other + k * fut) <= cap."""
    base = open_s + other_s
    if abs(fut_s) < 1e-12:
        return 1.0 if abs(base) <= cap + 1e-9 else 0.0
    if fut_s > 0:
        k_hi = (cap - base) / fut_s
        k_lo = (-cap - base) / fut_s
    else:
        k_hi = (-cap - base) / fut_s
        k_lo = (cap - base) / fut_s
    lo, hi = (k_lo, k_hi) if k_lo <= k_hi else (k_hi, k_lo)
    k = min(1.0, hi)
    if k < max(0.0, lo) - 1e-12:
        return 0.0
    return max(0.0, k)


def _prefer_futures(fut_q: float, opt_q: float) -> bool:
    return fut_q >= opt_q


def _outcome(fut_ok: bool, opt_ok: bool) -> DualOutcome:
    if fut_ok and opt_ok:
        return DualOutcome.FUTURES_AND_OPTIONS
    if fut_ok:
        return DualOutcome.FUTURES_ONLY
    if opt_ok:
        return DualOutcome.OPTIONS_ONLY
    return DualOutcome.NO_TRADE


def plan_dual_execution(
    *,
    risk: RiskManager,
    settings: Settings,
    asset: str,
    bias: str,
    futures: Optional[FuturesCandidate],
    options_cand: Optional[OptionCandidate],
    options_plan: Optional[OptionRiskPlan],
    options_reason: str,
    conviction_score: float,
    liquidity_score: float,
    atr_pct: float,
    mode: str = "BOTH",
) -> DualPlan:
    """
    Portfolio formulas (existing limits, not new strategy):

      remaining_portfolio_1R = max_positions × risk_per_trade_pct × equity − open_1R
      preferred_signal_1R    = conviction_scaled_risk_usd  (same 0.75% × conv × vol × liq)
      combined_1R            = futures_1R + options_1R + open_1R
      signed_exposure(U)     = Σ futures ±notional + Σ option delta×S×qty
      |signed_exposure(U)|  ≤ 20% × equity

    Both legs of one signal first try to fit preferred_signal_1R. If the integer
    option lot cannot, futures are scaled so combined_1R stays within
    remaining_portfolio_1R (hard cap). If still over, keep the higher-quality
    leg (futures liquidity vs option rank; tie → futures).
    """
    notes = []
    mode = (mode or "BOTH").upper()
    want_f = mode in ("BOTH", "FUTURES")
    want_o = mode in ("BOTH", "OPTIONS")
    if settings.execution_mode is ExecutionMode.LIVE:
        want_o = False
        notes.append("OPTIONS_LIVE_NOT_IMPLEMENTED")

    fut = futures if (want_f and futures is not None and futures.approved) else None
    opt_plan = options_plan if (
        want_o and options_cand is not None and options_plan is not None and options_plan.allowed
    ) else None
    opt_cand = options_cand if opt_plan is not None else None
    opt_why = options_reason or ""
    if want_o and opt_plan is None:
        notes.append(f"OPTIONS_REJECT:{opt_why or 'NONE'}")
    if want_f and (futures is None or not futures.approved):
        notes.append(f"FUTURES_REJECT:{(futures.reason if futures else 'NONE')}")

    slots = risk.remaining_slots()
    daily_left = risk.remaining_daily_trades(asset)
    open_risk = risk.open_risk_usd()
    remaining_1r = risk.remaining_risk_usd()
    signal_budget = min(
        remaining_1r,
        risk.conviction_scaled_risk_usd(
            conviction_score=conviction_score,
            atr_pct=atr_pct,
            liquidity_score=liquidity_score,
        ),
    )
    cap = risk.exposure_cap_usd()
    open_signed = risk.signed_delta_notional(asset)

    plan = DualPlan(
        outcome=DualOutcome.NO_TRADE,
        reason="",
        futures=futures,
        options_cand=opt_cand,
        options_plan=opt_plan,
        options_reason=opt_why,
        open_risk_usd=open_risk,
        signal_budget_usd=signal_budget,
        remaining_portfolio_1r=remaining_1r,
        combined_signed_delta_usd=open_signed,
        exposure_cap_usd=cap,
        remaining_slots=slots,
        notes=notes,
    )

    ok, why = risk.can_open_position(asset)
    if not ok and "MAX_POSITIONS" not in why:
        plan.reason = why
        return plan
    if risk.current_drawdown_pct >= settings.risk.max_drawdown_pct / 100.0:
        plan.reason = (
            f"DRAWDOWN_LIMIT: {risk.current_drawdown_pct*100:.2f}% "
            f">= {settings.risk.max_drawdown_pct}%"
        )
        return plan
    if slots <= 0 or daily_left <= 0:
        plan.reason = (
            f"NO_CAPACITY slots={slots} daily_left={daily_left}"
        )
        return plan
    if fut is None and opt_plan is None:
        plan.reason = "; ".join(notes) or "NO_ELIGIBLE_CANDIDATE"
        return plan

    n_want = int(fut is not None) + int(opt_plan is not None)
    capacity = min(slots, daily_left, n_want)
    if capacity <= 0:
        plan.reason = "NO_CAPACITY"
        return plan
    if capacity == 1 and n_want == 2:
        fq = fut.quality if fut else -1.0
        oq = opt_cand.rank_score if opt_cand else -1.0
        if _prefer_futures(fq, oq):
            notes.append("SLOT_OR_DAILY_CAP: prefer futures")
            opt_plan = None
            opt_cand = None
        else:
            notes.append("SLOT_OR_DAILY_CAP: prefer options")
            fut = None

    def _finalize(f: Optional[FuturesCandidate], o_plan: Optional[OptionRiskPlan],
                  o_cand: Optional[OptionCandidate], reason: str) -> DualPlan:
        f_ok = f is not None and f.approved and f.size > 0 and f.risk_usd > 0
        o_ok = o_plan is not None and o_plan.allowed and o_plan.quantity > 0
        f_risk = f.risk_usd if f_ok else 0.0
        o_risk = o_plan.one_r_usd if o_ok else 0.0
        f_s = f.signed_delta_usd if f_ok else 0.0
        o_s = o_plan.signed_delta_notional_usd if o_ok else 0.0
        combined_new = f_risk + o_risk
        signed = open_signed + f_s + o_s
        if combined_new > remaining_1r + 1e-6:
            reason = f"RISK_BUDGET_EXCEEDED combined_new={combined_new:.2f}>{remaining_1r:.2f}"
            f_ok = False
            o_ok = False
        if (f_ok or o_ok) and abs(signed) > cap + 1e-6:
            reason = f"EXPOSURE_CAP |signed|={abs(signed):.2f}>{cap:.2f}"
            f_ok = False
            o_ok = False
        plan.futures = f if f_ok else (f if f is not None else futures)
        plan.options_plan = o_plan if o_ok else None
        plan.options_cand = o_cand if o_ok else None
        plan.futures_approved = f_ok
        plan.options_approved = o_ok
        plan.combined_risk_usd = open_risk + (f.risk_usd if f_ok else 0.0) + (o_plan.one_r_usd if o_ok else 0.0)
        plan.combined_signed_delta_usd = open_signed + (f.signed_delta_usd if f_ok else 0.0) + (
            o_plan.signed_delta_notional_usd if o_ok else 0.0
        )
        plan.futures_scaled = bool(f_ok and f is not None and f.scaled)
        plan.options_scaled = bool(o_ok and o_plan is not None and getattr(o_plan, "_scaled", False))
        plan.outcome = _outcome(f_ok, o_ok)
        plan.reason = reason if plan.outcome is DualOutcome.NO_TRADE else (
            f"{plan.outcome.value} {reason}".strip()
        )
        plan.notes = notes
        return plan

    work_f = fut
    work_o = opt_plan
    work_c = opt_cand

    def _fits(f: Optional[FuturesCandidate], o: Optional[OptionRiskPlan], budget: float) -> bool:
        f_ok = f is not None and f.approved
        o_ok = o is not None and o.allowed
        f_risk = f.risk_usd if f_ok else 0.0
        o_risk = o.one_r_usd if o_ok else 0.0
        if f_risk + o_risk > budget + 1e-6:
            return False
        f_s = f.signed_delta_usd if f_ok else 0.0
        o_s = o.signed_delta_notional_usd if o_ok else 0.0
        if abs(open_signed + f_s + o_s) > cap + 1e-6:
            return False
        return True

    def _copy_fut(src: FuturesCandidate) -> FuturesCandidate:
        return FuturesCandidate(**{**src.__dict__})

    if work_f is not None and work_o is not None and _fits(work_f, work_o, signal_budget):
        return _finalize(work_f, work_o, work_c, "BOTH_UNSCALED")

    if work_f is not None and work_o is not None:
        o_risk = work_o.one_r_usd
        preferred_room = signal_budget - o_risk
        hard_room = remaining_1r - o_risk
        room_risk = preferred_room if preferred_room > 0 else hard_room
        k_risk = (room_risk / work_f.risk_usd) if work_f.risk_usd > 1e-12 else 0.0
        k_exp = _exposure_scale_k(open_signed, work_o.signed_delta_notional_usd,
                                  work_f.signed_delta_usd, cap)
        k = min(1.0, k_risk, k_exp)
        if k >= MIN_FUTURES_SCALE and room_risk > 0:
            scaled = _copy_fut(work_f)
            scaled.scale(k)
            if _fits(scaled, work_o, remaining_1r):
                notes.append(f"FUTURES_SCALED_FOR_PORTFOLIO k={k:.4f}")
                return _finalize(scaled, work_o, work_c, "BOTH_FUTURES_SCALED")

        if work_o.quantity > 1 and work_c is not None:
            for qty in range(work_o.quantity - 1, 0, -1):
                reduced = plan_long_option(
                    work_c,
                    equity=risk._daily_pnl.current_equity,
                    risk_cfg=settings.risk,
                    opt_cfg=settings.options_execution,
                    conviction_score=conviction_score,
                    liquidity_score=liquidity_score,
                    open_premium_usd=0.0,
                    multiplier=work_o.multiplier,
                    existing_positions=0,
                    skip_max_positions=True,
                    force_quantity=qty,
                    risk_budget_override=remaining_1r,
                )
                if not reduced.allowed:
                    continue
                setattr(reduced, "_scaled", True)
                if _fits(work_f, reduced, remaining_1r):
                    notes.append(f"OPTIONS_QTY_REDUCED {work_o.quantity}->{qty}")
                    return _finalize(work_f, reduced, work_c, "BOTH_OPTIONS_SCALED")
                k_risk = ((remaining_1r - reduced.one_r_usd) / work_f.risk_usd
                          if work_f.risk_usd > 1e-12 else 0.0)
                k_exp = _exposure_scale_k(
                    open_signed, reduced.signed_delta_notional_usd,
                    work_f.signed_delta_usd, cap,
                )
                k = min(1.0, k_risk, k_exp)
                if k >= MIN_FUTURES_SCALE:
                    scaled = _copy_fut(work_f)
                    scaled.scale(k)
                    if _fits(scaled, reduced, remaining_1r):
                        notes.append(f"BOTH_SCALED k={k:.4f} qty={qty}")
                        return _finalize(scaled, reduced, work_c, "BOTH_SCALED")

        fq = work_f.quality
        oq = work_c.rank_score if work_c else 0.0
        if _prefer_futures(fq, oq):
            notes.append(f"RANK_DROP_OPTIONS fut_q={fq:.1f} opt_q={oq:.1f}")
            work_o = None
            work_c = None
        else:
            notes.append(f"RANK_DROP_FUTURES fut_q={fq:.1f} opt_q={oq:.1f}")
            work_f = None

    if work_f is not None and work_o is None:
        if _fits(work_f, None, remaining_1r):
            return _finalize(work_f, None, None, "FUTURES_ONLY")
        k_risk = (remaining_1r / work_f.risk_usd) if work_f.risk_usd > 1e-12 else 0.0
        k_exp = _exposure_scale_k(open_signed, 0.0, work_f.signed_delta_usd, cap)
        k = min(1.0, k_risk, k_exp)
        if k >= MIN_FUTURES_SCALE:
            scaled = _copy_fut(work_f)
            scaled.scale(k)
            if _fits(scaled, None, remaining_1r):
                notes.append(f"FUTURES_ONLY_SCALED k={k:.4f}")
                return _finalize(scaled, None, None, "FUTURES_ONLY_SCALED")
        return _finalize(None, None, None, "FUTURES_FAILS_PORTFOLIO")

    if work_o is not None and work_f is None:
        if _fits(None, work_o, remaining_1r):
            return _finalize(None, work_o, work_c, "OPTIONS_ONLY")
        if work_c is not None and work_o.quantity > 1:
            for qty in range(work_o.quantity - 1, 0, -1):
                reduced = plan_long_option(
                    work_c,
                    equity=risk._daily_pnl.current_equity,
                    risk_cfg=settings.risk,
                    opt_cfg=settings.options_execution,
                    conviction_score=conviction_score,
                    liquidity_score=liquidity_score,
                    open_premium_usd=0.0,
                    multiplier=work_o.multiplier,
                    existing_positions=0,
                    skip_max_positions=True,
                    force_quantity=qty,
                    risk_budget_override=remaining_1r,
                )
                if reduced.allowed and _fits(None, reduced, remaining_1r):
                    setattr(reduced, "_scaled", True)
                    notes.append(f"OPTIONS_ONLY_QTY {work_o.quantity}->{qty}")
                    return _finalize(None, reduced, work_c, "OPTIONS_ONLY_SCALED")
        return _finalize(None, None, None, "OPTIONS_FAILS_PORTFOLIO")

    return _finalize(None, None, None, "; ".join(notes) or "NO_TRADE")
