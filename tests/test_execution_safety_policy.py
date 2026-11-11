"""Execution-safety policy enforcement tests (PAPER-only development).

Policy under test
-----------------
* Live market-data collection (Delta / Deribit / Binance / Bybit public or
  read-only access) is permitted and must remain enabled.
* Real order placement, modification, cancellation and position changes are
  prohibited during development/testing.
* Every authenticated trading operation must be mocked in unit tests.

Nothing here touches the network or real credentials: authenticated order
operations are replaced by a local fake exchange whose counter proves the real
call was never reached.
"""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from config.execution_mode import (
    ExecutionMode,
    ExecutionModeError,
    assert_deribit_order_blocked,
    assert_exchange_order_allowed,
    configured_mode_raw,
    emergency_kill_active,
    exchange_orders_allowed,
    live_confirm_ok,
    paper_safety_invariants,
    parse_mode,
    validate_mode_against_venues,
)

NO_KILL_FILE = "E:/V33_Complete_Download/V 3.3/.no_such_kill_file"
CLEAN_ENV = {
    "V32_KILL_SWITCH_FILE": NO_KILL_FILE,
    "V32_EMERGENCY_KILL": "",
}


class DefaultModeTests(unittest.TestCase):
    def test_unset_mode_resolves_to_paper(self):
        self.assertIs(parse_mode(""), ExecutionMode.PAPER)

    def test_configured_mode_defaults_to_paper(self):
        with patch.dict(os.environ, {**CLEAN_ENV, "V32_EXECUTION_MODE": ""}):
            self.assertEqual(configured_mode_raw(), "PAPER")

    def test_invalid_mode_fails_closed(self):
        with self.assertRaises(ExecutionModeError):
            parse_mode("LIVE_ISH")


class PaperModeBlocksExecutionTests(unittest.TestCase):
    def test_paper_never_allows_exchange_orders(self):
        with patch.dict(os.environ, CLEAN_ENV):
            self.assertFalse(exchange_orders_allowed(ExecutionMode.PAPER))

    def test_order_assertion_raises_in_paper(self):
        with patch.dict(os.environ, CLEAN_ENV):
            with self.assertRaises(ExecutionModeError):
                assert_exchange_order_allowed(
                    ExecutionMode.PAPER,
                    delta_testnet_flag=False,
                    delta_has_credentials=False,
                    operation="place_order",
                )

    def test_paper_invariants_keep_market_data_and_block_orders(self):
        with patch.dict(os.environ, CLEAN_ENV):
            ok, message = paper_safety_invariants(ExecutionMode.PAPER)
        self.assertTrue(ok)
        self.assertIn("market data allowed", message)
        self.assertIn("create_order blocked", message)

    def test_deribit_orders_are_always_blocked(self):
        with self.assertRaises(ExecutionModeError):
            assert_deribit_order_blocked()


class EmergencyKillTests(unittest.TestCase):
    def test_env_kill_blocks_every_mode(self):
        with patch.dict(os.environ, {**CLEAN_ENV, "V32_EMERGENCY_KILL": "1"}):
            self.assertTrue(emergency_kill_active())
            self.assertFalse(exchange_orders_allowed(ExecutionMode.PAPER))
            with self.assertRaises(ExecutionModeError):
                assert_exchange_order_allowed(
                    ExecutionMode.PAPER,
                    delta_testnet_flag=False,
                    delta_has_credentials=True,
                )
            with self.assertRaises(ExecutionModeError):
                validate_mode_against_venues(
                    ExecutionMode.PAPER,
                    delta_testnet_flag=False,
                    delta_has_credentials=True,
                )

    def test_absent_kill_file_is_inactive(self):
        with patch.dict(os.environ, CLEAN_ENV):
            self.assertFalse(emergency_kill_active())


