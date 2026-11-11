"""Phase 3 — 3-pillar venue roles and the five previously-dead feature channels.

Pillar 1 — Deribit OPTIONS_REFERENCE: option chain, IV surface, Greeks,
           GEX/Vanna/Charm, gamma flip, max pain and options flow. Deribit
           strikes are basis-adjusted into Delta price space with
           ``Price_Delta = Price_Deribit * (Index_Delta / Index_Deribit)``.
Pillar 2 — Binance Futures / Bybit GLOBAL_PERP_REFERENCE: funding, OI, taker
           flow, footprint and the 4-quadrant flow matrix. These are reference
           inputs and stay ``proxy_only`` / ``reference_only`` where the venue
           is not Delta.
Pillar 3 — Delta Exchange India EXECUTION_TRIGGER: L2 book, spread/depth and
           local trigger. A reference signal can never place an order without
           Delta local trigger confirmation.

The five channels that were constant in the Phase 1 store
(``options_flow``, ``oi_funding``, ``market_structure``, ``order_flow``,
``footprint``) are populated here from real rows with explicit provenance.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from features.math_checks import (
    INVALID,
    VALID,
    CVDResult,
    ScalarResult,
    basis,
    cvd_from_trades,
    oi_change,
)

EXECUTION_TRIGGER = None  # assigned after VenueRole is defined
GLOBAL_PERP_REFERENCE = None
OPTIONS_REFERENCE = None


class VenueRole(str, Enum):
    OPTIONS_REFERENCE = "OPTIONS_REFERENCE"
    GLOBAL_PERP_REFERENCE = "GLOBAL_PERP_REFERENCE"
    EXECUTION_TRIGGER = "EXECUTION_TRIGGER"


OPTIONS_REFERENCE = VenueRole.OPTIONS_REFERENCE
GLOBAL_PERP_REFERENCE = VenueRole.GLOBAL_PERP_REFERENCE
EXECUTION_TRIGGER = VenueRole.EXECUTION_TRIGGER

STATUS_VALID = VALID
STATUS_INVALID = INVALID
STATUS_PARTIAL = "PARTIAL"


@dataclass(frozen=True)
class PillarProvenance:
    venue: str
    role: VenueRole
    proxy_only: bool = False
    live_signal_allowed: bool = True
    reference_only: bool = False
    notes: str = ""


@dataclass(frozen=True)
class PillarFeature:
    score: Optional[float]
    status: str
    provenance: PillarProvenance
    detail: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionTrigger:
    triggered: bool
    reason: str
    provenance: PillarProvenance
    detail: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ThreePillarState:
    options_flow: PillarFeature
    oi_funding: PillarFeature
    market_structure: PillarFeature
    order_flow: PillarFeature
    footprint: PillarFeature
    execution: ExecutionTrigger
    flow_quadrant: str
    adjusted_deribit_price: Optional[float]
    provenance: Tuple[PillarProvenance, ...] = ()

    def can_execute(self) -> Tuple[bool, str]:
        exec_prov = self.execution.provenance
        if (
            self.execution.triggered
            and exec_prov.role == VenueRole.EXECUTION_TRIGGER
            and not exec_prov.reference_only
        ):
            return True, "DELTA_LOCAL_TRIGGER_CONFIRMED"
        return False, f"DELTA_LOCAL_TRIGGER_REQUIRED: {self.execution.reason}"


# ══════════════════════════════════════════════════════════════════════════════
#  Basis adjustment (Deribit -> Delta price space)
# ══════════════════════════════════════════════════════════════════════════════
def basis_adjust_price(
    price_deribit: float, index_delta: float, index_deribit: float
) -> ScalarResult:
    if index_deribit is None or float(index_deribit) <= 0:
        return ScalarResult(None, INVALID, "ZERO_DERIBIT_INDEX")
    if index_delta is None or float(index_delta) <= 0:
        return ScalarResult(None, INVALID, "ZERO_DELTA_INDEX")
    adjusted = float(price_deribit) * (float(index_delta) / float(index_deribit))
    return ScalarResult(adjusted, VALID, reason="BASIS_ADJUSTED")


def _age_ok(row: Mapping[str, Any], decision_timestamp: int, max_age_ms: int) -> bool:
    receive = row.get("receive_timestamp")
    if receive is None:
        return False
    return int(receive) <= int(decision_timestamp) and int(decision_timestamp) - int(receive) <= int(max_age_ms)


def _sigmoid_score(ratio: float) -> float:
    return float(50.0 + 50.0 * math.tanh(float(ratio)))


# ══════════════════════════════════════════════════════════════════════════════
#  Pillar 1 — Deribit options reference
# ══════════════════════════════════════════════════════════════════════════════
def options_flow_from_chain(
    rows: Iterable[Mapping[str, Any]],
    *,
    decision_timestamp: int,
    max_age_ms: int = 5_000,
) -> PillarFeature:
    provenance = PillarProvenance(
        venue="deribit",
        role=VenueRole.OPTIONS_REFERENCE,
        proxy_only=False,
        live_signal_allowed=False,
        reference_only=True,
        notes="options reference; never an execution trigger",
    )
    usable = [dict(row) for row in rows if _age_ok(row, decision_timestamp, max_age_ms)]
    if not usable:
        return PillarFeature(None, INVALID, provenance, {"reason": "NO_FRESH_CHAIN_ROWS"})

    signed_flow = 0.0
    scale = 0.0
    iv_weighted = 0.0
    weight = 0.0
    flow_basis = "TAKER_VOLUME"
    for row in usable:
        delta = float(row.get("delta") or 0.0)
        buy = row.get("taker_buy_volume")
        sell = row.get("taker_sell_volume")
        volume = float(row.get("volume") or 0.0)
        iv = float(row.get("implied_volatility") or 0.0)
        if buy is None and sell is None:
            oi = float(row.get("open_interest") or 0.0)
            base_weight = volume if volume > 0 else oi
            if base_weight > 0:
                flow_basis = "OI_DELTA_POSITIONING_PROXY"
                signed_flow += delta * base_weight
                scale += abs(delta) * base_weight
            iv_weighted += iv * max(base_weight, 1.0)
            weight += max(base_weight, 1.0)
            continue
        buy = float(buy or 0.0)
        sell = float(sell or 0.0)
        signed_flow += delta * (buy - sell)
        scale += abs(delta) * max(volume, buy + sell, 1.0)
        iv_weighted += iv * max(volume, 1.0)
        weight += max(volume, 1.0)
    ratio = signed_flow / scale if scale > 0 else 0.0
    score = _sigmoid_score(ratio)
    detail = {
        "n_rows": len(usable),
        "signed_delta_flow": signed_flow,
        "flow_scale": scale,
        "flow_basis": flow_basis,
        "iv_weighted_mean": (iv_weighted / weight) if weight > 0 else None,
    }
    return PillarFeature(score, VALID, provenance, detail)


# ══════════════════════════════════════════════════════════════════════════════
#  Pillar 2 — Binance / Bybit perp reference
# ══════════════════════════════════════════════════════════════════════════════
def four_quadrant_flow(
    price_change: float, oi_change: float, cvd: float, funding_rate: float
) -> str:
    price_up = float(price_change) > 0
    oi_up = float(oi_change) > 0
    if price_up and oi_up:
        return "NEW_LONGS"
    if not price_up and oi_up:
        return "NEW_SHORTS"
    if price_up and not oi_up:
        return "SHORT_COVERING"
    return "LONG_LIQUIDATION"


def four_quadrant_detail(
    price_change: float, oi_change: float, cvd: float, funding_rate: float
) -> Dict[str, Any]:
    cvd_tag = "CVD_POS" if float(cvd) > 0 else ("CVD_NEG" if float(cvd) < 0 else "CVD_FLAT")
    funding_tag = (
        "FUNDING_POS" if float(funding_rate) > 0 else ("FUNDING_NEG" if float(funding_rate) < 0 else "FUNDING_FLAT")
    )
    return {
        "quadrant": four_quadrant_flow(price_change, oi_change, cvd, funding_rate),
        "price_change": float(price_change),
        "oi_change": float(oi_change),
        "cvd": float(cvd),
        "funding_rate": float(funding_rate),
        "cvd_tag": cvd_tag,
        "funding_tag": funding_tag,
    }


def _perp_provenance(rows: Sequence[Mapping[str, Any]], *, venue: str = "binance") -> PillarProvenance:
    if rows and rows[0].get("source_venue"):
        venue = str(rows[0]["source_venue"])
    proxy_only = any(bool(row.get("proxy_only", True)) for row in rows) if rows else True
    return PillarProvenance(
        venue=venue,
        role=VenueRole.GLOBAL_PERP_REFERENCE,
        proxy_only=proxy_only,
        live_signal_allowed=False,
        reference_only=True,
        notes="global perp reference; proxy_only when not Delta",
    )


def perp_reference_features(
    *,
    funding_rows: Sequence[Mapping[str, Any]],
    oi_rows: Sequence[Mapping[str, Any]],
    trade_rows: Sequence[Mapping[str, Any]],
    decision_timestamp: int,
    price_now: float,
    price_prev: float,
    max_age_ms: int = 5_000,
    funding_max_age_ms: Optional[int] = None,
    oi_max_age_ms: Optional[int] = None,
) -> Dict[str, PillarFeature]:
    funding_age = int(max_age_ms if funding_max_age_ms is None else funding_max_age_ms)
    oi_age = int(max_age_ms if oi_max_age_ms is None else oi_max_age_ms)
    provenance = _perp_provenance([*funding_rows, *oi_rows])
    trade_provenance = _perp_provenance(trade_rows)
    fresh_funding = [dict(r) for r in funding_rows if _age_ok(r, decision_timestamp, funding_age)]
    fresh_oi = [dict(r) for r in oi_rows if _age_ok(r, decision_timestamp, oi_age)]
    fresh_trades = [dict(r) for r in trade_rows if _age_ok(r, decision_timestamp, max_age_ms)]

    funding_rate = float(fresh_funding[-1]["funding_rate"]) if fresh_funding else None
    oi_result: Optional[ScalarResult] = None
    if len(fresh_oi) >= 2:
        fresh_oi.sort(key=lambda r: int(r["event_timestamp"]))
        oi_result = oi_change(float(fresh_oi[-2]["open_interest"]), float(fresh_oi[-1]["open_interest"]))
    oi_pct = oi_result.value if oi_result is not None and oi_result.status == VALID else None

    cvd_result: CVDResult = cvd_from_trades(fresh_trades, decision_ts=decision_timestamp)
    cvd = cvd_result.cvd if cvd_result.status == VALID else None

    detail = {
        "funding_rate": funding_rate,
        "oi_pct_change": oi_pct,
        "cvd": cvd,
        "n_funding": len(fresh_funding),
        "n_oi": len(fresh_oi),
        "n_trades": cvd_result.n_used,
    }

    if funding_rate is None or oi_pct is None:
        oi_funding = PillarFeature(None, INVALID, provenance, {**detail, "reason": "MISSING_FUNDING_OR_OI"})
    else:
        score = 50.0 + 25.0 * math.tanh(oi_pct / 0.05) + 25.0 * math.tanh(funding_rate / 0.001)
        oi_funding = PillarFeature(_clamp(score), VALID, provenance, detail)

    total_volume = sum(float(t.get("size") or 0.0) for t in fresh_trades)
    if cvd is None:
        order_flow = PillarFeature(None, INVALID, trade_provenance, {**detail, "reason": r"NO_USABLE_TRADES"})
    else:
        scale = max(total_volume, 1.0)
        order_flow = PillarFeature(_clamp(_sigmoid_score(cvd / scale)), VALID, trade_provenance, detail)

    price_change = float(price_now) - float(price_prev)
    relative = price_change / float(price_prev) if float(price_prev) > 0 else 0.0
    quadrant_bonus = 0.0
    if oi_pct is not None:
        quadrant = four_quadrant_flow(price_change, oi_pct, cvd or 0.0, funding_rate or 0.0)
        quadrant_bonus = {"NEW_LONGS": 10.0, "NEW_SHORTS": -10.0, "SHORT_COVERING": 5.0, "LONG_LIQUIDATION": -5.0}[quadrant]  # type: ignore[index]
        flow_quadrant = quadrant
    else:
        flow_quadrant = "UNKNOWN"
    market_structure = PillarFeature(
        _clamp(50.0 + 20.0 * math.tanh(relative / 0.001) + quadrant_bonus),
        VALID,
        provenance,
        {**detail, "price_change": price_change, "flow_quadrant": flow_quadrant},
    )

    if fresh_trades:
        sizes = sorted(float(t.get("size") or 0.0) for t in fresh_trades)
        median = sizes[len(sizes) // 2]
        threshold = max(median, 1e-12)
        large = [t for t in fresh_trades if float(t.get("size") or 0.0) >= threshold]
        net_large = sum(
            (1.0 if str(t.get("aggressor")) == "BUY" else -1.0) * float(t.get("size") or 0.0) for t in large
        )
        gross_large = sum(abs(float(t.get("size") or 0.0)) for t in large)
        footprint_score = _sigmoid_score(net_large / max(gross_large, 1.0))
        footprint = PillarFeature(_clamp(footprint_score), VALID, trade_provenance, {**detail, "n_large_trades": len(large)})
    else:
        footprint = PillarFeature(None, INVALID, trade_provenance, {**detail, "reason": "NO_USABLE_TRADES"})

    oi_funding.detail["flow_quadrant"] = flow_quadrant  # type: ignore[index]
    return {
        "oi_funding": oi_funding,
        "market_structure": market_structure,
        "order_flow": order_flow,
        "footprint": footprint,
        "flow_quadrant": flow_quadrant,  # type: ignore[dict-item]
    }


def _clamp(value: float) -> float:
    return float(max(0.0, min(100.0, value)))


# ══════════════════════════════════════════════════════════════════════════════
#  Pillar 3 — Delta local execution trigger
# ══════════════════════════════════════════════════════════════════════════════
def execution_trigger(
    *,
    book: Sequence[Mapping[str, Any]],
    trades: Sequence[Mapping[str, Any]],
    decision_timestamp: int,
    max_spread_bps: float = 20.0,
    min_depth: float = 1.0,
    max_age_ms: int = 500,
) -> ExecutionTrigger:
    provenance = PillarProvenance(
        venue="delta",
        role=VenueRole.EXECUTION_TRIGGER,
        proxy_only=False,
        live_signal_allowed=True,
        reference_only=False,
        notes="local execution trigger only",
    )
    ordered = sorted(
        (dict(row) for row in book if int(row["event_timestamp"]) <= decision_timestamp),
        key=lambda r: int(r["event_timestamp"]),
    )
    usable = [row for row in ordered if _age_ok(row, decision_timestamp, max_age_ms)]
    if not usable:
        return ExecutionTrigger(False, "DELTA_BOOK_STALE_OR_MISSING", provenance, {"n_book": 0})
    latest = usable[-1]
    bid, ask = float(latest["best_bid"]), float(latest["best_ask"])
    if bid <= 0 or ask <= 0 or ask < bid:
        return ExecutionTrigger(False, "CROSSED_OR_INVALID_BOOK", provenance, {"bid": bid, "ask": ask})
    mid = (bid + ask) / 2.0
    spread_bps = (ask - bid) / mid * 10_000.0
    depth = min(float(latest.get("bid_size") or 0.0), float(latest.get("ask_size") or 0.0))
    if spread_bps > float(max_spread_bps):
        return ExecutionTrigger(False, "SPREAD_TOO_WIDE", provenance, {"spread_bps": spread_bps})
    if depth < float(min_depth):
        return ExecutionTrigger(False, "INSUFFICIENT_DEPTH", provenance, {"depth": depth})
    # A periodic snapshot feed carries arbitrary sequence jumps; contiguity is
    # only required for incremental update streams. Gaps are counted over the
    # whole ordered stream, not the freshness window, so a row dropped by the
    # age filter cannot fabricate one.
    if not any(bool(row.get("is_snapshot")) for row in ordered):
        gaps = 0
        for prev, cur in zip(ordered, ordered[1:]):
            try:
                if int(cur["sequence_id"]) != int(prev["sequence_id"]) + 1:
                    gaps += 1
            except (KeyError, TypeError, ValueError):
                continue
        if gaps:
            return ExecutionTrigger(False, "SEQUENCE_GAP", provenance, {"gaps": gaps})
    fresh_trades = [dict(row) for row in trades if _age_ok(row, decision_timestamp, max_age_ms)]
    return ExecutionTrigger(
        True,
        "DELTA_LOCAL_TRIGGER_CONFIRMED",
        provenance,
        {"spread_bps": spread_bps, "depth": depth, "n_book": len(usable), "n_trades": len(fresh_trades)},
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Assembly
# ══════════════════════════════════════════════════════════════════════════════
def build_three_pillar_state(
    *,
    options_rows: Iterable[Mapping[str, Any]],
    funding_rows: Sequence[Mapping[str, Any]],
    oi_rows: Sequence[Mapping[str, Any]],
    trade_rows: Sequence[Mapping[str, Any]],
    decision_timestamp: int,
    price_now: float,
    price_prev: float,
    index_delta: float,
    index_deribit: float,
    deribit_price: float,
    book: Sequence[Mapping[str, Any]],
    max_age_ms: int = 5_000,
    options_decision: Optional[int] = None,
    perp_decision: Optional[int] = None,
    execution_decision: Optional[int] = None,
) -> ThreePillarState:
    options = options_flow_from_chain(
        options_rows,
        decision_timestamp=int(options_decision if options_decision is not None else decision_timestamp),
        max_age_ms=max_age_ms,
    )
    perp = perp_reference_features(
        funding_rows=funding_rows,
        oi_rows=oi_rows,
        trade_rows=trade_rows,
        decision_timestamp=int(perp_decision if perp_decision is not None else decision_timestamp),
        price_now=price_now,
        price_prev=price_prev,
        max_age_ms=max_age_ms,
    )
    execution = execution_trigger(
        book=book,
        trades=trade_rows,
        decision_timestamp=int(execution_decision if execution_decision is not None else decision_timestamp),
    )
    adjusted = basis_adjust_price(deribit_price, index_delta, index_deribit)
    provenance = (options.provenance, perp["oi_funding"].provenance, execution.provenance)
    return ThreePillarState(
        options_flow=options,
        oi_funding=perp["oi_funding"],
        market_structure=perp["market_structure"],
        order_flow=perp["order_flow"],
        footprint=perp["footprint"],
        execution=execution,
        flow_quadrant=str(perp["flow_quadrant"]),
        adjusted_deribit_price=adjusted.value,
        provenance=provenance,
    )


def unfrozen_channels(state: ThreePillarState) -> Dict[str, Optional[float]]:
    """The five Phase 1 constant channels, now fed by real 3-pillar inputs."""
    return {
        "options_flow": state.options_flow.score,
        "oi_funding": state.oi_funding.score,
        "market_structure": state.market_structure.score,
        "order_flow": state.order_flow.score,
        "footprint": state.footprint.score,
    }
