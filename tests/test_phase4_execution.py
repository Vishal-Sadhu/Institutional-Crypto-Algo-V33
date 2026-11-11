"""Phase 4 — execution simulator: 16 mechanics, micro-gates, 10 shortfall fields."""
import unittest

from execution.phase4_simulator import (
    SHORTFALL_FIELDS,
    ExecutionConfig,
    ExecutionSimulator,
    MarketSnapshot,
    OrderRequest,
    PositionTracker,
    TradePrint,
)


def _snapshot(ts=1_000, *, bid=100.0, ask=100.1, bid_size=50.0, ask_size=50.0,
              top3_bid=None, top3_ask=None):
    return MarketSnapshot(
        timestamp=ts,
        best_bid=bid,
        best_ask=ask,
        bid_size=bid_size,
        ask_size=ask_size,
        top3_bid_depth=bid_size if top3_bid is None else top3_bid,
        top3_ask_depth=ask_size if top3_ask is None else top3_ask,
    )


def _request(**overrides):
    base = dict(
        side="BUY",
        quantity=1.0,
        order_type="MARKET",
        limit_price=None,
        decision_time=1_000,
        max_spread_bps=20.0,
        max_depth_fraction=0.15,
        max_quote_age_ms=2_000,
        cancel_after_ms=None,
    )
    base.update(overrides)
    return OrderRequest(**base)


class MicroGateTests(unittest.TestCase):
    def setUp(self):
        self.sim = ExecutionSimulator(ExecutionConfig())

    def test_spread_gate_blocks_wide_spread(self):
        gate = self.sim.check_micro_gates(_request(), _snapshot(ask=102.0))
        self.assertFalse(gate.passed)
        self.assertIn("SPREAD_TOO_WIDE", gate.reasons)

    def test_depth_gate_blocks_oversized_order(self):
        # 1.0 / 4.0 = 25% > 15%
        gate = self.sim.check_micro_gates(
            _request(quantity=1.0), _snapshot(top3_ask=4.0)
        )
        self.assertFalse(gate.passed)
        self.assertIn("DEPTH_LIMIT_EXCEEDED", gate.reasons)

    def test_depth_gate_accepts_small_order(self):
        gate = self.sim.check_micro_gates(
            _request(quantity=0.5), _snapshot(top3_ask=10.0)
        )
        self.assertTrue(gate.passed)

    def test_quote_age_gate_blocks_stale_book(self):
        gate = self.sim.check_micro_gates(
            _request(decision_time=10_000), _snapshot(ts=1_000)
        )
        self.assertFalse(gate.passed)
        self.assertIn("QUOTE_STALE", gate.reasons)

    def test_crossed_book_rejected(self):
        gate = self.sim.check_micro_gates(_request(), _snapshot(bid=101.0, ask=100.0))
        self.assertFalse(gate.passed)
        self.assertIn("CROSSED_OR_INVALID_BOOK", gate.reasons)

    def test_multiple_gate_failures_are_all_reported(self):
        gate = self.sim.check_micro_gates(
            _request(decision_time=10_000, quantity=5.0),
            _snapshot(ts=1_000, ask=105.0, top3_ask=1.0),
        )
        self.assertEqual(
            set(gate.reasons),
            {"QUOTE_STALE", "SPREAD_TOO_WIDE", "DEPTH_LIMIT_EXCEEDED"},
        )


