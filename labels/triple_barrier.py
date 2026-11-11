"""Phase 3 — point-in-time, quote-executable triple-barrier labels.

The eleven mandatory fields are:
    decision_timestamp, entry_reference_price, upper_barrier, lower_barrier,
    time_barrier, first_barrier, barrier_timestamp, MAE, MFE,
    after_cost_return, label_version.

Execution convention:
  * Long exits are marked on ``best_bid`` (what a long can actually sell into).
  * Short exits are marked on ``best_ask`` (what a short can actually buy back).
  * Entry and exit slippage, taker fees and funding cash flows are applied.
  * Only observations strictly after ``decision_timestamp`` may be used.
  * A path that touches no barrier is a censored VERTICAL label.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import polars as pl

from features.math_checks import funding_cash_flow

LABEL_VERSION = "3.0.0"

LABEL_FIELDS: Tuple[str, ...] = (
    "decision_timestamp",
    "entry_reference_price",
    "upper_barrier",
    "lower_barrier",
    "time_barrier",
    "first_barrier",
    "barrier_timestamp",
    "MAE",
    "MFE",
    "after_cost_return",
    "label_version",
)

EXTRA_FIELDS: Tuple[str, ...] = ("side", "censored", "exit_price", "gross_return")

UPPER = "UPPER"
LOWER = "LOWER"
VERTICAL = "VERTICAL"
ALLOWED_FIRST_BARRIERS = (UPPER, LOWER, VERTICAL)


@dataclass(frozen=True)
class TripleBarrierLabel:
    decision_timestamp: int
    entry_reference_price: float
    upper_barrier: float
    lower_barrier: float
    time_barrier: int
    first_barrier: str
    barrier_timestamp: int
    MAE: float
    MFE: float
    after_cost_return: Optional[float]
    label_version: str = LABEL_VERSION
    side: str = "LONG"
    censored: bool = False
    exit_price: Optional[float] = None
    gross_return: Optional[float] = None

    def as_dict(self) -> Dict[str, Any]:
        return {name: getattr(self, name) for name in LABEL_FIELDS + EXTRA_FIELDS}


def barriers_from_bps(
    entry_reference_price: float, upper_bps: float, lower_bps: float
) -> Tuple[float, float]:
    entry = float(entry_reference_price)
    return entry * (1.0 + float(upper_bps) / 10_000.0), entry * (1.0 - float(lower_bps) / 10_000.0)


def barriers_from_volatility(
    entry_reference_price: float,
    sigma_annualized: float,
    horizon_seconds: float,
    *,
    multiple: float = 2.0,
    annualization_seconds: float = 365 * 24 * 3600,
) -> Tuple[float, float]:
    scale = float(multiple) * float(sigma_annualized) * math.sqrt(max(float(horizon_seconds), 0.0) / annualization_seconds)
    entry = float(entry_reference_price)
    return entry * math.exp(scale), entry * math.exp(-scale)


def _executable_price(bar: Mapping[str, Any], side: str) -> Optional[float]:
    key = "best_bid" if side == "LONG" else "best_ask"
    value = bar.get(key)
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) and value > 0 else None


def _path_return(entry: float, executable: float, side: str) -> float:
    return executable / entry - 1.0 if side == "LONG" else 1.0 - executable / entry


def label_triple_barrier(
    *,
    decision_timestamp: int,
    entry_reference_price: float,
    side: str,
    upper_barrier: float,
    lower_barrier: float,
    time_barrier: int,
    bars: Iterable[Mapping[str, Any]],
    fee_bps: float = 0.0,
    slippage_bps: float = 0.0,
    funding_rate: float = 0.0,
    funding_intervals: int = 0,
) -> TripleBarrierLabel:
    side = side.upper()
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    entry = float(entry_reference_price)
    upper, lower = float(upper_barrier), float(lower_barrier)
    decision, horizon = int(decision_timestamp), int(time_barrier)
    if not (math.isfinite(entry) and entry > 0):
        raise ValueError("entry_reference_price must be positive")
    if not (lower < upper):
        raise ValueError("lower_barrier must be below upper_barrier")
    if horizon <= decision:
        raise ValueError("time_barrier must be after decision_timestamp")

    usable = sorted(
        (dict(bar) for bar in bars if int(bar["event_timestamp"]) > decision and int(bar["event_timestamp"]) <= horizon),
        key=lambda bar: int(bar["event_timestamp"]),
    )

    signed_returns: List[float] = []
    first_barrier = VERTICAL
    barrier_timestamp = horizon
    exit_price: Optional[float] = None

    for bar in usable:
        executable = _executable_price(bar, side)
        if executable is None:
            continue
        signed_returns.append(_path_return(entry, executable, side))
        if side == "LONG":
            touched_upper = executable >= upper
            touched_lower = executable <= lower
        else:
            touched_upper = executable >= upper
            touched_lower = executable <= lower
        if touched_upper or touched_lower:
            first_barrier = UPPER if touched_upper else LOWER
            barrier_timestamp = int(bar["event_timestamp"])
            exit_price = executable
            break

    if first_barrier == VERTICAL:
        barrier_timestamp = horizon if not usable else int(usable[-1]["event_timestamp"])
        if usable:
            exit_price = _executable_price(usable[-1], side)

    mae = min(signed_returns) if signed_returns else 0.0
    mfe = max(signed_returns) if signed_returns else 0.0
    censored = first_barrier == VERTICAL

    after_cost: Optional[float]
    gross: Optional[float]
    if exit_price is None:
        after_cost, gross = None, None
    else:
        if side == "LONG":
            entry_fill = entry * (1.0 + float(slippage_bps) / 10_000.0)
            exit_fill = exit_price * (1.0 - float(slippage_bps) / 10_000.0)
            gross = exit_fill / entry_fill - 1.0
        else:
            entry_fill = entry * (1.0 - float(slippage_bps) / 10_000.0)
            exit_fill = exit_price * (1.0 + float(slippage_bps) / 10_000.0)
            gross = 1.0 - exit_fill / entry_fill
        fees = 2.0 * float(fee_bps) / 10_000.0
        funding_component = (
            funding_cash_flow(entry, funding_rate, side=side, intervals=funding_intervals) / entry
        )
        after_cost = gross - fees + funding_component

    return TripleBarrierLabel(
        decision_timestamp=decision,
        entry_reference_price=entry,
        upper_barrier=upper,
        lower_barrier=lower,
        time_barrier=horizon,
        first_barrier=first_barrier,
        barrier_timestamp=barrier_timestamp,
        MAE=float(mae),
        MFE=float(mfe),
        after_cost_return=after_cost,
        label_version=LABEL_VERSION,
        side=side,
        censored=censored,
        exit_price=exit_price,
        gross_return=gross,
    )


_SCHEMA: Dict[str, pl.DataType] = {
    "decision_timestamp": pl.Int64,
    "entry_reference_price": pl.Float64,
    "upper_barrier": pl.Float64,
    "lower_barrier": pl.Float64,
    "time_barrier": pl.Int64,
    "first_barrier": pl.Utf8,
    "barrier_timestamp": pl.Int64,
    "MAE": pl.Float64,
    "MFE": pl.Float64,
    "after_cost_return": pl.Float64,
    "label_version": pl.Utf8,
    "side": pl.Utf8,
    "censored": pl.Boolean,
    "exit_price": pl.Float64,
    "gross_return": pl.Float64,
}


def label_frame(labels: Iterable[TripleBarrierLabel]) -> pl.DataFrame:
    rows = [label.as_dict() for label in labels]
    return pl.DataFrame(rows, schema=_SCHEMA) if rows else pl.DataFrame(schema=_SCHEMA)


def validate_labels(frame: pl.DataFrame) -> Dict[str, Any]:
    errors: List[str] = []
    missing = [name for name in LABEL_FIELDS if name not in frame.columns]
    if missing:
        return {"valid": False, "errors": [f"missing_fields={missing}"]}
    for index, row in enumerate(frame.iter_rows(named=True)):
        prefix = f"row {index}"
        if row["lower_barrier"] >= row["upper_barrier"]:
            errors.append(f"{prefix}: lower_barrier >= upper_barrier")
        if row["entry_reference_price"] is None or row["entry_reference_price"] <= 0:
            errors.append(f"{prefix}: non-positive entry_reference_price")
        if row["barrier_timestamp"] <= row["decision_timestamp"]:
            errors.append(f"{prefix}: barrier_timestamp <= decision_timestamp (future leakage)")
        if row["barrier_timestamp"] > row["time_barrier"]:
            errors.append(f"{prefix}: barrier_timestamp after time_barrier")
        if row["first_barrier"] not in ALLOWED_FIRST_BARRIERS:
            errors.append(f"{prefix}: invalid first_barrier {row['first_barrier']!r}")
        if not row["label_version"]:
            errors.append(f"{prefix}: empty label_version")
    return {"valid": not errors, "errors": errors}


def purged_temporal_split(
    frame: pl.DataFrame,
    *,
    train_fraction: float = 0.7,
    embargo_ms: int = 0,
) -> Tuple[List[int], List[int]]:
    """Chronological split with purging so no train label crosses into test.

    Training labels whose barrier resolves at or after the test start are
    dropped (purged); the test set starts at the split boundary.
    """
    if frame.height == 0:
        return [], []
    if not 0.0 < train_fraction < 1.0:
        raise ValueError("train_fraction must be in (0, 1)")
    decision_ts = frame["decision_timestamp"].to_list()
    barrier_ts = frame["barrier_timestamp"].to_list()
    order = sorted(range(frame.height), key=lambda i: decision_ts[i])
    split = max(1, min(frame.height - 1, int(round(frame.height * train_fraction))))
    test_start = decision_ts[order[split]]
    train = [
        i
        for i in order[:split]
        if decision_ts[i] < test_start and barrier_ts[i] < test_start - int(embargo_ms)
    ]
    test = [i for i in order[split:] if decision_ts[i] >= test_start]
    return train, test
