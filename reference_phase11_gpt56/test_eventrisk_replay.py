from __future__ import annotations

from .eventrisk_replay import FundingNormalizer, replay_funding_event_risk
from .models import EventRiskState, FundingRecord, FundingUnit


def record(
    event_ts: int,
    next_funding: int | float | None,
    unit: FundingUnit,
    rate: float = 0.0,
) -> FundingRecord:
    return FundingRecord(
        event_ts_ms=event_ts,
        rate=rate,
        next_funding_raw=next_funding,
        next_funding_unit=unit,
    )


def test_replay_clock_is_t():
    result = replay_funding_event_risk(
        now_ms=10_000,
        records=[
            record(9_000, 20_000, FundingUnit.MILLISECONDS),
            record(11_000, 12_000, FundingUnit.MILLISECONDS),
        ],
        funding_window_min_ms=5_000,
        normalizer=FundingNormalizer(),
    )
    assert result.asof_ts_ms == 10_000
    assert result.funding is not None
    assert result.funding.event_ts_ms == 9_000


def test_future_funding_record_is_not_used():
    result = replay_funding_event_risk(
        now_ms=10_000,
        records=[record(11_000, 12_000, FundingUnit.MILLISECONDS)],
        funding_window_min_ms=5_000,
        normalizer=FundingNormalizer(),
    )
    assert result.state == EventRiskState.UNKNOWN


def test_unknown_next_funding_units_fail_closed():
    result = replay_funding_event_risk(
        now_ms=10_000,
        records=[record(9_000, 12_000, FundingUnit.UNKNOWN)],
        funding_window_min_ms=5_000,
        normalizer=FundingNormalizer(),
    )
    assert result.state == EventRiskState.BLOCKED
    assert result.reason == "NEXT_FUNDING_UNIT_UNRESOLVED"


def test_funding_window():
    result = replay_funding_event_risk(
        now_ms=10_000,
        records=[record(9_000, 12_000, FundingUnit.MILLISECONDS)],
        funding_window_min_ms=5_000,
        normalizer=FundingNormalizer(),
    )
    assert result.state == EventRiskState.HIGH


def test_stale_next_funding_is_unknown():
    result = replay_funding_event_risk(
        now_ms=20_000,
        records=[record(19_000, 12_000, FundingUnit.MILLISECONDS)],
        funding_window_min_ms=5_000,
        normalizer=FundingNormalizer(),
    )
    assert result.state == EventRiskState.UNKNOWN


def test_rate_magnitude_does_not_trigger_high():
    """|rate| is not an EventRiskGate input; window-only."""
    result = replay_funding_event_risk(
        now_ms=10_000,
        records=[record(9_000, 100_000, FundingUnit.MILLISECONDS, rate=0.05)],
        funding_window_min_ms=5_000,
        normalizer=FundingNormalizer(),
    )
    assert result.state == EventRiskState.LOW
