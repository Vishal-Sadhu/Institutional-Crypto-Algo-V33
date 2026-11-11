import unittest

from adapters.deribit_adapter import DataStatus
from analytics.delta_vs_deribit_engine import (
    DeltaVsDeribitEngine,
    DislocMetric,
    MetricDirection,
)
from config.settings import EntryThresholds, ScoringWeights
from features.microstructure import L1Quote, cks_l1_e
from scoring.institutional_scorer import InstitutionalScorer, ScoreInputs


class DirectionalScoringTests(unittest.TestCase):
    def setUp(self):
        self.scorer = InstitutionalScorer(
            weights=ScoringWeights(
                dealer_positioning=31,
                spot_perp_cvd=23,
                options_flow=0,
                oi_funding=15,
                liquidity_liquidation=15,
                market_structure=0,
                order_flow=0,
                vanna_charm=8,
                cross_exchange=8,
                footprint=0,
            ),
            thresholds=EntryThresholds(),
        )

    @staticmethod
    def _inputs(bias, directional):
        return ScoreInputs(
            gex_score=directional,
            vanna_score=directional,
            charm_score=directional,
            cvd_score=directional,
            oi_funding_score=directional,
            vanna_charm_combined=directional,
            liquidity_score=100,
            liquidation_score=100,
            cross_exchange_confirmation=100,
            cross_exchange_conflict=0,
            data_quality_score=100,
            deribit_options_fresh=True,
            delta_fresh=True,
            bias=bias,
        )

    def test_bull_and_mirrored_bear_have_equal_conviction(self):
        bull = self.scorer.compute(self._inputs("BULLISH", 90), "BTC")
        bear = self.scorer.compute(self._inputs("BEARISH", 10), "BTC")
        self.assertAlmostEqual(bull.final_score, bear.final_score)
        self.assertEqual(bull.decision, bear.decision)

    def test_bearish_evidence_no_longer_suppresses_sell_score(self):
        aligned = self.scorer.compute(self._inputs("BEARISH", 10), "BTC")
        opposed = self.scorer.compute(self._inputs("BEARISH", 90), "BTC")
        self.assertGreater(aligned.final_score, opposed.final_score)


class CrossExchangeDirectionTests(unittest.TestCase):
    def setUp(self):
        self.engine = object.__new__(DeltaVsDeribitEngine)
        self.engine._previous_values = {}

    def test_positive_absolute_price_is_not_automatically_bullish(self):
        first = self.engine._change_direction("px", 80_000, DataStatus.VALID)
        falling = self.engine._change_direction("px", 79_900, DataStatus.VALID)
        self.assertEqual(first, MetricDirection.NEUTRAL)
        self.assertEqual(falling, MetricDirection.BEARISH)

    def test_neutral_metric_is_not_confirmation_denominator(self):
        neutral = DislocMetric(
            name="open_interest",
            delta_status=DataStatus.VALID,
            deribit_status=DataStatus.VALID,
            delta_direction=MetricDirection.NEUTRAL,
            deribit_direction=MetricDirection.NEUTRAL,
            weight=10,
        )
        agreeing = DislocMetric(
            name="orderbook_imbalance",
            delta_status=DataStatus.VALID,
            deribit_status=DataStatus.VALID,
            delta_direction=MetricDirection.BEARISH,
            deribit_direction=MetricDirection.BEARISH,
            agrees=True,
            weight=1,
        )
        confirmation, conflict, valid, bias = self.engine._aggregate_scores(
            [neutral, agreeing]
        )
        self.assertEqual(valid, 2)
        self.assertEqual(confirmation, 100)
        self.assertEqual(conflict, 0)
        self.assertEqual(bias, MetricDirection.BEARISH)


class ContOFITests(unittest.TestCase):
    def test_cks_best_bid_size_increase_adds_bid_size(self):
        prev = L1Quote(pb=100, qb=5, pa=101, qa=7)
        cur = L1Quote(pb=100, qb=8, pa=101, qa=7)
        self.assertEqual(cks_l1_e(prev, cur), 3)

    def test_cks_bid_down_and_ask_down_follow_published_identity(self):
        prev = L1Quote(pb=100, qb=5, pa=101, qa=7)
        cur = L1Quote(pb=99, qb=4, pa=100, qa=6)
        self.assertEqual(cks_l1_e(prev, cur), -11)


if __name__ == "__main__":
    unittest.main()
