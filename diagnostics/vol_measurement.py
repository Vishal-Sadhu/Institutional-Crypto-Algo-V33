"""Volatility measurement contract — raw evidence only.

No vol regime engine. No HIGH/LOW/QUIET bins. No ATR-as-alpha.
Does not import scorer, risk, or execution.
"""
from __future__ import annotations

from typing import Dict, Mapping

DECISION_INFLUENCE = "NONE"


class Kind:
    NATIVE = "NATIVE"
    PROXY = "PROXY"
    DERIVED = "DERIVED"


class Verdict:
    KEEP = "KEEP"
    NESTED = "NESTED"
    SHADOW_ONLY = "SHADOW-ONLY"
    REJECT = "REJECT"
    UNRESOLVED = "UNRESOLVED"


VOL_MEASUREMENT: Dict[str, Dict[str, str]] = {
    "phase7_return_bps": {
        "provenance": "labels.label_manifest / Phase 7 label store",
        "kind": Kind.NATIVE,
        "verdict": Verdict.KEEP,
        "role": "FORWARD_PATH_OUTCOME_NOT_VOL_REGIME",
        "bin": "NONE",
    },
    "grid_step_return_bps": {
        "provenance": "ml.representations.grid_step_return_bps",
        "kind": Kind.DERIVED,
        "verdict": Verdict.KEEP,
        "role": "PATH_STEP_RAW",
        "bin": "NONE",
    },
    "move.displacement_bps": {
        "provenance": "diagnostics.shadow_move",
        "kind": Kind.DERIVED,
        "verdict": Verdict.SHADOW_ONLY,
        "role": "PATH_DISPLACEMENT_RAW",
        "bin": "NONE",
    },
    "lead_lag.delta_ret_1s_pct": {
        "provenance": "diagnostics.lead_lag",
        "kind": Kind.NATIVE,
        "verdict": Verdict.SHADOW_ONLY,
        "role": "L1_RETURN_RAW",
        "bin": "NONE",
    },
    "shadow_signal.regime_rv_bps": {
        "provenance": "diagnostics.shadow_signal 5m std log mid",
        "kind": Kind.DERIVED,
        "verdict": Verdict.SHADOW_ONLY,
        "role": "RV_RAW",
        "bin": "NONE — QUIET/NORMAL label is a diagnostic gate, not a vol regime",
    },
    "shadow_signal.regime_quiet": {
        "provenance": "QUIET_RV_BPS=1.5 invented cut",
        "kind": Kind.PROXY,
        "verdict": Verdict.REJECT,
        "role": "VOL_BIN_FORBIDDEN_IN_REGIME_MATRIX",
        "bin": "REJECT",
    },
    "live_atr_1p5pct": {
        "provenance": "risk.risk_manager.LIVE_ATR_PROXY_FRACTION",
        "kind": Kind.PROXY,
        "verdict": Verdict.KEEP,
        "role": "RISK_GEOMETRY_ONLY",
        "bin": "NOT_TRUE_ATR",
    },
    "session.volatility_response": {
        "provenance": "diagnostics.shadow_session",
        "kind": Kind.NATIVE,
        "verdict": Verdict.UNRESOLVED,
        "role": "VOLATILITY_RESPONSE_UNRESOLVED",
        "bin": "NONE",
    },
    "data_collector.iv_rank_bins": {
        "provenance": "data_collector.RegimeClassifier iv_rank 70/30",
        "kind": Kind.PROXY,
        "verdict": Verdict.REJECT,
        "role": "ORPHAN_RETAIL_VOL_REGIME",
        "bin": "REJECT",
    },
}

NO_VOL_JOURNAL = (
    "Raw RV/returns already on V33_SHADOW_SIGNAL / LEAD_LAG / MOVE / REGIME. "
    "A second vol CSV would double-count. Phase 7 lives in labels.sqlite3."
)


def row(key: str) -> Mapping[str, str]:
    return VOL_MEASUREMENT[key]
