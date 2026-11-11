import unittest
from dataclasses import dataclass
import sys
import types
import asyncio

if "dotenv" not in sys.modules:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *args, **kwargs: None
    sys.modules["dotenv"] = dotenv_stub
if "ccxt" not in sys.modules:
    ccxt_stub = types.ModuleType("ccxt")
    ccxt_pro_stub = types.ModuleType("ccxt.pro")
    ccxt_stub.pro = ccxt_pro_stub
    sys.modules["ccxt"] = ccxt_stub
    sys.modules["ccxt.pro"] = ccxt_pro_stub

from execution.dynamic_exit import DynamicExitPolicy, ExitObservation
import execution.options_risk  # dependency guard: must retain LIVE_TARGET_R compatibility
from risk.risk_manager import LIVE_TARGET_R, RiskManager, select_delta_liquidity_level
from config.settings import RiskConfig, CostConfig
from adapters.delta_adapter import DeltaAdapter
from config.execution_mode import ExecutionMode


def obs(price, book, tape, ts):
    return ExitObservation(price, book, tape, ts)


class DynamicExitPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = DynamicExitPolicy(confirmations_required=3, min_breach_ms=1000)

    def test_single_wick_does_not_exit(self):
        d = self.policy.evaluate(
            trade_id="t1", side="buy", entry_price=100, invalidation_price=98,
            observation=obs(97.9, -0.30, -0.40, 1000),
        )
        self.assertFalse(d.exit_now)
        self.assertEqual(d.reason, "WICK_OBSERVED")

    def test_recovery_resets_wick_confirmation(self):
        self.policy.evaluate(trade_id="t2", side="buy", entry_price=100,
                             invalidation_price=98, observation=obs(97.9, -0.3, -0.4, 1000))
        recovered = self.policy.evaluate(trade_id="t2", side="buy", entry_price=100,
                                         invalidation_price=98, observation=obs(98.5, -0.3, -0.4, 1600))
        self.assertFalse(recovered.exit_now)
        again = self.policy.evaluate(trade_id="t2", side="buy", entry_price=100,
                                     invalidation_price=98, observation=obs(97.9, -0.3, -0.4, 2200))
        self.assertEqual(again.confirmations, 1)

    def test_break_needs_book_and_tape(self):
        for i in range(4):
            d = self.policy.evaluate(trade_id="t3", side="buy", entry_price=100,
                                     invalidation_price=98,
                                     observation=obs(97.8, -0.30, 0.10, 1000 + i * 500))
        self.assertFalse(d.exit_now)

    def test_persistent_confirmed_long_break_exits(self):
        decisions = [
            self.policy.evaluate(trade_id="t4", side="buy", entry_price=100,
                                 invalidation_price=98,
                                 observation=obs(97.8, -0.30, -0.40, 1000 + i * 500))
            for i in range(3)
        ]
        self.assertFalse(decisions[0].exit_now)
        self.assertFalse(decisions[1].exit_now)
        self.assertTrue(decisions[2].exit_now)
        self.assertEqual(decisions[2].reason, "STRUCTURE_BREAK_CONFIRMED")

    def test_persistent_confirmed_short_break_exits(self):
        decisions = [
            self.policy.evaluate(trade_id="t5", side="sell", entry_price=100,
                                 invalidation_price=102,
                                 observation=obs(102.2, 0.30, 0.40, 1000 + i * 500))
            for i in range(3)
        ]
        self.assertTrue(decisions[-1].exit_now)

    def test_favorable_flow_holds_profit(self):
        for i, price in enumerate((101, 103, 105, 104)):
            d = self.policy.evaluate(trade_id="t6", side="buy", entry_price=100,
                                     invalidation_price=98,
                                     observation=obs(price, 0.30, 0.40, i * 500))
        self.assertFalse(d.exit_now)

    def test_confirmed_profit_reversal_exits(self):
        self.policy.evaluate(trade_id="t7", side="buy", entry_price=100,
                             invalidation_price=98, observation=obs(106, 0.3, 0.4, 0))
        decisions = [
            self.policy.evaluate(trade_id="t7", side="buy", entry_price=100,
                                 invalidation_price=98,
                                 observation=obs(103, -0.30, -0.40, 500 + i * 500))
            for i in range(3)
        ]
        self.assertTrue(decisions[-1].exit_now)
        self.assertEqual(decisions[-1].reason, "FLOW_REVERSAL_CONFIRMED")

    def test_favorable_flow_trails_to_delta_liquidity(self):
        d = self.policy.evaluate(
            trade_id="trail", side="buy", entry_price=100,
            invalidation_price=98,
            observation=obs(104, 0.30, 0.40, 1000),
            liquidity_level=102.5,
        )
        self.assertFalse(d.exit_now)
        self.assertEqual(d.trail_price, 102.5)

    def test_disaster_boundary_remains_fail_safe(self):
        d = self.policy.evaluate(trade_id="t8", side="buy", entry_price=100,
                                 invalidation_price=98,
                                 observation=obs(95.9, None, None, 1000))
        self.assertTrue(d.exit_now)
        self.assertEqual(d.reason, "DISASTER_STOP")


