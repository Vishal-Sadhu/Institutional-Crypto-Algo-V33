"""ML challenger framework. Infrastructure only — no training, no installs."""
from __future__ import annotations

from ml.contracts import (
    DECISION_INFLUENCE,
    EVENT_DRIVEN_JOIN,
    INCUMBENT_ALIGN,
    TARGET_CONTRACT,
    TRAINING_SAMPLE_GATE,
    DatasetSpec,
    all_feature_eligibility,
)
from ml.evaluate import ChallengerIncumbentPlan
from ml.loader import CausalRow, assemble_from_maps, join_declared_feature
from ml.promotion import may_promote, promotion_blockers, walk_forward_status
from ml.readiness import store_readiness
from ml.splits import split_at_cut
from ml.transforms import IdentityTransform

__all__ = [
    "DECISION_INFLUENCE",
    "EVENT_DRIVEN_JOIN",
    "INCUMBENT_ALIGN",
    "TARGET_CONTRACT",
    "TRAINING_SAMPLE_GATE",
    "DatasetSpec",
    "CausalRow",
    "IdentityTransform",
    "ChallengerIncumbentPlan",
    "all_feature_eligibility",
    "assemble_from_maps",
    "join_declared_feature",
    "split_at_cut",
    "store_readiness",
    "may_promote",
    "promotion_blockers",
    "walk_forward_status",
]
