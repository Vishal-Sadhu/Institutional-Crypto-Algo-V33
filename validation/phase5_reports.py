"""Phase 5 deliverables: seven required reports plus their supporting evidence.

Everything here is rendered from measured objects -- parity levels, divergence
probes, DuckDB joins, clock/reconnect reports, the historical journal diagnosis
and the Prometheus snapshot.  Nothing is recomputed with different semantics and
nothing is copied from a previous phase's prose.
"""
from __future__ import annotations

import html
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence

import polars as pl

from parity.duckdb_engine import JoinEvidence, evidence_frame
from parity.instrumentation import (
    METRIC_NAMES,
    Phase5Metrics,
    lifecycle_records,
    write_grafana_dashboard,
    write_lifecycle_jsonl,
    write_lifecycle_parquet,
)
from parity.levels import ParityReport, report_rows
from parity.taxonomy import ALL_DIFF_CLASSES

REQUIRED_REPORTS = (
    "parity_summary.csv",
    "phase5_first_divergence_report.md",
    "phase5_parity_audit.html",
    "phase5_prometheus_metrics.prom",
    "grafana_phase5_parity_dashboard.json",
    "phase5_live_paper_vs_replay_parity_20261107.txt",
)

SUPPORTING_REPORTS = (
    "phase5_duckdb_joins.csv",
    "phase5_divergence_probes.csv",
    "phase5_lifecycle.jsonl",
    "phase5_lifecycle.parquet",
    "phase5_paper_journal.csv",
)

CHECKLIST_SIZE = 9


def _require_checks(checks: Sequence[tuple]) -> None:
    if len(checks) != CHECKLIST_SIZE:
        raise ValueError(
            f"expected {CHECKLIST_SIZE} Phase 5 checklist entries, got {len(checks)}"
        )
    for entry in checks:
        if len(entry) != 3:
            raise TypeError(f"checklist entry must be (number, description, status): {entry!r}")
        if entry[2] not in ("PASS", "FAIL"):
            raise ValueError(f"checklist status must be PASS/FAIL: {entry!r}")


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    head = "".join(f"<th>{html.escape(str(cell))}</th>" for cell in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(cell))}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f"<table><tr>{head}</tr>{body}</table>"


