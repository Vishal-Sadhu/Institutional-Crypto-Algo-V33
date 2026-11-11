"""Phase 4 — deterministic replay engine and the twelve replay invariants."""
import random
import unittest
from itertools import pairwise

import polars as pl
from hypothesis import given, settings, strategies as st

from replay.engine import ReplayConfig, ReplayEngine
from replay.events import (
    CANONICAL_EVENT_TYPES,
    CanonicalEvent,
    decision_clock,
    detect_session_resets,
    is_known_at,
    known_events,
    order_events,
)

BASE = 1_700_000_000_000


def _ev(ts, venue, etype, seq, payload, *, recv=None, instrument="BTCUSD"):
    return CanonicalEvent(
        event_timestamp=ts,
        receive_timestamp=ts + 1 if recv is None else recv,
        venue=venue,
        instrument=instrument,
        event_type=etype,
        sequence_id=seq,
        source_row_id=f"{venue}:{etype}:{seq}",
        payload=payload,
    )


def _options(ts, i, *, delta=0.55):
    return _ev(
        ts,
        "deribit",
        "OPTION_CHAIN",
        i,
        dict(
            strike=100.0 + i,
            expiry=BASE + 86_400_000,
            option_type="CALL",
            implied_volatility=0.55,
            delta=delta,
            gamma=0.02,
            open_interest=100.0 + i,
            volume=10.0,
            taker_buy_volume=9.0,
            taker_sell_volume=1.0,
            bid_price=5.0,
            ask_price=5.2,
        ),
    )


def _book(ts, i, *, bid=100.0, spread=0.1):
    return _ev(
        ts,
        "delta",
        "BOOK",
        i,
        dict(
            best_bid=bid + i * 0.1,
            best_ask=bid + i * 0.1 + spread,
            bid_size=50.0,
            ask_size=50.0,
            sequence_id=i,
            is_snapshot=True,
        ),
    )


def _delta_trade(ts, i):
    return _ev(
        ts,
        "delta",
        "TRADE",
        i,
        dict(
            trade_id=f"d{i}",
            price=100.0 + i * 0.1 + 0.1,
            size=3.0,
            aggressor="BUY",
        ),
    )


def _binance_trade(ts, i):
    return _ev(
        ts,
        "binance",
        "TRADE",
        i,
        dict(
            trade_id=f"b{i}",
            price=100.0 + i * 0.1,
            size=2.0,
            aggressor="BUY",
            source_venue="binance",
            proxy_only=False,
        ),
        instrument="BTCUSDT",
    )


def _funding(ts, i):
    return _ev(
        ts,
        "binance",
        "FUNDING",
        i,
        dict(funding_rate=0.0002, source_venue="binance", proxy_only=False),
        instrument="BTCUSDT",
    )


def _open_interest(ts, i):
    return _ev(
        ts,
        "binance",
        "OPEN_INTEREST",
        i,
        dict(open_interest=100.0 + i * 5.0, source_venue="binance", proxy_only=False),
        instrument="BTCUSDT",
    )


def _events(steps=12, *, with_options=True, with_trades=True, with_book=True):
    events = []
    for i in range(steps):
        ts = BASE + i * 1_000
        if with_options:
            events.append(_options(ts, i))
        if with_book:
            events.append(_book(ts, i))
        if with_trades:
            events.append(_delta_trade(ts, i))
            events.append(_binance_trade(ts, i))
        events.append(_funding(ts, i))
        events.append(_open_interest(ts, i))
    return events


def _config(**overrides):
    base = dict(
        symbol="BTCUSD",
        decision_interval_ms=2_000,
        warmup_lookback_ms=3_000,
        session_gap_ms=60_000,
        max_feature_age_ms=5_000,
        max_quote_age_ms=2_000,
        max_regime_spread_bps=20.0,
        max_order_size=0.005,
        top3_depth_fraction=0.15,
        initial_capital=1_000_000.0,
        maker_fee_bps=2.0,
        taker_fee_bps=5.0,
        latency_ms=50,
        participation_rate=0.15,
        kill_switch=False,
        replay_source="PHASE2_REPLAY",
    )
    base.update(overrides)
    return ReplayConfig(**base)


