import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from storage.phase2.delta_l2 import compute_checksum
from storage.phase2.l2_replay import (
    L2Replay,
    L2ReplayError,
    RawIntegrityError,
    RawFrame,
    discover_raw_files,
    iter_raw_frames,
    payload_digest,
    replay_root,
    rows_digest,
)
from storage.phase2.schema import iso_utc

TS_US = 1_700_000_000_000_000
FETCHED_MS = 1_700_000_000_000


def _levels(pairs):
    return [[p, s] for p, s in pairs]


def _checksum(bids, asks):
    b = {Decimal(p): (p, s) for p, s in bids}
    a = {Decimal(p): (p, s) for p, s in asks}
    return compute_checksum(b, a)


def _snapshot(*, symbol="BTCUSD", seq=100, bids=(("100.0", "5"), ("99.0", "7")),
              asks=(("101.0", "4"), ("102.0", "6")), ts=TS_US, cs="auto"):
    msg = {
        "type": "ob_updates",
        "action": "snapshot",
        "sy": symbol,
        "seq": seq,
        "ts": ts,
        "b": _levels(bids),
        "a": _levels(asks),
    }
    if cs == "auto":
        msg["cs"] = _checksum(bids, asks)
    elif cs is not None:
        msg["cs"] = cs
    return msg


def _update(*, symbol="BTCUSD", seq, bids=(), asks=(), ts=None, cs=None):
    msg = {
        "type": "ob_updates",
        "action": "update",
        "sy": symbol,
        "seq": seq,
        "ts": TS_US + seq if ts is None else ts,
        "b": _levels(bids),
        "a": _levels(asks),
    }
    if cs is not None:
        msg["cs"] = cs
    return msg


def _write_raw(directory, messages, *, name="run=test.jsonl", start_ms=FETCHED_MS, step_ms=10):
    path = Path(directory) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for index, message in enumerate(messages):
        record = {
            "fetched_at_utc": iso_utc(start_ms + index * step_ms),
            "endpoint": "WS ob_updates",
            "content_type": "application/json",
            "payload_sha256": payload_digest(message),
            "meta": {},
            "payload": message,
        }
        lines.append(json.dumps(record, sort_keys=True))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _frame(message, *, line_no=1, fetched_ms=FETCHED_MS, path="raw.jsonl"):
    return RawFrame(
        path=path,
        line_no=line_no,
        fetched_at_ms=fetched_ms,
        payload_sha256=payload_digest(message),
        payload=message,
    )


