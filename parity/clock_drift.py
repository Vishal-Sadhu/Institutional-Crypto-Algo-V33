"""Phase 5 — NTP/chrony health and multi-venue clock-drift parity impact.

Clock error reaches parity in exactly two places, and this module quantifies
both instead of hand-waving:

1. **Guard deferral.** The Phase 2 clock guard consumes
   ``event_guard_timestamp = event - offset + margin`` where
   ``offset = median(event - receive)`` and ``margin = 3 x MAD``. A decision at
   ``T`` may only see events whose *guard* time is ``<= T``, so alignment can
   only make an event arrive later than its raw stamp claims.
2. **Freshness age.** The engine ages a feature as ``T - event_timestamp``. The
   drift-honest age is ``T - guard_timestamp = (T - event_timestamp) + offset - margin``.
   A positive ``shift_ms = offset - margin`` makes every feature older and can
   flip a freshness gate from PASS to FAIL; that flip count is the exact parity
   impact of clock drift.

Nothing here fabricates a measurement: when NTP is unreachable or a feed is too
short/noisy to align, the result is ``UNMEASURED_*`` with the reason recorded.
"""
from __future__ import annotations

import bisect
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from replay.events import CanonicalEvent
from storage.phase2.clock import OffsetEstimate, estimate_push_offset, median_mad

MEASURED = "MEASURED"
UNMEASURED_OFFLINE = "UNMEASURED_OFFLINE"
UNMEASURED_ERROR = "UNMEASURED_ERROR"
UNMEASURED_SAMPLE = "UNMEASURED_SAMPLE"
UNAVAILABLE = "UNAVAILABLE"

DEFAULT_NTP_HOSTS: Tuple[str, ...] = ("pool.ntp.org", "time.google.com", "time.cloudflare.com")


@dataclass(frozen=True)
class NtpReading:
    host: str
    status: str
    offset_ms: Optional[float] = None
    delay_ms: Optional[float] = None
    root_delay_ms: Optional[float] = None
    stratum: Optional[int] = None
    error: Optional[str] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "host": self.host,
            "status": self.status,
            "offset_ms": self.offset_ms,
            "delay_ms": self.delay_ms,
            "root_delay_ms": self.root_delay_ms,
            "stratum": self.stratum,
            "error": self.error,
        }


@dataclass(frozen=True)
class NtpReport:
    status: str
    offset_ms: Optional[float]
    mad_ms: Optional[float]
    samples: int
    method: str
    readings: Tuple[NtpReading, ...] = ()
    detail: Mapping[str, Any] = field(default_factory=dict)

    @property
    def measured(self) -> bool:
        return self.status == MEASURED

    def as_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "offset_ms": self.offset_ms,
            "mad_ms": self.mad_ms,
            "samples": self.samples,
            "method": self.method,
            "readings": [reading.as_dict() for reading in self.readings],
            "detail": dict(self.detail),
        }


def measure_ntp(
    hosts: Sequence[str] = DEFAULT_NTP_HOSTS,
    *,
    timeout_s: float = 1.0,
    client: Any = None,
    allow_network: bool = True,
) -> NtpReport:
    """Query NTP hosts; degrade to ``UNMEASURED_*`` instead of raising.

    ``client`` accepts any object exposing ``request(host, version=, timeout=)``
    returning NTP fields, which keeps tests offline and deterministic.
    """
    readings: List[NtpReading] = []
    live_client = client
    if live_client is None and allow_network:
        try:
            import ntplib

            live_client = ntplib.NTPClient()
        except Exception as exc:  # pragma: no cover - dependency is pinned
            return NtpReport(
                status=UNMEASURED_ERROR,
                offset_ms=None,
                mad_ms=None,
                samples=0,
                method="ntplib unavailable",
                detail={"error": f"{type(exc).__name__}: {exc}"},
            )
    if live_client is None:
        return NtpReport(
            status=UNMEASURED_OFFLINE,
            offset_ms=None,
            mad_ms=None,
            samples=0,
            method="network measurement disabled",
            detail={"reason": "allow_network=False"},
        )
    for host in hosts:
        try:
            response = live_client.request(host, version=3, timeout=timeout_s)
            readings.append(
                NtpReading(
                    host=host,
                    status=MEASURED,
                    offset_ms=round(float(response.offset) * 1000.0, 3),
                    delay_ms=round(float(response.delay) * 1000.0, 3),
                    root_delay_ms=round(float(response.root_delay) * 1000.0, 3),
                    stratum=int(getattr(response, "stratum", 0) or 0),
                )
            )
        except Exception as exc:  # noqa: BLE001 - probe reports every failure
            name = type(exc).__name__
            offline = name in {
                "NTPUnreachableError",
                "NTPTimeoutError",
                "socket.timeout",
                "TimeoutError",
                "URLError",
                "gaierror",
                "ConnectionError",
                "OSError",
            }
            readings.append(
                NtpReading(
                    host=host,
                    status=UNMEASURED_OFFLINE if offline else UNMEASURED_ERROR,
                    error=f"{name}: {exc}",
                )
            )
    usable = [r for r in readings if r.status == MEASURED and r.offset_ms is not None]
    if not usable:
        status = (
            UNMEASURED_OFFLINE
            if readings and all(r.status == UNMEASURED_OFFLINE for r in readings)
            else UNMEASURED_ERROR
        )
        return NtpReport(
            status=status,
            offset_ms=None,
            mad_ms=None,
            samples=0,
            method="ntplib request(version=3)",
            readings=tuple(readings),
            detail={"reason": "no host returned a usable offset"},
        )
    med, mad = median_mad([float(r.offset_ms) for r in usable])
    return NtpReport(
        status=MEASURED,
        offset_ms=round(med, 3),
        mad_ms=round(mad, 3),
        samples=len(usable),
        method="median offset across responding hosts (NTP four-timestamp)",
        readings=tuple(readings),
        detail={"hosts_measured": [r.host for r in usable]},
    )