@dataclass
class Level:
    price: float
    size: float


@dataclass
class Book:
    bids: list
    asks: list


class GeometryTests(unittest.TestCase):
    def test_options_target_compatibility_constant_remains(self):
        self.assertEqual(LIVE_TARGET_R, 1.5)

    def test_strongest_delta_bid_wall_is_selected_for_long(self):
        book = Book(
            bids=[Level(99.9, 1), Level(99.5, 20), Level(99.2, 5)],
            asks=[Level(100.1, 1)],
        )
        self.assertEqual(select_delta_liquidity_level("buy", book, 100), 99.5)

    def test_futures_target_is_dynamic_not_fixed_r(self):
        risk = RiskManager(RiskConfig(), CostConfig())
        stop, target, _ = risk.compute_live_stop_and_target(
            side="buy", current_price=100, entry_price=100,
            gamma_flip=80, liquidity_level=98,
        )
        self.assertGreater(stop, 0)
        self.assertEqual(target, 0.0)
        self.assertGreater(stop, 80)  # Deribit gamma did not become the stop.


class DeltaMetadataTests(unittest.TestCase):
    class Exchange:
        @staticmethod
        def amount_to_precision(symbol, amount):
            return f"{amount:.3f}"

    def adapter(self):
        adapter = DeltaAdapter.__new__(DeltaAdapter)
        adapter._exchange = self.Exchange()
        adapter._market_by_internal_symbol = {
            "BTCUSDT": {
                "symbol": "BTC/USD:USD",
                "limits": {"amount": {"min": 0.005}},
            }
        }
        return adapter

    def test_amount_uses_delta_metadata_precision_and_minimum(self):
        amount, reason = self.adapter().normalize_order_amount("BTCUSDT", 0.0064)
        self.assertEqual(reason, "OK")
        self.assertEqual(amount, 0.006)

    def test_below_metadata_minimum_fails_closed(self):
        amount, reason = self.adapter().normalize_order_amount("BTCUSDT", 0.0044)
        self.assertEqual(amount, 0.0)
        self.assertTrue(reason.startswith("BELOW_DELTA_MIN_AMOUNT"))

    def test_missing_metadata_fails_closed(self):
        amount, reason = self.adapter().normalize_order_amount("ETHUSDT", 1.0)
        self.assertEqual((amount, reason), (0.0, "DELTA_PRODUCT_METADATA_MISSING"))

    def test_paper_never_places_venue_protective_order(self):
        adapter = self.adapter()
        adapter._execution_mode = lambda: ExecutionMode.PAPER
        result = asyncio.run(adapter.place_protective_stop("BTCUSDT", "buy", 1, 90))
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
