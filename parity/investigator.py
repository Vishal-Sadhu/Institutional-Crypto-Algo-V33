"""Phase 5 — first-divergence investigation and divergence clustering.

A parity report tells you *which fields* differed.  This module answers the two
questions that actually matter operationally:

1. **Where did the two pipelines first diverge, causally?**  Levels are ordered
   ``raw -> state -> feature -> score -> gate -> decision -> execution``, so the
   lowest-level mismatch inside the chronologically first divergent decision is
   the cause; every mismatch at a higher level is downstream until proven
   otherwise.
2. **Is the divergence an isolated tick or a regime?**  Contiguous divergent
   runs are annotated with a river ``ADWIN`` change point and correlated with
   clock-shift / reconnect boundaries, so a cluster born at a reconnect is not
   mistaken for a modelling difference.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from parity.builders import decision_stamp
from parity.levels import FieldMismatch, ParityReport, stage_divergences

STAGE_OF_LEVEL: Mapping[int, str] = {
    1: "raw_event",
    2: "state",
    3: "feature",
    4: "score",
    5: "gate",
    6: "decision",
    7: "execution",
}
LEVEL_OF_STAGE: Mapping[str, int] = {stage: level for level, stage in STAGE_OF_LEVEL.items()}


@dataclass(frozen=True)
class Divergence:
    decision_id: str
    stamp_ms: int
    level: int
    stage: str
    field: str
    diff_class: str
    paper_value: Any
    replay_value: Any

    def as_dict(self) -> Dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "stamp_ms": self.stamp_ms,
            "level": self.level,
            "stage": self.stage,
            "field": self.field,
            "diff_class": self.diff_class,
            "paper_value": self.paper_value,
            "replay_value": self.replay_value,
        }


@dataclass(frozen=True)
class CausalChain:
    """One decision's divergence, ordered from root cause to consequence."""

    decision_id: str
    stamp_ms: int
    root: Divergence
    chain: Tuple[Divergence, ...]
    stages_affected: Tuple[str, ...]
    downstream_classes: Tuple[str, ...]
    explanation: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "stamp_ms": self.stamp_ms,
            "root_stage": self.root.stage,
            "root_field": self.root.field,
            "root_class": self.root.diff_class,
            "root_explanation": self.explanation,
            "stages_affected": list(self.stages_affected),
            "downstream_classes": list(self.downstream_classes),
            "chain": [link.as_dict() for link in self.chain],
        }


@dataclass(frozen=True)
class Boundary:
    """An orchestration discontinuity: clock guard shift, reconnect, session."""

    kind: str
    timestamp_ms: int
    detail: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "timestamp_ms": int(self.timestamp_ms),
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class DivergenceCluster:
    start_decision: str
    end_decision: str
    start_ms: int
    end_ms: int
    n_decisions: int
    n_divergent: int
    dominant_class: str
    dominant_stage: str
    adwin_flag: bool
    adwin_split_ms: Optional[int]
    boundary_kind: Optional[str]
    boundary_ms: Optional[int]
    boundary_distance_ms: Optional[int]
    classes: Tuple[str, ...]

    @property
    def is_divergent(self) -> bool:
        return self.n_divergent > 0

    @property
    def divergence_ratio(self) -> float:
        return self.n_divergent / self.n_decisions if self.n_decisions else 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "start_decision": self.start_decision,
            "end_decision": self.end_decision,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "n_decisions": self.n_decisions,
            "n_divergent": self.n_divergent,
            "divergence_ratio": round(self.divergence_ratio, 9),
            "dominant_class": self.dominant_class,
            "dominant_stage": self.dominant_stage,
            "adwin_flag": self.adwin_flag,
            "adwin_split_ms": self.adwin_split_ms,
            "boundary_kind": self.boundary_kind,
            "boundary_ms": self.boundary_ms,
            "boundary_distance_ms": self.boundary_distance_ms,
            "classes": list(self.classes),
        }


def _divergence(mismatch: FieldMismatch) -> Divergence:
    return Divergence(
        decision_id=mismatch.decision_id,
        stamp_ms=decision_stamp(mismatch.decision_id),
        level=int(mismatch.level),
        stage=STAGE_OF_LEVEL[int(mismatch.level)],
        field=str(mismatch.field),
        diff_class=str(mismatch.diff_class),
        paper_value=mismatch.paper_value,
        replay_value=mismatch.replay_value,
    )


