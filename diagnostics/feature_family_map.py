"""Phase 2 institutional feature-family map.

Declarative observability contract. No weights. No IC. No ScoreInputs fields.
Does not import scoring, risk, or execution.
"""
from __future__ import annotations

from typing import Dict, Tuple

# Production ScoreInputs components (incumbent). Not Wave1.
PRODUCTION_FAMILIES: Tuple[str, ...] = (
    "OPTIONS",
    "FLOW",
    "POSITIONING",
    "ORDERBOOK",
    "CROSS_VENUE",
    "DATA_QUALITY",
)

# Feature-store / Wave keys. Decision influence is NONE until Phase 11 promotion.
# role: SHADOW_OBSERVABILITY | NOT_SCORE_READY | PRODUCTION_DECISION | FUTURE_SHADOW_CANDIDATE
# normalization: inherent class or NORMALIZATION_UNRESOLVED / NONE_NEEDED

WAVE1A: Tuple[str, ...] = (
    "delta_ofi_l1_snapshot_proxy_1s",
    "delta_ofi_proxy_accel_1s",
    "delta_l1_microprice_dev",
    "delta_l1_queue_pressure",
)
WAVE1B: Tuple[str, ...] = (
    "delta_sweep_aggressive_count_1s",
    "delta_sweep_l1_touch_progress_1s",
    "delta_sweep_evidence_proxy_1s",
    "delta_ofi_l1_snapshot_proxy_robust_z_1s",
    "delta_l1_microprice_dev_robust_z_1s",
)
FUNDING_OI_KEYS: Tuple[str, ...] = (
    "delta_funding_rate",
    "deribit_funding_rate",
    "delta_oi_usd",
    "deribit_oi_usd",
)
STORE_GEX_NOT_SCORE_READY: Tuple[str, ...] = (
    "deribit_net_gex_usd",
    "deribit_gamma_flip",
)

# FUTURE_SHADOW_CANDIDATE (not implemented): delta_oi, oi velocity/accel,
# funding x OI, price x OI expansion, cross-venue OI divergence,
# options net OI vs perp OI. Require 14-day join evidence first.

