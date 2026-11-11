"""
Post-score instrument evaluation router.

BOTH (default): evaluate futures and options independently from the same signal.
FUTURES / OPTIONS: evaluate one instrument class only (isolation / tests).
Does not change GEX/score/gates. Does not execute. DualPlanner decides approval.
"""
from __future__ import annotations

from config.execution_mode import ExecutionMode, resolve_instrument_mode
from config.settings import Settings
from execution.options_types import InstrumentChoice, RouteDecision


def route_instrument(
    *,
    bias: str,
    settings: Settings,
    kill_active: bool,
    gex_valid: bool,
    trade_candidate: bool,
) -> RouteDecision:
    mode = resolve_instrument_mode(settings.execution.instrument_mode)
    if kill_active:
        return RouteDecision(
            InstrumentChoice.NO_TRADE, "KILL_SWITCH_ACTIVE", bias=bias, mode=mode,
        )
    if not trade_candidate:
        return RouteDecision(
            InstrumentChoice.NO_TRADE, "NOT_TRADE_CANDIDATE", bias=bias, mode=mode,
        )
    if not gex_valid:
        return RouteDecision(
            InstrumentChoice.NO_TRADE, "INVALID_GEX", bias=bias, mode=mode,
        )
    if bias not in ("BULLISH", "BEARISH"):
        return RouteDecision(
            InstrumentChoice.NO_TRADE, "NEUTRAL_BIAS", bias=bias, mode=mode,
        )

    right = "call" if bias == "BULLISH" else "put"
    eval_f = mode in ("BOTH", "FUTURES")
    eval_o = mode in ("BOTH", "OPTIONS")
    if eval_o and settings.execution_mode is ExecutionMode.LIVE:
        if not eval_f:
            return RouteDecision(
                InstrumentChoice.NO_TRADE,
                "OPTIONS_LIVE_NOT_IMPLEMENTED_FAIL_CLOSED",
                bias=bias,
                right=right,
                mode=mode,
            )
        eval_o = False

    if eval_f and eval_o:
        choice = InstrumentChoice.FUTURES_AND_OPTIONS
        reason = f"EVALUATE_BOTH — futures {bias} and long {right}"
    elif eval_o:
        choice = InstrumentChoice.OPTIONS
        reason = "EVALUATE_OPTIONS — long " + right
    else:
        choice = InstrumentChoice.FUTURES
        reason = "EVALUATE_FUTURES — frozen Delta perp path"

    return RouteDecision(
        choice,
        reason,
        bias=bias,
        right=right,
        evaluate_futures=eval_f,
        evaluate_options=eval_o,
        mode=mode,
    )
