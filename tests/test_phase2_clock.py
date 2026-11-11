import unittest

import pyarrow as pa

from storage.phase2 import clock
from storage.phase2.pit import asof_join, join_summary


def _estimate(label="feed", offset=600, mad=20, reference="capture receive clock"):
    return clock.OffsetEstimate(
        label=label,
        offset_ms=offset,
        mad_ms=mad,
        samples=1_000,
        method="test",
        reference=reference,
    )


class VenueTimeParseTests(unittest.TestCase):
    def test_binance(self):
        self.assertEqual(clock.parse_venue_ms("binance", {"serverTime": 1_793_521_000_123}), 1_793_521_000_123)

    def test_bybit_uses_full_epoch_nanoseconds(self):
        payload = {"result": {"timeSecond": "1793521000", "timeNano": "1793521000123456789"}}
        self.assertEqual(clock.parse_venue_ms("bybit", payload), 1_793_521_000_123)

    def test_bybit_seconds_fallback(self):
        payload = {"result": {"timeSecond": "1793521000"}}
        self.assertEqual(clock.parse_venue_ms("bybit", payload), 1_793_521_000_000)

    def test_deribit(self):
        self.assertEqual(clock.parse_venue_ms("deribit", {"result": 1_793_521_000_123}), 1_793_521_000_123)

    def test_okx(self):
        payload = {"code": "0", "data": [{"ts": "1793521000123"}]}
        self.assertEqual(clock.parse_venue_ms("okx", payload), 1_793_521_000_123)

    def test_unparsable_returns_none(self):
        self.assertIsNone(clock.parse_venue_ms("binance", {"nope": 1}))
        self.assertIsNone(clock.parse_venue_ms("unknown", {"serverTime": 1}))


class OffsetEstimationTests(unittest.TestCase):
    def test_median_mad(self):
        med, mad = clock.median_mad([1, 2, 3, 4, 100])
        self.assertEqual(med, 3)
        self.assertEqual(mad, 1)

    def test_push_offset_is_robust_to_bursts(self):
        event = []
        receive = []
        for i in range(400):
            receive.append(1_000_000 + i)
            event.append(1_000_000 + i + 600 + (i % 101))
        # Bursts delivered late must not move the median.
        for i in range(5):
            receive.append(2_000_000 + i)
            event.append(2_000_000 + i + 5_000)
        est = clock.estimate_push_offset("delta_l2", event, receive)
        self.assertIsNotNone(est)
        assert est is not None
        self.assertGreaterEqual(est.offset_ms, 600)
        self.assertLess(est.offset_ms, 760)
        self.assertGreaterEqual(est.guard_margin_ms, 50)

    def test_push_offset_rejects_small_sample(self):
        self.assertIsNone(clock.estimate_push_offset("x", [1, 2], [1, 2]))

    def test_push_offset_rejects_noisy_feed(self):
        event = []
        receive = []
        for i in range(400):
            receive.append(i)
            event.append(i + (i % 2) * 5_000)
        self.assertIsNone(clock.estimate_push_offset("x", event, receive))


class AlignmentTests(unittest.TestCase):
    def _table(self):
        return pa.table({
            "symbol": ["BTCUSD", "BTCUSD"],
            "event_timestamp_utc": [1_000_600, 2_000_600],
            "receive_timestamp_utc": [1_001_000, 2_001_000],
        })

    def test_align_adds_columns_and_preserves_raw(self):
        raw = self._table()
        raw_events = raw.column("event_timestamp_utc").to_pylist()
        raw_receive = raw.column("receive_timestamp_utc").to_pylist()
        out, meta = clock.align_table(raw, event=_estimate(offset=600, mad=20))
        self.assertEqual(raw.column("event_timestamp_utc").to_pylist(), raw_events)
        self.assertEqual(raw.column("receive_timestamp_utc").to_pylist(), raw_receive)
        self.assertEqual(out.column("event_timestamp_aligned_utc").to_pylist(), [1_000_000, 2_000_000])
        self.assertEqual(out.column("receive_timestamp_aligned_utc").to_pylist(), raw_receive)
        # mad=20 -> margin 60
        self.assertEqual(out.column("event_guard_timestamp_utc").to_pylist(), [1_000_060, 2_000_060])
        self.assertFalse(meta["raw_columns_modified"])

    def test_no_estimate_means_no_alignment(self):
        raw = self._table()
        out, _ = clock.align_table(raw)
        self.assertEqual(
            out.column("event_timestamp_aligned_utc").to_pylist(),
            raw.column("event_timestamp_utc").to_pylist(),
        )
        self.assertEqual(
            out.column("event_guard_timestamp_utc").to_pylist(),
            raw.column("event_timestamp_utc").to_pylist(),
        )

    def test_missing_column_raises(self):
        with self.assertRaises(KeyError):
            clock.align_table(pa.table({"x": [1]}))


