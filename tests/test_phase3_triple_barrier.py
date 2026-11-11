"""Phase 3 — point-in-time, quote-executable triple-barrier labels."""
import unittest

import polars as pl

from labels.triple_barrier import (
    LABEL_FIELDS,
    LABEL_VERSION,
    barriers_from_bps,
    label_frame,
    label_triple_barrier,
    purged_temporal_split,
    validate_labels,
)


def _bar(ts, bid, ask):
    return dict(event_timestamp=ts, best_bid=bid, best_ask=ask)


class TripleBarrierTests(unittest.TestCase):
    def _label(self, **overrides):
        kwargs = dict(
            decision_timestamp=1_000,
            entry_reference_price=100.0,
            side="LONG",
            upper_barrier=105.0,
            lower_barrier=95.0,
            time_barrier=5_000,
            bars=[
                _bar(1_100, 101.0, 102.0),
                _bar(1_200, 106.0, 107.0),
            ],
            fee_bps=5.0,
            slippage_bps=2.0,
            funding_rate=0.0,
            funding_intervals=0,
        )
        kwargs.update(overrides)
        return label_triple_barrier(**kwargs)

    def test_all_eleven_fields_present(self):
        label = self._label()
        self.assertEqual(len(LABEL_FIELDS), 11)
        for name in LABEL_FIELDS:
            self.assertTrue(hasattr(label, name), name)
        self.assertEqual(label.label_version, LABEL_VERSION)

    def test_long_upper_hit_on_best_bid(self):
        label = self._label()
        self.assertEqual(label.first_barrier, "UPPER")
        self.assertEqual(label.barrier_timestamp, 1_200)
        self.assertGreater(label.after_cost_return, 0.0)
        self.assertGreaterEqual(label.MFE, 0.06)

    def test_long_lower_hit_on_best_bid(self):
        label = self._label(bars=[_bar(1_100, 94.0, 95.0)])
        self.assertEqual(label.first_barrier, "LOWER")
        self.assertLess(label.after_cost_return, 0.0)
        self.assertLessEqual(label.MAE, -0.06)

    def test_short_lower_hit_on_best_ask(self):
        label = self._label(
            side="SHORT",
            bars=[
                _bar(1_100, 90.0, 96.0),
                _bar(1_200, 92.0, 94.0),
            ],
        )
        self.assertEqual(label.first_barrier, "LOWER")
        self.assertEqual(label.barrier_timestamp, 1_200)
        self.assertGreater(label.after_cost_return, 0.0)

    def test_vertical_barrier_censored(self):
        label = self._label(bars=[_bar(4_000, 101.0, 102.0)])
        self.assertEqual(label.first_barrier, "VERTICAL")
        self.assertTrue(label.censored)
        self.assertEqual(label.barrier_timestamp, 4_000)

    def test_pre_decision_bar_cannot_trigger(self):
        label = self._label(bars=[_bar(900, 200.0, 201.0), _bar(4_000, 101.0, 102.0)])
        self.assertEqual(label.first_barrier, "VERTICAL")

    def test_funding_reduces_long_return(self):
        base = self._label()
        funded = self._label(funding_rate=0.001, funding_intervals=1)
        self.assertLess(funded.after_cost_return, base.after_cost_return)
        self.assertAlmostEqual(base.after_cost_return - funded.after_cost_return, 0.001, places=6)

    def test_barriers_from_bps(self):
        upper, lower = barriers_from_bps(100.0, 50.0, 30.0)
        self.assertAlmostEqual(upper, 100.5)
        self.assertAlmostEqual(lower, 99.7)

    def test_label_frame_and_validation(self):
        frame = label_frame([self._label(), self._label(side="SHORT")])
        self.assertTrue(set(LABEL_FIELDS).issubset(set(frame.columns)))
        self.assertEqual(frame.height, 2)
        self.assertTrue(validate_labels(frame)["valid"])

    def test_validation_rejects_future_free_ordering(self):
        frame = label_frame([self._label()])
        broken = frame.with_columns(pl.lit(0).alias("barrier_timestamp"), pl.lit(0).alias("decision_timestamp"))
        result = validate_labels(broken)
        self.assertFalse(result["valid"])
        self.assertTrue(result["errors"])

    def test_purged_split_has_no_boundary_crossing(self):
        labels = []
        for i in range(10):
            labels.append(
                self._label(
                    decision_timestamp=1_000 + i * 1_000,
                    time_barrier=1_000 + i * 1_000 + 2_000,
                    bars=[_bar(1_000 + i * 1_000 + 1_000, 101.0, 102.0)],
                )
            )
        frame = label_frame(labels)
        train, test = purged_temporal_split(frame, train_fraction=0.6, embargo_ms=0)
        train_ts = set(frame["decision_timestamp"].to_list()[i] for i in train)
        test_ts = [frame["decision_timestamp"].to_list()[i] for i in test]
        self.assertTrue(test_ts)
        max_train_barrier = max(
            frame["barrier_timestamp"].to_list()[i] for i in train
        )
        self.assertLess(max_train_barrier, min(test_ts))


if __name__ == "__main__":
    unittest.main()
