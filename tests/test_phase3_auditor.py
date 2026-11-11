"""Phase 3 — automated feature auditor and regime review."""
import unittest

import numpy as np
import polars as pl

from features.auditor import FeatureAuditor

QUESTIONS = ("meaning", "unit", "timestamp", "missingness", "incremental", "adversarial")


class FeatureAuditorTests(unittest.TestCase):
    def setUp(self):
        self.auditor = FeatureAuditor()
        rng = np.random.default_rng(7)
        n = 240
        self.values = [float(x) for x in rng.normal(size=n)]
        self.returns = [0.35 * v + float(e) for v, e in zip(self.values, rng.normal(scale=0.2, size=n))]
        self.event_ts = [1_000 + i for i in range(n)]
        self.receive_ts = [t + 5 for t in self.event_ts]
        self.decision_ts = 2_000

    def _audit(self, **overrides):
        kwargs = dict(
            feature_name="delta_obi_l1",
            values=self.values,
            forward_returns=self.returns,
            definition="L1 bid/ask size imbalance (q_bid - q_ask)/(q_bid + q_ask)",
            unit="ratio",
            event_timestamps=self.event_ts,
            receive_timestamps=self.receive_ts,
            decision_timestamp=self.decision_ts,
            missing_policy="INVALID",
            sanity_bounds=(-1.0, 1.0),
        )
        kwargs.update(overrides)
        return self.auditor.audit(**kwargs)

    def test_six_questions_all_pass_on_clean_feature(self):
        result = self._audit()
        self.assertEqual(tuple(q.question for q in result.questions), QUESTIONS)
        self.assertTrue(all(q.passed for q in result.questions), result.as_dict())
        self.assertEqual(result.passed_count, 6)
        self.assertEqual(result.status, "PASS")

    def test_placeholder_definition_fails_meaning(self):
        result = self._audit(definition="TBD")
        self.assertFalse(result.question("meaning").passed)

    def test_missing_unit_fails_unit(self):
        result = self._audit(unit="")
        self.assertFalse(result.question("unit").passed)

    def test_future_event_fails_timestamp(self):
        result = self._audit(event_timestamps=[self.decision_ts + 1] * len(self.values))
        self.assertFalse(result.question("timestamp").passed)

    def test_missingness_with_zero_policy_fails(self):
        values = list(self.values)
        values[0] = None
        result = self._audit(values=values, missing_policy="ZERO")
        self.assertFalse(result.question("missingness").passed)
        result_invalid = self._audit(values=values, missing_policy="INVALID")
        self.assertTrue(result_invalid.question("missingness").passed)

    def test_constant_feature_has_no_incremental_information(self):
        result = self._audit(values=[0.1] * len(self.values))
        self.assertFalse(result.question("incremental").passed)

    def test_unit_multiplier_injection_detected(self):
        result = self._audit(unit_multiplier=1_000.0)
        self.assertTrue(result.question("adversarial").passed)
        self.assertTrue(result.injection["unit_multiplier_detected"])

    def test_timestamp_shift_injection_detected(self):
        result = self._audit(timestamp_shift_ms=60_000)
        self.assertTrue(result.question("adversarial").passed)
        self.assertTrue(result.injection["timestamp_shift_detected"])

    def test_rank_ic_and_mutual_information_reported(self):
        result = self._audit()
        self.assertGreater(abs(result.incremental["rank_ic"]), 0.5)
        self.assertGreaterEqual(result.incremental["mutual_information"], 0.0)


class RegimeReviewTests(unittest.TestCase):
    def test_hmm_states_and_ruptures_changepoints(self):
        rng = np.random.default_rng(11)
        n = 180
        vol = np.concatenate([rng.normal(0.2, 0.02, 90), rng.normal(0.8, 0.05, 90)])
        liq = np.concatenate([rng.normal(5.0, 0.2, 90), rng.normal(2.0, 0.2, 90)])
        feature = rng.normal(size=n)
        frame = pl.DataFrame(
            {
                "timestamp": list(range(n)),
                "volatility": [float(x) for x in vol],
                "liquidity": [float(x) for x in liq],
                "delta_obi_l1": [float(x) for x in feature],
            }
        )
        result = FeatureAuditor().regime_review(
            frame,
            volatility_column="volatility",
            liquidity_column="liquidity",
            feature_columns=["delta_obi_l1"],
            n_states=2,
            seed=3,
        )
        self.assertEqual(result.status, "PASS")
        self.assertEqual(len(result.states), n)
        self.assertEqual(set(result.states), {0, 1})
        self.assertTrue(result.changepoints)
        self.assertIn("delta_obi_l1", result.regime_stats)
        self.assertEqual(list(result.regime_stats["delta_obi_l1"].keys()), [0, 1])


if __name__ == "__main__":
    unittest.main()
