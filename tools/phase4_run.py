#!/usr/bin/env python
"""Phase 4 — deterministic replay, execution simulation and cross-checks.

Replays the bounded Phase 2 P2-15 capture (Delta L2/trades, Deribit options
chain, Binance OI/funding reference) through the Phase 3 three-pillar engine
twice, proves hash/frame identity, runs hftbacktest / NautilusTrader / Numba
cross-checks on the same slice, and writes the eight required deliverables.

No exchange connection is opened and no order is ever placed.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import sys
import time
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from execution.crosscheck import (  # noqa: E402
    numba_ofi_parity,
    run_hftbacktest_slice,
    run_nautilus_slice,
)
from features.contracts import WARMUP_INCOMPLETE, classify_feature  # noqa: E402
from features.math_checks import implied_vol_normalize  # noqa: E402
from replay.engine import ReplayConfig, ReplayEngine, ReplayResult  # noqa: E402
from replay.events import CanonicalEvent, detect_session_resets, order_events  # noqa: E402
from replay.reasons import NO_TRADE, TRADE, TRADE_CONFIRMED  # noqa: E402
from validation.phase4_reports import generate_phase4_reports  # noqa: E402

CASE_L2 = Path("D:/Crypto_Algo_Resources/tmp/phase2_p2_15_l2_20261101/normalized")
CASE_LIVE = Path("D:/Crypto_Algo_Resources/tmp/phase2_p2_15_live_20261101/normalized")
LAKE = Path("D:/Crypto_Algo_Resources/data/phase2/normalized")

REFERENCE_SYMBOL = "BTCUSDT"
FEATURE_VERSION = "4.0.0"
SCORER_VERSION = "institutional_scorer.v3"
EXECUTION_MODEL_VERSION = "phase4-simulator.v1"
DATA_MANIFEST_VERSION = "p2-15-20261101+ref-lake"
WARMUP_POLICY = "receive_gap_reset+5000ms_no_lookahead"


def _first(pattern: str) -> Path:
    matches = sorted(glob.glob(pattern))
    if not matches:
        raise FileNotFoundError(pattern)
    return Path(matches[0])


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical(
    event_ms: int, receive_ms: int, venue: str, instrument: str, kind: str,
    index: int, prefix: str, payload: Dict[str, Any], stats: Dict[str, int],
) -> CanonicalEvent:
    """Preserve original clocks or refuse the event; never repair chronology."""
    if any(isinstance(value, bool) or not isinstance(value, int) or value <= 0
           for value in (event_ms, receive_ms)):
        raise ValueError(f"{prefix}:{index}: missing/invalid original event or receipt time")
    event = int(event_ms)
    receive = int(receive_ms)
    if event > receive:
        raise ValueError(f"{prefix}:{index}: event time exceeds receipt; clocks not repaired")
    return CanonicalEvent(
        event_timestamp=event,
        receive_timestamp=receive,
        venue=venue,
        instrument=instrument,
        event_type=kind,
        sequence_id=index,
        source_row_id=f"{prefix}:{index}",
        payload=payload,
    )


def _float_or_none(value: Any) -> Any:
    return None if value is None else float(value)


def _verify_timestamp_provenance(frame: pl.DataFrame, kind: str, path: Path) -> None:
    """Refuse unverified native reference clocks before constructing replay events.

    Match each normalized observation against a checksummed raw JSONL payload and
    its actual local response receipt. Only native event fields are admitted;
    summary creation_timestamp and interval publication estimates are not events.
    No acceptance flag, modeled lag or timestamp substitution can bypass this.
    """
    from replay.reference_trades import checked_path

    def fail(reason):
        raise ValueError(f"TIMESTAMP_PROVENANCE_REJECTED:{kind}:{path}: {reason}")

    if frame.is_empty():
        fail('required channel is empty')

    def millis(value):
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('receipt has no timezone')
        return int(parsed.astimezone(timezone.utc).timestamp() * 1000)

    # Cache identities per immutable raw file, not a full-file scan for each row.
    cache = {}
    for row in frame.iter_rows(named=True):
        event, receive = row.get('event_timestamp_utc'), row.get('receive_timestamp_utc')
        if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in (event, receive)):
            fail('missing/invalid original event or receipt time')
        if event > receive:
            fail('event time exceeds receipt; clocks not repaired')
        venue = 'deribit' if kind == 'OPTION_CHAIN' else 'binance'
        if row.get('source_venue') != venue:
            fail('source venue mismatch')
        source, digest = row.get('source_file'), row.get('source_payload_sha256')
        if not source or not digest:
            fail('missing raw source file/payload checksum')
        raw_path = checked_path(Path(source))
        if not raw_path.is_file():
            fail('raw source file unavailable')
        if raw_path not in cache:
            identities = set()
            with raw_path.open(encoding='utf-8') as handle:
                for line in handle:
                    record = json.loads(line)
                    payload = record.get('payload')
                    checksum = hashlib.sha256(json.dumps(payload, sort_keys=True,
                        separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
                    if checksum != record.get('payload_sha256'):
                        fail('raw payload checksum mismatch')
                    meta = record.get('meta') or {}
                    actual = meta.get('actual_local_receive_ms')
                    if actual is None and meta.get('local_receive_utc'):
                        actual = millis(meta['local_receive_utc'])
                    # Fetch time alone may be calibrated/modelled. Demand actual
                    # receipt metadata and agreement with the raw envelope.
                    if not isinstance(actual, int) or isinstance(actual, bool):
                        continue
                    if actual != millis(record.get('fetched_at_utc')):
                        continue
                    endpoint = str(record.get('endpoint', ''))
                    data = payload.get('result', payload) if isinstance(payload, dict) else payload
                    items = data if isinstance(data, list) else [data]
                    for item in items:
                        if not isinstance(item, dict):
                            continue
                        if kind == 'OPTION_CHAIN' and '/public/ticker' in endpoint:
                            native, symbol, value = item.get('timestamp'), item.get('instrument_name'), item.get('mark_iv')
                        elif kind == 'OPEN_INTEREST' and ('/openInterest' in endpoint or '/openInterestHist' in endpoint):
                            native, symbol = item.get('time', item.get('timestamp')), item.get('symbol')
                            value = item.get('openInterest', item.get('sumOpenInterest'))
                        elif kind == 'FUNDING' and '/fundingRate' in endpoint:
                            native, symbol, value = item.get('fundingTime'), item.get('symbol'), item.get('fundingRate')
                        else:
                            continue
                        if isinstance(native, int) and not isinstance(native, bool):
                            identities.add((checksum, actual, native, symbol, _float_or_none(value)))
            cache[raw_path] = identities
        field = {'OPTION_CHAIN':'implied_volatility', 'OPEN_INTEREST':'open_interest',
                 'FUNDING':'funding_rate'}[kind]
        identity = (digest, receive, event, row.get('symbol'), _float_or_none(row.get(field)))
        if identity not in cache[raw_path]:
            fail('event/receipt/observation not verified against native raw response')


def load_events(*, reference_roots=None) -> Tuple[List[CanonicalEvent], Dict[str, Any], List[Path]]:
    stats: Dict[str, int] = {
        "clock_skew_normalized": 0,
        "book_rows": 0,
        "trade_rows": 0,
        "option_rows": 0,
        "open_interest_rows": 0,
        "funding_rows": 0,
    }
    files: List[Path] = []
    events: List[CanonicalEvent] = []

    l2_path = _first(str(CASE_L2 / "delta/l2_orderbook" / "date=*" / "*.parquet"))
    l2 = pl.read_parquet(l2_path).filter(pl.col("symbol") == "BTCUSD")
    l2 = l2.sort("receive_timestamp_utc")
    for index, row in enumerate(l2.iter_rows(named=True)):
        events.append(
            _canonical(
                row["event_timestamp_utc"], row["receive_timestamp_utc"],
                "delta", "BTCUSD", "BOOK", index, "l2",
                {
                    "best_bid": float(row["bid_price"]),
                    "best_ask": float(row["ask_price"]),
                    "bid_size": float(row["bid_size"]),
                    "ask_size": float(row["ask_size"]),
                    "is_snapshot": bool(row["is_snapshot"]),
                    "sequence_id": int(row["sequence_id"]),
                    "source_venue": "delta",
                    "proxy_only": False,
                },
                stats,
            )
        )
    stats["book_rows"] = l2.height
    files.append(l2_path)

    trade_path = _first(str(CASE_LIVE / "delta/trades" / "date=*" / "*.parquet"))
    trades = pl.read_parquet(trade_path).filter(pl.col("symbol") == "BTCUSD")
    trades = trades.sort("receive_timestamp_utc")
    for index, row in enumerate(trades.iter_rows(named=True)):
        events.append(
            _canonical(
                row["event_timestamp_utc"], row["receive_timestamp_utc"],
                "delta", "BTCUSD", "TRADE", index, "trade",
                {
                    "price": float(row["price"]),
                    "size": float(row["size"]),
                    "aggressor": str(row["side"]).upper(),
                    "trade_id": row["trade_id"],
                    "source_venue": "delta",
                    "proxy_only": False,
                },
                stats,
            )
        )
    stats["trade_rows"] = trades.height
    files.append(trade_path)

    chain_path = _first(str(CASE_LIVE / "deribit/options_chain" / "date=*" / "*.parquet"))
    chain = pl.read_parquet(chain_path).filter(pl.col("underlying") == "BTC")
    chain = chain.sort(["receive_timestamp_utc", "instrument_id"])
    _verify_timestamp_provenance(chain, 'OPTION_CHAIN', chain_path)
    for index, row in enumerate(chain.iter_rows(named=True)):
        receive = int(row["receive_timestamp_utc"])
        events.append(
            _canonical(
                row["event_timestamp_utc"], receive, "deribit", str(row["instrument_id"]), "OPTION_CHAIN",
                index, "chain",
                {
                    "instrument_id": str(row["instrument_id"]),
                    "option_type": row["option_type"],
                    "strike": _float_or_none(row["strike"]),
                    "expiry": row["expiry"],
                    "delta": _float_or_none(row["delta"]),
                    "gamma": _float_or_none(row["gamma"]),
                    "vanna": None,
                    "charm": None,
                    # Stored Deribit mark_iv retains native percentage points.
                    # D-13 model sigma is decimal; convert exactly at this boundary.
                    "implied_volatility": implied_vol_normalize(
                        _float_or_none(row["implied_volatility"]), "percent"
                    ),
                    "implied_volatility_unit": "decimal",
                    "raw_implied_volatility": _float_or_none(row["implied_volatility"]),
                    "raw_implied_volatility_unit": "percent",
                    "source_file": row["source_file"],
                    "source_payload_sha256": row["source_payload_sha256"],
                    "original_source_row_id": row.get("source_row_id"),
                    "open_interest": _float_or_none(row["open_interest"]),
                    "volume": _float_or_none(row["volume"]),
                    "taker_buy_volume": None,
                    "taker_sell_volume": None,
                    "bid_price": _float_or_none(row["bid_price"]),
                    "ask_price": _float_or_none(row["ask_price"]),
                    "source_venue": "deribit",
                    "proxy_only": True,
                },
                stats,
            )
        )
    stats["option_rows"] = chain.height
    files.append(chain_path)

    oi_path = _first(str(LAKE / "binance/futures_open_interest" / "date=*" / "*.parquet"))
    oi = pl.read_parquet(oi_path).filter(pl.col("symbol") == REFERENCE_SYMBOL)
    oi = oi.sort("event_timestamp_utc")
    _verify_timestamp_provenance(oi, 'OPEN_INTEREST', oi_path)
    for index, row in enumerate(oi.iter_rows(named=True)):
        event = int(row["event_timestamp_utc"])
        events.append(
            _canonical(
                event, row["receive_timestamp_utc"],
                "binance", REFERENCE_SYMBOL, "OPEN_INTEREST", index, "oi",
                {
                    "open_interest": float(row["open_interest"]),
                    "source_file": row["source_file"],
                    "source_payload_sha256": row["source_payload_sha256"],
                    "original_source_row_id": row.get("source_row_id"),
                    "source_venue": "binance",
                    "proxy_only": True,
                },
                stats,
            )
        )
    stats["open_interest_rows"] = oi.height
    files.append(oi_path)

    funding_path = _first(str(LAKE / "binance/futures_funding" / "date=*" / "*.parquet"))
    funding = pl.read_parquet(funding_path).filter(pl.col("symbol") == REFERENCE_SYMBOL)
    funding = funding.sort("event_timestamp_utc")
    _verify_timestamp_provenance(funding, 'FUNDING', funding_path)
    for index, row in enumerate(funding.iter_rows(named=True)):
        event = int(row["event_timestamp_utc"])
        events.append(
            _canonical(
                event, row["receive_timestamp_utc"],
                "binance", REFERENCE_SYMBOL, "FUNDING", index, "funding",
                {
                    "funding_rate": float(row["funding_rate"]),
                    "source_file": row["source_file"],
                    "source_payload_sha256": row["source_payload_sha256"],
                    "original_source_row_id": row.get("source_row_id"),
                    "source_venue": "binance",
                    "proxy_only": True,
                },
                stats,
            )
        )
    stats["funding_rows"] = funding.height
    files.append(funding_path)

    # Reference-only native tape discovery. The adapter keeps actual receipt
    # clocks and excludes stale archives; Delta trades are never substituted.
    from replay.reference_trades import select_reference_trades, coherent_reference_context
    market_receipts = [e.receive_timestamp for e in events if e.event_type in ("BOOK", "TRADE", "OPTION_CHAIN")]
    reference, reference_report = select_reference_trades(
        start_ms=min(market_receipts), end_ms=max(market_receipts), roots=reference_roots,
        max_age_ms=_config().max_feature_age_ms,
    )
    coherent = coherent_reference_context(events, reference_report['selected_venue'])
    reference_report['excluded_other_venue_slow_events'] = len(events)-len(coherent)
    reference_report['slow_reference_status'] = (
        'FALLBACK_OI_FUNDING_NOT_LOADED; FAIL_CLOSED' if reference_report['selected_venue']=='bybit'
        else 'EXISTING_PRIMARY_CONTEXT'
    )
    events = coherent
    events.extend(reference)
    stats["reference_trades"] = reference_report
    files.extend(Path(r["path"]) for r in reference_report["candidates"] if r.get("eligible", 0))
    stats["total_events"] = len(events)
    market = [e for e in events if e.event_type in ("BOOK", "TRADE", "OPTION_CHAIN")]
    stats["first_receive_ms"] = min(e.receive_timestamp for e in events)
    stats["last_receive_ms"] = max(e.receive_timestamp for e in events)
    stats["market_start_ms"] = min(e.receive_timestamp for e in market)
    stats["market_end_ms"] = max(e.receive_timestamp for e in market)
    stats["reference_receipt_model"] = "RAW_RESPONSE_VERIFIED; NO_TIMESTAMP_REPAIR"
    return events, stats, files


def _config() -> ReplayConfig:
    return ReplayConfig(
        symbol="BTCUSD",
        decision_interval_ms=5_000,
        warmup_lookback_ms=5_000,
        session_gap_ms=60_000,
        max_feature_age_ms=5_000,
        max_quote_age_ms=2_000,
        max_regime_spread_bps=20.0,
        max_order_size=0.005,
        top3_depth_fraction=0.15,
        oi_max_age_ms=600_000,
        funding_max_age_ms=28_800_000,
    )


def _run(events: Sequence[CanonicalEvent], config: ReplayConfig) -> ReplayResult:
    return ReplayEngine(config).run(events, replay_source="PHASE4_REPLAY")


def _reset_probe(
    events: Sequence[CanonicalEvent], config: ReplayConfig
) -> Dict[str, Any]:
    """Replay the same window with a 90 s feed hole to exercise reset + warmup."""
    start = int(config.decision_start_ms)
    end = int(config.decision_end_ms)
    hole_start = start + (end - start) // 3
    hole_end = hole_start + 90_000
    gapped = [
        event
        for event in events
        if not (hole_start < event.receive_timestamp <= hole_end)
    ]
    result = ReplayEngine(config).run(gapped, replay_source="PHASE4_RESET_PROBE")
    windowed = [
        event
        for event in order_events(gapped)
        if start <= event.receive_timestamp <= end
    ]
    first_receive = windowed[0].receive_timestamp
    after = [
        event.receive_timestamp for event in windowed if event.receive_timestamp > hole_end
    ]
    expected = (int(first_receive),) + ((int(min(after)),) if after else ())
    warmup_decisions = result.ledger.filter(
        pl.col("primary_reason") == WARMUP_INCOMPLETE
    ).height
    post_hole_warmup = 0
    if after:
        reset_ts = int(min(after))
        decision_ms = (
            pl.col("decision_id").str.split(":").list.get(1).cast(pl.Int64)
        )
        post_hole_warmup = result.ledger.filter(
            (decision_ms >= reset_ts)
            & (decision_ms < reset_ts + config.warmup_lookback_ms)
            & (pl.col("primary_reason") == WARMUP_INCOMPLETE)
        ).height
    return {
        "hole_start_ms": int(hole_start),
        "hole_end_ms": int(hole_end),
        "session_resets": tuple(result.session_resets),
        "expected_resets": expected,
        "reset_match": tuple(result.session_resets) == expected,
        "warmup_decisions": int(warmup_decisions),
        "post_hole_warmup": int(post_hole_warmup),
        "n_decisions": result.ledger.height,
    }


def _checklist(
    run1: ReplayResult,
    run2: ReplayResult,
    perm: ReplayResult,
    events: Sequence[CanonicalEvent],
    config: ReplayConfig,
    reset_probe: Dict[str, Any],
) -> List[Tuple[str, str, str]]:
    ledger = run1.ledger
    features = run1.features
    trades = ledger.filter(pl.col("final_decision") == TRADE)
    no_trades = ledger.filter(pl.col("final_decision") == NO_TRADE)

    deterministic = (
        run1.ledger_hash == run2.ledger_hash
        and run1.features_hash == run2.features_hash
        and run1.ledger.equals(run2.ledger)
        and run1.features.equals(run2.features)
    )
    future_inputs = features.filter(
        (pl.col("receive_timestamp") > pl.col("decision_timestamp"))
        | (pl.col("event_timestamp") > pl.col("receive_timestamp"))
    ).height
    permutation_ok = perm.ledger_hash == run1.ledger_hash

    # Resets are defined by the feed the decisions actually see, so the
    # expectation must be windowed exactly like the engine's own input.
    window_events = [
        event
        for event in order_events(events)
        if (config.decision_start_ms is None
            or event.receive_timestamp >= int(config.decision_start_ms))
        and (config.decision_end_ms is None
             or event.receive_timestamp <= int(config.decision_end_ms))
    ]
    expected_resets = (
        (int(window_events[0].receive_timestamp),)
        + detect_session_resets(window_events, config.session_gap_ms)
        if window_events
        else ()
    )
    resets_ok = (
        tuple(run1.session_resets) == expected_resets
        and reset_probe["reset_match"]
    )

    probe_ts = 1_700_000_000_000
    probe = classify_feature(
        50.0,
        event_timestamp=probe_ts - 100,
        receive_timestamp=probe_ts - 100,
        decision_timestamp=probe_ts,
        maximum_age=config.max_feature_age_ms,
        last_reset_ts=probe_ts - 1_000,
        lookback=config.warmup_lookback_ms,
        feature_name="warmup_probe",
    )
    warmup_ok = (
        probe.status == WARMUP_INCOMPLETE
        and reset_probe["post_hole_warmup"] > 0
    )

    valid_features = features.filter(pl.col("validation_status") != "INVALID")
    age_gaps = valid_features.filter(
        pl.col("age_ms").is_null()
        | pl.col("event_timestamp").is_null()
        | pl.col("receive_timestamp").is_null()
    ).height

    reason_ok = (
        no_trades.filter(
            (pl.col("primary_reason").is_null()) | (pl.col("primary_reason") == "")
        ).height
        == 0
        and trades.filter(pl.col("primary_reason") != TRADE_CONFIRMED).height == 0
        and no_trades.filter(pl.col("secondary_reasons").is_null()).height == 0
    )

    states_ok = (
        ledger.filter(
            pl.col("deribit_reference_state").is_null()
            | pl.col("binance_perp_reference_state").is_null()
            | pl.col("delta_trigger_state").is_null()
        ).height
        == 0
        and ledger.filter(
            pl.col("deribit_reference_state").str.contains("reference_only=True")
        ).height
        == ledger.height
        and ledger.filter(
            pl.col("binance_perp_reference_state").str.contains("reference_only=True")
        ).height
        == ledger.height
        and ledger.filter(
            pl.col("delta_trigger_state").str.contains("reference_only=False")
        ).height
        == ledger.height
    )

    missing_confirmation = ledger.filter(
        pl.col("cvd").is_null()
        | pl.col("ofi").is_null()
        | pl.col("oi").is_null()
        | pl.col("funding").is_null()
        | (pl.col("freshness_gate") != "PASS")
        | (pl.col("feature_validity_gate") != "PASS")
    )
    confirmation_ok = missing_confirmation.filter(
        pl.col("final_decision") == TRADE
    ).height == 0 and trades.filter(
        pl.col("confirmation_state") != "CONFIRMED"
    ).height == 0

    micro_ok = (
        trades.filter(pl.col("execution_gate") != "PASS").height == 0
        and trades.filter(pl.col("spread_bps") > config.max_regime_spread_bps).height == 0
        and trades.filter(pl.col("liquidity_state") != "DEPTH_OK").height == 0
    )

    return [
        ("1", "Two independent runs are hash-identical (features, scores, gates, simulation)",
         "PASS" if deterministic else "FAIL"),
        ("2", "Zero look-ahead: every input receive_timestamp <= decision timestamp",
         "PASS" if future_inputs == 0 and valid_features.height > 0 else "FAIL"),
        ("3", "Deterministic event ordering independent of input permutation",
         "PASS" if permutation_ok else "FAIL"),
        ("4", f"Explicit session state resets on receive-time gaps (n={len(expected_resets)})",
         "PASS" if resets_ok else "FAIL"),
        ("5", (f"Post-reset warmup quarantine emitted as FEATURE_WARMUP_INCOMPLETE "
               f"(n={reset_probe['post_hole_warmup']} after 90s gap)"),
         "PASS" if warmup_ok else "FAIL"),
        ("6", "Every feature records source timestamp and age (_age_ms)",
         "PASS" if age_gaps == 0 else "FAIL"),
        ("7", "Every NO_TRADE row has exactly one primary_reason plus secondary_reasons",
         "PASS" if reason_ok else "FAIL"),
        ("8", "deribit_reference_state recorded separately",
         "PASS" if states_ok else "FAIL"),
        ("9", "binance_perp_reference_state recorded separately and tagged reference_only",
         "PASS" if states_ok else "FAIL"),
        ("10", "delta_trigger_state recorded separately",
         "PASS" if states_ok else "FAIL"),
        ("11", "Missing data never produces a confirmation",
         "PASS" if confirmation_ok else "FAIL"),
        ("12", "Execution micro-gates enforced inside execution_gate",
         "PASS" if micro_ok else "FAIL"),
    ]


def _crosschecks(
    events: Sequence[CanonicalEvent],
) -> Dict[str, Any]:
    books = [
        {
            "best_bid": e.payload["best_bid"],
            "best_ask": e.payload["best_ask"],
            "bid_size": e.payload["bid_size"],
            "ask_size": e.payload["ask_size"],
            "event_timestamp": e.event_timestamp,
            "receive_timestamp": e.receive_timestamp,
        }
        for e in events
        if e.event_type == "BOOK"
    ]
    trade_rows = [
        {
            "price": e.payload["price"],
            "size": e.payload["size"],
            "aggressor": e.payload["aggressor"],
            "event_timestamp": e.event_timestamp,
            "receive_timestamp": e.receive_timestamp,
        }
        for e in events
        if e.event_type == "TRADE"
    ]
    first_trade_ts = min((t["event_timestamp"] for t in trade_rows), default=None)
    book_slice = (
        [b for b in books if b["event_timestamp"] >= first_trade_ts][:200]
        if first_trade_ts is not None
        else books[:200]
    )
    window_end = book_slice[-1]["event_timestamp"]
    trade_slice = [
        t
        for t in trade_rows
        if book_slice[0]["event_timestamp"] <= t["event_timestamp"] <= window_end
    ][:50]

    hft = run_hftbacktest_slice(book_slice, trade_slice)
    nautilus = run_nautilus_slice(books[:30], buy_index=2, sell_index=10, qty=1.0)
    numba = numba_ofi_parity(books[:2_000])
    return {"hftbacktest": hft, "nautilus": nautilus, "numba": numba}


def _append_evidence(
    path: Path,
    stats: Dict[str, Any],
    config_hash: str,
    dataset_checksum: str,
    run1: ReplayResult,
    run2: ReplayResult,
    cross: Dict[str, Any],
) -> None:
    lines: List[str] = ["", "REPLAY INPUTS"]
    for key in (
        "book_rows", "trade_rows", "option_rows", "open_interest_rows", "funding_rows",
        "total_events", "replay_feed_events", "replay_window_ms", "clock_skew_normalized",
    ):
        lines.append(f"  {key}: {stats[key]}")
    lines.append(
        f"  replay_window_ms: {stats['replay_start_ms']} .. {stats['replay_end_ms']} "
        f"({stats['replay_window_ms'] / 1000:.1f}s)"
    )
    lines.append(
        f"  capture_window_ms: {stats['market_start_ms']} .. {stats['market_end_ms']}"
    )
    lines.append(
        f"  reference_receipt: {stats['reference_receipt_model']}"
    )
    lines.append(f"  config_hash: {config_hash}")
    lines.append(f"  dataset_checksum: {dataset_checksum}")
    lines.append("")
    lines.append("DETERMINISM")
    lines.append(f"  run1_ledger_hash: {run1.ledger_hash}")
    lines.append(f"  run2_ledger_hash: {run2.ledger_hash}")
    lines.append(f"  run1_features_hash: {run1.features_hash}")
    lines.append(f"  run2_features_hash: {run2.features_hash}")
    lines.append(f"  frames_equal: {run1.ledger.equals(run2.ledger)}")
    lines.append(f"  decisions: {run1.summary.get('n_decisions', 0)}")
    lines.append(f"  trade: {run1.summary.get('n_trade', 0)}")
    lines.append(f"  no_trade: {run1.summary.get('n_no_trade', 0)}")
    lines.append(f"  simulated_fills: {run1.ledger.filter(pl.col('sim_fill_status') == 'FILLED').height}")
    lines.append(f"  fees_total: {run1.summary.get('fees_total', 0.0):.6f}")
    lines.append(f"  slippage_total: {run1.summary.get('slippage_total', 0.0):.6f}")
    lines.append(f"  realized_pnl: {run1.summary.get('realized_pnl', 0.0):.6f}")
    lines.append("")
    lines.append("CROSS-CHECKS")
    hft = cross["hftbacktest"]
    lines.append(
        f"  hftbacktest: status={hft.get('status')} exec_qty={hft.get('exec_qty')} "
        f"feed_rows={hft.get('n_feed_rows')} queue={hft.get('assumptions', {}).get('queue_model')} "
        f"latency_ns={hft.get('assumptions', {}).get('latency_ns')}"
    )
    ntl = cross["nautilus"]
    lines.append(
        f"  nautilus_trader: quotes={ntl.get('n_quotes')} fills={ntl.get('n_fills')} "
        f"buy_px={ntl.get('buy_px')} sell_px={ntl.get('sell_px')} "
        f"realized_pnl={ntl.get('realized_pnl')} expected_pnl={ntl.get('expected_pnl')} "
        f"residual={ntl.get('round_trip_identity_residual')}"
    )
    njb = cross["numba"]
    lines.append(
        f"  numba: rows={njb.get('n_rows')} bit_identical={njb.get('bit_identical')} "
        f"max_abs_diff={njb.get('max_abs_diff')} speedup={njb.get('speedup'):.2f}x "
        f"njit_applied={njb.get('applied')}"
    )
    lines.append(
        "    (speedup is a single-shot wall-clock observation after one warm-up call;"
        " the gate is exact float parity, not the timing figure)"
    )
    lines.append("")
    lines.append("DATA LIMITATIONS (documented, not silently repaired)")
    lines.append("  - Deribit chain snapshot in this capture carries IV and OI but no greeks;")
    lines.append("    options_flow therefore runs on the OI-delta proxy with zero delta mass (neutral 50).")
    lines.append("  - Delta index_price is absent; basis adjustment is identity (index_delta=index_deribit=1.0).")
    lines.append("  - Options/OI/funding require raw-response-verified original event and receipt times.")
    lines.append("  - Missing clocks or future events are rejected; no modeled lag, substitution or clamp.")
    lines.append("")
    path.write_text(path.read_text(encoding="utf-8") + "\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=str(ROOT / "data/reports"))
    parser.add_argument("--decision-interval-ms", type=int, default=5_000)
    parser.add_argument(
        "--window-ms", type=int, default=600_000,
        help="replay window from the first Deribit chain tick (default 10 minutes)",
    )
    args = parser.parse_args()

    started = time.time()
    base = _config()
    events, stats, files = load_events()
    chain_stamps = [e.receive_timestamp for e in events if e.event_type == "OPTION_CHAIN"]
    if not chain_stamps:
        raise RuntimeError("no Deribit option-chain events in the capture")
    replay_start = min(chain_stamps)
    replay_end = min(replay_start + args.window_ms, stats["market_end_ms"])
    feed = [
        e
        for e in events
        if (
            e.event_type in ("BOOK", "TRADE", "OPTION_CHAIN")
            and replay_start - 60_000 <= e.receive_timestamp <= replay_end
        )
        or (
            e.event_type in ("OPEN_INTEREST", "FUNDING")
            and replay_start - 28_800_000 <= e.receive_timestamp <= replay_end
        )
    ]
    stats["replay_start_ms"] = replay_start
    stats["replay_end_ms"] = replay_end
    stats["replay_window_ms"] = replay_end - replay_start
    stats["replay_feed_events"] = len(feed)
    config = replace(
        base,
        decision_interval_ms=args.decision_interval_ms,
        decision_start_ms=replay_start,
        decision_end_ms=replay_end,
    )
    print(
        f"loaded {stats['total_events']} events "
        f"(book={stats['book_rows']} trade={stats['trade_rows']} "
        f"option={stats['option_rows']} oi={stats['open_interest_rows']} "
        f"funding={stats['funding_rows']})"
    )

    run1 = _run(feed, config)
    print(f"run1 ledger={run1.ledger_hash[:16]} decisions={run1.summary['n_decisions']}", flush=True)
    run2 = _run(feed, config)
    print(f"run2 ledger={run2.ledger_hash[:16]}", flush=True)
    perm = _run(list(reversed(feed)), config)
    print(f"permutation ledger={perm.ledger_hash[:16]}")

    reset_probe = _reset_probe(feed, config)
    print(
        f"reset probe: resets={len(reset_probe['session_resets'])} "
        f"match={reset_probe['reset_match']} "
        f"post_hole_warmup={reset_probe['post_hole_warmup']}"
    )

    deterministic = (
        run1.ledger_hash == run2.ledger_hash
        and run1.features_hash == run2.features_hash
        and run1.ledger.equals(run2.ledger)
        and run1.features.equals(run2.features)
        and perm.ledger_hash == run1.ledger_hash
    )
    checks = _checklist(run1, run2, perm, feed, config, reset_probe)
    passed = sum(1 for _, _, status in checks if status == "PASS")

    cross = _crosschecks(feed)
    print(
        f"cross-checks: hft={cross['hftbacktest'].get('status')} "
        f"nautilus_fills={cross['nautilus'].get('n_fills')} "
        f"numba_identical={cross['numba'].get('bit_identical')} "
        f"speedup={cross['numba'].get('speedup'):.2f}x"
    )

    out_dir = Path(args.out_dir)
    paths = generate_phase4_reports(run1, out_dir, checks=checks)

    config_hash = hashlib.sha256(
        json.dumps(asdict(config), sort_keys=True).encode("utf-8")
    ).hexdigest()
    dataset_checksum = hashlib.sha256(
        "".join(f"{p.name}:{_sha256_file(p)}" for p in sorted(files)).encode("utf-8")
    ).hexdigest()
    _append_evidence(
        paths["phase4_replay_and_execution_validation_20261106.txt"],
        stats, config_hash, dataset_checksum, run1, run2, cross,
    )

    elapsed = time.time() - started
    print(f"Phase 4 runner: {'PASS' if deterministic and passed == 12 else 'FAIL'} in {elapsed:.1f}s")
    print(f"checklist: {passed}/12")
    print(f"ledger: {paths['decision_ledger.parquet']}")
    print(f"config_hash: {config_hash}")
    print(f"dataset_checksum: {dataset_checksum}")
    return 0 if deterministic and passed == 12 else 1


if __name__ == "__main__":
    raise SystemExit(main())
