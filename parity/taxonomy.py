"""Phase 5 — the roadmap ``DIFF_`` taxonomy and a total classifier.

The roadmap requires sixteen difference classes plus the three-pillar
``DIFF_BINANCE_PERP_REFERENCE`` class (seventeen in total). Every divergence the
parity engine reports must land in exactly one of them; :func:`classify_field`
is total over the compared fields and raises instead of silently falling back.
"""
from __future__ import annotations

import re
from enum import Enum
from typing import Mapping, Optional


class DiffClass(str, Enum):
    TIMESTAMP_ALIGNMENT = "DIFF_TIMESTAMP_ALIGNMENT"
    EVENT_ORDER = "DIFF_EVENT_ORDER"
    DUPLICATE_HANDLING = "DIFF_DUPLICATE_HANDLING"
    FEATURE_STATE = "DIFF_FEATURE_STATE"
    FEATURE_AGE = "DIFF_FEATURE_AGE"
    FRESHNESS = "DIFF_FRESHNESS"
    DERIBIT_REFERENCE = "DIFF_DERIBIT_REFERENCE"
    BINANCE_PERP_REFERENCE = "DIFF_BINANCE_PERP_REFERENCE"
    DELTA_TRIGGER = "DIFF_DELTA_TRIGGER"
    CONFIRMATION_RULE = "DIFF_CONFIRMATION_RULE"
    SCORER = "DIFF_SCORER"
    RISK_GATE = "DIFF_RISK_GATE"
    EXECUTION_GATE = "DIFF_EXECUTION_GATE"
    KILL_SWITCH = "DIFF_KILL_SWITCH"
    STATE_INITIALIZATION = "DIFF_STATE_INITIALIZATION"
    CONFIGURATION = "DIFF_CONFIGURATION"
    MODEL_VERSION = "DIFF_MODEL_VERSION"


#: Sixteen roadmap classes plus the three-pillar global-perp class.
ALL_DIFF_CLASSES = tuple(member.value for member in DiffClass)
REQUIRED_DIFF_CLASSES = tuple(
    member.value for member in DiffClass if member is not DiffClass.BINANCE_PERP_REFERENCE
)
THREE_PILLAR_DIFF_CLASS = DiffClass.BINANCE_PERP_REFERENCE.value

DIFF_CLASS_COUNT = len(ALL_DIFF_CLASSES)


class UnclassifiedDivergence(ValueError):
    """Raised when a mismatch cannot be attributed to a declared class."""


#: (level, field) -> class for every compared field.
_FIELD_CLASS: Mapping[tuple[int, str], DiffClass] = {
    # Level 1 — raw event parity
    (1, "event_stream_hash"): DiffClass.EVENT_ORDER,
    (1, "n_events_known"): DiffClass.EVENT_ORDER,
    (1, "last_receive_ts"): DiffClass.TIMESTAMP_ALIGNMENT,
    # Level 2 — market-state parity
    (2, "market_state_hash"): DiffClass.DELTA_TRIGGER,
    (2, "last_price"): DiffClass.DELTA_TRIGGER,
    (2, "best_bid"): DiffClass.DELTA_TRIGGER,
    (2, "best_ask"): DiffClass.DELTA_TRIGGER,
    (2, "spread_bps"): DiffClass.DELTA_TRIGGER,
    (2, "liquidity_state"): DiffClass.FEATURE_STATE,
    (2, "regime_state"): DiffClass.FEATURE_STATE,
    (2, "option_state_id"): DiffClass.DERIBIT_REFERENCE,
    # Level 3 — feature parity
    (3, "feature_hash"): DiffClass.FEATURE_STATE,
    (3, "cvd"): DiffClass.FEATURE_STATE,
    (3, "cvd_age_ms"): DiffClass.FEATURE_AGE,
    (3, "ofi"): DiffClass.FEATURE_STATE,
    (3, "ofi_age_ms"): DiffClass.FEATURE_AGE,
    (3, "oi"): DiffClass.BINANCE_PERP_REFERENCE,
    (3, "oi_age_ms"): DiffClass.FEATURE_AGE,
    (3, "funding"): DiffClass.BINANCE_PERP_REFERENCE,
    (3, "funding_age_ms"): DiffClass.FEATURE_AGE,
    # Level 4 — score parity
    (4, "score_hash"): DiffClass.SCORER,
    (4, "institutional_score"): DiffClass.SCORER,
    (4, "raw_score"): DiffClass.SCORER,
    (4, "correlation_adjusted_score"): DiffClass.SCORER,
    (4, "component_json"): DiffClass.SCORER,
    # Level 5 — gate parity
    (5, "freshness_gate"): DiffClass.FRESHNESS,
    (5, "feature_validity_gate"): DiffClass.FEATURE_STATE,
    (5, "risk_gate"): DiffClass.RISK_GATE,
    (5, "execution_gate"): DiffClass.EXECUTION_GATE,
    (5, "kill_switch_state"): DiffClass.KILL_SWITCH,
    # Level 6 — decision parity
    (6, "final_decision"): DiffClass.CONFIRMATION_RULE,
    (6, "primary_reason"): DiffClass.CONFIRMATION_RULE,
    (6, "secondary_reasons"): DiffClass.CONFIRMATION_RULE,
    (6, "confirmation_state"): DiffClass.CONFIRMATION_RULE,
    # Level 7 — simulated execution parity
    (7, "sim_entry"): DiffClass.EXECUTION_GATE,
    (7, "sim_exit"): DiffClass.EXECUTION_GATE,
    (7, "sim_fee"): DiffClass.EXECUTION_GATE,
    (7, "sim_slippage"): DiffClass.EXECUTION_GATE,
    (7, "sim_latency"): DiffClass.EXECUTION_GATE,
    (7, "sim_fill_status"): DiffClass.EXECUTION_GATE,
}

