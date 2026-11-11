"""Phase 4 deliverables: eight deterministic reports from one replay result."""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Dict, List, Sequence

import polars as pl

from analysis.root_cause import build_root_cause_report
from replay.engine import ReplayResult
from replay.ledger import LEDGER_FRAME_COLUMNS

REQUIRED_REPORTS = (
    "decision_ledger.parquet",
    "no_trade_summary.csv",
    "gate_summary.csv",
    "trade_summary.csv",
    "execution_summary.csv",
    "phase4_no_trade_root_cause_report.md",
    "replay_audit.html",
    "phase4_replay_and_execution_validation_20261106.txt",
)


def _write_csv(frame: pl.DataFrame, path: Path) -> None:
    frame.write_csv(path)


def _no_trade_summary(ledger: pl.DataFrame) -> pl.DataFrame:
    no_trade = ledger.filter(pl.col("final_decision") == "NO_TRADE")
    if no_trade.height == 0:
        return pl.DataFrame(schema={"reason": pl.Utf8, "count": pl.UInt32, "share": pl.Float64})
    total = float(no_trade.height)
    return (
        no_trade.group_by("primary_reason")
        .len()
        .rename({"primary_reason": "reason", "len": "count"})
        .with_columns((pl.col("count") / total).alias("share"))
        .sort(["count", "reason"], descending=[True, False])
    )


def _gate_summary(ledger: pl.DataFrame) -> pl.DataFrame:
    rows: List[Dict[str, Any]] = []
    for gate in ("freshness_gate", "feature_validity_gate", "risk_gate", "execution_gate"):
        passed = int((ledger[gate] == "PASS").sum())
        failed = int((ledger[gate] == "FAIL").sum())
        rows.append({"gate": gate, "pass_count": passed, "fail_count": failed})
    return pl.DataFrame(
        rows,
        schema={"gate": pl.Utf8, "pass_count": pl.UInt32, "fail_count": pl.UInt32},
    )


def _trade_summary(ledger: pl.DataFrame) -> pl.DataFrame:
    trades = ledger.filter(pl.col("final_decision") == "TRADE")
    schema = {
        "fill_status": pl.Utf8,
        "decision_count": pl.UInt32,
        "mean_entry": pl.Float64,
        "mean_exit": pl.Float64,
        "mean_fee": pl.Float64,
        "mean_slippage": pl.Float64,
    }
    if trades.height == 0:
        return pl.DataFrame(schema=schema)
    return (
        trades.group_by("sim_fill_status")
        .agg(
            pl.len().alias("decision_count"),
            pl.col("sim_entry").mean().alias("mean_entry"),
            pl.col("sim_exit").mean().alias("mean_exit"),
            pl.col("sim_fee").mean().alias("mean_fee"),
            pl.col("sim_slippage").mean().alias("mean_slippage"),
        )
        .rename({"sim_fill_status": "fill_status"})
        .sort("fill_status")
    )


def _execution_summary(ledger: pl.DataFrame) -> pl.DataFrame:
    schema = {
        "fill_status": pl.Utf8,
        "count": pl.UInt32,
        "fee_total": pl.Float64,
        "slippage_total": pl.Float64,
        "latency_mean": pl.Float64,
    }
    if ledger.height == 0:
        return pl.DataFrame(schema=schema)
    return (
        ledger.group_by("sim_fill_status")
        .agg(
            pl.len().alias("count"),
            pl.col("sim_fee").sum().alias("fee_total"),
            pl.col("sim_slippage").sum().alias("slippage_total"),
            pl.col("sim_latency").mean().alias("latency_mean"),
        )
        .rename({"sim_fill_status": "fill_status"})
        .sort("fill_status")
    )


def _root_cause(ledger: pl.DataFrame) -> str:
    if ledger.height == 0:
        return (
            "# Phase 4 — NO_TRADE Root-Cause Analysis\n\n"
            "> **Advisory only.** No decisions were produced in this replay, so there is "
            "no reason distribution, no near-miss cluster and no lineage to report.\n"
        )
    return build_root_cause_report(ledger)


def _audit_html(result: ReplayResult, no_trade: pl.DataFrame, gates: pl.DataFrame) -> str:
    summary_rows = "".join(
        f"<tr><td>{html.escape(str(k))}</td><td>{html.escape(str(v))}</td></tr>"
        for k, v in result.summary.items()
    )
    reason_rows = "".join(
        f"<tr><td>{html.escape(str(row['reason']))}</td>"
        f"<td>{row['count']}</td><td>{row['share']:.3f}</td></tr>"
        for row in no_trade.iter_rows(named=True)
    ) or "<tr><td colspan='3'>no no-trade decisions</td></tr>"
    gate_rows = "".join(
        f"<tr><td>{html.escape(row['gate'])}</td>"
        f"<td>{row['pass_count']}</td><td>{row['fail_count']}</td></tr>"
        for row in gates.iter_rows(named=True)
    )
    clock = result.decision_clock or ()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Phase 4 replay audit</title>
