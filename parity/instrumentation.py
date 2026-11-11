"""Phase 5 — Prometheus metrics, Grafana dashboard and lifecycle logs.

The six roadmap metric families are exported from an isolated
``CollectorRegistry`` so a test run cannot leak state into the process-wide
default registry, and so ``generate_latest`` produces a snapshot we can ship and
verify:

``freshness_lag_ms``      gauge   {venue, feature}
``event_rate_per_sec``    gauge   {venue, event_type}
``ws_reconnect_total``    counter {instrument, kind}
``sequence_gap_total``    counter {instrument}
``parity_match_ratio``    gauge   {level}
``first_divergence_count``gauge   {stage, diff_class}

``clock_offset_ms`` carries the NTP / per-feed drift measurement, because a
parity run that ignores clock error is not a parity run.

Lifecycle logs record the same decision at six stages
(``raw_event -> state -> feature -> score -> gate -> decision``) as JSONL and
Parquet, keyed by ``correlation_id = decision_id`` so any decision can be walked
forward and any stage diffed across pipelines.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Sequence, Tuple

import polars as pl
from prometheus_client import CollectorRegistry, Counter, Gauge, generate_latest

from replay.events import CanonicalEvent

LIFECYCLE_STAGES: Tuple[str, ...] = (
    "raw_event",
    "state",
    "feature",
    "score",
    "gate",
    "decision",
)

METRIC_NAMES: Tuple[str, ...] = (
    "freshness_lag_ms",
    "event_rate_per_sec",
    "ws_reconnect_total",
    "sequence_gap_total",
    "parity_match_ratio",
    "first_divergence_count",
)


def _iso(ts_ms: int) -> str:
    stamp = datetime.fromtimestamp(int(ts_ms) / 1000.0, tz=timezone.utc)
    return stamp.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Phase5Metrics:
    """Six roadmap metric families plus clock offset, in a private registry."""

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()
        self.freshness_lag_ms = Gauge(
            "freshness_lag_ms",
            "Age of the newest feature input at the decision timestamp",
            ["venue", "feature"],
            registry=self.registry,
        )
        self.event_rate_per_sec = Gauge(
            "event_rate_per_sec",
            "Observed event rate per venue and event type",
            ["venue", "event_type"],
            registry=self.registry,
        )
        self.ws_reconnect_total = Counter(
            "ws_reconnect_total",
            "WebSocket reconnect / resync boundaries",
            ["instrument", "kind"],
            registry=self.registry,
        )
        self.sequence_gap_total = Counter(
            "sequence_gap_total",
            "Per-instrument sequence discontinuities",
            ["instrument"],
            registry=self.registry,
        )
        self.parity_match_ratio = Gauge(
            "parity_match_ratio",
            "Fraction of decisions matching exactly at each parity level",
            ["level"],
            registry=self.registry,
        )
        self.first_divergence_count = Gauge(
            "first_divergence_count",
            "First-divergence count by causing stage and diff class",
            ["stage", "diff_class"],
            registry=self.registry,
        )
        self.clock_offset_ms = Gauge(
            "clock_offset_ms",
            "Measured clock offset (guard margin is subtracted before use)",
            ["scope"],
            registry=self.registry,
        )

    # ------------------------------------------------------------------ gauges
    def observe_freshness(self, venue: str, feature: str, lag_ms: float) -> None:
        self.freshness_lag_ms.labels(venue=str(venue), feature=str(feature)).set(float(lag_ms))

    def observe_event_rate(self, venue: str, event_type: str, rate: float) -> None:
        self.event_rate_per_sec.labels(venue=str(venue), event_type=str(event_type)).set(
            float(rate)
        )

    def set_parity(self, level: int, ratio: float) -> None:
        self.parity_match_ratio.labels(level=str(int(level))).set(
            max(0.0, min(1.0, float(ratio)))
        )

    def set_first_divergences(self, counts: Mapping[Tuple[str, str], int]) -> None:
        for (stage, diff_class), value in counts.items():
            self.first_divergence_count.labels(
                stage=str(stage), diff_class=str(diff_class)
            ).set(float(value))

    def set_clock_offset(self, scope: str, offset_ms: float) -> None:
        self.clock_offset_ms.labels(scope=str(scope)).set(float(offset_ms))

    # ---------------------------------------------------------------- counters
    def inc_reconnect(self, instrument: str, kind: str = "TOTAL", value: int = 1) -> None:
        if value:
            self.ws_reconnect_total.labels(instrument=str(instrument), kind=str(kind)).inc(
                int(value)
            )

    def inc_sequence_gap(self, instrument: str, value: int = 1) -> None:
        if value:
            self.sequence_gap_total.labels(instrument=str(instrument)).inc(int(value))

    # ----------------------------------------------------------------- outputs
    def snapshot(self) -> str:
        return generate_latest(self.registry).decode("utf-8")

    def write_prom(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.snapshot(), encoding="utf-8")
        return target

    def grafana_dashboard(self) -> Dict[str, Any]:
        """A minimal, importable dashboard: one panel per metric family."""
        return build_grafana_dashboard()


def build_grafana_dashboard(*, uid: str = "phase5-parity") -> Dict[str, Any]:
    panels: List[Dict[str, Any]] = []

    def panel(
        title: str,
        expr: str,
        *,
        kind: str = "timeseries",
        unit: str = "short",
        x: int,
        y: int,
        w: int = 12,
        h: int = 8,
    ) -> None:
        panels.append(
            {
                "id": len(panels) + 1,
                "type": kind,
                "title": title,
                "gridPos": {"x": x, "y": y, "w": w, "h": h},
                "datasource": {"type": "prometheus", "uid": "${DS_PROMETHEUS}"},
                "fieldConfig": {"defaults": {"unit": unit}, "overrides": []},
                "targets": [
                    {
                        "refId": "A",
                        "expr": expr,
                        "legendFormat": "{{__auto}}",
                        "datasource": {"type": "prometheus", "uid": "${DS_PROMETHEUS}"},
                    }
                ],
            }
        )

    panel("Parity match ratio by level", "parity_match_ratio", unit="percentunit", x=0, y=0)
    panel(
        "First divergences by stage",
        "sum by (stage) (first_divergence_count)",
        kind="bargauge",
        x=12,
        y=0,
    )
    panel("Freshness lag (ms)", "freshness_lag_ms", unit="ms", x=0, y=8)
    panel("Event rate per second", "event_rate_per_sec", unit="reqps", x=12, y=8)
    panel(
        "WS reconnects",
        "sum by (instrument, kind) (increase(ws_reconnect_total[$__rate_interval]))",
        kind="stat",
        x=0,
        y=16,
    )
    panel(
        "Sequence gaps",
        "sum by (instrument) (increase(sequence_gap_total[$__rate_interval]))",
        kind="stat",
        x=12,
        y=16,
    )
    panel("Clock offset (ms)", "clock_offset_ms", unit="ms", x=0, y=24, w=24)

    return {
        "uid": uid,
        "title": "Phase 5 — Live PAPER vs Replay Parity",
        "tags": ["v3.3", "phase5", "parity"],
        "timezone": "utc",
        "schemaVersion": 39,
        "version": 1,
        "refresh": "30s",
        "editable": True,
        "time": {"from": "now-6h", "to": "now"},
        "templating": {
            "list": [
                {
                    "name": "DS_PROMETHEUS",
                    "label": "Prometheus",
                    "type": "datasource",
                    "query": "prometheus",
                    "current": {},
                }
            ]
        },
        "panels": panels,
    }


def write_grafana_dashboard(path: str | Path, *, uid: str = "phase5-parity") -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(build_grafana_dashboard(uid=uid), indent=2, sort_keys=True),
        encoding="utf-8",
    )
    return target


# ══════════════════════════════════════════════════════════════════════════════
#  Event rates
# ══════════════════════════════════════════════════════════════════════════════
def event_rates(events: Sequence[CanonicalEvent]) -> List[Dict[str, Any]]:
    """Average event rate per (venue, event_type) over the observed span."""
    grouped: Dict[Tuple[str, str], List[int]] = {}
    for event in events:
        grouped.setdefault((event.venue, event.event_type), []).append(
            int(event.receive_timestamp)
        )
    rows: List[Dict[str, Any]] = []
    for (venue, event_type), stamps in sorted(grouped.items()):
        span_ms = max(stamps) - min(stamps)
        span_s = span_ms / 1000.0
        rate = (len(stamps) - 1) / span_s if span_s > 0 else float(len(stamps))
        rows.append(
            {
                "venue": venue,
                "event_type": event_type,
                "count": len(stamps),
                "span_ms": span_ms,
                "rate_per_sec": rate,
            }
        )
    return rows


# ══════════════════════════════════════════════════════════════════════════════
#  Lifecycle logs
# ══════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class LifecycleRecord:
    correlation_id: str
    stage: str
    ts_ms: int
    pipeline: str
    symbol: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "correlation_id": self.correlation_id,
            "stage": self.stage,
            "timestamp_utc": _iso(self.ts_ms),
            "ts_ms": int(self.ts_ms),
            "pipeline": self.pipeline,
            "symbol": self.symbol,
            "payload": dict(self.payload),
        }


_STAGE_FIELDS: Mapping[str, Tuple[str, ...]] = {
    "raw_event": ("event_stream_hash", "n_events_known", "last_receive_ts"),
    "state": (
        "market_state_hash",
        "last_price",
        "best_bid",
        "best_ask",
        "spread_bps",
        "liquidity_state",
        "regime_state",
        "option_state_id",
    ),
    "feature": (
        "feature_hash",
        "cvd",
        "cvd_age_ms",
        "ofi",
        "ofi_age_ms",
        "oi",
        "oi_age_ms",
        "funding",
        "funding_age_ms",
    ),
    "score": (
        "score_hash",
        "institutional_score",
        "raw_score",
        "correlation_adjusted_score",
        "component_json",
    ),
    "gate": (
        "freshness_gate",
        "feature_validity_gate",
        "risk_gate",
        "execution_gate",
        "kill_switch_state",
    ),
    "decision": (
        "final_decision",
        "primary_reason",
        "secondary_reasons",
        "confirmation_state",
        "sim_fill_status",
    ),
}


def lifecycle_records(frame: pl.DataFrame) -> List[LifecycleRecord]:
    """Expand a parity frame into one record per decision per stage."""
    records: List[LifecycleRecord] = []
    for row in frame.iter_rows(named=True):
        for stage in LIFECYCLE_STAGES:
            payload = {name: row[name] for name in _STAGE_FIELDS[stage] if name in row}
            records.append(
                LifecycleRecord(
                    correlation_id=str(row["decision_id"]),
                    stage=stage,
                    ts_ms=int(row["timestamp_ms"]),
                    pipeline=str(row["pipeline"]),
                    symbol=str(row["symbol"]),
                    payload=payload,
                )
            )
    return records


def write_lifecycle_jsonl(records: Iterable[LifecycleRecord], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record.as_dict(), sort_keys=True) + "\n")
    return target


def lifecycle_frame(records: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    rows = [
        {
            "correlation_id": item["correlation_id"],
            "stage": item["stage"],
            "ts_ms": int(item["ts_ms"]),
            "pipeline": item["pipeline"],
            "symbol": item["symbol"],
            "payload_json": json.dumps(item["payload"], sort_keys=True),
        }
        for item in records
    ]
    schema = {
        "correlation_id": pl.Utf8,
        "stage": pl.Utf8,
        "ts_ms": pl.Int64,
        "pipeline": pl.Utf8,
        "symbol": pl.Utf8,
        "payload_json": pl.Utf8,
    }
    return pl.DataFrame(rows, schema=schema) if rows else pl.DataFrame(schema=schema)


def write_lifecycle_parquet(records: Iterable[LifecycleRecord], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lifecycle_frame(record.as_dict() for record in records).write_parquet(target)
    return target


__all__ = [
    "LIFECYCLE_STAGES",
    "LifecycleRecord",
    "METRIC_NAMES",
    "Phase5Metrics",
    "build_grafana_dashboard",
    "event_rates",
    "lifecycle_frame",
    "lifecycle_records",
    "write_grafana_dashboard",
    "write_lifecycle_jsonl",
    "write_lifecycle_parquet",
]
