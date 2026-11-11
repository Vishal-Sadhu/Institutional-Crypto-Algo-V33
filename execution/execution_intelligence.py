"""
V3.2 Execution Intelligence
(Spec §4.A, §43)

§4.A DERIBIT vs DELTA — INTELLIGENCE vs EXECUTION MODEL
  Deribit data MUST NOT directly trigger a Delta order.
  This module is the gatekeeper that enforces that boundary.

  Delta execution must additionally pass:
    ✓ Delta data freshness < 500 ms
    ✓ Delta spread < 0.08%
    ✓ Delta liquidity score ≥ threshold
    ✓ Delta slippage estimate acceptable
    ✓ Delta WS latency check (< 200 ms, else degraded)
    ✓ Position / risk checks
    ✓ CROSS_EXCHANGE_CONFIRMATION_SCORE ≥ 60
    ✓ Deribit options chain NOT stale (< 5 s)
    ✓ FINAL_INSTITUTIONAL_SCORE ≥ 80
    ✓ DATA_QUALITY_SCORE ≥ 80
    ✓ Kill switch NOT active
    ✓ Net EV > 0 (Spec §37)

§43 EXECUTION INTELLIGENCE
  Use Limit orders with post-only where possible.
  Market orders for stop execution only.
  Smart order: Iceberg for large size.
  Stale block logic: If any critical feed stale → BLOCK ENTRY.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import (
    AssetConfig, CostConfig, EntryThresholds, LatencyConfig,
    RiskConfig, TTL, get_settings,
)
from adapters.deribit_adapter import DataStatus, _now_ms
from adapters.delta_adapter import DeltaAdapter, PreTradeCheckResult
from adapters.deribit_adapter import DeribitAdapter
from execution.event_risk import EventRiskGate, EventRiskStatus

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Order Type Recommendation
# ══════════════════════════════════════════════════════════════════════════════
class OrderTypeRecommendation(Enum):
    LIMIT_POST_ONLY = auto()   # preferred
    LIMIT_TAKER     = auto()   # when urgency needed
    MARKET          = auto()   # stop execution only
    ICEBERG         = auto()   # large size
    BLOCKED         = auto()   # pre-trade check failed


# ══════════════════════════════════════════════════════════════════════════════
#  Execution Gate Result — complete audit trail of the §4.A checks
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ExecutionGateResult:
    """
    Full audit result of the §4.A pre-execution gate.
    Every check is individually recorded.
    """
    symbol             : str
    side               : str
    requested_size     : float
    requested_notional : float
    ts_ms              : float = field(default_factory=_now_ms)

    # Gate outcomes (all must pass for execution to proceed)
    kill_switch_clear     : bool  = False
    deribit_options_fresh : bool  = False   # §4.A STALE RULE
    delta_fresh           : bool  = False   # §4.A Delta freshness < 500 ms
    delta_spread_ok       : bool  = False   # §4.A spread < 0.08%
    delta_liquidity_ok    : bool  = False   # §4.A liquidity score ≥ threshold
    slippage_ok           : bool  = False   # §4.A slippage acceptable
    confirmation_score_ok : bool  = False   # §30 CONFIRMATION ≥ 60
    institutional_score_ok: bool  = False   # §34 FINAL_SCORE ≥ 80
    data_quality_ok       : bool  = False   # §9 DATA_QUALITY ≥ 80
    portfolio_risk_ok     : bool  = False   # §39 concurrent positions, daily loss
    net_ev_positive       : bool  = False   # §37 Net EV > 0
    no_event_risk         : bool  = False   # §55 event risk window clear

    # Measurements
    spread_pct             : float = 0.0
    liquidity_score        : int   = 0
    slippage_bps           : float = 0.0
    estimated_cost_usd     : float = 0.0
    net_ev_usd             : float = 0.0
    ws_lag_ms              : float = 0.0
    deribit_age_ms         : float = 0.0
    delta_age_ms           : float = 0.0

    # Degraded mode: WS lag > 200 ms → reduce size
    degraded_mode          : bool  = False
    adjusted_size          : float = 0.0
    adjusted_notional      : float = 0.0

    # Order type recommendation
    order_type             : OrderTypeRecommendation = OrderTypeRecommendation.BLOCKED

    # Final pass/fail
    passed                 : bool  = False
    block_reason           : str   = ""

    def fail(self, reason: str) -> "ExecutionGateResult":
        self.passed = False
        self.block_reason = reason
        self.order_type = OrderTypeRecommendation.BLOCKED
        return self

    def summary(self) -> Dict[str, Any]:
        return {
            "symbol"               : self.symbol,
            "side"                 : self.side,
            "passed"               : self.passed,
            "block_reason"         : self.block_reason,
            "order_type"           : self.order_type.name,
            "degraded_mode"        : self.degraded_mode,
            "adjusted_size"        : round(self.adjusted_size, 6),
            "spread_pct"           : round(self.spread_pct, 5),
            "slippage_bps"         : round(self.slippage_bps, 3),
            "estimated_cost_usd"   : round(self.estimated_cost_usd, 4),
            "net_ev_usd"           : round(self.net_ev_usd, 4),
            "ws_lag_ms"            : round(self.ws_lag_ms, 2),
            "deribit_age_ms"       : round(self.deribit_age_ms, 2),
            "delta_age_ms"         : round(self.delta_age_ms, 2),
            "gates": {
                "kill_switch_clear"      : self.kill_switch_clear,
                "deribit_options_fresh"  : self.deribit_options_fresh,
                "delta_fresh"            : self.delta_fresh,
                "delta_spread_ok"        : self.delta_spread_ok,
                "delta_liquidity_ok"     : self.delta_liquidity_ok,
                "slippage_ok"            : self.slippage_ok,
                "confirmation_score_ok"  : self.confirmation_score_ok,
                "institutional_score_ok" : self.institutional_score_ok,
                "data_quality_ok"        : self.data_quality_ok,
                "portfolio_risk_ok"      : self.portfolio_risk_ok,
                "net_ev_positive"        : self.net_ev_positive,
                "no_event_risk"          : self.no_event_risk,
            },
        }


# ══════════════════════════════════════════════════════════════════════════════
#  Execution Intelligence
# ══════════════════════════════════════════════════════════════════════════════
class ExecutionIntelligence:
    """
    Implements the full §4.A pre-trade execution gate.

    This class is the ONLY place where a trade decision is converted into
    a permitted execution.  Deribit data scores arrive here but must NOT
    directly cause an order — they are only used as gate inputs.

    Usage:
        gate = ExecutionIntelligence(delta, deribit, asset_cfg, ...)
        result = gate.run_full_gate(
            symbol="BTCUSDT", side="buy", size=0.1, entry_price=65000,
            expected_profit_usd=150,
            institutional_score=82.0,
            confirmation_score=68.0,
            data_quality_score=90.0,
            kill_switch_active=False,
        )
        if result.passed:
            # safe to call delta.place_order(...)
    """

    def __init__(
        self,
        delta      : DeltaAdapter,
        deribit    : DeribitAdapter,
        asset_cfg  : AssetConfig,
        entry_thr  : Optional[EntryThresholds]  = None,
        cost_cfg   : Optional[CostConfig]       = None,
        lat_cfg    : Optional[LatencyConfig]    = None,
    ) -> None:
        cfg = get_settings()
        self._delta    = delta
        self._deribit  = deribit
        self._asset    = asset_cfg
        self._entry    = entry_thr or cfg.entry
        self._cost     = cost_cfg  or cfg.cost
        self._lat      = lat_cfg   or cfg.latency
        self._event_gate = EventRiskGate(deribit)
        self._last_result: Optional[ExecutionGateResult] = None

    # ──────────────────────────────────────────────────────────────────────────
    #  Full §4.A Gate
    # ──────────────────────────────────────────────────────────────────────────
    def run_full_gate(
        self,
        symbol                : str,
        side                  : str,
        size                  : float,
        entry_price           : float,
        expected_profit_usd   : float = 0.0,
        institutional_score   : float = 0.0,
        confirmation_score    : float = 0.0,
        data_quality_score    : float = 100.0,
        kill_switch_active    : bool  = False,
        portfolio_risk_ok     : bool  = True,
        event_risk_clear      : Optional[bool]  = None,
    ) -> ExecutionGateResult:
        """
        Run the complete §4.A execution gate.  Returns ExecutionGateResult.
        All checks are evaluated in order; first failure produces a fast return.
        """
        notional = size * entry_price
        result   = ExecutionGateResult(
            symbol=symbol, side=side,
            requested_size=size, requested_notional=notional,
            ts_ms=_now_ms(),
        )
        result.adjusted_size     = size
        result.adjusted_notional = notional

        # ── 1. Kill switch check ──────────────────────────────────────────────
        if kill_switch_active:
            return result.fail("KILL_SWITCH_ACTIVE — §41 NO TRADE")
        result.kill_switch_clear = True

        # ── 2. Deribit options chain freshness (§4.A STALE RULE) ─────────────
        currency = self._asset.options_currency
        chain, chain_status = self._deribit.get_options_chain(currency)
        if chain_status != DataStatus.VALID:
            return result.fail(
                f"DERIBIT_OPTIONS_STALE: status={chain_status.name} — §4.A NO TRADE"
            )
        result.deribit_options_fresh = True
        result.deribit_age_ms = chain.freshness.age_ms if chain else 0.0

        # ── 3. Delta data freshness < 500 ms ─────────────────────────────────
        ticker, t_status = self._delta.get_ticker(symbol)
        if t_status != DataStatus.VALID:
            return result.fail(
                f"DELTA_TICKER_STALE: status={t_status.name} — §4.A NO TRADE"
            )
        result.delta_age_ms = ticker.freshness.age_ms if ticker else 0.0
        if result.delta_age_ms > TTL.DELTA_FRESHNESS:
            return result.fail(
                f"DELTA_AGE={result.delta_age_ms:.0f}ms > {TTL.DELTA_FRESHNESS}ms"
            )
        result.delta_fresh = True

        # ── 4. Delta order-book freshness ─────────────────────────────────────
        ob, ob_status = self._delta.get_orderbook(symbol)
        if ob_status != DataStatus.VALID:
            return result.fail(f"ORDERBOOK_STALE: {ob_status.name}")

        # ── 5. Delta spread check < 0.08% (§24 §4.A) ─────────────────────────
        if ob:
            result.spread_pct = ob.spread_pct
            if result.spread_pct > self._asset.max_spread_pct:
                return result.fail(
                    f"SPREAD={result.spread_pct:.5f}% > MAX={self._asset.max_spread_pct}%"
                )
            result.delta_spread_ok = True

        # ── 6. Delta liquidity score (§24) ────────────────────────────────────
        liq, liq_status = self._delta.get_liquidity(symbol)
        if liq is None:
            return result.fail("LIQUIDITY_MISSING")
        result.liquidity_score = liq.score
        if liq.score < self._asset.min_liquidity_score:
            return result.fail(
                f"LIQUIDITY_SCORE={liq.score} < MIN={self._asset.min_liquidity_score}"
            )
        result.delta_liquidity_ok = True

        # ── 7. Slippage estimate (§24) ────────────────────────────────────────
        if ob:
            result.slippage_bps = self._delta._estimate_slippage_bps(ob, notional)
        result.slippage_ok = True  # no hard threshold; captured in EV

        # ── 8. WS latency check (§42) ─────────────────────────────────────────
        result.ws_lag_ms = self._delta.get_health().ws_lag_ms
        if result.ws_lag_ms > self._lat.ws_lag_degraded_ms:
            result.degraded_mode = True
            adj = self._lat.degraded_size_multiplier
            result.adjusted_size     = size * adj
            result.adjusted_notional = notional * adj
            logger.warning(
                "ExecutionGate [%s]: WS lag=%.0fms — degraded mode, size × %.2f",
                symbol, result.ws_lag_ms, adj,
            )

        # ── 9. Cross-exchange confirmation ≥ 60 (§30, §34) ───────────────────
        if confirmation_score < self._entry.min_confirmation_score:
            return result.fail(
                f"CONFIRMATION_LOW={confirmation_score:.0f} < {self._entry.min_confirmation_score}"
            )
        result.confirmation_score_ok = True

        # ── 10. Institutional score ≥ 80 (§34) ───────────────────────────────
        if institutional_score < self._entry.min_institutional_score:
            return result.fail(
                f"INST_SCORE={institutional_score:.0f} < {self._entry.min_institutional_score}"
            )
        result.institutional_score_ok = True

        # ── 11. Data quality ≥ 80 (§9, §34) ──────────────────────────────────
        if data_quality_score < self._entry.min_data_quality_score:
            return result.fail(
                f"DATA_QUALITY={data_quality_score:.0f} < {self._entry.min_data_quality_score}"
            )
        result.data_quality_ok = True

        # ── 12. Portfolio risk (§39) ──────────────────────────────────────────
        if not portfolio_risk_ok:
            return result.fail("PORTFOLIO_RISK: position/daily-loss limit reached")
        result.portfolio_risk_ok = True

        # ── 13. Event risk (§55) — ENTRY ONLY ────────────────────────────────
        # Three-state: CLEAR / BLOCK / UNKNOWN.
        # BLOCK  → confirmed event window, new entries blocked.
        # UNKNOWN → data missing/stale/untrusted, fail closed for new entries.
        # Exits bypass this gate entirely (called from a separate path).
        event_risk_reason = ""
        if event_risk_clear is None:
            perp = symbol.replace("USDT", "").replace("USDC", "").replace("-PERPETUAL", "") + "-PERPETUAL"
            er = self._event_gate.evaluate(perp)
            event_risk_clear = er.clear       # True only when status==CLEAR
            event_risk_reason = er.reason
            if er.status == EventRiskStatus.UNKNOWN:
                logger.warning(
                    "ExecutionIntelligence [%s]: event-risk UNKNOWN — %s",
                    symbol, event_risk_reason,
                )
            elif er.status == EventRiskStatus.BLOCK:
                logger.warning(
                    "ExecutionIntelligence [%s]: event-risk BLOCK — %s",
                    symbol, event_risk_reason,
                )
        if not event_risk_clear:
            return result.fail(event_risk_reason or "EVENT_RISK: trading blocked during event window")
        result.no_event_risk = True

        # ── 14. Net Expected Value (§37) ──────────────────────────────────────
        fee_pct     = self._cost.delta_taker_fee_pct / 100.0
        fee_usd     = result.adjusted_notional * fee_pct * 2   # round-trip
        slip_usd    = (result.slippage_bps / 10_000.0) * result.adjusted_notional
        result.estimated_cost_usd = fee_usd + slip_usd
        result.net_ev_usd         = expected_profit_usd - result.estimated_cost_usd

        if result.net_ev_usd <= self._cost.min_net_ev_usd:
            return result.fail(
                f"NET_EV={result.net_ev_usd:.2f} ≤ {self._cost.min_net_ev_usd:.2f} — §37 NO TRADE"
            )
        result.net_ev_positive = True

        # ── All gates passed ───────────────────────────────────────────────────
        result.passed     = True
        result.order_type = self._recommend_order_type(result)
        result.block_reason = ""

        logger.info(
            "ExecutionGate [%s %s]: PASSED — size=%.4f notional=%.0f "
            "spread=%.4f%% slip=%.2fbps ev=%.2f order=%s degraded=%s",
            side, symbol,
            result.adjusted_size, result.adjusted_notional,
            result.spread_pct, result.slippage_bps,
            result.net_ev_usd, result.order_type.name, result.degraded_mode,
        )
        self._last_result = result
        return result

    # ──────────────────────────────────────────────────────────────────────────
    #  Order Type Recommendation  (Spec §43)
    # ──────────────────────────────────────────────────────────────────────────
    def _recommend_order_type(self, result: ExecutionGateResult) -> OrderTypeRecommendation:
        """
        §43: Limit with post-only where possible.
              Market for stop execution.
              Iceberg for large size.
        """
        if result.adjusted_notional > 100_000:
            return OrderTypeRecommendation.ICEBERG
        if result.degraded_mode:
            return OrderTypeRecommendation.LIMIT_TAKER   # faster fill when degraded
        return OrderTypeRecommendation.LIMIT_POST_ONLY

    # ──────────────────────────────────────────────────────────────────────────
    #  Final Pre-Trade Freshness Refresh  (Spec §11)
    # ──────────────────────────────────────────────────────────────────────────
    def final_freshness_check(self, symbol: str) -> Dict[str, Any]:
        """
        Spec §11: Immediately before entry, re-verify all critical feeds.
        Returns dict of feed_name → status.
        Call this LAST before actually placing the order.
        """
        currency = self._asset.options_currency
        checks: Dict[str, Any] = {}

        # Delta feeds
        _, checks["delta_ticker"]    = self._delta.get_ticker(symbol)
        _, checks["delta_orderbook"] = self._delta.get_orderbook(symbol)
        _, checks["delta_funding"]   = self._delta.get_funding(symbol)
        _, checks["delta_oi"]        = self._delta.get_oi(symbol)

        # Deribit feeds
        _, checks["deribit_options"] = self._deribit.get_options_chain(currency)
        _, checks["deribit_ticker"]  = self._deribit.get_ticker(
            self._asset.perp_symbol_deribit
        )

        stale_feeds = {k: v.name for k, v in checks.items() if v != DataStatus.VALID}
        if stale_feeds:
            logger.warning(
                "Final freshness check FAILED for %s — stale feeds: %s",
                symbol, stale_feeds,
            )

        return {k: v.name for k, v in checks.items()}

    def has_stale_feeds(self, freshness_check: Dict[str, Any]) -> bool:
        """Returns True if any critical feed is not VALID."""
        return any(v != "VALID" for v in freshness_check.values())

    @property
    def last_result(self) -> Optional[ExecutionGateResult]:
        return self._last_result
