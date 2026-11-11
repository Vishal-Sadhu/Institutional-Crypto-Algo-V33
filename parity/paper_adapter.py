"""Phase 5 — live-style PAPER adapter.

``PaperSession`` receives canonical events one at a time, keeps its own cursor
and session state, fires decision ticks from the *arrival* clock, and journals
every decision through the production ``PaperJournal``.  It shares the decision
kernel with the replay engine on purpose: parity must prove that the streaming
orchestration and the CSV journal boundary are lossless, not that a copy of the
model agrees with itself.

The adapter never opens an exchange connection and never places an order; the
simulated fills come from the Phase 4 execution simulator.
"""
from __future__ import annotations

import bisect
import csv
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from execution.paper_journal import PaperJournal
from parity.hashes import hash_event_stream
from replay.engine import ReplayConfig, ReplayEngine
from replay.events import CanonicalEvent, order_key
from replay.ledger import ledger_frame

FILL_STATUSES = ("FILLED", "PARTIAL")

#: journal column -> in-memory decision field
ROUND_TRIP_FIELDS: Mapping[str, str] = {
    "decision": "final_decision",
    "reason": "primary_reason",
    "final_score": "institutional_score",
    "spot_price": "last_price",
    "entry_price": "sim_entry",
    "cvd_order_flow": "cvd",
}


@dataclass(frozen=True)
class PaperDecision:
    row: Dict[str, Any]
    stamp: int
    event_stream_hash: str
    n_events_known: int
    last_receive_ts: int


@dataclass
class PaperSessionResult:
    decisions: Tuple[PaperDecision, ...]
    ledger: Any
    session_resets: Tuple[int, ...]
    journal_path: Optional[Path]
    journal_round_trip: Dict[str, Any] = field(default_factory=dict)

    @property
    def n_decisions(self) -> int:
        return len(self.decisions)


class PaperSession:
    def __init__(
        self,
        config: Optional[ReplayConfig] = None,
        *,
        source: str = "PHASE5_PARITY",
        journal: Optional[PaperJournal] = None,
    ) -> None:
        self.config = config or ReplayConfig()
        self.source = source
        self.journal = journal
        self._engine = ReplayEngine(self.config)
        self._keys: List[tuple] = []
        self._by_key: Dict[tuple, CanonicalEvent] = {}
        self._simulation_ordered: Tuple[CanonicalEvent, ...] = ()
        self._last_receive: Optional[int] = None
        self._resets: List[int] = []
        self._next_tick: Optional[int] = None
        self._tracker = _new_tracker(self.config)
        self._position = 0.0
        self._prev_price: Optional[float] = None
        self._feature_rows: List[Dict[str, Any]] = []
        self._feature_meta: List[Dict[str, Any]] = []
        self._decisions: List[PaperDecision] = []

    # ---------------------------------------------------------------- ingestion
    def ingest(self, event: CanonicalEvent) -> None:
        receive = int(event.receive_timestamp)
        if self._last_receive is None:
            self._resets.append(receive)
            self._next_tick = receive
        else:
            if receive < self._last_receive:
                raise ValueError(
                    "live feed receipt clock moved backwards: "
                    f"{receive} < {self._last_receive}"
                )
            if receive - self._last_receive > int(self.config.session_gap_ms):
                self._resets.append(receive)
        self._last_receive = receive
        key = order_key(event)
        position = bisect.bisect_right(self._keys, key)
        self._keys.insert(position, key)
        self._by_key[key] = event

    @property
    def ordered(self) -> Tuple[CanonicalEvent, ...]:
        return tuple(self._by_key[key] for key in self._keys)

    # -------------------------------------------------------------------- ticks
    def run(self, events: Sequence[CanonicalEvent]) -> PaperSessionResult:
        # Decisions stay point-in-time (the kernel filters by receive time), but
        # an already-taken decision is priced against the captured future exactly
        # as the Phase 4 simulator does. A live paper desk would learn those
        # future prints as they arrive; the adapter is handed the recording.
        self._simulation_ordered = tuple(
            sorted(events, key=order_key)
        )
        arrival = sorted(
            events, key=lambda event: (int(event.receive_timestamp), order_key(event))
        )
        for event in arrival:
            receive = int(event.receive_timestamp)
            # A tick at T is only legal once every event received at or before T
            # has arrived, so ticks fire strictly before the next receipt.
            while self._next_tick is not None and self._next_tick < receive:
                self._fire(self._next_tick)
            self.ingest(event)
        if self._last_receive is not None and self._next_tick is not None:
            while self._next_tick <= self._last_receive:
                self._fire(self._next_tick)

        ledger = ledger_frame([decision.row for decision in self._decisions])
        round_trip: Dict[str, Any] = {}
        journal_path = None
        if self.journal is not None:
            journal_path = self.journal.signals_path
            round_trip = verify_journal_round_trip(self._decisions, journal_path)
        return PaperSessionResult(
            decisions=tuple(self._decisions),
            ledger=ledger,
            session_resets=tuple(self._resets),
            journal_path=journal_path,
            journal_round_trip=round_trip,
        )

    def _fire(self, stamp: int) -> None:
        interval = int(self.config.decision_interval_ms)
        if interval <= 0:
            raise ValueError("decision_interval_ms must be positive")
        cfg = self.config
        in_window = (
            (cfg.decision_start_ms is None or stamp >= int(cfg.decision_start_ms))
            and (cfg.decision_end_ms is None or stamp <= int(cfg.decision_end_ms))
        )
        if in_window:
            self._tick(stamp)
        self._next_tick = stamp + interval

    def _tick(self, stamp: int) -> None:
        last_reset = max((reset for reset in self._resets if reset <= stamp), default=0)
        row = self._engine.decide_at(
            ordered=self._simulation_ordered,
            stamp=int(stamp),
            last_reset=int(last_reset),
            prev_price=self._prev_price,
            source=self.source,
            tracker=self._tracker,
            position=self._position,
            feature_rows=self._feature_rows,
            feature_meta=self._feature_meta,
        )
        known = [event for event in self.ordered if event.receive_timestamp <= stamp]
        decision = PaperDecision(
            row=row,
            stamp=int(stamp),
            event_stream_hash=hash_event_stream(known),
            n_events_known=len(known),
            last_receive_ts=max(
                (int(event.receive_timestamp) for event in known), default=0
            ),
        )
        if row["sim_fill_status"] in FILL_STATUSES:
            self._position = self._tracker.quantity
        if row["last_price"] is not None:
            self._prev_price = float(row["last_price"])
        if self.journal is not None:
            self._journal(decision)
        self._decisions.append(decision)

    # ------------------------------------------------------------------ journal
    def _journal(self, decision: PaperDecision) -> None:
        row = decision.row
        assert self.journal is not None
        self.journal.log_signal(
            {
                "timestamp": row["timestamp_utc"],
                "symbol": row["symbol"],
                "spot_price": row["last_price"],
                "cvd_order_flow": row["cvd"],
                "oi_funding": row["oi"],
                "confirmation": (
                    100.0 if row["confirmation_state"] == "CONFIRMED" else 0.0
                ),
                "final_score": row["institutional_score"],
                "decision": row["final_decision"],
                "signal_action": row["final_decision"],
                "entry_price": row["sim_entry"],
                "reason": row["primary_reason"],
                "paper_position": self._position,
            }
        )
        if row["sim_fill_status"] in FILL_STATUSES:
            size = float(self.config.max_order_size)
            entry = row["sim_entry"]
            exit_price = row["sim_exit"]
            fee = float(row["sim_fee"] or 0.0)
            pnl = (
                (float(exit_price) - float(entry)) * size - fee
                if entry is not None and exit_price is not None
                else None
            )
            self.journal.log_trade(
                {
                    "timestamp": row["timestamp_utc"],
                    "symbol": row["symbol"],
                    "side": "BUY",
                    "entry_price": entry,
                    "fill_price": entry,
                    "exit_price": exit_price,
                    "size": size,
                    "notional_usd": (float(entry) * size) if entry is not None else None,
                    "fee_usd": fee,
                    "outcome": "CLOSED" if exit_price is not None else "OPEN",
                    "pnl_usd": pnl,
                    "score": row["institutional_score"],
                    "reason": row["primary_reason"],
                }
            )