class LiveRequiresExplicitConfirmationTests(unittest.TestCase):
    def test_live_without_confirm_token_is_refused(self):
        env = {**CLEAN_ENV, "V32_LIVE_CONFIRM": "", "V32_EXECUTION_MODE": ""}
        with patch.dict(os.environ, env):
            self.assertFalse(live_confirm_ok())
            with self.assertRaises(ExecutionModeError) as ctx:
                validate_mode_against_venues(
                    ExecutionMode.LIVE,
                    delta_testnet_flag=False,
                    delta_has_credentials=True,
                )
        self.assertIn("V32_LIVE_CONFIRM", str(ctx.exception))

    def test_live_without_credentials_is_refused(self):
        with patch.dict(os.environ, CLEAN_ENV):
            with self.assertRaises(ExecutionModeError):
                validate_mode_against_venues(
                    ExecutionMode.LIVE,
                    delta_testnet_flag=False,
                    delta_has_credentials=False,
                )

    def test_testnet_requires_testnet_flag(self):
        with patch.dict(os.environ, CLEAN_ENV):
            with self.assertRaises(ExecutionModeError):
                validate_mode_against_venues(
                    ExecutionMode.TESTNET,
                    delta_testnet_flag=False,
                    delta_has_credentials=True,
                )


class AuthenticatedOperationIsMockedTests(unittest.TestCase):
    """The ccxt order method is faked; the real call must never be reached."""

    class _FakeExchange:
        """Stand-in for an authenticated ccxt client. Counts any real attempt."""

        def __init__(self):
            self.calls = 0

        def create_order(self, *args, **kwargs):
            self.calls += 1
            return {"id": "MUST_NOT_REACH_EXCHANGE"}

    def _paper_adapter(self):
        from adapters.delta_adapter import DeltaAdapter

        adapter = DeltaAdapter.__new__(DeltaAdapter)
        adapter._creds = SimpleNamespace(testnet=False, has_credentials=False)
        adapter._sandbox_bound = False
        adapter._bound_urls = ""
        # Instance-level override: the resolver would otherwise read global settings.
        adapter._execution_mode = lambda: ExecutionMode.PAPER
        return adapter

    def test_paper_guard_blocks_the_mocked_order_call(self):
        adapter = self._paper_adapter()
        exchange = self._FakeExchange()
        adapter._install_order_guard(exchange)

        with patch.dict(os.environ, CLEAN_ENV):
            with self.assertRaises(ExecutionModeError):
                exchange.create_order("BTC/USD:USD", "market", "buy", 1.0)

        self.assertEqual(
            exchange.calls, 0,
            "the authenticated create_order must never execute in PAPER",
        )

    def test_guard_wraps_the_method_so_bypass_is_not_possible(self):
        adapter = self._paper_adapter()
        exchange = self._FakeExchange()
        original = exchange.create_order
        adapter._install_order_guard(exchange)
        self.assertIsNot(
            exchange.create_order, original,
            "the order path must be wrapped, not merely documented",
        )

    def test_cancel_is_blocked_in_paper(self):
        import asyncio

        class _Order:
            is_terminal = False
            client_id = "unit-test"
            exchange_id = "123"
            symbol = "BTC/USD:USD"

        adapter = self._paper_adapter()
        with patch.dict(os.environ, CLEAN_ENV):
            allowed = asyncio.run(adapter.cancel_order(_Order()))
        self.assertFalse(allowed, "cancellation must be blocked in PAPER")


class MarketDataRemainsEnabledTests(unittest.TestCase):
    """The policy forbids disabling live read-only market data."""

    def test_paper_mode_does_not_gate_market_data(self):
        with patch.dict(os.environ, CLEAN_ENV):
            ok, message = paper_safety_invariants(ExecutionMode.PAPER)
        self.assertTrue(ok)
        self.assertIn("market data allowed", message)

    def test_order_gate_is_scoped_to_orders_only(self):
        # The only thing PAPER disables is the exchange order API.
        with patch.dict(os.environ, CLEAN_ENV):
            self.assertFalse(exchange_orders_allowed(ExecutionMode.PAPER))
            self.assertTrue(exchange_orders_allowed(ExecutionMode.TESTNET))


if __name__ == "__main__":
    unittest.main()
