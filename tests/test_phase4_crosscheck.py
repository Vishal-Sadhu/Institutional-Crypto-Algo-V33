"""Phase 4 — independent hftbacktest / NautilusTrader / Numba cross-checks."""
import unittest

from execution.crosscheck import (
    build_hftbacktest_events,
    numba_ofi_parity,
    run_hftbacktest_slice,
    run_nautilus_slice,
)

BASE_NS = 1_700_000_000_000_000_000
EVENT_TYPE_MASK = (1 << 28) - 1


def _book_rows(n=30):
    rows = []
    for i in range(n):
        ts = BASE_NS + i * 1_000_000
        bid = 100.0 + (i % 5) * 0.01
        rows.append(
            dict(
                event_timestamp=ts,
                receive_timestamp=ts,
                best_bid=bid,
                best_ask=bid + 0.01,
                bid_size=10.0,
                ask_size=10.0,
                sequence_id=i,
                is_snapshot=True,
            )
        )
    return rows


def _trade_rows(book_rows):
    rows = []
    for i, book in enumerate(book_rows):
        ts = book["event_timestamp"] + 500_000
        rows.append(
            dict(
                trade_id=f"t{i}",
                event_timestamp=ts,
                receive_timestamp=ts,
                price=book["best_ask"],
                size=1.0,
                aggressor="BUY",
            )
        )
    return rows


class FeedBuilderTests(unittest.TestCase):
    def test_bbo_rows_expand_to_level_replace_events(self):
        book = _book_rows(3)
        trades = _trade_rows(book)
        events = build_hftbacktest_events(book, trades)
        # Every row moves both prices: add+add, then delete+add per side.
        self.assertEqual(len(events), 2 * len(book) + 2 * (len(book) - 1) + len(trades))

    def test_event_timestamps_are_ordered(self):
        events = build_hftbacktest_events(_book_rows(5), [])
        stamps = [e[1] for e in events]
        self.assertEqual(stamps, sorted(stamps))

    def test_price_move_deletes_before_adding(self):
        events = build_hftbacktest_events(_book_rows(2), [])
        flags = [e[0] for e in events]
        self.assertEqual(len(flags), 6)
        self.assertEqual(flags[2] & EVENT_TYPE_MASK, 1)  # DEPTH delete of the old bid
        self.assertAlmostEqual(events[2][4], 0.0)
        self.assertEqual(flags[3] & EVENT_TYPE_MASK, 1)  # DEPTH add of the new bid

    def test_feed_avoids_depth_clear_events(self):
        # DEPTH_CLEAR_EVENT stalls elapse() on sparse BBO feeds in hftbacktest 2.4.4.
        events = build_hftbacktest_events(_book_rows(50), [])
        self.assertNotIn(3, [e[0] & EVENT_TYPE_MASK for e in events])

    def test_event_timestamps_are_nanoseconds(self):
        book = _book_rows(3)
        events = build_hftbacktest_events(book, [])
        span_ns = events[-1][1]
        self.assertEqual(span_ns, 2_000_000)  # 2 ms between first and last row


class HftBacktestTests(unittest.TestCase):
    def test_marketable_buy_fills(self):
        book = _book_rows(30)
        result = run_hftbacktest_slice(book, _trade_rows(book), order_qty=1.0, submit_index=5)
        self.assertEqual(result["status"], "FILLED")
        self.assertAlmostEqual(result["exec_qty"], 1.0, places=9)
        self.assertGreater(result["n_feed_rows"], 0)
        self.assertGreater(result["n_elapse_steps"], 0)
        self.assertEqual(result["assumptions"]["queue_model"], "RISK_ADVERSE")
        self.assertAlmostEqual(result["assumptions"]["latency_ns"], 1_000_000)

    def test_passive_order_reports_queue_state(self):
        book = _book_rows(30)
        result = run_hftbacktest_slice(book, _trade_rows(book), order_qty=1.0, submit_index=5)
        self.assertIn(result["passive_status"], {"NEW", "FILLED", "CANCELED", "EXPIRED"})
        self.assertLessEqual(result["passive_exec_qty"], 1.0)

    def test_depth_is_reconstructed_from_bbo(self):
        book = _book_rows(10)
        result = run_hftbacktest_slice(book, _trade_rows(book), order_qty=1.0, submit_index=2)
        self.assertGreater(result["final_best_ask"], result["final_best_bid"])


class NautilusTests(unittest.TestCase):
    def test_round_trip_accounting_identity(self):
        book = _book_rows(30)
        result = run_nautilus_slice(book, buy_index=2, sell_index=10, qty=1.0)
        self.assertEqual(result["n_fills"], 2)
        self.assertGreater(result["n_quotes"], 0)
        self.assertAlmostEqual(result["round_trip_identity_residual"], 0.0, places=6)
        self.assertGreater(result["fees"], 0.0)
        self.assertGreater(result["account_total"], 0.0)


class NumbaTests(unittest.TestCase):
    def test_ofi_parity_is_bit_identical(self):
        result = numba_ofi_parity(_book_rows(40))
        self.assertTrue(result["bit_identical"])
        self.assertEqual(result["max_abs_diff"], 0.0)
        self.assertEqual(result["n_rows"], 40)
        self.assertTrue(result["parity_checked"])

    def test_jit_only_applied_when_faster_and_exact(self):
        result = numba_ofi_parity(_book_rows(64))
        if result["applied"]:
            self.assertGreater(result["speedup"], 1.0)
            self.assertTrue(result["bit_identical"])


if __name__ == "__main__":
    unittest.main()