def _md_table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> List[str]:
    lines = [
        "| " + " | ".join(str(cell) for cell in headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return lines


def _level_rows(report: ParityReport) -> List[List[Any]]:
    out: List[List[Any]] = []
    for level in report.levels:
        out.append(
            [
                level.level,
                level.name,
                level.compared,
                level.matched,
                f"{level.match_ratio:.6f}",
                level.hash_equal,
                level.paper_hash[:16],
                level.replay_hash[:16],
                len(level.mismatches),
            ]
        )
    return out


LEVEL_HEADERS = (
    "level",
    "name",
    "compared",
    "matched",
    "match_ratio",
    "hash_equal",
    "paper_blake3",
    "replay_blake3",
    "mismatches",
)


def _first_divergence_summary(investigator: Any) -> Dict[str, Any]:
    first = investigator.first_divergence()
    if first is None:
        return {
            "found": False,
            "text": "no divergence: every compared decision is identical at all seven levels",
        }
    chain = investigator.chain(first.decision_id)
    return {
        "found": True,
        "decision_id": first.decision_id,
        "level": first.level,
        "stage": first.stage,
        "field": first.field,
        "diff_class": first.diff_class,
        "explanation": chain.explanation if chain else "",
    }


def _probe_rows(probes: Sequence[Mapping[str, Any]]) -> List[List[Any]]:
    return [
        [
            probe["probe"],
            probe["level"],
            probe["field"],
            probe["first_level"],
            probe["root_stage"],
            probe["root_field"],
            probe["root_class"],
            probe["downstream"],
            probe["passed"],
        ]
        for probe in probes
    ]


PROBE_HEADERS = (
    "probe",
    "level",
    "field",
    "first_level",
    "root_stage",
    "root_field",
    "root_class",
    "downstream",
    "passed",
)


def _join_rows(joins: Sequence[JoinEvidence]) -> List[List[Any]]:
    return [
        [
            join.name,
            join.left_rows,
            join.right_rows,
            join.matched,
            join.unmatched_left,
            join.unmatched_right,
            json.dumps(join.detail, sort_keys=True),
        ]
        for join in joins
    ]


JOIN_HEADERS = (
    "join",
    "left_rows",
    "right_rows",
    "matched",
    "unmatched_left",
    "unmatched_right",
    "detail",
)


def _clock_rows(clock_report: Any) -> List[List[Any]]:
    return [
        [
            drift.venue,
            drift.event_type,
            drift.status,
            drift.offset_ms,
            drift.mad_ms,
            drift.margin_ms,
            drift.shift_ms,
            drift.samples,
        ]
        for drift in clock_report.venues
    ]


CLOCK_HEADERS = (
    "venue",
    "event_type",
    "status",
    "offset_ms",
    "mad_ms",
    "margin_ms",
    "shift_ms",
    "samples",
)


def _freshness_rows(clock_report: Any) -> List[List[Any]]:
    return [
        [
            item.venue,
            item.event_type,
            item.age_checks,
            item.flips,
            item.gate_before_fail,
            item.gate_after_fail,
            item.deferred_events,
            item.deferred_pairs,
            item.deferred_decisions,
        ]
        for item in clock_report.freshness
    ]


FRESHNESS_HEADERS = (
    "venue",
    "event_type",
    "age_checks",
    "flips",
    "gate_before_fail",
    "gate_after_fail",
    "deferred_events",
    "deferred_pairs",
    "deferred_decisions",
)


def _reconnect_rows(report: Any) -> List[List[Any]]:
    return [
        [
            boundary.instrument,
            boundary.timestamp_ms,
            boundary.kind,
            json.dumps(boundary.detail, sort_keys=True),
        ]
        for boundary in report.boundaries
    ]


RECONNECT_HEADERS = ("instrument", "timestamp_ms", "kind", "detail")


def _audit_html(
    *,
    report: ParityReport,
    probes: Sequence[Mapping[str, Any]],
    joins: Sequence[JoinEvidence],
    clock_report: Any,
    reconnect_report: Any,
    historical: Any,
    metrics: Phase5Metrics,
    checks: Sequence[tuple],
    context: Mapping[str, Any],
) -> str:
    level_table = _table(LEVEL_HEADERS, _level_rows(report))
    probe_table = _table(PROBE_HEADERS, _probe_rows(probes))
    join_table = _table(JOIN_HEADERS, _join_rows(joins))
    clock_table = _table(CLOCK_HEADERS, _clock_rows(clock_report))
    freshness_table = _table(FRESHNESS_HEADERS, _freshness_rows(clock_report))
    reconnect_table = _table(RECONNECT_HEADERS, _reconnect_rows(reconnect_report))
    check_table = _table(
        ("#", "requirement", "status"),
        [[number, description, status] for number, description, status in checks],
    )
    class_rows = "".join(
        f"<li><code>{html.escape(name)}</code></li>" for name in ALL_DIFF_CLASSES
    )
    first = _first_divergence_summary_value(context)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Phase 5 parity audit</title>
<style>
body {{ font-family: -apple-system, Segoe UI, Arial, sans-serif; margin: 24px; color: #1b1b1b; }}
h1 {{ font-size: 20px; }}
h2 {{ font-size: 15px; margin-top: 24px; }}
table {{ border-collapse: collapse; margin-top: 8px; margin-bottom: 8px; }}
th, td {{ border: 1px solid #c9c9c9; padding: 4px 10px; font-size: 12px; vertical-align: top; }}
th {{ background: #f0f0f0; text-align: left; }}
code {{ background: #f5f5f5; padding: 1px 4px; }}
td.ok {{ color: #146c2e; font-weight: 600; }}
td.bad {{ color: #a4262c; font-weight: 600; }}
</style>
</head>
<body>
<h1>Phase 5 — Live PAPER vs Replay parity audit</h1>
<p>Runtime: <code>{html.escape(str(context.get('runtime', '')))}</code></p>
<p>Config hash: <code>{html.escape(str(context.get('config_hash', '')))}</code></p>
<p>Dataset checksum: <code>{html.escape(str(context.get('dataset_checksum', '')))}</code></p>
<p>Decisions compared: <b>{report.levels[0].compared if report.levels else 0}</b>;
all exact: <b>{report.all_exact}</b>; missing in PAPER/REPLAY:
<b>{len(report.missing_in_paper)}</b>/<b>{len(report.missing_in_replay)}</b></p>
<p>Controlled first divergence: <b>{html.escape(first)}</b></p>

<h2>Seven parity levels</h2>
{level_table}

<h2>17 DIFF classes (16 roadmap + three-pillar global perp)</h2>
<ul>{class_rows}</ul>

<h2>Injected divergence probes (investigator attribution)</h2>
{probe_table}

<h2>DuckDB parity joins</h2>
{join_table}

<h2>Clock drift by feed</h2>
{clock_table}
<h2>Freshness / PIT impact of clock drift</h2>
{freshness_table}
<p>NTP: <code>{html.escape(json.dumps(clock_report.ntp.as_dict(), sort_keys=True))}</code></p>
<p>System time source: <code>{html.escape(json.dumps(dict(clock_report.system), sort_keys=True))}</code></p>

<h2>WebSocket reconnect / sequence gaps / L2 warmup</h2>
<p>Books: {reconnect_report.book_events}; gap enforcement:
{reconnect_report.gap_enforced}; totals:
<code>{html.escape(json.dumps(reconnect_report.totals, sort_keys=True))}</code>;
quarantined decisions: {len(reconnect_report.quarantined_decisions)}</p>
{reconnect_table}

<h2>Historical PAPER journal diagnosis</h2>
<p>Journal: <code>{html.escape(str(historical.journal_path))}</code>;
rows: {historical.rows:,}; verdict:</p>
<p>{html.escape(historical.verdict)}</p>

<h2>Prometheus metric families in the snapshot</h2>
<p><code>{html.escape(', '.join(METRIC_NAMES))}</code> plus
<code>clock_offset_ms</code>; sample lines: {len(metrics.snapshot().splitlines())}</p>

<h2>Phase 5 checklist</h2>
{check_table}

<p>This audit is evidence only. No order was placed, no threshold changed and no
live bot was started.</p>
</body>
</html>
"""


def _first_divergence_summary_value(context: Mapping[str, Any]) -> str:
    first = context.get("first_divergence") or {}
    if not first.get("found"):
        return str(first.get("text", "no divergence"))
    return (
        f"{first['decision_id']} -> {first['stage']}.{first['field']} "
        f"({first['diff_class']})"
    )


def _first_divergence_markdown(
    *,
    report: ParityReport,
    probes: Sequence[Mapping[str, Any]],
    clock_report: Any,
    reconnect_report: Any,
    historical: Any,
    context: Mapping[str, Any],
) -> str:
    first = context.get("first_divergence") or {}
    lines: List[str] = ["# Phase 5 — First-Divergence Report", ""]
    lines.append("## Controlled PAPER vs Replay parity")
    lines.append("")
    lines.append(
        f"- Decisions compared: **{report.levels[0].compared if report.levels else 0}**"
    )
    lines.append(f"- All seven levels exact: **{report.all_exact}**")
    lines.append(
        f"- Missing in PAPER: {len(report.missing_in_paper)}; "
        f"missing in REPLAY: {len(report.missing_in_replay)}"
    )
    lines.append(
        f"- Tolerances: L1-L3/L5-L7 {report.tolerance:g}, L4 {report.model_tolerance:g}"
    )
    lines.append(
        f"- Config hash: `{context.get('config_hash', '')}`; "
        f"dataset checksum: `{context.get('dataset_checksum', '')}`"
    )
    if first.get("found"):
        lines.append(
            f"- First divergence: `{first['decision_id']}` at **{first['stage']}** "
            f"on `{first['field']}` ({first['diff_class']}). {first.get('explanation', '')}"
        )
    else:
        lines.append(
            "- First divergence: **none** — the controlled run has zero mismatches at "
            "all seven levels; there is no downstream decision difference to explain."
        )
    lines.append("")
    lines.extend(_md_table(LEVEL_HEADERS, _level_rows(report)))
    lines.append("")
    lines.append("## DIFF taxonomy coverage")
    lines.append("")
    lines.append(
        f"{len(ALL_DIFF_CLASSES)} classes are declared and reachable from the field "
        "map, the live reason head parser, the Level-1 diagnostics and the global "
        "configuration/model-version classifier. An undeclared field raises "
        "`UnclassifiedDivergence` instead of defaulting."
    )
    lines.append("")
    lines.append(", ".join(f"`{name}`" for name in ALL_DIFF_CLASSES))
    lines.append("")
    lines.append("## Investigator proof: injected divergence at every level")
    lines.append("")
    lines.append(
        "Each probe perturbs exactly one decision in the PAPER frame and re-runs the "
        "comparison. The raised root cause must be the injected level, not a later "
        "stage; the final probe perturbs state and score together to prove the chain "
        "orders state before score."
    )
    lines.append("")
    lines.extend(_md_table(PROBE_HEADERS, _probe_rows(probes)))
    lines.append("")
    lines.append("## Clock drift and its exact parity impact")
    lines.append("")
    lines.extend(_md_table(CLOCK_HEADERS, _clock_rows(clock_report)))
    lines.append("")
    lines.extend(_md_table(FRESHNESS_HEADERS, _freshness_rows(clock_report)))
    lines.append("")
    lines.append(
        f"- NTP: `{json.dumps(clock_report.ntp.as_dict(), sort_keys=True)}`"
    )
    lines.append(
        f"- System time source: `{json.dumps(dict(clock_report.system), sort_keys=True)}`"
    )
    lines.append("")
    lines.append("## WebSocket reconnect, sequence gaps and L2 warmup")
    lines.append("")
    lines.append(
        f"- Books observed: {reconnect_report.book_events}; gap enforcement: "
        f"{reconnect_report.gap_enforced}; totals: "
        f"`{json.dumps(reconnect_report.totals, sort_keys=True)}`; quarantined "
        f"decisions: {len(reconnect_report.quarantined_decisions)}"
    )
    lines.append("")
    lines.extend(_md_table(RECONNECT_HEADERS, _reconnect_rows(reconnect_report)))
    lines.append("")
    lines.append("## Historical PAPER journal")
    lines.append("")
    lines.append(historical.to_markdown())
    return "\n".join(lines) + "\n"


def _validation_text(
    *,
    report: ParityReport,
    probes: Sequence[Mapping[str, Any]],
    joins: Sequence[JoinEvidence],
    clock_report: Any,
    reconnect_report: Any,
    reconnect_probe: Mapping[str, Any],
    historical: Any,
    metrics: Phase5Metrics,
    checks: Sequence[tuple],
    context: Mapping[str, Any],
) -> str:
    lines: List[str] = []
    lines.append("PHASE 5 — LIVE PAPER VS REPLAY PARITY (2026-11-07)")
    lines.append("")
    lines.append(f"runtime: {context.get('runtime', '')}")
    lines.append(f"config_hash: {context.get('config_hash', '')}")
    lines.append(f"dataset_checksum: {context.get('dataset_checksum', '')}")
    lines.append("")
    lines.append("INPUT")
    for key, value in dict(context.get("input", {})).items():
        lines.append(f"  {key}: {value}")
    lines.append("")
    lines.append("HASHES")
    lines.append(f"  primary_algorithm: {context.get('primary_algorithm', '')}")
    for level in report.levels:
        lines.append(
            f"  L{level.level} {level.name}: blake3 paper={level.paper_hash} "
            f"replay={level.replay_hash} equal={level.hash_equal}"
        )
    lines.append(f"  replay_ledger_hash: {context.get('replay_ledger_hash', '')}")
    lines.append(f"  replay_features_hash: {context.get('replay_features_hash', '')}")
    lines.append(f"  paper_frame_sha256: {context.get('paper_frame_sha256', '')}")
    lines.append(f"  replay_frame_sha256: {context.get('replay_frame_sha256', '')}")
    lines.append("")
    lines.append("PARITY LEVELS")
    for level in report.levels:
        lines.append(
            f"  L{level.level} {level.name}: compared={level.compared} "
            f"matched={level.matched} ratio={level.match_ratio:.6f} "
            f"mismatches={len(level.mismatches)}"
        )
    lines.append(
        f"  all_exact: {report.all_exact}; missing_in_paper={len(report.missing_in_paper)} "
        f"missing_in_replay={len(report.missing_in_replay)}; "
        f"global_class={report.global_class}"
    )
    by_class = report.by_class()
    lines.append(
        "  mismatch_classes: "
        + (", ".join(f"{name}={count}" for name, count in by_class.items()) or "none")
    )
    lines.append("")
    lines.append("JOURNAL ROUND TRIP")
    round_trip = dict(context.get("journal_round_trip", {}))
    for key in ("decisions", "journal_rows", "missing_rows", "extra_rows", "comparisons", "exact"):
        lines.append(f"  {key}: {round_trip.get(key)}")
    lines.append("")
    lines.append("DUCKDB JOINS")
    for join in joins:
        lines.append(
            f"  {join.name}: left={join.left_rows} right={join.right_rows} "
            f"matched={join.matched} unmatched_left={join.unmatched_left} "
            f"unmatched_right={join.unmatched_right} detail="
            f"{json.dumps(join.detail, sort_keys=True)}"
        )
    lines.append("")
    lines.append("DIVERGENCE PROBES")
    for probe in probes:
        lines.append(
            f"  {probe['probe']}: level={probe['level']} field={probe['field']} "
            f"first_level={probe['first_level']} root={probe['root_stage']}."
            f"{probe['root_field']} class={probe['root_class']} "
            f"downstream={probe['downstream'] or 'none'} passed={probe['passed']}"
        )
    lines.append("")
    lines.append("CLOCK DRIFT / NTP")
    lines.append(f"  ntp: {json.dumps(clock_report.ntp.as_dict(), sort_keys=True)}")
    lines.append(
        f"  system: {json.dumps(dict(clock_report.system), sort_keys=True)}"
    )
    for drift in clock_report.venues:
        lines.append(
            f"  {drift.venue}:{drift.event_type} status={drift.status} "
            f"offset_ms={drift.offset_ms} mad_ms={drift.mad_ms} "
            f"margin_ms={drift.margin_ms} shift_ms={drift.shift_ms} "
            f"samples={drift.samples}"
            + (
                " detail=" + json.dumps(dict(drift.detail), sort_keys=True)
                if drift.detail
                else ""
            )
        )
    for item in clock_report.freshness:
        lines.append(
            f"  freshness {item.venue}:{item.event_type} age_checks={item.age_checks} "
            f"flips={item.flips} before_fail={item.gate_before_fail} "
            f"after_fail={item.gate_after_fail} deferred_events={item.deferred_events} "
            f"deferred_pairs={item.deferred_pairs} "
            f"deferred_decisions={item.deferred_decisions}"
        )
    lines.append("")
    lines.append("WEBSOCKET RECONNECTS")
    lines.append(
        f"  books={reconnect_report.book_events} gap_enforced={reconnect_report.gap_enforced} "
        f"totals={json.dumps(reconnect_report.totals, sort_keys=True)} "
        f"quarantined={len(reconnect_report.quarantined_decisions)}"
    )
    for boundary in reconnect_report.boundaries:
        lines.append(
            f"  boundary {boundary.kind} {boundary.instrument} {boundary.timestamp_ms} "
            f"{json.dumps(boundary.detail, sort_keys=True)}"
        )
    lines.append(
        "  synthetic_probe: "
        + json.dumps(dict(reconnect_probe), sort_keys=True)
    )
    lines.append("")
    lines.append("HISTORICAL PAPER JOURNAL")
    lines.append(f"  rows: {historical.rows}")
    lines.append(f"  span: {historical.first_timestamp} .. {historical.last_timestamp}")
    lines.append(f"  decisions: {json.dumps(historical.decisions, sort_keys=True)}")
    lines.append(f"  reason_classes: {json.dumps(historical.reason_classes, sort_keys=True)}")
    lines.append(f"  malformed_rows: {historical.malformed_rows}")
    lines.append(f"  corrupt_rows: {historical.corrupt_rows}")
    if historical.corrupt_examples:
        lines.append(
            f"  corrupt_examples: {json.dumps(historical.corrupt_examples)}"
        )
    if historical.malformed_examples:
        lines.append(
            f"  malformed_examples: {json.dumps(historical.malformed_examples)}"
        )
    lines.append(
        "  first_divergence: "
        + json.dumps(historical.first_row, sort_keys=True)
    )
    lines.append(f"  overlap: {json.dumps(historical.overlap, sort_keys=True)}")
    lines.append(f"  verdict: {historical.verdict}")
    lines.append("")
    lines.append("PROMETHEUS")
    snapshot = metrics.snapshot()
    for name in METRIC_NAMES + ("clock_offset_ms",):
        lines.append(f"  {name}: {'present' if name in snapshot else 'MISSING'}")
    lines.append(f"  snapshot_lines: {len(snapshot.splitlines())}")
    lines.append("")
    lines.append("CHECKLIST")
    for number, description, status in checks:
        lines.append(f"  [{status}] {number:>2}. {description}")
    lines.append("")
    lines.append("GUARDRAILS")
    for item in context.get("guardrails", ()):  # type: ignore[union-attr]
        lines.append(f"  - {item}")
    lines.append("")
    return "\n".join(lines)


def _summary_report(
    *,
    report: ParityReport,
    probes: Sequence[Mapping[str, Any]],
    joins: Sequence[JoinEvidence],
    clock_report: Any,
    reconnect_report: Any,
    historical: Any,
    checks: Sequence[tuple],
    context: Mapping[str, Any],
    paths: Mapping[str, Path],
) -> str:
    passed = sum(1 for _, _, status in checks if status == "PASS")
    lines: List[str] = ["# Phase 5 — Live PAPER vs Replay Parity", ""]
    lines.append("## Scope")
    lines.append("")
    lines.append(
        "Two independently orchestrated pipelines consume the same canonical event "
        "stream: the Phase 4 batch `ReplayEngine` and the streaming `PaperSession` "
        "(arrival cursor plus the production `PaperJournal` CSV boundary). The "
        "decision kernel is shared on purpose — parity proves the orchestration and "
        "journal boundary are lossless, not that a duplicated model agrees with "
        "itself. The historical Phase 1 PAPER journal is diagnosed separately because "
        "it has no temporal overlap with the capture."
    )
    lines.append("")
    lines.append("## Controlled parity result")
    lines.append("")
    lines.append(
        f"- Decisions compared: {report.levels[0].compared if report.levels else 0}; "
        f"all exact: **{report.all_exact}**; missing PAPER/REPLAY: "
        f"{len(report.missing_in_paper)}/{len(report.missing_in_replay)}"
    )
    lines.append(
        f"- Journal round-trip: {json.dumps(dict(context.get('journal_round_trip', {})), sort_keys=True)}"
    )
    lines.append("")
    lines.extend(_md_table(LEVEL_HEADERS, _level_rows(report)))
    lines.append("")
    lines.append("## Instrumentation")
    lines.append("")
    lines.append(
        f"- Prometheus families: {', '.join(METRIC_NAMES)} + clock_offset_ms, exported "
        "from an isolated CollectorRegistry and shipped as a verified `.prom` snapshot "
        "with a 7-panel Grafana dashboard."
    )
    lines.append(
        f"- NTP: {clock_report.ntp.status}; per-feed drift measured on "
        f"{len(clock_report.measured_venues)}/{len(clock_report.venues)} feeds; "
        f"{sum(item.flips for item in clock_report.freshness)} freshness-gate flips and "
        f"{sum(item.deferred_pairs for item in clock_report.freshness)} deferred "
        "(decision, event) pairs attributable to `offset - margin`."
    )
    lines.append(
        f"- WebSocket: {reconnect_report.book_events} books, gap enforcement "
        f"{reconnect_report.gap_enforced}, totals "
        f"`{json.dumps(reconnect_report.totals, sort_keys=True)}`, "
        f"{len(reconnect_report.quarantined_decisions)} decisions quarantined after a "
        "boundary; a synthetic gap + snapshot probe proves the detector fires."
    )
    lines.append(
        f"- DuckDB: {len(joins)} joins (exact id, as-of book, journal temporal, Phase 4 "
        "temporal) persisted with their SQL."
    )
    lines.append("")
    lines.append("## Divergence taxonomy and investigator")
    lines.append("")
    lines.append(
        f"{len(ALL_DIFF_CLASSES)} classes (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE`) "
        "are declared and reachable; undeclared fields raise instead of defaulting. "
        "Causal ordering is proven by injected probes:"
    )
    lines.append("")
    lines.extend(_md_table(PROBE_HEADERS, _probe_rows(probes)))
    lines.append("")
    lines.append("## Historical PAPER journal")
    lines.append("")
    lines.append(historical.verdict)
    lines.append("")
    if historical.first_row:
        lines.append(
            f"First decision `{historical.first_row['timestamp']}` is already "
            f"`{historical.first_row['reason_head']}` "
            f"({historical.first_row['diff_class']})."
        )
    lines.append("")
    lines.append("## Checklist")
    lines.append("")
    lines.append(f"**{passed}/{CHECKLIST_SIZE} PASS**")
    lines.append("")
    lines.extend(
        _md_table(
            ("#", "requirement", "status"),
            [[number, description, status] for number, description, status in checks],
        )
    )
    lines.append("")
    lines.append("## Deliverables")
    lines.append("")
    for name, path in sorted(paths.items()):
        lines.append(f"- `{path}`")
    lines.append("")
    lines.append("## Guardrails")
    lines.append("")
    for item in context.get("guardrails", ()):  # type: ignore[union-attr]
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## Next")
    lines.append("")
    lines.append(
        "Phase 6 — Walk-Forward Backtesting & 30/90-Day Accumulation Validation, on "
        "explicit request. Phase 2 production acquisition and the remaining join gaps "
        "(J2/J9 `UNAVAILABLE_BY_VENUE`, J6/J8 `PARTIAL`) still need explicit approval."
    )
    lines.append("")
    return "\n".join(lines)


def generate_phase5_reports(
    *,
    out_dir: Path,
    summary_path: Path,
    report: ParityReport,
    paper_frame: pl.DataFrame,
    replay_frame: pl.DataFrame,
    paper_result: Any,
    investigator: Any,
    clock_report: Any,
    reconnect_report: Any,
    reconnect_probe: Mapping[str, Any],
    historical: Any,
    joins: Sequence[JoinEvidence],
    metrics: Phase5Metrics,
    checks: Sequence[tuple],
    probes: Sequence[Mapping[str, Any]],
    context: Mapping[str, Any],
) -> Dict[str, Path]:
    _require_checks(checks)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary_path = Path(summary_path)
    summary_path.parent.mkdir(parents=True, exist_ok=True)

    enriched_context = dict(context)
    enriched_context.setdefault(
        "first_divergence", _first_divergence_summary(investigator)
    )
    enriched_context.setdefault(
        "journal_round_trip", dict(paper_result.journal_round_trip)
    )

    paths: Dict[str, Path] = {name: out_dir / name for name in REQUIRED_REPORTS}
    for name in SUPPORTING_REPORTS:
        paths[name] = out_dir / name

    summary = pl.DataFrame(
        [
            {
                **row,
                "global_class": report.global_class,
                "tolerance": report.tolerance,
                "model_tolerance": report.model_tolerance,
            }
            for row in report_rows(report)
        ]
    )
    summary.write_csv(paths["parity_summary.csv"])

    evidence_frame(joins).write_csv(paths["phase5_duckdb_joins.csv"])
    pl.DataFrame([dict(probe) for probe in probes]).write_csv(
        paths["phase5_divergence_probes.csv"]
    )

    records = list(lifecycle_records(paper_frame)) + list(
        lifecycle_records(replay_frame)
    )
    write_lifecycle_jsonl(records, paths["phase5_lifecycle.jsonl"])
    write_lifecycle_parquet(records, paths["phase5_lifecycle.parquet"])

    journal_path = paper_result.journal_path
    if journal_path is None or not Path(journal_path).exists():
        raise FileNotFoundError("PAPER journal was not written; cannot archive it")
    shutil.copyfile(journal_path, paths["phase5_paper_journal.csv"])

    metrics.write_prom(paths["phase5_prometheus_metrics.prom"])
    write_grafana_dashboard(paths["grafana_phase5_parity_dashboard.json"])

    paths["phase5_first_divergence_report.md"].write_text(
        _first_divergence_markdown(
            report=report,
            probes=probes,
            clock_report=clock_report,
            reconnect_report=reconnect_report,
            historical=historical,
            context=enriched_context,
        ),
        encoding="utf-8",
    )
    paths["phase5_parity_audit.html"].write_text(
        _audit_html(
            report=report,
            probes=probes,
            joins=joins,
            clock_report=clock_report,
            reconnect_report=reconnect_report,
            historical=historical,
            metrics=metrics,
            checks=checks,
            context=enriched_context,
        ),
        encoding="utf-8",
    )
    paths["phase5_live_paper_vs_replay_parity_20261107.txt"].write_text(
        _validation_text(
            report=report,
            probes=probes,
            joins=joins,
            clock_report=clock_report,
            reconnect_report=reconnect_report,
            reconnect_probe=reconnect_probe,
            historical=historical,
            metrics=metrics,
            checks=checks,
            context=enriched_context,
        ),
        encoding="utf-8",
    )
    summary_path.write_text(
        _summary_report(
            report=report,
            probes=probes,
            joins=joins,
            clock_report=clock_report,
            reconnect_report=reconnect_report,
            historical=historical,
            checks=checks,
            context=enriched_context,
            paths=paths,
        ),
        encoding="utf-8",
    )
    paths["docs/PHASE5_COMPLETE_SUMMARY_REPORT.md"] = summary_path
    return paths


__all__ = [
    "CHECKLIST_SIZE",
    "REQUIRED_REPORTS",
    "SUPPORTING_REPORTS",
    "generate_phase5_reports",
]