class PitAlignmentTests(unittest.TestCase):
    def _join(self, right_event, decision, *, event=None, receive=None, max_age_ms=5_000):
        right = pa.table({
            "symbol": ["BTCUSD"],
            "event_timestamp_utc": [right_event],
            "receive_timestamp_utc": [right_event - 100 if receive is None else receive],
        })
        right, _ = clock.align_table(right, event=event)
        left = pa.table({
            "symbol": ["BTCUSD"],
            "decision_timestamp_utc": [decision],
        })
        out = asof_join(
            left, right,
            left_time="decision_timestamp_utc",
            right_time="receive_timestamp_aligned_utc",
            keys=("symbol",),
            max_age_ms=max_age_ms,
            right_event_time="event_guard_timestamp_utc",
        )
        return join_summary(out)

    def test_raw_future_event_is_leakage(self):
        summary = self._join(10_100, 10_000)
        self.assertEqual(summary["status_counts"]["FUTURE_EVENT_TIME"], 1)

    def test_measured_offset_makes_the_join_correct(self):
        # Venue clock 600 ms ahead: the event really happened at 9_500.
        summary = self._join(10_100, 10_000, event=_estimate(offset=600, mad=0))
        self.assertEqual(summary["status_counts"]["JOINED"], 1)
        self.assertEqual(summary["leakage_rows"], 0)

    def test_guard_margin_stays_conservative(self):
        # Aligned event is 9_600 but the 3*MAD margin pushes the guard to 9_660,
        # past the 9_650 decision: still leakage, as uncertainty requires.
        summary = self._join(10_200, 9_650, event=_estimate(offset=600, mad=20), receive=9_500)
        self.assertEqual(summary["status_counts"]["FUTURE_EVENT_TIME"], 1)

    def test_alignment_never_hides_a_genuinely_future_event(self):
        summary = self._join(11_000, 10_000, event=_estimate(offset=600, mad=0), receive=9_900)
        self.assertEqual(summary["status_counts"]["FUTURE_EVENT_TIME"], 1)


class ReferenceClusterTests(unittest.TestCase):
    @staticmethod
    def _fake_fetch(offset_ms):
        def fetch(url, timeout_s):
            venue = "binance" if "binance" in url else ("bybit" if "bybit" in url else "deribit")
            before, after = 1_000_000, 1_000_100
            server = (before + after) // 2 + offset_ms
            if venue == "binance":
                payload = {"serverTime": server}
            elif venue == "bybit":
                payload = {"result": {"timeNano": str(server * 1_000_000)}}
            else:
                payload = {"result": server}
            return payload, before, after
        return fetch

    def test_consensus(self):
        est = clock.sample_reference_clocks(samples=2, fetch=self._fake_fetch(250))
        self.assertIsNotNone(est)
        assert est is not None
        self.assertEqual(est.offset_ms, 250)
        self.assertEqual(est.samples, 6)

    def test_noisy_venue_is_dropped_from_consensus(self):
        # A slow handshake on one venue biases only its RTT midpoint; the
        # consensus must stay on the venues that measured cleanly.
        clean = self._fake_fetch(250)
        calls = {"bybit": 0}

        def fetch(url, timeout_s):
            if "bybit" in url:
                calls["bybit"] += 1
                _payload, before, after = clean(url, timeout_s)
                shift = -2_800 if calls["bybit"] == 1 else +3_200
                server = (before + after) // 2 + 250 + shift
                return {"result": {"timeNano": str(server * 1_000_000)}}, before, after
            return clean(url, timeout_s)

        est = clock.sample_reference_clocks(samples=2, fetch=fetch)
        self.assertIsNotNone(est)
        assert est is not None
        self.assertEqual(est.offset_ms, 250)
        self.assertEqual(est.mad_ms, 0)
        self.assertEqual(est.samples, 4)
        self.assertEqual(est.details["consensus_venues"], ["binance", "deribit"])
        self.assertEqual(est.details["dropped_venues"], ["bybit"])

    def test_too_few_samples_returns_none(self):
        def fetch(url, timeout_s):
            raise OSError("blocked")
        self.assertIsNone(clock.sample_reference_clocks(samples=2, fetch=fetch))

    def test_date_header_parser(self):
        self.assertEqual(clock.utc_date_ms("Sun, 01 Nov 2026 07:00:00 GMT"), 1_793_516_400_000)
        self.assertIsNone(clock.utc_date_ms(""))


if __name__ == "__main__":
    unittest.main()
