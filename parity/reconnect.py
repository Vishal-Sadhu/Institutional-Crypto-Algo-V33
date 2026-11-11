"""Phase 5 — WebSocket reconnect, sequence-gap and L2-warmup instrumentation.

Delta stamps every order-book message with a per-instrument ``sequence_id``.
The feed is only trustworthy while that sequence advances by exactly one; a
snapshot mid-stream is a resync, a forward jump is a lost message, a repeat is a
duplicate and a backwards jump is a replay. Each of those invalidates the
incremental book, so the L2 state (and therefore OFI and the execution trigger)
must be re-warmed from the boundary before a decision may use it.

The report is deliberately per-instrument: BTCUSD and ETHUSD carry independent
sequence spaces, and merging them would manufacture gaps that do not exist.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from replay.events import CanonicalEvent

SEQUENCE_GAP = "SEQUENCE_GAP"
DUPLICATE = "DUPLICATE"
BACKWARDS = "BACKWARDS"
SNAPSHOT_RESYNC = "SNAPSHOT_RESYNC"

SNAPSHOT_BOUNDARY = "SNAPSHOT_RESYNC"
GAP_BOUNDARY = "SEQUENCE_GAP_RESYNC"
SILENCE_BOUNDARY = "RECEIVE_SILENCE"
SESSION_BOUNDARY = "SESSION_RESET"


def _stamp_of(decision_id: str) -> int:
    return int(str(decision_id).split(":")[1])


def _seq(event: CanonicalEvent) -> Optional[int]:
    payload = event.payload or {}
    raw = payload.get("sequence_id", payload.get("seq"))
    if raw is None:
        raw = event.sequence_id
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _is_snapshot(event: CanonicalEvent) -> bool:
    payload = event.payload or {}
    return bool(payload.get("is_snapshot", payload.get("action") == "snapshot"))


@dataclass(frozen=True)
class SequenceAnomaly:
    kind: str
    instrument: str
    event_timestamp: int
    receive_timestamp: int
    sequence: int
    previous_sequence: Optional[int]
    step: Optional[int]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "instrument": self.instrument,
            "event_timestamp": self.event_timestamp,
            "receive_timestamp": self.receive_timestamp,
            "sequence": self.sequence,
            "previous_sequence": self.previous_sequence,
            "step": self.step,
        }


@dataclass(frozen=True)
class ReconnectBoundary:
    instrument: str
    timestamp_ms: int
    kind: str
    detail: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "instrument": self.instrument,
            "timestamp_ms": int(self.timestamp_ms),
            "kind": self.kind,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class WarmupWindow:
    instrument: str
    boundary_ms: int
    warmup_until_ms: int
    quarantined_decisions: Tuple[str, ...]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "instrument": self.instrument,
            "boundary_ms": self.boundary_ms,
            "warmup_until_ms": self.warmup_until_ms,
            "n_quarantined": len(self.quarantined_decisions),
            "quarantined_decisions": list(self.quarantined_decisions),
        }


@dataclass(frozen=True)
class ReconnectReport:
    symbol: str
    instruments: Tuple[str, ...]
    book_events: int
    decisions: int
    anomalies: Tuple[SequenceAnomaly, ...]
    boundaries: Tuple[ReconnectBoundary, ...]
    warmup_windows: Tuple[WarmupWindow, ...]
    quarantined_decisions: Tuple[str, ...]
    gap_enforced: bool
    silence_ms: int
    warmup_ms: int

    @property
    def totals(self) -> Dict[str, int]:
        counts = {
            "sequence_gaps": 0,
            "duplicates": 0,
            "backwards": 0,
            "snapshot_resyncs": 0,
            "reconnects": len(self.boundaries),
            "receive_silences": 0,
        }
        for anomaly in self.anomalies:
            if anomaly.kind == SEQUENCE_GAP:
                counts["sequence_gaps"] += 1
            elif anomaly.kind == DUPLICATE:
                counts["duplicates"] += 1
            elif anomaly.kind == BACKWARDS:
                counts["backwards"] += 1
            elif anomaly.kind == SNAPSHOT_RESYNC:
                counts["snapshot_resyncs"] += 1
        for boundary in self.boundaries:
            if boundary.kind == SILENCE_BOUNDARY:
                counts["receive_silences"] += 1
        return counts

    def as_dict(self) -> Dict[str, Any]:
        return {
            "symbol": self.symbol,
            "instruments": list(self.instruments),
            "book_events": self.book_events,
            "decisions": self.decisions,
            "gap_enforced": self.gap_enforced,
            "silence_ms": self.silence_ms,
            "warmup_ms": self.warmup_ms,
            "totals": self.totals,
            "anomalies": [anomaly.as_dict() for anomaly in self.anomalies],
            "boundaries": [boundary.as_dict() for boundary in self.boundaries],
            "warmup_windows": [window.as_dict() for window in self.warmup_windows],
            "n_quarantined_decisions": len(self.quarantined_decisions),
            "quarantined_decisions": list(self.quarantined_decisions),
        }


def _instrument(event: CanonicalEvent) -> str:
    payload = event.payload or {}
    return str(payload.get("symbol") or payload.get("instrument_id") or event.instrument)


def analyse_reconnects(
    events: Iterable[CanonicalEvent],
    *,
    decision_ids: Sequence[str],
    symbol: str = "BTCUSD",
    warmup_ms: int = 5_000,
    silence_ms: int = 5_000,
) -> ReconnectReport:
    """Detect feed discontinuities and the L2 warmup they force."""
    books = [
        event
        for event in events
        if event.venue == "delta" and event.event_type == "BOOK" and event.instrument == symbol
    ]
    books.sort(key=lambda e: (int(e.receive_timestamp), int(e.event_timestamp), int(e.sequence_id)))
    per_instrument: Dict[str, List[CanonicalEvent]] = {}
    for event in books:
        per_instrument.setdefault(_instrument(event), []).append(event)

    stamps = sorted((_stamp_of(decision_id), decision_id) for decision_id in decision_ids)
    anomalies: List[SequenceAnomaly] = []
    boundaries: List[ReconnectBoundary] = []
    warmups: List[WarmupWindow] = []
    quarantined: set[str] = set()
    snapshots_present = False

    def quarantine(instrument: str, boundary_ms: int, kind: str, detail: Mapping[str, Any]) -> None:
        boundaries.append(
            ReconnectBoundary(
                instrument=instrument,
                timestamp_ms=int(boundary_ms),
                kind=kind,
                detail=dict(detail),
            )
        )
        until = int(boundary_ms) + int(warmup_ms)
        affected = tuple(
            decision_id
            for stamp, decision_id in stamps
            if int(boundary_ms) <= stamp < until
        )
        quarantined.update(affected)
        warmups.append(
            WarmupWindow(
                instrument=instrument,
                boundary_ms=int(boundary_ms),
                warmup_until_ms=until,
                quarantined_decisions=affected,
            )
        )

    for instrument, rows in sorted(per_instrument.items()):
        previous: Optional[CanonicalEvent] = None
        for event in rows:
            receive = int(event.receive_timestamp)
            snapshot = _is_snapshot(event)
            snapshots_present = snapshots_present or snapshot
            if previous is not None:
                silence = receive - int(previous.receive_timestamp)
                if silence > int(silence_ms):
                    quarantine(
                        instrument,
                        receive,
                        SILENCE_BOUNDARY,
                        {"silence_ms": silence, "threshold_ms": int(silence_ms)},
                    )
                if snapshot:
                    quarantine(
                        instrument,
                        receive,
                        SNAPSHOT_BOUNDARY,
                        {
                            "sequence": _seq(event),
                            "previous_sequence": _seq(previous),
                            "reason": "mid-stream snapshot forces a book rebuild",
                        },
                    )
                    anomalies.append(
                        SequenceAnomaly(
                            kind=SNAPSHOT_RESYNC,
                            instrument=instrument,
                            event_timestamp=int(event.event_timestamp),
                            receive_timestamp=receive,
                            sequence=_seq(event) or 0,
                            previous_sequence=_seq(previous),
                            step=None,
                        )
                    )
                else:
                    current_seq, previous_seq = _seq(event), _seq(previous)
                    if current_seq is not None and previous_seq is not None:
                        step = current_seq - previous_seq
                        if step == 0:
                            anomalies.append(
                                SequenceAnomaly(
                                    kind=DUPLICATE,
                                    instrument=instrument,
                                    event_timestamp=int(event.event_timestamp),
                                    receive_timestamp=receive,
                                    sequence=current_seq,
                                    previous_sequence=previous_seq,
                                    step=step,
                                )
                            )
                        elif step < 0:
                            anomalies.append(
                                SequenceAnomaly(
                                    kind=BACKWARDS,
                                    instrument=instrument,
                                    event_timestamp=int(event.event_timestamp),
                                    receive_timestamp=receive,
                                    sequence=current_seq,
                                    previous_sequence=previous_seq,
                                    step=step,
                                )
                            )
                            quarantine(
                                instrument,
                                receive,
                                GAP_BOUNDARY,
                                {"step": step, "sequence": current_seq, "previous_sequence": previous_seq},
                            )
                        elif step > 1:
                            anomalies.append(
                                SequenceAnomaly(
                                    kind=SEQUENCE_GAP,
                                    instrument=instrument,
                                    event_timestamp=int(event.event_timestamp),
                                    receive_timestamp=receive,
                                    sequence=current_seq,
                                    previous_sequence=previous_seq,
                                    step=step,
                                )
                            )
                            quarantine(
                                instrument,
                                receive,
                                GAP_BOUNDARY,
                                {"missing": step - 1, "sequence": current_seq, "previous_sequence": previous_seq},
                            )
            previous = event

    boundaries.sort(key=lambda b: (b.timestamp_ms, b.instrument, b.kind))
    warmups.sort(key=lambda w: (w.boundary_ms, w.instrument))
    return ReconnectReport(
        symbol=symbol,
        instruments=tuple(sorted(per_instrument)),
        book_events=len(books),
        decisions=len(stamps),
        anomalies=tuple(anomalies),
        boundaries=tuple(boundaries),
        warmup_windows=tuple(warmups),
        quarantined_decisions=tuple(sorted(quarantined, key=_stamp_of)),
        # Mirrors the execution micro-gate: a snapshot feed carries arbitrary
        # sequence jumps, so contiguity is only enforced for delta-only streams.
        gap_enforced=not snapshots_present,
        silence_ms=int(silence_ms),
        warmup_ms=int(warmup_ms),
    )


__all__ = [
    "BACKWARDS",
    "DUPLICATE",
    "GAP_BOUNDARY",
    "ReconnectBoundary",
    "ReconnectReport",
    "SEQUENCE_GAP",
    "SILENCE_BOUNDARY",
    "SNAPSHOT_BOUNDARY",
    "SNAPSHOT_RESYNC",
    "SequenceAnomaly",
    "WarmupWindow",
    "analyse_reconnects",
]
