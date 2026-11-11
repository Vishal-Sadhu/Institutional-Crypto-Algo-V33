"""Train-window-only transforms. No full-sample fit. No clipping thresholds.

Default for this phase: IdentityTransform (trees do not require scaling).
TrainOnlyCenter exists only to prove val/test cannot leak into fit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Mapping, Sequence

from ml.loader import CausalRow


class TransformNotFitted(RuntimeError):
    pass


def _keys(rows: Sequence[CausalRow]) -> List[str]:
    if not rows:
        return []
    return [k for k, _ in rows[0].features]


class IdentityTransform:
    def __init__(self) -> None:
        self.fitted = False
        self.n_fit = 0

    def fit(self, rows: Sequence[CausalRow]) -> "IdentityTransform":
        self.fitted = True
        self.n_fit = len(rows)
        return self

    def transform(self, rows: Sequence[CausalRow]) -> List[CausalRow]:
        if not self.fitted:
            raise TransformNotFitted("IDENTITY_TRANSFORM_NOT_FITTED")
        return list(rows)


@dataclass
class TrainOnlyCenter:
    """Subtract per-feature train mean. Missing stays missing (row already joined)."""
    means: Dict[str, float] = field(default_factory=dict)
    fitted: bool = False
    n_fit: int = 0

    def fit(self, rows: Sequence[CausalRow]) -> "TrainOnlyCenter":
        acc: Dict[str, List[float]] = {}
        for row in rows:
            for k, v in row.features:
                acc.setdefault(k, []).append(float(v))
        self.means = {k: (sum(vs) / len(vs) if vs else 0.0) for k, vs in acc.items()}
        self.fitted = True
        self.n_fit = len(rows)
        return self

    def transform(self, rows: Sequence[CausalRow]) -> List[CausalRow]:
        if not self.fitted:
            raise TransformNotFitted("TRAIN_ONLY_CENTER_NOT_FITTED")
        out: List[CausalRow] = []
        for row in rows:
            feats = tuple((k, float(v) - self.means[k]) for k, v in row.features if k in self.means)
            out.append(
                CausalRow(
                    underlying=row.underlying,
                    label_ts_ms=row.label_ts_ms,
                    horizon_ms=row.horizon_ms,
                    return_bps=row.return_bps,
                    label_status=row.label_status,
                    features=feats,
                    feature_join=row.feature_join,
                )
            )
        return out


def fit_transform_split(
    train: Sequence[CausalRow],
    other: Sequence[CausalRow],
    transform: IdentityTransform | TrainOnlyCenter,
) -> tuple[list[CausalRow], list[CausalRow]]:
    transform.fit(train)
    return transform.transform(train), transform.transform(other)
