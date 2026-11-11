"""Time-based purged splits. Reuses Phase 11 purge/embargo helpers.

No random shuffle. No invented 70/30. Caller must supply explicit cut or windows.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

from validation.semantics import DEFAULT_EMBARGO_MS, PURGE_MS, embargo_until_ms, purge_until_ms


@dataclass(frozen=True)
class TimeSplit:
    cut_ms: float
    train_anchors_ms: Tuple[float, ...]
    test_anchors_ms: Tuple[float, ...]
    purged_gap_ms: Tuple[float, ...]
    purge_ms: int
    embargo_ms: int

    @property
    def train_end_exclusive_ms(self) -> float:
        return float(self.cut_ms)


def split_at_cut(
    anchors_ms: Sequence[float],
    cut_ms: float,
    *,
    purge_ms: int = PURGE_MS,
    embargo_ms: int = DEFAULT_EMBARGO_MS,
) -> TimeSplit:
    """
    Train: purge_until(anchor) <= cut.
    Test:  anchor >= embargo_until(cut).
    Anchors in the purge/embargo gap are neither train nor test.
    """
    ordered = sorted(float(a) for a in anchors_ms)
    cut = float(cut_ms)
    test_start = embargo_until_ms(cut, embargo_ms)
    train: List[float] = []
    test: List[float] = []
    gap: List[float] = []
    for a in ordered:
        in_train = purge_until_ms(a, purge_ms) <= cut
        in_test = a >= test_start
        if in_train:
            train.append(a)
        elif in_test:
            test.append(a)
        else:
            gap.append(a)
    return TimeSplit(
        cut_ms=cut,
        train_anchors_ms=tuple(train),
        test_anchors_ms=tuple(test),
        purged_gap_ms=tuple(gap),
        purge_ms=int(purge_ms),
        embargo_ms=int(embargo_ms),
    )


def expanding_splits(
    anchors_ms: Sequence[float],
    *,
    train_min_ms: float,
    test_ms: float,
    step_ms: float,
    purge_ms: int = PURGE_MS,
    embargo_ms: int = DEFAULT_EMBARGO_MS,
) -> Tuple[TimeSplit, ...]:
    """
    Expanding walk-forward. All window lengths are caller-supplied.
    Does not default 70/30 or any other percentage.
    """
    if train_min_ms <= 0 or test_ms <= 0 or step_ms <= 0:
        raise ValueError("train_min_ms, test_ms, and step_ms must be positive and explicit")
    ordered = sorted(float(a) for a in anchors_ms)
    if len(ordered) < 2:
        return ()
    first, last = ordered[0], ordered[-1]
    out: List[TimeSplit] = []
    cut = first + float(train_min_ms)
    while cut + float(test_ms) <= last + 1e-9:
        sp = split_at_cut(ordered, cut, purge_ms=purge_ms, embargo_ms=embargo_ms)
        test_cap = cut + float(test_ms)
        test = tuple(a for a in sp.test_anchors_ms if a < test_cap)
        if sp.train_anchors_ms and test:
            out.append(
                TimeSplit(
                    cut_ms=sp.cut_ms,
                    train_anchors_ms=sp.train_anchors_ms,
                    test_anchors_ms=test,
                    purged_gap_ms=sp.purged_gap_ms,
                    purge_ms=sp.purge_ms,
                    embargo_ms=sp.embargo_ms,
                )
            )
        cut += float(step_ms)
    return tuple(out)


def assert_no_shuffle(before: Iterable[float], after: Sequence[float]) -> None:
    if list(after) != sorted(before):
        raise AssertionError("split input must remain time-ordered; shuffle is forbidden")
