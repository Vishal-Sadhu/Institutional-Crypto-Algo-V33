"""ML challenger contracts. No training, no package imports, no production influence.

Reuses Phase 6/7 manifests and Phase 11 label-target vocabulary.
Does not invent sample-size gates, binary cutoffs, or split percentages.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from diagnostics.feature_family_map import (
    FEATURE_FAMILY,
    STORE_GEX_NOT_SCORE_READY,
    WAVE1A,
    WAVE1B,
)
from features.feature_manifest import GRID_EVENT_MS, GRID_FAST_MS, GRID_OPTIONS_MS, MANIFEST, MANIFEST_BY_KEY
from labels.label_manifest import HORIZONS_MS, LABEL_VERSION, definition_hash as label_definition_hash
from validation.metadata import LabelTarget
from validation.semantics import DEFAULT_EMBARGO_MS, MIN_HISTORY_MS, PURGE_MS

DECISION_INFLUENCE = "NONE"
TARGET_CONTRACT = LabelTarget.RAW_RETURN_BPS.value
TRAINING_SAMPLE_GATE = "TRAINING_SAMPLE_GATE_UNRESOLVED"
EVENT_DRIVEN_JOIN = "EVENT_DRIVEN_ASOF_TTL"
INCUMBENT_ALIGN = "INCUMBENT_ALIGNED_TO_SIGNAL_EVENT"
INCUMBENT_LABEL_SLACK = "LABEL_GRID_SLACK_LT_1S"
REGIME_STATUS = "REGIME_STRATIFICATION_PARTIAL"
HIGH_CONVICTION_ML = "HIGH_CONVICTION_SIZE_ESCALATION_UNRESOLVED"
ML_SHADOW_JOURNAL = "V33_ML_CHALLENGER.csv"
PAPER_AB_JOURNAL = "V33_PAPER_AB.csv"
CHALLENGER_CSV_REUSE = "DO_NOT_OVERLOAD_V33_SHADOW_CHALLENGER"
MOVE_EVENT_THRESHOLD = "MOVE_EVENT_THRESHOLD_UNRESOLVED"
DRIFT_THRESHOLD = "DRIFT_DECISION_THRESHOLD_UNRESOLVED"
HYPOTHETICAL_PNL = "HYPOTHETICAL_CHALLENGER_PNL_CONTRACT_UNRESOLVED"
STORE_GEX_REASON = (
    "LIVE_DEALER_GEX_IS_AUTHORITATIVE; store options-grid snapshot lacks "
    "gex_valid/greeks_valid/flip_valid and dual-venue flip check"
)

SHADOW_WAVE = set(WAVE1A) | set(WAVE1B)
STORE_GEX = set(STORE_GEX_NOT_SCORE_READY)

# Default 1s causal candidates: not Wave, not nested composite, not raw mids,
# not store-GEX, not event-driven. Not a promotion list.
DEFAULT_FAST_KEYS: Tuple[str, ...] = (
    "delta_perp_bbo_spread_pct",
    "delta_book_imbalance",
    "deribit_perp_bbo_spread_pct",
    "deribit_book_imbalance",
    "delta_tape_cvd_1s",
    "delta_tape_velocity_1s",
    "xex_perp_price_discrepancy_pct",
)


class FeatureEligibility(str, Enum):
    PHASE11_JOIN_CAPABLE = "PHASE11_JOIN_CAPABLE"
    SHADOW_ONLY = "SHADOW_ONLY"
    PROXY = "PROXY"
    DEGRADED = "DEGRADED"
    STALE_PRONE = "STALE_PRONE"
    UNIT_AMBIGUOUS = "UNIT_AMBIGUOUS"
    REDUNDANT_NESTED = "REDUNDANT_NESTED"
    UNSUITABLE_LEVEL = "UNSUITABLE_LEVEL"
    EVENT_JOIN_UNRESOLVED = "EVENT_JOIN_UNRESOLVED"
    EVENT_ASOF_TTL = "EVENT_ASOF_TTL"
    OPTIONS_GRID = "OPTIONS_GRID"
    LEVEL_AS_GRID_STEP_RETURN = "LEVEL_AS_GRID_STEP_RETURN"
    LEVEL_AS_EVENT_DELTA = "LEVEL_AS_EVENT_DELTA"


class NormalizationAdvice(str, Enum):
    IDENTITY_DEFAULT = "IDENTITY_DEFAULT"
    ALREADY_BOUNDED = "ALREADY_BOUNDED"
    ALREADY_ROBUST_Z = "ALREADY_ROBUST_Z"
    TRAIN_ONLY_IF_LINEAR = "TRAIN_ONLY_IF_LINEAR"
    DO_NOT_FIT_FULL_SAMPLE = "DO_NOT_FIT_FULL_SAMPLE"
    CLIPPING_UNRESOLVED = "CLIPPING_UNRESOLVED"


class TrainingStatus(str, Enum):
    FRAMEWORK_READY_DATA_PENDING = "FRAMEWORK_READY_DATA_PENDING"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    BLOCKED_BY_CONTRACT = "BLOCKED_BY_CONTRACT"


@dataclass(frozen=True)
class FeatureEligibilityRow:
    feature_key: str
    grid_ms: int
    definition_hash: str
    family: str
    role: str
    kind: str
    redundancy: str
    normalization_declared: str
    eligibility: Tuple[str, ...]
    include_in_default_1s: bool
    wave_shadow: bool
    unit_status: str
    notes: str


def classify_feature(feature_key: str) -> FeatureEligibilityRow:
    spec = MANIFEST_BY_KEY[feature_key]
    fam = FEATURE_FAMILY.get(feature_key, {})
    tags = []
    notes = []
    if spec.grid_ms == GRID_FAST_MS:
        tags.append(FeatureEligibility.PHASE11_JOIN_CAPABLE.value)
    elif spec.grid_ms == GRID_OPTIONS_MS:
        tags.append(FeatureEligibility.OPTIONS_GRID.value)
        notes.append("use select_closed_bucket; not T-1000")
    elif spec.grid_ms == GRID_EVENT_MS:
        tags.append(FeatureEligibility.EVENT_ASOF_TTL.value)
        notes.append(EVENT_DRIVEN_JOIN + f"; ttl_ms={spec.ttl_ms}")
        if fam.get("normalization") == "RATE_ALREADY":
            notes.append("rate usable after as-of join; not in default 1s spec (sparse)")
        if fam.get("normalization") == "USD_LEVEL_NOT_SCORE_READY":
            notes.append("raw OI excluded; event-to-event relative change only")
    if feature_key in SHADOW_WAVE:
        tags.append(FeatureEligibility.SHADOW_ONLY.value)
    if fam.get("kind") == "proxy" or "PROXY" in (spec.definition or "").upper():
        tags.append(FeatureEligibility.PROXY.value)
    if feature_key in STORE_GEX or fam.get("role") == "NOT_SCORE_READY":
        tags.append(FeatureEligibility.DEGRADED.value)
    red = fam.get("redundancy") or ""
    if red.startswith("NESTED") or red.startswith("NORMALIZED_CHILD") or red.startswith("PARENT_OF"):
        tags.append(FeatureEligibility.REDUNDANT_NESTED.value)
    if red == "LEVEL_ONLY" or fam.get("normalization") in (
        "PRICE_LEVEL_NOT_SCORE_READY",
        "USD_LEVEL_NOT_SCORE_READY",
    ):
        tags.append(FeatureEligibility.UNSUITABLE_LEVEL.value)
        if spec.grid_ms == GRID_FAST_MS:
            tags.append(FeatureEligibility.LEVEL_AS_GRID_STEP_RETURN.value)
            notes.append("raw level excluded; 1-step grid return allowed")
        elif spec.grid_ms == GRID_EVENT_MS:
            tags.append(FeatureEligibility.LEVEL_AS_EVENT_DELTA.value)
            notes.append("raw level excluded; event-to-event relative change allowed")
    if "SPARSE_STALE" in red:
        tags.append(FeatureEligibility.STALE_PRONE.value)
    norm = fam.get("normalization") or "NORMALIZATION_UNRESOLVED"
    unit = "UNIT_KNOWN" if norm not in ("NORMALIZATION_UNRESOLVED", "NOT_APPLICABLE", "") else "UNIT_AMBIGUOUS"
    if unit == "UNIT_AMBIGUOUS":
        tags.append(FeatureEligibility.UNIT_AMBIGUOUS.value)
    include = (
        spec.grid_ms == GRID_FAST_MS
        and feature_key in DEFAULT_FAST_KEYS
        and FeatureEligibility.SHADOW_ONLY.value not in tags
        and FeatureEligibility.DEGRADED.value not in tags
        and FeatureEligibility.UNSUITABLE_LEVEL.value not in tags
    )
    return FeatureEligibilityRow(
        feature_key=feature_key,
        grid_ms=int(spec.grid_ms),
        definition_hash=spec.definition_hash,
        family=str(fam.get("family") or ""),
        role=str(fam.get("role") or ""),
        kind=str(fam.get("kind") or spec.kind),
        redundancy=red,
        normalization_declared=norm,
        eligibility=tuple(tags),
        include_in_default_1s=include,
        wave_shadow=feature_key in SHADOW_WAVE,
        unit_status=unit,
        notes="; ".join(notes),
    )


def all_feature_eligibility() -> Tuple[FeatureEligibilityRow, ...]:
    return tuple(classify_feature(s.feature_key) for s in MANIFEST)


def feature_manifest_hash(keys: Sequence[str]) -> str:
    payload = []
    for k in keys:
        spec = MANIFEST_BY_KEY[k]
        payload.append({"key": k, "version": spec.feature_version, "hash": spec.definition_hash})
    canon = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class DatasetSpec:
    """Causal 1s dataset contract. Default keys are not a production feature set."""
    underlyings: Tuple[str, ...] = ("BTC", "ETH")
    horizon_ms: int = 5_000
    feature_keys: Tuple[str, ...] = DEFAULT_FAST_KEYS
    label_status_ok: str = "OK"
    feature_status_ok: str = "REAL"
    include_shadow_wave: bool = False
    require_all_features_joined: bool = True
    label_version: int = LABEL_VERSION
    target: str = TARGET_CONTRACT
    decision_influence: str = DECISION_INFLUENCE

    def __post_init__(self) -> None:
        if int(self.horizon_ms) not in HORIZONS_MS:
            raise ValueError(f"horizon_ms must be one of {HORIZONS_MS}")
        if self.target != TARGET_CONTRACT:
            raise ValueError("only RAW_RETURN_BPS is a verified label target")
        if self.decision_influence != DECISION_INFLUENCE:
            raise ValueError("ML challenger decision_influence must remain NONE")
        if self.include_shadow_wave:
            raise ValueError("Wave1 remains SHADOW-only; do not include in default ML spec")
        for k in self.feature_keys:
            if k not in MANIFEST_BY_KEY:
                raise ValueError(f"unknown feature_key {k}")
            if k in SHADOW_WAVE:
                raise ValueError(f"Wave feature {k} is SHADOW-only")
            if MANIFEST_BY_KEY[k].grid_ms != GRID_FAST_MS:
                raise ValueError(f"{k} is not a 1s feature; default loader is T-1000 only")

    @property
    def feature_manifest_hash(self) -> str:
        return feature_manifest_hash(self.feature_keys)

    @property
    def label_definition_hash(self) -> str:
        return label_definition_hash()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "underlyings": list(self.underlyings),
            "horizon_ms": int(self.horizon_ms),
            "feature_keys": list(self.feature_keys),
            "label_status_ok": self.label_status_ok,
            "feature_status_ok": self.feature_status_ok,
            "include_shadow_wave": self.include_shadow_wave,
            "require_all_features_joined": self.require_all_features_joined,
            "label_version": int(self.label_version),
            "target": self.target,
            "label_definition_hash": self.label_definition_hash,
            "feature_manifest_hash": self.feature_manifest_hash,
            "decision_influence": self.decision_influence,
            "join": "join_one_second_feature T-1000",
            "forward_fill": False,
        }


@dataclass(frozen=True)
class DatasetManifest:
    spec: DatasetSpec
    n_rows: int
    n_dropped_label: int
    n_dropped_join: int
    first_ts_ms: Optional[float]
    last_ts_ms: Optional[float]
    span_ms: float
    underlyings: Tuple[str, ...]
    hash_ok: bool
    hash_mismatch: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "spec": self.spec.to_dict(),
            "n_rows": int(self.n_rows),
            "n_dropped_label": int(self.n_dropped_label),
            "n_dropped_join": int(self.n_dropped_join),
            "first_ts_ms": self.first_ts_ms,
            "last_ts_ms": self.last_ts_ms,
            "span_ms": float(self.span_ms),
            "underlyings": list(self.underlyings),
            "hash_ok": self.hash_ok,
            "hash_mismatch": list(self.hash_mismatch),
            "decision_influence": DECISION_INFLUENCE,
        }


@dataclass(frozen=True)
class ModelRunMetadata:
    """Future training metadata. Populated only when a run exists; none now."""
    training_window: Tuple[Optional[float], Optional[float]]
    validation_window: Tuple[Optional[float], Optional[float]]
    underlyings: Tuple[str, ...]
    horizon_ms: int
    feature_manifest_hash: str
    label_definition_hash: str
    model_type: str
    hyperparameters: Mapping[str, Any]
    n_train: int
    n_valid: int
    n_dropped: int
    metrics: Mapping[str, Any]
    trained: bool = False
    packages: Tuple[str, ...] = ()
    decision_influence: str = DECISION_INFLUENCE
    git_required: bool = False
    note: str = "git not required; hashes are the version key"

    def __post_init__(self) -> None:
        if self.trained:
            raise ValueError("this framework must not mark a trained run")
        if self.packages:
            raise ValueError("no ML packages in this phase")
        if self.decision_influence != DECISION_INFLUENCE:
            raise ValueError("decision_influence must remain NONE")


NORMALIZATION_DESIGN: Dict[str, str] = {
    "default": NormalizationAdvice.IDENTITY_DEFAULT.value,
    "trees": "no normalization by habit; IdentityTransform",
    "linear": NormalizationAdvice.TRAIN_ONLY_IF_LINEAR.value,
    "robust_z_features": NormalizationAdvice.ALREADY_ROBUST_Z.value,
    "bounded": NormalizationAdvice.ALREADY_BOUNDED.value,
    "clipping": NormalizationAdvice.CLIPPING_UNRESOLVED.value,
    "fit_scope": NormalizationAdvice.DO_NOT_FIT_FULL_SAMPLE.value,
    "collinearity": "declared nested families; do not fit full-sample correlation",
}

CANDIDATE_MODELS_REFERENCE: Tuple[str, ...] = (
    "Ridge — first linear baseline after history exists; needs train-only scale",
    "ElasticNet — only if Ridge is unstable and sample supports two penalties",
    "simple tree / depth-limited GBM — after linear baseline, no install this phase",
    "LightGBM / CatBoost — reference only; do not install",
    "TCN/LSTM — not justified at ~8h overlapping 1s labels",
)

MODEL_METRICS: Tuple[str, ...] = (
    "pearson_ic",  # reuse validation.stats.pearson_ic
    "mae",
    "rmse",
    "directional_hit_rate",
    "stability_by_time_block",
    "stability_by_symbol",
    "stability_by_horizon",
)

STRATEGY_METRICS_BLOCKED: str = (
    "STRATEGY_METRICS_REQUIRE_CAUSAL_PREDICTION_TO_TRADE_MAP"
)

PURGE_DEFAULT_MS = PURGE_MS
EMBARGO_DEFAULT_MS = DEFAULT_EMBARGO_MS
HISTORY_GATE_MS = MIN_HISTORY_MS
