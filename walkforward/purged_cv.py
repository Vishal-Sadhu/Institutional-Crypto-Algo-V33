"""Phase 6 — purged cross-validation, embargo and train-only preprocessing.

Three invariants, each enforced structurally rather than by convention:

1. **Purge.** A training sample is dropped when its *label horizon* overlaps the
   test period. The overlap test uses the label's resolve time
   (``decision + horizon + settle``) against the test start, so a label that is
   still resolving when the test begins can never leak into training.
2. **Embargo.** After the test period ends, a documented embargo band is
   excluded from the next training block, so post-test information cannot
   re-enter through a neighbouring label.
3. **Train-only fitting.** Scalers are fitted on training rows only. `fit_scaler`
   refuses to accept a frame that contains any test timestamp, so a caller
   cannot accidentally pass the whole dataset.

Nothing here shuffles. `assert_chronological` is called on every split.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from labels.label_manifest import FINALIZE_DELAY_MS
from validation.semantics import DEFAULT_EMBARGO_MS, PURGE_MS


class LeakageError(AssertionError):
    """Raised when a split or fit would leak future information."""


# ── Sample ───────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Sample:
    """One decision anchor with its label resolve time."""

    ts_ms: int
    resolve_ms: int
    payload: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.resolve_ms < self.ts_ms:
            raise LeakageError("resolve_ms cannot precede ts_ms")


def make_samples(
    anchors_ms: Sequence[int],
    *,
    horizon_ms: int = int(FINALIZE_DELAY_MS),
    payloads: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Sample]:
    """Build samples whose resolve time is the full label finalize delay."""
    out: List[Sample] = []
    for i, ts in enumerate(anchors_ms):
        payload = payloads[i] if payloads is not None else {}
        out.append(Sample(int(ts), int(ts) + int(horizon_ms), dict(payload)))
    return out


def assert_chronological(values: Sequence[int], what: str = "split") -> None:
    """A split must be strictly increasing in time. Shuffle is forbidden."""
    vals = list(values)
    if any(b <= a for a, b in zip(vals, vals[1:])):
        raise LeakageError(f"{what} is not strictly chronological; shuffle is forbidden")


# ── Split geometry ───────────────────────────────────────────────────────────
@dataclass(frozen=True)
class PurgedSplit:
    """One train/validation/test triple with its purge and embargo bands."""

    fold: int
    train_idx: Tuple[int, ...]
    val_idx: Tuple[int, ...]
    test_idx: Tuple[int, ...]
    train_start_ms: int
    train_end_ms: int
    val_start_ms: int
    val_end_ms: int
    test_start_ms: int
    test_end_ms: int
    purge_ms: int
    embargo_ms: int
    purged_train: int
    purged_val: int
    embargoed: int

    @property
    def n_train(self) -> int:
        return len(self.train_idx)

    @property
    def n_val(self) -> int:
        return len(self.val_idx)

    @property
    def n_test(self) -> int:
        return len(self.test_idx)

    def as_row(self) -> dict:
        return {
            "fold": self.fold,
            "n_train": self.n_train,
            "n_val": self.n_val,
            "n_test": self.n_test,
            "train_start_ms": self.train_start_ms,
            "train_end_ms": self.train_end_ms,
            "val_start_ms": self.val_start_ms,
            "val_end_ms": self.val_end_ms,
            "test_start_ms": self.test_start_ms,
            "test_end_ms": self.test_end_ms,
            "purge_ms": self.purge_ms,
            "embargo_ms": self.embargo_ms,
            "purged_train": self.purged_train,
            "purged_val": self.purged_val,
            "embargoed": self.embargoed,
        }


def _purge_mask(
    samples: Sequence[Sample], start_ms: int, end_ms: int, purge_ms: int
) -> Tuple[List[int], int]:
    """Indices inside [start, end) whose label resolves before `end_ms - purge`.

    A sample is kept only when its resolve time is strictly before the purge
    boundary, i.e. its label is fully known before the protected period starts.
    """
    keep: List[int] = []
    dropped = 0
    boundary = int(end_ms) - int(purge_ms)
    for i, s in enumerate(samples):
        if not (int(start_ms) <= s.ts_ms < int(end_ms)):
            continue
        if s.resolve_ms < boundary:
            keep.append(i)
        else:
            dropped += 1
    return keep, dropped


def purged_walk_forward(
    samples: Sequence[Sample],
    *,
    train_ms: int,
    val_ms: int,
    test_ms: int,
    step_ms: Optional[int] = None,
    purge_ms: int = PURGE_MS,
    embargo_ms: int = DEFAULT_EMBARGO_MS,
    max_folds: Optional[int] = None,
) -> List[PurgedSplit]:
    """Roll train → validation → test forward strictly in chronological order.

    All window lengths are caller-supplied and explicit; there is no implicit
    70/30 and no randomisation. Each fold advances by ``step_ms`` (default: the
    test length), so the test blocks tile the series without overlap.
    """
    if train_ms <= 0 or val_ms <= 0 or test_ms <= 0:
        raise ValueError("train_ms, val_ms and test_ms must be positive and explicit")
    if purge_ms < 0 or embargo_ms < 0:
        raise ValueError("purge_ms and embargo_ms cannot be negative")
    ordered = sorted(samples, key=lambda s: s.ts_ms)
    if not ordered:
        return []
    assert_chronological([s.ts_ms for s in ordered], "samples")

    step = int(step_ms if step_ms is not None else test_ms)
    if step <= 0:
        raise ValueError("step_ms must be positive")

    first = ordered[0].ts_ms
    last = ordered[-1].ts_ms
    folds: List[PurgedSplit] = []
    fold = 0
    train_start = first
    while True:
        train_end = train_start + int(train_ms)
        val_start = train_end
        val_end = val_start + int(val_ms)
        test_start = val_end + int(embargo_ms)
        test_end = test_start + int(test_ms)
        if test_end > last + 1:
            break

        train_idx, purged_train = _purge_mask(ordered, train_start, train_end, purge_ms)
        val_idx, purged_val = _purge_mask(ordered, val_start, val_end, purge_ms)
        # Embargo: samples in [val_end, test_start) are excluded from everything.
        embargoed = sum(
            1 for s in ordered if val_end <= s.ts_ms < test_start
        )
        test_idx = [i for i, s in enumerate(ordered) if test_start <= s.ts_ms < test_end]

        if train_idx and val_idx and test_idx:
            tr_ts = [ordered[i].ts_ms for i in train_idx]
            va_ts = [ordered[i].ts_ms for i in val_idx]
            te_ts = [ordered[i].ts_ms for i in test_idx]
            assert_chronological(tr_ts, f"fold {fold} train")
            assert_chronological(va_ts, f"fold {fold} val")
            assert_chronological(te_ts, f"fold {fold} test")
            if max(tr_ts) >= min(va_ts):
                raise LeakageError(f"fold {fold}: train overlaps validation")
            if max(va_ts) >= min(te_ts):
                raise LeakageError(f"fold {fold}: validation overlaps test")
            folds.append(
                PurgedSplit(
                    fold=fold,
                    train_idx=tuple(train_idx),
                    val_idx=tuple(val_idx),
                    test_idx=tuple(test_idx),
                    train_start_ms=tr_ts[0],
                    train_end_ms=tr_ts[-1],
                    val_start_ms=va_ts[0],
                    val_end_ms=va_ts[-1],
                    test_start_ms=te_ts[0],
                    test_end_ms=te_ts[-1],
                    purge_ms=int(purge_ms),
                    embargo_ms=int(embargo_ms),
                    purged_train=purged_train,
                    purged_val=purged_val,
                    embargoed=embargoed,
                )
            )
            fold += 1
            if max_folds is not None and fold >= int(max_folds):
                break
        train_start += step
    return folds


def purged_kfold(
    samples: Sequence[Sample],
    *,
    n_splits: int = 5,
    purge_ms: int = PURGE_MS,
    embargo_ms: int = DEFAULT_EMBARGO_MS,
) -> List[PurgedSplit]:
    """Contiguous purged K-fold, used by CSCV/PBO.

    Blocks are contiguous in time (never shuffled); each block in turn becomes
    the test block and the rest becomes train, with purge and embargo applied at
    both boundaries.
    """
    if n_splits < 2:
        raise ValueError("n_splits must be >= 2")
    ordered = sorted(samples, key=lambda s: s.ts_ms)
    if len(ordered) < n_splits:
        return []
    assert_chronological([s.ts_ms for s in ordered], "samples")

    n = len(ordered)
    bounds = [int(round(i * n / n_splits)) for i in range(n_splits + 1)]
    out: List[PurgedSplit] = []
    for k in range(n_splits):
        lo, hi = bounds[k], bounds[k + 1]
        if hi <= lo:
            continue
        test_slice = ordered[lo:hi]
        test_start, test_end = test_slice[0].ts_ms, test_slice[-1].ts_ms
        train_idx: List[int] = []
        purged = 0
        embargoed = 0
        for i, s in enumerate(ordered):
            if lo <= i < hi:
                continue
            # Embargo bands immediately around the test block.
            if test_start - int(embargo_ms) <= s.ts_ms <= test_end + int(embargo_ms):
                embargoed += 1
                continue
            # Purge: a label that resolves into the test block is contaminated.
            if s.ts_ms < test_start:
                if s.resolve_ms + int(purge_ms) > test_start:
                    purged += 1
                    continue
            else:
                # After the test: purge labels that resolve back across it.
                if s.ts_ms - int(purge_ms) < test_end:
                    purged += 1
                    continue
            train_idx.append(i)
        test_idx = list(range(lo, hi))
        if not train_idx:
            continue
        out.append(
            PurgedSplit(
                fold=k,
                train_idx=tuple(train_idx),
                val_idx=(),
                test_idx=tuple(test_idx),
                train_start_ms=ordered[train_idx[0]].ts_ms,
                train_end_ms=ordered[train_idx[-1]].ts_ms,
                val_start_ms=0,
                val_end_ms=0,
                test_start_ms=test_start,
                test_end_ms=test_end,
                purge_ms=int(purge_ms),
                embargo_ms=int(embargo_ms),
                purged_train=purged,
                purged_val=0,
                embargoed=embargoed,
            )
        )
    return out


# ── Train-only preprocessing ─────────────────────────────────────────────────
@dataclass(frozen=True)
class FittedScaler:
    """A scaler fitted on training rows only, with the fit provenance kept."""

    kind: str
    center: float
    scale: float
    n_fit: int
    fit_start_ms: int
    fit_end_ms: int

    def transform(self, values: Iterable[float]) -> np.ndarray:
        arr = np.asarray(list(values), dtype=float)
        if self.scale <= 0 or not np.isfinite(self.scale):
            return np.zeros_like(arr)
        return (arr - self.center) / self.scale

    def as_row(self) -> dict:
        return {
            "kind": self.kind,
            "center": round(float(self.center), 10),
            "scale": round(float(self.scale), 10),
            "n_fit": self.n_fit,
            "fit_start_ms": self.fit_start_ms,
            "fit_end_ms": self.fit_end_ms,
        }


def fit_scaler(
    values: Sequence[float],
    timestamps_ms: Sequence[int],
    *,
    train_end_ms: int,
    kind: str = "robust_z",
    min_obs: int = 2,
) -> FittedScaler:
    """Fit a robust z-score using ONLY rows strictly before `train_end_ms`.

    Passing any timestamp at or after `train_end_ms` raises `LeakageError`, so a
    caller cannot hand in the full frame and quietly fit on test data.
    """
    if len(values) != len(timestamps_ms):
        raise ValueError("values and timestamps_ms must be the same length")
    leak = [t for t in timestamps_ms if int(t) >= int(train_end_ms)]
    if leak:
        raise LeakageError(
            f"scaler fit received {len(leak)} timestamp(s) at/after train_end_ms"
        )
    arr = np.asarray(list(values), dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size < min_obs:
        return FittedScaler(kind, 0.0, 0.0, int(arr.size), 0, 0)
    if kind == "robust_z":
        center = float(np.median(arr))
        mad = float(np.median(np.abs(arr - center)))
        scale = 1.4826 * mad
        if scale <= 0:
            scale = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
    elif kind == "z":
        center = float(np.mean(arr))
        scale = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
    elif kind == "quantile":
        center = float(np.median(arr))
        lo, hi = float(np.percentile(arr, 5)), float(np.percentile(arr, 95))
        scale = (hi - lo) / 2.0
    else:
        raise ValueError(f"unknown scaler kind {kind!r}")
    ts = [int(t) for t in timestamps_ms]
    return FittedScaler(
        kind=kind,
        center=center,
        scale=scale,
        n_fit=int(arr.size),
        fit_start_ms=min(ts) if ts else 0,
        fit_end_ms=max(ts) if ts else 0,
    )


def verify_no_overlap(
    train_ts: Sequence[int], test_ts: Sequence[int], what: str = "split"
) -> None:
    """Hard check that no training timestamp reaches into the test block."""
    if not train_ts or not test_ts:
        return
    if max(train_ts) >= min(test_ts):
        raise LeakageError(
            f"{what}: train max {max(train_ts)} >= test min {min(test_ts)}"
        )


def verify_purge(
    samples: Sequence[Sample],
    split: PurgedSplit,
    *,
    purge_ms: int,
) -> None:
    """Every train label must resolve before the protected period begins."""
    test_start = split.test_start_ms
    bad = [
        samples[i].ts_ms
        for i in split.train_idx
        if samples[i].resolve_ms >= test_start - int(purge_ms)
    ]
    if bad:
        raise LeakageError(
            f"fold {split.fold}: {len(bad)} train label(s) resolve into the test block"
        )
