"""Pure, stateful confirmation for hidden futures exits.

Delta price, Delta L2 and Delta trades are the execution truth.  A single
wick through the hidden invalidation level is observation only.  Exits require
time persistence and adverse book+tape confirmation, except for the distant
disaster boundary which remains fail-safe protection.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ExitObservation:
    price: float
    book_imbalance: Optional[float]
    tape_imbalance: Optional[float]
    ts_ms: float


@dataclass(frozen=True)
class ExitDecision:
    exit_now: bool = False
    reason: str = "HOLD"
    level_breached: bool = False
    book_adverse: bool = False
    tape_adverse: bool = False
    confirmations: int = 0
    trail_price: float = 0.0


@dataclass
class DynamicExitState:
    breach_since_ms: float = 0.0
    breach_confirmations: int = 0
    reversal_confirmations: int = 0
    best_price: float = 0.0
    initial_risk_distance: float = 0.0
    trailing_invalidation: float = 0.0


class DynamicExitPolicy:
    """Confirm structural invalidation and profitable flow reversal."""

    def __init__(
        self,
        *,
        confirmations_required: int = 3,
        min_breach_ms: float = 1_000.0,
        adverse_book_threshold: float = 0.15,
        adverse_tape_threshold: float = 0.20,
        profit_arm_r: float = 1.0,
        profit_retrace_fraction: float = 0.35,
        disaster_r: float = 2.0,
    ) -> None:
        self.confirmations_required = max(2, int(confirmations_required))
        self.min_breach_ms = max(0.0, float(min_breach_ms))
        self.adverse_book_threshold = abs(float(adverse_book_threshold))
        self.adverse_tape_threshold = abs(float(adverse_tape_threshold))
        self.profit_arm_r = max(0.0, float(profit_arm_r))
        self.profit_retrace_fraction = min(0.90, max(0.10, float(profit_retrace_fraction)))
        self.disaster_r = max(1.25, float(disaster_r))
        self._states: dict[str, DynamicExitState] = {}

    def clear(self, trade_id: str) -> None:
        self._states.pop(trade_id, None)

    def evaluate(
        self,
        *,
        trade_id: str,
        side: str,
        entry_price: float,
        invalidation_price: float,
        observation: ExitObservation,
        liquidity_level: float = 0.0,
    ) -> ExitDecision:
        if not trade_id or entry_price <= 0 or invalidation_price <= 0 or observation.price <= 0:
            return ExitDecision(reason="HOLD_INVALID_INPUT")

        is_long = side.lower() in ("buy", "long")
        risk_distance = abs(entry_price - invalidation_price)
        if risk_distance <= 0:
            return ExitDecision(reason="HOLD_ZERO_RISK_DISTANCE")

        state = self._states.setdefault(
            trade_id, DynamicExitState(
                best_price=entry_price,
                initial_risk_distance=risk_distance,
                trailing_invalidation=invalidation_price,
            )
        )
        initial_risk = state.initial_risk_distance or risk_distance
        if is_long:
            state.best_price = max(state.best_price, observation.price)
            level_breached = observation.price <= invalidation_price
            disaster = observation.price <= entry_price - self.disaster_r * initial_risk
            book_adverse = (
                observation.book_imbalance is not None
                and observation.book_imbalance <= -self.adverse_book_threshold
            )
            tape_adverse = (
                observation.tape_imbalance is not None
                and observation.tape_imbalance <= -self.adverse_tape_threshold
            )
            favorable = state.best_price - entry_price
            retrace = state.best_price - observation.price
        else:
            state.best_price = min(state.best_price, observation.price)
            level_breached = observation.price >= invalidation_price
            disaster = observation.price >= entry_price + self.disaster_r * initial_risk
            book_adverse = (
                observation.book_imbalance is not None
                and observation.book_imbalance >= self.adverse_book_threshold
            )
            tape_adverse = (
                observation.tape_imbalance is not None
                and observation.tape_imbalance >= self.adverse_tape_threshold
            )
            favorable = entry_price - state.best_price
            retrace = observation.price - state.best_price

        if disaster:
            return ExitDecision(True, "DISASTER_STOP", level_breached, book_adverse, tape_adverse)

        adverse_flow = book_adverse and tape_adverse
        if level_breached and adverse_flow:
            if state.breach_since_ms <= 0:
                state.breach_since_ms = observation.ts_ms
            state.breach_confirmations += 1
            elapsed = observation.ts_ms - state.breach_since_ms
            if (
                state.breach_confirmations >= self.confirmations_required
                and elapsed >= self.min_breach_ms
            ):
                return ExitDecision(
                    True, "STRUCTURE_BREAK_CONFIRMED", True, True, True,
                    state.breach_confirmations,
                )
        else:
            # Recovery above/below the level proves the prior print was a wick.
            state.breach_since_ms = 0.0
            state.breach_confirmations = 0

        profit_armed = favorable >= self.profit_arm_r * initial_risk
        favorable_flow = (
            observation.book_imbalance is not None
            and observation.tape_imbalance is not None
            and not book_adverse and not tape_adverse
        )
        if profit_armed and favorable_flow and liquidity_level > 0:
            if is_long and entry_price < liquidity_level < observation.price:
                state.trailing_invalidation = max(
                    state.trailing_invalidation, liquidity_level
                )
            elif not is_long and observation.price < liquidity_level < entry_price:
                state.trailing_invalidation = min(
                    state.trailing_invalidation, liquidity_level
                )
        reversal = (
            profit_armed
            and adverse_flow
            and retrace >= favorable * self.profit_retrace_fraction
        )
        if reversal:
            state.reversal_confirmations += 1
            if state.reversal_confirmations >= self.confirmations_required:
                return ExitDecision(
                    True, "FLOW_REVERSAL_CONFIRMED", level_breached, True, True,
                    state.reversal_confirmations,
                    state.trailing_invalidation,
                )
        else:
            state.reversal_confirmations = 0

        return ExitDecision(
            False,
            "WICK_OBSERVED" if level_breached else "HOLD",
            level_breached,
            book_adverse,
            tape_adverse,
            max(state.breach_confirmations, state.reversal_confirmations),
            state.trailing_invalidation,
        )
