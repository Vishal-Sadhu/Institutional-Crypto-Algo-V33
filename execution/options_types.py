"""
Options paper types and data-origin labels.

Labels:
  REAL_EXCHANGE_DATA  — field present on the live Deribit payload
  DERIVED_FROM_REAL   — computed from real fields (e.g. USD premium = bid * S)
  CALCULATED          — Black-Scholes using real spot + mark_iv (existing GEX method)
  UNAVAILABLE         — missing; never fabricated
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Optional

from adapters.deribit_adapter import OptionStrike, _now_ms


class DataOrigin(str, Enum):
    REAL_EXCHANGE_DATA = "REAL_EXCHANGE_DATA"
    DERIVED_FROM_REAL = "DERIVED_FROM_REAL"
    CALCULATED = "CALCULATED"
    UNAVAILABLE = "UNAVAILABLE"


class InstrumentChoice(str, Enum):
    FUTURES = "FUTURES"
    OPTIONS = "OPTIONS"
    FUTURES_AND_OPTIONS = "FUTURES_AND_OPTIONS"
    NO_TRADE = "NO_TRADE"


class DualOutcome(str, Enum):
    NO_TRADE = "NO_TRADE"
    FUTURES_ONLY = "FUTURES_ONLY"
    OPTIONS_ONLY = "OPTIONS_ONLY"
    FUTURES_AND_OPTIONS = "FUTURES_AND_OPTIONS"


class OptionExitReason(str, Enum):
    STOP_LOSS = "STOP_LOSS"
    TARGET_1_5R = "TARGET_1_5R"
    SIGNAL_INVALIDATION = "SIGNAL_INVALIDATION"
    LIQUIDITY_FAILURE = "LIQUIDITY_FAILURE"
    EXPIRY_TIME_RISK = "EXPIRY_TIME_RISK"
    KILL_SWITCH = "KILL_SWITCH"
    MANUAL = "MANUAL"
    SHUTDOWN = "SHUTDOWN"


@dataclass
class FieldProvenance:
    field: str
    origin: DataOrigin
    note: str = ""


@dataclass
class OptionCandidate:
    strike: OptionStrike
    currency: str
    right: str                      # call | put
    bid_coin: float
    ask_coin: float
    mid_coin: float
    bid_usd: float
    ask_usd: float
    mid_usd: float
    spread_pct: float
    delta: float
    gamma: float
    vega: float
    theta: float
    iv: float
    oi: float
    volume: float
    hours_to_expiry: float
    rank_score: float = 0.0
    reject_reason: str = ""
    provenance: Dict[str, str] = field(default_factory=dict)

    @property
    def instrument(self) -> str:
        return self.strike.instrument


@dataclass
class OptionRiskPlan:
    instrument: str
    currency: str
    right: str
    quantity: int
    multiplier: float
    fill_px_coin: float
    fill_px_usd: float
    premium_usd: float
    entry_fee_usd: float
    exit_fee_est_usd: float
    slippage_est_usd: float
    one_r_usd: float
    stop_px_coin: float
    stop_px_usd: float
    target_px_coin: float
    target_px_usd: float
    max_planned_loss_usd: float
    account_risk_pct: float
    delta_notional_usd: float
    signed_delta_notional_usd: float = 0.0
    allowed: bool = True
    block_reason: str = ""


@dataclass
class OptionPaperPosition:
    instrument: str
    currency: str
    right: str
    quantity: int
    side: str = "buy"
    fill_px_coin: float = 0.0
    fill_px_usd: float = 0.0
    premium_usd: float = 0.0
    fee_usd: float = 0.0
    stop_px_usd: float = 0.0
    target_px_usd: float = 0.0
    one_r_usd: float = 0.0
    spread_pct: float = 0.0
    opened_ms: float = field(default_factory=_now_ms)
    bias_at_entry: str = ""
    provenance: Dict[str, str] = field(default_factory=dict)
    delta: float = 0.0
    underlying_px: float = 0.0
    slippage_usd: float = 0.0
    risk_allocated: float = 0.0
    portfolio_exposure: float = 0.0
    instrument_type: str = "OPTIONS"
    trade_id: str = ""


@dataclass
class OptionPaperFill:
    instrument: str
    side: str
    quantity: int
    fill_px_coin: float
    fill_px_usd: float
    premium_usd: float
    fee_usd: float
    spread_pct: float
    bid: float
    ask: float
    ts_ms: float
    paper_id: str
    venue_order_sent: bool = False
    trade_id: str = ""


@dataclass
class RouteDecision:
    choice: InstrumentChoice
    reason: str
    bias: str = "NEUTRAL"
    right: str = ""
    asset: str = ""
    evaluate_futures: bool = False
    evaluate_options: bool = False
    mode: str = "BOTH"
