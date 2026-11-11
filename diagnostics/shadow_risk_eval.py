"""Risk + execution SHADOW evaluation contract.

Evaluates existing V33_SHADOW_EXIT / V33_SHADOW_SIZING journals only.
Does not change qty, stops, targets, routing, or LIVE.
Does not invent trail/runner/time-exit/regime-exit thresholds.
Does not import scorer or execution.
"""
from __future__ import annotations

from typing import Dict, Mapping

DECISION_INFLUENCE = "NONE"

INCUMBENT_STOP = "risk.risk_manager.RiskManager.check_stops"
INCUMBENT_SIZE = "risk.risk_manager.RiskManager.compute_position_size"
SHADOW_EXIT_JOURNAL = "V33_SHADOW_EXIT.csv"
SHADOW_SIZING_JOURNAL = "V33_SHADOW_SIZING.csv"

EVALUABLE: Dict[str, Dict[str, str]] = {
    "incumbent_stop_would_fire": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "KEEP",
        "status": "OBSERVABLE",
        "notes": "Counterfactual vs live price; does not close",
    },
    "incumbent_target_would_fire": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "KEEP",
        "status": "OBSERVABLE",
        "notes": "1.5R geometry at entry; not a new TP",
    },
    "mae_mfe_path": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "KEEP",
        "status": "OBSERVABLE",
        "notes": "Calibration still sample-gated",
    },
    "sizing_decomposition": {
        "journal": SHADOW_SIZING_JOURNAL,
        "verdict": "KEEP",
        "status": "OBSERVABLE",
        "notes": "Mirrors compute_position_size arithmetic only",
    },
    "atr_proxy_effect": {
        "journal": SHADOW_SIZING_JOURNAL,
        "verdict": "KEEP",
        "status": "ATR_PROXY_CONSTANT_EFFECT",
        "notes": "1.5% is risk geometry, not true ATR",
    },
    "proposed_trail": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "UNRESOLVED",
        "status": "TRAIL_DISTANCE_UNRESOLVED",
        "notes": "Do not invent a trail offset",
    },
    "runner_allocation": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "UNRESOLVED",
        "status": "RUNNER_ALLOCATION_UNRESOLVED",
        "notes": "Do not invent a split",
    },
    "time_exit": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "UNRESOLVED",
        "status": "TIME_EXIT_THRESHOLD_UNRESOLVED",
        "notes": "",
    },
    "regime_exit": {
        "journal": SHADOW_EXIT_JOURNAL,
        "verdict": "UNRESOLVED",
        "status": "REGIME_EXIT_UNRESOLVED",
        "notes": "",
    },
    "book_capacity": {
        "journal": SHADOW_SIZING_JOURNAL,
        "verdict": "UNRESOLVED",
        "status": "BOOK_CAPACITY_UNRESOLVED",
        "notes": "",
    },
}

NO_NEW_RISK_ENGINE = True
NO_NEW_EVAL_JOURNAL = (
    "Exit and sizing CSVs are the evaluation tape. A third journal would duplicate."
)


def row(key: str) -> Mapping[str, str]:
    return EVALUABLE[key]
