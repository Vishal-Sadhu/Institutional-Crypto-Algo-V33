#!/usr/bin/env python
"""Phase 5 — live PAPER vs deterministic replay parity.

Runs the same bounded Phase 2 capture through two independently orchestrated
pipelines (the Phase 4 batch ``ReplayEngine`` and the streaming ``PaperSession``
with the production ``PaperJournal`` CSV boundary), compares all seven parity
levels, classifies every divergence with the 17-class ``DIFF_`` taxonomy, proves
the investigator's causal ordering with injected probes, and writes the seven
required deliverables plus supporting evidence.

No exchange connection is opened and no order is ever placed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tools"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

from execution.paper_journal import PaperJournal  # noqa: E402
from parity import duckdb_engine  # noqa: E402
from parity.builders import (  # noqa: E402
    MODEL_VERSION,
    build_paper_parity_frame,
    build_replay_parity_frame,
    config_hash,
)
from parity.clock_drift import (  # noqa: E402
    analyse_clock_drift,
    measure_ntp,
    read_system_time_source,
)
from parity.frames import LEVEL_FIELDS, NON_COMPARABLE, PARITY_COLUMNS  # noqa: E402
from parity.hashes import (  # noqa: E402
    LEGACY_ALGORITHM,
    PRIMARY_ALGORITHM,
    hash_frame,
)
from parity.historical import diagnose_journal  # noqa: E402
from parity.instrumentation import Phase5Metrics, event_rates  # noqa: E402
from parity.investigator import (  # noqa: E402
    STAGE_OF_LEVEL,
    Boundary,
    ParityInvestigator,
)
from parity.levels import compare_frames  # noqa: E402
from parity.paper_adapter import PaperSession  # noqa: E402
from parity.reconnect import analyse_reconnects  # noqa: E402
from parity.taxonomy import (  # noqa: E402
    ALL_DIFF_CLASSES,
    DIFF_CLASS_COUNT,
    DiffClass,
    UnclassifiedDivergence,
    classify_field,
    classify_global,
    classify_l1,
    classify_reason,
)
from replay.engine import ReplayConfig, ReplayEngine  # noqa: E402
from replay.events import CanonicalEvent, order_events  # noqa: E402
from storage.phase2.clock import OffsetEstimate  # noqa: E402
from validation.phase5_reports import (  # noqa: E402
    REQUIRED_REPORTS,
    SUPPORTING_REPORTS,
    generate_phase5_reports,
)
from phase4_run import _config as phase4_config  # noqa: E402
from phase4_run import _sha256_file, load_events  # noqa: E402

HISTORICAL_JOURNAL = ROOT / "datasets" / "PHASE10_GEX_PAPER_SIGNALS.csv"
PHASE4_LEDGER = ROOT / "data" / "reports" / "decision_ledger.parquet"
JOURNAL_ROOT = Path("D:/Crypto_Algo_Resources/tmp/phase5_parity_20261107/journal")
REPLAY_SOURCE = "PHASE5_REPLAY"
PAPER_SOURCE = "PHASE5_PARITY"
WINDOW_MS = 600_000

#: DIFF class -> the stage that produces it (used for zero-count metrics).
CLASS_STAGE: Mapping[str, str] = {
    DiffClass.TIMESTAMP_ALIGNMENT.value: "raw_event",
    DiffClass.EVENT_ORDER.value: "raw_event",
    DiffClass.DUPLICATE_HANDLING.value: "raw_event",
    DiffClass.FEATURE_STATE.value: "feature",
    DiffClass.FEATURE_AGE.value: "feature",
    DiffClass.FRESHNESS.value: "gate",
    DiffClass.DERIBIT_REFERENCE.value: "state",
    DiffClass.BINANCE_PERP_REFERENCE.value: "feature",
    DiffClass.DELTA_TRIGGER.value: "state",
    DiffClass.CONFIRMATION_RULE.value: "decision",
    DiffClass.SCORER.value: "score",
    DiffClass.RISK_GATE.value: "gate",
    DiffClass.EXECUTION_GATE.value: "execution",
    DiffClass.KILL_SWITCH.value: "gate",
    DiffClass.STATE_INITIALIZATION.value: "state",
    DiffClass.CONFIGURATION.value: "raw_event",
    DiffClass.MODEL_VERSION.value: "score",
}

#: Sample reasons that must each land in a declared class.
REASON_SAMPLES: Tuple[str, ...] = (
    "KILL_SWITCH_ACTIVE",
    "FEATURE_WARMUP_INCOMPLETE",
    "DECISION_NO_TRADE_SCORE=44.2",
    "DERIBIT_OPTIONS_STALE",
    "DELTA_STALE \ufffd \ufffd4.A NO TRADE",
    "FEATURE_INVALID:funding",
    "SPREAD_TOO_WIDE",
    "TRADE_CONFIRMED",
)


def _runtime() -> str:
    import platform
    from importlib.metadata import version

    parts = [
        f"python {platform.python_version()}",
        f"polars {pl.__version__}",
        f"blake3 {version('blake3')}",
        f"duckdb {version('duckdb')}",
        f"ntplib {version('ntplib')}",
        f"prometheus-client {version('prometheus-client')}",
        f"river {version('river')}",
        f"scipy {version('scipy')}",
    ]
    return ", ".join(parts)


# ══════════════════════════════════════════════════════════════════════════════
#  Controlled parity input
# ══════════════════════════════════════════════════════════════════════════════
def _parity_feed(
    events: Sequence[CanonicalEvent], start_ms: int, end_ms: int, interval_ms: int
) -> Tuple[List[CanonicalEvent], int, int, Dict[str, int]]:
    """Slice the capture into one matched window both orchestrators ingest.

    The decision grid is ``first_ordered_receive + k * interval``. Events whose
    receipt is earlier than that origin are dropped because the batch engine's
    own clock excludes them; after the drop the earliest receipt *is* the
    origin, so the streaming cursor and the batch clock produce the same ticks.
    """
    windowed = [
        event
        for event in events
        if int(start_ms) <= int(event.receive_timestamp) <= int(end_ms)
    ]
    if not windowed:
        raise RuntimeError("no capture events inside the parity window")
    origin = int(order_events(windowed)[0].receive_timestamp)
    dropped = [e for e in windowed if int(e.receive_timestamp) < origin]
    feed = [e for e in windowed if int(e.receive_timestamp) >= origin]
    ordered = order_events(feed)
    decision_start = int(min(e.receive_timestamp for e in feed))
    if decision_start != origin or int(ordered[0].receive_timestamp) != origin:
        raise RuntimeError("decision clock origin could not be aligned across pipelines")
    last_ordered_receive = int(ordered[-1].receive_timestamp)
    decision_end = origin + ((last_ordered_receive - origin) // int(interval_ms)) * int(interval_ms)
    stats = {
        "window_start_ms": int(start_ms),
        "window_end_ms": int(end_ms),
        "feed_events": len(feed),
        "dropped_before_origin": len(dropped),
        "decision_start_ms": decision_start,
        "decision_end_ms": decision_end,
        "decision_interval_ms": int(interval_ms),
        "expected_decisions": (decision_end - decision_start) // int(interval_ms) + 1,
    }
    return feed, decision_start, decision_end, stats


def _config(decision_start: int, decision_end: int) -> ReplayConfig:
    base = phase4_config()
    return ReplayConfig(
        symbol=base.symbol,
        decision_interval_ms=base.decision_interval_ms,
        decision_start_ms=int(decision_start),
        decision_end_ms=int(decision_end),
        warmup_lookback_ms=base.warmup_lookback_ms,
        session_gap_ms=base.session_gap_ms,
        max_feature_age_ms=base.max_feature_age_ms,
        max_quote_age_ms=base.max_quote_age_ms,
        max_regime_spread_bps=base.max_regime_spread_bps,
        max_order_size=base.max_order_size,
        top3_depth_fraction=base.top3_depth_fraction,
        oi_max_age_ms=base.oi_max_age_ms,
        funding_max_age_ms=base.funding_max_age_ms,
    )


def _fresh_journal() -> PaperJournal:
    if JOURNAL_ROOT.exists():
        shutil.rmtree(JOURNAL_ROOT, ignore_errors=True)
    return PaperJournal(JOURNAL_ROOT)


# ══════════════════════════════════════════════════════════════════════════════
#  Divergence probes
# ══════════════════════════════════════════════════════════════════════════════
def _mutate_one(
    frame: pl.DataFrame, decision_id: str, values: Mapping[str, Any]
) -> pl.DataFrame:
    return frame.with_columns(
        [
            pl.when(pl.col("decision_id") == decision_id)
            .then(pl.lit(value).cast(frame.schema[name]))
            .otherwise(pl.col(name))
            .alias(name)
            for name, value in values.items()
        ]
    )


def _probe_target(frame: pl.DataFrame, column: str) -> Dict[str, Any]:
    for row in frame.iter_rows(named=True):
        if row[column] is not None:
            return row
    raise RuntimeError(f"no decision with a non-null {column} to perturb")


def _run_probe(
    name: str,
    level: int,
    mutations: Mapping[str, Any],
    *,
    paper_frame: pl.DataFrame,
    replay_frame: pl.DataFrame,
    target: str,
) -> Dict[str, Any]:
    perturbed = _mutate_one(paper_frame, target, mutations)
    probe_report = compare_frames(perturbed, replay_frame)
    investigator = ParityInvestigator(
        probe_report, total_decisions=probe_report.levels[0].compared
    )
    first = investigator.first_divergence()
    first_level = probe_report.first_level(target)
    chain = investigator.chain(target)
    field = next(iter(mutations))
    expected = classify_field(
        level, field, l1_context="timestamp" if level == 1 else None
    ).value
    passed = (
        first is not None
        and first.decision_id == target
        and first.level == level
        and first.field == field
        and first.diff_class == expected
        and first_level == level
    )
    return {
        "probe": name,
        "level": level,
        "field": field,
        "target_decision": target,
        "expected_class": expected,
        "first_level": first_level,
        "root_stage": first.stage if first else "",
        "root_field": first.field if first else "",
        "root_class": first.diff_class if first else "",
        "stages": ",".join(chain.stages_affected) if chain else "",
        "downstream": ",".join(chain.downstream_classes) if chain else "",
        "passed": bool(passed),
    }


def _divergence_probes(
    paper_frame: pl.DataFrame, replay_frame: pl.DataFrame
) -> List[Dict[str, Any]]:
    probes: List[Dict[str, Any]] = []

    row = _probe_target(paper_frame, "n_events_known")
    probes.append(
        _run_probe(
            "level_1_raw_event",
            1,
            {"n_events_known": int(row["n_events_known"]) + 1},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    row = _probe_target(paper_frame, "last_price")
    probes.append(
        _run_probe(
            "level_2_market_state",
            2,
            {"last_price": float(row["last_price"]) + 1.0},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    row = _probe_target(paper_frame, "cvd")
    probes.append(
        _run_probe(
            "level_3_feature",
            3,
            {"cvd": float(row["cvd"]) + 1.0},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    row = _probe_target(paper_frame, "institutional_score")
    probes.append(
        _run_probe(
            "level_4_score",
            4,
            {"institutional_score": float(row["institutional_score"]) + 1.0},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    row = _probe_target(paper_frame, "risk_gate")
    probes.append(
        _run_probe(
            "level_5_gate",
            5,
            {"risk_gate": "FAIL"},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    row = _probe_target(paper_frame, "primary_reason")
    probes.append(
        _run_probe(
            "level_6_decision",
            6,
            {"primary_reason": "PROBE_DIVERGENCE"},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    row = _probe_target(paper_frame, "sim_fill_status")
    probes.append(
        _run_probe(
            "level_7_execution",
            7,
            {"sim_fill_status": "FILLED"},
            paper_frame=paper_frame,
            replay_frame=replay_frame,
            target=str(row["decision_id"]),
        )
    )
    # Causal ordering: perturb state and score on the same decision. The root
    # must be the state divergence, with the score mismatch reported downstream.
    row = _probe_target(paper_frame, "last_price")
    chained = _run_probe(
        "causal_chain_state_then_score",
        2,
        {
            "last_price": float(row["last_price"]) + 1.0,
            "institutional_score": float(row["institutional_score"]) + 1.0,
        },
        paper_frame=paper_frame,
        replay_frame=replay_frame,
        target=str(row["decision_id"]),
    )
    chained["passed"] = bool(
        chained["passed"]
        and "score" in chained["stages"].split(",")
        and DiffClass.SCORER.value in chained["downstream"].split(",")
    )
    probes.append(chained)
    return probes


# ══════════════════════════════════════════════════════════════════════════════
#  Instrumentation
# ══════════════════════════════════════════════════════════════════════════════
def _first_divergence_counts(report) -> Dict[Tuple[str, str], int]:
    counts: Dict[Tuple[str, str], int] = {
        (stage, name): 0 for name, stage in CLASS_STAGE.items()
    }
    for level in report.levels:
        for mismatch in level.mismatches:
            decision_id = mismatch.decision_id
            if report.first_level(decision_id) != level.level:
                continue
            key = (STAGE_OF_LEVEL[level.level], mismatch.diff_class)
            counts[key] = counts.get(key, 0) + 1
    return counts


def _populate_metrics(
    metrics: Phase5Metrics,
    *,
    report,
    ledger: pl.DataFrame,
    feed: Sequence[CanonicalEvent],
    reconnect_report,
    reconnect_probe: Mapping[str, Any],
    clock_report,
) -> None:
    for level in report.levels:
        metrics.set_parity(level.level, level.match_ratio)
    metrics.set_first_divergences(_first_divergence_counts(report))

    for row in event_rates(feed):
        metrics.observe_event_rate(
            row["venue"], row["event_type"], float(row["rate_per_sec"])
        )

    for feature, venue, column in (
        ("cvd", "delta", "cvd_age_ms"),
        ("ofi", "delta", "ofi_age_ms"),
        ("oi", "binance", "oi_age_ms"),
        ("funding", "binance", "funding_age_ms"),
    ):
        known = ledger[column].drop_nulls()
        if known.len():
            metrics.observe_freshness(venue, feature, float(known[-1]))

    symbol = str(ledger["symbol"][0]) if ledger.height else "BTCUSD"
    totals = reconnect_report.totals
    for kind, value in totals.items():
        metrics.inc_reconnect(symbol, kind, int(value))
    metrics.inc_sequence_gap(symbol, int(totals["sequence_gaps"]))
    probe_gaps = int(reconnect_probe.get("sequence_gaps", 0))
    if probe_gaps:
        metrics.inc_sequence_gap(f"{symbol}:PROBE", probe_gaps)

    if clock_report.ntp.offset_ms is not None:
        metrics.set_clock_offset("ntp", float(clock_report.ntp.offset_ms))
    else:
        metrics.set_clock_offset("ntp", 0.0)
        metrics.set_clock_offset(f"ntp:{clock_report.ntp.status}", 0.0)
    for drift in clock_report.venues:
        if drift.shift_ms is not None:
            metrics.set_clock_offset(f"{drift.venue}:{drift.event_type}", float(drift.shift_ms))


def _reconnect_probe() -> Dict[str, Any]:
    """A synthetic gap + snapshot proves the detector fires when it must."""
    from replay.events import CanonicalEvent

    base = 1_700_000_000_000
    sequences = (1, 2, 3, 5, 9, 10)
    events = [
        CanonicalEvent(
            event_timestamp=base + index * 1_000,
            receive_timestamp=base + index * 1_000,
            venue="delta",
            instrument="BTCUSD",
            event_type="BOOK",
            sequence_id=sequence,
            source_row_id=f"probe:book:{index}",
            payload={
                "best_bid": 100.0,
                "best_ask": 100.1,
                "bid_size": 10.0,
                "ask_size": 10.0,
                "sequence_id": sequence,
                "is_snapshot": sequence == 9,
            },
        )
        for index, sequence in enumerate(sequences)
    ]
    decision_ids = [f"BTCUSD:{base + index * 1_000}" for index in range(len(sequences))]
    report = analyse_reconnects(
        events, decision_ids=decision_ids, symbol="BTCUSD", warmup_ms=2_000, silence_ms=5_000
    )
    totals = report.totals
    passed = (
        totals["sequence_gaps"] >= 1
        and totals["snapshot_resyncs"] == 1
        and totals["reconnects"] >= 2
        and len(report.quarantined_decisions) > 0
    )
    return {
        "sequence_gaps": int(totals["sequence_gaps"]),
        "snapshot_resyncs": int(totals["snapshot_resyncs"]),
        "reconnects": int(totals["reconnects"]),
        "quarantined_decisions": len(report.quarantined_decisions),
        "warmup_windows": len(report.warmup_windows),
        "passed": bool(passed),
    }


def _taxonomy_reachable() -> Tuple[bool, Dict[str, str]]:
    """Prove all 17 classes are reachable through declared entry points."""
    reachable: Dict[str, str] = {}
    for level, fields in LEVEL_FIELDS.items():
        for field in fields:
            diff_class = classify_field(
                level, field, l1_context="timestamp" if level == 1 else None
            )
            reachable.setdefault(diff_class.value, f"L{level}.{field}")
    for context in ("duplicate", "order", "timestamp"):
        reachable.setdefault(classify_l1(context).value, f"l1:{context}")
    for reason in REASON_SAMPLES:
        reachable.setdefault(classify_reason(reason).value, f"reason:{reason[:24]}")
    reachable.setdefault(
        classify_global(config_hash_equal=False).value, "global:config_hash"
    )
    reachable.setdefault(
        classify_global(model_version_equal=False).value, "global:model_version"
    )
    unknown_raises = False
    try:
        classify_field(4, "not_a_field")
    except UnclassifiedDivergence:
        unknown_raises = True
    complete = (
        DIFF_CLASS_COUNT == 17
        and set(reachable) == set(ALL_DIFF_CLASSES)
        and unknown_raises
    )
    return complete, reachable


# ══════════════════════════════════════════════════════════════════════════════
#  Joins
# ══════════════════════════════════════════════════════════════════════════════
def _joins(
    paper_frame: pl.DataFrame,
    replay_frame: pl.DataFrame,
    feed: Sequence[CanonicalEvent],
    journal_path: Path,
) -> List[Any]:
    con = duckdb_engine.connect()
    duckdb_engine.register(con, "paper", paper_frame.select(["decision_id"]))
    duckdb_engine.register(
        con,
        "replay",
        replay_frame.select(
            ["decision_id", "timestamp_ms", "ofi_age_ms", "best_bid", "best_ask", "final_decision"]
        ),
    )
    duckdb_engine.register(con, "events", duckdb_engine.events_frame(feed))
    evidence = [
        duckdb_engine.exact_join(
            con, left="paper", right="replay", name="paper_vs_replay_exact"
        ),
        duckdb_engine.asof_book_join(con, replay="replay", events="events"),
        duckdb_engine.journal_asof_join(con, Path(journal_path), replay="replay"),
        duckdb_engine.phase4_temporal_overlap(con, PHASE4_LEDGER, replay="replay"),
    ]
    con.close()
    return evidence


# ══════════════════════════════════════════════════════════════════════════════
#  Checklist
# ══════════════════════════════════════════════════════════════════════════════
def _checklist(
    *,
    report,
    paper_result,
    probes: Sequence[Mapping[str, Any]],
    taxonomy_ok: bool,
    reachable: Mapping[str, str],
    joins: Sequence[Any],
    clock_report,
    reconnect_report,
    reconnect_probe: Mapping[str, Any],
    historical,
    metrics: Phase5Metrics,
    grafana: Mapping[str, Any],
) -> List[Tuple[str, str, str]]:
    levels_ok = (
        report.all_exact
        and len(report.levels) == 7
        and all(level.compared > 0 and level.match_ratio == 1.0 for level in report.levels)
        and not report.missing_in_paper
        and not report.missing_in_replay
    )
    round_trip = paper_result.journal_round_trip
    journal_ok = (
        round_trip.get("exact") is True
        and int(round_trip.get("decisions", -1)) == paper_result.n_decisions
        and int(round_trip.get("missing_rows", -1)) == 0
        and int(round_trip.get("extra_rows", -1)) == 0
        and int(round_trip.get("comparisons", 0)) > 0
    )
    probes_ok = len(probes) == 8 and all(bool(probe["passed"]) for probe in probes)
    first_probes = {probe["probe"]: probe for probe in probes}
    causal_ok = (
        first_probes["causal_chain_state_then_score"]["root_stage"] == "state"
        and "score" in first_probes["causal_chain_state_then_score"]["stages"].split(",")
    )
    historical_ok = (
        historical.rows > 0
        and historical.first_row is not None
        and bool(historical.verdict)
        and historical.malformed_rows == 0
        # Every row is either classified or explicitly counted as corrupt: a
        # corrupt journal line can never disappear inside "unclassified".
        and sum(historical.reasons.values()) + historical.corrupt_rows == historical.rows
        and (historical.corrupt_rows == 0 or bool(historical.corrupt_examples))
        and historical.overlap.get("available") is True
        and historical.overlap.get("overlaps") is False
    )
    measured = [
        venue for venue in clock_report.venues if venue.status == "MEASURED"
    ]
    unmeasured = [
        venue for venue in clock_report.venues if venue.status != "MEASURED"
    ]
    clock_ok = (
        len(clock_report.venues) >= 3
        and len(measured) >= 2
        and all(
            venue.samples >= 200 and venue.mad_ms is not None and venue.mad_ms <= 750
            for venue in measured
        )
        and all(bool(venue.detail.get("reason")) for venue in unmeasured)
        and len(clock_report.freshness) == len(clock_report.venues)
        and sum(item.age_checks for item in clock_report.freshness) > 0
        and clock_report.ntp.status
        in {
            "MEASURED",
            "UNMEASURED_OFFLINE",
            "UNMEASURED_ERROR",
            "UNMEASURED_SAMPLE",
            "UNAVAILABLE",
        }
    )
    reconnect_ok = (
        bool(reconnect_probe.get("passed"))
        and reconnect_report.gap_enforced in (True, False)
        and reconnect_report.book_events > 0
    )
    exact = next((join for join in joins if join.name == "paper_vs_replay_exact"), None)
    asof = next((join for join in joins if join.name == "asof_book"), None)
    journal_join = next((join for join in joins if join.name == "journal_asof"), None)
    joins_ok = (
        exact is not None
        and exact.matched == exact.left_rows == exact.right_rows
        and exact.unmatched_left == 0
        and exact.unmatched_right == 0
        and asof is not None
        and asof.matched > 0
        and journal_join is not None
        and journal_join.matched > 0
        and journal_join.detail.get("exact_time") == journal_join.matched
    )
    snapshot = metrics.snapshot()
    families_ok = all(name in snapshot for name in (
        "freshness_lag_ms",
        "event_rate_per_sec",
        "ws_reconnect_total",
        "sequence_gap_total",
        "parity_match_ratio",
        "first_divergence_count",
        "clock_offset_ms",
    )) and all(
        f"# TYPE {name} " in snapshot or f"# TYPE {name}_total " in snapshot
        for name in (
            "freshness_lag_ms",
            "event_rate_per_sec",
            "ws_reconnect_total",
            "sequence_gap_total",
            "parity_match_ratio",
            "first_divergence_count",
        )
    )
    grafana_ok = (
        len(grafana.get("panels", ())) == 7
        and any(
            item.get("name") == "DS_PROMETHEUS"
            for item in grafana.get("templating", {}).get("list", ())
        )
    )
    return [
        ("1", "All seven parity levels exact (hash-equal, 0 mismatches, 0 missing)",
         "PASS" if levels_ok else "FAIL"),
        ("2", "PAPER journal round-trip is lossless (0 value mismatches, 0 missing/extra rows)",
         "PASS" if journal_ok else "FAIL"),
        ("3", f"17 DIFF classes declared and reachable ({len(reachable)}/17); unknown field raises",
         "PASS" if taxonomy_ok else "FAIL"),
        ("4", "Every injected level divergence is attributed to that level's class (7/7 probes)",
         "PASS" if probes_ok else "FAIL"),
        ("5", "Causal ordering roots at the lowest level, not downstream blame",
         "PASS" if causal_ok else "FAIL"),
        ("6", "Historical PAPER journal diagnosed: first divergence + counterfactual, corrupt rows accounted, no fabricated overlap",
         "PASS" if historical_ok else "FAIL"),
        ("7", "Clock drift: NTP status + per-feed offset/freshness impact; every unmeasured feed justified",
         "PASS" if clock_ok else "FAIL"),
        ("8", "WS reconnect / sequence-gap / L2-warmup detector verified by a synthetic probe",
         "PASS" if reconnect_ok else "FAIL"),
        ("9", "DuckDB joins executed; Prometheus snapshot has all six families + clock; Grafana valid",
         "PASS" if joins_ok and families_ok and grafana_ok else "FAIL"),
    ]


# ══════════════════════════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════════════════════════
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=str(ROOT / "data/reports"))
    parser.add_argument(
        "--summary-path", default=str(ROOT / "docs/PHASE5_COMPLETE_SUMMARY_REPORT.md")
    )
    parser.add_argument("--window-ms", type=int, default=WINDOW_MS)
    parser.add_argument("--ntp-timeout-s", type=float, default=0.75)
    parser.add_argument(
        "--no-ntp-network",
        action="store_true",
        help="skip the bounded NTP query and record UNMEASURED_OFFLINE",
    )
    args = parser.parse_args()

    started = time.time()
    events, stats, files = load_events()
    chain_stamps = [e.receive_timestamp for e in events if e.event_type == "OPTION_CHAIN"]
    if not chain_stamps:
        raise RuntimeError("no Deribit option-chain events in the capture")
    window_start = min(chain_stamps)
    window_end = min(window_start + args.window_ms, stats["market_end_ms"])

    feed, decision_start, decision_end, input_stats = _parity_feed(
        events, window_start, window_end, phase4_config().decision_interval_ms
    )
    config = _config(decision_start, decision_end)
    print(
        f"parity feed: {input_stats['feed_events']} events; "
        f"decisions {input_stats['expected_decisions']} "
        f"({decision_start}..{decision_end}, step {config.decision_interval_ms} ms)",
        flush=True,
    )

    replay_result = ReplayEngine(config).run(feed, replay_source=REPLAY_SOURCE)
    print(
        f"replay: {replay_result.ledger.height} decisions, ledger {replay_result.ledger_hash[:16]}",
        flush=True,
    )
    paper_session = PaperSession(config, source=PAPER_SOURCE, journal=_fresh_journal())
    paper_result = paper_session.run(feed)
    print(
        f"paper: {paper_result.n_decisions} decisions, journal rows "
        f"{paper_result.journal_round_trip.get('journal_rows')}, "
        f"round-trip exact={paper_result.journal_round_trip.get('exact')}",
        flush=True,
    )

    replay_frame = build_replay_parity_frame(
        replay_result.ledger, feed, config=config
    )
    paper_frame = build_paper_parity_frame(paper_result.decisions, config=config)
    report = compare_frames(paper_frame, replay_frame)
    print(
        f"parity: all_exact={report.all_exact} "
        f"missing={len(report.missing_in_paper)}/{len(report.missing_in_replay)} "
        f"classes={report.by_class()}",
        flush=True,
    )

    probes = _divergence_probes(paper_frame, replay_frame)
    print(
        "probes: "
        + ", ".join(f"{probe['probe']}={probe['passed']}" for probe in probes),
        flush=True,
    )

    decision_ids = paper_frame["decision_id"].to_list()
    reconnect_report = analyse_reconnects(
        feed,
        decision_ids=decision_ids,
        symbol=config.symbol,
        warmup_ms=config.warmup_lookback_ms,
        silence_ms=config.max_feature_age_ms,
    )
    reconnect_probe = _reconnect_probe()
    print(
        f"reconnects: books={reconnect_report.book_events} "
        f"totals={reconnect_report.totals} probe={reconnect_probe['passed']}",
        flush=True,
    )

    ntp_report = measure_ntp(
        timeout_s=args.ntp_timeout_s, allow_network=not args.no_ntp_network
    )
    clock_report = analyse_clock_drift(
        feed,
        decision_ids=decision_ids,
        max_age_ms=config.max_feature_age_ms,
        ntp=ntp_report,
        system=read_system_time_source(),
    )
    print(
        f"clock: ntp={clock_report.ntp.status} "
        f"measured={len(clock_report.measured_venues)}/{len(clock_report.venues)} "
        f"unmeasured={[(v.venue, v.event_type, v.samples) for v in clock_report.venues if not v.measured]} "
        f"flips={sum(item.flips for item in clock_report.freshness)}",
        flush=True,
    )

    historical = diagnose_journal(HISTORICAL_JOURNAL, replay_ledger=replay_frame)
    print(
        f"historical journal: rows={historical.rows} "
        f"malformed={historical.malformed_rows} corrupt={historical.corrupt_rows} "
        f"overlap={historical.overlap.get('overlaps')}",
        flush=True,
    )

    joins = _joins(paper_frame, replay_frame, feed, paper_result.journal_path)
    for join in joins:
        print(
            f"join {join.name}: matched={join.matched} "
            f"left={join.left_rows} right={join.right_rows}",
            flush=True,
        )

    metrics = Phase5Metrics()
    _populate_metrics(
        metrics,
        report=report,
        ledger=replay_result.ledger,
        feed=feed,
        reconnect_report=reconnect_report,
        reconnect_probe=reconnect_probe,
        clock_report=clock_report,
    )
    grafana = metrics.grafana_dashboard()
    taxonomy_ok, reachable = _taxonomy_reachable()
    checks = _checklist(
        report=report,
        paper_result=paper_result,
        probes=probes,
        taxonomy_ok=taxonomy_ok,
        reachable=reachable,
        joins=joins,
        clock_report=clock_report,
        reconnect_report=reconnect_report,
        reconnect_probe=reconnect_probe,
        historical=historical,
        metrics=metrics,
        grafana=grafana,
    )
    passed = sum(1 for _, _, status in checks if status == "PASS")

    boundaries: List[Boundary] = []
    for kind, stamp, detail in clock_report.boundaries:
        boundaries.append(Boundary(kind=kind, timestamp_ms=int(stamp), detail=dict(detail)))
    for boundary in reconnect_report.boundaries:
        boundaries.append(
            Boundary(
                kind=boundary.kind,
                timestamp_ms=int(boundary.timestamp_ms),
                detail=dict(boundary.detail),
            )
        )
    for stamp in replay_result.session_resets:
        boundaries.append(
            Boundary(kind="SESSION_RESET", timestamp_ms=int(stamp), detail={})
        )
    investigator = ParityInvestigator(
        report, boundaries=boundaries, total_decisions=len(decision_ids)
    )

    cfg_hash = config_hash(config, model_version=MODEL_VERSION)
    dataset_checksum = hashlib.sha256(
        "".join(f"{p.name}:{_sha256_file(p)}" for p in sorted(files)).encode("utf-8")
    ).hexdigest()
    context: Dict[str, Any] = {
        "runtime": _runtime(),
        "primary_algorithm": PRIMARY_ALGORITHM,
        "legacy_algorithm": LEGACY_ALGORITHM,
        "config_hash": cfg_hash,
        "dataset_checksum": dataset_checksum,
        "model_version": MODEL_VERSION,
        "replay_ledger_hash": replay_result.ledger_hash,
        "replay_features_hash": replay_result.features_hash,
        "paper_frame_sha256": hash_frame(
            paper_frame, columns=PARITY_COLUMNS, algorithm=LEGACY_ALGORITHM
        ),
        "replay_frame_sha256": hash_frame(
            replay_frame, columns=PARITY_COLUMNS, algorithm=LEGACY_ALGORITHM
        ),
        "input": input_stats,
        "replay_summary": {
            key: value
            for key, value in replay_result.summary.items()
            if isinstance(value, (int, float))
        },
        "guardrails": (
            "No live bot, order, LIVE enablement or production threshold change.",
            "No bulk download; the bounded P2-15 capture is read locally.",
            "Phase 2 (P2-08..P2-17) and Phase 3/4 artefacts are unchanged.",
            "Code and docs on E:; journal and temp files on D:.",
        ),
    }

    paths = generate_phase5_reports(
        out_dir=Path(args.out_dir),
        summary_path=Path(args.summary_path),
        report=report,
        paper_frame=paper_frame,
        replay_frame=replay_frame,
        paper_result=paper_result,
        investigator=investigator,
        clock_report=clock_report,
        reconnect_report=reconnect_report,
        reconnect_probe=reconnect_probe,
        historical=historical,
        joins=joins,
        metrics=metrics,
        checks=checks,
        probes=probes,
        context=context,
    )

    elapsed = time.time() - started
    print(f"checklist: {passed}/{len(checks)}")
    for number, description, status in checks:
        print(f"  [{status}] {number:>2}. {description}")
    print(f"config_hash: {cfg_hash}")
    print(f"dataset_checksum: {dataset_checksum}")
    for name in REQUIRED_REPORTS + SUPPORTING_REPORTS:
        print(f"wrote: {paths[name]}")
    print(f"wrote: {paths['docs/PHASE5_COMPLETE_SUMMARY_REPORT.md']}")
    print(f"Phase 5 runner: {'PASS' if passed == len(checks) else 'FAIL'} in {elapsed:.1f}s")
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
