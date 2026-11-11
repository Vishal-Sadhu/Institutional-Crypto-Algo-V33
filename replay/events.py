"""Phase 4 — canonical event model, deterministic ordering and PIT filter."""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any, Iterable, Mapping, Tuple

CANONICAL_EVENT_TYPES: Tuple[str, ...] = (
    "OPTION_CHAIN",
    "BOOK",
    "TRADE",
    "FUNDING",
    "OPEN_INTEREST",
)


@dataclass(frozen=True)
class CanonicalEvent:
    event_timestamp: int
    receive_timestamp: int
    venue: str
    instrument: str
    event_type: str
    sequence_id: int
    source_row_id: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.event_type not in CANONICAL_EVENT_TYPES:
            raise ValueError(f"unknown event_type {self.event_type!r}")
        if int(self.receive_timestamp) < int(self.event_timestamp):
            raise ValueError(
                f"{self.source_row_id}: receive_timestamp precedes event_timestamp"
            )

    def as_row(self) -> dict:
        return {
            **dict(self.payload),
            "event_timestamp": int(self.event_timestamp),
            "receive_timestamp": int(self.receive_timestamp),
            "source_row_id": self.source_row_id,
        }


def order_key(event: CanonicalEvent) -> tuple:
    return (
        int(event.event_timestamp),
        int(event.receive_timestamp),
        event.venue,
        event.instrument,
        event.event_type,
        int(event.sequence_id),
        event.source_row_id,
    )


def order_events(events: Iterable[CanonicalEvent]) -> Tuple[CanonicalEvent, ...]:
    return tuple(sorted(events, key=order_key))


def is_known_at(event: CanonicalEvent, decision_timestamp: int) -> bool:
    """Point-in-time visibility: only what already arrived may be used."""
    return int(event.receive_timestamp) <= int(decision_timestamp)


def known_events(
    events: Iterable[CanonicalEvent], decision_timestamp: int
) -> Tuple[CanonicalEvent, ...]:
    return tuple(
        event for event in order_events(events) if is_known_at(event, decision_timestamp)
    )


def decision_clock(events: Iterable[CanonicalEvent], interval_ms: int) -> Tuple[int, ...]:
    """Deterministic decision timestamps spanning the receive-time range."""
    if int(interval_ms) <= 0:
        raise ValueError("interval_ms must be positive")
    ordered = order_events(events)
    if not ordered:
        return ()
    start = int(ordered[0].receive_timestamp)
    end = int(ordered[-1].receive_timestamp)
    return tuple(range(start, end + 1, int(interval_ms)))


def detect_session_resets(events: Iterable[CanonicalEvent], gap_ms: int) -> Tuple[int, ...]:
    """Receive-time gaps larger than ``gap_ms`` start a fresh session."""
    stamps = sorted({int(event.receive_timestamp) for event in events})
    return tuple(
        later
        for earlier, later in pairwise(stamps)
        if later - earlier > int(gap_ms)
    )
