import json
import unittest
import zlib
from decimal import Decimal

from storage.phase2.delta_l2 import (
    DeltaL2Book,
    L2CaptureStats,
    L2ChecksumMismatch,
    L2InvalidBook,
    L2SequenceGap,
    L2SnapshotRequired,
    _handle_message,
    compute_checksum,
    epoch_us_to_ms,
    l2_row,
    reconnect_delay,
)
from storage.phase2.schema import coerce_row

TS_US = 1_671_140_718_980_723


def _levels(pairs):
    return [[p, s] for p, s in pairs]


def _checksum(bids, asks):
    b = {Decimal(p): (p, s) for p, s in bids}
    a = {Decimal(p): (p, s) for p, s in asks}
    return compute_checksum(b, a)


def _snapshot(seq=100, bids=(("100.0", "5"), ("99.0", "7")), asks=(("101.0", "4"), ("102.0", "6"))):
    return {
        "type": "ob_updates",
        "action": "snapshot",
        "sy": "BTCUSD",
        "seq": seq,
        "ts": TS_US,
        "b": _levels(bids),
        "a": _levels(asks),
        "cs": _checksum(bids, asks),
    }


def _update(seq, bids=(), asks=(), cs=None):
    msg = {
        "type": "ob_updates",
        "action": "update",
        "sy": "BTCUSD",
        "seq": seq,
        "ts": TS_US + seq,
        "b": _levels(bids),
        "a": _levels(asks),
    }
    if cs is not None:
        msg["cs"] = cs
    return msg


class DeltaL2ChecksumTests(unittest.TestCase):
    def test_official_documented_checksum_matches(self):
        bids = [("16918.0", "602"), ("16917.5", "1792"), ("16917.0", "2039")]
        asks = [("16919.0", "1087"), ("16919.5", "1193"), ("16920.0", "510")]
        self.assertEqual(_checksum(bids, asks), 2_178_756_498)

    def test_checksum_uses_top_ten_levels_only(self):
        bids = [(str(100 - i), "1") for i in range(12)]
        asks = [(str(101 + i), "1") for i in range(12)]
        expected_string = (
            ",".join(f"{101 + i}:1" for i in range(10))
            + "|"
            + ",".join(f"{100 - i}:1" for i in range(10))
        )
        self.assertEqual(_checksum(bids, asks), zlib.crc32(expected_string.encode()) & 0xFFFFFFFF)


