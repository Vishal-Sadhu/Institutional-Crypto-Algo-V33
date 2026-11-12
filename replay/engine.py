"""Phase 4 — deterministic historical replay engine.

The engine replays canonical Phase 1/Phase 2 events exactly as PAPER mode would
see them: point-in-time windows, session resets, warmup quarantine, the Phase 3
three-pillar feature engine, the institutional scorer, and an execution gate
with micro-gates.  It never reads future events for a decision; subsequent
market data is used only to simulate an already-taken decision.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import polars as pl

from config.settings import get_settings
from execution.phase4_simulator import (
    ExecutionConfig,
    ExecutionSimulator,
    MarketSnapshot,
    OrderRequest,
    PositionTracker,
    TradePrint,
)
from features.contracts import (
    INVALID,
    VALID,
    WARMUP_INCOMPLETE,
    calculation_hash,
    classify_feature,
    contract_frame,
    make_contract_row,
)
from features.math_checks import cvd_from_trades, gamma_flip_root, gex_value, ofi_from_quotes
from features.three_pillar import (
    ThreePillarState,
    basis_adjust_price,
    execution_trigger,
    options_flow_from_chain,
    perp_reference_features,
)
from replay.events import (
    CanonicalEvent,
    decision_clock,
    detect_session_resets,
    is_known_at,
    order_events,
)
from replay.ledger import (
    iso_utc,
    ledger_frame,
    ledger_hash,
    make_decision_id,
    default_near_miss,
)
from replay.reasons import (
    NO_TRADE,
    TRADE,
    TRADE_CONFIRMED,
    select_reasons,
)
from features.options_exposure import dealer_options_exposure, exposure_to_score
from scoring.institutional_scorer import InstitutionalScorer, ScoreInputs, TradeDecision

_FEATURE_META: Dict[str, Dict[str, Any]] = {
    "options_flow": {
        "unit": "score_0_100",
        "sign": "positive_is_bullish",
        "raw": ["delta", "taker_buy_volume", "taker_sell_volume"],
        "venue": "deribit",
    },
    "oi_funding": {
        "unit": "score_0_100",
        "sign": "positive_is_bullish",
        "raw": ["open_interest", "funding_rate"],
        "venue": "binance",
    },
    "market_structure": {
        "unit": "score_0_100",
        "sign": "positive_is_uptrend",
        "raw": ["last_price", "open_interest"],
        "venue": "binance",
    },
    "order_flow": {
        "unit": "score_0_100",
        "sign": "positive_is_buying",
        "raw": ["price", "size", "aggressor"],
        "venue": "binance",
    },
    "footprint": {
        "unit": "score_0_100",
        "sign": "positive_is_buying",
        "raw": ["price", "size", "aggressor"],
        "venue": "binance",
    },
    "cvd": {
        "unit": "base",
        "sign": "positive_is_buying",
        "raw": ["price", "size", "aggressor"],
        "venue": "binance",
    },
    "ofi": {
        "unit": "contracts",
        "sign": "positive_is_bid_heavy",
        "raw": ["bid_price", "bid_size", "ask_price", "ask_size"],
        "venue": "delta",
    },
    "oi": {
        "unit": "contracts",
        "sign": "unsigned",
        "raw": ["open_interest"],
        "venue": "binance",
    },
    "funding": {
        "unit": "rate",
        "sign": "positive_is_long_paying",
        "raw": ["funding_rate"],
        "venue": "binance",
    },
}


def _hash_frame(frame: pl.DataFrame, sort_by: Sequence[str]) -> str:
    if frame.height == 0:
        return hashlib.sha256(b"").hexdigest()
    payload = frame.sort(list(sort_by)).write_ndjson()
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ReplayConfig:
    symbol: str = "BTCUSD"
    decision_interval_ms: int = 1_000
    warmup_lookback_ms: int = 5_000
    session_gap_ms: int = 60_000
    max_feature_age_ms: int = 5_000
    max_quote_age_ms: int = 2_000
    oi_max_age_ms: int = 600_000
    funding_max_age_ms: int = 28_800_000
    max_regime_spread_bps: float = 20.0
    max_order_size: float = 0.005
    top3_depth_fraction: float = 0.15
    initial_capital: float = 1_000_000.0
    maker_fee_bps: float = 2.0
    taker_fee_bps: float = 5.0
    latency_ms: int = 50
    participation_rate: float = 0.15
    impact_bps_per_participation: float = 10.0
    cancel_after_ms: int = 5_000
    exit_after_ms: int = 30_000
    min_depth: float = 1.0
    max_position: float = 0.01
    kill_switch: bool = False
    replay_source: str = "PHASE2_REPLAY"
    index_delta: float = 1.0
    index_deribit: float = 1.0
    decision_start_ms: Optional[int] = None
    decision_end_ms: Optional[int] = None


@dataclass(frozen=True)
class ReplayResult:
    ledger: pl.DataFrame
    features: pl.DataFrame
    summary: Dict[str, Any]
    ledger_hash: str
    features_hash: str
    decision_clock: Tuple[int, ...]
    session_resets: Tuple[int, ...]


class ReplayEngine:
    def __init__(self, config: Optional[ReplayConfig] = None) -> None:
        self.config = config or ReplayConfig()
        self._scorer = InstitutionalScorer()
        self._thresholds = get_settings().entry
        self._sim = ExecutionSimulator(
            ExecutionConfig(
                maker_fee_bps=self.config.maker_fee_bps,
                taker_fee_bps=self.config.taker_fee_bps,
                latency_ms=self.config.latency_ms,
                participation_rate=self.config.participation_rate,
                impact_bps_per_participation=self.config.impact_bps_per_participation,
                cancel_after_ms=self.config.cancel_after_ms,
            )
        )

    # ------------------------------------------------------------------ public
    def run(
        self,
        events: Iterable[CanonicalEvent],
        *,
        replay_source: Optional[str] = None,
    ) -> ReplayResult:
        cfg = self.config
        source = replay_source or cfg.replay_source
        ordered = order_events(events)
        if not ordered:
            empty = ledger_frame([])
            return ReplayResult(
                ledger=empty,
                features=pl.DataFrame(),
                summary={"n_decisions": 0, "n_trade": 0, "n_no_trade": 0},
                ledger_hash=ledger_hash(empty),
                features_hash=hashlib.sha256(b"").hexdigest(),
                decision_clock=(),
                session_resets=(),
            )
        clock = decision_clock(ordered, cfg.decision_interval_ms)
        if cfg.decision_start_ms is not None:
            clock = tuple(stamp for stamp in clock if stamp >= int(cfg.decision_start_ms))
        if cfg.decision_end_ms is not None:
            clock = tuple(stamp for stamp in clock if stamp <= int(cfg.decision_end_ms))
        # A lookback reference feed may predate the replay window; session resets
        # are defined by the feed the decisions actually see. The first observed
        # event is itself a session start, so a cold replay also warms up.
        window_events = [
            event
            for event in ordered
            if (cfg.decision_start_ms is None or event.receive_timestamp >= int(cfg.decision_start_ms))
            and (cfg.decision_end_ms is None or event.receive_timestamp <= int(cfg.decision_end_ms))
        ]
        resets = (
            (int(window_events[0].receive_timestamp),)
            + detect_session_resets(window_events, cfg.session_gap_ms)
            if window_events
            else ()
        )

        ledger_rows: List[Dict[str, Any]] = []
        feature_rows: List[Dict[str, Any]] = []
        feature_meta: List[Dict[str, Any]] = []
        tracker = PositionTracker(initial_capital=cfg.initial_capital)
        realized_pnl = 0.0
        fees_total = 0.0
        slippage_total = 0.0
        position = 0.0
        prev_price: Optional[float] = None

        for stamp in clock:
            last_reset = max((r for r in resets if r <= stamp), default=0)
            row = self._decide(
                ordered=ordered,
                stamp=int(stamp),
                last_reset=int(last_reset),
                prev_price=prev_price,
                source=source,
                tracker=tracker,
                position=position,
                feature_rows=feature_rows,
                feature_meta=feature_meta,
            )
            ledger_rows.append(row)
            if row["sim_fill_status"] in ("FILLED", "PARTIAL"):
                position = tracker.quantity
                realized_pnl = tracker.realized_pnl
                fees_total += float(row["sim_fee"] or 0.0)
                slippage_total += float(row["sim_slippage"] or 0.0)
            last_price = row["last_price"]
            if last_price is not None:
                prev_price = float(last_price)

        ledger = ledger_frame(ledger_rows)
        features = self._build_features(feature_rows, feature_meta)
        counts = dict(ledger.group_by("final_decision").len().iter_rows())
        summary = {
            "n_decisions": ledger.height,
            "n_trade": int(counts.get(TRADE, 0)),
            "n_no_trade": int(counts.get(NO_TRADE, 0)),
            "n_session_resets": len(resets),
            "n_warmup": int(
                ledger.filter(pl.col("primary_reason") == WARMUP_INCOMPLETE).height
            ),
            "n_features": features.height,
            "n_invalid_features": int(
                features.filter(pl.col("validation_status") == INVALID).height
            )
            if features.height
            else 0,
            "fees_total": fees_total,
            "slippage_total": slippage_total,
            "realized_pnl": realized_pnl,
            "final_position": position,
            "final_equity": tracker.mark_to_market(
                prev_price if prev_price is not None else 0.0
            ),
        }
        return ReplayResult(
            ledger=ledger,
            features=features,
            summary=summary,
            ledger_hash=ledger_hash(ledger),
            features_hash=_hash_frame(features, ["decision_id", "feature_name"]),
            decision_clock=tuple(clock),
            session_resets=tuple(resets),
        )

    # ------------------------------------------------------------------- decide
    def decide_at(
        self,
        *,
        ordered: Tuple[CanonicalEvent, ...],
        stamp: int,
        last_reset: int,
        prev_price: Optional[float],
        source: str,
        tracker: PositionTracker,
        position: float,
        feature_rows: List[Dict[str, Any]],
        feature_meta: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Public streaming entry point for a live-style orchestrator.

        Phase 5's PAPER adapter ticks this once per decision timestamp from its
        own cursor. The kernel is intentionally shared: parity is a property of
        the orchestration and journal boundary, not of a second model.
        """
        return self._decide(
            ordered=ordered,
            stamp=stamp,
            last_reset=last_reset,
            prev_price=prev_price,
            source=source,
            tracker=tracker,
            position=position,
            feature_rows=feature_rows,
            feature_meta=feature_meta,
        )

    def _decide(
        self,
        *,
        ordered: Tuple[CanonicalEvent, ...],
        stamp: int,
        last_reset: int,
        prev_price: Optional[float],
        source: str,
        tracker: PositionTracker,
        position: float,
        feature_rows: List[Dict[str, Any]],
        feature_meta: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        cfg = self.config
        known = [e for e in ordered if is_known_at(e, stamp)]
        history = max(3 * cfg.max_feature_age_ms, 30_000)
        lower = max(last_reset, stamp - history)
        slow_lower = max(
            last_reset, stamp - max(cfg.oi_max_age_ms, cfg.funding_max_age_ms)
        )
        window = [e for e in known if e.receive_timestamp >= lower]
        slow_window = [e for e in known if e.receive_timestamp >= slow_lower]

        delta_book = [e for e in window if e.event_type == "BOOK" and e.venue == "delta"]
        delta_trades = [e for e in window if e.event_type == "TRADE" and e.venue == "delta"]
        options = [e for e in window if e.event_type == "OPTION_CHAIN"]
        funding = [e for e in slow_window if e.event_type == "FUNDING"]
        oi_rows = [e for e in slow_window if e.event_type == "OPEN_INTEREST"]
        ref_trades = [
            e
            for e in window
            if e.event_type == "TRADE"
            and e.venue in ("binance", "bybit")
            and self._asset_root in e.instrument
        ]
        # Audit defect D-14 (fixed 2026-11-11): Delta is the EXECUTION venue and
        # must never populate GLOBAL_PERP_REFERENCE. When the reference venue has
        # no tape here, the pillar degrades to INVALID and scoring fails closed
        # instead of borrowing execution-venue flow as if it were a global signal.
        perp_trades = ref_trades

        # market_structure is scored off the last Delta price, so its
        # provenance is the event that supplied that price.
        price_events = [
            e
            for e in known
            if (e.event_type == "BOOK" and e.venue == "delta")
            or (e.event_type == "TRADE" and e.venue == "delta")
        ]

        book_rows = [e.as_row() for e in delta_book]
        book_payloads = [dict(e.payload) for e in delta_book]
        option_rows = [e.as_row() for e in options]
        funding_rows = [e.as_row() for e in funding]
        oi_payload_rows = [e.as_row() for e in oi_rows]
        perp_trade_rows = [e.as_row() for e in perp_trades]
        delta_trade_rows = [e.as_row() for e in delta_trades]

        price_now = self._last_price(known)
        price_ref = prev_price if prev_price is not None else price_now
        deribit_price = price_now if price_now is not None else 0.0

        options_feature = options_flow_from_chain(
            option_rows,
            decision_timestamp=stamp,
            max_age_ms=cfg.max_feature_age_ms,
        )
        perp = perp_reference_features(
            funding_rows=funding_rows,
            oi_rows=oi_payload_rows,
            trade_rows=perp_trade_rows,
            decision_timestamp=stamp,
            price_now=price_now if price_now is not None else 0.0,
            price_prev=price_ref if price_ref is not None else 0.0,
            max_age_ms=cfg.max_feature_age_ms,
            funding_max_age_ms=cfg.funding_max_age_ms,
            oi_max_age_ms=cfg.oi_max_age_ms,
        )
        trigger = execution_trigger(
            book=book_rows,
            trades=delta_trade_rows,
            decision_timestamp=stamp,
            max_spread_bps=cfg.max_regime_spread_bps,
            min_depth=cfg.min_depth,
            max_age_ms=cfg.max_quote_age_ms,
        )
        adjusted = basis_adjust_price(deribit_price, cfg.index_delta, cfg.index_deribit)
        state = ThreePillarState(
            options_flow=options_feature,
            oi_funding=perp["oi_funding"],
            market_structure=perp["market_structure"],
            order_flow=perp["order_flow"],
            footprint=perp["footprint"],
            execution=trigger,
            flow_quadrant=str(perp["flow_quadrant"]),
            adjusted_deribit_price=adjusted.value,
            provenance=(
                options_feature.provenance,
                perp["oi_funding"].provenance,
                trigger.provenance,
            ),
        )

        cvd_result = cvd_from_trades(perp_trade_rows, decision_ts=stamp)
        cvd_value = cvd_result.cvd if cvd_result.status == VALID else None
        quotes = [
            {
                "event_timestamp": int(e.event_timestamp),
                "bid_price": float(e.payload["best_bid"]),
                "bid_size": float(e.payload["bid_size"]),
                "ask_price": float(e.payload["best_ask"]),
                "ask_size": float(e.payload["ask_size"]),
                "window_index": index,
            }
            for index, e in enumerate(delta_book)
        ]
        ofi_result = ofi_from_quotes(
            quotes,
            decision_ts=stamp,
            window_ms=cfg.decision_interval_ms,
            sequence_field="window_index",
        )
        ofi_value = ofi_result.total if ofi_result.status == VALID else None
        oi_value = (
            float(oi_payload_rows[-1]["open_interest"]) if oi_payload_rows else None
        )
        funding_value = (
            float(funding_rows[-1]["funding_rate"]) if funding_rows else None
        )

        latest_book = book_payloads[-1] if book_payloads else None
        best_bid = float(latest_book["best_bid"]) if latest_book else None
        best_ask = float(latest_book["best_ask"]) if latest_book else None
        spread_bps = (
            (best_ask - best_bid) / ((best_ask + best_bid) / 2.0) * 10_000.0
            if best_bid and best_ask and best_ask > best_bid
            else None
        )

        warmup = bool(last_reset) and stamp < last_reset + cfg.warmup_lookback_ms
        values = {
            "options_flow": (options_feature.score, options_feature.status, self._last_source(options)),
            "oi_funding": (perp["oi_funding"].score, perp["oi_funding"].status, self._last_source([*oi_rows, *funding])),
            "market_structure": (perp["market_structure"].score, perp["market_structure"].status, self._last_source(price_events or oi_rows)),
            "order_flow": (perp["order_flow"].score, perp["order_flow"].status, self._last_source(perp_trades)),
            "footprint": (perp["footprint"].score, perp["footprint"].status, self._last_source(perp_trades)),
            "cvd": (cvd_value, VALID if cvd_value is not None else INVALID, self._last_source(perp_trades)),
            "ofi": (ofi_value, VALID if ofi_value is not None else INVALID, self._last_source(delta_book)),
            "oi": (oi_value, VALID if oi_value is not None else INVALID, self._last_source(oi_rows)),
            "funding": (funding_value, VALID if funding_value is not None else INVALID, self._last_source(funding)),
        }

        statuses = self._contract_rows(
            stamp=stamp,
            last_reset=last_reset,
            warmup=warmup,
            values=values,
            feature_rows=feature_rows,
            feature_meta=feature_meta,
            decision_id=make_decision_id(cfg.symbol, stamp, source),
        )

        all_five_valid = all(
            statuses[name] == VALID
            for name in ("options_flow", "oi_funding", "market_structure", "order_flow", "footprint")
        )
        confirmed = all_five_valid and trigger.triggered and not trigger.provenance.reference_only
        confirmation_state = "CONFIRMED" if confirmed else "NOT_CONFIRMED"
        channel_scores = [
            perp["oi_funding"].score,
            perp["market_structure"].score,
            perp["order_flow"].score,
            perp["footprint"].score,
        ]
        valid_scores = [s for s in channel_scores if s is not None]
        if options_feature.score is not None:
            valid_scores.append(options_feature.score)
        bias = "NEUTRAL"
        if valid_scores:
            mean = sum(valid_scores) / len(valid_scores)
            bias = "BULLISH" if mean > 55.0 else ("BEARISH" if mean < 45.0 else "NEUTRAL")
        conflict = 0.0
        if valid_scores:
            bull = sum(1 for s in valid_scores if s > 60.0)
            bear = sum(1 for s in valid_scores if s < 40.0)
            conflict = 100.0 if bull and bear else 0.0

        # D-13: signed per-option-type dealer exposure (GEX / gamma flip / vanna /
        # charm) under the declared SHORT_CALLS_LONG_PUTS convention. Previously
        # gex was summed with dealer_sign=-1 for calls AND puts, which is always
        # <= 0, so the flip could never be valid and all three values were dropped
        # before scoring. See features/options_exposure.py for the full contract.
        exposure = dealer_options_exposure(
            option_rows,
            spot=price_now,
            now_ms=int(stamp),
            multiplier=float(getattr(cfg, "contract_multiplier", 1.0)),
        )
        gex = exposure.net_gex
        gamma_flip = exposure.gamma_flip
        vanna = exposure.net_vanna
        charm = exposure.net_charm
        liquidity_state = (
            "NO_BOOK"
            if latest_book is None
            else ("DEPTH_OK" if min(float(latest_book["bid_size"]), float(latest_book["ask_size"])) >= cfg.min_depth else "DEPTH_THIN")
        )
        data_quality = max(0.0, 100.0 - 20.0 * (5 - len(valid_scores)))
        options_valid = statuses["options_flow"] == VALID
        delta_fresh = trigger.reason != "DELTA_BOOK_STALE_OR_MISSING"

        score = self._score(
            state=state,
            cvd_value=cvd_value,
            data_quality=data_quality,
            confirmed=confirmed,
            conflict=conflict,
            bias=bias,
            liquidity_state=liquidity_state,
            options_valid=options_valid,
            delta_fresh=delta_fresh,
            regime=self._regime(price_now, price_ref),
            options_exposure=exposure,
        )

        failures: List[str] = []
        if cfg.kill_switch:
            failures.append("KILL_SWITCH_ACTIVE")
        if warmup:
            failures.append(WARMUP_INCOMPLETE)
        if score.blocked_by_data_quality:
            failures.append("DATA_QUALITY_BELOW_MIN")
        if not options_valid:
            failures.append("DERIBIT_OPTIONS_STALE")
        if not delta_fresh:
            failures.append("DELTA_STALE")
        for name, status in statuses.items():
            if status in (INVALID, WARMUP_INCOMPLETE):
                failures.append(f"FEATURE_INVALID:{name}")

        snapshot = self._snapshot(delta_book[-1] if delta_book else None)
        request = OrderRequest(
            side="BUY",
            quantity=cfg.max_order_size,
            order_type="MARKET",
            limit_price=None,
            decision_time=stamp,
            max_spread_bps=cfg.max_regime_spread_bps,
            max_depth_fraction=cfg.top3_depth_fraction,
            max_quote_age_ms=cfg.max_quote_age_ms,
        )
        micro = self._sim.check_micro_gates(request, snapshot) if snapshot else None
        can_execute, _ = state.can_execute()

        # ARCH-04 / DEC-017: a candidate requires a valid Deribit reference AND a
        # valid Binance/Bybit global-perp reference AND a fresh Delta trigger.
        # Previously only the Deribit (`options_valid`) and Delta (`delta_fresh`)
        # pillars gated `tradable`, so a STALE or INVALID reference pillar
        # (oi_funding / market_structure / order_flow / footprint) could still be
        # authorised — the missing channel silently scored as neutral 50. This
        # adds the already-computed pillar-validity gate; it strengthens the
        # condition and never relaxes a threshold or a freshness rule.
        tradable = (
            score.decision == TradeDecision.TRADE_CANDIDATE
            and all_five_valid
            and options_valid
            and delta_fresh
            and not warmup
            and not cfg.kill_switch
            and micro is not None
            and micro.passed
            and can_execute
        )
        if not tradable:
            if score.decision != TradeDecision.TRADE_CANDIDATE:
                failures.append("SCORE_BELOW_ENTRY")
            elif not can_execute:
                failures.append("EXECUTION_TRIGGER_REQUIRED")
            if micro is not None:
                failures.extend(micro.reasons)
            if not failures:
                failures.append("SCORE_BELOW_ENTRY")

        final_decision = TRADE if tradable else NO_TRADE
        primary, secondary = select_reasons(failures)
        if final_decision == TRADE:
            primary, secondary = TRADE_CONFIRMED, tuple()

        freshness_gate = "PASS" if options_valid and delta_fresh and not warmup else "FAIL"
        validity_gate = "PASS" if all(s == VALID for s in statuses.values()) else "FAIL"
        risk_gate = "FAIL" if cfg.kill_switch or abs(position) >= cfg.max_position else "PASS"
        execution_gate = "PASS" if final_decision == TRADE else "FAIL"

        blocker_gates = [
            gate
            for gate, value in (
                ("freshness_gate", freshness_gate),
                ("feature_validity_gate", validity_gate),
                ("risk_gate", risk_gate),
                ("execution_gate", execution_gate),
            )
            if value == "FAIL"
        ]
        near_miss = default_near_miss(
            score_shortfall=max(0.0, float(self._thresholds.min_institutional_score) - score.final_score),
            trigger_distance_bps=float(spread_bps or 0.0) / 2.0,
            nearest_trigger=trigger.reason,
            blocking_gates=blocker_gates,
            components_at_threshold={
                key: (None if value is None else round(float(value), 6))
                for key, value in (
                    ("options_flow", options_feature.score),
                    ("oi_funding", perp["oi_funding"].score),
                    ("market_structure", perp["market_structure"].score),
                    ("order_flow", perp["order_flow"].score),
                    ("footprint", perp["footprint"].score),
                )
            },
        )

        # Preserve the D-13 inputs needed by the independent score auditor.
        # Net charm alone cannot recover net / sum(abs(row)); keep the imbalance
        # unrounded (OptionsExposure.as_row() is a display representation).
        audit_payload = json.loads(near_miss)
        audit_payload["options_exposure"] = {
            "net_gex": exposure.net_gex,
            "n_strikes": exposure.n_strikes,
            "charm_available": exposure.charm_available,
            "charm_imbalance": exposure.charm_imbalance,
            "flip_valid": exposure.flip_valid,
            "convention": exposure.convention,
            "labels": list(exposure.labels),
        }
        near_miss = json.dumps(audit_payload, sort_keys=True, separators=(",", ":"))

        sim = self._simulate(
            ordered=ordered,
            stamp=stamp,
            snapshot=snapshot,
            tracker=tracker,
            final_decision=final_decision,
        )

        row: Dict[str, Any] = {
            "decision_id": make_decision_id(cfg.symbol, stamp, source),
            "timestamp_utc": iso_utc(stamp),
            "symbol": cfg.symbol,
            "deribit_reference_state": f"OPTIONS_REFERENCE:{options_feature.status};reference_only=True",
            "binance_perp_reference_state": (
                f"GLOBAL_PERP_REFERENCE:{perp['oi_funding'].status};reference_only=True;"
                f"proxy_only={perp['oi_funding'].provenance.proxy_only}"
            ),
            "delta_trigger_state": f"EXECUTION_TRIGGER:{trigger.reason};reference_only=False",
            "confirmation_state": confirmation_state,
            "last_price": price_now,
            "best_bid": best_bid,
            "best_ask": best_ask,
            "spread_bps": spread_bps,
            "cvd": cvd_value,
            "cvd_age_ms": self._age(stamp, values["cvd"][2]),
            "ofi": ofi_value,
            "ofi_age_ms": self._age(stamp, values["ofi"][2]),
            "oi": oi_value,
            "oi_age_ms": self._age(stamp, values["oi"][2]),
            "funding": funding_value,
            "funding_age_ms": self._age(stamp, values["funding"][2]),
            "liquidity_state": liquidity_state,
            "regime_state": self._regime(price_now, price_ref),
            "option_state_id": self._option_state_id(option_rows),
            "gex": gex,
            "vanna": vanna,
            "charm": charm,
            "gamma_flip": gamma_flip,
            "institutional_score": float(score.final_score),
            "location_state": "AT_TRIGGER" if trigger.triggered else "AWAY_FROM_TRIGGER",
            "freshness_gate": freshness_gate,
            "feature_validity_gate": validity_gate,
            "risk_gate": risk_gate,
            "execution_gate": execution_gate,
            "kill_switch_state": "TRIGGERED" if cfg.kill_switch else "ARMED",
            "final_decision": final_decision,
            "primary_reason": primary,
            "secondary_reasons": list(secondary),
            "distance_to_trigger_json": near_miss,
            "sim_entry": sim["entry"],
            "sim_exit": sim["exit"],
            "sim_fee": sim["fee"],
            "sim_slippage": sim["slippage"],
            "sim_latency": sim["latency"],
            "sim_fill_status": sim["status"],
            "replay_source": source,
        }
        return row

    # ------------------------------------------------------------------ pieces
    @property
    def _asset_root(self) -> str:
        return self.config.symbol.split("USD")[0]

    def _last_source(self, events: Sequence[CanonicalEvent]) -> Optional[Tuple[int, int]]:
        if not events:
            return None
        last = events[-1]
        return int(last.event_timestamp), int(last.receive_timestamp)

    @staticmethod
    def _age(stamp: int, source: Optional[Tuple[int, int]]) -> Optional[int]:
        if source is None:
            return None
        return max(0, int(stamp) - int(source[1]))

    def _last_price(self, known: Sequence[CanonicalEvent]) -> Optional[float]:
        price = None
        for event in known:
            if event.event_type == "BOOK" and event.venue == "delta":
                bid = float(event.payload.get("best_bid") or 0.0)
                ask = float(event.payload.get("best_ask") or 0.0)
                if bid > 0 and ask > 0:
                    price = (bid + ask) / 2.0
            elif event.event_type == "TRADE" and event.venue == "delta":
                value = event.payload.get("price")
                if value is not None:
                    price = float(value)
        return price

    @staticmethod
    def _regime(price_now: Optional[float], price_ref: Optional[float]) -> str:
        if price_now is None or price_ref is None:
            return "UNKNOWN"
        if price_now > price_ref:
            return "TREND_UP"
        if price_now < price_ref:
            return "TREND_DOWN"
        return "RANGE"

    @staticmethod
    def _chain_gex(
        option_rows: Sequence[Mapping[str, Any]], spot: Optional[float]
    ) -> Tuple[Optional[float], Optional[float]]:
        """(net GEX, gamma flip) — delegates to the single D-13 implementation.

        Retained as a thin entry point so no divergent second GEX path exists.
        The previous body applied `dealer_sign=-1` to calls *and* puts, which made
        every value non-positive so the flip could never be found; the corrected
        maths lives in `features/options_exposure.py`.
        """
        exposure = dealer_options_exposure(
            list(option_rows or []), spot=spot, now_ms=0
        )
        return exposure.net_gex, exposure.gamma_flip

    @staticmethod
    def _chain_greek(
        option_rows: Sequence[Mapping[str, Any]], field: str
    ) -> Optional[float]:
        weights = 0.0
        total = 0.0
        for row in option_rows:
            value = row.get(field)
            if value is None:
                return None
            weight = max(float(row.get("open_interest") or 0.0), 1.0)
            total += float(value) * weight
            weights += weight
        return None if weights == 0.0 else float(total / weights)

    @staticmethod
    def _option_state_id(option_rows: Sequence[Mapping[str, Any]]) -> str:
        if not option_rows:
            return "MISSING"
        payload = sorted(
            (
                row.get("strike"),
                row.get("expiry"),
                row.get("option_type"),
                row.get("implied_volatility"),
                row.get("delta"),
                row.get("open_interest"),
            )
            for row in option_rows
        )
        digest = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()
        return f"OPT-{digest[:12]}"

    def _snapshot(self, latest: Optional[CanonicalEvent]) -> Optional[MarketSnapshot]:
        if latest is None:
            return None
        payload = latest.payload
        bid_size = float(payload.get("bid_size") or 0.0)
        ask_size = float(payload.get("ask_size") or 0.0)
        # The capture is top-of-book only: the visible depth is a single level,
        # so top-3 depth is the visible size (conservative, never inflated).
        return MarketSnapshot(
            timestamp=int(latest.receive_timestamp),
            best_bid=float(payload["best_bid"]),
            best_ask=float(payload["best_ask"]),
            bid_size=bid_size,
            ask_size=ask_size,
            top3_bid_depth=bid_size,
            top3_ask_depth=ask_size,
        )

    def _contract_rows(
        self,
        *,
        stamp: int,
        last_reset: int,
        warmup: bool,
        values: Mapping[str, Tuple[Optional[float], str, Optional[Tuple[int, int]]]],
        feature_rows: List[Dict[str, Any]],
        feature_meta: List[Dict[str, Any]],
        decision_id: str,
    ) -> Dict[str, str]:
        cfg = self.config
        statuses: Dict[str, str] = {}
        for name, (value, _, source) in values.items():
            meta = _FEATURE_META[name]
            maximum_age = cfg.max_feature_age_ms
            if name == "oi":
                maximum_age = cfg.oi_max_age_ms
            elif name == "funding":
                maximum_age = cfg.funding_max_age_ms
            event_ts, receive_ts = source if source else (stamp, stamp)
            check = classify_feature(
                value,
                event_timestamp=event_ts,
                receive_timestamp=receive_ts,
                decision_timestamp=stamp,
                maximum_age=maximum_age,
                last_reset_ts=last_reset,
                lookback=cfg.warmup_lookback_ms if last_reset else 0,
                feature_name=name,
            )
            status = check.status
            if warmup and status == VALID:
                status = WARMUP_INCOMPLETE
            if value is None or source is None:
                # A score without a knowable source event cannot be validated.
                status = INVALID
            row = make_contract_row(
                feature_name=name,
                definition_version="4.0.0",
                source_venue=meta["venue"],
                instrument_id=cfg.symbol,
                raw_fields=meta["raw"],
                unit=meta["unit"],
                sign_convention=meta["sign"],
                normalization="none",
                event_timestamp=event_ts,
                receive_timestamp=receive_ts,
                maximum_age=maximum_age,
                lookback=cfg.warmup_lookback_ms,
                last_reset_ts=last_reset,
            )
            row["validation_status"] = status
            row["calculation_hash"] = calculation_hash(row)
            feature_rows.append(row)
            statuses[name] = status
            feature_meta.append(
                {
                    "age_ms": None if source is None else max(0, stamp - receive_ts),
                    "decision_timestamp": stamp,
                    "decision_id": decision_id,
                }
            )
        return statuses

    def _build_features(
        self, feature_rows: List[Dict[str, Any]], feature_meta: List[Dict[str, Any]]
    ) -> pl.DataFrame:
        frame = contract_frame(feature_rows)
        if frame.height == 0:
            return frame
        return frame.with_columns(
            pl.Series("age_ms", [m["age_ms"] for m in feature_meta], dtype=pl.Int64),
            pl.Series(
                "decision_timestamp",
                [m["decision_timestamp"] for m in feature_meta],
                dtype=pl.Int64,
            ),
            pl.Series("decision_id", [m["decision_id"] for m in feature_meta], dtype=pl.Utf8),
        )

    def _score(
        self,
        *,
        state: ThreePillarState,
        cvd_value: Optional[float],
        data_quality: float,
        confirmed: bool,
        conflict: float,
        bias: str,
        liquidity_state: str,
        options_valid: bool,
        delta_fresh: bool,
        regime: str,
        options_exposure: Any = None,
    ) -> Any:
        return build_institutional_score(
            state=state,
            options_exposure=options_exposure,
            cvd_value=cvd_value,
            data_quality=data_quality,
            confirmed=confirmed,
            conflict=conflict,
            bias=bias,
            liquidity_state=liquidity_state,
            options_valid=options_valid,
            delta_fresh=delta_fresh,
            regime=regime,
            scorer=self._scorer,
            asset=self._asset_root,
        )

    def _simulate(
        self,
        *,
        ordered: Sequence[CanonicalEvent],
        stamp: int,
        snapshot: Optional[MarketSnapshot],
        tracker: PositionTracker,
        final_decision: str,
    ) -> Dict[str, Any]:
        empty = {
            "entry": None,
            "exit": None,
            "fee": None,
            "slippage": None,
            "latency": None,
            "status": "NOT_SIMULATED",
        }
        if final_decision != TRADE:
            return empty
        cfg = self.config
        future = [
            e
            for e in ordered
            if e.receive_timestamp > stamp
            and e.event_type == "BOOK"
            and e.venue == "delta"
        ]
        if snapshot is None and not future:
            return {**empty, "status": "REJECTED"}
        snapshots: List[MarketSnapshot] = []
        if snapshot is not None:
            snapshots.append(snapshot)
        for event in future:
            payload = event.payload
            snapshots.append(
                MarketSnapshot(
                    timestamp=int(event.receive_timestamp),
                    best_bid=float(payload["best_bid"]),
                    best_ask=float(payload["best_ask"]),
                    bid_size=float(payload.get("bid_size") or 0.0),
                    ask_size=float(payload.get("ask_size") or 0.0),
                    top3_bid_depth=float(payload.get("bid_size") or 0.0),
                    top3_ask_depth=float(payload.get("ask_size") or 0.0),
                )
            )
        trades = [
            TradePrint(
                timestamp=int(event.receive_timestamp),
                price=float(event.payload["price"]),
                size=float(event.payload.get("size") or 0.0),
                aggressor=str(event.payload.get("aggressor") or ""),
            )
            for event in ordered
            if event.receive_timestamp > stamp
            and event.event_type == "TRADE"
            and event.venue == "delta"
            and "price" in event.payload
        ]
        quantity = min(cfg.max_order_size, max(cfg.max_position - abs(tracker.quantity), 0.0))
        if quantity <= 0.0:
            return {**empty, "status": "REJECTED"}
        entry = self._sim.execute(
            OrderRequest(
                side="BUY",
                quantity=quantity,
                order_type="MARKET",
                limit_price=None,
                decision_time=stamp,
                max_spread_bps=cfg.max_regime_spread_bps,
                max_depth_fraction=cfg.top3_depth_fraction,
                max_quote_age_ms=cfg.max_quote_age_ms,
            ),
            snapshots,
            trades=trades,
        )
        if entry.filled_qty <= 0.0:
            return {
                "entry": None,
                "exit": None,
                "fee": entry.fees,
                "slippage": entry.slippage,
                "latency": entry.latency_ms,
                "status": entry.status,
            }
        tracker.apply_fill("BUY", entry.filled_qty, entry.avg_price, fee=entry.fees)
        exit_at = stamp + cfg.exit_after_ms
        exit_snapshots = [s for s in snapshots if s.timestamp >= exit_at]
        exit_result = self._sim.execute(
            OrderRequest(
                side="SELL",
                quantity=entry.filled_qty,
                order_type="MARKET",
                limit_price=None,
                decision_time=exit_at,
                max_spread_bps=cfg.max_regime_spread_bps,
                max_depth_fraction=cfg.top3_depth_fraction,
                max_quote_age_ms=cfg.max_quote_age_ms,
            ),
            exit_snapshots,
            trades=trades,
        )
        fee = float(entry.fees)
        slippage = float(entry.slippage)
        exit_price = None
        if exit_result.filled_qty > 0.0:
            tracker.apply_fill("SELL", exit_result.filled_qty, exit_result.avg_price, fee=exit_result.fees)
            fee += float(exit_result.fees)
            slippage += float(exit_result.slippage)
            exit_price = exit_result.avg_price
        return {
            "entry": entry.avg_price,
            "exit": exit_price,
            "fee": fee,
            "slippage": slippage,
            "latency": entry.latency_ms,
            "status": entry.status,
        }


def _score_or(value: Optional[float], default: float) -> float:
    return default if value is None else float(value)


def build_institutional_score(
    *,
    state: ThreePillarState,
    cvd_value: Optional[float],
    data_quality: float,
    confirmed: bool,
    conflict: float,
    bias: str,
    liquidity_state: str,
    options_valid: bool,
    delta_fresh: bool,
    regime: str,
    scorer: InstitutionalScorer,
    asset: str = "BTC",
    decision_ts: Optional[int] = None,
    options_exposure: Any = None,
) -> Any:
    """The ONE `ThreePillarState -> ScoreInputs -> InstitutionalScorer` mapping.

    Extracted verbatim from `ReplayEngine._score` so Phase 4 replay and Phase 6
    walk-forward share a single implementation instead of a second scorer.

    ``decision_ts`` (audit defect D-15): when supplied, the returned record's
    ``ts_ms`` is replaced by the market/decision timestamp, so replay and
    walk-forward comparisons are reproducible. The scorer's own arithmetic is
    untouched and production behaviour is unchanged (it is still the same call).
    """
    # ── D-13: Deribit options exposure → bounded directional sub-scores ──────
    # Only CHARM is treated as directional: time always flows forward, so the
    # sign of the aggregate dealer charm fixes the direction of forced hedging.
    # VANNA is directional only given a signed IV-change forecast, which the data
    # does not carry, so it is reported as exposure but never scored. GEX is a
    # signed exposure curve with an ASSUMED dealer sign; it is consumed only
    # through the validated gamma-flip flag, never as a fabricated direction.
    charm_score: Optional[float] = None
    flip_valid = False
    dealer_available = False
    if options_exposure is not None:
        flip_valid = bool(getattr(options_exposure, "flip_valid", False))
        dealer_available = bool(getattr(options_exposure, "dealer_positioning_available", False))
        imbalance = getattr(options_exposure, "charm_imbalance", None)
        if getattr(options_exposure, "charm_available", False) and imbalance is not None:
            charm_score = exposure_to_score(imbalance, reference=1.0)

    available = {
        "dealer_positioning": dealer_available,
        "spot_perp_cvd": cvd_value is not None,
        "options_flow": state.options_flow.score is not None,
        "oi_funding": state.oi_funding.score is not None,
        "liquidity_liq": liquidity_state != "NO_BOOK",
        "market_structure": state.market_structure.score is not None,
        "order_flow": state.order_flow.score is not None,
        # Vanna is NOT directional without an IV-change forecast → the combined
        # vanna+charm weight stays disabled to avoid double-counting charm.
        "vanna_charm": False,
        "cross_exchange": True,
        "footprint": state.footprint.score is not None,
    }
    cvd_score = 50.0
    if cvd_value is not None:
        scale = max(abs(cvd_value), 1.0)
        cvd_score = 50.0 + 50.0 * math.tanh(cvd_value / scale)
    inputs = ScoreInputs(
        gex_score=50.0,
        vanna_score=50.0,
        charm_score=50.0 if charm_score is None else charm_score,
        gex_flip_valid=flip_valid,
        cvd_score=cvd_score,
        options_flow_score=_score_or(state.options_flow.score, 50.0),
        oi_funding_score=_score_or(state.oi_funding.score, 50.0),
        liquidity_score=100.0
        if liquidity_state == "DEPTH_OK"
        else (30.0 if liquidity_state == "DEPTH_THIN" else 0.0),
        liquidation_score=50.0,
        market_structure_score=_score_or(state.market_structure.score, 50.0),
        orderflow_score=_score_or(state.order_flow.score, 50.0),
        vanna_charm_combined=50.0,
        cross_exchange_confirmation=100.0 if confirmed else 0.0,
        cross_exchange_conflict=conflict,
        footprint_score=_score_or(state.footprint.score, 50.0),
        data_quality_score=data_quality,
        deribit_options_fresh=options_valid,
        delta_fresh=delta_fresh,
        bias=bias,
        regime=regime,
        component_available=available,
    )
    result = scorer.compute(inputs, asset=asset)
    if decision_ts is not None:
        # D-15 boundary normalisation: market/decision time, never wall clock.
        result.ts_ms = float(int(decision_ts))
    return result