#: Provenance columns are classified globally, not by level.
GLOBAL_FIELD_CLASS: Mapping[str, DiffClass] = {
    "config_hash": DiffClass.CONFIGURATION,
    "model_version": DiffClass.MODEL_VERSION,
}

_REASON_PREFIX_CLASS: Mapping[str, DiffClass] = {
    "KILL_SWITCH_ACTIVE": DiffClass.KILL_SWITCH,
    "FEATURE_WARMUP_INCOMPLETE": DiffClass.STATE_INITIALIZATION,
    "DATA_QUALITY": DiffClass.FEATURE_STATE,
    "DATA_QUALITY_BELOW_MIN": DiffClass.FEATURE_STATE,
    "DERIBIT_OPTIONS_STALE": DiffClass.DERIBIT_REFERENCE,
    "DELTA_STALE": DiffClass.DELTA_TRIGGER,
    "DECISION_NO_TRADE_SCORE": DiffClass.SCORER,
    "SCORE_BELOW_ENTRY": DiffClass.SCORER,
    "EXECUTION_TRIGGER_REQUIRED": DiffClass.CONFIRMATION_RULE,
    "SPREAD_TOO_WIDE": DiffClass.EXECUTION_GATE,
    "INSUFFICIENT_DEPTH": DiffClass.EXECUTION_GATE,
    "QUOTE_STALE": DiffClass.EXECUTION_GATE,
    "TRADE_CONFIRMED": DiffClass.CONFIRMATION_RULE,
}

#: The live journal appends human-readable suffixes after the machine token,
#: sometimes with mojibake'd em dashes (``DELTA_STALE \ufffd \ufffd4.A NO TRADE``),
#: so the head is the leading ``[A-Z][A-Z0-9_]*`` run rather than a ``:`` split.
_REASON_HEAD = re.compile(r"^([A-Z][A-Z0-9_]*)")
_REASON_TAIL = re.compile(r"^FEATURE_INVALID:([A-Za-z0-9_]+)")

#: ``FEATURE_INVALID:<name>`` attribution.
_FEATURE_REASON_CLASS: Mapping[str, DiffClass] = {
    "options_flow": DiffClass.DERIBIT_REFERENCE,
    "oi_funding": DiffClass.BINANCE_PERP_REFERENCE,
    "oi": DiffClass.BINANCE_PERP_REFERENCE,
    "funding": DiffClass.BINANCE_PERP_REFERENCE,
    "cvd": DiffClass.FEATURE_STATE,
    "ofi": DiffClass.FEATURE_STATE,
    "market_structure": DiffClass.FEATURE_STATE,
    "order_flow": DiffClass.FEATURE_STATE,
    "footprint": DiffClass.FEATURE_STATE,
}


def classify_l1(context: str) -> DiffClass:
    """Level-1 raw parity needs a diagnostic: why did the event set differ?"""
    if context == "duplicate":
        return DiffClass.DUPLICATE_HANDLING
    if context == "order":
        return DiffClass.EVENT_ORDER
    if context == "timestamp":
        return DiffClass.TIMESTAMP_ALIGNMENT
    raise UnclassifiedDivergence(f"level-1 divergence without a diagnostic: {context!r}")


def classify_field(level: int, field: str, *, l1_context: Optional[str] = None) -> DiffClass:
    if field in GLOBAL_FIELD_CLASS:
        return GLOBAL_FIELD_CLASS[field]
    if level == 1 and l1_context is not None:
        return classify_l1(l1_context)
    try:
        return _FIELD_CLASS[(level, field)]
    except KeyError as exc:
        raise UnclassifiedDivergence(
            f"no DIFF_ class declared for level {level} field {field!r}"
        ) from exc


def classify_reason(reason: str) -> DiffClass:
    """Attribute a terminal reason to the layer that produced it."""
    text = str(reason or "").strip()
    feature = _REASON_TAIL.match(text)
    if feature:
        return _FEATURE_REASON_CLASS.get(feature.group(1), DiffClass.FEATURE_STATE)
    head = _REASON_HEAD.match(text)
    if head is None:
        raise UnclassifiedDivergence(f"no DIFF_ class declared for reason {text!r}")
    token = head.group(1)
    try:
        return _REASON_PREFIX_CLASS[token]
    except KeyError as exc:
        raise UnclassifiedDivergence(
            f"no DIFF_ class declared for reason {text!r}"
        ) from exc


def classify_global(
    *,
    config_hash_equal: bool = True,
    model_version_equal: bool = True,
) -> Optional[DiffClass]:
    """Configuration and model-version mismatches outrank every field mismatch."""
    if not config_hash_equal:
        return DiffClass.CONFIGURATION
    if not model_version_equal:
        return DiffClass.MODEL_VERSION
    return None