class DeltaL2BookTests(unittest.TestCase):
    def test_snapshot_then_update_applies_and_removes_levels(self):
        book = DeltaL2Book("BTCUSD")
        snap = book.apply(_snapshot())
        self.assertTrue(snap.is_snapshot)
        self.assertEqual(snap.sequence, 100)
        self.assertEqual((snap.bid_price, snap.ask_price), (100.0, 101.0))
        self.assertEqual((snap.bid_levels, snap.ask_levels), (2, 2))

        upd = book.apply(_update(101, bids=(("100.0", "0"),), asks=(("101.0", "0"),)))
        self.assertFalse(upd.is_snapshot)
        self.assertEqual(upd.sequence, 101)
        self.assertEqual((upd.bid_price, upd.ask_price), (99.0, 102.0))
        self.assertEqual((upd.bid_levels, upd.ask_levels), (1, 1))

    def test_update_before_snapshot_fails_closed(self):
        book = DeltaL2Book("BTCUSD")
        with self.assertRaises(L2SnapshotRequired):
            book.apply(_update(1, bids=(("100.0", "1"),)))
        self.assertFalse(book.snapshot_seen)
        self.assertEqual(book.bids, {})
        self.assertEqual(book.asks, {})

    def test_sequence_gap_invalidates_book_until_new_snapshot(self):
        book = DeltaL2Book("BTCUSD")
        book.apply(_snapshot(seq=10))
        with self.assertRaises(L2SequenceGap) as ctx:
            book.apply(_update(12, bids=(("100.0", "1"),)))
        self.assertEqual(ctx.exception.expected, 11)
        self.assertEqual(ctx.exception.missing, 1)
        self.assertFalse(book.snapshot_seen)
        with self.assertRaises(L2SnapshotRequired):
            book.apply(_update(13, bids=(("100.0", "1"),)))

    def test_checksum_mismatch_invalidates_book(self):
        book = DeltaL2Book("BTCUSD")
        bad = _snapshot()
        bad["cs"] = int(bad["cs"]) ^ 0x1
        with self.assertRaises(L2ChecksumMismatch):
            book.apply(bad)
        self.assertFalse(book.snapshot_seen)

    def test_crossed_or_locked_book_is_rejected(self):
        book = DeltaL2Book("BTCUSD")
        with self.assertRaises(L2InvalidBook):
            book.apply(_snapshot(bids=(("102.0", "1"),), asks=(("101.0", "1"),)))

    def test_zero_size_update_cannot_empty_a_side(self):
        book = DeltaL2Book("BTCUSD")
        book.apply(_snapshot(bids=(("100.0", "1"),), asks=(("101.0", "1"),)))
        with self.assertRaises(L2InvalidBook):
            book.apply(_update(101, asks=(("101.0", "0"),)))
        self.assertFalse(book.snapshot_seen)

    def test_timestamp_is_documented_epoch_microseconds(self):
        us, ms = epoch_us_to_ms(TS_US)
        self.assertEqual(us, TS_US)
        self.assertEqual(ms, TS_US // 1000)
        with self.assertRaises(L2InvalidBook):
            epoch_us_to_ms(12345)


class DeltaL2RowTests(unittest.TestCase):
    def test_row_preserves_source_timestamp_sequence_and_depth(self):
        book = DeltaL2Book("BTCUSD")
        view = book.apply(_snapshot())
        row = l2_row(view, underlying="BTC", receive_ms=TS_US // 1000 + 5, local_ms=TS_US // 1000 + 6)
        canonical = coerce_row(dict(row))
        self.assertEqual(canonical["event_type"], "orderbook_snapshot")
        self.assertEqual(canonical["sequence_id"], "100")
        self.assertEqual(canonical["event_timestamp_utc"], TS_US // 1000)
        self.assertLess(canonical["event_timestamp_utc"], canonical["receive_timestamp_utc"])
        self.assertEqual(canonical["source_row_id"], "BTCUSD:100")
        self.assertEqual(canonical["raw_event_time"], str(TS_US))
        self.assertEqual(canonical["bid_price"], 100.0)
        self.assertEqual(canonical["ask_size"], 4.0)
        vendor = json.loads(canonical["vendor_fields_json"])
        self.assertEqual(vendor["seq"], 100)
        self.assertTrue(vendor["checksum_ok"])
        self.assertEqual(vendor["book_bid_levels"], 2)
        self.assertEqual(vendor["bids_top"][0], ["100.0", "5"])

    def test_update_row_is_delta_and_carries_changed_levels(self):
        book = DeltaL2Book("BTCUSD")
        book.apply(_snapshot())
        view = book.apply(_update(101, bids=(("100.0", "8"),)))
        row = coerce_row(
            l2_row(view, underlying="BTC", receive_ms=TS_US // 1000 + 5, local_ms=TS_US // 1000 + 6)
        )
        self.assertEqual(row["event_type"], "orderbook_delta")
        self.assertFalse(row["is_snapshot"])
        self.assertEqual(row["bid_size"], 8.0)


class DeltaL2DispatchTests(unittest.TestCase):
    def test_sequence_gap_requests_resubscribe_and_emits_no_row(self):
        stats = L2CaptureStats()
        books = {"BTCUSD": DeltaL2Book("BTCUSD")}
        rows = []
        books["BTCUSD"].apply(_snapshot(seq=5))
        resubscribe = _handle_message(
            _update(7, bids=(("100.0", "1"),)),
            books,
            stats,
            rows,
            underlying_by_symbol={"BTCUSD": "BTC"},
            receive_ms=TS_US // 1000,
            local_ms=TS_US // 1000,
        )
        self.assertTrue(resubscribe)
        self.assertEqual(stats.sequence_gaps, 1)
        self.assertEqual(rows, [])

    def test_valid_update_is_recorded(self):
        stats = L2CaptureStats()
        books = {"BTCUSD": DeltaL2Book("BTCUSD")}
        rows = []
        books["BTCUSD"].apply(_snapshot(seq=5))
        resubscribe = _handle_message(
            _update(6, bids=(("100.0", "9"),)),
            books,
            stats,
            rows,
            underlying_by_symbol={"BTCUSD": "BTC"},
            receive_ms=TS_US // 1000,
            local_ms=TS_US // 1000,
        )
        self.assertFalse(resubscribe)
        self.assertEqual(stats.updates, 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["sequence_id"], "6")

    def test_reconnect_backoff_is_bounded(self):
        self.assertEqual(reconnect_delay(0), 0.5)
        self.assertEqual(reconnect_delay(1), 1.0)
        self.assertEqual(reconnect_delay(10), 5.0)


if __name__ == "__main__":
    unittest.main()
