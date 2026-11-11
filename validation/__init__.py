"""Narrow Phase 11 statistical validation (feature-level). Not Batch-1. Not LIVE."""
from __future__ import annotations

from validation.classify import ReconstructionClass
from validation.eventrisk_replay import replay_funding_event_risk
from validation.joins import (
    join_event_driven_asof,
    join_one_second_feature,
    select_closed_bucket,
)
from validation.metadata import (
    FeatureLevelReport,
    build_narrow_feature_report,
    interpret_readiness,
)
from validation.semantics import (
    DEFAULT_EMBARGO_MS,
    MIN_HISTORY_MS,
    PURGE_MS,
    all_horizons_persist_ready_at,
    embargo_until_ms,
    last_closed_grid_right_edge,
    path_complete_at,
    purge_until_ms,
)
from validation.stats import (
    history_sufficiency,
    make_sample,
    non_overlapping_samples,
    pearson_ic,
    signal_edge_curve,
)

__all__ = [
    "ReconstructionClass",
    "replay_funding_event_risk",
    "join_one_second_feature",
    "join_event_driven_asof",
    "select_closed_bucket",
    "path_complete_at",
    "all_horizons_persist_ready_at",
    "purge_until_ms",
    "embargo_until_ms",
    "last_closed_grid_right_edge",
    "PURGE_MS",
    "DEFAULT_EMBARGO_MS",
    "MIN_HISTORY_MS",
    "history_sufficiency",
    "make_sample",
    "non_overlapping_samples",
    "pearson_ic",
    "signal_edge_curve",
    "FeatureLevelReport",
    "build_narrow_feature_report",
    "interpret_readiness",
]