def _group(report: ParityReport) -> Dict[str, List[Divergence]]:
    grouped: Dict[str, List[Divergence]] = {}
    for mismatch in report.mismatches:
        grouped.setdefault(mismatch.decision_id, []).append(_divergence(mismatch))
    return grouped


def _order(divergences: Iterable[Divergence]) -> Tuple[Divergence, ...]:
    return tuple(sorted(divergences, key=lambda d: (d.level, d.field)))


class ParityInvestigator:
    """Root-cause ordering over a :class:`ParityReport`."""

    def __init__(
        self,
        report: ParityReport,
        *,
        boundaries: Sequence[Boundary] = (),
        boundary_tolerance_ms: int = 60_000,
        total_decisions: Optional[int] = None,
    ) -> None:
        self.report = report
        self.boundaries = tuple(sorted(boundaries, key=lambda b: b.timestamp_ms))
        self.boundary_tolerance_ms = int(boundary_tolerance_ms)
        self._boundary_stamps = [b.timestamp_ms for b in self.boundaries]
        self._grouped = _group(report)
        self._ordered_ids = tuple(
            sorted(
                {m.decision_id for level in report.levels for m in level.mismatches}
                | set(report.missing_in_paper)
                | set(report.missing_in_replay),
                key=lambda decision_id: (decision_stamp(decision_id), decision_id),
            )
        )
        self.total_decisions = (
            int(total_decisions)
            if total_decisions is not None
            else (report.levels[0].compared if report.levels else 0)
        )

    # ------------------------------------------------------------------ causal
    def first_divergence(self) -> Optional[Divergence]:
        for decision_id in self._ordered_ids:
            divergences = self._grouped.get(decision_id)
            if divergences:
                return _order(divergences)[0]
        return None

    def chain(self, decision_id: str) -> Optional[CausalChain]:
        divergences = self._grouped.get(decision_id)
        if not divergences:
            return None
        ordered = _order(divergences)
        root = ordered[0]
        per_stage: List[Divergence] = []
        seen: set[str] = set()
        for divergence in ordered:
            if divergence.stage in seen:
                continue
            seen.add(divergence.stage)
            per_stage.append(divergence)
        downstream = tuple(
            sorted({d.diff_class for d in per_stage[1:]})
        )
        explanation = (
            f"{root.stage} divergence on {root.field} "
            f"({root.diff_class}): paper={root.paper_value!r} replay={root.replay_value!r}"
        )
        if downstream:
            explanation += (
                f"; {len(per_stage) - 1} later stage(s) differ downstream "
                f"({', '.join(s.stage for s in per_stage[1:])})"
            )
        return CausalChain(
            decision_id=decision_id,
            stamp_ms=decision_stamp(decision_id),
            root=root,
            chain=tuple(per_stage),
            stages_affected=tuple(s.stage for s in per_stage),
            downstream_classes=downstream,
            explanation=explanation,
        )

    def chains(self) -> Tuple[CausalChain, ...]:
        out: List[CausalChain] = []
        for decision_id in self._ordered_ids:
            chain = self.chain(decision_id)
            if chain is not None:
                out.append(chain)
        return tuple(out)

    def stage_counts(self) -> Dict[str, Any]:
        return stage_divergences(self.report, total_decisions=self.total_decisions)

    # ---------------------------------------------------------------- clusters
    def _indicator(self, decision_ids: Sequence[str]) -> List[int]:
        flags: List[int] = []
        for decision_id in decision_ids:
            missing = (
                decision_id in self.report.missing_in_paper
                or decision_id in self.report.missing_in_replay
            )
            flags.append(1 if (missing or decision_id in self._grouped) else 0)
        return flags

    @staticmethod
    def _adwin_splits(flags: Sequence[int], *, delta: float) -> List[int]:
        """Return decision indices following an ADWIN change point."""
        if len(flags) < 4:
            return []
        try:
            from river.drift import ADWIN
        except Exception:  # pragma: no cover - river is a hard Phase 5 dep
            return []
        detector = ADWIN(delta=delta)
        splits: List[int] = []
        for index, value in enumerate(flags):
            detector.update(value)
            if detector.drift_detected:
                splits.append(index)
        return splits

    def _nearest_boundary(
        self, stamp_ms: int
    ) -> Tuple[Optional[Boundary], Optional[int]]:
        if not self.boundaries:
            return None, None
        position = bisect.bisect_left(self._boundary_stamps, int(stamp_ms))
        candidates: List[Boundary] = []
        for index in (position - 1, position):
            if 0 <= index < len(self.boundaries):
                candidates.append(self.boundaries[index])
        if not candidates:
            return None, None
        best = min(candidates, key=lambda b: abs(b.timestamp_ms - int(stamp_ms)))
        distance = abs(best.timestamp_ms - int(stamp_ms))
        if distance > self.boundary_tolerance_ms:
            return None, distance
        return best, distance

    def clusters(
        self,
        *,
        decision_ids: Optional[Sequence[str]] = None,
        delta: float = 0.002,
    ) -> Tuple[DivergenceCluster, ...]:
        """Contiguous divergent runs, annotated with ADWIN and boundaries.

        ``decision_ids`` should be the full replay clock; when omitted only the
        divergent decisions are known, so runs are contiguous in the divergent
        subsequence and ``n_decisions`` equals ``n_divergent``.
        """
        timeline = tuple(
            sorted(
                set(decision_ids) if decision_ids is not None else self._ordered_ids,
                key=lambda decision_id: (decision_stamp(decision_id), decision_id),
            )
        )
        if not timeline:
            return ()
        timeline_list = list(timeline)
        flags = self._indicator(timeline_list)
        splits = self._adwin_splits(flags, delta=delta)
        split_set = set(splits)

        runs: List[Tuple[int, int]] = []
        start: Optional[int] = None
        for index, flag in enumerate(flags):
            if flag and start is None:
                start = index
            elif not flag and start is not None:
                runs.append((start, index - 1))
                start = None
        if start is not None:
            runs.append((start, len(flags) - 1))

        clusters: List[DivergenceCluster] = []
        for first, last in runs:
            segment = timeline_list[first : last + 1]
            classes: List[str] = []
            stages: List[str] = []
            for decision_id in segment:
                for divergence in self._grouped.get(decision_id, ()):
                    classes.append(divergence.diff_class)
                    stages.append(divergence.stage)
            # Split indices are timeline-absolute; the segment starts at `first`.
            split_inside = [
                index - first for index in sorted(split_set) if first <= index <= last
            ]
            split_ms = decision_stamp(segment[split_inside[0]]) if split_inside else None
            boundary, distance = self._nearest_boundary(decision_stamp(segment[0]))
            clusters.append(
                DivergenceCluster(
                    start_decision=segment[0],
                    end_decision=segment[-1],
                    start_ms=decision_stamp(segment[0]),
                    end_ms=decision_stamp(segment[-1]),
                    n_decisions=len(segment),
                    n_divergent=sum(
                        1
                        for decision_id in segment
                        if decision_id in self._grouped
                        or decision_id in self.report.missing_in_paper
                        or decision_id in self.report.missing_in_replay
                    ),
                    dominant_class=_dominant(classes),
                    dominant_stage=_dominant(stages),
                    adwin_flag=bool(split_inside),
                    adwin_split_ms=split_ms,
                    boundary_kind=boundary.kind if boundary else None,
                    boundary_ms=boundary.timestamp_ms if boundary else None,
                    boundary_distance_ms=distance,
                    classes=tuple(sorted(set(classes))),
                )
            )
        return tuple(clusters)

    # ----------------------------------------------------------------- summary
    def summary(self, *, delta: float = 0.002) -> Dict[str, Any]:
        first = self.first_divergence()
        first_chain = self.chain(first.decision_id) if first else None
        clusters = self.clusters(delta=delta)
        by_class = self.report.by_class()
        return {
            "all_exact": self.report.all_exact,
            "total_decisions": self.total_decisions,
            "n_divergent_decisions": len(self._ordered_ids),
            "divergence_ratio": (
                len(self._ordered_ids) / self.total_decisions
                if self.total_decisions
                else 0.0
            ),
            "first_divergence": first.as_dict() if first else None,
            "first_divergence_explanation": (
                first_chain.explanation if first_chain else None
            ),
            "classes": by_class,
            "n_classes": len(by_class),
            "stages": self.stage_counts(),
            "clusters": [cluster.as_dict() for cluster in clusters],
            "n_clusters": len(clusters),
            "boundaries": [boundary.as_dict() for boundary in self.boundaries],
        }


def _dominant(values: Sequence[str]) -> str:
    if not values:
        return ""
    counts: Dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return max(sorted(counts), key=lambda value: counts[value])


__all__ = [
    "Boundary",
    "CausalChain",
    "Divergence",
    "DivergenceCluster",
    "LEVEL_OF_STAGE",
    "ParityInvestigator",
    "STAGE_OF_LEVEL",
]
