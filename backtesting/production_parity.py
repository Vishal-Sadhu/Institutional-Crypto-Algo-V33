"""
Phase 8A production-parity helpers for the backtest engine.

Does not invent GEX, option chains, L2, liquidations, or Delta/Deribit tick CVD.
Fail-closed: if a live-required input is not REAL_HISTORICAL (or an explicit
live-constant 50 for unwired engines), a true E2E backtest must not run.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from risk.risk_manager import RiskManager

# Frozen live constants (copied from main_async / config — not tuned).
LIVE_MIN_SCORE = 80.0
LIVE_FALLBACK_MIN_SCORE = 85.0
LIVE_ATR_PROXY_FRACTION = 0.015
LIVE_TARGET_R = 1.5
LIVE_MAX_NOTIONAL_FRAC = 0.20
LIVE_MAX_CONCURRENT = 2
LIVE_CONFIRMATION_GATE = 60.0          # execution intelligence
LIVE_CROSS_CONFIRM_FLOOR = 50.0        # comparison engine trade_allowed
LIVE_CROSS_CONFLICT_CEILING = 60.0
LIVE_SPREAD_CAP_PCT = 0.08
LIVE_MIN_LIQUIDITY_SCORE = 60
LIVE_MAKER_FEE_PCT = 0.02              # config cost.delta_maker_fee_pct
LIVE_TAKER_FEE_PCT = 0.05

DATA_REAL = "REAL_HISTORICAL"
DATA_DERIVED = "DERIVED_FROM_REAL"
DATA_PROXY = "PROXY_ONLY"
DATA_SYNTHETIC = "SYNTHETIC"
DATA_UNAVAILABLE = "UNAVAILABLE"
DATA_LIVE_CONSTANT = "LIVE_CONSTANT_50"


@dataclass
class ComponentClass:
    component: str
    live_used: str
    historical_class: str
    source: str
    required_for_true_e2e: str
    notes: str


def production_data_classification() -> List[ComponentClass]:
    """Canonical classification. Do not relabel Binance taker CVD as live CVD."""
    rows = [
        ("deribit_option_chain_oi_iv_greeks", "YES", DATA_UNAVAILABLE,
         "none recovered", "YES",
         "Required to compute live GEX / flip / vanna / charm. Prints ≠ chain."),
        ("gex_score", "YES", DATA_UNAVAILABLE,
         "requires Deribit chain", "YES",
         "DealerGEXEngine on live chain. Synthetic chain banned."),
        ("gamma_flip", "YES", DATA_UNAVAILABLE,
         "requires chain GEX surface", "YES",
         "Live stop swing_level = gamma_flip or price."),
        ("gex_flip_valid", "YES", DATA_UNAVAILABLE,
         "Deribit AND Delta flips within 0.40%", "YES",
         "Live flip_valid is two-venue. Do not hardcode True."),
        ("vanna_score", "YES", DATA_UNAVAILABLE,
         "chain vanna * OI", "YES", "Session-local IV rank; not a multi-year percentile."),
        ("charm_score", "YES", DATA_UNAVAILABLE,
         "chain charm * OI", "YES", "Near-expiry DTE<=7d term."),
        ("vanna_charm_combined", "YES", DATA_UNAVAILABLE,
         "(vanna+charm)/2", "YES", "Weight 5. Correlation control may reset to 50."),
        ("delta_tick_cvd", "YES", DATA_UNAVAILABLE,
         "Delta spot+perp ticks, wash<$500", "YES",
         "Live CVD primary. Binance 1h taker is NOT this component."),
        ("deribit_tick_cvd", "YES", DATA_UNAVAILABLE,
         "Deribit perp ticks, 180D tape only", "YES",
         "Live 30% of composite CVD. 180D is Class G, not multi-year E2E."),
        ("binance_um_taker_cvd_1h", "NO", DATA_REAL,
         "Binance UM BTC/ETH 1h 2020-01→2026-08", "NO",
         "Research substitute only. Must not be labelled production CVD."),
        ("options_flow_score", "NO (wired 50)", DATA_LIVE_CONSTANT,
         "build_score_inputs does not populate", "KEEP_50",
         "Weight 10 exists; live value is always 50. Do not fill with IV proxy."),
        ("oi_funding_score", "YES — Delta funding heuristic", DATA_UNAVAILABLE,
         "Delta ticker funding; Delta history from ~2023-12", "YES",
         "Live is NOT Binance/Deribit funding. Wrong venue = PROXY_ONLY if substituted."),
        ("delta_funding_rate", "YES", DATA_UNAVAILABLE,
         "Delta from ~2023-12 only (TRAIN hole)", "YES", "Used in oi_funding heuristic."),
        ("binance_funding", "NO", DATA_REAL, "Binance 8h multi-year", "NO",
         "Wrong venue for live oi_funding_score."),
        ("deribit_funding", "NO", DATA_REAL, "Deribit multi-year", "NO",
         "Wrong venue for live oi_funding_score."),
        ("liquidity_score", "YES", DATA_UNAVAILABLE,
         "Delta L2 book score, min 60", "YES", "Full L2 historically UNAVAILABLE."),
        ("liquidation_score", "NO (wired 50)", DATA_LIVE_CONSTANT,
         "no liquidation engine in score", "KEEP_50",
         "UM liquidation tape UNAVAILABLE; live stays 50."),
        ("market_structure_score", "NO (wired 50)", DATA_LIVE_CONSTANT,
         "not wired", "KEEP_50",
         "Backtest aligned to live 50. EMA20/50 disabled. OHLCV structure is a production CHANGE, not parity."),
        ("orderflow_score", "NO (wired 50)", DATA_LIVE_CONSTANT,
         "not wired; not equal to CVD", "KEEP_50",
         "Backtest aligned to live 50. CVD duplication removed."),
        ("footprint_score", "NO (wired 50)", DATA_LIVE_CONSTANT,
         "not wired", "KEEP_50", ""),
        ("cross_exchange_confirmation", "YES", DATA_UNAVAILABLE,
         "spot/perp/basis/funding/OI/book/liq/IV/OI/vol + flip", "YES",
         "Cannot reconstruct multi-metric confirmation without both venues' live fields."),
        ("cross_exchange_conflict", "YES", DATA_UNAVAILABLE,
         "same engine", "YES",
         "Do not cap conflict at 45 to avoid the -20 penalty."),
        ("net_bias", "YES", DATA_UNAVAILABLE,
         "CrossExchangeAnalysis.net_bias", "YES",
         "NEUTRAL skips even at score 80. CVD+structure bias is not live."),
        ("data_quality_score", "YES", DATA_UNAVAILABLE,
         "Delta ticker/book/funding + Deribit perp/chain + health", "YES",
         "Do not hardcode 95."),
        ("delta_l2_spread", "YES", DATA_UNAVAILABLE,
         "spread < 0.08% gate", "YES", "Do not treat missing L2 as spread=0."),
        ("delta_ticker_bid_ask", "YES", DATA_UNAVAILABLE,
         "post-only join bid/ask", "YES", "OHLC open is not a post-only BBO fill."),
        ("delta_ws_lag", "YES", DATA_UNAVAILABLE, "size ×0.50 if lag>200ms", "YES", ""),
        ("event_risk", "NO (hardcoded clear)", DATA_LIVE_CONSTANT,
         "execute() event_risk_clear=True", "KEEP_LIVE",
         "Backtest FOMC/CPI block is NOT live. Parity = do not block."),
        ("ohlcv_1h_binance", "NO (not execution)", DATA_REAL,
         "2020-01→2026-08", "NO",
         "Usable only for a labelled reduced replay, not production fills."),
        ("deribit_option_prints_180d", "NO (not GEX)", DATA_REAL,
         "180D tape", "NO", "Flow prints are not a chain and not dealer GEX."),
    ]
    out = []
    for component, live_used, klass, source, req, notes in rows:
        out.append(ComponentClass(
            component=component, live_used=live_used, historical_class=klass,
            source=source, required_for_true_e2e=req, notes=notes,
        ))
    return out


@dataclass
class ParityPreflight:
    can_run_true_e2e: bool
    classification: str   # TRUE_E2E | PARTIAL | BLOCKED
    blockers: List[str] = field(default_factory=list)
    components: List[ComponentClass] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "can_run_true_e2e": self.can_run_true_e2e,
            "classification": self.classification,
            "blockers": list(self.blockers),
            "blocked_count": len(self.blockers),
        }


def preflight_production_parity(dataset: Any = None, asset: str = "BTC") -> ParityPreflight:
    """
    Inspect recovered history. Currently no dataset carries a real option chain
    or Delta tick tape or L2. Fail closed regardless of OHLCV presence.
    """
    components = production_data_classification()
    blockers: List[str] = []
    for row in components:
        if row.required_for_true_e2e == "YES" and row.historical_class == DATA_UNAVAILABLE:
            blockers.append(
                f"{row.component}: {row.historical_class} — {row.notes}"
            )

    # Extra dataset-level checks if a loader object is present.
    if dataset is not None:
        chain = getattr(dataset, "options_chain", None)
        if not chain:
            if "deribit_option_chain_oi_iv_greeks" not in " ".join(blockers):
                blockers.append(
                    "dataset has no options_chain attribute — GEX UNAVAILABLE"
                )
        ticks = getattr(dataset, "delta_ticks", None)
        if not ticks:
            blockers.append("dataset has no delta_ticks — live CVD UNAVAILABLE")
        l2 = getattr(dataset, "delta_l2", None)
        if not l2:
            blockers.append("dataset has no delta_l2 — spread/liquidity gates UNAVAILABLE")

    # Deduplicate while preserving order
    seen = set()
    uniq: List[str] = []
    for b in blockers:
        if b not in seen:
            seen.add(b)
            uniq.append(b)

    return ParityPreflight(
        can_run_true_e2e=False,
        classification="BLOCKED",
        blockers=uniq,
        components=components,
    )


def live_stop_and_target(
    risk: RiskManager,
    side: str,
    current_price: float,
    entry_price: float,
    gamma_flip: float,
) -> tuple:
    """
    Exact live geometry from main_async._build_and_submit_trade +
    RiskManager.compute_structure_stop. Not Fix #2.
    """
    atr_proxy = current_price * LIVE_ATR_PROXY_FRACTION
    swing_level = gamma_flip or current_price
    stop = risk.compute_structure_stop(
        side=side,
        swing_level=swing_level,
        current_price=current_price,
        atr_value=atr_proxy,
        gamma_flip=gamma_flip,
    )
    risk_dist = abs(entry_price - stop)
    if side.lower() in ("buy", "long"):
        target = entry_price + risk_dist * LIVE_TARGET_R
    else:
        target = entry_price - risk_dist * LIVE_TARGET_R
    return stop, target, atr_proxy
