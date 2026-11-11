"""Per-feed clock alignment for Phase 2 joins.

Two separate problems are handled here:

1. **Capture clock.** The pipeline stamps ``receive_timestamp_utc`` from the
   local wall clock plus an offset calibrated from HTTP ``Date`` headers. Delta's
   ``Date`` header was measured jittering by seconds (P2-16), so a single venue is
   not a safe reference. ``sample_reference_clocks()`` reads millisecond server
   time from several venues and returns one robust UTC offset.

2. **Feed event clock.** Each venue feed may timestamp events on its own clock.
   ``estimate_push_offset()`` measures a push feed's event clock against its
   receive clock and returns a *conservative* offset (median of
   ``event - receive``). Every sample satisfies
   ``event - receive = offset - latency`` with ``latency >= 0``, so the median is
   a lower bound on the true offset: aligning by it can only leave events later
   than they really were. ``align_table()`` then adds derived columns and leaves
   every raw timestamp untouched.

The PIT guard consumes ``event_guard_timestamp_utc``, which is the aligned event
time plus an uncertainty margin (3 x MAD). Alignment therefore cannot make a row
more joinable than the measurement justifies.
"""
from __future__ import annotations

import json
import statistics
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import pyarrow as pa
import pyarrow.compute as pc

UA = "V33-Phase2-ClockProbe/1.0 (read-only)"

# venue -> URL returning millisecond server time in the JSON body.
TIME_ENDPOINTS: Dict[str, str] = {
    "binance": "https://api.binance.com/api/v3/time",
    "bybit": "https://api.bybit.com/v5/market/time",
    "deribit": "https://www.deribit.com/api/v2/public/get_time",
    "okx": "https://www.okx.com/api/v5/public/time",
}


def parse_venue_ms(venue: str, payload: Any) -> Optional[int]:
    """Extract epoch milliseconds from a public venue time response."""
    try:
        if venue == "binance":
            return int(payload["serverTime"])
        if venue == "bybit":
            result = payload["result"]
            # timeNano is the full epoch in nanoseconds on v5; timeSecond is seconds.
            if result.get("timeNano") is not None:
                return int(result["timeNano"]) // 1_000_000
            return int(result["timeSecond"]) * 1000
        if venue == "deribit":
            return int(payload["result"])
        if venue == "okx":
            return int(payload["data"][0]["ts"])
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return None


def median_mad(values: Sequence[float]) -> Tuple[float, float]:
    ordered = sorted(float(v) for v in values)
    if not ordered:
        raise ValueError("median_mad requires at least one value")
    med = statistics.median(ordered)
    mad = statistics.median([abs(v - med) for v in ordered])
    return med, mad


@dataclass
class OffsetEstimate:
    """A measured clock offset; positive means the measured clock is ahead."""

    label: str
    offset_ms: int
    mad_ms: int
    samples: int
    method: str
    reference: str
    details: Dict[str, Any] = field(default_factory=dict)

    @property
    def guard_margin_ms(self) -> int:
        return max(50, int(round(3.0 * self.mad_ms)))

    def as_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "offset_ms": self.offset_ms,
            "mad_ms": self.mad_ms,
            "guard_margin_ms": self.guard_margin_ms,
            "samples": self.samples,
            "method": self.method,
            "reference": self.reference,
            "details": self.details,
        }


def estimate_push_offset(
    label: str,
    event_ms: Sequence[Optional[int]],
    receive_ms: Sequence[Optional[int]],
    *,
    min_samples: int = 200,
    max_mad_ms: int = 750,
    reference: str = "capture receive clock",
) -> Optional[OffsetEstimate]:
    """Estimate a push feed's event-clock offset from recorded rows.

    Uses the median of ``event - receive``. Returns ``None`` when the sample is
    too small or too noisy to align safely.
    """
    deltas = [
        int(e) - int(r)
        for e, r in zip(event_ms, receive_ms)
        if e is not None and r is not None
    ]
    if len(deltas) < min_samples:
        return None
    med, mad = median_mad(deltas)
    if mad > max_mad_ms:
        return None
    return OffsetEstimate(
        label=label,
        offset_ms=int(round(med)),
        mad_ms=int(round(mad)),
        samples=len(deltas),
        method="median(event - receive) over recorded rows; latency>=0 keeps it a lower bound",
        reference=reference,
        details={"p05": _pct(deltas, 5), "p50": _pct(deltas, 50), "p95": _pct(deltas, 95)},
    )


def _pct(values: Sequence[int], pct: float) -> Optional[int]:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * pct / 100.0))]


def _http_json(url: str, timeout_s: float) -> Tuple[Any, int, int]:
    before = int(time.time() * 1000)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        body = resp.read(2 * 1024 * 1024)
        after = int(time.time() * 1000)
        if resp.status != 200:
            raise OSError(f"HTTP {resp.status} for {url}")
    return json.loads(body.decode("utf-8")), before, after


