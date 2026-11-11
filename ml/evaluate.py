"""Model vs strategy metric catalogs and challenger-vs-incumbent plan.

Does not compute Sharpe from predictions. Does not train. Does not write journals.
Reuses validation.stats.pearson_ic when predictions exist (not this phase).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence

from ml.contracts import (
    CHALLENGER_CSV_REUSE,
    DECISION_INFLUENCE,
    INCUMBENT_ALIGN,
    ML_SHADOW_JOURNAL,
    MODEL_METRICS,
    REGIME_STATUS,
    STRATEGY_METRICS_BLOCKED,
)
from ml.loader import CausalRow
from validation.stats import ValidationSample, pearson_ic


@dataclass(frozen=True)
class MetricSpec:
    name: str
    family: str  # MODEL | STRATEGY
    available_now: bool
    requires: str


MODEL_METRIC_SPECS: tuple[MetricSpec, ...] = (
    MetricSpec("pearson_ic", "MODEL", True, "validation.stats.pearson_ic on (pred, return_bps)"),
    MetricSpec("mae", "MODEL", True, "mean |pred-y|; implement at first trained run"),
    MetricSpec("rmse", "MODEL", True, "sqrt mean (pred-y)^2; implement at first trained run"),
    MetricSpec("directional_hit_rate", "MODEL", True, "sign(pred)==sign(y) excluding zeros"),
    MetricSpec("stability_by_time_block", "MODEL", True, "block IC; block length caller-supplied"),
    MetricSpec("stability_by_symbol", "MODEL", True, "per underlying"),
    MetricSpec("stability_by_horizon", "MODEL", True, "per HORIZONS_MS"),
    MetricSpec("rank_ic", "MODEL", False, "not mandated; add only if linear IC is insufficient"),
    MetricSpec("shap", "MODEL", False, "dependency not justified this phase"),
)

STRATEGY_METRIC_SPECS: tuple[MetricSpec, ...] = tuple(
    MetricSpec(n, "STRATEGY", False, STRATEGY_METRICS_BLOCKED)
    for n in (
        "expectancy", "sharpe", "drawdown", "turnover", "cost_sensitivity",
        "mae_mfe", "hit_rate_trades", "slippage_impact",
    )
)


def predictions_to_samples(
    rows: Sequence[CausalRow],
    preds: Mapping[int, float],
    *,
    feature_key: str = "ml_challenger_pred",
) -> List[ValidationSample]:
    """Build Phase 11 samples from already-joined rows + predictions. No fill."""
    out: List[ValidationSample] = []
    for i, row in enumerate(rows):
        if i not in preds:
            continue
        out.append(
            ValidationSample(
                anchor_ts_ms=row.label_ts_ms,
                horizon_ms=row.horizon_ms,
                signal=float(preds[i]),
                return_bps=row.return_bps,
                feature_key=feature_key,
            )
        )
    return out


def model_ic(rows: Sequence[CausalRow], preds: Mapping[int, float]) -> Optional[float]:
    return pearson_ic(predictions_to_samples(rows, preds))


@dataclass(frozen=True)
class ChallengerIncumbentPlan:
    same_timestamp_universe: str = "PAPER signal events; not 1s-grid score fill"
    same_symbol_universe: str = "DatasetSpec.underlyings"
    no_cherry_pick: str = "all JOINED+OK rows; drops recorded in DatasetManifest"
    missingness: str = "dropped, never filled to 0"
    incumbent_score: str = INCUMBENT_ALIGN
    challenger_prediction: str = "future model output; none this phase; status NOT_COMPUTED"
    horizon_aware: str = "separate spec per horizon_ms; no pooled mixed-h labels"
    decision_influence: str = DECISION_INFLUENCE
    incremental_ic: str = "only on signal-event universe after Mode B predictions exist"
    disagreement: str = "sign(pred) vs sign(incumbent-50) after alignment exists"
    shadow_journal: str = ML_SHADOW_JOURNAL
    do_not_reuse: str = CHALLENGER_CSV_REUSE
    regime: str = REGIME_STATUS

    def to_dict(self) -> Dict[str, Any]:
        return {
            "same_timestamp_universe": self.same_timestamp_universe,
            "same_symbol_universe": self.same_symbol_universe,
            "no_cherry_pick": self.no_cherry_pick,
            "missingness": self.missingness,
            "incumbent_score": self.incumbent_score,
            "challenger_prediction": self.challenger_prediction,
            "horizon_aware": self.horizon_aware,
            "decision_influence": self.decision_influence,
            "incremental_ic": self.incremental_ic,
            "disagreement": self.disagreement,
            "shadow_journal": self.shadow_journal,
            "do_not_reuse": self.do_not_reuse,
            "regime": self.regime,
            "model_metrics": list(MODEL_METRICS),
            "strategy_metrics": STRATEGY_METRICS_BLOCKED,
        }


ML_CHALLENGER_FIELDS: tuple[str, ...] = (
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "symbol", "horizon_ms", "model_version", "feature_manifest_hash",
    "label_hash", "prediction", "prediction_status",
    "incumbent_score", "incumbent_score_status", "difference",
    "regime_metadata", "pattern_state", "pattern_confidence", "ood_status",
    "status", "data_quality", "decision_influence", "fail_closed",
)

INTERPRETABILITY_PLAN: Dict[str, str] = {
    "linear": "coefficients on train-fit transform only",
    "permutation": "validation fold only; never full-sample",
    "tree_gain": "train-fit only; biased, secondary to permutation",
    "shap": "not added; dependency unjustified",
    "leakage": "no full-history importance",
}
