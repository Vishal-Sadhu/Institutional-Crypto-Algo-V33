"""Dataset contracts, anomaly detection and quarantine accounting.

Anomalies are flagged and counted. Nothing is repaired, interpolated or
backfilled. A missing price stays missing; it never becomes zero.
"""
from __future__ import annotations

import hashlib
import json
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Tuple

from storage.phase2.schema import (
    PROXY_REQUIRED_FIELDS,
    PROXY_VENUES,
    iso_utc,
)


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    require_price: bool = False
    require_bid_ask: bool = False
    event_time_required: bool = True
    max_event_lag_ms: int = 5000
    max_future_skew_ms: int = 5000
    duplicate_keys: Tuple[str, ...] = ()
    sequence_group: Tuple[str, ...] = ("source_venue", "source_dataset", "symbol")
    check_sequence: bool = False
    check_l2: bool = False
    check_crossed: bool = False
    check_price_jumps: bool = False
    price_jump_pct: float = 25.0
    expected_interval_ms: Optional[int] = None
    proxy_expected: bool = False
    # "live": event age against receive time is a failure (default).
    # "archive": the rows are a historical file, so receive lag is recorded
    # but never treated as staleness; absence is judged by coverage instead.
    freshness_mode: str = "live"
    # REST snapshots may arrive with older native timestamps. Do not sort that
    # evidence away or let an older response replace newer market state.
    check_event_regression: bool = False
    required_fields: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.freshness_mode not in ("live", "archive"):
            raise ValueError(f"unknown freshness_mode: {self.freshness_mode!r}")


CRITICAL_FLAGS = {
    "MISSING_REQUIRED",
    "MISSING_RAW_PROVENANCE",
    "MISSING_PRICE",
    "ZERO_PRICE",
    "NEGATIVE_PRICE",
    "MISSING_BBO",
    "INVALID_BBO",
    "CROSSED_BOOK",
    "NEGATIVE_SIZE",
    "NEGATIVE_BID_SIZE",
    "NEGATIVE_ASK_SIZE",
    "NEGATIVE_OI",
    "NEGATIVE_OPEN_INTEREST",
    "PROXY_MAPPING_INCOMPLETE",
    "PROXY_LIVE_SIGNAL",
    "PROXY_VENUE_NOT_TAGGED",
    "FUTURE_EVENT_TIME",
    "EVENT_AHEAD_OF_RECEIPT",
    "EVENT_TIME_REGRESSION",
    "DUPLICATE",
    "SEQUENCE_GAP",
    "SEQUENCE_REGRESSION",
    "NO_L2_SNAPSHOT_BEFORE_DELTA",
}


@dataclass
class QualityReport:
    dataset_id: str
    freshness_mode: str = "live"
    total: int = 0
    valid: int = 0
    partial: int = 0
    invalid: int = 0
    flags: Counter = field(default_factory=Counter)
    duplicates: int = 0
    sequence_gaps: int = 0
    crossed_books: int = 0
    stale_rows: int = 0
    future_events: int = 0
    proxy_violations: int = 0
    event_time_absent: int = 0
    per_hour: Dict[str, int] = field(default_factory=dict)
    lag_ms: Dict[str, float] = field(default_factory=dict)
    coverage_gaps: List[Dict[str, Any]] = field(default_factory=list)
    quarantined_sample: List[Dict[str, Any]] = field(default_factory=list)
    quarantined_total: int = 0
    schema_drift: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "freshness_mode": self.freshness_mode,
            "total": self.total,
            "valid": self.valid,
            "partial": self.partial,
            "invalid": self.invalid,
            "quarantined_total": self.quarantined_total,
            "duplicates": self.duplicates,
            "sequence_gaps": self.sequence_gaps,
            "crossed_books": self.crossed_books,
            "stale_rows": self.stale_rows,
            "future_events": self.future_events,
            "proxy_violations": self.proxy_violations,
            "event_time_absent": self.event_time_absent,
            "flags": dict(sorted(self.flags.items())),
            "per_hour": dict(sorted(self.per_hour.items())),
            "lag_ms": self.lag_ms,
            "coverage_gaps": self.coverage_gaps,
            "quarantined_sample": self.quarantined_sample,
            "schema_drift": self.schema_drift,
        }


