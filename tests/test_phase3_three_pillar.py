"""Phase 3 — 3-pillar venue roles and unfreezing the five constant channels."""
import unittest

from features.three_pillar import (
    EXECUTION_TRIGGER,
    GLOBAL_PERP_REFERENCE,
    INVALID,
    OPTIONS_REFERENCE,
    VALID,
    VenueRole,
    basis_adjust_price,
    build_three_pillar_state,
    execution_trigger,
    four_quadrant_flow,
    options_flow_from_chain,
    perp_reference_features,
    unfrozen_channels,
)


def _chain_row(**kw):
    base = dict(
        strike=100.0,
        expiry=2_000_000,
        option_type="CALL",
        implied_volatility=0.55,
        delta=0.5,
        gamma=0.02,
        open_interest=100.0,
        volume=10.0,
        taker_buy_volume=8.0,
        taker_sell_volume=2.0,
        bid_price=5.0,
        ask_price=5.2,
        receive_timestamp=1_010,
    )
    base.update(kw)
    return base


class BasisAdjustmentTests(unittest.TestCase):
    def test_formula(self):
        result = basis_adjust_price(100.0, index_delta=50_000.0, index_deribit=49_000.0)
        self.assertEqual(result.status, VALID)
        self.assertAlmostEqual(result.value, 100.0 * 50_000.0 / 49_000.0, places=9)

    def test_zero_index_invalid(self):
        self.assertEqual(basis_adjust_price(100.0, 50_000.0, 0.0).status, INVALID)


class OptionsFlowTests(unittest.TestCase):
    def test_positive_delta_weighted_flow(self):
        feature = options_flow_from_chain(
            [_chain_row(), _chain_row(strike=105.0, delta=0.4)],
            decision_timestamp=1_020,
            max_age_ms=5_000,
        )
        self.assertEqual(feature.status, VALID)
        self.assertGreater(feature.score, 50.0)
        self.assertEqual(feature.provenance.role, VenueRole.OPTIONS_REFERENCE)
        self.assertEqual(feature.provenance.venue, "deribit")

    def test_stale_chain_invalid(self):
        feature = options_flow_from_chain(
            [_chain_row(receive_timestamp=500)],
            decision_timestamp=1_020,
            max_age_ms=100,
        )
        self.assertEqual(feature.status, INVALID)

    def test_put_heavy_flow_is_bearish(self):
        rows = [
            _chain_row(option_type="PUT", delta=-0.5, taker_buy_volume=9.0, taker_sell_volume=1.0)
        ]
        feature = options_flow_from_chain(rows, decision_timestamp=1_020, max_age_ms=5_000)
        self.assertLess(feature.score, 50.0)


class PerpReferenceTests(unittest.TestCase):
    def test_channels_are_not_constant(self):
        funding = [dict(event_timestamp=900, funding_rate=0.0002, receive_timestamp=910)]
        oi = [
            dict(event_timestamp=900, open_interest=100.0, receive_timestamp=910),
            dict(event_timestamp=950, open_interest=110.0, receive_timestamp=960),
        ]
        trades = [
            dict(trade_id="a", event_timestamp=900, receive_timestamp=905, price=100.0, size=3.0, aggressor="BUY"),
            dict(trade_id="b", event_timestamp=950, receive_timestamp=955, price=100.2, size=1.0, aggressor="SELL"),
        ]
        features = perp_reference_features(
            funding_rows=funding,
            oi_rows=oi,
            trade_rows=trades,
            decision_timestamp=1_000,
            price_now=100.2,
            price_prev=100.0,
            max_age_ms=5_000,
        )
        for key in ("oi_funding", "market_structure", "order_flow", "footprint"):
            feature = features[key]
            self.assertEqual(feature.provenance.role, VenueRole.GLOBAL_PERP_REFERENCE)
            self.assertTrue(feature.provenance.reference_only)
            self.assertGreaterEqual(feature.score, 0.0)
            self.assertLessEqual(feature.score, 100.0)
        self.assertGreater(features["oi_funding"].score, 50.0)
        self.assertGreater(features["order_flow"].score, 50.0)

    def test_four_quadrant_classification(self):
        self.assertEqual(four_quadrant_flow(1.0, 1.0, 1.0, 0.0001), "NEW_LONGS")
        self.assertEqual(four_quadrant_flow(-1.0, 1.0, -1.0, 0.0001), "NEW_SHORTS")
        self.assertEqual(four_quadrant_flow(1.0, -1.0, 1.0, 0.0001), "SHORT_COVERING")
        self.assertEqual(four_quadrant_flow(-1.0, -1.0, -1.0, -0.0001), "LONG_LIQUIDATION")

    def test_proxy_rows_marked_proxy_only(self):
        features = perp_reference_features(
            funding_rows=[dict(event_timestamp=900, funding_rate=0.0, receive_timestamp=910, proxy_only=True)],
            oi_rows=[dict(event_timestamp=900, open_interest=100.0, receive_timestamp=910, proxy_only=True)],
            trade_rows=[],
            decision_timestamp=1_000,
            price_now=100.0,
            price_prev=100.0,
            max_age_ms=5_000,
        )
        self.assertTrue(features["oi_funding"].provenance.proxy_only)