def _new_tracker(config: ReplayConfig):
    from execution.phase4_simulator import PositionTracker

    return PositionTracker(initial_capital=config.initial_capital)


def _cell_to_value(cell: Optional[str], expected: Any) -> Any:
    if cell is None or str(cell).strip() == "":
        return None
    if isinstance(expected, bool):
        return str(cell).lower() == "true"
    if isinstance(expected, (int, float)):
        try:
            return float(cell)
        except ValueError:
            return cell
    return cell


def _same_value(want: Any, got: Any) -> bool:
    """Exact comparison over the journal boundary.

    Numeric fields split into two groups: a missing value on either side is a
    real difference, and a NaN on both sides is the *same* missing reading
    (``nan != nan`` would otherwise flag every warm-up row as a mismatch).
    Text fields (``decision``, ``reason``) must compare verbatim — coercing them
    through ``float`` would raise on the very first ``NO_TRADE`` row.
    """
    if want is None or got is None:
        return want is None and got is None
    if isinstance(want, bool) or isinstance(got, bool):
        return bool(want) is bool(got)
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        if math.isnan(float(want)) and math.isnan(float(got)):
            return True
        return float(want) == float(got)
    return str(want) == str(got)


def verify_journal_round_trip(
    decisions: Sequence[PaperDecision], path: Path
) -> Dict[str, Any]:
    """Read the journal back and compare it with the in-memory decisions.

    Floats survive ``repr -> CSV -> float`` exactly, so equality here is exact
    rather than tolerance-based; a mismatch means the journal boundary changed a
    value the decision pipeline relies on.
    """
    expected = {decision.row["timestamp_utc"]: decision.row for decision in decisions}
    seen = set()
    comparisons = 0
    mismatches: List[Dict[str, Any]] = []
    extra_rows = 0
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        for record in csv.DictReader(handle):
            stamp = record.get("timestamp")
            row = expected.get(stamp)
            if row is None:
                extra_rows += 1
                continue
            seen.add(stamp)
            for column, field_name in ROUND_TRIP_FIELDS.items():
                want = row[field_name]
                got = _cell_to_value(record.get(column), want)
                comparisons += 1
                same = _same_value(want, got)
                if not same and len(mismatches) < 10:
                    mismatches.append(
                        {
                            "timestamp": stamp,
                            "column": column,
                            "expected": want,
                            "journal": got,
                        }
                    )
    missing = len(set(expected) - seen)
    return {
        "decisions": len(decisions),
        "journal_rows": len(seen),
        "missing_rows": missing,
        "extra_rows": extra_rows,
        "comparisons": comparisons,
        "mismatches": mismatches,
        "exact": not mismatches and missing == 0 and extra_rows == 0,
    }