def read_system_time_source(*, runner: Callable[[Sequence[str]], str] = None) -> Dict[str, Any]:
    """Read the local OS time service (w32tm on Windows, chronyc elsewhere)."""
    run = runner or _run
    for command, parser, name in (
        (("w32tm", "/query", "/status"), _parse_w32tm, "w32tm"),
        (("chronyc", "-c", "tracking"), _parse_chronyc, "chrony"),
    ):
        if shutil.which(command[0]) is None:
            continue
        try:
            text = run(command)
        except Exception as exc:  # noqa: BLE001 - local probe must not fail the run
            return {"service": name, "status": UNMEASURED_ERROR, "error": f"{type(exc).__name__}: {exc}"}
        parsed = parser(text)
        if parsed is not None:
            return {"service": name, "status": MEASURED, **parsed}
        return {"service": name, "status": UNMEASURED_ERROR, "error": "unparsable output"}
    return {"service": None, "status": UNAVAILABLE, "error": "neither w32tm nor chronyc found"}


def _run(command: Sequence[str]) -> str:
    completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
        list(command), capture_output=True, text=True, timeout=5, check=False
    )
    return completed.stdout or completed.stderr


def _parse_w32tm(text: str) -> Optional[Dict[str, Any]]:
    match = re.search(r"Phase Offset:\s*(-?\d+(?:\.\d+)?)s", text, re.IGNORECASE)
    if match:
        return {"phase_offset_s": float(match.group(1))}
    return {"raw": text.strip()[:300]} if text.strip() else None


def _parse_chronyc(text: str) -> Optional[Dict[str, Any]]:
    fields = text.strip().split(",")
    if len(fields) < 5:
        return None
    try:
        return {
            "reference_id": fields[0],
            "stratum": int(fields[2]),
            "system_offset_s": float(fields[4]),
        }
    except (ValueError, IndexError):
        return None


@dataclass(frozen=True)
class VenueDrift:
    venue: str
    event_type: str
    status: str
    offset_ms: Optional[int]
    mad_ms: Optional[int]
    margin_ms: Optional[int]
    samples: int
    shift_ms: Optional[int]
    detail: Mapping[str, Any] = field(default_factory=dict)

    @property
    def measured(self) -> bool:
        return self.status == MEASURED

    def as_dict(self) -> Dict[str, Any]:
        return {
            "venue": self.venue,
            "event_type": self.event_type,
            "status": self.status,
            "offset_ms": self.offset_ms,
            "mad_ms": self.mad_ms,
            "margin_ms": self.margin_ms,
            "shift_ms": self.shift_ms,
            "samples": self.samples,
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class FreshnessImpact:
    venue: str
    event_type: str
    decisions: int
    age_checks: int
    flips: int
    gate_before_fail: int
    gate_after_fail: int
    deferred_events: int
    deferred_pairs: int
    deferred_decisions: int
    max_age_delta_ms: Optional[int]
    first_flip_decision: Optional[str]
    first_deferred_decision: Optional[str]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "venue": self.venue,
            "event_type": self.event_type,
            "decisions": self.decisions,
            "age_checks": self.age_checks,
            "flips": self.flips,
            "gate_before_fail": self.gate_before_fail,
            "gate_after_fail": self.gate_after_fail,
            "deferred_events": self.deferred_events,
            "deferred_pairs": self.deferred_pairs,
            "deferred_decisions": self.deferred_decisions,
            "max_age_delta_ms": self.max_age_delta_ms,
            "first_flip_decision": self.first_flip_decision,
            "first_deferred_decision": self.first_deferred_decision,
        }


