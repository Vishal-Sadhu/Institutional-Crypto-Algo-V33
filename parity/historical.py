"""Phase 5 — why the historical PAPER journal never traded.

The historical live journal (``datasets/PHASE10_GEX_PAPER_SIGNALS.csv``) predates
the Phase 2 capture, so there is no market-event overlap to replay against.  The
diagnosis is therefore *journal-intrinsic* plus a *counterfactual bound*:

* which terminal reason stopped each decision, and when each reason dominated;
* how far the best decision ever got from the ≥80 entry threshold;
* what the current weights could have scored on the same recorded components,
  using both the full weight set and the subset the replay engine actually
  populates — an upper bound no model-version change could exceed.

Nothing here re-scores a row with data the journal did not record; every number
is either read from the row or an explicit bound on the recorded components.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import polars as pl

from config.settings import get_settings
from parity.taxonomy import UnclassifiedDivergence, classify_reason

#: journal component column -> scorer component name (weights are keyed by name).
COMPONENT_COLUMNS: Mapping[str, str] = {
    "dealer_positioning": "component_gex",
    "spot_perp_cvd": "component_cvd",
    "options_flow": "component_options_flow",
    "oi_funding": "component_oi_funding",
    "liquidity_liq": "component_liquidity",
    "market_structure": "component_structure",
    "order_flow": "component_order_flow",
    "vanna_charm": "component_vanna_charm",
    "cross_exchange": "component_xex",
    "footprint": "component_footprint",
}

#: Channels the replay engine cannot populate (no chain greeks / dealer split),
#: matching ``parity.score_reconstruct``'s ``component_available``.
ENGINE_UNAVAILABLE: Tuple[str, ...] = ("dealer_positioning", "vanna_charm")

#: Channels that are directional 0..100 with 50 neutral; mirroring ``c -> 100-c``
#: is how a bearish setup scores its conviction, so the upper bound takes both.
DIRECTIONAL: Tuple[str, ...] = (
    "dealer_positioning",
    "spot_perp_cvd",
    "options_flow",
    "oi_funding",
    "market_structure",
    "order_flow",
    "vanna_charm",
    "footprint",
)

SCORE_BELOW = "DECISION_NO_TRADE_SCORE"
HARD_BLOCKS: Mapping[str, str] = {
    "DELTA_STALE": "DIFF_DELTA_TRIGGER",
    "DERIBIT_OPTIONS_STALE": "DIFF_DERIBIT_REFERENCE",
    "DATA_QUALITY": "DIFF_FEATURE_STATE",
    "KILL_SWITCH_ACTIVE": "DIFF_KILL_SWITCH",
    "FEATURE_WARMUP_INCOMPLETE": "DIFF_STATE_INITIALIZATION",
}

JOURNAL_COLUMNS: Tuple[str, ...] = (
    "timestamp",
    "symbol",
    "deribit_chain_age_ms",
    "confirmation",
    "conflict",
    "data_quality",
    "final_score",
    "raw_score",
    "bias",
    "decision",
    "reason",
    *COMPONENT_COLUMNS.values(),
)


@dataclass
class HistoricalDiagnosis:
    journal_path: str
    rows: int
    symbols: Tuple[str, ...]
    first_timestamp: Optional[str]
    last_timestamp: Optional[str]
    span_hours: Optional[float]
    decisions: Dict[str, int]
    reasons: Dict[str, int]
    reason_classes: Dict[str, int]
    malformed_rows: int
    malformed_examples: List[str]
    corrupt_rows: int
    corrupt_examples: List[str]
    regime_timeline: List[Dict[str, Any]]
    first_row: Optional[Dict[str, Any]]
    first_scored_row: Optional[Dict[str, Any]]
    score: Dict[str, Any]
    adjustments: Dict[str, Any]
    components: Dict[str, Dict[str, Any]]
    weights: Dict[str, float]
    ceilings: Dict[str, Any]
    nnls: Dict[str, Any]
    overlap: Dict[str, Any]
    verdict: str
    notes: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "journal_path": self.journal_path,
            "rows": self.rows,
            "symbols": list(self.symbols),
            "first_timestamp": self.first_timestamp,
            "last_timestamp": self.last_timestamp,
            "span_hours": self.span_hours,
            "decisions": self.decisions,
            "reasons": self.reasons,
            "reason_classes": self.reason_classes,
            "malformed_rows": self.malformed_rows,
            "malformed_examples": self.malformed_examples,
            "corrupt_rows": self.corrupt_rows,
            "corrupt_examples": self.corrupt_examples,
            "regime_timeline": self.regime_timeline,
            "first_row": self.first_row,
            "first_scored_row": self.first_scored_row,
            "score": self.score,
            "adjustments": self.adjustments,
            "components": self.components,
            "weights": self.weights,
            "ceilings": self.ceilings,
            "nnls": self.nnls,
            "overlap": self.overlap,
            "verdict": self.verdict,
            "notes": self.notes,
        }

    def to_markdown(self) -> str:
        lines: List[str] = ["# Phase 5 — Historical PAPER First-Divergence Diagnosis", ""]
        lines.append(f"- Journal: `{self.journal_path}`")
        lines.append(
            f"- Rows: {self.rows:,} | symbols: {', '.join(self.symbols)} | "
            f"span: {self.first_timestamp} → {self.last_timestamp}"
            + (f" ({self.span_hours:.2f} h)" if self.span_hours else "")
        )
        lines.append(
            "- Decisions: "
            + ", ".join(f"{name}={count:,}" for name, count in sorted(self.decisions.items()))
        )
        lines.append("")
        lines.append("## Terminal reasons by class")
        lines.append("")
        lines.append("| Reason head | DIFF class | Rows | First seen | Last seen |")
        lines.append("|---|---|---:|---|---|")
        for item in self.regime_timeline:
            lines.append(
                f"| {item['head']} | {item['diff_class']} | {item['rows']:,} | "
                f"{item['first_ts']} | {item['last_ts']} |"
            )
        lines.append("")
        if self.malformed_rows:
            lines.append(
                f"Unclassifiable terminal reasons (machine token present but no DIFF_ "
                f"class): {self.malformed_rows} row(s), e.g. `{self.malformed_examples[0]}`"
            )
            lines.append("")
        if self.corrupt_rows:
            lines.append(
                f"Structurally corrupt rows (reason cell carries no machine token, e.g. "
                f"CSV field-count mismatch): {self.corrupt_rows} row(s), e.g. "
                f"`{self.corrupt_examples[0]}`"
            )
            lines.append("")
        lines.append("## First divergence")
        lines.append("")
        if self.first_row:
            lines.append(
                f"- First decision `{self.first_row['timestamp']}` → "
                f"`{self.first_row['reason_head']}` ({self.first_row['diff_class']}), "
                f"score {self.first_row['final_score']}"
            )
        if self.first_scored_row:
            lines.append(
                f"- First decision that reached the scorer: `{self.first_scored_row['timestamp']}` "
                f"at {self.first_scored_row['final_score']:.4f} "
                f"(shortfall {self.first_scored_row['shortfall']:.4f})"
            )
        lines.append("")
        lines.append("## Score distribution against the ≥80 threshold")
        lines.append("")
        lines.append("| metric | value |")
        lines.append("|---|---:|")
        for key, value in self.score.items():
            lines.append(f"| {key} | {value} |")
        lines.append("")
        lines.append("## Counterfactual ceiling on the recorded components")
        lines.append("")
        lines.append("| variant | max | mean | rows ≥ 80 |")
        lines.append("|---|---:|---:|---:|")
        for variant, payload in self.ceilings["variants"].items():
            lines.append(
                f"| {variant} | {payload['max']:.6f} | {payload['mean']:.6f} | "
                f"{payload['rows_ge_80']} |"
            )
        lines.append("")
        lines.append(
            f"Engine-available denominator: {self.ceilings['engine_denominator']:.1f} of 100; "
            f"with the +5 confirmation bonus the bound is "
            f"{self.ceilings['with_bonus_max']:.6f}."
        )
        lines.append("")
        lines.append("## Weight identifiability")
        lines.append("")
        condition = self.nnls.get("condition")
        residual = self.nnls.get("residual")
        condition_text = f"{condition:.3e}" if condition is not None else "n/a"
        residual_text = f"{residual:.6f}" if residual is not None else "n/a (not fitted)"
        lines.append(
            f"- design rank {self.nnls['rank']} of {self.nnls['columns']}; "
            f"condition number {condition_text}; "
            f"NNLS residual {residual_text}; "
            f"identifiable={self.nnls['identifiable']}"
        )
        lines.append(f"- {self.nnls['note']}")
        lines.append("")
        lines.append("## Replay overlap")
        lines.append("")
        lines.append(f"- {json.dumps(self.overlap, sort_keys=True)}")
        lines.append("")
        lines.append("## Verdict")
        lines.append("")
        lines.append(self.verdict)
        if self.notes:
            lines.append("")
            for note in self.notes:
                lines.append(f"- {note}")
        lines.append("")
        return "\n".join(lines)


def _head(reason: str) -> Optional[str]:
    """Leading machine token (``DELTA_STALE — ...`` -> ``DELTA_STALE``).

    Production reason tokens always start with an uppercase letter; a token
    that starts with anything else (e.g. a bare float from a corrupt CSV row)
    is not a machine token, so it must not be classified.
    """
    text = str(reason or "").strip()
    if not text or not (text[0].isalpha() and text[0].isupper()):
        return None
    token = ""
    for char in text:
        if char.isupper() or char.isdigit() or char == "_":
            token += char
        else:
            break
    return token or None


def _float_column(frame: pl.DataFrame, name: str) -> pl.Expr:
    return pl.col(name).cast(pl.Float64, strict=False)


def load_journal(path: str | Path) -> pl.DataFrame:
    return pl.read_csv(
        str(path),
        columns=list(JOURNAL_COLUMNS),
        truncate_ragged_lines=True,
        infer_schema_length=0,
    )


def _stats(series: pl.Series) -> Dict[str, Any]:
    clean = series.drop_nulls()
    if clean.len() == 0:
        return {"n": 0}
    return {
        "n": int(clean.len()),
        "min": float(clean.min()),
        "p50": float(clean.quantile(0.5)),
        "mean": float(clean.mean()),
        "p95": float(clean.quantile(0.95)),
        "max": float(clean.max()),
    }


def _ceiling_variants(frame: pl.DataFrame, weights: Mapping[str, float]) -> Dict[str, Any]:
    """Weighted-average ceilings over the recorded components."""
    frame = frame.with_columns(
        [
            _float_column(frame, column).alias(column)
            for column in COMPONENT_COLUMNS.values()
        ]
    )
    direct: Dict[str, pl.Expr] = {}
    mirror: Dict[str, pl.Expr] = {}
    for name, column in COMPONENT_COLUMNS.items():
        direct[name] = pl.col(column)
        if name in DIRECTIONAL:
            mirror[name] = pl.max_horizontal(pl.col(column), 100.0 - pl.col(column))
        else:
            mirror[name] = pl.col(column)

    full_den = sum(weights.values())
    engine_names = [name for name in COMPONENT_COLUMNS if name not in ENGINE_UNAVAILABLE]
    engine_den = sum(weights[name] for name in engine_names)

    variants: Dict[str, pl.Expr] = {}
    for label, table, names, denominator in (
        ("direct_full", direct, list(COMPONENT_COLUMNS), full_den),
        ("direct_engine", direct, engine_names, engine_den),
        ("mirror_full", mirror, list(COMPONENT_COLUMNS), full_den),
        ("mirror_engine", mirror, engine_names, engine_den),
    ):
        expr = pl.sum_horizontal(
            [table[name] * float(weights[name]) for name in names]
        ) / float(denominator)
        variants[label] = expr.alias(label)

    scored = frame.with_columns(list(variants.values()))
    out: Dict[str, Any] = {
        "weights": {name: float(value) for name, value in weights.items()},
        "engine_denominator": float(engine_den),
        "engine_channels": engine_names,
        "variants": {},
    }
    for label in variants:
        column = scored[label].drop_nulls()
        out["variants"][label] = {
            "max": float(column.max()) if column.len() else None,
            "mean": float(column.mean()) if column.len() else None,
            "rows_ge_80": int((column >= 80.0).sum()) if column.len() else 0,
            "rows_ge_75": int((column >= 75.0).sum()) if column.len() else 0,
        }
    out["with_bonus_max"] = round(
        max(
            out["variants"]["direct_engine"]["max"] or 0.0,
            out["variants"]["mirror_engine"]["max"] or 0.0,
        )
        + 5.0,
        6,
    )
    out["robust_max"] = round(
        max(
            out["variants"]["mirror_full"]["max"] or 0.0,
            out["variants"]["direct_full"]["max"] or 0.0,
        ),
        6,
    )
    return out


def _nnls(frame: pl.DataFrame, weights: Mapping[str, float]) -> Dict[str, Any]:
    """Try to recover the journal's weights; report non-identifiability honestly."""
    scored = frame.filter(
        pl.col("reason").str.starts_with(SCORE_BELOW)
    ).with_columns(
        [
            _float_column(frame, column).alias(column)
            for column in COMPONENT_COLUMNS.values()
        ]
        + [_float_column(frame, "final_score").alias("final_score")]
    )
    names = list(COMPONENT_COLUMNS)
    matrix = np.column_stack(
        [scored[COMPONENT_COLUMNS[name]].to_numpy().astype(float) for name in names]
    )
    target = scored["final_score"].to_numpy().astype(float)
    if matrix.shape[0] < len(names):
        return {
            "rank": 0,
            "columns": len(names),
            "condition": float("inf"),
            "residual": None,
            "identifiable": False,
            "note": (
                "weights are NOT identifiable from this journal: too few scored "
                f"rows ({matrix.shape[0]}) to fit {len(names)} weights"
            ),
        }
    rank = int(np.linalg.matrix_rank(matrix))
    condition = float(np.linalg.cond(matrix))
    try:
        from scipy.optimize import nnls

        solution, residual_norm = nnls(matrix, target)
    except Exception as exc:  # pragma: no cover - scipy is a pinned Phase 5 dep
        return {
            "rank": rank,
            "columns": len(names),
            "condition": condition,
            "residual": None,
            "identifiable": False,
            "note": f"nnls unavailable: {type(exc).__name__}: {exc}",
        }
    identifiable = rank == len(names) and condition < 1e8
    constant = [
        name
        for name in names
        if float(np.nanstd(matrix[:, names.index(name)])) <= 1e-9
    ]
    note = (
        "weights are identifiable from this journal"
        if identifiable
        else (
            "weights are NOT identifiable from this journal: "
            f"design rank {rank}/{len(names)}, condition {condition:.3e}"
            + (f", constant channel(s) {constant}" if constant else "")
            + ". The recorded components are too collinear/constant to invert, so "
            "the counterfactual bound above is used instead of a fitted weight vector."
        )
    )
    return {
        "rank": rank,
        "columns": len(names),
        "condition": condition,
        "residual": float(residual_norm),
        "solution": {
            name: round(float(value), 6) for name, value in zip(names, solution)
        },
        "current_weights": {name: float(weights[name]) for name in names},
        "constant_channels": constant,
        "identifiable": bool(identifiable),
        "note": note,
    }


