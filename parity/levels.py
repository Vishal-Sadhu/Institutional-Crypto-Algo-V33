"""Phase 5 — hierarchical evaluation of the seven parity levels.

Levels are evaluated from the cheapest, most upstream evidence downwards:

1. raw events, 2. market state, 3. features, 4. score, 5. gates,
6. decision, 7. simulated execution.

A level is only comparable when both frames describe the same decision ids, so
missing decisions are reported separately instead of being silently dropped.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import polars as pl

from parity.frames import (
    LEVEL_FIELDS,
    LEVEL_NAMES,
    PARITY_COLUMNS,
    build_parity_frame,
)
from parity.hashes import hash_rows
from parity.taxonomy import (
    DiffClass,
    classify_field,
    classify_global,
)


@dataclass(frozen=True)
class FieldMismatch:
    decision_id: str
    level: int
    field: str
    paper_value: Any
    replay_value: Any
    diff_class: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "level": self.level,
            "field": self.field,
            "paper_value": self.paper_value,
            "replay_value": self.replay_value,
            "diff_class": self.diff_class,
        }


@dataclass(frozen=True)
class LevelResult:
    level: int
    name: str
    compared: int
    matched: int
    paper_hash: str
    replay_hash: str
    mismatches: Tuple[FieldMismatch, ...]

    @property
    def hash_equal(self) -> bool:
        return self.paper_hash == self.replay_hash

    @property
    def match_ratio(self) -> float:
        if self.compared == 0:
            return 0.0
        return self.matched / self.compared

    @property
    def exact(self) -> bool:
        return self.compared > 0 and self.matched == self.compared and self.hash_equal

    def as_dict(self) -> Dict[str, Any]:
        return {
            "level": self.level,
            "name": self.name,
            "compared": self.compared,
            "matched": self.matched,
            "match_ratio": self.match_ratio,
            "hash_equal": self.hash_equal,
            "paper_hash": self.paper_hash,
            "replay_hash": self.replay_hash,
            "n_mismatches": len(self.mismatches),
        }


@dataclass(frozen=True)
class ParityReport:
    levels: Tuple[LevelResult, ...]
    missing_in_paper: Tuple[str, ...]
    missing_in_replay: Tuple[str, ...]
    global_class: Optional[str]
    tolerance: float
    model_tolerance: float

    @property
    def all_exact(self) -> bool:
        return (
            not self.missing_in_paper
            and not self.missing_in_replay
            and self.global_class is None
            and all(level.exact for level in self.levels)
        )

    @property
    def mismatches(self) -> Tuple[FieldMismatch, ...]:
        out: List[FieldMismatch] = []
        for level in self.levels:
            out.extend(level.mismatches)
        return tuple(out)

    def by_class(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for level in self.levels:
            for mismatch in level.mismatches:
                counts[mismatch.diff_class] = counts.get(mismatch.diff_class, 0) + 1
        if self.global_class:
            counts[self.global_class] = counts.get(self.global_class, 0) + 1
        return dict(sorted(counts.items()))

    def first_level(self, decision_id: str) -> Optional[int]:
        """Lowest level with a mismatch for one decision (None = identical)."""
        for level in self.levels:
            if any(m.decision_id == decision_id for m in level.mismatches):
                return level.level
        return None

    def summary_rows(self) -> List[Dict[str, Any]]:
        return [level.as_dict() for level in self.levels]


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)


def values_equal(
    paper: Any, replay: Any, *, tolerance: float, rel_tolerance: float = 1e-12
) -> bool:
    if paper is None or replay is None:
        return paper is None and replay is None
    if _is_nan(paper) or _is_nan(replay):
        return _is_nan(paper) and _is_nan(replay)
    if isinstance(paper, bool) or isinstance(replay, bool):
        return paper == replay
    if isinstance(paper, int) and isinstance(replay, int):
        # Integer columns are counters and clocks (timestamps, event counts,
        # ages). A relative tolerance at epoch scale would call two timestamps
        # 1 ms apart equal, so integers must match exactly.
        return paper == replay
    if isinstance(paper, (int, float)) and isinstance(replay, (int, float)):
        return math.isclose(
            float(paper), float(replay), rel_tol=rel_tolerance, abs_tol=tolerance
        )
    if isinstance(paper, (list, tuple)) and isinstance(replay, (list, tuple)):
        return list(paper) == list(replay)
    return paper == replay


def _level_hash(frame: pl.DataFrame, fields: Sequence[str]) -> str:
    columns = ("decision_id",) + tuple(fields)
    return hash_rows(
        frame.select(list(columns)).iter_rows(named=True),
        columns=columns,
        sort_by=("decision_id",),
    )


def compare_frames(
    paper: pl.DataFrame,
    replay: pl.DataFrame,
    *,
    tolerance: float = 1e-9,
    model_tolerance: float = 1e-6,
    l1_context: str = "timestamp",
) -> ParityReport:
    """Compare two parity frames level by level.

    ``model_tolerance`` is used for Level 4 when a side reconstructs a score
    from rounded recorded components; the default keeps exact-parity checks at
    ``tolerance``.
    """
    paper_ids = set(paper["decision_id"].to_list())
    replay_ids = set(replay["decision_id"].to_list())
    missing_in_paper = tuple(sorted(replay_ids - paper_ids))
    missing_in_replay = tuple(sorted(paper_ids - replay_ids))
    shared = sorted(paper_ids & replay_ids)

    paper_index = {
        row["decision_id"]: row for row in paper.iter_rows(named=True)
    }
    replay_index = {
        row["decision_id"]: row for row in replay.iter_rows(named=True)
    }

    global_class = classify_global(
        config_hash_equal=_provenance_equal(paper, replay, "config_hash"),
        model_version_equal=_provenance_equal(paper, replay, "model_version"),
    )

    levels: List[LevelResult] = []
    for level, fields in sorted(LEVEL_FIELDS.items()):
        field_tolerance = model_tolerance if level == 4 else tolerance
        mismatches: List[FieldMismatch] = []
        matched_rows = 0
        for decision_id in shared:
            left = paper_index[decision_id]
            right = replay_index[decision_id]
            row_misms: List[FieldMismatch] = []
            for field in fields:
                if values_equal(
                    left[field], right[field], tolerance=field_tolerance
                ):
                    continue
                diff_class = classify_field(
                    level, field, l1_context=l1_context if level == 1 else None
                )
                row_misms.append(
                    FieldMismatch(
                        decision_id=decision_id,
                        level=level,
                        field=field,
                        paper_value=left[field],
                        replay_value=right[field],
                        diff_class=diff_class.value,
                    )
                )
            if row_misms:
                mismatches.extend(row_misms)
            else:
                matched_rows += 1
        paper_slice = paper.filter(pl.col("decision_id").is_in(shared))
        replay_slice = replay.filter(pl.col("decision_id").is_in(shared))
        levels.append(
            LevelResult(
                level=level,
                name=LEVEL_NAMES[level],
                compared=len(shared),
                matched=matched_rows,
                paper_hash=_level_hash(paper_slice, fields),
                replay_hash=_level_hash(replay_slice, fields),
                mismatches=tuple(mismatches),
            )
        )
    return ParityReport(
        levels=tuple(levels),
        missing_in_paper=missing_in_paper,
        missing_in_replay=missing_in_replay,
        global_class=None if global_class is None else global_class.value,
        tolerance=tolerance,
        model_tolerance=model_tolerance,
    )


def _provenance_equal(paper: pl.DataFrame, replay: pl.DataFrame, column: str) -> bool:
    if paper.height == 0 or replay.height == 0:
        return paper.height == replay.height
    return set(paper[column].unique().to_list()) == set(replay[column].unique().to_list())


def stage_divergences(
    report: ParityReport, *, total_decisions: int
) -> Dict[str, Any]:
    """Per-stage counts used by the investigator and the summary CSV."""
    stage_levels = (
        ("raw", (1, 2)),
        ("feature", (3,)),
        ("score", (4,)),
        ("gate", (5,)),
        ("decision", (6, 7)),
    )
    out: Dict[str, Any] = {}
    for name, levels in stage_levels:
        affected = {
            mismatch.decision_id
            for level in report.levels
            if level.level in levels
            for mismatch in level.mismatches
        }
        out[name] = {
            "levels": list(levels),
            "divergent_decisions": len(affected),
            "divergent_ratio": (len(affected) / total_decisions) if total_decisions else 0.0,
            "decision_ids": sorted(affected),
        }
    return out


def report_rows(report: ParityReport) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    total = report.levels[0].compared if report.levels else 0
    for level in report.levels:
        classes: Dict[str, int] = {}
        for mismatch in level.mismatches:
            classes[mismatch.diff_class] = classes.get(mismatch.diff_class, 0) + 1
        rows.append(
            {
                "level": level.level,
                "name": level.name,
                "compared": level.compared,
                "matched": level.matched,
                "match_ratio": round(level.match_ratio, 9),
                "hash_equal": level.hash_equal,
                "paper_hash": level.paper_hash,
                "replay_hash": level.replay_hash,
                "n_mismatches": len(level.mismatches),
                "diff_classes": ";".join(
                    f"{name}:{count}" for name, count in sorted(classes.items())
                ),
                "missing_in_paper": len(report.missing_in_paper),
                "missing_in_replay": len(report.missing_in_replay),
                "uncompared": max(0, total - level.compared),
            }
        )
    return rows


def mismatch_rows(report: ParityReport) -> List[Dict[str, Any]]:
    return [mismatch.as_dict() for mismatch in report.mismatches]


def as_frame(rows: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    return build_parity_frame(rows)


__all__ = [
    "DiffClass",
    "FieldMismatch",
    "LevelResult",
    "ParityReport",
    "PARITY_COLUMNS",
    "compare_frames",
    "mismatch_rows",
    "report_rows",
    "stage_divergences",
    "values_equal",
]