@dataclass(frozen=True)
class ClockDriftReport:
    ntp: NtpReport
    system: Mapping[str, Any]
    venues: Tuple[VenueDrift, ...]
    freshness: Tuple[FreshnessImpact, ...]
    boundaries: Tuple[Tuple[str, int, Mapping[str, Any]], ...]
    max_age_ms: int

    @property
    def measured_venues(self) -> Tuple[VenueDrift, ...]:
        return tuple(v for v in self.venues if v.measured)

    @property
    def total_flips(self) -> int:
        return sum(item.flips for item in self.freshness)

    @property
    def total_deferred_events(self) -> int:
        return sum(item.deferred_events for item in self.freshness)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "ntp": self.ntp.as_dict(),
            "system": dict(self.system),
            "max_age_ms": self.max_age_ms,
            "venues": [venue.as_dict() for venue in self.venues],
            "freshness": [item.as_dict() for item in self.freshness],
            "totals": {
                "measured_venues": len(self.measured_venues),
                "unmeasured_venues": len(self.venues) - len(self.measured_venues),
                "freshness_flips": self.total_flips,
                "deferred_events": self.total_deferred_events,
            },
            "boundaries": [
                {"kind": kind, "timestamp_ms": stamp, "detail": dict(detail)}
                for kind, stamp, detail in self.boundaries
            ],
        }


def _stamp_of(decision_id: str) -> int:
    return int(str(decision_id).split(":")[1])


def _group_events(
    events: Iterable[CanonicalEvent],
) -> Dict[Tuple[str, str], List[CanonicalEvent]]:
    grouped: Dict[Tuple[str, str], List[CanonicalEvent]] = {}
    for event in events:
        grouped.setdefault((event.venue, event.event_type), []).append(event)
    for rows in grouped.values():
        rows.sort(key=lambda e: (int(e.receive_timestamp), int(e.event_timestamp)))
    return grouped


def freshness_impact(
    events: Sequence[CanonicalEvent],
    estimate: Optional[OffsetEstimate],
    decision_ids: Sequence[str],
    *,
    max_age_ms: int,
    venue: str = "",
    event_type: str = "",
) -> FreshnessImpact:
    """Count gate flips and PIT deferrals caused by ``offset - margin``.

    ``deferred_pairs`` counts (decision, event) pairs where the event's raw
    stamp is known but its guard stamp is not yet; ``deferred_decisions`` counts
    the distinct decisions affected. Both are exact, not sampled.
    """
    offset = int(estimate.offset_ms) if estimate else 0
    margin = int(estimate.guard_margin_ms) if estimate else 0
    stamps = sorted((_stamp_of(d), d) for d in decision_ids)
    stamp_values = [stamp for stamp, _ in stamps]
    ordered = sorted(events, key=lambda e: (int(e.event_timestamp), int(e.receive_timestamp)))

    age_checks = 0
    flips = 0
    before_fail = 0
    after_fail = 0
    max_delta: Optional[int] = None
    first_flip: Optional[str] = None

    for stamp, decision_id in stamps:
        last = None
        for event in ordered:
            if int(event.event_timestamp) > stamp:
                break
            last = int(event.event_timestamp)
        if last is None:
            continue
        age_checks += 1
        age_before = stamp - last
        age_after = age_before + offset - margin
        ok_before = age_before <= int(max_age_ms)
        ok_after = age_after <= int(max_age_ms)
        before_fail += 0 if ok_before else 1
        after_fail += 0 if ok_after else 1
        if ok_before != ok_after:
            flips += 1
            first_flip = first_flip or decision_id
        delta = age_after - age_before
        max_delta = delta if max_delta is None else max(max_delta, delta)

    deferred_events = 0
    deferred_pairs = 0
    deferred_decisions: set[str] = set()
    first_deferred: Optional[str] = None
    for event in ordered:
        event_ts = int(event.event_timestamp)
        guard_ts = event_ts - offset + margin
        if guard_ts <= event_ts:
            continue
        deferred_events += 1
        lo = bisect.bisect_left(stamp_values, event_ts)
        hi = bisect.bisect_left(stamp_values, guard_ts)
        deferred_pairs += hi - lo
        if hi > lo:
            affected = stamps[lo:hi]
            deferred_decisions.update(decision_id for _, decision_id in affected)
            candidate = affected[0][1]
            if first_deferred is None or _stamp_of(candidate) < _stamp_of(first_deferred):
                first_deferred = candidate

    return FreshnessImpact(
        venue=venue,
        event_type=event_type,
        decisions=len(stamps),
        age_checks=age_checks,
        flips=flips,
        gate_before_fail=before_fail,
        gate_after_fail=after_fail,
        deferred_events=deferred_events,
        deferred_pairs=deferred_pairs,
        deferred_decisions=len(deferred_decisions),
        max_age_delta_ms=max_delta,
        first_flip_decision=first_flip,
        first_deferred_decision=first_deferred,
    )


