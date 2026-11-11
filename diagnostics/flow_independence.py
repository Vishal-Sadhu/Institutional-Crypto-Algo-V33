"""Flow independence audit — declarative, no score, no engine.

Future family counts MUST use ``independent_family_slots``. Nested children
never increment a slot. Does not import scorer, risk, or execution.
Does not promote Wave1. Does not invent thresholds.
"""
from __future__ import annotations

from typing import Dict, FrozenSet, Iterable, Mapping, Tuple

DECISION_INFLUENCE = "NONE"

# Slot a key may occupy in a *future* SHADOW family count. Empty = cannot increment.
# Production scorer family math is unchanged and must not import this module.


class Kind:
    NATIVE = "NATIVE"
    PROXY = "PROXY"
    DERIVED = "DERIVED"


class Verdict:
    KEEP = "KEEP"
    NESTED = "NESTED"
    SHADOW_ONLY = "SHADOW-ONLY"
    REJECT = "REJECT"


# key -> audit row
FLOW_INDEPENDENCE: Dict[str, Dict[str, str]] = {
    "live_cvd_score": {
        "provenance": "analytics.cvd_engine.CVDEngine.cvd_score",
        "parent": "",
        "family": "LIVE_CVD",
        "overlap": "store delta_tape_cvd_1s / composite_cvd_1s (same tape construct)",
        "kind": Kind.NATIVE,
        "may_increment": "YES",
        "verdict": Verdict.KEEP,
        "notes": "Production FLOW. Spot+perp ticks, wash filter. Authoritative CVD.",
    },
    "delta_tape_cvd_1s": {
        "provenance": "features.feature_builder / feature_manifest",
        "parent": "delta.trade signed notional",
        "family": "STORE_CVD",
        "overlap": "live_cvd_score; parent of composite_cvd_1s",
        "kind": Kind.NATIVE,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Store 1s CVD. Observability duplicate of live CVD family.",
    },
    "composite_cvd_1s": {
        "provenance": "feature_builder 0.70*delta + 0.30*deribit",
        "parent": "delta_tape_cvd_1s,deribit_tape_cvd_1s",
        "family": "STORE_CVD",
        "overlap": "both venue tape CVDs; live composite_cvd",
        "kind": Kind.DERIVED,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Manifest source_keys nest. Cannot be a second FLOW family.",
    },
    "delta_ofi_l1_snapshot_proxy_1s": {
        "provenance": "feature_builder._emit_delta_ofi CKS e_n sum",
        "parent": "delta.orderbook L1 snapshots",
        "family": "OFI_PROXY",
        "overlap": "parent of ofi_accel and ofi_robust_z; shares L1 clock with microprice/queue",
        "kind": Kind.PROXY,
        "may_increment": "YES_SHADOW",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "Not event-complete OFI. INGEST_ORDERED_PROXY. Not promoted.",
    },
    "delta_ofi_proxy_accel_1s": {
        "provenance": "OFI_k - OFI_{k-1} when both REAL",
        "parent": "delta_ofi_l1_snapshot_proxy_1s",
        "family": "OFI_PROXY",
        "overlap": "first difference of OFI parent",
        "kind": Kind.DERIVED,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Manifest source_keys=(ofi parent,).",
    },
    "delta_ofi_l1_snapshot_proxy_robust_z_1s": {
        "provenance": "robust_z_past_only of closed REAL OFI",
        "parent": "delta_ofi_l1_snapshot_proxy_1s",
        "family": "OFI_PROXY",
        "overlap": "normalized child of OFI parent",
        "kind": Kind.DERIVED,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Past-only window. Same family as parent.",
    },
    "delta_sweep_aggressive_count_1s": {
        "provenance": "signed print count +buy -sell, stored side",
        "parent": "delta.trade",
        "family": "SWEEP_PROXY",
        "overlap": "component of sweep_evidence_proxy",
        "kind": Kind.PROXY,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Not L3 taker. Component, not family head.",
    },
    "delta_sweep_l1_touch_progress_1s": {
        "provenance": "signed L1 walk counts",
        "parent": "delta.orderbook L1",
        "family": "SWEEP_PROXY",
        "overlap": "component of sweep_evidence_proxy",
        "kind": Kind.PROXY,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Component, not family head.",
    },
    "delta_sweep_evidence_proxy_1s": {
        "provenance": "sweep_coincidence(agg, touch, mid_delta)",
        "parent": "delta_sweep_aggressive_count_1s,delta_sweep_l1_touch_progress_1s,mid_delta",
        "family": "SWEEP_PROXY",
        "overlap": "coincidence of count + touch + mid; not sweep truth",
        "kind": Kind.PROXY,
        "may_increment": "YES_SHADOW",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "Designated sweep slot. Children cannot add a second slot.",
    },
    "delta_l1_microprice_dev": {
        "provenance": "features.microstructure.microprice_deviation",
        "parent": "delta.orderbook L1",
        "family": "ORDERBOOK_L1",
        "overlap": "same L1 as queue_pressure; parent of microprice robust-z",
        "kind": Kind.DERIVED,
        "may_increment": "YES_SHADOW",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "(microprice-mid)/mid. Shares ORDERBOOK_L1 slot with queue_pressure.",
    },
    "delta_l1_microprice_dev_robust_z_1s": {
        "provenance": "robust_z_past_only of microprice_dev",
        "parent": "delta_l1_microprice_dev",
        "family": "ORDERBOOK_L1",
        "overlap": "normalized child of microprice_dev",
        "kind": Kind.DERIVED,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Manifest source_keys=(microprice_dev,).",
    },
    "delta_l1_queue_pressure": {
        "provenance": "features.microstructure.queue_pressure",
        "parent": "delta.orderbook L1",
        "family": "ORDERBOOK_L1",
        "overlap": "L1 subset vs multi-level delta_book_imbalance; same quotes as microprice",
        "kind": Kind.DERIVED,
        "may_increment": "YES_SHADOW",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "(qb-qa)/(qb+qa). Same ORDERBOOK_L1 slot as microprice_dev.",
    },
    "delta_tape_velocity_1s": {
        "provenance": "sum abs(notional) per 1s",
        "parent": "delta.trade",
        "family": "TAPE_VELOCITY",
        "overlap": "same prints as delta_tape_cvd_1s / live CVD (unsigned vs signed)",
        "kind": Kind.NATIVE,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Not a second FLOW family. Intensity of the same tape.",
    },
    "move.velocity": {
        "provenance": "diagnostics.shadow_move path mid increment / dt",
        "parent": "delta mid path (observation origin)",
        "family": "PRICE_PATH",
        "overlap": "not tape; not OFI; pair with move.acceleration",
        "kind": Kind.DERIVED,
        "may_increment": "NO",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "Kinematics. Must not increment a FLOW family.",
    },
    "move.acceleration": {
        "provenance": "shadow_move d(velocity)/dt",
        "parent": "move.velocity",
        "family": "PRICE_PATH",
        "overlap": "nested in move.velocity",
        "kind": Kind.DERIVED,
        "may_increment": "NO",
        "verdict": Verdict.NESTED,
        "notes": "Child of path velocity. Not flow.",
    },
    "delta_oi_usd": {
        "provenance": "feature_manifest event-grid OI level",
        "parent": "delta OI snapshot",
        "family": "OI_LEVEL",
        "overlap": "level; Move oi_delta is a path difference of this (or live ticker OI)",
        "kind": Kind.NATIVE,
        "may_increment": "NO",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "USD level not score-ready. Level alone is not a flow family.",
    },
    "move.oi_delta": {
        "provenance": "shadow_move oi_last - oi_open from store/live OI",
        "parent": "delta_oi_usd (or ticker OI) along move path",
        "family": "OI_DELTA",
        "overlap": "difference of OI level, not tape CVD",
        "kind": Kind.DERIVED,
        "may_increment": "YES_SHADOW",
        "verdict": Verdict.SHADOW_ONLY,
        "notes": "Positioning delta. Not a FLOW/CVD family. One POSITIONING slot max.",
    },
}