class ExecutionMechanicsTests(unittest.TestCase):
    def setUp(self):
        self.sim = ExecutionSimulator(
            ExecutionConfig(
                maker_fee_bps=2.0,
                taker_fee_bps=5.0,
                latency_ms=50,
                participation_rate=0.15,
                impact_bps_per_participation=10.0,
                queue_position_fraction=0.5,
            )
        )

    def test_shortfall_fields_are_exactly_ten(self):
        self.assertEqual(len(SHORTFALL_FIELDS), 10)
        result = self.sim.execute(_request(), [_snapshot(ts=1_000), _snapshot(ts=1_100)])
        self.assertEqual(set(result.shortfall()), set(SHORTFALL_FIELDS))

    def test_market_buy_fills_at_ask(self):
        result = self.sim.execute(_request(), [_snapshot(ts=1_000), _snapshot(ts=1_100)])
        self.assertEqual(result.status, "FILLED")
        self.assertAlmostEqual(result.avg_price, 100.1, places=9)
        self.assertEqual(result.filled_qty, 1.0)

    def test_market_sell_fills_at_bid(self):
        result = self.sim.execute(
            _request(side="SELL"), [_snapshot(ts=1_000), _snapshot(ts=1_100)]
        )
        self.assertEqual(result.status, "FILLED")
        self.assertAlmostEqual(result.avg_price, 100.0, places=9)

    def test_latency_timestamps_are_monotonic(self):
        result = self.sim.execute(_request(), [_snapshot(ts=1_000), _snapshot(ts=1_100)])
        self.assertEqual(result.decision_time, 1_000)
        self.assertEqual(result.send_time, 1_050)
        self.assertEqual(result.acknowledgement_time, 1_100)
        self.assertGreaterEqual(result.fill_time, result.acknowledgement_time)

    def test_taker_fee_is_charged(self):
        result = self.sim.execute(_request(), [_snapshot(ts=1_000), _snapshot(ts=1_100)])
        expected = 100.1 * 1.0 * 5.0 / 10_000.0
        self.assertAlmostEqual(result.fees, expected, places=9)

    def test_crossing_limit_fills_as_taker(self):
        result = self.sim.execute(
            _request(order_type="LIMIT", limit_price=101.0),
            [_snapshot(ts=1_000), _snapshot(ts=1_100)]
        )
        self.assertEqual(result.status, "FILLED")
        self.assertAlmostEqual(result.fees, 100.1 * 5.0 / 10_000.0, places=9)

    def test_resting_limit_uses_maker_fee_and_price(self):
        result = self.sim.execute(
            _request(order_type="LIMIT", limit_price=99.5),
            [_snapshot(ts=1_000), _snapshot(ts=1_100)],
            trades=[TradePrint(timestamp=1_200, price=99.4, size=10.0, aggressor="SELL")],
        )
        self.assertEqual(result.status, "FILLED")
        self.assertAlmostEqual(result.avg_price, 99.5, places=9)
        self.assertAlmostEqual(result.fees, 99.5 * 2.0 / 10_000.0, places=9)

    def test_queue_position_blocks_until_enough_volume_trades(self):
        result = self.sim.execute(
            _request(order_type="LIMIT", limit_price=99.5, cancel_after_ms=600),
            [_snapshot(ts=1_000), _snapshot(ts=1_100)],
            trades=[TradePrint(timestamp=1_150, price=99.4, size=0.2, aggressor="SELL")],
        )
        self.assertEqual(result.status, "CANCELED")
        self.assertEqual(result.filled_qty, 0.0)
        self.assertIsNotNone(result.cancel_request_time)
        self.assertIsNotNone(result.cancel_confirmation_time)

    def test_resting_limit_fills_after_queue_consumed(self):
        result = self.sim.execute(
            _request(order_type="LIMIT", limit_price=99.5),
            [_snapshot(ts=1_000), _snapshot(ts=1_100)],
            trades=[TradePrint(timestamp=1_200, price=99.4, size=1.0, aggressor="SELL")],
        )
        self.assertEqual(result.status, "FILLED")
        self.assertEqual(result.filled_qty, 1.0)

    def test_partial_fill_respects_participation_cap(self):
        # cap = 15% * 4.0 = 0.6 of a 1.0 order
        result = self.sim.execute(
            _request(quantity=1.0),
            [_snapshot(ts=1_000, top3_ask=4.0), _snapshot(ts=1_100, top3_ask=4.0)]
        )
        self.assertEqual(result.status, "PARTIAL")
        self.assertAlmostEqual(result.filled_qty, 0.6, places=9)
        self.assertAlmostEqual(result.unfilled_quantity, 0.4, places=9)

    def test_partial_fill_incurs_opportunity_cost(self):
        result = self.sim.execute(
            _request(quantity=1.0),
            [_snapshot(ts=1_000, top3_ask=4.0), _snapshot(ts=1_100, top3_ask=4.0),
             _snapshot(ts=2_100, ask=101.1)],
        )
        self.assertEqual(result.status, "PARTIAL")
        self.assertGreater(result.opportunity_cost, 0.0)

    def test_market_impact_grows_with_participation(self):
        small = self.sim.execute(
            _request(quantity=0.3),
            [_snapshot(ts=1_000, top3_ask=50.0), _snapshot(ts=1_100, top3_ask=50.0)]
        )
        large = self.sim.execute(
            _request(quantity=1.0),
            [_snapshot(ts=1_000, top3_ask=50.0), _snapshot(ts=1_100, top3_ask=50.0)]
        )
        self.assertGreater(large.slippage, small.slippage)

    def test_reject_invalid_quantity(self):
        result = self.sim.execute(_request(quantity=0.0), [_snapshot(ts=1_100)])
        self.assertEqual(result.status, "REJECTED")
        self.assertEqual(result.unfilled_quantity, 0.0)

    def test_stale_execution_context_rejects(self):
        result = self.sim.execute(
            _request(decision_time=10_000), [_snapshot(ts=1_000)]
        )
        self.assertEqual(result.status, "REJECTED")
        self.assertIn("QUOTE_STALE", result.reason)

    def test_future_decision_snapshot_rejects(self):
        # A quote stamped after the decision cannot be the decision benchmark.
        result = self.sim.execute(_request(), [_snapshot(ts=1_100)])
        self.assertEqual(result.status, "REJECTED")
        self.assertIn("QUOTE_NOT_KNOWABLE", result.reason)

    def test_no_market_data_after_latency_rejects(self):
        result = self.sim.execute(_request(), [])
        self.assertEqual(result.status, "REJECTED")
        self.assertIn("NO_MARKET_DATA", result.reason)

    def test_benchmark_is_decision_mid(self):
        result = self.sim.execute(_request(), [_snapshot(ts=1_000), _snapshot(ts=1_100)])
        self.assertAlmostEqual(result.benchmark_price, 100.05, places=9)

    def test_fill_latency_is_reported(self):
        result = self.sim.execute(_request(), [_snapshot(ts=1_000), _snapshot(ts=1_100)])
        self.assertEqual(result.latency_ms, 100)