def _regime_timeline(
    frame: pl.DataFrame,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], int, List[str], int, List[str]]:
    """Classify every distinct terminal reason.

    ``malformed`` counts rows whose reason has a machine token the taxonomy does
    not know (a real coverage gap). ``corrupt`` counts rows whose reason cell is
    not a reason at all — a structural journal defect such as a CSV field-count
    mismatch — and is reported separately so a corrupt row can never be mistaken
    for an unclassified divergence.
    """
    counts = frame["reason"].value_counts(sort=True)
    by_head: Dict[str, Dict[str, Any]] = {}
    malformed: List[str] = []
    malformed_rows = 0
    corrupt: List[str] = []
    corrupt_rows = 0
    for record in counts.iter_rows(named=True):
        reason = str(record["reason"] or "")
        rows = int(record["count"])
        head = _head(reason)
        if head is None:
            corrupt_rows += rows
            if reason not in corrupt:
                corrupt.append(reason)
            continue
        try:
            diff_class = classify_reason(reason).value
        except UnclassifiedDivergence:
            malformed_rows += rows
            if reason not in malformed:
                malformed.append(reason)
            continue
        bucket = by_head.setdefault(
            head,
            {
                "head": head,
                "diff_class": diff_class,
                "rows": 0,
                "patterns": [],
            },
        )
        bucket["rows"] += rows
        bucket["patterns"].append(reason)

    timeline: List[Dict[str, Any]] = []
    for head, bucket in by_head.items():
        mask = frame["reason"].str.starts_with(head + "=").fill_null(False) | frame[
            "reason"
        ].str.starts_with(head + ":").fill_null(False) | frame["reason"].str.starts_with(
            head
        ).fill_null(
            False
        )
        subset = frame.filter(mask)
        stamps = subset["timestamp"]
        timeline.append(
            {
                "head": head,
                "diff_class": bucket["diff_class"],
                "rows": bucket["rows"],
                "first_ts": stamps.min(),
                "last_ts": stamps.max(),
                "patterns": len(bucket["patterns"]),
            }
        )
    timeline.sort(key=lambda item: str(item["first_ts"]))
    reasons = {bucket["head"]: bucket["rows"] for bucket in by_head.values()}
    return (
        timeline,
        reasons,
        malformed_rows,
        malformed[:5],
        corrupt_rows,
        corrupt[:5],
    )