# Children that are forbidden from incrementing even if listed alone.
_NESTED_NO_INCREMENT: FrozenSet[str] = frozenset(
    k for k, row in FLOW_INDEPENDENCE.items() if row["may_increment"] == "NO"
)

# Keys that share one slot (first present wins; count still 1).
_SLOT_FOR_HEAD: Dict[str, str] = {
    k: row["family"]
    for k, row in FLOW_INDEPENDENCE.items()
    if row["may_increment"] in ("YES", "YES_SHADOW")
}


def row(key: str) -> Mapping[str, str]:
    return FLOW_INDEPENDENCE[key]


def may_increment_family_count(key: str) -> bool:
    rec = FLOW_INDEPENDENCE.get(key)
    if rec is None:
        return False
    return rec["may_increment"] in ("YES", "YES_SHADOW")


def independent_family_slots(keys: Iterable[str]) -> Tuple[str, ...]:
    """Collapse present keys to unique family slots. Nested children add nothing."""
    slots = []
    seen = set()
    for key in keys:
        if key in _NESTED_NO_INCREMENT or not may_increment_family_count(key):
            continue
        slot = _SLOT_FOR_HEAD.get(key)
        if not slot or slot in seen:
            continue
        seen.add(slot)
        slots.append(slot)
    return tuple(slots)


def independent_family_count(keys: Iterable[str]) -> int:
    return len(independent_family_slots(keys))
