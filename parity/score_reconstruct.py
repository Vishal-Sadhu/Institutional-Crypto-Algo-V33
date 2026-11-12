"""Phase 5 — audit reconstruction of the institutional score from a ledger row.

The Phase 4 ledger records the final score and the five channel scores (rounded
to six decimals in the near-miss payload), but not the scorer's internal
``raw_score``, ``correlation_adjusted_score`` or ten weighted components.  Level 4
parity needs those, and the historical Phase 4 ledger has no live counterpart, so
this module rebuilds the ``ScoreInputs`` that the engine passed to the scorer and
re-runs the *unmodified* production scorer.

The reconstruction is a check, not a shortcut: ``verify_reconstruction`` measures
how closely the rebuilt score reproduces the recorded ``institutional_score``.
New ledgers also preserve the D-13 exposure state in the audit payload, at full
precision. Legacy ledgers without it predate D-13 and keep dealer unavailable.
The only lossy input is the six-decimal rounding of the channel scores, which
bounds the error well below the Level 4 model tolerance.
"""
from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Mapping, Optional

import polars as pl

from config.settings import get_settings
from parity.frames import component_json
from scoring.institutional_scorer import InstitutionalScorer, InstitutionalScore, ScoreInputs

#: Six decimals are all the near-miss payload keeps per channel score.
CHANNEL_ROUNDING = 1e-6
#: Level 4 tolerance when one side reconstructs from rounded components.
DEFAULT_MODEL_TOLERANCE = 1e-6

_CHANNELS = (
    "options_flow",
    "oi_funding",
    "market_structure",
    "order_flow",
    "footprint",
)

_COMPONENT_ATTRS = {
    "dealer_positioning": "component_dealer_positioning",
    "spot_perp_cvd": "component_spot_perp_cvd",
    "options_flow": "component_options_flow",
    "oi_funding": "component_oi_funding",
    "liquidity_liq": "component_liquidity_liq",
    "market_structure": "component_market_structure",
    "order_flow": "component_order_flow",
    "vanna_charm": "component_vanna_charm",
    "cross_exchange": "component_cross_exchange",
    "footprint": "component_footprint",
}

_LOGGER = logging.getLogger("scoring.institutional_scorer")


@dataclass(frozen=True)
class ReconstructedScore:
    institutional_score: float
    raw_score: float
    correlation_adjusted_score: float
    component_json: str
    component_available: Dict[str, bool]
    inputs: Dict[str, Any]

    @property
    def score(self) -> float:
        return self.institutional_score


def _state_reason(value: Optional[str]) -> str:
    """``EXECUTION_TRIGGER:<reason>;reference_only=...`` -> ``<reason>``."""
    text = str(value or "")
    _, _, tail = text.partition(":")
    return tail.split(";", 1)[0]


def _warmup_from_reasons(row: Mapping[str, Any]) -> bool:
    reasons = [str(row.get("primary_reason") or "")]
    reasons.extend(str(item) for item in (row.get("secondary_reasons") or []))
    return any(reason.split(":", 1)[0] == "FEATURE_WARMUP_INCOMPLETE" for reason in reasons)


def _channel_scores(row: Mapping[str, Any]) -> Dict[str, Optional[float]]:
    payload = json.loads(row.get("distance_to_trigger_json") or "{}")
    components = payload.get("components_at_threshold") or {}
    out: Dict[str, Optional[float]] = {}
    for channel in _CHANNELS:
        value = components.get(channel)
        out[channel] = None if value is None else float(value)
    return out


