from __future__ import annotations

from collections.abc import Iterable
from typing import Optional

from .models import (
    EventRiskResult,
    EventRiskState,
    FundingRecord,
    FundingUnit,
)


class FundingNormalizer:
    """
    Explicit unit contract.
    Does not guess whether next_funding is seconds or milliseconds.
    """

    def normalize_next_funding_ms(self, record: FundingRecord) -> Optional[int]:
        if record.next_funding_raw is None:
            return None

        if record.next_funding_unit == FundingUnit.MILLISECONDS:
            return int(record.next_funding_raw)

        if record.next_funding_unit == FundingUnit.SECONDS:
            return int(record.next_funding_raw * 1_000)

        return None


def funding_asof(
    records: Iterable[FundingRecord],
    now_ms: int,
) -> Optional[FundingRecord]:
    """Use only records with event_ts_ms <= now_ms."""
    eligible = [r for r in records if r.event_ts_ms <= now_ms]
    if not eligible:
        return None
    return max(eligible, key=lambda r: r.event_ts_ms)


def replay_funding_event_risk(
    *,
    now_ms: int,
    records: Iterable[FundingRecord],
    funding_window_min_ms: int,
    normalizer: FundingNormalizer,
) -> EventRiskResult:
    """
    Historical funding-window replay aligned with EventRiskGate.evaluate:
    as-of clock = now_ms; no wall clock; no live adapter.

    HIGH here corresponds to production BLOCK (inside funding window).
    LOW corresponds to production CLEAR.
    Does not apply a rate-magnitude threshold (not in EventRiskGate).
    """
    if funding_window_min_ms < 0:
        raise ValueError("funding_window_min_ms cannot be negative")

    record = funding_asof(records, now_ms)

    if record is None:
        return EventRiskResult(
            state=EventRiskState.UNKNOWN,
            asof_ts_ms=now_ms,
            funding=None,
            reason="NO_FUNDING_RECORD_AS_OF_T",
        )

    next_funding_ms = normalizer.normalize_next_funding_ms(record)

    if next_funding_ms is None:
        return EventRiskResult(
            state=EventRiskState.BLOCKED,
            asof_ts_ms=now_ms,
            funding=record,
            reason="NEXT_FUNDING_UNIT_UNRESOLVED",
        )

    if next_funding_ms <= now_ms:
        return EventRiskResult(
            state=EventRiskState.UNKNOWN,
            asof_ts_ms=now_ms,
            funding=record,
            reason="STALE_OR_PAST_NEXT_FUNDING",
        )

    in_window = next_funding_ms - now_ms <= funding_window_min_ms

    return EventRiskResult(
        state=EventRiskState.HIGH if in_window else EventRiskState.LOW,
        asof_ts_ms=now_ms,
        funding=record,
        reason="FUNDING_WINDOW" if in_window else "NO_FUNDING_RISK_TRIGGER",
    )