def analyse_clock_drift(
    events: Sequence[CanonicalEvent],
    *,
    decision_ids: Sequence[str],
    max_age_ms: int,
    min_samples: int = 200,
    max_mad_ms: int = 750,
    ntp: Optional[NtpReport] = None,
    system: Optional[Mapping[str, Any]] = None,
) -> ClockDriftReport:
    """Per-feed drift estimates plus the exact freshness/PIT impact."""
    grouped = _group_events(events)
    venues: List[VenueDrift] = []
    impacts: List[FreshnessImpact] = []
    for (venue, event_type), rows in sorted(grouped.items()):
        estimate = estimate_push_offset(
            f"{venue}:{event_type}",
            [int(e.event_timestamp) for e in rows],
            [int(e.receive_timestamp) for e in rows],
            min_samples=int(min_samples),
            max_mad_ms=int(max_mad_ms),
        )
        if estimate is None:
            venues.append(
                VenueDrift(
                    venue=venue,
                    event_type=event_type,
                    status=UNMEASURED_SAMPLE,
                    offset_ms=None,
                    mad_ms=None,
                    margin_ms=None,
                    samples=len(rows),
                    shift_ms=None,
                    detail={
                        "reason": "sample below min_samples or MAD above max_mad_ms",
                        "min_samples": int(min_samples),
                        "max_mad_ms": int(max_mad_ms),
                    },
                )
            )
        else:
            venues.append(
                VenueDrift(
                    venue=venue,
                    event_type=event_type,
                    status=MEASURED,
                    offset_ms=int(estimate.offset_ms),
                    mad_ms=int(estimate.mad_ms),
                    margin_ms=int(estimate.guard_margin_ms),
                    samples=int(estimate.samples),
                    shift_ms=int(estimate.offset_ms) - int(estimate.guard_margin_ms),
                    detail=dict(estimate.details),
                )
            )
        impacts.append(
            freshness_impact(
                rows,
                estimate,
                decision_ids,
                max_age_ms=max_age_ms,
                venue=venue,
                event_type=event_type,
            )
        )

    boundaries: List[Tuple[str, int, Mapping[str, Any]]] = []
    for impact, drift in zip(impacts, venues):
        if impact.flips and impact.first_flip_decision:
            boundaries.append(
                (
                    "CLOCK_FRESHNESS_FLIP",
                    _stamp_of(impact.first_flip_decision),
                    {"venue": drift.venue, "event_type": drift.event_type, "flips": impact.flips},
                )
            )
        if impact.deferred_events and impact.first_deferred_decision:
            boundaries.append(
                (
                    "CLOCK_GUARD_DEFERRAL",
                    _stamp_of(impact.first_deferred_decision),
                    {
                        "venue": drift.venue,
                        "event_type": drift.event_type,
                        "deferred_events": impact.deferred_events,
                        "deferred_pairs": impact.deferred_pairs,
                    },
                )
            )
    boundaries.sort(key=lambda item: (item[1], item[0]))

    return ClockDriftReport(
        ntp=ntp or measure_ntp(allow_network=False),
        system=dict(system or read_system_time_source()),
        venues=tuple(venues),
        freshness=tuple(impacts),
        boundaries=tuple(boundaries),
        max_age_ms=int(max_age_ms),
    )


__all__ = [
    "ClockDriftReport",
    "DEFAULT_NTP_HOSTS",
    "FreshnessImpact",
    "MEASURED",
    "NtpReading",
    "NtpReport",
    "UNAVAILABLE",
    "UNMEASURED_ERROR",
    "UNMEASURED_OFFLINE",
    "UNMEASURED_SAMPLE",
    "VenueDrift",
    "analyse_clock_drift",
    "freshness_impact",
    "measure_ntp",
    "read_system_time_source",
]