def _flag(flags: List[str], name: str) -> None:
    if name not in flags:
        flags.append(name)


def _is_critical(flags: Iterable[str]) -> bool:
    return any(f.split(":", 1)[0] in CRITICAL_FLAGS for f in flags)


def _row_key(row: Dict[str, Any], spec: DatasetSpec) -> Optional[Tuple[Any, ...]]:
    if spec.duplicate_keys:
        values = tuple(row.get(k) for k in spec.duplicate_keys)
        if all(v is not None and v != "" for v in values):
            return values
    payload = {k: v for k, v in row.items() if k not in ("data_quality_flags", "data_status")}
    return ("ROW", hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest())


def _hour_key(ms: Optional[int]) -> Optional[str]:
    if not ms:
        return None
    return iso_utc(int(ms))[:13] + ":00Z"  # type: ignore[index]


def _percentile(values: List[float], pct: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(float(ordered[idx]), 3)


def validate_rows(
    rows: Iterable[Dict[str, Any]],
    spec: DatasetSpec,
    *,
    expected_fields: Optional[Iterable[str]] = None,
) -> Tuple[List[Dict[str, Any]], QualityReport]:
    prepared = [dict(r) for r in rows]
    report = QualityReport(
        dataset_id=spec.dataset_id,
        freshness_mode=spec.freshness_mode,
        total=len(prepared),
    )
    if not prepared:
        return prepared, report

    annotated: List[Dict[str, Any]] = []
    for row in prepared:
        flags: List[str] = list(row.get("data_quality_flags") or [])
        receive = row.get("receive_timestamp_utc")
        local = row.get("local_timestamp_utc")
        event = row.get("event_timestamp_utc")

        for name in ("source_venue", "source_dataset", "symbol", "instrument_type", "event_type"):
            if not row.get(name):
                _flag(flags, f"MISSING_REQUIRED:{name}")
        channel_required = {
            "open_interest": ("open_interest",),
            "funding": ("funding_rate",),
            "liquidation": ("price", "size", "side"),
        }.get(row.get("event_type"), ())
        for name in (*spec.required_fields, *channel_required):
            if row.get(name) is None or row.get(name) == "":
                _flag(flags, f"MISSING_REQUIRED:{name}")
        if not receive or int(receive) <= 0:
            _flag(flags, "MISSING_REQUIRED:receive_timestamp_utc")
        if not local or int(local) <= 0:
            _flag(flags, "MISSING_REQUIRED:local_timestamp_utc")

        if not event:
            if spec.event_time_required:
                _flag(flags, "NO_EVENT_TIMESTAMP")
                _flag(flags, "MISSING_REQUIRED:event_timestamp_utc")
            report.event_time_absent += 1
        else:
            event = int(event)
            receive_i = int(receive) if receive else 0
            if receive_i and event > receive_i:
                # A tolerance is not evidence that the clocks are aligned.
                # Preserve raw clocks and quarantine even sub-tolerance skew.
                _flag(flags, "EVENT_AHEAD_OF_RECEIPT")
            if receive_i and event > receive_i + spec.max_future_skew_ms:
                _flag(flags, "FUTURE_EVENT_TIME")
                report.future_events += 1
            if receive_i:
                lag = receive_i - event
                if spec.freshness_mode == "live" and lag > spec.max_event_lag_ms:
                    _flag(flags, "STALE_EVENT")
                    report.stale_rows += 1
            if not row.get("event_time_precision"):
                _flag(flags, "TIMESTAMP_UNIT_UNSPECIFIED")

        price = row.get("price")
        if spec.require_price:
            if price is None:
                _flag(flags, "MISSING_PRICE")
            elif float(price) == 0:
                _flag(flags, "ZERO_PRICE")
            elif float(price) < 0:
                _flag(flags, "NEGATIVE_PRICE")

        size = row.get("size")
        if size is not None:
            if float(size) < 0:
                _flag(flags, "NEGATIVE_SIZE")
            elif float(size) == 0 and price is not None:
                _flag(flags, "ZERO_SIZE")

        if spec.require_bid_ask:
            bid, ask = row.get("bid_price"), row.get("ask_price")
            if bid is None or ask is None:
                _flag(flags, "MISSING_BBO")
            elif float(bid) <= 0 or float(ask) <= 0:
                _flag(flags, "INVALID_BBO")
            elif float(bid) > float(ask):
                _flag(flags, "CROSSED_BOOK")
                report.crossed_books += 1
            elif float(bid) == float(ask):
                _flag(flags, "LOCKED_BOOK")

        for name in ("bid_size", "ask_size", "open_interest"):
            value = row.get(name)
            if value is not None and float(value) < 0:
                _flag(flags, f"NEGATIVE_{name.upper()}")

        proxy_only = bool(row.get("proxy_only"))
        venue = str(row.get("source_venue") or "")
        if proxy_only:
            for name in PROXY_REQUIRED_FIELDS:
                if not row.get(name):
                    _flag(flags, "PROXY_MAPPING_INCOMPLETE")
            if row.get("live_signal_allowed"):
                _flag(flags, "PROXY_LIVE_SIGNAL")
                report.proxy_violations += 1
        elif venue in PROXY_VENUES:
            _flag(flags, "PROXY_VENUE_NOT_TAGGED")
            report.proxy_violations += 1

        row["data_quality_flags"] = sorted(set(flags))
        annotated.append(row)

    if spec.check_event_regression:
        high_water: Dict[Tuple[Any, ...], int] = {}
        # Receipt order is availability order; stable sorting preserves ties.
        for row in sorted(annotated, key=lambda r: r.get("receive_timestamp_utc") or 0):
            event = row.get("event_timestamp_utc")
            if event is None:
                continue
            key = tuple(row.get(k) for k in spec.sequence_group)
            previous = high_water.get(key)
            if previous is not None and int(event) < previous:
                row["data_quality_flags"] = sorted(
                    set(row["data_quality_flags"]) | {"EVENT_TIME_REGRESSION"}
                )
            high_water[key] = max(previous, int(event)) if previous is not None else int(event)

    # Duplicate detection keeps the first occurrence and quarantines later copies.
    seen: Dict[Tuple[Any, ...], int] = {}
    for idx, row in enumerate(annotated):
        key = _row_key(row, spec)
        if key is None:
            continue
        if key in seen:
            row["data_quality_flags"] = sorted(set(row["data_quality_flags"]) | {"DUPLICATE"})
            report.duplicates += 1
        else:
            seen[key] = idx

    # Sequence continuity and L2 snapshot discipline.
    if spec.check_sequence or spec.check_l2:
        groups: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
        for row in annotated:
            groups[tuple(row.get(k) for k in spec.sequence_group)].append(row)
        for _key, group in groups.items():
            group.sort(key=lambda r: r.get("receive_timestamp_utc") or 0)
            last_seq: Optional[int] = None
            snapshot_seen = False
            for row in group:
                if row.get("event_type") == "orderbook_snapshot":
                    snapshot_seen = not _is_critical(row.get("data_quality_flags") or [])
                    last_seq = _as_int(row.get("sequence_id")) if snapshot_seen else None
                    continue
                if spec.check_l2 and row.get("event_type") == "orderbook_delta" and not snapshot_seen:
                    row["data_quality_flags"] = sorted(
                        set(row["data_quality_flags"]) | {"NO_L2_SNAPSHOT_BEFORE_DELTA"}
                    )
                seq = _as_int(row.get("sequence_id"))
                if seq is not None and last_seq is not None:
                    if seq <= last_seq:
                        row["data_quality_flags"] = sorted(
                            set(row["data_quality_flags"]) | {"SEQUENCE_REGRESSION"}
                        )
                        if spec.check_l2:
                            snapshot_seen = False
                    elif seq > last_seq + 1:
                        row["data_quality_flags"] = sorted(
                            set(row["data_quality_flags"]) | {f"SEQUENCE_GAP:{seq - last_seq - 1}"}
                        )
                        report.sequence_gaps += 1
                        if spec.check_l2:
                            snapshot_seen = False
                if seq is not None:
                    last_seq = seq

    # Sudden price jumps are flagged, not corrected.
    if spec.check_price_jumps:
        groups = defaultdict(list)
        for row in annotated:
            if row.get("price") is not None:
                groups[tuple(row.get(k) for k in spec.sequence_group)].append(row)
        for _key, group in groups.items():
            group.sort(key=lambda r: (r.get("event_timestamp_utc") or r.get("receive_timestamp_utc") or 0))
            prev: Optional[Dict[str, Any]] = None
            for row in group:
                if prev is not None:
                    p0, p1 = float(prev["price"]), float(row["price"])
                    if p0 > 0:
                        change = abs(p1 / p0 - 1.0) * 100.0
                        if change > spec.price_jump_pct:
                            row["data_quality_flags"] = sorted(
                                set(row["data_quality_flags"]) | {f"SUSPICIOUS_PRICE_JUMP:{change:.2f}pct"}
                            )
                prev = row

    # Final status, coverage, lag distribution and quarantine accounting.
    lags: List[float] = []
    for row in annotated:
        flags = row.get("data_quality_flags") or []
        critical = _is_critical(flags)
        if critical:
            row["data_status"] = "INVALID"
            report.invalid += 1
            report.quarantined_total += 1
            if len(report.quarantined_sample) < 200:
                report.quarantined_sample.append(
                    {
                        "source_row_id": row.get("source_row_id"),
                        "symbol": row.get("symbol"),
                        "event_type": row.get("event_type"),
                        "event_timestamp_utc": row.get("event_timestamp_utc"),
                        "receive_timestamp_utc": row.get("receive_timestamp_utc"),
                        "flags": flags,
                    }
                )
        elif "STALE_EVENT" in flags:
            row["data_status"] = "STALE"
            report.partial += 1
        elif flags:
            row["data_status"] = "PARTIAL"
            report.partial += 1
        else:
            row["data_status"] = "REAL"
            report.valid += 1
        for flag in flags:
            report.flags[flag.split(":", 1)[0]] += 1

        stamp = row.get("event_timestamp_utc") or row.get("receive_timestamp_utc")
        hour = _hour_key(stamp)
        if hour:
            report.per_hour[hour] = report.per_hour.get(hour, 0) + 1
        if row.get("event_timestamp_utc") and row.get("receive_timestamp_utc"):
            lags.append(float(row["receive_timestamp_utc"]) - float(row["event_timestamp_utc"]))

    report.lag_ms = {
        "p50": _percentile(lags, 50),
        "p95": _percentile(lags, 95),
        "p99": _percentile(lags, 99),
        "max": round(max(lags), 3) if lags else None,
        "mean": round(statistics.fmean(lags), 3) if lags else None,
    }
    if spec.expected_interval_ms:
        stamps = sorted(
            int(r["receive_timestamp_utc"])
            for r in annotated
            if r.get("receive_timestamp_utc")
        )
        for prev, cur in zip(stamps, stamps[1:]):
            gap = cur - prev
            if gap > spec.expected_interval_ms * 2:
                report.coverage_gaps.append(
                    {
                        "start_utc": iso_utc(prev),
                        "end_utc": iso_utc(cur),
                        "gap_ms": gap,
                        "expected_ms": spec.expected_interval_ms,
                    }
                )
    if expected_fields:
        for name in expected_fields:
            missing = sum(1 for r in annotated if r.get(name) is None)
            if missing:
                report.schema_drift[name] = missing
    return annotated, report


def _as_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None
