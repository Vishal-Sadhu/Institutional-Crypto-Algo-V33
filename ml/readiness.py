"""Read-only ML/training readiness diagnostics over persisted Phase 6/7 stores."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from features.feature_manifest import MANIFEST_BY_KEY
from labels.label_manifest import definition_hash as label_definition_hash
from ml.contracts import (
    DECISION_INFLUENCE,
    HISTORY_GATE_MS,
    REGIME_STATUS,
    TARGET_CONTRACT,
    TRAINING_SAMPLE_GATE,
    TrainingStatus,
    all_feature_eligibility,
)
from validation.metadata import code_store_schema_versions
from validation.readers import Phase6FeatureReader, Phase7LabelReader
from validation.semantics import ValidationStatus, MIN_HISTORY_MS
from validation.stats import HistoryDecision, history_sufficiency
from validation.stats import ValidationSample


def _span_from_inventory(rows: List[Dict[str, Any]], status: Optional[str] = None) -> HistoryDecision:
    samples: List[ValidationSample] = []
    for r in rows:
        if status is not None and r.get("status") != status:
            continue
        t0 = r.get("t0_ms")
        t1 = r.get("t1_ms")
        if t0 is None or t1 is None:
            continue
        # Two sentinel samples so history_sufficiency can compute span.
        samples.append(ValidationSample(float(t0), 5000, 0.0, 0.0, "span"))
        if float(t1) != float(t0):
            samples.append(ValidationSample(float(t1), 5000, 0.0, 0.0, "span"))
    return history_sufficiency(samples, minimum_history_ms=MIN_HISTORY_MS)


def store_readiness(datasets_dir: Path) -> Dict[str, Any]:
    """Inventory + hash check. Does not join a full ML matrix (avoids WAL load)."""
    datasets_dir = Path(datasets_dir)
    feat_path = datasets_dir / "features.sqlite3"
    lab_path = datasets_dir / "labels.sqlite3"
    out: Dict[str, Any] = {
        "decision_influence": DECISION_INFLUENCE,
        "target_contract": TARGET_CONTRACT,
        "training_sample_gate": TRAINING_SAMPLE_GATE,
        "regime": REGIME_STATUS,
        "history_gate_ms": HISTORY_GATE_MS,
        "feature_store_exists": feat_path.exists(),
        "label_store_exists": lab_path.exists(),
        "schema": None,
        "feature_hash_mismatch": [],
        "label_hash_ok": None,
        "feature_inventory": [],
        "label_inventory": [],
        "feature_span": None,
        "label_span_ok": None,
        "training_status": TrainingStatus.BLOCKED_BY_CONTRACT.value,
        "training_ready": False,
        "framework_ready": True,
    }
    if not feat_path.exists() or not lab_path.exists():
        out["training_status"] = TrainingStatus.INSUFFICIENT_HISTORY.value
        out["reason"] = "STORE_MISSING"
        return out

    freader = Phase6FeatureReader(feat_path)
    lreader = Phase7LabelReader(lab_path)
    out["schema"] = {
        "feature_user_version": freader.user_version(),
        "label_user_version": lreader.user_version(),
        **{
            k: v for k, v in (
                ("raw_schema_version", code_store_schema_versions().raw_schema_version),
                ("feature_schema_version", code_store_schema_versions().feature_schema_version),
                ("label_schema_version", code_store_schema_versions().label_schema_version),
                ("label_version", code_store_schema_versions().label_version),
            )
        },
    }
    mismatch = []
    for r in freader.manifest_rows():
        spec = MANIFEST_BY_KEY.get(r["feature_key"])
        if spec is None:
            mismatch.append(f"unknown:{r['feature_key']}")
        elif spec.definition_hash != r["definition_hash"]:
            mismatch.append(r["feature_key"])
    out["feature_hash_mismatch"] = mismatch
    lab_man = lreader.manifest_rows()
    lab_ok = bool(lab_man) and all(r["definition_hash"] == label_definition_hash() for r in lab_man)
    out["label_hash_ok"] = lab_ok
    out["label_manifest"] = lab_man
    finv = freader.snapshot_inventory()
    linv = lreader.label_inventory()
    out["feature_inventory"] = finv
    out["label_inventory"] = linv
    feat_hist = _span_from_inventory(finv)
    ok_labels = [r for r in linv if r.get("status") == "OK"]
    lab_hist = _span_from_inventory(ok_labels)
    out["feature_span"] = {
        "status": feat_hist.status.value,
        "span_ms": feat_hist.span_ms,
        "first_ts_ms": feat_hist.first_ts_ms,
        "last_ts_ms": feat_hist.last_ts_ms,
        "reason": feat_hist.reason,
        "required_span_ms": feat_hist.required_span_ms,
    }
    out["label_span_ok"] = {
        "status": lab_hist.status.value,
        "span_ms": lab_hist.span_ms,
        "first_ts_ms": lab_hist.first_ts_ms,
        "last_ts_ms": lab_hist.last_ts_ms,
        "reason": lab_hist.reason,
        "required_span_ms": lab_hist.required_span_ms,
        "n_ok": sum(int(r["n"]) for r in ok_labels),
    }
    out["feature_eligibility"] = [e.__dict__ for e in all_feature_eligibility()]
    hash_ok = not mismatch and lab_ok
    hist_ready = lab_hist.status is ValidationStatus.READY and feat_hist.status is ValidationStatus.READY
    if not hash_ok:
        out["training_status"] = TrainingStatus.BLOCKED_BY_CONTRACT.value
        out["reason"] = "DEFINITION_HASH_MISMATCH"
    elif not hist_ready:
        out["training_status"] = TrainingStatus.INSUFFICIENT_HISTORY.value
        out["reason"] = "VALID_SPAN_BELOW_REQUIRED_MINIMUM"
        out["framework_ready"] = True
    else:
        out["training_status"] = TrainingStatus.FRAMEWORK_READY_DATA_PENDING.value
        out["reason"] = TRAINING_SAMPLE_GATE
        out["framework_ready"] = True
        # Even at 14d span, sample-count gate is unresolved — not training-ready.
        out["training_ready"] = False
    return out