<style>
body {{ font-family: -apple-system, Segoe UI, Arial, sans-serif; margin: 24px; color: #1b1b1b; }}
h1 {{ font-size: 20px; }}
h2 {{ font-size: 15px; margin-top: 24px; }}
table {{ border-collapse: collapse; margin-top: 8px; }}
th, td {{ border: 1px solid #c9c9c9; padding: 4px 10px; font-size: 13px; }}
th {{ background: #f0f0f0; text-align: left; }}
code {{ background: #f5f5f5; padding: 1px 4px; }}
</style>
</head>
<body>
<h1>Phase 4 — deterministic replay audit</h1>
<p>Ledger hash: <code>{html.escape(result.ledger_hash)}</code></p>
<p>Features hash: <code>{html.escape(result.features_hash)}</code></p>
<p>Decision clock: <code>{html.escape(str(clock[0] if clock else ''))}</code> to
<code>{html.escape(str(clock[-1] if clock else ''))}</code></p>
<p>Session resets: <code>{html.escape(str(list(result.session_resets)))}</code></p>

<h2>Run summary</h2>
<table><tr><th>metric</th><th>value</th></tr>{summary_rows}</table>

<h2>NO_TRADE reason distribution</h2>
<table><tr><th>reason</th><th>count</th><th>share</th></tr>{reason_rows}</table>

<h2>Gate results</h2>
<table><tr><th>gate</th><th>pass</th><th>fail</th></tr>{gate_rows}</table>

<h2>Decision ledger columns</h2>
<p>Every decision row carries the full 43-column contract plus <code>replay_source</code>
provenance. Simulated fills are recorded per decision; NO_TRADE rows are never simulated.</p>
</body>
</html>
"""


def _validation_text(
    result: ReplayResult,
    no_trade: pl.DataFrame,
    gates: pl.DataFrame,
    checks: Sequence[tuple],
) -> str:
    lines: List[str] = []
    lines.append("PHASE 4 — REPLAY AND EXECUTION VALIDATION (2026-11-06)")
    lines.append("")
    lines.append(f"ledger_hash: {result.ledger_hash}")
    lines.append(f"features_hash: {result.features_hash}")
    lines.append(f"decisions: {result.summary.get('n_decisions', 0)}")
    lines.append(f"trade: {result.summary.get('n_trade', 0)}")
    lines.append(f"no_trade: {result.summary.get('n_no_trade', 0)}")
    lines.append("")
    if len(checks) != 12:
        raise ValueError(f"expected 12 checklist entries, got {len(checks)}")
    lines.append("CHECKLIST")
    for number, description, status in checks:
        lines.append(f"  [{status}] {number:>2}. {description}")
    lines.append("")
    lines.append("NO_TRADE REASONS")
    for row in no_trade.iter_rows(named=True):
        lines.append(f"  {row['reason']}: {row['count']} ({row['share']:.3f})")
    lines.append("")
    lines.append("GATES")
    for row in gates.iter_rows(named=True):
        lines.append(f"  {row['gate']}: pass={row['pass_count']} fail={row['fail_count']}")
    lines.append("")
    lines.append("This report is advisory evidence only; production thresholds are unchanged.")
    return "\n".join(lines) + "\n"


def generate_phase4_reports(
    result: ReplayResult,
    out_dir: Path,
    checks: Sequence[tuple],
) -> Dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    ledger = result.ledger.select(list(LEDGER_FRAME_COLUMNS))
    no_trade = _no_trade_summary(ledger)
    gates = _gate_summary(ledger)

    paths: Dict[str, Path] = {name: out_dir / name for name in REQUIRED_REPORTS}
    ledger.write_parquet(paths["decision_ledger.parquet"])
    _write_csv(no_trade, paths["no_trade_summary.csv"])
    _write_csv(gates, paths["gate_summary.csv"])
    _write_csv(_trade_summary(ledger), paths["trade_summary.csv"])
    _write_csv(_execution_summary(ledger), paths["execution_summary.csv"])
    paths["phase4_no_trade_root_cause_report.md"].write_text(
        _root_cause(ledger), encoding="utf-8"
    )
    paths["replay_audit.html"].write_text(
        _audit_html(result, no_trade, gates), encoding="utf-8"
    )
    paths["phase4_replay_and_execution_validation_20261106.txt"].write_text(
        _validation_text(result, no_trade, gates, checks), encoding="utf-8"
    )
    return paths
