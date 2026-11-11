import unittest
from types import SimpleNamespace

from analytics.live_microstructure import LiveMicrostructureFeatures
from analytics.delta_vs_deribit_engine import DeltaVsDeribitEngine
from adapters.deribit_adapter import DataStatus, OrderBookLevel, OrderBookSnapshot
from scoring.institutional_scorer import InstitutionalScorer, ScoreInputs


class LivePipelineFixTests(unittest.TestCase):
    def test_cont_ofi_uses_successive_book_events(self):
        f = LiveMicrostructureFeatures()
        b1 = OrderBookSnapshot("BTCUSDT", bids=[OrderBookLevel(100, 10)], asks=[OrderBookLevel(101, 10)])
        b2 = OrderBookSnapshot("BTCUSDT", bids=[OrderBookLevel(100, 20)], asks=[OrderBookLevel(101, 5)])
        self.assertFalse(f._order_flow(b1, DataStatus.VALID).available)
        out = f._order_flow(b2, DataStatus.VALID)
        self.assertTrue(out.available)
        self.assertGreater(out.score, 50.0)

    def test_unavailable_positive_weight_is_rescaled(self):
        scorer = InstitutionalScorer()
        inp = ScoreInputs(component_available={
            "dealer_positioning": True, "spot_perp_cvd": False,
            "options_flow": False, "oi_funding": False,
            "liquidity_liq": False, "market_structure": False,
            "order_flow": False, "vanna_charm": False,
            "cross_exchange": False, "footprint": False,
        })
        weights = scorer._effective_weights(scorer._weights, inp)
        self.assertEqual(weights, {"dealer_positioning": 1.0})

    def test_liquidation_silence_does_not_fake_neutral(self):
        scorer = InstitutionalScorer()
        inp = ScoreInputs(liquidity_score=83.0, liquidation_score=50.0,
                          component_status={"liquidation": "LIQUIDATION_NO_EVENTS"})
        self.assertEqual(scorer._liquidity_liquidation(inp), 83.0)

    def test_delta_zero_mark_uses_executable_bbo_mid(self):
        ticker = SimpleNamespace(bid=79999.0, ask=80001.0, mark_price=0.0,
                                 last=0.0, index_price=0.0)
        self.assertEqual(DeltaVsDeribitEngine._ticker_mid(ticker), 80000.0)

    def test_spot_fallback_does_not_stop_at_zero_index(self):
        ticker = SimpleNamespace(bid=79999.0, ask=80001.0, mark_price=0.0,
                                 last=79998.0, index_price=0.0)
        selected = DeltaVsDeribitEngine._first_positive(
            ticker.index_price, ticker.last, DeltaVsDeribitEngine._ticker_mid(ticker)
        )
        self.assertEqual(selected, 79998.0)


if __name__ == "__main__":
    unittest.main()