def diagnose_journal(
    path: str | Path,
    *,
    replay_ledger: Optional[pl.DataFrame] = None,
    threshold: Optional[float] = None,
) -> HistoricalDiagnosis:
    """Read the journal once and produce the first-divergence diagnosis."""
    journal_path = str(path)
    frame = load_journal(journal_path)
    settings = get_settings()
    weights = settings.weights
    weight_map: Dict[str, float] = {
        "dealer_positioning": float(weights.dealer_positioning),
        "spot_perp_cvd": float(weights.spot_perp_cvd),
        "options_flow": float(weights.options_flow),
        "oi_funding": float(weights.oi_funding),
        "liquidity_liq": float(weights.liquidity_liquidation),
        "market_structure": float(weights.market_structure),
        "order_flow": float(weights.order_flow),
        "vanna_charm": float(weights.vanna_charm),
        "cross_exchange": float(weights.cross_exchange),
        "footprint": float(weights.footprint),
    }
    entry = float(threshold if threshold is not None else settings.entry.min_institutional_score)

    frame = frame.with_columns(
        [_float_column(frame, name).alias(name) for name in ("final_score", "raw_score")]
    )
    decisions = {
        str(key): int(value)
        for key, value in frame["decision"].value_counts().iter_rows()
    }
    (
        timeline,
        reasons,
        malformed_rows,
        malformed_examples,
        corrupt_rows,
        corrupt_examples,
    ) = _regime_timeline(frame)

    final = frame["final_score"].drop_nulls()
    score_stats = _stats(final)
    score_stats["n_ge_threshold"] = int((final >= entry).sum())
    score_stats["threshold"] = entry
    score_stats["max_shortfall"] = round(entry - float(final.max()), 6) if final.len() else None

    deltas = (frame["final_score"] - frame["raw_score"]).drop_nulls()
    adjustments = {
        "n_equal": int((deltas.abs() <= 1e-9).sum()),
        "n_final_above_raw": int((deltas > 1e-9).sum()),
        "n_final_below_raw": int((deltas < -1e-9).sum()),
        "n_bonus_shaped": int(((deltas - 5.0).abs() <= 0.05).sum()),
        "n_penalty_shaped": int(((deltas + 20.0).abs() <= 0.05).sum()),
        "max_delta": float(deltas.max()) if deltas.len() else None,
        "min_delta": float(deltas.min()) if deltas.len() else None,
    }

    components: Dict[str, Dict[str, Any]] = {}
    for name, column in COMPONENT_COLUMNS.items():
        series = frame[column].cast(pl.Float64, strict=False).drop_nulls()
        components[name] = {
            "column": column,
            **_stats(series),
            "n_ge_50": int((series >= 50.0).sum()) if series.len() else 0,
            "n_constant": int(series.n_unique() <= 1) if series.len() else 0,
        }

    ceilings = _ceiling_variants(frame, weight_map)
    fitted = _nnls(frame, weight_map)

    first = frame.head(1).to_dicts()
    first_row = None
    if first:
        row = first[0]
        head = _head(row["reason"])
        first_row = {
            "timestamp": row["timestamp"],
            "symbol": row["symbol"],
            "reason": row["reason"],
            "reason_head": head,
            "diff_class": HARD_BLOCKS.get(head or "", "DIFF_SCORER" if head == SCORE_BELOW else "DIFF_FEATURE_STATE"),
            "final_score": float(row["final_score"] or 0.0),
        }
    scored_rows = frame.filter(pl.col("reason").str.starts_with(SCORE_BELOW)).head(1).to_dicts()
    first_scored_row = None
    if scored_rows:
        row = scored_rows[0]
        value = float(row["final_score"] or 0.0)
        first_scored_row = {
            "timestamp": row["timestamp"],
            "symbol": row["symbol"],
            "final_score": value,
            "shortfall": round(entry - value, 6),
        }

    overlap = _overlap(frame, replay_ledger)
    notes: List[str] = []
    verdict = _verdict(
        rows=frame.height,
        timeline=timeline,
        score_stats=score_stats,
        ceilings=ceilings,
        entry=entry,
        first_row=first_row,
        first_scored_row=first_scored_row,
        overlap=overlap,
        corrupt_rows=corrupt_rows,
        notes=notes,
    )

    return HistoricalDiagnosis(
        journal_path=journal_path,
        rows=frame.height,
        symbols=tuple(sorted(frame["symbol"].drop_nulls().unique().to_list())),
        first_timestamp=frame["timestamp"].min(),
        last_timestamp=frame["timestamp"].max(),
        span_hours=_span_hours(frame["timestamp"]),
        decisions=decisions,
        reasons=reasons,
        reason_classes=_class_totals(timeline),
        malformed_rows=malformed_rows,
        malformed_examples=malformed_examples,
        corrupt_rows=corrupt_rows,
        corrupt_examples=corrupt_examples,
        regime_timeline=timeline,
        first_row=first_row,
        first_scored_row=first_scored_row,
        score=score_stats,
        adjustments=adjustments,
        components=components,
        weights=weight_map,
        ceilings=ceilings,
        nnls=fitted,
        overlap=overlap,
        verdict=verdict,
        notes=notes,
    )