class ExecutionTriggerTests(unittest.TestCase):
    def _book(self, **kw):
        base = dict(
            event_timestamp=990,
            receive_timestamp=995,
            best_bid=100.0,
            best_ask=100.1,
            bid_size=5.0,
            ask_size=5.0,
            sequence_id="10",
        )
        base.update(kw)
        return base

    def test_fresh_local_book_triggers(self):
        trigger = execution_trigger(
            book=[self._book()],
            trades=[dict(trade_id="a", event_timestamp=995, price=100.05, size=1.0, aggressor="BUY")],
            decision_timestamp=1_000,
            max_spread_bps=20.0,
            min_depth=1.0,
        )
        self.assertTrue(trigger.triggered)
        self.assertEqual(trigger.provenance.role, VenueRole.EXECUTION_TRIGGER)
        self.assertFalse(trigger.provenance.reference_only)

    def test_stale_local_book_blocks(self):
        trigger = execution_trigger(
            book=[self._book(event_timestamp=100, receive_timestamp=105)],
            trades=[],
            decision_timestamp=10_000,
            max_spread_bps=20.0,
            min_depth=1.0,
        )
        self.assertFalse(trigger.triggered)
        self.assertIn("STALE", trigger.reason)

    def test_wide_spread_blocks(self):
        trigger = execution_trigger(
            book=[self._book(best_ask=102.0)],
            trades=[],
            decision_timestamp=1_000,
            max_spread_bps=5.0,
            min_depth=1.0,
        )
        self.assertFalse(trigger.triggered)
        self.assertIn("SPREAD", trigger.reason)

    def test_sequence_gap_blocks_incremental_book(self):
        trigger = execution_trigger(
            book=[
                self._book(event_timestamp=980, receive_timestamp=985, sequence_id="10"),
                self._book(event_timestamp=990, receive_timestamp=995, sequence_id="12"),
            ],
            trades=[],
            decision_timestamp=1_000,
        )
        self.assertFalse(trigger.triggered)
        self.assertIn("SEQUENCE_GAP", trigger.reason)

    def test_snapshot_book_skips_sequence_continuity(self):
        # Delta L2 rows are periodic snapshots, so consecutive sequence ids are
        # not expected to differ by exactly one; only incremental updates are
        # required to be contiguous.
        trigger = execution_trigger(
            book=[
                self._book(event_timestamp=980, receive_timestamp=985, sequence_id="10", is_snapshot=True),
                self._book(event_timestamp=990, receive_timestamp=995, sequence_id="77", is_snapshot=True),
            ],
            trades=[],
            decision_timestamp=1_000,
        )
        self.assertTrue(trigger.triggered)
        self.assertEqual(trigger.reason, "DELTA_LOCAL_TRIGGER_CONFIRMED")


class ThreePillarStateTests(unittest.TestCase):
    def _state(self, trigger_ok=True):
        return build_three_pillar_state(
            options_rows=[_chain_row(receive_timestamp=995)],
            funding_rows=[dict(event_timestamp=900, funding_rate=0.0002, receive_timestamp=910)],
            oi_rows=[
                dict(event_timestamp=900, open_interest=100.0, receive_timestamp=910),
                dict(event_timestamp=950, open_interest=110.0, receive_timestamp=960),
            ],
            trade_rows=[
                dict(trade_id="a", event_timestamp=900, receive_timestamp=905, price=100.0, size=3.0, aggressor="BUY"),
                dict(trade_id="b", event_timestamp=950, receive_timestamp=955, price=100.2, size=1.0, aggressor="SELL"),
            ],
            decision_timestamp=1_000,
            price_now=100.2,
            price_prev=100.0,
            index_delta=50_000.0,
            index_deribit=49_000.0,
            deribit_price=100.0,
            book=[
                dict(
                    event_timestamp=990 if trigger_ok else 100,
                    receive_timestamp=995 if trigger_ok else 105,
                    best_bid=100.0,
                    best_ask=100.1,
                    bid_size=5.0,
                    ask_size=5.0,
                    sequence_id="10",
                )
            ],
            max_age_ms=5_000,
        )

    def test_five_channels_unfrozen(self):
        state = self._state()
        channels = unfrozen_channels(state)
        self.assertEqual(
            set(channels),
            {"options_flow", "oi_funding", "market_structure", "order_flow", "footprint"},
        )
        for value in channels.values():
            self.assertGreaterEqual(value, 0.0)
            self.assertLessEqual(value, 100.0)

    def test_reference_alone_never_executes(self):
        state = self._state(trigger_ok=False)
        allowed, reason = state.can_execute()
        self.assertFalse(allowed)
        self.assertIn("TRIGGER", reason)

    def test_local_trigger_allows_execution(self):
        state = self._state(trigger_ok=True)
        allowed, reason = state.can_execute()
        self.assertTrue(allowed)
        self.assertEqual(reason, "DELTA_LOCAL_TRIGGER_CONFIRMED")


if __name__ == "__main__":
    unittest.main()