class EventOrderingTests(unittest.TestCase):
    def test_event_types_are_declared(self):
        self.assertEqual(
            set(CANONICAL_EVENT_TYPES),
            {"OPTION_CHAIN", "BOOK", "TRADE", "FUNDING", "OPEN_INTEREST"},
        )

    def test_order_is_total_and_permutation_invariant(self):
        events = _events()
        shuffled = list(events)
        random.Random(11).shuffle(shuffled)
        self.assertEqual(
            [e.source_row_id for e in order_events(events)],
            [e.source_row_id for e in order_events(shuffled)],
        )

    def test_decision_clock_is_strictly_increasing(self):
        clock = decision_clock(_events(), 2_000)
        self.assertGreaterEqual(len(clock), 5)
        self.assertTrue(all(b > a for a, b in pairwise(clock)))

    def test_session_resets_detected_on_gap(self):
        events = _events(steps=4) + [
            _ev(BASE + 30_000 + i * 1_000, "delta", "BOOK", 100 + i, dict(
                best_bid=100.0, best_ask=100.1, bid_size=50.0, ask_size=50.0,
                sequence_id=100 + i, is_snapshot=True,
            ))
            for i in range(3)
        ]
        resets = detect_session_resets(events, gap_ms=5_000)
        self.assertEqual(len(resets), 1)
        self.assertGreater(resets[0], BASE + 3_000)

    @settings(max_examples=40, deadline=None)
    @given(
        offsets=st.lists(st.integers(min_value=0, max_value=10_000), min_size=1, max_size=8),
        decision=st.integers(min_value=BASE, max_value=BASE + 20_000),
    )
    def test_pit_filter_never_leaks_future(self, offsets, decision):
        events = [
            _ev(BASE + offset, "delta", "BOOK", i, dict(
                best_bid=100.0, best_ask=100.1, bid_size=1.0, ask_size=1.0,
                sequence_id=i, is_snapshot=True,
            ), recv=BASE + offset + 500)
            for i, offset in enumerate(offsets)
        ]
        known = known_events(events, decision)
        self.assertTrue(all(e.receive_timestamp <= decision for e in known))
        self.assertEqual(
            len(known),
            sum(1 for e in events if is_known_at(e, decision)),
        )


class ReplayDeterminismTests(unittest.TestCase):
    def test_two_runs_are_hash_identical(self):
        engine = ReplayEngine(_config())
        first = engine.run(_events())
        second = engine.run(_events())
        self.assertEqual(first.ledger_hash, second.ledger_hash)
        self.assertEqual(first.features_hash, second.features_hash)
        self.assertTrue(first.ledger.equals(second.ledger))

    def test_permuted_input_produces_identical_ledger(self):
        events = _events()
        shuffled = list(events)
        random.Random(3).shuffle(shuffled)
        clean = ReplayEngine(_config()).run(events)
        permuted = ReplayEngine(_config()).run(shuffled)
        self.assertEqual(clean.ledger_hash, permuted.ledger_hash)

    def test_decision_clock_and_ids_are_stable(self):
        result = ReplayEngine(_config()).run(_events())
        ids = result.ledger["decision_id"].to_list()
        self.assertEqual(len(ids), len(set(ids)))
        parsed = [int(i.split(":")[1]) for i in ids]
        self.assertEqual(parsed, list(result.decision_clock))

    def test_summary_matches_ledger(self):
        result = ReplayEngine(_config()).run(_events())
        counts = dict(
            result.ledger.group_by("final_decision").len().iter_rows()
        )
        self.assertEqual(result.summary["n_decisions"], result.ledger.height)
        self.assertEqual(result.summary["n_trade"], int(counts.get("TRADE", 0)))
        self.assertEqual(result.summary["n_no_trade"], int(counts.get("NO_TRADE", 0)))


class PointInTimeTests(unittest.TestCase):
    def test_features_record_source_timestamp_and_age(self):
        result = ReplayEngine(_config()).run(_events())
        features = result.features
        for column in ("event_timestamp", "receive_timestamp", "age_ms", "decision_timestamp"):
            self.assertIn(column, features.columns)
        self.assertFalse(features["event_timestamp"].is_null().any())
        self.assertFalse(features["receive_timestamp"].is_null().any())
        ages = features["age_ms"].drop_nulls()
        self.assertTrue((ages >= 0).all())

    def test_features_never_use_future_data(self):
        result = ReplayEngine(_config()).run(_events())
        features = result.features
        self.assertTrue(
            (features["receive_timestamp"] <= features["decision_timestamp"]).all()
        )
        self.assertTrue(
            (features["event_timestamp"] <= features["decision_timestamp"]).all()
        )

    def test_ledger_timestamps_are_monotonic(self):
        result = ReplayEngine(_config()).run(_events())
        self.assertEqual(list(result.decision_clock), sorted(result.decision_clock))

    def test_missing_feature_stays_null_never_zero(self):
        result = ReplayEngine(_config()).run(_events(with_trades=False))
        self.assertTrue(result.ledger["cvd"].is_null().all())
        self.assertTrue(result.ledger["cvd_age_ms"].is_null().all())
        cvd_rows = result.features.filter(pl.col("feature_name") == "cvd")
        self.assertGreater(cvd_rows.height, 0)
        self.assertTrue((cvd_rows["validation_status"] == "INVALID").all())

    def test_score_without_source_event_is_invalid(self):
        # Option ticks alone produce a price-less market_structure score; with
        # no knowable source event it must be INVALID, never VALID-with-null-age.
        options_only = [_options(BASE + i * 1_000, i) for i in range(6)]
        result = ReplayEngine(_config()).run(options_only)
        valid = result.features.filter(pl.col("validation_status") != "INVALID")
        self.assertEqual(
            valid.filter(pl.col("age_ms").is_null()).height,
            0,
        )
        market = result.features.filter(pl.col("feature_name") == "market_structure")
        self.assertGreater(market.height, 0)
        self.assertTrue((market["validation_status"] == "INVALID").all())

    def test_every_decision_has_one_primary_reason(self):
        result = ReplayEngine(_config()).run(_events())
        for row in result.ledger.iter_rows(named=True):
            if row["final_decision"] == "NO_TRADE":
                self.assertTrue(row["primary_reason"])
                self.assertNotIn(row["primary_reason"], row["secondary_reasons"])