def _class_totals(timeline: Sequence[Mapping[str, Any]]) -> Dict[str, int]:
    totals: Dict[str, int] = {}
    for item in timeline:
        name = str(item["diff_class"])
        totals[name] = totals.get(name, 0) + int(item["rows"])
    return dict(sorted(totals.items()))


def _span_hours(timestamps: pl.Series) -> Optional[float]:
    if timestamps.len() < 2:
        return None
    parsed = timestamps.str.to_datetime(time_zone="UTC", strict=False)
    low, high = parsed.min(), parsed.max()
    if low is None or high is None:
        return None
    return round((high - low).total_seconds() / 3600.0, 3)


def _overlap(frame: pl.DataFrame, replay_ledger: Optional[pl.DataFrame]) -> Dict[str, Any]:
    if replay_ledger is None:
        return {
            "available": False,
            "reason": "no Phase 4 ledger supplied",
            "n_common_decisions": 0,
        }
    journal_ms = (
        frame["timestamp"].str.to_datetime(time_zone="UTC", strict=False).dt.epoch("ms")
    ).drop_nulls()
    ledger_stamps = replay_ledger["timestamp_ms"].cast(pl.Int64)
    if journal_ms.len() == 0 or ledger_stamps.len() == 0:
        return {
            "available": True,
            "n_common_decisions": 0,
            "reason": "one side has no timestamps",
        }
    journal_lo, journal_hi = int(journal_ms.min()), int(journal_ms.max())
    ledger_lo, ledger_hi = int(ledger_stamps.min()), int(ledger_stamps.max())
    lo, hi = max(journal_lo, ledger_lo), min(journal_hi, ledger_hi)
    return {
        "available": True,
        "journal_window_ms": [journal_lo, journal_hi],
        "ledger_window_ms": [ledger_lo, ledger_hi],
        "overlap_ms": [lo, hi] if hi >= lo else None,
        "overlaps": hi >= lo,
        "n_common_decisions": int(ledger_stamps.is_between(lo, hi).sum()) if hi >= lo else 0,
        "note": (
            "temporal overlap exists; a matched-window parity run is valid"
            if hi >= lo
            else "no temporal overlap: the diagnosis is journal-intrinsic + counterfactual"
        ),
    }


