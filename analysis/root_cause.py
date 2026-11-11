"""Phase 4 — read-only root-cause ranking, near-miss clustering and lineage.

Every function here is advisory. Nothing in this module mutates the ledger,
changes a threshold, or feeds back into scoring, risk, or execution.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence

import numpy as np
import polars as pl

LINEAGE_MAP: Dict[str, Dict[str, str]] = {
    "KILL_SWITCH_ACTIVE": {"module": "replay/engine.py", "function": "_decide"},
    "FEATURE_WARMUP_INCOMPLETE": {"module": "features/contracts.py", "function": "apply_warmup_quarantine"},
    "DATA_QUALITY_BELOW_MIN": {"module": "scoring/institutional_scorer.py", "function": "_score"},
    "DERIBIT_OPTIONS_STALE": {"module": "replay/engine.py", "function": "_score"},
    "DELTA_STALE": {"module": "replay/engine.py", "function": "_score"},
    "FEATURE_INVALID": {"module": "features/contracts.py", "function": "classify_feature"},
    "SCORE_BELOW_ENTRY": {"module": "scoring/institutional_scorer.py", "function": "score"},
    "EXECUTION_TRIGGER_REQUIRED": {"module": "features/three_pillar.py", "function": "execution_trigger"},
    "SPREAD_TOO_WIDE": {"module": "execution/phase4_simulator.py", "function": "check_micro_gates"},
    "INSUFFICIENT_DEPTH": {"module": "execution/phase4_simulator.py", "function": "check_micro_gates"},
    "QUOTE_STALE": {"module": "execution/phase4_simulator.py", "function": "check_micro_gates"},
}

_DEFAULT_LINEAGE = {"module": "replay/engine.py", "function": "_decide"}


@dataclass(frozen=True)
class ReasonRank:
    reason: str
    count: int
    share: float


@dataclass(frozen=True)
class FailureCluster:
    cluster_id: int
    size: int
    top_reason: str
    median_score_shortfall: float
    lineage: Dict[str, str]
    regimes: Sequence[str]


def _lineage(reason: str) -> Dict[str, str]:
    if reason in LINEAGE_MAP:
        return dict(LINEAGE_MAP[reason])
    base = reason.split(":", 1)[0]
    if base in LINEAGE_MAP:
        return dict(LINEAGE_MAP[base])
    return dict(_DEFAULT_LINEAGE)


def rank_terminal_reasons(ledger: pl.DataFrame) -> List[ReasonRank]:
    if ledger.height == 0:
        return []
    counts = (
        ledger.group_by("primary_reason")
        .len()
        .sort(["len", "primary_reason"], descending=[True, False])
    )
    total = float(ledger.height)
    return [
        ReasonRank(reason=str(row["primary_reason"]), count=int(row["len"]), share=int(row["len"]) / total)
        for row in counts.iter_rows(named=True)
    ]


def near_miss_frame(ledger: pl.DataFrame) -> pl.DataFrame:
    rows: List[Dict[str, Any]] = []
    for row in ledger.iter_rows(named=True):
        payload = json.loads(row["distance_to_trigger_json"] or "{}")
        staleness = row["cvd_age_ms"]
        spread = row["spread_bps"]
        rows.append(
            {
                "decision_id": row["decision_id"],
                "reason": row["primary_reason"],
                "score_shortfall": max(0.0, float(payload.get("score_shortfall", 0.0))),
                "trigger_distance_bps": float(payload.get("trigger_distance_bps", 0.0)),
                "staleness_ms": float(staleness) if staleness is not None else 0.0,
                "spread_bps": float(spread) if spread is not None else 0.0,
                "regime_state": row["regime_state"] or "UNKNOWN",
                "institutional_score": float(row["institutional_score"] or 0.0),
            }
        )
    return pl.DataFrame(
        rows,
        schema={
            "decision_id": pl.Utf8,
            "reason": pl.Utf8,
            "score_shortfall": pl.Float64,
            "trigger_distance_bps": pl.Float64,
            "staleness_ms": pl.Float64,
            "spread_bps": pl.Float64,
            "regime_state": pl.Utf8,
            "institutional_score": pl.Float64,
        },
    )


def _feature_matrix(frame: pl.DataFrame) -> np.ndarray:
    regimes = sorted(set(frame["regime_state"].to_list()))
    regime_index = {name: i for i, name in enumerate(regimes)}
    matrix = np.zeros((frame.height, 4 + len(regimes)), dtype=np.float64)
    for i, row in enumerate(frame.iter_rows(named=True)):
        matrix[i, 0] = row["score_shortfall"]
        matrix[i, 1] = np.log1p(max(0.0, row["staleness_ms"]))
        matrix[i, 2] = row["spread_bps"]
        matrix[i, 3] = row["trigger_distance_bps"]
        matrix[i, 4 + regime_index[row["regime_state"]]] = 1.0
    return matrix


def _top_reason(values: Sequence[str]) -> str:
    counts: Dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return sorted(counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def cluster_failures(
    frame: pl.DataFrame,
    *,
    n_clusters: int = 3,
    random_state: int = 0,
) -> List[FailureCluster]:
    if frame.height == 0:
        return []
    k = max(1, min(int(n_clusters), frame.height))
    if k == 1 or frame.height == 1:
        labels = np.zeros(frame.height, dtype=np.int64)
    else:
        from sklearn.cluster import KMeans
        from sklearn.preprocessing import StandardScaler

        matrix = StandardScaler().fit_transform(_feature_matrix(frame))
        model = KMeans(n_clusters=k, random_state=random_state, n_init=10, algorithm="lloyd")
        labels = model.fit_predict(matrix)

    clusters: List[FailureCluster] = []
    for label in sorted(set(int(v) for v in labels)):
        mask = labels == label
        subset = frame.filter(pl.Series(mask))
        reasons = subset["reason"].to_list()
        top = _top_reason(reasons)
        clusters.append(
            FailureCluster(
                cluster_id=label,
                size=int(subset.height),
                top_reason=top,
                median_score_shortfall=float(subset["score_shortfall"].median()),
                lineage=_lineage(top),
                regimes=sorted(set(subset["regime_state"].to_list())),
            )
        )
    clusters.sort(key=lambda c: (-c.size, c.top_reason, c.cluster_id))
    return [
        FailureCluster(
            cluster_id=index,
            size=cluster.size,
            top_reason=cluster.top_reason,
            median_score_shortfall=cluster.median_score_shortfall,
            lineage=cluster.lineage,
            regimes=cluster.regimes,
        )
        for index, cluster in enumerate(clusters)
    ]


def build_root_cause_report(ledger: pl.DataFrame) -> str:
    if ledger.height == 0:
        raise ValueError("root-cause report requires a non-empty decision ledger")

    ranking = rank_terminal_reasons(ledger)
    near = near_miss_frame(ledger)
    clusters = cluster_failures(near)
    no_trade = int((ledger["final_decision"] == "NO_TRADE").sum())

    lines: List[str] = []
    lines.append("# Phase 4 — NO_TRADE Root-Cause Analysis")
    lines.append("")
    lines.append(
        "> **Advisory only.** This analysis is read-only evidence for human review. "
        "It never auto-loosens risk, execution, freshness, or score thresholds and "
        "never feeds back into the decision path."
    )
    lines.append("")
    lines.append(f"- decisions: {ledger.height}")
    lines.append(f"- no-trade decisions: {no_trade}")
    lines.append(f"- distinct terminal reasons: {len(ranking)}")
    lines.append("")

    lines.append("## 1. Terminal reason ranking")
    lines.append("")
    lines.append("| rank | reason | count | share | code lineage |")
    lines.append("| --- | --- | --- | --- | --- |")
    for index, item in enumerate(ranking, start=1):
        lineage = _lineage(item.reason)
        lines.append(
            f"| {index} | `{item.reason}` | {item.count} | {item.share:.3f} | "
            f"`{lineage['module']}::{lineage['function']}` |"
        )
    lines.append("")

    lines.append("## 2. Near-miss counterfactual matrix")
    lines.append("")
    lines.append(
        f"- rows: {near.height}; median score shortfall: "
        f"{float(near['score_shortfall'].median()):.2f}; "
        f"median trigger distance (bps): {float(near['trigger_distance_bps'].median()):.2f}"
    )
    tightest = near.sort("score_shortfall").head(3)
    for row in tightest.iter_rows(named=True):
        lines.append(
            f"- `{row['decision_id']}`: reason=`{row['reason']}`, "
            f"shortfall={row['score_shortfall']:.2f}, "
            f"stale={row['staleness_ms']:.0f}ms, spread={row['spread_bps']:.2f}bps, "
            f"regime={row['regime_state']}"
        )
    lines.append("")

    lines.append("## 3. Failure clusters and code lineage")
    lines.append("")
    for cluster in clusters:
        lines.append(
            f"### Cluster {cluster.cluster_id} — `{cluster.top_reason}` "
            f"(n={cluster.size}, median shortfall={cluster.median_score_shortfall:.2f})"
        )
        lines.append("")
        lines.append(
            f"- regimes: {', '.join(cluster.regimes) or 'UNKNOWN'}"
        )
        lines.append(
            f"- lineage: `{cluster.lineage['module']}::{cluster.lineage['function']}`"
        )
        lines.append(
            "- evidence to inspect: raw rows behind this cluster, the named function's "
            "inputs at decision time, and whether the data existed before the decision."
        )
        lines.append("")

    lines.append("## 4. Next evidence to collect")
    lines.append("")
    lines.append(
        "- Compare each cluster against the upstream PIT window to confirm whether the "
        "blocking feature truly existed at decision time."
    )
    lines.append(
        "- For near-miss clusters, inspect the counterfactual field `distance_to_trigger_json` "
        "before proposing any review."
    )
    lines.append(
        "- Any change to gates or score bands is a separate, human-approved decision; "
        "this report does not modify them."
    )
    lines.append("")
    return "\n".join(lines)
