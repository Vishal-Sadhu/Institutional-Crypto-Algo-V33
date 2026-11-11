"""Batch-1 historical reconstructability. PROXY is never EXACT."""
from __future__ import annotations

from enum import Enum


class ReconstructionClass(str, Enum):
    EXACT = "EXACT"
    DERIVED = "DERIVED"
    PROXY = "PROXY"
    BLOCKED = "BLOCKED"


# Current live ScoreInputs vs Phase 5/6/7. Weight-0 placeholders are unused, not data.
BATCH1_INPUT_CLASS: dict[str, ReconstructionClass] = {
    "phase6_feature_values": ReconstructionClass.EXACT,
    "phase7_return_bps": ReconstructionClass.EXACT,
    "phase5_funding_rate_next_funding": ReconstructionClass.EXACT,
    "gex_score": ReconstructionClass.BLOCKED,
    "vanna_score": ReconstructionClass.BLOCKED,
    "charm_score": ReconstructionClass.BLOCKED,
    "vanna_charm_combined": ReconstructionClass.BLOCKED,
    "gex_flip_valid": ReconstructionClass.BLOCKED,
    "cvd_score": ReconstructionClass.BLOCKED,
    "liquidity_score": ReconstructionClass.BLOCKED,
    "cross_exchange_confirmation": ReconstructionClass.BLOCKED,
    "cross_exchange_conflict": ReconstructionClass.BLOCKED,
    "data_quality_score": ReconstructionClass.BLOCKED,
    "oi_funding_score": ReconstructionClass.PROXY,
    "deribit_net_gex_usd": ReconstructionClass.PROXY,
    "tape_cvd_1s": ReconstructionClass.PROXY,
    "options_flow_score": ReconstructionClass.EXACT,  # unused, weight 0
    "liquidation_score": ReconstructionClass.EXACT,
    "market_structure_score": ReconstructionClass.EXACT,
    "orderflow_score": ReconstructionClass.EXACT,
    "footprint_score": ReconstructionClass.EXACT,
}
