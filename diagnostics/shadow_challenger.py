"""SHADOW challenger observability — no production score, no fabricated total.

Reads already-closed feature snapshots (status preserved).
Does not import InstitutionalScorer, risk, or execution.
Does not write ScoreInputs.
"""
from __future__ import annotations

import json
from typing import Any, Dict, Iterable, Mapping, Optional

from diagnostics.feature_family_map import (
    FEATURE_FAMILY,
    FUNDING_OI_KEYS,
    STORE_GEX_NOT_SCORE_READY,
    WAVE1A,
    WAVE1B,
)
from diagnostics.types import now_ms, snapshot_base

# Observed keys only. Residual size-unit sweep is not a manifest key.
OBSERVE_KEYS: tuple[str, ...] = WAVE1A + WAVE1B + FUNDING_OI_KEYS + STORE_GEX_NOT_SCORE_READY

CHALLENGER_TOTAL_STATUS = "NOT_COMPUTED"
STORE_GEX_SCORE_READY = "NO"
RESIDUAL_STATUS = "RESIDUAL_BLOCKED_BY_UNIT_CONTRACT"


def _status_of(snap: Optional[Mapping[str, Any]]) -> str:
    if snap is None:
        return "MISSING"
    return str(snap.get("status") or "MISSING")


def _value_cell(snap: Optional[Mapping[str, Any]]) -> Any:
    """REAL values only. Non-REAL never becomes numeric 0."""
    if snap is None:
        return ""
    status = _status_of(snap)
    if status != "REAL":
        return ""
    val = snap.get("value")
    if val is None:
        return ""
    return val


def observe_snapshots(
    snapshots: Mapping[str, Mapping[str, Any]],
    *,
    underlying: str,
    ts_ms: Optional[float] = None,
) -> Dict[str, Any]:
    """Build one diagnostic row. challenger_total is never a number."""
    ts = float(ts_ms if ts_ms is not None else now_ms())
    n_real = n_missing = n_stale = n_partial = 0
    payload = []
    row = snapshot_base(ts)
    for key in OBSERVE_KEYS:
        spec = FEATURE_FAMILY.get(key) or {}
        snap = snapshots.get(key)
        status = _status_of(snap)
        if status == "REAL":
            n_real += 1
        elif status == "STALE":
            n_stale += 1
        elif status == "PARTIAL":
            n_partial += 1
        else:
            n_missing += 1
        value = _value_cell(snap)
        role = spec.get("role") or "SHADOW_OBSERVABILITY"
        if key in STORE_GEX_NOT_SCORE_READY:
            role = "NOT_SCORE_READY"
        payload.append({
            "feature_key": key,
            "family": spec.get("family") or "",
            "role": role,
            "status": status,
            "status_reason": "" if snap is None else str(snap.get("status_reason") or ""),
            "value": value,
            "bucket_ts_ms": "" if snap is None else snap.get("bucket_ts_ms", ""),
            "normalization": spec.get("normalization") or "NORMALIZATION_UNRESOLVED",
            "redundancy": spec.get("redundancy") or "",
            "decision_influence": "NONE",
        })
        row[f"{key}__status"] = status
        row[f"{key}__value"] = value

    row.update({
        "module": "shadow_challenger",
        "underlying": underlying,
        "diagnostic_only": True,
        "places_orders": False,
        "challenger_total": "",
        "challenger_total_status": CHALLENGER_TOTAL_STATUS,
        "store_gex_score_ready": STORE_GEX_SCORE_READY,
        "residual_status": RESIDUAL_STATUS,
        "n_real": n_real,
        "n_missing": n_missing,
        "n_stale": n_stale,
        "n_partial": n_partial,
        "n_observed": len(OBSERVE_KEYS),
        "payload_json": json.dumps(payload, sort_keys=True),
        "fail_closed": True,
    })
    return row


def observed_keys() -> Iterable[str]:
    return OBSERVE_KEYS