FEATURE_FAMILY: Dict[str, Dict[str, str]] = {
    # ── PRICE / STRUCTURE ──
    "delta_perp_mid": {
        "family": "PRICE_STRUCTURE", "kind": "state", "causal": "YES",
        "independent": "NO", "redundancy": "LEVEL_ONLY",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "PRICE_LEVEL_NOT_SCORE_READY",
    },
    "deribit_perp_mid": {
        "family": "PRICE_STRUCTURE", "kind": "state", "causal": "YES",
        "independent": "NO", "redundancy": "LEVEL_ONLY",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "PRICE_LEVEL_NOT_SCORE_READY",
    },
    "delta_perp_bbo_spread_pct": {
        "family": "PRICE_STRUCTURE", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_LIQUIDITY",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "PERCENT_ALREADY",
    },
    "deribit_perp_bbo_spread_pct": {
        "family": "PRICE_STRUCTURE", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_LIQUIDITY",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "PERCENT_ALREADY",
    },
    "xex_perp_price_discrepancy_pct": {
        "family": "CROSS_VENUE", "kind": "derived", "causal": "YES",
        "independent": "YES", "redundancy": "WITH_LIVE_BASIS_ENGINE",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "PERCENT_ALREADY",
    },
    # ── ORDERBOOK ──
    "delta_book_imbalance": {
        "family": "ORDERBOOK", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "NESTED_WITH_QUEUE_PRESSURE",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "BOUNDED_SIGNED",
    },
    "deribit_book_imbalance": {
        "family": "ORDERBOOK", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "CROSS_VENUE_IMB",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "BOUNDED_SIGNED",
    },
    "delta_l1_queue_pressure": {
        "family": "ORDERBOOK", "kind": "derived", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "L1_SUBSET_OF_BOOK_IMBALANCE",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "BOUNDED_SIGNED",
    },
    "delta_l1_microprice_dev": {
        "family": "ORDERBOOK", "kind": "derived", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_QUEUE_AND_OFI",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "RELATIVE_FRACTION",
    },
    # ── FLOW / TAPE ──
    "delta_tape_cvd_1s": {
        "family": "FLOW", "kind": "flow", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_LIVE_CVD_ENGINE",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_FLOW_UNRESOLVED",
    },
    "deribit_tape_cvd_1s": {
        "family": "FLOW", "kind": "flow", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_LIVE_CVD_ENGINE",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_FLOW_UNRESOLVED",
    },
    "composite_cvd_1s": {
        "family": "FLOW", "kind": "derived", "causal": "YES",
        "independent": "NO", "redundancy": "NESTED_DELTA_DERIBIT_CVD",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_FLOW_UNRESOLVED",
    },
    "delta_tape_velocity_1s": {
        "family": "FLOW", "kind": "flow", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_DIAGNOSTIC_TAPE",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_FLOW_UNRESOLVED",
    },
    "deribit_tape_velocity_1s": {
        "family": "FLOW", "kind": "flow", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "SPARSE_STALE_HEAVY",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_FLOW_UNRESOLVED",
    },
    "delta_ofi_l1_snapshot_proxy_1s": {
        "family": "FLOW", "kind": "proxy", "causal": "YES_INGEST_ORDERED",
        "independent": "PARTIAL", "redundancy": "PARENT_OF_ACCEL_AND_OFI_Z",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "NORMALIZATION_UNRESOLVED",
    },
    "delta_ofi_proxy_accel_1s": {
        "family": "FLOW", "kind": "derived", "causal": "YES",
        "independent": "NO", "redundancy": "NESTED_IN_OFI",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "NORMALIZATION_UNRESOLVED",
    },
    "delta_ofi_l1_snapshot_proxy_robust_z_1s": {
        "family": "FLOW", "kind": "derived", "causal": "YES_PAST_ONLY",
        "independent": "NO", "redundancy": "NORMALIZED_CHILD_OF_OFI",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "ROBUST_Z_ALREADY",
    },
    "delta_l1_microprice_dev_robust_z_1s": {
        "family": "ORDERBOOK", "kind": "derived", "causal": "YES_PAST_ONLY",
        "independent": "NO", "redundancy": "NORMALIZED_CHILD_OF_MICROPRICE",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "ROBUST_Z_ALREADY",
    },
    # ── AGGRESSIVE FLOW ──
    "delta_sweep_aggressive_count_1s": {
        "family": "TAPE_AGGRESSIVE", "kind": "proxy", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "COMPONENT_OF_SWEEP_EVIDENCE",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "NORMALIZATION_UNRESOLVED",
    },
    "delta_sweep_l1_touch_progress_1s": {
        "family": "TAPE_AGGRESSIVE", "kind": "proxy", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "COMPONENT_OF_SWEEP_EVIDENCE",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "COUNT_SIGNED",
    },
    "delta_sweep_evidence_proxy_1s": {
        "family": "TAPE_AGGRESSIVE", "kind": "proxy", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "COINCIDENCE_OF_COUNT_TOUCH_MID",
        "decision": "NONE", "role": "SHADOW_OBSERVABILITY",
        "normalization": "SIGNED_UNIT",
    },
    # ── POSITIONING ──
    "delta_funding_rate": {
        "family": "POSITIONING", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_LIVE_OI_FUNDING_HEURISTIC",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "RATE_ALREADY",
    },
    "deribit_funding_rate": {
        "family": "POSITIONING", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "CROSS_VENUE_FUNDING",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "RATE_ALREADY",
    },
    "delta_oi_usd": {
        "family": "POSITIONING", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "LEVEL_NEEDS_DELTA",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_LEVEL_NOT_SCORE_READY",
    },
    "deribit_oi_usd": {
        "family": "POSITIONING", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "LEVEL_NEEDS_DELTA",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_LEVEL_NOT_SCORE_READY",
    },
    "deribit_net_oi_usd": {
        "family": "OPTIONS", "kind": "state", "causal": "YES",
        "independent": "YES", "redundancy": "OPTIONS_VS_PERP_OI",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "USD_LEVEL_NOT_SCORE_READY",
    },
    # ── OPTIONS (store path — live DealerGEX is separate) ──
    "deribit_atm_iv": {
        "family": "OPTIONS", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "WITH_LIVE_GEX_IV",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "IV_FRACTION",
    },
    "deribit_call_volume_ratio": {
        "family": "OPTIONS", "kind": "state", "causal": "YES",
        "independent": "PARTIAL", "redundancy": "OPTIONS_FLOW_PLACEHOLDER",
        "decision": "NONE_DIRECT", "role": "SHADOW_OBSERVABILITY",
        "normalization": "BOUNDED_SIGNED",
    },
    "deribit_net_gex_usd": {
        "family": "OPTIONS", "kind": "state", "causal": "STORE_DEGRADED",
        "independent": "NO", "redundancy": "LIVE_DEALER_GEX_IS_AUTHORITATIVE",
        "decision": "NONE", "role": "NOT_SCORE_READY",
        "normalization": "NOT_APPLICABLE",
    },
    "deribit_gamma_flip": {
        "family": "OPTIONS", "kind": "state", "causal": "STORE_DEGRADED",
        "independent": "NO", "redundancy": "LIVE_DEALER_GEX_FLIP_IS_AUTHORITATIVE",
        "decision": "NONE", "role": "NOT_SCORE_READY",
        "normalization": "NOT_APPLICABLE",
    },
}

FUTURE_SHADOW_CANDIDATES: Tuple[str, ...] = (
    "delta_oi_usd_change",
    "oi_velocity",
    "oi_acceleration",
    "funding_times_oi",
    "price_oi_expansion",
    "cross_venue_oi_divergence",
    "options_net_oi_vs_perp_oi",
)