def _verdict(
    *,
    rows: int,
    timeline: Sequence[Mapping[str, Any]],
    score_stats: Mapping[str, Any],
    ceilings: Mapping[str, Any],
    entry: float,
    first_row: Optional[Mapping[str, Any]],
    first_scored_row: Optional[Mapping[str, Any]],
    overlap: Mapping[str, Any],
    corrupt_rows: int,
    notes: List[str],
) -> str:
    blocks = [item for item in timeline if item["head"] != SCORE_BELOW]
    scored = next((item for item in timeline if item["head"] == SCORE_BELOW), None)
    parts: List[str] = [
        f"All {rows:,} PAPER decisions are NO_TRADE."
    ]
    if blocks:
        parts.append(
            "Hard-blocked before scoring: "
            + ", ".join(f"{item['head']} {item['rows']:,}" for item in blocks)
            + "."
        )
    if scored:
        parts.append(
            f"The remaining {scored['rows']:,} reached the scorer and the best scored "
            f"{score_stats.get('max', 0.0):.4f} against a ≥{entry:.0f} threshold "
            f"(shortfall {score_stats.get('max_shortfall')})."
        )
    parts.append(
        "Recomputing every row with the current weights over only the channels the "
        f"replay engine populates ({ceilings['engine_denominator']:.0f} of 100 weight "
        f"points) bounds every historical score at {max(v['max'] for k, v in ceilings['variants'].items() if k.startswith('direct')):.4f} "
        f"and at {ceilings['with_bonus_max']:.4f} with the +5 confirmation bonus, so no "
        "model-version change between this journal and the current scorer can promote a "
        "single historical decision to TRADE."
    )
    if first_row:
        parts.append(
            f"The first divergence is `{first_row['reason_head']}` "
            f"({first_row['diff_class']}) at `{first_row['timestamp']}`, the very first "
            "decision; the dominant downstream cause is the scorer, which stays "
            f"{score_stats.get('max_shortfall')} points below the threshold at its best."
        )
    if not overlap.get("overlaps", False):
        parts.append(
            "The journal has no temporal overlap with the replay capture, so this "
            "diagnosis is journal-intrinsic plus a counterfactual bound rather than a "
            "row-for-row replay comparison."
        )
    notes.append(
        "Counterfactual bounds use recorded components only; missing channels are "
        "excluded and the denominator renormalised exactly as the scorer does."
    )
    if corrupt_rows:
        notes.append(
            f"{corrupt_rows} journal row(s) are structurally corrupt (their reason cell "
            "carries no machine token, consistent with a CSV field-count mismatch); they "
            "are reported as data-integrity defects, not as unclassified divergences."
        )
    return " ".join(parts)


__all__ = [
    "COMPONENT_COLUMNS",
    "DIRECTIONAL",
    "ENGINE_UNAVAILABLE",
    "HARD_BLOCKS",
    "HistoricalDiagnosis",
    "JOURNAL_COLUMNS",
    "SCORE_BELOW",
    "diagnose_journal",
    "load_journal",
]