def reconstruct_inputs(row: Mapping[str, Any]) -> ScoreInputs:
    """Rebuild the exact ``ScoreInputs`` the engine fed to the scorer."""
    channels = _channel_scores(row)
    valid_scores = [channels[name] for name in _CHANNELS[1:] if channels[name] is not None]
    if channels["options_flow"] is not None:
        valid_scores.append(channels["options_flow"])

    if valid_scores:
        mean = sum(valid_scores) / len(valid_scores)
        bias = "BULLISH" if mean > 55.0 else ("BEARISH" if mean < 45.0 else "NEUTRAL")
        bull = sum(1 for score in valid_scores if score > 60.0)
        bear = sum(1 for score in valid_scores if score < 40.0)
        conflict = 100.0 if bull and bear else 0.0
    else:
        bias = "NEUTRAL"
        conflict = 0.0

    cvd = row.get("cvd")
    if cvd is None:
        cvd_score = 50.0
    else:
        scale = max(abs(float(cvd)), 1.0)
        cvd_score = 50.0 + 50.0 * math.tanh(float(cvd) / scale)

    liquidity_state = str(row.get("liquidity_state") or "NO_BOOK")
    liquidity_score = (
        100.0 if liquidity_state == "DEPTH_OK" else (30.0 if liquidity_state == "DEPTH_THIN" else 0.0)
    )
    data_quality = max(0.0, 100.0 - 20.0 * (5 - len(valid_scores)))
    warmup = _warmup_from_reasons(row)
    options_valid = _state_reason(row.get("deribit_reference_state")) == "VALID" and not warmup
    delta_fresh = _state_reason(row.get("delta_trigger_state")) != "DELTA_BOOK_STALE_OR_MISSING"
    confirmed = str(row.get("confirmation_state")) == "CONFIRMED"

    # Independent mapping from recorded exposure, not replay's score builder or
    # its computed final score. Net exposure cannot supply the imbalance's
    # absolute-row denominator, so it must not be guessed from ledger `charm`.
    payload = json.loads(row.get("distance_to_trigger_json") or "{}")
    exposure = payload.get("options_exposure")
    dealer_available = False
    flip_valid = False
    charm_score = 50.0
    if exposure is not None:
        dealer_available = exposure["net_gex"] is not None and exposure["n_strikes"] >= 2
        flip_valid = exposure["flip_valid"]
        imbalance = exposure["charm_imbalance"]
        if exposure["charm_available"] and imbalance is not None:
            charm_score = max(0.0, min(100.0, 50.0 + 50.0 * math.tanh(float(imbalance))))

    available = {
        "dealer_positioning": dealer_available,
        "spot_perp_cvd": cvd is not None,
        "options_flow": channels["options_flow"] is not None,
        "oi_funding": channels["oi_funding"] is not None,
        "liquidity_liq": liquidity_state != "NO_BOOK",
        "market_structure": channels["market_structure"] is not None,
        "order_flow": channels["order_flow"] is not None,
        "vanna_charm": False,
        "cross_exchange": True,
        "footprint": channels["footprint"] is not None,
    }

    return ScoreInputs(
        gex_score=50.0,
        vanna_score=50.0,
        charm_score=charm_score,
        gex_flip_valid=flip_valid,
        cvd_score=cvd_score,
        options_flow_score=_or(channels["options_flow"], 50.0),
        oi_funding_score=_or(channels["oi_funding"], 50.0),
        liquidity_score=liquidity_score,
        liquidation_score=50.0,
        market_structure_score=_or(channels["market_structure"], 50.0),
        orderflow_score=_or(channels["order_flow"], 50.0),
        vanna_charm_combined=50.0,
        cross_exchange_confirmation=100.0 if confirmed else 0.0,
        cross_exchange_conflict=conflict,
        footprint_score=_or(channels["footprint"], 50.0),
        data_quality_score=data_quality,
        deribit_options_fresh=options_valid,
        delta_fresh=delta_fresh,
        bias=bias,
        regime=str(row.get("regime_state") or "UNKNOWN"),
        component_available=available,
    )


def _or(value: Optional[float], default: float) -> float:
    return default if value is None else float(value)


def _components(score: InstitutionalScore) -> Dict[str, float]:
    return {name: float(getattr(score, attr)) for name, attr in _COMPONENT_ATTRS.items()}


def reconstruct_score(
    row: Mapping[str, Any], *, scorer: Optional[InstitutionalScorer] = None
) -> ReconstructedScore:
    """Rebuild the score for one ledger row without changing scorer behaviour."""
    engine_scorer = scorer or InstitutionalScorer()
    inputs = reconstruct_inputs(row)
    asset = str(row.get("symbol") or "BTCUSD").split("USD")[0]
    previous = _LOGGER.level
    _LOGGER.setLevel(logging.ERROR)
    try:
        score = engine_scorer.compute(inputs, asset=asset)
    finally:
        _LOGGER.setLevel(previous)
    return ReconstructedScore(
        institutional_score=float(score.final_score),
        raw_score=float(score.raw_score),
        correlation_adjusted_score=float(score.correlation_adjusted_score),
        component_json=component_json(_components(score)),
        component_available=dict(inputs.component_available),
        inputs={
            "bias": inputs.bias,
            "conflict": inputs.cross_exchange_conflict,
            "data_quality": inputs.data_quality_score,
            "options_fresh": inputs.deribit_options_fresh,
            "delta_fresh": inputs.delta_fresh,
            "n_valid_channels": sum(1 for value in _channel_scores(row).values() if value is not None),
        },
    )


def verify_reconstruction(
    ledger: pl.DataFrame,
    *,
    tolerance: float = DEFAULT_MODEL_TOLERANCE,
    scorer: Optional[InstitutionalScorer] = None,
) -> Dict[str, Any]:
    """Measure reconstruction fidelity against the recorded final score."""
    engine_scorer = scorer or InstitutionalScorer()
    rows = 0
    exceeded = 0
    max_diff = 0.0
    worst: Optional[str] = None
    for row in ledger.iter_rows(named=True):
        recorded = float(row.get("institutional_score") or 0.0)
        rebuilt = reconstruct_score(row, scorer=engine_scorer).institutional_score
        diff = abs(recorded - rebuilt)
        rows += 1
        if diff > max_diff:
            max_diff = diff
            worst = str(row.get("decision_id"))
        if diff > tolerance:
            exceeded += 1
    return {
        "rows": rows,
        "tolerance": tolerance,
        "max_abs_diff": max_diff,
        "rows_beyond_tolerance": exceeded,
        "worst_decision_id": worst,
        "channel_rounding": CHANNEL_ROUNDING,
        "note": (
            "channel scores are reconstructed from six-decimal near-miss payloads; "
            "raw/adjusted/component fields are audit-derived, not independently recorded"
        ),
    }