class SessionResetTests(unittest.TestCase):
    def _gapped_events(self):
        first = _events(steps=5)
        second = []
        for i in range(8):
            ts = BASE + 30_000 + i * 1_000
            second.append(_options(ts, 50 + i))
            second.append(_book(ts, 50 + i))
            second.append(_delta_trade(ts, 50 + i))
            second.append(_binance_trade(ts, 50 + i))
            second.append(_funding(ts, 50 + i))
            second.append(_open_interest(ts, 50 + i))
        return first + second

    def test_cold_start_is_a_session_boundary(self):
        events = _events()
        result = ReplayEngine(_config()).run(events)
        first_receive = min(e.receive_timestamp for e in events)
        self.assertEqual(result.session_resets[0], first_receive)

    def test_reset_is_recorded(self):
        result = ReplayEngine(
            _config(session_gap_ms=5_000, warmup_lookback_ms=3_000)
        ).run(self._gapped_events())
        # Cold start plus the injected receive-time gap.
        self.assertEqual(len(result.session_resets), 2)
        self.assertGreater(result.session_resets[-1], BASE + 3_000)

    def test_post_reset_warmup_is_quarantined(self):
        result = ReplayEngine(
            _config(session_gap_ms=5_000, warmup_lookback_ms=3_000)
        ).run(self._gapped_events())
        reset = result.session_resets[-1]
        warmup = result.features.filter(
            (pl.col("decision_timestamp") >= reset)
            & (pl.col("decision_timestamp") < reset + 3_000)
            & (pl.col("validation_status") != "INVALID")
        )
        self.assertGreater(warmup.height, 0)
        self.assertTrue((warmup["validation_status"] == "FEATURE_WARMUP_INCOMPLETE").all())
        reasons = result.ledger.filter(pl.col("primary_reason") == "FEATURE_WARMUP_INCOMPLETE")
        self.assertGreater(reasons.height, 0)

    def test_after_lookback_warmup_clears(self):
        result = ReplayEngine(
            _config(session_gap_ms=5_000, warmup_lookback_ms=3_000)
        ).run(self._gapped_events())
        reset = result.session_resets[-1]
        settled = result.ledger.filter(
            pl.col("timestamp_utc").is_not_null()
        )
        # Every later decision whose features are all valid must not carry the
        # warmup reason; the ledger can only assert the reason disappears.
        after = result.features.filter(
            pl.col("decision_timestamp") >= reset + 3_000 + 2_000
        )
        self.assertGreater(after.height, 0)
        self.assertNotIn("FEATURE_WARMUP_INCOMPLETE", set(after["validation_status"].to_list()))
        self.assertGreater(settled.height, 0)


class VenueStateTests(unittest.TestCase):
    def test_three_venue_states_are_recorded_separately(self):
        result = ReplayEngine(_config()).run(_events())
        for row in result.ledger.iter_rows(named=True):
            self.assertIn("OPTIONS_REFERENCE", row["deribit_reference_state"])
            self.assertIn("GLOBAL_PERP_REFERENCE", row["binance_perp_reference_state"])
            self.assertIn("reference_only=True", row["binance_perp_reference_state"])
            self.assertIn("EXECUTION_TRIGGER", row["delta_trigger_state"])
            self.assertIn("reference_only=False", row["delta_trigger_state"])

    def test_missing_options_never_confirm(self):
        result = ReplayEngine(_config()).run(_events(with_options=False))
        for row in result.ledger.iter_rows(named=True):
            self.assertEqual(row["final_decision"], "NO_TRADE")
            self.assertEqual(row["confirmation_state"], "NOT_CONFIRMED")
            self.assertIn("INVALID", row["deribit_reference_state"])
            self.assertTrue(row["primary_reason"])

    def test_reference_venues_alone_never_execute(self):
        result = ReplayEngine(_config()).run(_events(with_book=False))
        for row in result.ledger.iter_rows(named=True):
            self.assertEqual(row["final_decision"], "NO_TRADE")
            self.assertEqual(row["execution_gate"], "FAIL")
            self.assertIn("DELTA_BOOK_STALE_OR_MISSING", row["delta_trigger_state"])
            self.assertTrue(row["primary_reason"])

    def test_kill_switch_blocks_every_decision(self):
        result = ReplayEngine(_config(kill_switch=True)).run(_events())
        for row in result.ledger.iter_rows(named=True):
            self.assertEqual(row["final_decision"], "NO_TRADE")
            self.assertEqual(row["primary_reason"], "KILL_SWITCH_ACTIVE")
            self.assertEqual(row["risk_gate"], "FAIL")
            self.assertEqual(row["kill_switch_state"], "TRIGGERED")


if __name__ == "__main__":
    unittest.main()
