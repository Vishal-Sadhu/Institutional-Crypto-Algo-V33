"""Causal ML dataset assembly. Reuses Phase 11 joins and Phase 6/7 readers.

No forward fill. No future bucket. No exchange live fetch.
Wave1 keys are rejected by DatasetSpec.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from features.feature_manifest import GRID_EVENT_MS, GRID_FAST_MS, GRID_OPTIONS_MS, MANIFEST_BY_KEY
from labels.label_manifest import definition_hash as label_definition_hash
from ml.contracts import DatasetManifest, DatasetSpec
from validation.joins import (
    JoinResult,
    join_event_driven_asof,
    join_one_second_feature,
    select_closed_bucket,
)
from validation.semantics import JoinStatus, one_second_left_edge


@dataclass(frozen=True)
class CausalRow:
    underlying: str
    label_ts_ms: float
    horizon_ms: int
    return_bps: float
    label_status: str
    features: Tuple[Tuple[str, float], ...]
    feature_join: Tuple[Tuple[str, str], ...]

    def feature_map(self) -> Dict[str, float]:
        return dict(self.features)


def join_declared_feature(
    *,
    feature_key: str,
    anchor_ts_ms: float,
    snapshot: Optional[Dict[str, Any]] = None,
    snapshots: Optional[Sequence[Dict[str, Any]]] = None,
) -> JoinResult:
    """Dispatch to existing Phase 11 join helpers. Does not invent event-driven joins."""
    spec = MANIFEST_BY_KEY[feature_key]
    if spec.grid_ms == GRID_FAST_MS:
        return join_one_second_feature(anchor_ts_ms, snapshot)
    if spec.grid_ms == GRID_OPTIONS_MS:
        return select_closed_bucket(anchor_ts_ms, snapshots or ())
    if spec.grid_ms == GRID_EVENT_MS:
        return join_event_driven_asof(
            anchor_ts_ms, snapshots or (), ttl_ms=int(spec.ttl_ms),
        )
    return JoinResult(
        JoinStatus.INVALID,
        None,
        None,
        "UNKNOWN_FEATURE_GRID",
    )


def _ok_label(lab: Mapping[str, Any], spec: DatasetSpec) -> bool:
    if str(lab.get("status") or "") != spec.label_status_ok:
        return False
    if lab.get("return_bps") is None:
        return False
    return True


def assemble_from_maps(
    *,
    spec: DatasetSpec,
    labels: Sequence[Mapping[str, Any]],
    snapshots_by_key: Mapping[str, Mapping[float, Dict[str, Any]]],
    store_hashes: Optional[Mapping[str, str]] = None,
    underlying: str,
) -> Tuple[List[CausalRow], DatasetManifest]:
    """
    labels: already filtered to one underlying/horizon (caller).
    snapshots_by_key: feature_key -> {bucket_ts_ms: snapshot dict with grid_ms}.
    """
    mismatch: List[str] = []
    if store_hashes is not None:
        for k in spec.feature_keys:
            expected = MANIFEST_BY_KEY[k].definition_hash
            got = store_hashes.get(k)
            if got is not None and got != expected:
                mismatch.append(k)
        lab_h = store_hashes.get("__label__")
        if lab_h is not None and lab_h != label_definition_hash():
            mismatch.append("label_definition_hash")

    rows: List[CausalRow] = []
    n_drop_lab = 0
    n_drop_join = 0
    for lab in labels:
        if not _ok_label(lab, spec):
            n_drop_lab += 1
            continue
        t = float(lab["label_ts_ms"])
        expected = one_second_left_edge(t)
        feats: List[Tuple[str, float]] = []
        joins: List[Tuple[str, str]] = []
        ok = True
        for k in spec.feature_keys:
            snap = snapshots_by_key.get(k, {}).get(expected)
            joined = join_declared_feature(feature_key=k, anchor_ts_ms=t, snapshot=snap)
            joins.append((k, joined.status.value if joined.reason == "" else f"{joined.status.value}:{joined.reason}"))
            if joined.status is not JoinStatus.JOINED or joined.snapshot is None:
                ok = False
                continue
            val = joined.snapshot.get("value")
            if val is None:
                ok = False
                continue
            feats.append((k, float(val)))
        if spec.require_all_features_joined and (not ok or len(feats) != len(spec.feature_keys)):
            n_drop_join += 1
            continue
        if not feats:
            n_drop_join += 1
            continue
        rows.append(
            CausalRow(
                underlying=underlying,
                label_ts_ms=t,
                horizon_ms=int(lab["horizon_ms"]),
                return_bps=float(lab["return_bps"]),
                label_status=str(lab["status"]),
                features=tuple(feats),
                feature_join=tuple(joins),
            )
        )
    rows.sort(key=lambda r: (r.label_ts_ms, r.underlying))
    ts = [r.label_ts_ms for r in rows]
    first = ts[0] if ts else None
    last = ts[-1] if ts else None
    span = 0.0 if first is None or last is None else (last - first)
    manifest = DatasetManifest(
        spec=spec,
        n_rows=len(rows),
        n_dropped_label=n_drop_lab,
        n_dropped_join=n_drop_join,
        first_ts_ms=first,
        last_ts_ms=last,
        span_ms=span,
        underlyings=(underlying,),
        hash_ok=not mismatch,
        hash_mismatch=tuple(mismatch),
    )
    return rows, manifest


def load_from_stores(
    *,
    spec: DatasetSpec,
    feature_reader: Any,
    label_reader: Any,
    underlyings: Optional[Sequence[str]] = None,
) -> Tuple[List[CausalRow], DatasetManifest]:
    """Store-backed causal load. Uses existing readers only."""
    store_hashes = {r["feature_key"]: r["definition_hash"] for r in feature_reader.manifest_rows()}
    lab_rows = label_reader.manifest_rows()
    if lab_rows:
        store_hashes["__label__"] = str(lab_rows[0]["definition_hash"])
    all_rows: List[CausalRow] = []
    drop_lab = drop_join = 0
    unds = tuple(underlyings or spec.underlyings)
    for und in unds:
        labels = label_reader.horizons_for(und, spec.horizon_ms, spec.label_version)
        snaps: Dict[str, Dict[float, Dict[str, Any]]] = {}
        for k in spec.feature_keys:
            snaps[k] = {}
            for s in feature_reader.snapshots_for_key(k, und):
                snaps[k][float(s["bucket_ts_ms"])] = s
        part, man = assemble_from_maps(
            spec=spec,
            labels=labels,
            snapshots_by_key=snaps,
            store_hashes=store_hashes,
            underlying=und,
        )
        all_rows.extend(part)
        drop_lab += man.n_dropped_label
        drop_join += man.n_dropped_join
    all_rows.sort(key=lambda r: (r.label_ts_ms, r.underlying))
    ts = [r.label_ts_ms for r in all_rows]
    first = ts[0] if ts else None
    last = ts[-1] if ts else None
    span = 0.0 if first is None or last is None else (last - first)
    mismatch = []
    for k in spec.feature_keys:
        expected = MANIFEST_BY_KEY[k].definition_hash
        if store_hashes.get(k) not in (None, expected):
            mismatch.append(k)
    if store_hashes.get("__label__") not in (None, label_definition_hash()):
        mismatch.append("label_definition_hash")
    manifest = DatasetManifest(
        spec=spec,
        n_rows=len(all_rows),
        n_dropped_label=drop_lab,
        n_dropped_join=drop_join,
        first_ts_ms=first,
        last_ts_ms=last,
        span_ms=span,
        underlyings=tuple(unds),
        hash_ok=not mismatch,
        hash_mismatch=tuple(mismatch),
    )
    return all_rows, manifest
