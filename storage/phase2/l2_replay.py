"""Deterministic replay of captured Delta ``ob_updates`` raw JSONL (P2-14).

The replay reads the immutable raw records written by the P2-13 capture path
(``RawWriter.append_json``), verifies each record's payload hash, orders frames
by recorded receive time, and rebuilds the full-depth book message by message
with ``DeltaL2Book`` (sequence continuity, CRC32 checksum, crossed-book
fail-closed rules).

Segment discipline: a sequence gap, checksum mismatch or invalid book ends the
current segment. The offending message is not applied, following updates are
not applied, and no row is emitted until the venue's next snapshot. Gaps are
counted and recorded, never filled.

Point-in-time discipline: a row is the prefix state at its own sequence number.
The venue ``ts`` (epoch microseconds) is the event time, the raw record's
``fetched_at_utc`` is the receive time, and no later message influences an
earlier row. Full depth lives in ``final_books`` evidence and in the raw
records; normalized rows keep top-of-book plus the top 10 levels per side.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence

from storage.phase2.delta_l2 import (
    DELTA_L2_CHANNEL,
    DeltaL2Book,
    L2ChecksumMismatch,
    L2InvalidBook,
    L2SequenceGap,
    L2SnapshotRequired,
    l2_row,
)
from storage.phase2.schema import iso_to_ms

BOUNDARY_SAMPLE_LIMIT = 200


class L2ReplayError(RuntimeError):
    """Replay input is missing or unusable."""


class RawIntegrityError(L2ReplayError):
    """An immutable raw record failed its own payload hash."""


@dataclass(frozen=True)
class RawFrame:
    path: str
    line_no: int
    fetched_at_ms: int
    payload_sha256: str
    payload: Dict[str, Any]


def payload_digest(payload: Any) -> str:
    """Digest identical to ``RawWriter.append_json`` so raw hashes can be rechecked."""
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def discover_raw_files(raw_root: str | Path) -> List[Path]:
    root = Path(raw_root)
    if root.is_file() and root.suffix == ".jsonl":
        return [root]
    if not root.is_dir():
        raise L2ReplayError(f"raw root does not exist or is not a directory: {root}")
    files = sorted(str(p) for p in root.rglob("*.jsonl"))
    if not files:
        raise L2ReplayError(f"no raw JSONL files under: {root}")
    return [Path(p) for p in files]


def iter_raw_frames(paths: Iterable[Path]) -> Iterator[RawFrame]:
    for path in paths:
        with Path(path).open("r", encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise RawIntegrityError(f"{path}:{line_no}: invalid JSON") from exc
                if not isinstance(record, dict):
                    raise RawIntegrityError(f"{path}:{line_no}: record is not an object")
                payload = record.get("payload")
                if not isinstance(payload, dict):
                    raise RawIntegrityError(f"{path}:{line_no}: payload is not an object")
                recorded = record.get("payload_sha256")
                actual = payload_digest(payload)
                if recorded != actual:
                    raise RawIntegrityError(
                        f"{path}:{line_no}: payload hash mismatch (recorded {recorded}, computed {actual})"
                    )
                fetched = iso_to_ms(record.get("fetched_at_utc"))
                if fetched is None:
                    raise RawIntegrityError(f"{path}:{line_no}: missing or invalid fetched_at_utc")
                yield RawFrame(
                    path=str(path),
                    line_no=line_no,
                    fetched_at_ms=fetched,
                    payload_sha256=str(recorded),
                    payload=payload,
                )


def book_digest(book: DeltaL2Book) -> str:
    """Full-depth digest: every level, both sides, sorted deterministically."""
    parts = [f"B|{price}|{raw[1]}" for price, raw in sorted(book.bids.items(), reverse=True)]
    parts.extend(f"A|{price}|{raw[1]}" for price, raw in sorted(book.asks.items()))
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def rows_digest(rows: Sequence[Dict[str, Any]]) -> str:
    blob = json.dumps(list(rows), sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


@dataclass
class ReplayStats:
    files: int = 0
    frames: int = 0
    subscribe_acks: int = 0
    ob_frames: int = 0
    snapshots: int = 0
    updates: int = 0
    rows: int = 0
    segments: int = 0
    duplicates: int = 0
    identity_conflicts: int = 0
    out_of_order: int = 0
    sequence_gaps: int = 0
    checksum_mismatches: int = 0
    invalid_books: int = 0
    updates_before_snapshot: int = 0
    unknown_symbols: int = 0
    boundaries_total: int = 0
    boundaries: List[Dict[str, Any]] = field(default_factory=list)
    per_symbol: Dict[str, Dict[str, int]] = field(default_factory=dict)
    first_event_ms: Optional[int] = None
    last_event_ms: Optional[int] = None

    def symbol(self, symbol: str) -> Dict[str, int]:
        return self.per_symbol.setdefault(
            symbol.upper(),
            {
                "frames": 0,
                "snapshots": 0,
                "updates": 0,
                "rows": 0,
                "duplicates": 0,
                "out_of_order": 0,
                "sequence_gaps": 0,
                "checksum_mismatches": 0,
                "invalid_books": 0,
                "updates_before_snapshot": 0,
            },
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "files": self.files,
            "frames": self.frames,
            "subscribe_acks": self.subscribe_acks,
            "ob_frames": self.ob_frames,
            "snapshots": self.snapshots,
            "updates": self.updates,
            "rows": self.rows,
            "segments": self.segments,
            "duplicates": self.duplicates,
            "identity_conflicts": self.identity_conflicts,
            "out_of_order": self.out_of_order,
            "sequence_gaps": self.sequence_gaps,
            "checksum_mismatches": self.checksum_mismatches,
            "invalid_books": self.invalid_books,
            "updates_before_snapshot": self.updates_before_snapshot,
            "unknown_symbols": self.unknown_symbols,
            "boundaries_total": self.boundaries_total,
            "boundaries": list(self.boundaries),
            "per_symbol": {k: dict(v) for k, v in sorted(self.per_symbol.items())},
            "first_event_ms": self.first_event_ms,
            "last_event_ms": self.last_event_ms,
        }


@dataclass
class ReplayResult:
    rows: List[Dict[str, Any]]
    stats: ReplayStats
    final_books: Dict[str, Dict[str, Any]]
    row_digest: str


def _as_int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class L2Replay:
    """Streaming replay state; one instance per replay run."""

    def __init__(
        self,
        symbols: Sequence[str],
        *,
        underlying_by_symbol: Optional[Dict[str, str]] = None,
        live_signal_allowed: bool = False,
    ) -> None:
        self.symbols = [str(s).upper() for s in symbols]
        self.books = {s: DeltaL2Book(s) for s in self.symbols}
        self.underlying = {k.upper(): v for k, v in (underlying_by_symbol or {}).items()}
        self.live_signal_allowed = live_signal_allowed
        self.stats = ReplayStats()
        self.rows: List[Dict[str, Any]] = []
        self._seen: Dict[str, str] = {}

    def _boundary(self, symbol: str, reason: str, frame: RawFrame, seq: Optional[int], detail: str = "") -> None:
        self.stats.boundaries_total += 1
        if len(self.stats.boundaries) >= BOUNDARY_SAMPLE_LIMIT:
            return
        self.stats.boundaries.append(
            {
                "symbol": symbol,
                "reason": reason,
                "seq": seq,
                "frame": f"{frame.path}:{frame.line_no}",
                "detail": detail,
            }
        )

    def feed(self, frame: RawFrame) -> None:
        self.stats.frames += 1
        message = frame.payload
        kind = str(message.get("type") or "").lower()
        if kind == "subscriptions":
            self.stats.subscribe_acks += 1
            return
        if kind != DELTA_L2_CHANNEL:
            return
        symbol = str(message.get("sy") or message.get("symbol") or "").upper()
        book = self.books.get(symbol)
        if book is None:
            self.stats.unknown_symbols += 1
            return
        self.stats.ob_frames += 1
        sym = self.stats.symbol(symbol)
        sym["frames"] += 1

        seq = _as_int(message.get("seq"))
        if seq is None:
            self.stats.invalid_books += 1
            sym["invalid_books"] += 1
            book.reset()
            self._boundary(symbol, "invalid_sequence", frame, None)
            return
        row_id = f"{symbol}:{seq}"
        if row_id in self._seen:
            if self._seen[row_id] != frame.payload_sha256:
                self.stats.identity_conflicts += 1
            self.stats.duplicates += 1
            sym["duplicates"] += 1
            return
        if book.snapshot_seen and book.sequence is not None and seq <= book.sequence:
            self.stats.out_of_order += 1
            sym["out_of_order"] += 1
            book.reset()
            self._boundary(symbol, "out_of_order", frame, seq)
            return

        try:
            view = book.apply(message)
        except L2SnapshotRequired:
            self.stats.updates_before_snapshot += 1
            sym["updates_before_snapshot"] += 1
            return
        except L2SequenceGap as exc:
            self.stats.sequence_gaps += 1
            sym["sequence_gaps"] += 1
            self._boundary(symbol, "sequence_gap", frame, seq, str(exc))
            return
        except L2ChecksumMismatch as exc:
            self.stats.checksum_mismatches += 1
            sym["checksum_mismatches"] += 1
            self._boundary(symbol, "checksum_mismatch", frame, seq, str(exc))
            return
        except L2InvalidBook as exc:
            self.stats.invalid_books += 1
            sym["invalid_books"] += 1
            self._boundary(symbol, "invalid_book", frame, seq, str(exc))
            return

        self._seen[row_id] = frame.payload_sha256
        if view.is_snapshot:
            self.stats.snapshots += 1
            sym["snapshots"] += 1
            self.stats.segments += 1
            self._boundary(symbol, "snapshot", frame, seq)
        else:
            self.stats.updates += 1
            sym["updates"] += 1

        row = l2_row(
            view,
            underlying=self.underlying.get(symbol),
            receive_ms=frame.fetched_at_ms,
            local_ms=frame.fetched_at_ms,
            raw_sequence_message=message,
        )
        row["live_signal_allowed"] = bool(self.live_signal_allowed)
        row["source_file"] = frame.path
        row["raw_record_line"] = frame.line_no
        self.rows.append(row)
        self.stats.rows += 1
        sym["rows"] += 1
        if self.stats.first_event_ms is None or view.event_ts_ms < self.stats.first_event_ms:
            self.stats.first_event_ms = view.event_ts_ms
        if self.stats.last_event_ms is None or view.event_ts_ms > self.stats.last_event_ms:
            self.stats.last_event_ms = view.event_ts_ms

    def final_books(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for symbol, book in self.books.items():
            out[symbol] = {
                "sequence": book.sequence,
                "snapshot_seen": book.snapshot_seen,
                "bid_levels": len(book.bids),
                "ask_levels": len(book.asks),
                "best_bid": str(max(book.bids)) if book.bids else None,
                "best_ask": str(min(book.asks)) if book.asks else None,
                "digest": book_digest(book),
            }
        return out


def replay_frames(
    frames: Iterable[RawFrame],
    *,
    symbols: Optional[Sequence[str]] = None,
    underlying_by_symbol: Optional[Dict[str, str]] = None,
    live_signal_allowed: bool = False,
) -> ReplayResult:
    ordered = sorted(frames, key=lambda f: (f.fetched_at_ms, f.path, f.line_no))
    if not ordered:
        raise L2ReplayError("no raw frames to replay")
    if symbols is None:
        symbols = sorted(
            {
                str(f.payload.get("sy") or "").upper()
                for f in ordered
                if str(f.payload.get("type") or "").lower() == DELTA_L2_CHANNEL
            }
            - {""}
        )
    symbols = [str(s).upper() for s in symbols if str(s).strip()]
    if not symbols:
        raise L2ReplayError("raw frames contain no ob_updates symbols")
    replayer = L2Replay(
        symbols,
        underlying_by_symbol=underlying_by_symbol,
        live_signal_allowed=live_signal_allowed,
    )
    replayer.stats.files = len({f.path for f in ordered})
    for frame in ordered:
        replayer.feed(frame)
    return ReplayResult(
        rows=replayer.rows,
        stats=replayer.stats,
        final_books=replayer.final_books(),
        row_digest=rows_digest(replayer.rows),
    )


def replay_root(
    raw_root: str | Path,
    *,
    symbols: Optional[Sequence[str]] = None,
    underlying_by_symbol: Optional[Dict[str, str]] = None,
    live_signal_allowed: bool = False,
) -> ReplayResult:
    files = discover_raw_files(raw_root)
    frames = list(iter_raw_frames(files))
    return replay_frames(
        frames,
        symbols=symbols,
        underlying_by_symbol=underlying_by_symbol,
        live_signal_allowed=live_signal_allowed,
    )
