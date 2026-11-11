"""Phase 5 — parity-frame builders for the two orchestration paths.

Both builders normalise a decision into the same 46-column frame.  The decision
kernel is shared production code, so the fields derived from a decision are
expected to match; what differs between the paths is *when* the decision became
possible (the streaming cursor vs the batch clock) and whether it survived the
CSV journal round-trip.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from typing import Any, Dict, Iterable, List, Mapping, Sequence

import polars as pl

from parity.frames import (
    PIPELINE_PAPER,
    PIPELINE_REPLAY,
    build_parity_frame,
)
from parity.hashes import hash_event_stream
from parity.score_reconstruct import reconstruct_score
from replay.events import CanonicalEvent
from replay.engine import ReplayConfig

FEATURE_VERSION = "4.0.0"
SCORER_VERSION = "institutional_scorer.v3"
EXECUTION_MODEL_VERSION = "phase4-simulator.v1"
MODEL_VERSION = (
    f"features:{FEATURE_VERSION}|scorer:{SCORER_VERSION}|execution:{EXECUTION_MODEL_VERSION}"
)


def config_hash(config: ReplayConfig, *, model_version: str = MODEL_VERSION) -> str:
    payload = json.dumps(
        {"config": asdict(config), "model_version": model_version},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def decision_stamp(decision_id: str) -> int:
    """Extract the decision clock from a ledger id (``SYM:MS:SOURCE``) or a
    parity id (``SYM:MS``)."""
    parts = str(decision_id).split(":")
    if len(parts) < 2:
        raise ValueError(f"unexpected decision_id {decision_id!r}")
    return int(parts[1])


def parity_decision_id(symbol: str, timestamp_ms: int) -> str:
    """Pipeline-independent identity for a decision.

    The ledger id embeds its producer (``BTCUSD:<ms>:PHASE2_REPLAY``). Parity
    compares two orchestrations of the same decision clock, so the comparison
    key must be ``symbol:timestamp``; provenance stays in the ``pipeline``
    column. Keeping the source in the key would make a controlled parity run
    report zero shared decisions no matter how identical the outputs are.
    """
    return f"{symbol}:{int(timestamp_ms)}"


def known_stats(
    ordered: Sequence[CanonicalEvent], stamp: int
) -> tuple[str, int, int]:
    known = [event for event in ordered if event.receive_timestamp <= stamp]
    last_receive = max((int(event.receive_timestamp) for event in known), default=0)
    return hash_event_stream(known), len(known), last_receive


def parity_row_from_ledger(
    row: Mapping[str, Any],
    *,
    event_stream_hash: str,
    n_events_known: int,
    last_receive_ts: int,
    pipeline: str,
    cfg_hash: str,
    model_version: str = MODEL_VERSION,
) -> Dict[str, Any]:
    """Map one ledger row onto the parity contract."""
    score = reconstruct_score(row)
    timestamp_ms = decision_stamp(row["decision_id"])
    return {
        "decision_id": parity_decision_id(row["symbol"], timestamp_ms),
        "timestamp_ms": timestamp_ms,
        "symbol": str(row["symbol"]),
        "event_stream_hash": event_stream_hash,
        "n_events_known": int(n_events_known),
        "last_receive_ts": int(last_receive_ts),
        "market_state_hash": "",
        "last_price": row["last_price"],
        "best_bid": row["best_bid"],
        "best_ask": row["best_ask"],
        "spread_bps": row["spread_bps"],
        "liquidity_state": row["liquidity_state"],
        "regime_state": row["regime_state"],
        "option_state_id": row["option_state_id"],
        "feature_hash": "",
        "cvd": row["cvd"],
        "cvd_age_ms": row["cvd_age_ms"],
        "ofi": row["ofi"],
        "ofi_age_ms": row["ofi_age_ms"],
        "oi": row["oi"],
        "oi_age_ms": row["oi_age_ms"],
        "funding": row["funding"],
        "funding_age_ms": row["funding_age_ms"],
        "score_hash": "",
        "institutional_score": row["institutional_score"],
        "raw_score": score.raw_score,
        "correlation_adjusted_score": score.correlation_adjusted_score,
        "component_json": score.component_json,
        "freshness_gate": row["freshness_gate"],
        "feature_validity_gate": row["feature_validity_gate"],
        "risk_gate": row["risk_gate"],
        "execution_gate": row["execution_gate"],
        "kill_switch_state": row["kill_switch_state"],
        "final_decision": row["final_decision"],
        "primary_reason": row["primary_reason"],
        "secondary_reasons": list(row["secondary_reasons"] or []),
        "confirmation_state": row["confirmation_state"],
        "sim_entry": row["sim_entry"],
        "sim_exit": row["sim_exit"],
        "sim_fee": row["sim_fee"],
        "sim_slippage": row["sim_slippage"],
        "sim_latency": row["sim_latency"],
        "sim_fill_status": row["sim_fill_status"],
        "pipeline": pipeline,
        "config_hash": cfg_hash,
        "model_version": model_version,
    }


def build_replay_parity_frame(
    ledger: pl.DataFrame,
    ordered: Sequence[CanonicalEvent],
    *,
    config: ReplayConfig,
    pipeline: str = PIPELINE_REPLAY,
    model_version: str = MODEL_VERSION,
) -> pl.DataFrame:
    cfg_hash = config_hash(config, model_version=model_version)
    rows: List[Dict[str, Any]] = []
    for row in ledger.iter_rows(named=True):
        stamp = decision_stamp(row["decision_id"])
        stream_hash, n_known, last_receive = known_stats(ordered, stamp)
        rows.append(
            parity_row_from_ledger(
                row,
                event_stream_hash=stream_hash,
                n_events_known=n_known,
                last_receive_ts=last_receive,
                pipeline=pipeline,
                cfg_hash=cfg_hash,
                model_version=model_version,
            )
        )
    return build_parity_frame(rows)


def build_paper_parity_frame(
    decisions: Iterable[Any],
    *,
    config: ReplayConfig,
    pipeline: str = PIPELINE_PAPER,
    model_version: str = MODEL_VERSION,
) -> pl.DataFrame:
    cfg_hash = config_hash(config, model_version=model_version)
    rows = [
        parity_row_from_ledger(
            decision.row,
            event_stream_hash=decision.event_stream_hash,
            n_events_known=decision.n_events_known,
            last_receive_ts=decision.last_receive_ts,
            pipeline=pipeline,
            cfg_hash=cfg_hash,
            model_version=model_version,
        )
        for decision in decisions
    ]
    return build_parity_frame(rows)