class L2ReplayValidTests(unittest.TestCase):
    def test_valid_snapshot_update_replay(self):
        messages = [
            _snapshot(seq=100),
            _update(
                seq=101,
                bids=(("99.5", "2"),),
                cs=_checksum((("100.0", "5"), ("99.5", "2"), ("99.0", "7")),
                             (("101.0", "4"), ("102.0", "6"))),
            ),
            _update(
                seq=102,
                asks=(("101.0", "0"), ("101.5", "3")),
                cs=_checksum((("100.0", "5"), ("99.5", "2"), ("99.0", "7")),
                             (("101.5", "3"), ("102.0", "6"))),
            ),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)

        stats = result.stats.to_dict()
        self.assertEqual(stats["frames"], 3)
        self.assertEqual(stats["snapshots"], 1)
        self.assertEqual(stats["updates"], 2)
        self.assertEqual(stats["rows"], 3)
        self.assertEqual(stats["segments"], 1)
        self.assertEqual(stats["sequence_gaps"], 0)
        self.assertEqual(stats["checksum_mismatches"], 0)
        self.assertEqual(stats["duplicates"], 0)

        final = result.final_books["BTCUSD"]
        self.assertEqual(final["sequence"], 102)
        self.assertEqual(final["bid_levels"], 3)
        self.assertEqual(final["ask_levels"], 2)
        self.assertEqual(final["best_bid"], "100.0")
        self.assertEqual(final["best_ask"], "101.5")

        last = result.rows[-1]
        self.assertEqual(last["source_row_id"], "BTCUSD:102")
        self.assertEqual(last["bid_size"], 5.0)
        self.assertEqual(last["ask_price"], 101.5)
        self.assertFalse(last["live_signal_allowed"])
        vendor = json.loads(last["vendor_fields_json"])
        self.assertTrue(vendor["checksum_ok"])
        self.assertEqual(vendor["book_ask_levels"], 2)

    def test_full_depth_reconstruction_not_only_top_ten(self):
        bids = tuple((f"{100 - i}", str(i + 1)) for i in range(40))
        asks = tuple((f"{101 + i}", str(i + 1)) for i in range(40))
        messages = [_snapshot(seq=1, bids=bids, asks=asks)]
        bids_state = dict(bids)
        asks_state = dict(asks)
        for step in range(20):
            price = f"{60 - step * 0.1:.1f}"
            size = str(step + 1)
            bids_state[price] = size
            messages.append(_update(
                seq=2 + step,
                bids=((price, size),),
                cs=_checksum(bids_state.items(), asks_state.items()),
            ))
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            frames = list(iter_raw_frames(discover_raw_files(tmp)))
        replayer = L2Replay(["BTCUSD"])
        for frame in frames:
            replayer.feed(frame)

        book = replayer.books["BTCUSD"]
        self.assertEqual(len(book.bids), 60)
        self.assertEqual(len(book.asks), 40)
        self.assertEqual(replayer.stats.rows, 21)
        self.assertEqual(replayer.stats.checksum_mismatches, 0)

        vendor = json.loads(replayer.rows[-1]["vendor_fields_json"])
        self.assertEqual(len(vendor["bids_top"]), 10)
        expected_top = [
            [raw[0], raw[1]] for _, raw in sorted(book.bids.items(), reverse=True)[:10]
        ]
        self.assertEqual(vendor["bids_top"], expected_top)

    def test_deterministic_digest_across_runs(self):
        messages = [
            _snapshot(seq=10),
            _update(seq=11, bids=(("99.5", "2"),)),
            _update(seq=12, asks=(("101.0", "0"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            first = replay_root(tmp)
            second = replay_root(tmp)
        self.assertEqual(first.row_digest, second.row_digest)
        self.assertEqual(first.final_books, second.final_books)
        self.assertEqual(first.row_digest, rows_digest(first.rows))


class L2ReplayFailClosedTests(unittest.TestCase):
    def test_sequence_gap_invalidates_until_next_snapshot(self):
        messages = [
            _snapshot(seq=1),
            _update(seq=2, bids=(("99.5", "1"),)),
            _update(seq=4, bids=(("99.4", "1"),)),
            _update(seq=5, bids=(("99.3", "1"),)),
            _snapshot(seq=6, bids=(("100.0", "8"),), asks=(("101.0", "9"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        stats = result.stats.to_dict()
        self.assertEqual(stats["sequence_gaps"], 1)
        self.assertEqual(stats["updates_before_snapshot"], 1)
        self.assertEqual(stats["rows"], 3)
        self.assertEqual(stats["segments"], 2)
        self.assertEqual([r["sequence_id"] for r in result.rows], ["1", "2", "6"])
        reasons = {b["reason"] for b in stats["boundaries"]}
        self.assertIn("sequence_gap", reasons)

    def test_checksum_mismatch_fails_closed(self):
        messages = [
            _snapshot(seq=100),
            _update(seq=101, bids=(("99.5", "2"),), cs=12345),
            _snapshot(seq=102, bids=(("100.0", "3"),), asks=(("101.0", "4"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        stats = result.stats.to_dict()
        self.assertEqual(stats["checksum_mismatches"], 1)
        self.assertEqual(stats["rows"], 2)
        self.assertEqual(stats["segments"], 2)
        self.assertEqual(result.rows[-1]["source_row_id"], "BTCUSD:102")
        self.assertIn("checksum_mismatch", {b["reason"] for b in stats["boundaries"]})

    def test_update_before_snapshot_is_not_emitted(self):
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, [_update(seq=5, bids=(("99.5", "1"),))])
            result = replay_root(tmp)
        self.assertEqual(result.stats.rows, 0)
        self.assertEqual(result.stats.updates_before_snapshot, 1)

    def test_out_of_order_message_resets_book(self):
        messages = [
            _snapshot(seq=10),
            _update(seq=11, bids=(("99.5", "1"),)),
            _update(seq=9, bids=(("99.4", "1"),)),
            _update(seq=12, bids=(("99.3", "1"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        stats = result.stats.to_dict()
        self.assertEqual(stats["out_of_order"], 1)
        self.assertEqual(stats["updates_before_snapshot"], 1)
        self.assertEqual(stats["rows"], 2)

    def test_crossed_book_is_rejected(self):
        messages = [
            _snapshot(seq=1),
            _update(seq=2, bids=(("102.0", "1"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        self.assertEqual(result.stats.invalid_books, 1)
        self.assertEqual(result.stats.rows, 1)

    def test_tampered_raw_payload_fails_integrity(self):
        message = _snapshot(seq=1)
        path = None
        with tempfile.TemporaryDirectory() as tmp:
            path = _write_raw(tmp, [message])
            record = json.loads(path.read_text(encoding="utf-8"))
            record["payload"]["b"][0][1] = "999"
            path.write_text(json.dumps(record, sort_keys=True) + "\n", encoding="utf-8")
            with self.assertRaises(RawIntegrityError):
                list(iter_raw_frames([path]))
            with self.assertRaises(RawIntegrityError):
                replay_root(tmp)

    def test_missing_raw_root_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(L2ReplayError):
            replay_root(tmp)
        with self.assertRaises(L2ReplayError):
            replay_root("D:/definitely-not-a-real-raw-root")


class L2ReplayIdentityTests(unittest.TestCase):
    def test_duplicate_sequences_are_dropped_once(self):
        messages = [
            _snapshot(seq=100),
            _snapshot(seq=100),
            _update(seq=101, bids=(("99.5", "1"),)),
            _update(seq=101, bids=(("99.5", "1"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        self.assertEqual(result.stats.rows, 2)
        self.assertEqual(result.stats.duplicates, 2)
        self.assertEqual(result.stats.sequence_gaps, 0)
        self.assertEqual(result.stats.invalid_books, 0)
        self.assertEqual(result.stats.segments, 1)

    def test_same_sequence_across_files_is_deduplicated(self):
        messages = [
            _snapshot(seq=100),
            _update(seq=101, bids=(("99.5", "1"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages, name="run=a.jsonl")
            _write_raw(tmp, messages, name="run=b.jsonl")
            result = replay_root(tmp)
        self.assertEqual(result.stats.files, 2)
        self.assertEqual(result.stats.frames, 4)
        self.assertEqual(result.stats.rows, 2)
        self.assertEqual(result.stats.duplicates, 2)

    def test_symbol_gap_does_not_invalidate_other_symbol(self):
        messages = [
            _snapshot(symbol="BTCUSD", seq=1),
            _snapshot(symbol="ETHUSD", seq=100),
            _update(symbol="BTCUSD", seq=3, bids=(("99.5", "1"),)),
            _update(symbol="ETHUSD", seq=101, bids=(("100.5", "2"),)),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        stats = result.stats.to_dict()
        self.assertEqual(stats["sequence_gaps"], 1)
        self.assertEqual(stats["per_symbol"]["BTCUSD"]["sequence_gaps"], 1)
        self.assertEqual(stats["per_symbol"]["ETHUSD"]["sequence_gaps"], 0)
        self.assertEqual(stats["per_symbol"]["ETHUSD"]["rows"], 2)


class L2ReplayPointInTimeTests(unittest.TestCase):
    def test_rows_use_prefix_state_and_venue_timestamps(self):
        messages = [
            _snapshot(seq=100, ts=TS_US),
            _update(seq=101, bids=(("100.0", "9"),), ts=TS_US + 1_000),
            _update(seq=102, bids=(("100.0", "1"),), ts=TS_US + 1_000),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)

        sizes = [row["bid_size"] for row in result.rows]
        self.assertEqual(sizes, [5.0, 9.0, 1.0])
        self.assertEqual(
            [row["event_timestamp_utc"] for row in result.rows],
            [TS_US // 1000, (TS_US + 1_000) // 1000, (TS_US + 1_000) // 1000],
        )
        self.assertEqual(result.rows[0]["raw_event_time"], str(TS_US))
        self.assertEqual(
            [row["receive_timestamp_utc"] for row in result.rows],
            [FETCHED_MS, FETCHED_MS + 10, FETCHED_MS + 20],
        )

    def test_replay_does_not_reorder_by_event_time(self):
        messages = [
            _snapshot(seq=1, ts=TS_US + 5_000),
            _update(seq=2, bids=(("99.5", "2"),), ts=TS_US + 5_000),
            _update(seq=3, bids=(("99.4", "3"),), ts=TS_US - 5_000),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            _write_raw(tmp, messages)
            result = replay_root(tmp)
        self.assertEqual([row["sequence_id"] for row in result.rows], ["1", "2", "3"])
        self.assertEqual(result.rows[-1]["event_timestamp_utc"], (TS_US - 5_000) // 1000)
        self.assertEqual(result.final_books["BTCUSD"]["sequence"], 3)
        self.assertEqual(result.stats.out_of_order, 0)


if __name__ == "__main__":
    unittest.main()
