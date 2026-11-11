"""Bias research review — incumbent only. No new bias engine.

Live directional bias is CrossExchangeAnalysis.net_bias.
SHADOW regime compose does not emit bias.
Does not import scorer, risk, or execution.
"""
from __future__ import annotations

from typing import Dict, Mapping

DECISION_INFLUENCE = "NONE"

INCUMBENT_BIAS = "analytics.delta_vs_deribit_engine.CrossExchangeAnalysis.net_bias"
INCUMBENT_PATH = "main_async.build_score_inputs: inp.bias = cross_result.net_bias.name"

BIAS_REVIEW: Dict[str, Dict[str, str]] = {
    "cross_exchange_net_bias": {
        "provenance": INCUMBENT_BIAS,
        "verdict": "KEEP",
        "role": "PRODUCTION_DIRECTION",
        "notes": "Weighted venue-metric bull vs bear; NEUTRAL if neither dominates by 1.2x",
    },
    "score_inputs.bias": {
        "provenance": INCUMBENT_PATH,
        "verdict": "KEEP",
        "role": "COPY_OF_NET_BIAS",
        "notes": "InstitutionalScorer copies inputs.bias; does not recompute direction",
    },
    "shadow_regime.bias": {
        "provenance": "diagnostics.shadow_regime",
        "verdict": "KEEP",
        "role": "NONE_EMITTED",
        "notes": "Compose journals disagreement flags, not BULLISH/BEARISH",
    },
    "clock_bias": {
        "provenance": "shadow_session / shadow_day_pattern",
        "verdict": "UNRESOLVED",
        "role": "TIME_AS_SIGNAL_UNRESOLVED",
        "notes": "Session clock is REFERENCE_CONTEXT_ONLY",
    },
    "cvd_only_bias": {
        "provenance": "removed backtest substitute",
        "verdict": "REJECT",
        "role": "UNJUSTIFIED_DECISION_RULE",
        "notes": "CVD>=60/<=40 as sole bias is forbidden",
    },
    "adx_rsi_ema_bias": {
        "provenance": "data_collector / research",
        "verdict": "REJECT",
        "role": "RETAIL",
        "notes": "Not wired into main_async",
    },
}

NO_NEW_BIAS_ENGINE = True


def row(key: str) -> Mapping[str, str]:
    return BIAS_REVIEW[key]
