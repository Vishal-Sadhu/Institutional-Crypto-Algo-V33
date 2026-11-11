"""Phase 4 — terminal reason vocabulary and single-primary-reason selection.

Every NO_TRADE row must carry exactly one ``primary_reason``.  Secondary
reasons are de-duplicated and never repeat the primary.
"""
from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

TRADE = "TRADE"
NO_TRADE = "NO_TRADE"
TRADE_CONFIRMED = "TRADE_CONFIRMED"

REASON_PRECEDENCE: Tuple[str, ...] = (
    "KILL_SWITCH_ACTIVE",
    "FEATURE_WARMUP_INCOMPLETE",
    "DATA_QUALITY_BELOW_MIN",
    "DERIBIT_OPTIONS_STALE",
    "DELTA_STALE",
    "FEATURE_INVALID",
    "SCORE_BELOW_ENTRY",
    "EXECUTION_TRIGGER_REQUIRED",
    "SPREAD_TOO_WIDE",
    "INSUFFICIENT_DEPTH",
    "QUOTE_STALE",
    TRADE_CONFIRMED,
)

_INDEX = {reason: index for index, reason in enumerate(REASON_PRECEDENCE)}


def _rank(reason: str) -> int:
    if reason in _INDEX:
        return _INDEX[reason]
    head = reason.split(":", 1)[0]
    return _INDEX.get(head, len(REASON_PRECEDENCE))


def _unique(reasons: Iterable[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for reason in reasons:
        text = str(reason).strip()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def select_reasons(failures: Sequence[str]) -> Tuple[str, Tuple[str, ...]]:
    """Return ``(primary, secondary)`` ordered by declared precedence."""
    ordered = sorted(_unique(failures), key=lambda reason: (_rank(reason), reason))
    if not ordered:
        return "", ()
    return ordered[0], tuple(ordered[1:])
