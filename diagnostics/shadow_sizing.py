"""SHADOW futures sizing decomposition. Does not change qty, risk %, or caps.

Mirrors the arithmetic in RiskManager.compute_position_size for observability.
Does not import InstitutionalScorer, Wave keys, or execution (callers pass
already-computed TradeRequest / TradeResult).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from diagnostics.journal import SIZING_FIELDS, DiagnosticJournal
from diagnostics.types import now_ms, snapshot_base
from risk.risk_manager import LIVE_ATR_PROXY_FRACTION

logger = logging.getLogger(__name__)

NOTIONAL_CAP_FRAC = 0.20  # same literal as compute_position_size (not a new cap)
HIGH_CONVICTION_STATUS = "HIGH_CONVICTION_SIZE_ESCALATION_UNRESOLVED"
BOOK_CAPACITY_STATUS = "BOOK_CAPACITY_UNRESOLVED"
AVAILABLE_CAPITAL_STATUS = "AVAILABLE_CAPITAL_CONTRACT_MISSING"
REMAINING_NOT_BOUND = "REMAINING_OPEN_RISK_NOT_BOUND"
ATR_PROXY_CONSTANT = "ATR_PROXY_CONSTANT_EFFECT"
ATR_PROXY_NOT_TRUE = "ATR_PROXY_NOT_TRUE_ATR"

_DEFAULT_DATASETS = Path(__file__).resolve().parent.parent / "datasets"


def declared_risk_pct(risk_per_trade_pct: float) -> float:
    """Same clamp as compute_position_size: 0.5%–1.0%."""
    return max(0.005, min(0.010, float(risk_per_trade_pct) / 100.0)) * 100.0


def conviction_factor(conviction_score: float) -> float:
    """Same formula as compute_position_size. Does not change production."""
    return max(0.5, min(1.0, 0.5 + (float(conviction_score) - 60.0) / 40.0))


def vol_factor(atr_pct: float) -> float:
    """Same formula as compute_position_size. Does not change production."""
    return max(0.5, min(1.0, 1.0 - max(0.0, float(atr_pct) - 0.5) / 3.0))


def liquidity_factor(liquidity_score: float) -> float:
    """Same formula as compute_position_size. Does not change production."""
    return max(0.6, min(1.0, float(liquidity_score) / 100.0))


def _near(a: float, b: float, rel: float = 1e-9) -> bool:
    return abs(a - b) <= max(rel, rel * max(abs(a), abs(b), 1.0))


def decompose_incumbent_sizing(
    *,
    equity: float,
    risk_per_trade_pct: float,
    entry_price: float,
    stop_price: float,
    conviction_score: float,
    atr_pct: float,
    liquidity_score: float,
) -> Dict[str, Any]:
    """Reproduce compute_position_size internals without calling it (no qty write)."""
    out: Dict[str, Any] = {
        "current_paper_equity": equity,
        "declared_risk_pct": "",
        "raw_1r_usd": "",
        "stop_distance_usd": "",
        "stop_distance_pct": "",
        "raw_risk_qty": "",
        "raw_risk_notional": "",
        "vol_factor": "",
        "conviction_factor": "",
        "liquidity_factor": "",
        "post_factor_qty": "",
        "post_factor_risk_usd": "",
        "notional_cap_pct": NOTIONAL_CAP_FRAC * 100.0,
        "notional_cap_usd": "",
        "notional_cap_qty": "",
        "rm_qty": "",
        "rm_notional": "",
        "rm_risk_usd": "",
        "notional_cap_bound": False,
        "sizing_block": "",
        "atr_effect_status": "",
    }
    if entry_price <= 0 or stop_price <= 0 or entry_price == stop_price or equity <= 0:
        out["sizing_block"] = "INVALID_PRICES_OR_EQUITY"
        return out
    stop_dist = abs(entry_price - stop_price)
    stop_pct = stop_dist / entry_price * 100.0
    out["stop_distance_usd"] = stop_dist
    out["stop_distance_pct"] = stop_pct
    if stop_pct > 10.0:
        out["sizing_block"] = "STOP_TOO_WIDE"
        return out
    base_frac = max(0.005, min(0.010, float(risk_per_trade_pct) / 100.0))
    conv = conviction_factor(conviction_score)
    vol = vol_factor(atr_pct)
    liq = liquidity_factor(liquidity_score)
    raw_1r = equity * base_frac
    post_frac = base_frac * conv * vol * liq
    post_risk = equity * post_frac
    raw_qty = raw_1r / stop_dist
    post_qty = post_risk / stop_dist
    cap_usd = equity * NOTIONAL_CAP_FRAC
    cap_qty = cap_usd / entry_price
    rm_qty = post_qty
    bound = False
    if post_qty * entry_price > cap_usd:
        rm_qty = cap_qty
        bound = True
    out.update({
        "declared_risk_pct": base_frac * 100.0,
        "raw_1r_usd": raw_1r,
        "raw_risk_qty": raw_qty,
        "raw_risk_notional": raw_qty * entry_price,
        "vol_factor": vol,
        "conviction_factor": conv,
        "liquidity_factor": liq,
        "post_factor_qty": post_qty,
        "post_factor_risk_usd": post_risk,
        "notional_cap_usd": cap_usd,
        "notional_cap_qty": cap_qty,
        "rm_qty": rm_qty,
        "rm_notional": rm_qty * entry_price,
        "rm_risk_usd": rm_qty * stop_dist,
        "notional_cap_bound": bound,
    })
    proxy_pct = LIVE_ATR_PROXY_FRACTION * 100.0
    if abs(float(atr_pct) - proxy_pct) < 1e-9:
        out["atr_effect_status"] = ATR_PROXY_CONSTANT
    else:
        out["atr_effect_status"] = ATR_PROXY_NOT_TRUE
    return out


def classify_binding(
    *,
    decomp: Mapping[str, Any],
    incumbent_qty: Any,
    size_override_applied: bool,
    gate_degraded: bool,
    outcome: str,
    block_reason: str,
    remaining_risk_usd: Any,
    stop_dist: Any,
) -> str:
    reason = (block_reason or "").upper()
    outc = (outcome or "").upper()
    if "EMERGENCY_KILL" in reason or "KILL_SWITCH" in reason:
        return "KILL_BLOCK"
    if "STALE" in reason or "DELTA_TICKER_STALE" in reason or "DELTA_AGE" in reason:
        return "STALE_BLOCK"
    if "MAX_POSITIONS" in reason or "NO_CAPACITY" in reason:
        return "MAX_POSITION_BLOCK"
    if "STOP_TOO_WIDE" in reason or decomp.get("sizing_block") == "STOP_TOO_WIDE":
        return "OTHER_EXISTING_RULE"
    if outc in ("GATE_BLOCKED",) and incumbent_qty in ("", None):
        return "OTHER_EXISTING_RULE"
    if gate_degraded and isinstance(incumbent_qty, float):
        return "OTHER_EXISTING_RULE"
    if size_override_applied:
        return "OTHER_EXISTING_RULE"
    if decomp.get("notional_cap_bound") and isinstance(incumbent_qty, float):
        cap_q = decomp.get("notional_cap_qty")
        if isinstance(cap_q, float) and _near(incumbent_qty, cap_q):
            return "NOTIONAL_CAP_BOUND"
    conv = decomp.get("conviction_factor")
    vol = decomp.get("vol_factor")
    liq = decomp.get("liquidity_factor")
    haircuts = []
    if isinstance(conv, float) and conv < 1.0 - 1e-12:
        haircuts.append("CONVICTION")
    if isinstance(vol, float) and vol < 1.0 - 1e-12:
        haircuts.append("VOL")
    if isinstance(liq, float) and liq < 1.0 - 1e-12:
        haircuts.append("LIQUIDITY")
    if isinstance(incumbent_qty, float):
        post_q = decomp.get("post_factor_qty")
        raw_q = decomp.get("raw_risk_qty")
        if isinstance(post_q, float) and _near(incumbent_qty, post_q):
            if len(haircuts) > 1:
                return "MULTI_FACTOR_COMPOUNDING"
            if haircuts == ["VOL"]:
                return "VOL_FACTOR_BOUND"
            if haircuts == ["CONVICTION"]:
                return "CONVICTION_FACTOR_BOUND"
            if haircuts == ["LIQUIDITY"]:
                return "LIQUIDITY_FACTOR_BOUND"
            if isinstance(raw_q, float) and _near(incumbent_qty, raw_q):
                return "RISK_BUDGET_BOUND"
            return "RISK_BUDGET_BOUND"
    if isinstance(remaining_risk_usd, float) and isinstance(stop_dist, float) and stop_dist > 0:
        rem_qty = remaining_risk_usd / stop_dist
        if isinstance(incumbent_qty, float) and rem_qty + 1e-9 < incumbent_qty:
            return "OPEN_RISK_NOT_BOUND"
    if haircuts:
        return "MULTI_FACTOR_COMPOUNDING"
    return "OTHER_EXISTING_RULE"


def observe_sizing(
    *,
    risk: Any,
    req: Any,
    result: Any,
    ts_ms: Optional[float] = None,
    datasets_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build one SHADOW row. Never mutates risk/req/result/qty."""
    ts = float(ts_ms if ts_ms is not None else now_ms())
    row = snapshot_base(ts)
    equity = float(risk.get_current_equity()) if risk is not None else 0.0
    r_pct = float(getattr(getattr(risk, "_risk", None), "risk_per_trade_pct", 0.75) or 0.75)
    entry = float(getattr(req, "entry_price", 0) or 0)
    stop = float(getattr(req, "stop_price", 0) or 0)
    conv_s = float(getattr(req, "conviction_score", 0) or 0)
    atr_pct = float(getattr(req, "atr_pct", 0) or 0)
    liq_s = float(getattr(req, "liquidity_score", 0) or 0)
    override = float(getattr(req, "size_override", 0) or 0)
    decomp = decompose_incumbent_sizing(
        equity=equity,
        risk_per_trade_pct=r_pct,
        entry_price=entry,
        stop_price=stop,
        conviction_score=conv_s,
        atr_pct=atr_pct,
        liquidity_score=liq_s,
    )
    sizing = getattr(result, "sizing_result", None)
    gate = getattr(result, "gate_result", None)
    outcome = getattr(getattr(result, "outcome", None), "name", "") or ""
    block = str(getattr(result, "block_reason", "") or "")

    post_cap_qty = decomp.get("rm_qty")
    override_applied = bool(
        override > 0
        and isinstance(post_cap_qty, float)
        and override < post_cap_qty - 1e-12
    )

    gate_degraded = bool(gate is not None and getattr(gate, "degraded_mode", False))
    incumbent_qty: Any = ""
    if gate is not None and getattr(gate, "passed", False):
        q = float(getattr(gate, "adjusted_size", 0) or 0)
        if q > 0:
            incumbent_qty = q
    elif sizing is not None and getattr(sizing, "allowed", False):
        q = float(getattr(sizing, "size", 0) or 0)
        if q > 0:
            incumbent_qty = q

    stop_dist = decomp.get("stop_distance_usd")
    open_risk = float(risk.open_risk_usd()) if risk is not None else 0.0
    remaining = float(risk.remaining_risk_usd()) if risk is not None else 0.0
    max_pos = int(getattr(getattr(risk, "_risk", None), "max_concurrent_positions", 0) or 0)
    open_n = int(risk.open_position_count) if risk is not None else 0
    reserved_n = int(risk.pending_reservation_count()) if risk is not None else 0

    remaining_status = REMAINING_NOT_BOUND
    if override_applied:
        remaining_status = "REMAINING_OPEN_RISK_USED_BY_DUAL_PLANNER_ONLY"

    remaining_would_bind = False
    if isinstance(stop_dist, float) and stop_dist > 0 and isinstance(incumbent_qty, float):
        rem_qty = remaining / stop_dist if remaining >= 0 else 0.0
        remaining_would_bind = rem_qty + 1e-9 < incumbent_qty

    eff_risk: Any = ""
    eff_pct: Any = ""
    if isinstance(incumbent_qty, float) and isinstance(stop_dist, float) and equity > 0:
        eff_risk = incumbent_qty * stop_dist
        eff_pct = (eff_risk / equity) * 100.0

    spread: Any = ""
    liq_snap: Any = ""
    if gate is not None:
        sp = getattr(gate, "spread_pct", None)
        if sp not in (None, ""):
            spread = sp
        ls = getattr(gate, "liquidity_score", None)
        if ls not in (None, ""):
            liq_snap = ls

    binding = classify_binding(
        decomp=decomp,
        incumbent_qty=incumbent_qty,
        size_override_applied=override_applied,
        gate_degraded=gate_degraded,
        outcome=outcome,
        block_reason=block,
        remaining_risk_usd=remaining,
        stop_dist=stop_dist,
    )
    if remaining_would_bind and not override_applied and binding not in (
        "KILL_BLOCK", "STALE_BLOCK", "MAX_POSITION_BLOCK",
    ):
        remaining_status = REMAINING_NOT_BOUND

    conv_changed = isinstance(decomp.get("conviction_factor"), float) and decomp["conviction_factor"] < 1.0 - 1e-12
    row.update({
        "module": "shadow_sizing",
        "symbol": str(getattr(req, "symbol", "") or ""),
        "side": str(getattr(req, "side", "") or ""),
        "entry_price": entry if entry else "",
        "stop_price": stop if stop else "",
        "stop_distance_usd": decomp.get("stop_distance_usd", ""),
        "stop_distance_pct": decomp.get("stop_distance_pct", ""),
        "current_paper_equity": equity,
        "paper_equity_source": "DailyPnLTracker.current_equity",
        "declared_risk_pct": decomp.get("declared_risk_pct", ""),
        "raw_1r_usd": decomp.get("raw_1r_usd", ""),
        "raw_risk_qty": decomp.get("raw_risk_qty", ""),
        "raw_risk_notional": decomp.get("raw_risk_notional", ""),
        "vol_factor": decomp.get("vol_factor", ""),
        "conviction_factor": decomp.get("conviction_factor", ""),
        "liquidity_factor": decomp.get("liquidity_factor", ""),
        "conviction_score": conv_s,
        "atr_pct": atr_pct,
        "liquidity_score": liq_s,
        "conviction_changed_qty": "TRUE" if conv_changed else "FALSE",
        "post_factor_qty": decomp.get("post_factor_qty", ""),
        "notional_cap_pct": decomp.get("notional_cap_pct", ""),
        "notional_cap_usd": decomp.get("notional_cap_usd", ""),
        "notional_cap_qty": decomp.get("notional_cap_qty", ""),
        "remaining_risk_usd": remaining,
        "open_risk_usd": open_risk,
        "reservations_count": reserved_n,
        "current_open_positions": open_n,
        "max_positions": max_pos,
        "size_override": override if override else "",
        "size_override_applied": "TRUE" if override_applied else "FALSE",
        "compute_position_size_uses_remaining_risk": "FALSE",
        "dual_planner_may_use_remaining_risk": "TRUE",
        "remaining_open_risk_status": remaining_status,
        "remaining_risk_would_bind": "TRUE" if remaining_would_bind else "FALSE",
        "incumbent_final_qty": incumbent_qty if incumbent_qty != "" else "",
        "incumbent_final_notional": (
            incumbent_qty * entry if isinstance(incumbent_qty, float) and entry else ""
        ),
        "incumbent_effective_risk_usd": eff_risk,
        "incumbent_effective_risk_pct_equity": eff_pct,
        "binding_rule": binding,
        "spread_pct": spread,
        "liquidity_snapshot": liq_snap,
        "liquidity_status": BOOK_CAPACITY_STATUS,
        "atr_effect_status": decomp.get("atr_effect_status", ""),
        "high_conviction_status": HIGH_CONVICTION_STATUS,
        "available_capital_status": AVAILABLE_CAPITAL_STATUS,
        "gate_degraded": "TRUE" if gate_degraded else "FALSE",
        "outcome": outcome,
        "block_reason": block,
        "sizing_status": (
            getattr(sizing, "block_reason", "") if sizing is not None and not getattr(sizing, "allowed", True)
            else (decomp.get("sizing_block") or "OBSERVED")
        ),
        "stale_status": "STALE" if "STALE" in block.upper() else "FRESH",
        "decision_influence": "NONE",
        "places_orders": False,
        "diagnostic_only": True,
        "fail_closed": True,
    })
    write_sizing_row(row, datasets_dir=datasets_dir)
    return row


def write_sizing_row(row: Dict[str, Any], *, datasets_dir: Optional[Path] = None) -> None:
    """Append only V33_SHADOW_SIZING.csv. Does not open other journals."""
    root = Path(datasets_dir) if datasets_dir is not None else _DEFAULT_DATASETS
    root.mkdir(parents=True, exist_ok=True)
    path = root / "V33_SHADOW_SIZING.csv"
    DiagnosticJournal._ensure(path, SIZING_FIELDS)
    clean = {k: row.get(k, "") for k in SIZING_FIELDS}
    import csv
    with path.open("a", encoding="utf-8", newline="") as fh:
        csv.DictWriter(fh, fieldnames=list(SIZING_FIELDS)).writerow(clean)


def observe_from_engine(*, risk: Any, req: Any, result: Any, datasets_dir: Optional[Path] = None) -> None:
    observe_sizing(risk=risk, req=req, result=result, datasets_dir=datasets_dir)
