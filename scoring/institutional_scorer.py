"""
V3.2 Institutional Scorer
(Spec §31 — 0–100 Scoring Logic, RAW vs CORRELATION_ADJUSTED, ≥80 threshold)

Score Breakdown (must sum to 100):
  20  Dealer Positioning    (Deribit primary — GEX, Vanna, Charm)
  15  Spot/Perp CVD         (Delta primary)
  10  Options Flow          (Deribit primary, Delta secondary)
  10  OI/Funding            (Both exchanges compared)
  10  Liquidity/Liquidation (Delta primary)
  10  Market Structure
  10  Order Flow            (Delta)
   5  Vanna/Charm           (Deribit greeks)
   5  Cross-exchange        (from §4.A comparison)
   5  Institutional Footprint
  +5  if CROSS_EXCHANGE_CONFIRMATION_SCORE > 75
 -20  if CROSS_EXCHANGE_CONFLICT_SCORE > 60

Thresholds:
  ≥80         TRADE_CANDIDATE
  75–79       WATCH
  60–74       NO_TRADE
  <60         NO_TRADE

Process:
  1. Gather sub-scores from each engine (0–100 per component)
  2. Compute RAW_SCORE = weighted sum of sub-scores normalised to 0–100
  3. Apply correlation family grouping (§32) to get CORRELATION_ADJUSTED_SCORE
     — if multiple engines from same family (e.g. GEX+Vanna+Charm all options)
       give same signal, count as 1 max signal, not 3 independent ones.
  4. Apply §31 bonuses / penalties for cross-exchange scores.
  5. Produce FINAL_INSTITUTIONAL_SCORE.
  6. Apply Deribit fallback penalty if Deribit is unavailable (§47).
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, Optional, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import EntryThresholds, ScoringWeights, get_settings
from adapters.deribit_adapter import DataStatus, _now_ms

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Trade Decision
# ══════════════════════════════════════════════════════════════════════════════
class TradeDecision(Enum):
    TRADE_CANDIDATE = auto()   # ≥80
    WATCH           = auto()   # 75–79
    NO_TRADE        = auto()   # <75


# ══════════════════════════════════════════════════════════════════════════════
#  Score Input Bundle — caller populates all fields
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ScoreInputs:
    """
    Normalised 0–100 sub-scores fed by each analytics engine.
    A score of 50 is neutral; >50 is bullish; <50 is bearish (for directional).
    For non-directional metrics (e.g. liquidity), 100 = best, 0 = worst.
    """

    # ── Dealer Positioning (Spec §20, §21, §22) — Deribit primary ──────────
    gex_score              : float = 50.0   # DealerGEXEngine.dealer_gex_score
    vanna_score            : float = 50.0   # VannaEngine
    charm_score            : float = 50.0   # CharmEngine
    gex_flip_valid         : bool  = False  # True only when both venues agree ±0.4%

    # ── Spot/Perp CVD (Spec §14, §15) — Delta primary ─────────────────────
    cvd_score              : float = 50.0   # CVDEngine.cvd_score

    # ── Options Flow (Spec §23) — Deribit primary ──────────────────────────
    options_flow_score     : float = 50.0

    # ── OI / Funding (Spec §28) — Both exchanges ──────────────────────────
    oi_funding_score       : float = 50.0

    # ── Liquidity / Liquidation (Spec §24, §25) — Delta primary ───────────
    liquidity_score        : float = 50.0
    liquidation_score      : float = 50.0

    # ── Market Structure (Spec §26) ───────────────────────────────────────
    market_structure_score : float = 50.0

    # ── Order Flow (Spec §16) — Delta ─────────────────────────────────────
    orderflow_score        : float = 50.0   # -100 to +100 remapped to 0-100

    # ── Vanna/Charm (Spec §21, §22) — already part of dealer, but separate
    #    weight for the combined vanna+charm component ────────────────────
    vanna_charm_combined   : float = 50.0

    # ── Cross-Exchange Confirmation (Spec §4.A, §30) ──────────────────────
    cross_exchange_confirmation : float = 0.0   # 0–100
    cross_exchange_conflict     : float = 100.0  # 0–100

    # ── Institutional Footprint (Spec §17) ───────────────────────────────
    footprint_score        : float = 50.0

    # ── Data quality (Spec §9) ────────────────────────────────────────────
    data_quality_score     : float = 100.0

    # ── Freshness flags ───────────────────────────────────────────────────
    deribit_options_fresh  : bool  = True
    delta_fresh            : bool  = True

    # ── Fallback: Deribit unavailable (Spec §47) ──────────────────────────
    deribit_fallback_mode  : bool  = False

    # ── Directional bias (from cross-exchange analysis) ───────────────────
    bias                   : str   = "NEUTRAL"   # "BULLISH" | "BEARISH" | "NEUTRAL"

    # ── Regime context (Spec §27) ─────────────────────────────────────────
    regime                 : str   = "UNKNOWN"   # TRENDING | MEAN_REVERSION | ...

    # Phase 10 observability only — does not change scoring.
    gex_valid              : bool  = False
    greeks_valid           : bool  = False
    component_status       : Dict[str, str] = field(default_factory=dict)
    component_available    : Dict[str, bool] = field(default_factory=dict)


# ══════════════════════════════════════════════════════════════════════════════
#  Scoring Result
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class InstitutionalScore:
    asset                       : str
    ts_ms                       : float = field(default_factory=_now_ms)

    # Component scores (normalised 0–100 per weight category)
    component_dealer_positioning : float = 0.0
    component_spot_perp_cvd      : float = 0.0
    component_options_flow       : float = 0.0
    component_oi_funding         : float = 0.0
    component_liquidity_liq      : float = 0.0
    component_market_structure   : float = 0.0
    component_order_flow         : float = 0.0
    component_vanna_charm        : float = 0.0
    component_cross_exchange     : float = 0.0
    component_footprint          : float = 0.0

    # Aggregate scores
    raw_score                    : float = 0.0
    correlation_adjusted_score   : float = 0.0
    final_score                  : float = 0.0

    # Adjustments applied
    confirmation_bonus           : float = 0.0    # +5 if conf > 75
    conflict_penalty             : float = 0.0    # -20 if conflict > 60
    fallback_penalty             : float = 0.0    # -20 if Deribit unavailable

    # Decision
    decision                     : TradeDecision = TradeDecision.NO_TRADE
    bias                         : str = "NEUTRAL"

    # Block flags
    blocked_by_stale             : bool = False
    blocked_by_data_quality      : bool = False
    block_reason                 : str  = ""

    def as_dict(self) -> Dict[str, Any]:
        return {
            "asset"                       : self.asset,
            "ts_ms"                       : self.ts_ms,
            "raw_score"                   : round(self.raw_score, 2),
            "correlation_adjusted_score"  : round(self.correlation_adjusted_score, 2),
            "final_score"                 : round(self.final_score, 2),
            "decision"                    : self.decision.name,
            "bias"                        : self.bias,
            "confirmation_bonus"          : self.confirmation_bonus,
            "conflict_penalty"            : self.conflict_penalty,
            "fallback_penalty"            : self.fallback_penalty,
            "blocked_by_stale"            : self.blocked_by_stale,
            "blocked_by_data_quality"     : self.blocked_by_data_quality,
            "block_reason"                : self.block_reason,
            "components": {
                "dealer_positioning" : round(self.component_dealer_positioning, 2),
                "spot_perp_cvd"      : round(self.component_spot_perp_cvd, 2),
                "options_flow"       : round(self.component_options_flow, 2),
                "oi_funding"         : round(self.component_oi_funding, 2),
                "liquidity_liq"      : round(self.component_liquidity_liq, 2),
                "market_structure"   : round(self.component_market_structure, 2),
                "order_flow"         : round(self.component_order_flow, 2),
                "vanna_charm"        : round(self.component_vanna_charm, 2),
                "cross_exchange"     : round(self.component_cross_exchange, 2),
                "footprint"          : round(self.component_footprint, 2),
            },
        }


# ══════════════════════════════════════════════════════════════════════════════
#  Institutional Scorer
# ══════════════════════════════════════════════════════════════════════════════
class InstitutionalScorer:
    """
    Implements Spec §31 scoring pipeline:
    RAW_SCORE → CORRELATION_ADJUSTED_SCORE → FINAL_INSTITUTIONAL_SCORE.

    Spec §32 (Signal Family Correlation Control):
    Options family: GEX + Vanna + Charm all come from options chain.
    If all three give same directional signal, count as 1, not 3.
    Require at least 2 independent families for a trade.
    """

    FAMILY_OPTIONS    = ("gex", "vanna", "charm")
    FAMILY_CVD_FLOW   = ("cvd", "orderflow")
    FAMILY_OI_FUNDING = ("oi_funding",)
    FAMILY_LIQUIDITY  = ("liquidity", "liquidation")

    def __init__(
        self,
        weights   : Optional[ScoringWeights]   = None,
        thresholds: Optional[EntryThresholds]  = None,
    ) -> None:
        cfg = get_settings()
        self._weights    = weights    or cfg.weights
        self._thresholds = thresholds or cfg.entry
        self._last_score : Optional[InstitutionalScore] = None

    # ──────────────────────────────────────────────────────────────────────────
    #  Helper: normalise a raw -100..+100 score to 0..100
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _norm(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
        return max(0.0, min(100.0, (val - lo) / (hi - lo) * 100.0))

    @staticmethod
    def _conviction(value: float, bias: str) -> float:
        """Directional sub-scores are 0..100 with 50 neutral and 100 = fully
        bullish. Conviction must be measured along the resolved bias, otherwise
        a mirrored bearish setup scores as a weak one on the same evidence."""
        return 100.0 - value if bias == "BEARISH" else value

    # ──────────────────────────────────────────────────────────────────────────
    #  Component calculations
    # ──────────────────────────────────────────────────────────────────────────
    def _dealer_positioning(self, inp: ScoreInputs) -> float:
        """
        Combines GEX (primary), Vanna, Charm.
        GEX_FLIP_VALID bonus: +5 if flip confirmed by both venues.
        """
        gex    = self._conviction(inp.gex_score, inp.bias)
        vanna  = self._conviction(inp.vanna_score, inp.bias)
        charm  = self._conviction(inp.charm_score, inp.bias)
        # Weight: GEX 60%, Vanna 25%, Charm 15%
        combined = gex * 0.60 + vanna * 0.25 + charm * 0.15
        if inp.gex_flip_valid:
            combined = min(100.0, combined + 5.0)
        return combined

    def _spot_perp_cvd(self, inp: ScoreInputs) -> float:
        return self._conviction(inp.cvd_score, inp.bias)

    def _options_flow(self, inp: ScoreInputs) -> float:
        return inp.options_flow_score

    def _oi_funding(self, inp: ScoreInputs) -> float:
        return self._conviction(inp.oi_funding_score, inp.bias)

    def _liquidity_liquidation(self, inp: ScoreInputs) -> float:
        # Liquidity 70% + Liquidation 30%
        if not inp.component_status.get("liquidation", "").startswith("REAL_"):
            return inp.liquidity_score
        return inp.liquidity_score * 0.70 + inp.liquidation_score * 0.30

    def _market_structure(self, inp: ScoreInputs) -> float:
        return inp.market_structure_score

    def _order_flow(self, inp: ScoreInputs) -> float:
        # orderflow_score is -100..+100 remapped to 0..100
        of_raw = inp.orderflow_score
        if of_raw < 0:
            return self._norm(of_raw, -100.0, 100.0)
        return of_raw

    def _vanna_charm(self, inp: ScoreInputs) -> float:
        return self._conviction(inp.vanna_charm_combined, inp.bias)

    def _cross_exchange(self, inp: ScoreInputs) -> float:
        conf     = inp.cross_exchange_confirmation
        conflict = inp.cross_exchange_conflict
        # Blend: more confirmation + less conflict = higher score
        base = (conf + (100.0 - conflict)) / 2.0
        return base

    def _footprint(self, inp: ScoreInputs) -> float:
        return inp.footprint_score

    @staticmethod
    def _effective_weights(w: ScoringWeights, inp: ScoreInputs) -> Dict[str, float]:
        configured = {
            "dealer_positioning": w.dealer_positioning, "spot_perp_cvd": w.spot_perp_cvd,
            "options_flow": w.options_flow, "oi_funding": w.oi_funding,
            "liquidity_liq": w.liquidity_liquidation, "market_structure": w.market_structure,
            "order_flow": w.order_flow, "vanna_charm": w.vanna_charm,
            "cross_exchange": w.cross_exchange, "footprint": w.footprint,
        }
        active = {k: float(v) for k, v in configured.items()
                  if v > 0 and inp.component_available.get(k, True)}
        total = sum(active.values())
        return {k: v / total for k, v in active.items()} if total > 0 else {}

    @staticmethod
    def _weighted(components: Dict[str, float], weights: Dict[str, float]) -> float:
        return sum(components[k] * v for k, v in weights.items()) if weights else 0.0

    # ──────────────────────────────────────────────────────────────────────────
    #  Spec §32 Correlation Control
    # ──────────────────────────────────────────────────────────────────────────
    def _apply_correlation_control(
        self,
        components: Dict[str, float],
        inp       : ScoreInputs,
    ) -> Tuple:
        """
        If the three options-family metrics (GEX, Vanna, Charm) all agree
        directionally (all > 60 or all < 40), treat them as a single signal
        at their average instead of three independent signals.

        Returns (adjusted_dealer_score, adjusted_vanna_charm_score, independent_families).
        """
        gex_bull   = inp.gex_score   > 60
        vanna_bull = inp.vanna_score > 60
        charm_bull = inp.charm_score > 60
        gex_bear   = inp.gex_score   < 40
        vanna_bear = inp.vanna_score < 40
        charm_bear = inp.charm_score < 40

        options_all_same = (gex_bull and vanna_bull and charm_bull) or \
                           (gex_bear and vanna_bear and charm_bear)

        if options_all_same:
            # Collapse GEX+Vanna+Charm into dealer_positioning only;
            # zero out vanna_charm component to avoid double-count
            adjusted_dealer = components["dealer_positioning"]
            adjusted_vc     = 50.0    # neutral — already counted in dealer
            corr_penalty    = 0.0
        else:
            adjusted_dealer = components["dealer_positioning"]
            adjusted_vc     = components["vanna_charm"]
            corr_penalty    = 0.0

        # Count independent signal families
        families_active = 0
        if abs(components["dealer_positioning"] - 50) > 10:
            families_active += 1
        if abs(components["spot_perp_cvd"] - 50) > 10:
            families_active += 1
        if abs(components["oi_funding"] - 50) > 10:
            families_active += 1
        if abs(components["market_structure"] - 50) > 10:
            families_active += 1
        if abs(components["order_flow"] - 50) > 10:
            families_active += 1

        return adjusted_dealer, adjusted_vc, families_active, corr_penalty

    # ──────────────────────────────────────────────────────────────────────────
    #  Main Score Computation
    # ──────────────────────────────────────────────────────────────────────────
    def compute(self, inputs: ScoreInputs, asset: str = "BTC") -> InstitutionalScore:
        """
        Full §31 scoring pipeline.  Returns InstitutionalScore with all details.
        """
        result = InstitutionalScore(asset=asset, ts_ms=_now_ms())
        result.bias = inputs.bias

        # ── Pre-conditions ────────────────────────────────────────────────────
        if not inputs.deribit_options_fresh:
            result.blocked_by_stale = True
            result.block_reason = "DERIBIT_OPTIONS_STALE — §4.A NO TRADE"
            result.decision = TradeDecision.NO_TRADE
            result.final_score = 0.0
            logger.warning("InstitutionalScorer [%s] blocked: %s", asset, result.block_reason)
            self._last_score = result
            return result

        if not inputs.delta_fresh:
            result.blocked_by_stale = True
            result.block_reason = "DELTA_STALE — §4.A NO TRADE"
            result.decision = TradeDecision.NO_TRADE
            result.final_score = 0.0
            self._last_score = result
            return result

        if inputs.data_quality_score < self._thresholds.min_data_quality_score:
            result.blocked_by_data_quality = True
            result.block_reason = (
                f"DATA_QUALITY={inputs.data_quality_score:.0f} "
                f"< {self._thresholds.min_data_quality_score} — §9 NO TRADE"
            )
            result.decision = TradeDecision.NO_TRADE
            result.final_score = 0.0
            self._last_score = result
            return result

        # ── Component scores ─────────────────────────────────────────────────
        w = self._weights
        components: Dict[str, float] = {
            "dealer_positioning" : self._dealer_positioning(inputs),
            "spot_perp_cvd"      : self._spot_perp_cvd(inputs),
            "options_flow"       : self._options_flow(inputs),
            "oi_funding"         : self._oi_funding(inputs),
            "liquidity_liq"      : self._liquidity_liquidation(inputs),
            "market_structure"   : self._market_structure(inputs),
            "order_flow"         : self._order_flow(inputs),
            "vanna_charm"        : self._vanna_charm(inputs),
            "cross_exchange"     : self._cross_exchange(inputs),
            "footprint"          : self._footprint(inputs),
        }

        result.component_dealer_positioning = components["dealer_positioning"]
        result.component_spot_perp_cvd      = components["spot_perp_cvd"]
        result.component_options_flow       = components["options_flow"]
        result.component_oi_funding         = components["oi_funding"]
        result.component_liquidity_liq      = components["liquidity_liq"]
        result.component_market_structure   = components["market_structure"]
        result.component_order_flow         = components["order_flow"]
        result.component_vanna_charm        = components["vanna_charm"]
        result.component_cross_exchange     = components["cross_exchange"]
        result.component_footprint          = components["footprint"]

        # ── RAW SCORE — weighted sum ──────────────────────────────────────────
        # Each component is 0–100; weight is points out of 100.
        effective_weights = self._effective_weights(w, inputs)
        raw = self._weighted(components, effective_weights)
        result.raw_score = max(0.0, min(100.0, raw))

        # ── CORRELATION ADJUSTED SCORE (Spec §32) ────────────────────────────
        adj_dealer, adj_vc, families_active, corr_penalty = self._apply_correlation_control(
            components, inputs
        )

        # Re-compute with adjusted components
        adjusted = dict(components)
        adjusted["dealer_positioning"] = adj_dealer
        adjusted["vanna_charm"] = adj_vc
        adj = self._weighted(adjusted, effective_weights)
        # Spec §32: require at least 2 independent families
        if families_active < 2:
            adj *= 0.80   # 20% penalty for single-family signal
            logger.warning(
                "InstitutionalScorer [%s]: only %d independent families active — 20%% penalty",
                asset, families_active,
            )
        result.correlation_adjusted_score = max(0.0, min(100.0, adj))

        # ── FINAL SCORE: apply §31 adjustments ───────────────────────────────
        final = result.correlation_adjusted_score

        # Confirmation bonus: +5 if CROSS_EXCHANGE_CONFIRMATION_SCORE > 75
        if inputs.cross_exchange_confirmation > self._thresholds.confirmation_bonus_threshold:
            result.confirmation_bonus = float(self._thresholds.confirmation_bonus_value)
            final += result.confirmation_bonus
            logger.debug("Confirmation bonus +%d applied", result.confirmation_bonus)

        # Conflict penalty: -20 if CROSS_EXCHANGE_CONFLICT_SCORE > 60
        if inputs.cross_exchange_conflict > self._thresholds.conflict_penalty_threshold:
            result.conflict_penalty = float(self._thresholds.conflict_penalty_value)
            final -= result.conflict_penalty
            logger.warning(
                "Conflict penalty -%d applied (conflict=%.0f)",
                result.conflict_penalty, inputs.cross_exchange_conflict,
            )

        # Deribit fallback mode (Spec §47): -20 confidence, require ≥85
        if inputs.deribit_fallback_mode:
            result.fallback_penalty = 20.0
            final -= result.fallback_penalty
            logger.warning("Deribit fallback mode: -20 penalty applied")

        result.final_score = max(0.0, min(100.0, final))

        # ── Decision ─────────────────────────────────────────────────────────
        threshold = (
            self._thresholds.deribit_fallback_min_score
            if inputs.deribit_fallback_mode
            else self._thresholds.min_institutional_score
        )
        if result.final_score >= threshold:
            result.decision = TradeDecision.TRADE_CANDIDATE
        elif result.final_score >= self._thresholds.watch_institutional_score:
            result.decision = TradeDecision.WATCH
        else:
            result.decision = TradeDecision.NO_TRADE

        logger.debug(
            "InstitutionalScorer [%s]: RAW=%.1f CORR_ADJ=%.1f FINAL=%.1f "
            "decision=%s bias=%s families=%d",
            asset,
            result.raw_score, result.correlation_adjusted_score, result.final_score,
            result.decision.name, result.bias, families_active,
        )

        self._last_score = result
        return result

    @property
    def last_score(self) -> Optional[InstitutionalScore]:
        return self._last_score

    def is_trade_candidate(self) -> bool:
        return (
            self._last_score is not None
            and self._last_score.decision == TradeDecision.TRADE_CANDIDATE
        )

    def get_final_score(self) -> float:
        return self._last_score.final_score if self._last_score else 0.0


