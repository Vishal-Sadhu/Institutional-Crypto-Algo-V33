"""Promotion / walk-forward / drift gate. Always blocked this phase.

Does not invent walk-forward window lengths. Caller must supply them to
ml.splits.expanding_splits. Does not promote SHADOW Wave1 or journals.
Does not train. Does not import scorer, risk, or execution.
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

from ml.contracts import (
    DECISION_INFLUENCE,
    DRIFT_THRESHOLD,
    MOVE_EVENT_THRESHOLD,
    TRAINING_SAMPLE_GATE,
)
from ml.readiness import store_readiness

PROMOTION_ALLOWED = False
PROMOTION_STATUS = "PROMOTION_BLOCKED"
WALK_FORWARD_WINDOWS = "WALK_FORWARD_WINDOWS_CALLER_SUPPLIED"
SHADOW_WAVE_UNPROMOTED = "SHADOW_WAVE_UNPROMOTED"


def promotion_blockers(datasets_dir: Any = None) -> Tuple[str, ...]:
    reasons = [
        PROMOTION_STATUS,
        TRAINING_SAMPLE_GATE,
        DRIFT_THRESHOLD,
        MOVE_EVENT_THRESHOLD,
        WALK_FORWARD_WINDOWS,
        SHADOW_WAVE_UNPROMOTED,
        "HYPOTHETICAL_CHALLENGER_PNL_CONTRACT_UNRESOLVED",
    ]
    if datasets_dir is not None:
        ready = store_readiness(datasets_dir)
        if not ready.get("training_ready"):
            reasons.append("TRAINING_NOT_READY")
        if ready.get("reason"):
            reasons.append(str(ready["reason"]))
    return tuple(reasons)


def may_promote(**_kwargs: Any) -> bool:
    return False


def walk_forward_status() -> Dict[str, Any]:
    return {
        "decision_influence": DECISION_INFLUENCE,
        "framework": "ml.splits.expanding_splits",
        "windows": WALK_FORWARD_WINDOWS,
        "drift_threshold": DRIFT_THRESHOLD,
        "promotion_allowed": PROMOTION_ALLOWED,
        "promotion_status": PROMOTION_STATUS,
        "note": "No default 70/30. No auto-promote of Location-Sequence or Wave1.",
    }