class PositionTrackingTests(unittest.TestCase):
    def test_inventory_and_cash(self):
        tracker = PositionTracker(initial_capital=100_000.0)
        tracker.apply_fill("BUY", 2.0, 100.0, fee=1.0)
        self.assertAlmostEqual(tracker.quantity, 2.0, places=9)
        self.assertAlmostEqual(tracker.cash, 100_000.0 - 200.0 - 1.0, places=9)

    def test_mark_to_market(self):
        tracker = PositionTracker(initial_capital=100_000.0)
        tracker.apply_fill("BUY", 2.0, 100.0, fee=0.0)
        equity = tracker.mark_to_market(110.0)
        self.assertAlmostEqual(equity, 100_000.0 + 20.0, places=9)

    def test_funding_accrual_reduces_long_cash(self):
        tracker = PositionTracker(initial_capital=100_000.0)
        tracker.apply_fill("BUY", 2.0, 100.0, fee=0.0)
        tracker.apply_funding(rate=0.001, mark_price=100.0)
        self.assertAlmostEqual(tracker.cash, 99_800.0 - 0.2, places=9)

    def test_liquidation_price_long(self):
        tracker = PositionTracker(initial_capital=100_000.0)
        tracker.apply_fill("BUY", 2.0, 100.0, fee=0.0)
        level = tracker.liquidation_price(leverage=10.0, maintenance_margin_rate=0.05)
        self.assertAlmostEqual(level, 100.0 * (1.0 - 0.1 + 0.05), places=9)

    def test_liquidation_detection(self):
        tracker = PositionTracker(initial_capital=100_000.0)
        tracker.apply_fill("BUY", 2.0, 100.0, fee=0.0)
        self.assertFalse(tracker.is_liquidated(96.0, leverage=10.0, maintenance_margin_rate=0.05))
        self.assertTrue(tracker.is_liquidated(94.0, leverage=10.0, maintenance_margin_rate=0.05))


if __name__ == "__main__":
    unittest.main()
