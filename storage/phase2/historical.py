"""Deterministic helpers for bounded historical (archive) acquisition.

Chunk windows are half-open ``[start, end)`` and tile the request exactly:
no gap, no overlap. Venues that treat a window end as inclusive repeat the
boundary bar, so the caller removes those repeats with ``dedupe_rows``
instead of shifting windows and risking a one-bar hole.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DAY_MS = 86_400_000
# One-minute bars: 2 days is 2,880 bars, below Delta's ~4,000 and Deribit's
# ~5,000 per-request caps.
ARCHIVE_CHUNK_MS = 2 * DAY_MS


def plan_time_chunks(start_ms: int, end_ms: int, chunk_ms: int) -> List[Tuple[int, int]]:
    if chunk_ms <= 0:
        raise ValueError("chunk_ms must be positive")
    if end_ms <= start_ms:
        raise ValueError("end_ms must be greater than start_ms")
    chunks: List[Tuple[int, int]] = []
    cursor = int(start_ms)
    end = int(end_ms)
    while cursor < end:
        stop = min(cursor + chunk_ms, end)
        chunks.append((cursor, stop))
        cursor = stop
    return chunks


def dedupe_rows(
    rows: Iterable[Dict[str, Any]],
    key_fields: Sequence[str],
) -> Tuple[List[Dict[str, Any]], int]:
    """Keep the first row per key; report how many repeats were dropped."""
    seen = set()
    unique: List[Dict[str, Any]] = []
    dropped = 0
    for row in rows:
        key = tuple(row.get(name) for name in key_fields)
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        unique.append(row)
    return unique, dropped


def _align_up(value: int, step: int) -> int:
    return -(-int(value) // step) * step


def expected_bar_count(start_ms: int, end_ms: int, resolution_ms: int) -> int:
    """Bars whose open time falls in ``[start_ms, end_ms)``."""
    if resolution_ms <= 0:
        raise ValueError("resolution_ms must be positive")
    if end_ms <= start_ms:
        return 0
    first = _align_up(start_ms, resolution_ms)
    last = ((int(end_ms) - 1) // resolution_ms) * resolution_ms
    if last < first:
        return 0
    return (last - first) // resolution_ms + 1


def missing_intervals(
    timestamps: Iterable[Optional[int]],
    *,
    start_ms: int,
    end_ms: int,
    resolution_ms: int,
) -> List[Tuple[int, int]]:
    """Half-open windows of bar open times absent from ``timestamps``."""
    if resolution_ms <= 0:
        raise ValueError("resolution_ms must be positive")
    present = {int(ts) for ts in timestamps if ts is not None}
    gaps: List[Tuple[int, int]] = []
    cursor = _align_up(start_ms, resolution_ms)
    run_start: Optional[int] = None
    while cursor < end_ms:
        if cursor in present:
            if run_start is not None:
                gaps.append((run_start, cursor))
                run_start = None
        elif run_start is None:
            run_start = cursor
        cursor += resolution_ms
    if run_start is not None:
        gaps.append((run_start, cursor))
    return gaps
