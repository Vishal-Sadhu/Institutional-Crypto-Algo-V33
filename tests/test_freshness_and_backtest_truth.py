from types import SimpleNamespace
import unittest

from adapters.delta_adapter import DataStatus
from backtesting.production_parity import preflight_production_parity
from main_async import build_score_inputs


class _DeltaStub:
    def __init__(self, ticker_status):
        self._ticker_status = ticker_status

    def get_ticker(self, _symbol):
        ticker = SimpleNamespace(funding_rate=0.0)
        return ticker, self._ticker_status

    def get_liquidity(self, _symbol):
        return SimpleNamespace(score=85.0), DataStatus.VALID


class FreshnessSeparationTests(unittest.TestCase):
    def _build(self, *, tape_fresh, ticker_status):
        cvd = SimpleNamespace(delta_perp_fresh=tape_fresh, cvd_score=73.0)
        return build_score_inputs(
            gex_result=None,
            cvd_result=cvd,
            cross_result=None,
            delta=_DeltaStub(ticker_status),
            deribit=SimpleNamespace(
                get_options_chain=lambda _currency: (None, DataStatus.MISSING)
            ),
            asset_sym="BTCUSD",
            currency="BTC",
            dq_score=100.0,
        )

    def test_quiet_tape_does_not_mark_execution_feed_stale(self):
        inp = self._build(tape_fresh=False, ticker_status=DataStatus.VALID)
        self.assertTrue(inp.delta_fresh)
        self.assertEqual(inp.cvd_score, 50.0)
        self.assertEqual(inp.component_status["cvd"], "INVALID_STALE_TAPE")

    def test_stale_ticker_still_blocks_execution_freshness(self):
        inp = self._build(tape_fresh=True, ticker_status=DataStatus.STALE)
        self.assertFalse(inp.delta_fresh)
        self.assertEqual(inp.cvd_score, 73.0)


class BacktestTruthTests(unittest.TestCase):
    def test_ohlcv_only_dataset_cannot_claim_true_e2e(self):
        dataset = SimpleNamespace(options_chain=None, delta_ticks=None, delta_l2=None)
        preflight = preflight_production_parity(dataset, asset="BTC")
        self.assertFalse(preflight.can_run_true_e2e)
        self.assertEqual(preflight.classification, "BLOCKED")
        self.assertTrue(any("delta_ticks" in x for x in preflight.blockers))


if __name__ == "__main__":
    unittest.main()
