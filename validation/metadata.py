"""Additive Phase 11 report metadata. Does not change IC, joins, or replay."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence

from config.execution_mode import ExecutionMode, resolve_execution_mode
from features.feature_store import FEATURE_SCHEMA_VERSION
from labels.label_manifest import LABEL_VERSION
from labels.label_store import LABEL_SCHEMA_VERSION
from storage.raw_event_store import SCHEMA_VERSION
from validation.classify import ReconstructionClass
from validation.semantics import (
    DEFAULT_EMBARGO_MS,
    OPTIONAL_EMBARGO_SENSITIVITY_MS,
    PURGE_MS,
    ValidationStatus,
)
from validation.stats import (
    CurvePoint,
    HistoryDecision,
    ValidationSample,
    history_sufficiency,
    non_overlapping_samples,
    pearson_ic,
    signal_edge_curve,
)

METADATA_SCHEMA_VERSION = "1"

_FORBIDDEN_CURVE_ALIASES = frozenset(
    {"pnl_curve", "equity_curve", "strategy_returns", "tradable_return", "pnl"}
)


class ValidationScope(str, Enum):
    NARROW_FEATURE_LEVEL = "NARROW_FEATURE_LEVEL"


class ScoreScope(str, Enum):
    """Closed vocab. Does not name Batch-1 as an available mode."""
    FEATURE_LEVEL_ONLY = "FEATURE_LEVEL_ONLY"


class SimulationMode(str, Enum):
    """Distinct from config.execution_mode.ExecutionMode (PAPER/LIVE/TESTNET)."""
    NOT_SIMULATED = "NOT_SIMULATED"


class PnlSemantics(str, Enum):
    SIGNAL_EDGE_DIAGNOSTIC = "SIGNAL_EDGE_DIAGNOSTIC"


class LabelTarget(str, Enum):
    RAW_RETURN_BPS = "RAW_RETURN_BPS"


class SamplingMode(str, Enum):
    NON_OVERLAPPING_CONFIRMATORY = "NON_OVERLAPPING_CONFIRMATORY"
    ALL_OVERLAPPING_DIAGNOSTIC = "ALL_OVERLAPPING_DIAGNOSTIC"


class FeatureValueProvenance(str, Enum):
    """Exactness of the persisted Phase 6 value — not Batch-1 scorer exactness."""
    EXACT_PERSISTED = "EXACT_PERSISTED"
    NOT_ATTACHED = "NOT_ATTACHED"


class MetadataStatus(str, Enum):
    COMPLETE = "COMPLETE"
    MISSING_OR_INCOMPLETE = "MISSING_OR_INCOMPLETE"
    UNKNOWN = "UNKNOWN"


class EmbargoPolicy(str, Enum):
    NONE = "NONE"
    OPTIONAL_SENSITIVITY = "OPTIONAL_SENSITIVITY"
    CONFIGURED = "CONFIGURED"


class PurgePolicy(str, Enum):
    PHASE7_FINALIZE = "PHASE7_FINALIZE"
    CONFIGURED = "CONFIGURED"


@dataclass(frozen=True)
class StoreSchemaVersions:
    """Ints from actual V3.2 schema constants / PRAGMA user_version only."""
    raw_schema_version: Optional[int] = None
    feature_schema_version: Optional[int] = None
    label_schema_version: Optional[int] = None
    label_version: Optional[int] = None
    observed_raw_user_version: Optional[int] = None
    observed_feature_user_version: Optional[int] = None
    observed_label_user_version: Optional[int] = None


@dataclass(frozen=True)
class ValidationCapabilities:
    full_batch1_validation_ready: bool = False
    production_trading_ready: bool = False

    def __post_init__(self) -> None:
        if self.full_batch1_validation_ready:
            raise ValueError("narrow Phase 11 cannot claim full Batch-1 validation")
        if self.production_trading_ready:
            raise ValueError("narrow Phase 11 cannot claim production trading ready")


@dataclass(frozen=True)
class RuntimeSnapshot:
    live_enabled: bool


@dataclass(frozen=True)
class ValidationMetadata:
    metadata_schema_version: str
    validation_scope: ValidationScope
    score_scope: ScoreScope
    simulation_mode: SimulationMode
    pnl_semantics: PnlSemantics
    label_target: LabelTarget
    sampling_mode: SamplingMode
    horizon_ms: int
    purge_ms: int
    embargo_ms: int
    history_status: ValidationStatus
    sample_count: int
    feature_key: str
    feature_value_provenance: FeatureValueProvenance
    data_window_start_ms: Optional[float]
    data_window_end_ms: Optional[float]
    purge_policy: PurgePolicy
    embargo_policy: EmbargoPolicy
    batch1_reconstruction_class: Optional[ReconstructionClass] = None
    store_schema_versions: Optional[StoreSchemaVersions] = None
    capabilities: ValidationCapabilities = field(default_factory=ValidationCapabilities)
    runtime: RuntimeSnapshot = field(default_factory=lambda: RuntimeSnapshot(live_enabled=False))

    def __post_init__(self) -> None:
        _validate_metadata(self)


def _validate_metadata(m: ValidationMetadata) -> None:
    if m.metadata_schema_version != METADATA_SCHEMA_VERSION:
        raise ValueError("unsupported metadata_schema_version")
    if m.horizon_ms <= 0:
        raise ValueError("horizon_ms must be positive")
    if m.purge_ms < 0 or m.embargo_ms < 0 or m.sample_count < 0:
        raise ValueError("purge_ms, embargo_ms, sample_count cannot be negative")
    if m.validation_scope is not ValidationScope.NARROW_FEATURE_LEVEL:
        raise ValueError("narrow reports require NARROW_FEATURE_LEVEL")
    if m.score_scope is not ScoreScope.FEATURE_LEVEL_ONLY:
        raise ValueError("narrow reports require FEATURE_LEVEL_ONLY")
    if m.simulation_mode is SimulationMode.NOT_SIMULATED:
        if m.pnl_semantics is not PnlSemantics.SIGNAL_EDGE_DIAGNOSTIC:
            raise ValueError("NOT_SIMULATED requires SIGNAL_EDGE_DIAGNOSTIC")
    if m.label_target is not LabelTarget.RAW_RETURN_BPS:
        raise ValueError("narrow reports require RAW_RETURN_BPS")
    if m.history_status not in (
        ValidationStatus.READY,
        ValidationStatus.INSUFFICIENT_HISTORY,
        ValidationStatus.BLOCKED,
    ):
        raise ValueError("history_status must use existing ValidationStatus vocabulary")
    if m.capabilities.full_batch1_validation_ready:
        raise ValueError("full_batch1_validation_ready must remain false")
    if m.capabilities.production_trading_ready:
        raise ValueError("production_trading_ready must remain false")
    if m.batch1_reconstruction_class in (
        ReconstructionClass.PROXY,
        ReconstructionClass.BLOCKED,
    ) and m.score_scope is not ScoreScope.FEATURE_LEVEL_ONLY:
        raise ValueError("PROXY/BLOCKED Batch-1 inputs cannot be scored as full Batch-1")


def code_store_schema_versions() -> StoreSchemaVersions:
    """Schema constants from V3.2 modules. Not placeholder strings."""
    return StoreSchemaVersions(
        raw_schema_version=int(SCHEMA_VERSION),
        feature_schema_version=int(FEATURE_SCHEMA_VERSION),
        label_schema_version=int(LABEL_SCHEMA_VERSION),
        label_version=int(LABEL_VERSION),
    )


def snapshot_live_enabled() -> bool:
    """Read-only. Never writes env or enables LIVE."""
    return resolve_execution_mode() is ExecutionMode.LIVE


def embargo_policy_for(embargo_ms: int) -> EmbargoPolicy:
    if embargo_ms == 0 or embargo_ms == DEFAULT_EMBARGO_MS:
        return EmbargoPolicy.NONE
    if embargo_ms == OPTIONAL_EMBARGO_SENSITIVITY_MS:
        return EmbargoPolicy.OPTIONAL_SENSITIVITY
    return EmbargoPolicy.CONFIGURED


def purge_policy_for(purge_ms: int) -> PurgePolicy:
    if purge_ms == PURGE_MS:
        return PurgePolicy.PHASE7_FINALIZE
    return PurgePolicy.CONFIGURED


def interpret_readiness(
    metadata: Optional[ValidationMetadata],
) -> Dict[str, Any]:
    """Missing/incomplete metadata never implies readiness."""
    if metadata is None:
        return {
            "metadata_status": MetadataStatus.MISSING_OR_INCOMPLETE.value,
            "scope_status": MetadataStatus.UNKNOWN.value,
            "full_batch1_validation_ready": False,
            "production_trading_ready": False,
            "live_enabled": False,
        }
    return {
        "metadata_status": MetadataStatus.COMPLETE.value,
        "scope_status": metadata.validation_scope.value,
        "full_batch1_validation_ready": False,
        "production_trading_ready": False,
        "live_enabled": bool(metadata.runtime.live_enabled),
    }


def _window_ms(history: HistoryDecision) -> tuple[Optional[float], Optional[float]]:
    start = None if history.first_ts_ms is None else float(history.first_ts_ms)
    end = None if history.last_ts_ms is None else float(history.last_ts_ms)
    return start, end


@dataclass(frozen=True)
class FeatureLevelReport:
    metadata: ValidationMetadata
    ic: Optional[float]
    signal_edge_curve: List[CurvePoint]
    history: HistoryDecision

    def to_dict(self) -> Dict[str, Any]:
        payload = {
            "metadata": _metadata_to_dict(self.metadata),
            "ic": self.ic,
            "signal_edge_curve": [
                {
                    "anchor_ts_ms": float(p.anchor_ts_ms),
                    "horizon_ms": int(p.horizon_ms),
                    "edge": float(p.edge),
                    "cumulative_edge": float(p.cumulative_edge),
                }
                for p in self.signal_edge_curve
            ],
            "history": {
                "status": self.history.status.value,
                "valid_observations": int(self.history.valid_observations),
                "first_ts_ms": None if self.history.first_ts_ms is None else float(self.history.first_ts_ms),
                "last_ts_ms": None if self.history.last_ts_ms is None else float(self.history.last_ts_ms),
                "span_ms": float(self.history.span_ms),
                "required_span_ms": int(self.history.required_span_ms),
                "reason": self.history.reason,
            },
        }
        _assert_no_pnl_aliases(payload)
        return payload


def _assert_no_pnl_aliases(payload: Dict[str, Any]) -> None:
    for alias in _FORBIDDEN_CURVE_ALIASES:
        if alias in payload:
            raise ValueError(f"forbidden P&L alias in report: {alias}")


def _metadata_to_dict(m: ValidationMetadata) -> Dict[str, Any]:
    stores = m.store_schema_versions
    store_payload = None
    if stores is not None:
        store_payload = {
            k: v for k, v in asdict(stores).items() if v is not None
        }
        for v in store_payload.values():
            if not isinstance(v, int):
                raise ValueError("store schema versions must be ints from V3.2")
    out: Dict[str, Any] = {
        "metadata_schema_version": m.metadata_schema_version,
        "validation_scope": m.validation_scope.value,
        "score_scope": m.score_scope.value,
        "simulation_mode": m.simulation_mode.value,
        "pnl_semantics": m.pnl_semantics.value,
        "label_target": m.label_target.value,
        "sampling_mode": m.sampling_mode.value,
        "horizon_ms": int(m.horizon_ms),
        "purge_ms": int(m.purge_ms),
        "embargo_ms": int(m.embargo_ms),
        "purge_policy": m.purge_policy.value,
        "embargo_policy": m.embargo_policy.value,
        "history_status": m.history_status.value,
        "sample_count": int(m.sample_count),
        "feature_key": m.feature_key,
        "feature_value_provenance": m.feature_value_provenance.value,
        "data_window_start_ms": m.data_window_start_ms,
        "data_window_end_ms": m.data_window_end_ms,
        "capabilities": {
            "full_batch1_validation_ready": False,
            "production_trading_ready": False,
        },
        "runtime": {
            "live_enabled": bool(m.runtime.live_enabled),
        },
    }
    if m.batch1_reconstruction_class is not None:
        out["batch1_reconstruction_class"] = m.batch1_reconstruction_class.value
    if store_payload is not None:
        out["store_schema_versions"] = store_payload
    return out


def build_narrow_feature_report(
    *,
    samples: Sequence[ValidationSample],
    feature_key: str,
    horizon_ms: int,
    purge_ms: int,
    embargo_ms: int,
    sampling_mode: SamplingMode,
    feature_value_provenance: FeatureValueProvenance,
    batch1_reconstruction_class: Optional[ReconstructionClass] = None,
    store_schema_versions: Optional[StoreSchemaVersions] = None,
) -> FeatureLevelReport:
    """Wrap existing stats. Does not alter pearson_ic / signal_edge_curve math."""
    if sampling_mode is SamplingMode.NON_OVERLAPPING_CONFIRMATORY:
        strided = non_overlapping_samples(samples)
        if [(s.anchor_ts_ms, s.horizon_ms, s.feature_key) for s in strided] != [
            (s.anchor_ts_ms, s.horizon_ms, s.feature_key) for s in samples
        ]:
            raise ValueError(
                "NON_OVERLAPPING_CONFIRMATORY requires samples already strided to horizon"
            )
    history = history_sufficiency(samples)
    start_ms, end_ms = _window_ms(history)
    metadata = ValidationMetadata(
        metadata_schema_version=METADATA_SCHEMA_VERSION,
        validation_scope=ValidationScope.NARROW_FEATURE_LEVEL,
        score_scope=ScoreScope.FEATURE_LEVEL_ONLY,
        simulation_mode=SimulationMode.NOT_SIMULATED,
        pnl_semantics=PnlSemantics.SIGNAL_EDGE_DIAGNOSTIC,
        label_target=LabelTarget.RAW_RETURN_BPS,
        sampling_mode=sampling_mode,
        horizon_ms=int(horizon_ms),
        purge_ms=int(purge_ms),
        embargo_ms=int(embargo_ms),
        history_status=history.status,
        sample_count=len(samples),
        feature_key=feature_key,
        feature_value_provenance=feature_value_provenance,
        data_window_start_ms=start_ms,
        data_window_end_ms=end_ms,
        purge_policy=purge_policy_for(int(purge_ms)),
        embargo_policy=embargo_policy_for(int(embargo_ms)),
        batch1_reconstruction_class=batch1_reconstruction_class,
        store_schema_versions=store_schema_versions,
        capabilities=ValidationCapabilities(),
        runtime=RuntimeSnapshot(live_enabled=snapshot_live_enabled()),
    )
    return FeatureLevelReport(
        metadata=metadata,
        ic=pearson_ic(samples),
        signal_edge_curve=signal_edge_curve(samples),
        history=history,
    )