def sample_reference_clocks(
    *,
    samples: int = 2,
    timeout_s: float = 8.0,
    venues: Sequence[str] = ("binance", "bybit", "deribit"),
    fetch: Optional[Callable[[str, float], Tuple[Any, int, int]]] = None,
) -> Optional[OffsetEstimate]:
    """Read millisecond server time from several venues and return a UTC offset.

    ``offset = server_time - local_midpoint``; positive means the local clock is
    behind UTC. Delta is excluded because its only public time signal is the
    HTTP ``Date`` header, which was measured to jitter by seconds.
    """
    fetch = fetch or _http_json
    offsets: List[float] = []
    per_venue: Dict[str, List[float]] = {v: [] for v in venues}
    errors: List[str] = []
    for _ in range(max(1, samples)):
        for venue in venues:
            url = TIME_ENDPOINTS.get(venue)
            if not url:
                continue
            try:
                payload, before, after = fetch(url, timeout_s)
                server = parse_venue_ms(venue, payload)
                if server is None:
                    errors.append(f"{venue}: unparsable time payload")
                    continue
                offset = float(server) - (before + after) / 2.0
                offsets.append(offset)
                per_venue[venue].append(offset)
            except Exception as exc:  # noqa: BLE001 - probe reports every failure
                errors.append(f"{venue}: {type(exc).__name__}: {exc}")
    usable = _drop_noisy_venues(per_venue, max_venue_mad_ms=500)
    consensus = [value for venue in usable for value in per_venue[venue]]
    if len(consensus) < 3:
        return None
    med, mad = median_mad(consensus)
    if mad > 1000:
        return None
    return OffsetEstimate(
        label="utc_reference",
        offset_ms=int(round(med)),
        mad_ms=int(round(mad)),
        samples=len(consensus),
        method="venue server-time endpoints minus local request midpoint (RTT-midpoint)",
        reference="UTC (binance/bybit/deribit consensus)",
        details={
            "venues": {k: _summary(v) for k, v in per_venue.items()},
            "consensus_venues": usable,
            "dropped_venues": [k for k in per_venue if k not in usable],
            "errors": errors,
        },
    )


def _drop_noisy_venues(
    per_venue: Dict[str, List[float]], *, max_venue_mad_ms: float
) -> List[str]:
    """Keep venues whose own samples agree; one slow handshake must not bias all.

    A multi-second connection setup inflates the RTT midpoint for that request
    only, so its offset lands seconds away from every other venue. Dropping the
    noisy venue keeps the consensus on the venues that measured cleanly, and
    requires at least two surviving venues so a single source is never trusted.
    """
    clean = [
        venue
        for venue, values in per_venue.items()
        if values and (len(values) < 2 or median_mad(values)[1] <= max_venue_mad_ms)
    ]
    return clean if len(clean) >= 2 else list(per_venue)


def _summary(values: Sequence[float]) -> Optional[Dict[str, Any]]:
    if not values:
        return None
    med, mad = median_mad(values)
    return {"samples": len(values), "offset_ms_median": round(med, 1), "mad_ms": round(mad, 1)}


def align_table(
    table: pa.Table,
    *,
    event: Optional[OffsetEstimate] = None,
    receive: Optional[OffsetEstimate] = None,
    event_col: str = "event_timestamp_utc",
    receive_col: str = "receive_timestamp_utc",
) -> Tuple[pa.Table, Dict[str, Any]]:
    """Add aligned and conservative-guard columns; never modify raw columns.

    * ``event_timestamp_aligned_utc``  = event - event offset
    * ``receive_timestamp_aligned_utc`` = receive - receive offset
    * ``event_guard_timestamp_utc``     = aligned event + guard margin

    The guard column is what a PIT join must use for ``right_event_time``. With
    no estimate the aligned columns equal the raw values, so callers cannot get
    an implicit alignment they did not measure.
    """
    names = set(table.column_names)
    for col in (event_col, receive_col):
        if col not in names:
            raise KeyError(f"table missing column: {col}")

    event_off = event.offset_ms if event else 0
    receive_off = receive.offset_ms if receive else 0
    margin = event.guard_margin_ms if event else 0

    event_values = pc.cast(table.column(event_col), pa.int64())
    receive_values = pc.cast(table.column(receive_col), pa.int64())
    event_aligned = pc.subtract(event_values, pa.scalar(event_off))
    receive_aligned = pc.subtract(receive_values, pa.scalar(receive_off))
    guard = pc.add(event_aligned, pa.scalar(margin))

    out = table
    for name, column in (
        ("event_timestamp_aligned_utc", event_aligned),
        ("receive_timestamp_aligned_utc", receive_aligned),
        ("event_guard_timestamp_utc", guard),
    ):
        if name in out.column_names:
            out = out.drop([name])
        out = out.append_column(name, column)

    metadata = {
        "event": event.as_dict() if event else None,
        "receive": receive.as_dict() if receive else None,
        "columns": {
            "event": "event_timestamp_aligned_utc",
            "receive": "receive_timestamp_aligned_utc",
            "guard": "event_guard_timestamp_utc",
        },
        "raw_columns_modified": False,
    }
    return out, metadata


def utc_date_ms(date_header: str) -> Optional[int]:
    """Parse an HTTP Date header for diagnostics only."""
    if not date_header:
        return None
    try:
        parsed = parsedate_to_datetime(date_header)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    except (TypeError, ValueError):
        return None
