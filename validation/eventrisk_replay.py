"""Historical funding-only EventRisk replay. No live adapter. Clock = T."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

from config.settings import EventRiskConfig, TTL, get_settings
from execution.event_risk import EventRiskResult, EventRiskStatus


@dataclass(frozen=True)
class HistoricalFunding:
    event_ts_ms: float
    rate: float
    next_funding_raw: Optional[float]
    symbol: str
    exchange: str = "deribit"
    # Persisted payload has no unit field. Default unresolved → no window compare.
    next_funding_unit: str = "unresolved"  # "ms" | "unresolved"


def _unsupported(cfg: EventRiskConfig) -> Tuple[str, ...]:
    out = []
    if cfg.block_major_expiry_before_h > 0 or cfg.block_major_expiry_after_h > 0:
        out.append("major-expiry")
    if cfg.block_fomc:
        out.append("FOMC")
    if cfg.block_cpi:
        out.append("CPI")
    return tuple(out)


def _deribit_funding_limits() -> Tuple[int, int]:
    """Match deribit_adapter.FundingSnapshot FreshnessMeta construction."""
    return int(TTL.FUNDING), int(TTL.DERIBIT_FRESHNESS)


def funding_asof(
    records: Iterable[HistoricalFunding],
    now_ms: float,
    symbol: Optional[str] = None,
) -> Optional[HistoricalFunding]:
    eligible = [
        r for r in records
        if r.event_ts_ms <= now_ms and (symbol is None or r.symbol == symbol)
    ]
    if not eligible:
        return None
    return max(eligible, key=lambda r: (r.event_ts_ms, r.exchange))


def _fresh_asof(record: HistoricalFunding, now_ms: float) -> bool:
    ttl_ms, exchange_limit_ms = _deribit_funding_limits()
    age = now_ms - record.event_ts_ms
    if age < 0:
        return False
    return age <= ttl_ms and age <= exchange_limit_ms


def replay_funding_event_risk(
    *,
    now_ms: float,
    records: Iterable[HistoricalFunding],
    perp_symbol: str,
    cfg: Optional[EventRiskConfig] = None,
) -> EventRiskResult:
    """
    Same three-state contract as EventRiskGate.evaluate, funding-only, clock=now_ms.

    Stale = dual-limit freshness vs T (TTL.FUNDING and Deribit 5s cap), not
    `next_funding < T`. Past next_funding with fresh data is not in-window (CLEAR),
    matching live `if snap.next_funding > now`.

    next_funding window compare runs only when next_funding_unit == "ms"
    (EventRiskGate / Phase 14 tests treat the field as comparable to now_ms).
    Persisted store rows default to unresolved → UNKNOWN, no guess.
    No |rate| threshold (not in EventRiskGate).
    """
    cfg = cfg or get_settings().event_risk
    unsupported = _unsupported(cfg)

    if cfg.block_funding_window_min > 0:
        rec = funding_asof(records, now_ms, symbol=perp_symbol)
        if rec is None:
            return EventRiskResult(
                status=EventRiskStatus.UNKNOWN,
                reason="EVENT_RISK:FUNDING_DATA_MISSING -- cannot confirm safety, new entries blocked",
                enforced=("funding",),
                unsupported=unsupported,
            )
        if not _fresh_asof(rec, now_ms):
            return EventRiskResult(
                status=EventRiskStatus.UNKNOWN,
                reason="EVENT_RISK:FUNDING_DATA_STALE -- cannot confirm safety, new entries blocked",
                enforced=("funding",),
                unsupported=unsupported,
            )
        raw = rec.next_funding_raw
        if rec.next_funding_unit != "ms" or raw is None or raw <= 0:
            return EventRiskResult(
                status=EventRiskStatus.UNKNOWN,
                reason="EVENT_RISK:NEXT_FUNDING_UNIT_UNRESOLVED -- timing compare blocked",
                enforced=("funding",),
                unsupported=unsupported,
            )
        if raw > now_ms:
            window_ms = cfg.block_funding_window_min * 60_000.0
            if (raw - now_ms) <= window_ms:
                mins = (raw - now_ms) / 60_000.0
                return EventRiskResult(
                    status=EventRiskStatus.BLOCK,
                    reason=f"EVENT_RISK:FUNDING_WINDOW (next funding in {mins:.1f}m)",
                    enforced=("funding",),
                    unsupported=unsupported,
                )

    if cfg.strict_event_risk and unsupported:
        return EventRiskResult(
            status=EventRiskStatus.UNKNOWN,
            reason=(
                f"EVENT_RISK:UNSUPPORTED_TYPES={','.join(unsupported)} "
                f"-- strict mode requires trusted data for all configured event types"
            ),
            enforced=(),
            unsupported=unsupported,
        )

    return EventRiskResult(
        status=EventRiskStatus.CLEAR,
        reason="",
        enforced=(),
        unsupported=unsupported,
    )
