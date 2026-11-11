"""Phase 3 — automated feature auditor (6 questions) and regime review.

Question 1 — exact meaning: a non-placeholder definition must exist.
Question 2 — unit: a declared, non-empty unit must exist.
Question 3 — knowable timestamp: event and receive times must be at or before
             the decision; nothing from the future may be used.
Question 4 — missingness: missing values must classify INVALID/NO_TRADE; a
             zero-fill policy is rejected because it invents a value.
Question 5 — incremental information: mutual information and rank IC against
             forward returns; a constant feature carries none.
Question 6 — adversarial injection: a unit-multiplier error and a timestamp
             shift must both be detected by the auditor's own checks.

Regime review fits a Gaussian HMM on volatility/liquidity and segments the
volatility series with ruptures, then reports per-regime feature distributions.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import polars as pl

QUESTIONS: Tuple[str, ...] = (
    "meaning",
    "unit",
    "timestamp",
    "missingness",
    "incremental",
    "adversarial",
)

_PLACEHOLDER_DEFINITIONS = ("tbd", "todo", "unknown", "n/a", "na", "fixme", "?", "")
_ZERO_FILL_POLICIES = ("ZERO", "ZERO_FILL", "FILL_ZERO", "FILLNA_ZERO")
_ALLOWED_MISSING_POLICIES = ("INVALID", "NO_TRADE", "DROP", "QUARANTINE")


@dataclass(frozen=True)
class AuditQuestion:
    question: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class FeatureAudit:
    feature_name: str
    questions: Tuple[AuditQuestion, ...]
    incremental: Dict[str, Any]
    injection: Dict[str, Any]
    status: str

    @property
    def passed_count(self) -> int:
        return sum(1 for q in self.questions if q.passed)

    def question(self, name: str) -> AuditQuestion:
        for q in self.questions:
            if q.question == name:
                return q
        raise KeyError(name)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "feature_name": self.feature_name,
            "status": self.status,
            "passed_count": self.passed_count,
            "questions": {q.question: {"passed": q.passed, "detail": q.detail} for q in self.questions},
            "incremental": self.incremental,
            "injection": self.injection,
        }


@dataclass(frozen=True)
class RegimeReview:
    status: str
    states: List[int]
    regime_stats: Dict[str, Dict[int, Dict[str, float]]]
    changepoints: List[int]
    hmm_log_likelihood: Optional[float] = None
    transition_matrix: Optional[List[List[float]]] = None
    reason: str = ""


def _clean_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


class FeatureAuditor:
    def __init__(
        self,
        *,
        min_abs_rank_ic: float = 0.05,
        min_mutual_information: float = 0.01,
        significance_alpha: float = 0.05,
    ) -> None:
        self.min_abs_rank_ic = float(min_abs_rank_ic)
        self.min_mutual_information = float(min_mutual_information)
        self.significance_alpha = float(significance_alpha)

    # ── Main audit ────────────────────────────────────────────────────────────
    def audit(
        self,
        *,
        feature_name: str,
        values: Sequence[Optional[float]],
        forward_returns: Sequence[Optional[float]],
        definition: str,
        unit: str,
        event_timestamps: Sequence[int],
        receive_timestamps: Sequence[int],
        decision_timestamp: int,
        missing_policy: str = "INVALID",
        sanity_bounds: Tuple[float, float] = (-1e12, 1e12),
        unit_multiplier: float = 1_000.0,
        timestamp_shift_ms: int = 60_000,
    ) -> FeatureAudit:
        if not (len(values) == len(forward_returns) == len(event_timestamps) == len(receive_timestamps)):
            raise ValueError("values, forward_returns and timestamps must have equal length")

        questions: List[AuditQuestion] = []
        questions.append(self._meaning(definition))
        questions.append(self._unit(unit))
        questions.append(self._timestamp(event_timestamps, receive_timestamps, decision_timestamp))
        questions.append(self._missingness(values, missing_policy))
        incremental = self._incremental(values, forward_returns)
        questions.append(
            AuditQuestion(
                "incremental",
                incremental["passed"],
                f"rank_ic={incremental['rank_ic']:.4f} mi={incremental['mutual_information']:.4f}",
            )
        )
        injection = self._adversarial(
            values,
            event_timestamps,
            decision_timestamp,
            sanity_bounds=sanity_bounds,
            unit_multiplier=unit_multiplier,
            timestamp_shift_ms=timestamp_shift_ms,
        )
        questions.append(
            AuditQuestion(
                "adversarial",
                injection["unit_multiplier_detected"] and injection["timestamp_shift_detected"],
                f"unit={injection['unit_multiplier_detected']} shift={injection['timestamp_shift_detected']}",
            )
        )
        status = "PASS" if all(q.passed for q in questions) else "FAIL"
        return FeatureAudit(
            feature_name=feature_name,
            questions=tuple(questions),
            incremental=incremental,
            injection=injection,
            status=status,
        )

    # ── Question implementations ──────────────────────────────────────────────
    @staticmethod
    def _meaning(definition: str) -> AuditQuestion:
        text = (definition or "").strip()
        ok = len(text) >= 8 and text.lower() not in _PLACEHOLDER_DEFINITIONS
        return AuditQuestion("meaning", ok, f"definition={text[:80]!r}")

    @staticmethod
    def _unit(unit: str) -> AuditQuestion:
        text = (unit or "").strip()
        ok = bool(text) and text.lower() not in ("unknown", "n/a", "none", "?")
        return AuditQuestion("unit", ok, f"unit={text!r}")

    @staticmethod
    def _timestamp(
        event_timestamps: Sequence[int],
        receive_timestamps: Sequence[int],
        decision_timestamp: int,
    ) -> AuditQuestion:
        future_events = sum(1 for ts in event_timestamps if int(ts) > int(decision_timestamp))
        unknown_receipts = sum(
            1
            for event, receive in zip(event_timestamps, receive_timestamps)
            if int(receive) > int(decision_timestamp) or int(receive) < int(event)
        )
        ok = future_events == 0 and unknown_receipts == 0
        return AuditQuestion(
            "timestamp",
            ok,
            f"future_events={future_events} not_knowable={unknown_receipts}",
        )

    @staticmethod
    def _missingness(values: Sequence[Optional[float]], missing_policy: str) -> AuditQuestion:
        missing = sum(1 for v in values if _clean_float(v) is None)
        policy = (missing_policy or "").upper()
        if missing == 0:
            return AuditQuestion("missingness", True, "no_missing_values")
        ok = policy in _ALLOWED_MISSING_POLICIES and policy not in _ZERO_FILL_POLICIES
        return AuditQuestion(
            "missingness",
            ok,
            f"missing={missing} policy={policy or 'UNSET'} (zero-fill invents values)",
        )

    def _incremental(
        self,
        values: Sequence[Optional[float]],
        forward_returns: Sequence[Optional[float]],
    ) -> Dict[str, Any]:
        pairs = [
            (v, r)
            for v, r in zip(values, forward_returns)
            if _clean_float(v) is not None and _clean_float(r) is not None
        ]
        out: Dict[str, Any] = {
            "rank_ic": 0.0,
            "mutual_information": 0.0,
            "n_obs": len(pairs),
            "p_value": None,
            "passed": False,
        }
        if len(pairs) < 8:
            out["reason"] = "INSUFFICIENT_OBSERVATIONS"
            return out
        x = np.asarray([p[0] for p in pairs], dtype=float)
        y = np.asarray([p[1] for p in pairs], dtype=float)
        if float(np.std(x)) == 0.0 or float(np.std(y)) == 0.0:
            out["reason"] = "ZERO_VARIANCE"
            return out
        try:
            from scipy.stats import spearmanr

            rho, p_value = spearmanr(x, y)
            out["rank_ic"] = float(rho) if math.isfinite(float(rho)) else 0.0
            out["p_value"] = float(p_value) if math.isfinite(float(p_value)) else None
        except Exception as exc:  # pragma: no cover
            out["rank_ic_error"] = f"{type(exc).__name__}: {exc}"
        try:
            from sklearn.feature_selection import mutual_info_regression

            mi = mutual_info_regression(x.reshape(-1, 1), y, random_state=0)
            out["mutual_information"] = float(mi[0])
        except Exception as exc:  # pragma: no cover
            out["mi_error"] = f"{type(exc).__name__}: {exc}"
        out["passed"] = (
            abs(out["rank_ic"]) >= self.min_abs_rank_ic
            or out["mutual_information"] >= self.min_mutual_information
        )
        return out

    @staticmethod
    def _adversarial(
        values: Sequence[Optional[float]],
        event_timestamps: Sequence[int],
        decision_timestamp: int,
        *,
        sanity_bounds: Tuple[float, float],
        unit_multiplier: float,
        timestamp_shift_ms: int,
    ) -> Dict[str, Any]:
        clean = np.asarray([v for v in (_clean_float(x) for x in values) if v is not None], dtype=float)
        bound = max(abs(float(sanity_bounds[0])), abs(float(sanity_bounds[1])))
        if clean.size == 0:
            unit_detected = True
            sample_median = 0.0
            injected_median = 0.0
        else:
            sample_median = float(np.median(np.abs(clean)))
            injected_median = float(np.median(np.abs(clean * float(unit_multiplier))))
            unit_detected = injected_median > bound or sample_median == 0.0
        shifted = [int(ts) + int(timestamp_shift_ms) for ts in event_timestamps]
        timestamp_detected = any(ts > int(decision_timestamp) for ts in shifted)
        return {
            "sample_median_abs": sample_median,
            "injected_median_abs": injected_median,
            "magnitude_bound": bound,
            "unit_multiplier": float(unit_multiplier),
            "timestamp_shift_ms": int(timestamp_shift_ms),
            "unit_multiplier_detected": bool(unit_detected),
            "timestamp_shift_detected": bool(timestamp_detected),
        }

    # ── Regime review ─────────────────────────────────────────────────────────
    def regime_review(
        self,
        frame: pl.DataFrame,
        *,
        volatility_column: str,
        liquidity_column: str,
        feature_columns: Sequence[str],
        n_states: int = 3,
        seed: int = 7,
        pelt_penalty: Optional[float] = None,
    ) -> RegimeReview:
        required = {"timestamp", volatility_column, liquidity_column, *feature_columns}
        missing = required - set(frame.columns)
        if missing:
            return RegimeReview("FAIL", [], {}, [], reason=f"MISSING_COLUMNS={sorted(missing)}")
        if frame.height < max(20, n_states * 5):
            return RegimeReview("FAIL", [], {}, [], reason="INSUFFICIENT_OBSERVATIONS")

        ordered = frame.sort("timestamp")
        vol = ordered[volatility_column].to_numpy().astype(float)
        liq = ordered[liquidity_column].to_numpy().astype(float)
        if not (np.all(np.isfinite(vol)) and np.all(np.isfinite(liq))):
            return RegimeReview("FAIL", [], {}, [], reason="NON_FINITE_REGIME_INPUTS")
        features = np.column_stack([vol, liq])
        if np.std(features, axis=0).min() == 0:
            return RegimeReview("FAIL", [], {}, [], reason="ZERO_VARIANCE_REGIME_INPUTS")
        scaled = (features - features.mean(axis=0)) / features.std(axis=0)

        try:
            from hmmlearn.hmm import GaussianHMM

            model = GaussianHMM(
                n_components=int(n_states),
                covariance_type="diag",
                n_iter=200,
                random_state=int(seed),
                tol=1e-4,
            )
            model.fit(scaled)
            states = [int(s) for s in model.predict(scaled)]
            log_likelihood = float(model.score(scaled))
            transition = [[float(x) for x in row] for row in model.transmat_]
        except Exception as exc:  # pragma: no cover - dependency/edge case
            return RegimeReview("FAIL", [], {}, [], reason=f"HMM_FAILED: {type(exc).__name__}: {exc}")

        changepoints: List[int] = []
        try:
            import ruptures as rpt

            penalty = float(pelt_penalty) if pelt_penalty is not None else float(np.log(len(vol)) * np.var(vol))
            penalty = max(penalty, 1e-9)
            algo = rpt.Pelt(model="l2", min_size=max(5, len(vol) // 50)).fit(vol)
            changepoints = [int(cp) for cp in algo.predict(pen=penalty) if cp < len(vol)]
        except Exception as exc:  # pragma: no cover - dependency/edge case
            changepoints = []

        regime_stats: Dict[str, Dict[int, Dict[str, float]]] = {}
        states_array = np.asarray(states)
        for column in feature_columns:
            series = ordered[column].to_numpy().astype(float)
            per_state: Dict[int, Dict[str, float]] = {}
            for state in range(int(n_states)):
                mask = states_array == state
                count = int(mask.sum())
                if count == 0:
                    per_state[state] = {"mean": 0.0, "std": 0.0, "count": 0}
                else:
                    per_state[state] = {
                        "mean": float(np.mean(series[mask])),
                        "std": float(np.std(series[mask])),
                        "count": count,
                    }
            regime_stats[column] = per_state

        return RegimeReview(
            status="PASS",
            states=states,
            regime_stats=regime_stats,
            changepoints=changepoints,
            hmm_log_likelihood=log_likelihood,
            transition_matrix=transition,
        )
