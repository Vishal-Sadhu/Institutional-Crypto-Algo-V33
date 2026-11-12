import itertools
import json
import os
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from storage.phase2 import clock, historical, pit, sources
from storage.phase2.lake import Lake, ManifestStore, NormalizedWriter, RawWriter, build_record
from storage.phase2.pit import asof_join, assert_no_leakage, join_summary
from storage.phase2.quality import DatasetSpec, validate_rows
from storage.phase2.schema import (
    CANONICAL_FIELDS,
    FIELD_TYPES,
    coerce_row,
    timestamp_to_ms,
)

ROADMAP_FIELDS = {
    "source_venue", "source_dataset", "symbol", "instrument_id", "instrument_type",
    "event_type", "event_timestamp_utc", "receive_timestamp_utc", "local_timestamp_utc",
    "sequence_id", "trade_id", "side", "price", "size", "contract_multiplier",
    "bid_price", "ask_price", "bid_size", "ask_size", "mark_price", "index_price",
    "open_interest", "funding_rate", "expiry", "strike", "implied_volatility",
    "is_snapshot", "source_file", "source_row_id", "proxy_only", "data_quality_flags",
}
DELTA_TICKER_FIXTURE = {
    "result": [
        {
            "symbol": "BTCUSD",
            "product_id": 27,
            "close": 80245.5,
            "mark_price": "80243.904",
            "spot_price": "80279.9",
            "funding_rate": "0.00049847",
            "oi_contracts": "1044872",
            "oi_value_usd": "83829456.2",
            "contract_value": "0.001",
            "timestamp": 1792864536770631,
            "time": "2026-10-23T17:55:36.770631Z",
            "underlying_asset_symbol": "BTC",
            "contract_type": "perpetual_futures",
            "turnover_symbol": "USD",
            "settling_asset": "USD",
            "quotes": {"best_bid": "80245", "best_ask": "80245.5", "bid_size": "120", "ask_size": "80"},
        }
    ]
}


def base_row(**over):
    row = coerce_row(
        {
            "source_venue": "delta",
            "source_dataset": "ticker",
            "symbol": "BTCUSD",
            "instrument_type": "perpetual",
            "event_type": "ticker",
            "event_timestamp_utc": 1_000_000,
            "receive_timestamp_utc": 1_000_100,
            "local_timestamp_utc": 1_000_100,
            "price": 80_000.0,
            "bid_price": 79_999.5,
            "ask_price": 80_000.5,
            "event_time_precision": "us",
        }
    )
    row.update(over)
    return row


class SchemaContractTests(unittest.TestCase):
    def test_roadmap_fields_present(self):
        self.assertTrue(ROADMAP_FIELDS.issubset(set(CANONICAL_FIELDS)))
        self.assertIn("data_quality_flags", FIELD_TYPES)

    def test_missing_is_null_not_zero(self):
        row = coerce_row({})
        self.assertIsNone(row["price"])
        self.assertIsNone(row["open_interest"])
        self.assertIsNone(row["funding_rate"])
        self.assertEqual(row["data_quality_flags"], [])
        self.assertFalse(row["proxy_only"])
        self.assertTrue(row["live_signal_allowed"])

    def test_timestamp_units(self):
        self.assertEqual(timestamp_to_ms(1792864536770631, "us"), 1792864536770)
        self.assertEqual(timestamp_to_ms(1792864537, "s"), 1792864537000)
        self.assertEqual(timestamp_to_ms("2026-10-23T17:55:36.770Z", "iso"), 1792778136770)

    def test_delta_microsecond_clock_wins_over_skewed_iso_field(self):
        # Observed 2026-10-24: Delta `time` was 24h behind its own `timestamp` us
        # field, while `timestamp` matched the venue HTTP Date header.
        rows = sources.normalize_delta_ticker(
            DELTA_TICKER_FIXTURE, symbol="BTCUSD", underlying="BTC", receive_ts=1_792_864_600_000
        )
        self.assertEqual(rows[0]["event_timestamp_utc"], 1_792_864_536_770)
        self.assertIn("1792864536770631", rows[0]["source_row_id"])

    def test_unknown_fields_are_preserved_as_vendor_json(self):
        row = coerce_row({"vendor_rate": "1.5"})
        self.assertEqual(json.loads(row["vendor_fields_json"]), {"vendor_rate": "1.5"})


class RawAndNormalizedStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.lake = Lake(
            {
                "data_lake_root": str(root / "lake"),
                "project_manifest_dir": str(root / "manifests"),
                "project_report_dir": str(root / "reports"),
                "schema_version": "2.0.0",
            }
        )
        self.lake.init()

    def tearDown(self):
        self.tmp.cleanup()

    def test_raw_is_append_only_and_hashed(self):
        writer = RawWriter(self.lake, "delta", "ticker", run_id="run-a")
        first = writer.append_json(DELTA_TICKER_FIXTURE, endpoint="GET /v2/tickers", fetched_at_ms=1_000)
        raw = writer.finalize()
        path = Path(raw["jsonl_path"])
        self.assertTrue(path.exists())
        self.assertEqual(raw["records"], 1)
        self.assertEqual(raw["jsonl_sha256"], __import__("hashlib").sha256(path.read_bytes()).hexdigest())
        with self.assertRaises(FileExistsError):
            RawWriter(self.lake, "delta", "ticker", run_id="run-a").append_json(
                DELTA_TICKER_FIXTURE, endpoint="GET /v2/tickers", fetched_at_ms=1_000
            )
        self.assertEqual(first["line"], 1)

    def test_normalized_write_is_idempotent(self):
        rows = sources.normalize_delta_ticker(
            DELTA_TICKER_FIXTURE, symbol="BTCUSD", underlying="BTC", receive_ts=1_000_000
        )
        writer = NormalizedWriter(self.lake)
        a = writer.write(rows, venue="delta", dataset="ticker")
        b = writer.write(rows, venue="delta", dataset="ticker")
        self.assertEqual(a["path"], b["path"])
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertEqual(a["rows"], 1)
        self.assertGreater(a["bytes"], 0)

    def test_manifest_versions_increment(self):
        rows = sources.normalize_delta_ticker(
            DELTA_TICKER_FIXTURE, symbol="BTCUSD", underlying="BTC", receive_ts=1_000_000
        )
        norm = NormalizedWriter(self.lake).write(rows, venue="delta", dataset="ticker")
        store = ManifestStore(self.lake)
        rec = build_record(
            dataset_id="delta_ticker",
            source="delta",
            endpoint="GET /v2/tickers",
            requested_range={"days": 1},
            instruments=["BTCUSD"],
            raw={"jsonl_sha256": "a" * 64},
            normalized=norm,
            proxy_only=False,
            live_signal_allowed=True,
        )
        one = store.record(rec)
        two = store.record(rec)
        self.assertEqual(one["dataset_version"], 1)
        self.assertEqual(two["dataset_version"], 2)
        cumulative = json.loads((self.lake.manifest_dir / "phase2_manifest.json").read_text())
        self.assertEqual(cumulative["manifest_version"], 2)
        self.assertIn("delta_ticker", cumulative["datasets"])


class QualityGateTests(unittest.TestCase):
    def test_missing_price_is_quarantined_not_zeroed(self):
        rows = [base_row(price=None)]
        out, report = validate_rows(rows, DatasetSpec("t", require_price=True))
        self.assertIsNone(out[0]["price"])
        self.assertIn("MISSING_PRICE", out[0]["data_quality_flags"])
        self.assertEqual(out[0]["data_status"], "INVALID")
        self.assertEqual(report.quarantined_total, 1)

    def test_zero_price_is_flagged(self):
        out, _ = validate_rows([base_row(price=0.0)], DatasetSpec("t", require_price=True))
        self.assertIn("ZERO_PRICE", out[0]["data_quality_flags"])

    def test_crossed_book_detected(self):
        out, report = validate_rows(
            [base_row(bid_price=100.0, ask_price=99.0)],
            DatasetSpec("t", require_bid_ask=True, check_crossed=True),
        )
        self.assertIn("CROSSED_BOOK", out[0]["data_quality_flags"])
        self.assertEqual(report.crossed_books, 1)

    def test_duplicate_trade_id_detected(self):
        rows = [base_row(trade_id="7"), base_row(trade_id="7")]
        out, report = validate_rows(rows, DatasetSpec("t", duplicate_keys=("trade_id",)))
        self.assertEqual(report.duplicates, 1)
        self.assertIn("DUPLICATE", out[1]["data_quality_flags"])

    def test_sequence_gap_detected(self):
        rows = [
            base_row(event_type="orderbook_snapshot", sequence_id="10"),
            base_row(event_type="orderbook_delta", sequence_id="11"),
            base_row(event_type="orderbook_delta", sequence_id="14"),
        ]
        out, report = validate_rows(
            rows, DatasetSpec("t", check_sequence=True), expected_fields=("bid_price",)
        )
        self.assertEqual(report.sequence_gaps, 1)
        self.assertTrue(any(f.startswith("SEQUENCE_GAP:") for f in out[2]["data_quality_flags"]))

    def test_l2_delta_requires_snapshot_first(self):
        out, _ = validate_rows(
            [base_row(event_type="orderbook_delta", sequence_id="1")],
            DatasetSpec("t", check_l2=True),
        )
        self.assertIn("NO_L2_SNAPSHOT_BEFORE_DELTA", out[0]["data_quality_flags"])

    def test_future_event_time_is_invalid(self):
        out, report = validate_rows(
            [base_row(event_timestamp_utc=1_010_000, receive_timestamp_utc=1_000_000)],
            DatasetSpec("t"),
        )
        self.assertIn("FUTURE_EVENT_TIME", out[0]["data_quality_flags"])
        self.assertEqual(report.future_events, 1)
        self.assertEqual(report.invalid, 1)

    def test_stale_event_is_flagged(self):
        out, report = validate_rows(
            [base_row(event_timestamp_utc=1_000_000, receive_timestamp_utc=1_100_000)],
            DatasetSpec("t", max_event_lag_ms=5_000),
        )
        self.assertIn("STALE_EVENT", out[0]["data_quality_flags"])
        self.assertEqual(report.stale_rows, 1)
        self.assertEqual(out[0]["data_status"], "STALE")

    def test_proxy_rules(self):
        row = base_row(source_venue="binance", proxy_only=True, live_signal_allowed=True)
        out, report = validate_rows([row], DatasetSpec("t", proxy_expected=True))
        self.assertIn("PROXY_MAPPING_INCOMPLETE", out[0]["data_quality_flags"])
        self.assertIn("PROXY_LIVE_SIGNAL", out[0]["data_quality_flags"])
        self.assertEqual(report.proxy_violations, 1)

        untagged = base_row(source_venue="binance", proxy_only=False)
        out2, _ = validate_rows([untagged], DatasetSpec("t"))
        self.assertIn("PROXY_VENUE_NOT_TAGGED", out2[0]["data_quality_flags"])

    def test_no_silent_repair_on_negative_size(self):
        out, _ = validate_rows([base_row(size=-1.0)], DatasetSpec("t"))
        self.assertEqual(out[0]["size"], -1.0)
        self.assertIn("NEGATIVE_SIZE", out[0]["data_quality_flags"])


class NegativeSizeQuarantineTests(unittest.TestCase):
    """P2-08: negative bid/ask size and open interest are quarantined."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(
            prefix="v33_p2_08_",
            dir=os.environ.get("V33_TEST_TMP") or (
                r"D:\Crypto_Algo_Resources\tmp"
                if os.path.isdir(r"D:\Crypto_Algo_Resources\tmp")
                else None
            ),
        )
        root = Path(self.tmp.name)
        self.lake = Lake(
            {
                "data_lake_root": str(root / "lake"),
                "project_manifest_dir": str(root / "manifests"),
                "project_report_dir": str(root / "reports"),
                "schema_version": "2.0.0",
            }
        )
        self.lake.init()

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def _payload(event_ms, *, bid_size="120", ask_size="80", oi="1044872"):
        quotes = {"best_bid": "80245", "best_ask": "80245.5"}
        if bid_size is not None:
            quotes["bid_size"] = bid_size
        if ask_size is not None:
            quotes["ask_size"] = ask_size
        item = {
            "symbol": "BTCUSD",
            "product_id": 27,
            "close": 80245.5,
            "mark_price": "80243.904",
            "timestamp": event_ms * 1000,
            "contract_value": "0.001",
            "quotes": quotes,
        }
        if oi is not None:
            item["oi_contracts"] = oi
        return {"result": [item]}

    def _ingest(self, cases):
        rows = []
        for index, sizes in enumerate(cases):
            event_ms = 1_000_000 + index * 10_000
            rows.extend(
                sources.normalize_delta_ticker(
                    self._payload(event_ms, **sizes),
                    symbol="BTCUSD",
                    underlying="BTC",
                    receive_ts=event_ms + 100,
                )
            )
        return rows

    @staticmethod
    def _ticker_spec():
        return DatasetSpec(
            "delta_ticker_live",
            require_price=True,
            require_bid_ask=True,
            max_event_lag_ms=10_000,
            max_future_skew_ms=10_000,
            duplicate_keys=("source_venue", "symbol", "event_timestamp_utc"),
        )

    def test_negative_size_and_oi_rows_are_invalid_and_quarantined(self):
        rows = self._ingest(
            [
                {},
                {"bid_size": "-5"},
                {"ask_size": "-7"},
                {"oi": "-9"},
            ]
        )
        annotated, report = validate_rows(rows, self._ticker_spec())

        self.assertEqual(len(annotated), 4)
        self.assertEqual(annotated[0]["data_status"], "REAL")
        expected = (
            (1, "NEGATIVE_BID_SIZE", "bid_size", -5.0),
            (2, "NEGATIVE_ASK_SIZE", "ask_size", -7.0),
            (3, "NEGATIVE_OPEN_INTEREST", "open_interest", -9.0),
        )
        for index, flag, field, value in expected:
            row = annotated[index]
            self.assertIn(flag, row["data_quality_flags"])
            self.assertEqual(row["data_status"], "INVALID")
            self.assertEqual(row[field], value)

        self.assertEqual(report.invalid, 3)
        self.assertEqual(report.quarantined_total, 3)
        self.assertEqual(len(report.quarantined_sample), 3)
        reasons = {f for entry in report.quarantined_sample for f in entry["flags"]}
        for _index, flag, _field, _value in expected:
            self.assertIn(flag, reasons)

        stored = pq.read_table(
            NormalizedWriter(self.lake).write(annotated, venue="delta", dataset="ticker")["path"]
        ).to_pylist()
        self.assertEqual(len(stored), 4)
        accepted = [r for r in stored if r["data_status"] != "INVALID"]
        quarantined = [r for r in stored if r["data_status"] == "INVALID"]
        self.assertEqual([r["symbol"] for r in accepted], ["BTCUSD"])
        self.assertEqual(accepted[0]["source_row_id"], annotated[0]["source_row_id"])
        self.assertEqual(len(quarantined), 3)
        for row, (index, flag, field, value) in zip(quarantined, expected):
            self.assertEqual(row["source_row_id"], annotated[index]["source_row_id"])
            self.assertEqual(row[field], value)
            self.assertIn(flag, row["data_quality_flags"])

    def test_zero_and_missing_size_fields_are_accepted(self):
        rows = self._ingest(
            [
                {"bid_size": "0", "ask_size": "0"},
                {"bid_size": None, "ask_size": None, "oi": None},
            ]
        )
        annotated, report = validate_rows(rows, self._ticker_spec())
        zero, missing = annotated

        self.assertEqual((zero["bid_size"], zero["ask_size"]), (0.0, 0.0))
        self.assertEqual(zero["data_status"], "REAL")
        self.assertFalse(any(f.startswith("NEGATIVE_") for f in zero["data_quality_flags"]))

        self.assertIsNone(missing["bid_size"])
        self.assertIsNone(missing["ask_size"])
        self.assertIsNone(missing["open_interest"])
        self.assertEqual(missing["data_status"], "REAL")
        self.assertFalse(any(f.startswith("NEGATIVE_") for f in missing["data_quality_flags"]))

        self.assertEqual(report.invalid, 0)
        self.assertEqual(report.quarantined_total, 0)


class PointInTimeJoinTests(unittest.TestCase):
    def _tables(self):
        left = pa.Table.from_pylist(
            [
                {"symbol": "BTCUSD", "decision_timestamp_utc": 1_000},
                {"symbol": "BTCUSD", "decision_timestamp_utc": 2_000},
                {"symbol": "BTCUSD", "decision_timestamp_utc": 5_000},
            ]
        )
        right = pa.Table.from_pylist(
            [
                {"symbol": "BTCUSD", "receive_timestamp_utc": 900,
                 "event_timestamp_utc": 950, "mark_price": 1.0},
                {"symbol": "BTCUSD", "receive_timestamp_utc": 1_900,
                 "event_timestamp_utc": 1_950, "mark_price": 2.0},
                {"symbol": "BTCUSD", "receive_timestamp_utc": 4_400,
                 "event_timestamp_utc": 4_500, "mark_price": 3.0},
            ]
        )
        return left, right

    def test_latest_available_record_selected(self):
        left, right = self._tables()
        joined = asof_join(left, right, keys=("symbol",), max_age_ms=500)
        rows = joined.to_pylist()
        self.assertEqual(rows[0]["r_mark_price"], 1.0)
        self.assertEqual(rows[0]["join_status"], "JOINED")
        self.assertEqual(rows[1]["r_mark_price"], 2.0)
        self.assertEqual(rows[2]["join_status"], "STALE")
        self.assertEqual(rows[2]["right_age_ms"], 600)

    def test_missing_when_no_record_before_decision(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 800}])
        _left, right = self._tables()
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_500)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "MISSING")
        self.assertIsNone(row["r_mark_price"])
        assert_no_leakage(out)

    def test_future_event_on_received_row_is_flagged(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 1_500}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 1_400,
              "event_timestamp_utc": 1_600, "mark_price": 9.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=10_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "FUTURE_EVENT_TIME")
        with self.assertRaises(AssertionError):
            assert_no_leakage(out)
        self.assertEqual(join_summary(out)["leakage_rows"], 1)

    def test_stale_and_future_event_is_leakage_not_stale(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 10_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 1_000,
              "event_timestamp_utc": 20_000, "mark_price": 9.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "FUTURE_EVENT_TIME")
        self.assertEqual(row["right_age_ms"], 9_000)
        self.assertEqual(join_summary(out)["leakage_rows"], 1)
        with self.assertRaises(AssertionError):
            assert_no_leakage(out)

    def test_stale_only_row_stays_stale_and_is_not_leakage(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 10_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 1_000,
              "event_timestamp_utc": 9_000, "mark_price": 1.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "STALE")
        self.assertEqual(join_summary(out)["leakage_rows"], 0)
        assert_no_leakage(out)

    def test_exact_max_age_boundary_is_joined(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 10_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 9_000,
              "event_timestamp_utc": 9_500, "mark_price": 1.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "JOINED")
        self.assertEqual(row["right_age_ms"], 1_000)
        assert_no_leakage(out)

    def test_exact_event_time_boundary_is_joined(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 10_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 9_900,
              "event_timestamp_utc": 10_000, "mark_price": 1.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "JOINED")
        assert_no_leakage(out)

    def test_future_event_by_one_ms_is_leakage(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 10_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 9_900,
              "event_timestamp_utc": 10_001, "mark_price": 9.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "FUTURE_EVENT_TIME")
        with self.assertRaises(AssertionError):
            assert_no_leakage(out)

    def test_missing_receive_timestamp_is_missing(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 1_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": None,
              "event_timestamp_utc": 20_000, "mark_price": 1.0},
             {"symbol": "BTCUSD", "receive_timestamp_utc": 2_000,
              "event_timestamp_utc": 1_900, "mark_price": 2.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "MISSING")
        self.assertIsNone(row["r_mark_price"])
        self.assertIsNone(row["right_age_ms"])
        self.assertEqual(join_summary(out)["leakage_rows"], 0)
        assert_no_leakage(out)

    def test_missing_event_timestamp_is_joined_when_schema_allows_it(self):
        left = pa.Table.from_pylist([{"symbol": "BTCUSD", "decision_timestamp_utc": 1_000}])
        right = pa.Table.from_pylist(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 900,
              "event_timestamp_utc": None, "mark_price": 1.0}]
        )
        out = asof_join(left, right, keys=("symbol",), max_age_ms=1_000)
        row = out.to_pylist()[0]
        self.assertEqual(row["join_status"], "JOINED")
        self.assertEqual(join_summary(out)["leakage_rows"], 0)
        assert_no_leakage(out)


class VenueNormalizerTests(unittest.TestCase):
    def test_delta_ticker_semantics(self):
        rows = sources.normalize_delta_ticker(
            DELTA_TICKER_FIXTURE, symbol="BTCUSD", underlying="BTC", receive_ts=1_792_864_600_000
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["event_timestamp_utc"], 1_792_864_536_770)
        self.assertEqual(row["price"], 80_245.5)
        self.assertEqual(row["mark_price"], 80_243.904)
        self.assertIsNone(row["index_price"])
        self.assertEqual(row["spot_price"], 80_279.9)
        self.assertEqual(row["open_interest"], 1_044_872.0)
        self.assertEqual(row["contract_multiplier"], 0.001)
        self.assertFalse(row["proxy_only"])

    def test_delta_trade_aggressor_side(self):
        self.assertEqual(sources.delta_trade_side({"buyer_role": "maker", "seller_role": "taker"}), "sell")
        self.assertEqual(sources.delta_trade_side({"buyer_role": "taker", "seller_role": "maker"}), "buy")
        self.assertIsNone(sources.delta_trade_side({"buyer_role": "maker", "seller_role": "maker"}))

    def test_deribit_trade_ids_and_sequence(self):
        payload = {
            "trades": [
                {"timestamp": 1_792_865_163_352, "price": 80_152.5, "direction": "buy",
                 "instrument_name": "BTC-PERPETUAL", "trade_seq": 309_371_097,
                 "amount": 4_260.0, "trade_id": "455967592", "contracts": 426.0,
                 "mark_price": 80_150.99, "index_price": 80_149.07}
            ]
        }
        rows = sources.normalize_deribit_trades(payload, receive_ts=1_792_865_200_000)
        row = rows[0]
        self.assertEqual(row["trade_id"], "455967592")
        self.assertEqual(row["sequence_id"], "309371097")
        self.assertEqual(row["side"], "buy")
        self.assertEqual(row["price"], 80_152.5)
        self.assertEqual(row["instrument_type"], "perpetual")
        self.assertEqual(row["source_endpoint"], "GET /public/get_last_trades_by_instrument")

    def test_deribit_currency_option_trades_keep_identity(self):
        payload = {
            "trades": [
                {"timestamp": 1_792_865_163_352, "price": 0.0481, "direction": "sell",
                 "instrument_name": "BTC-27NOV26-80000-C", "trade_seq": 421,
                 "amount": 12.0, "trade_id": "900001", "contracts": 12.0,
                 "iv": 37.4, "index_price": 80_149.07}
            ]
        }
        rows = sources.normalize_deribit_trades(
            payload,
            receive_ts=1_792_865_200_000,
            instrument_type="option",
            source_endpoint="GET /public/get_last_trades_by_currency",
        )
        row = rows[0]
        self.assertEqual(row["instrument_type"], "option")
        self.assertEqual(row["trade_id"], "900001")
        self.assertEqual(row["sequence_id"], "421")
        self.assertEqual(row["underlying"], "BTC")
        self.assertEqual(row["implied_volatility"], 37.4)
        self.assertEqual(row["source_endpoint"], "GET /public/get_last_trades_by_currency")

    def test_deribit_option_metadata_enrichment(self):
        payload = {
            "result": {
                "timestamp": 1_792_865_163_624,
                "instrument_name": "BTC-27NOV26-80000-C",
                "last_price": 0.048,
                "mark_price": 0.0481,
                "index_price": 80_149.98,
                "underlying_price": 80_529.3,
                "best_bid_price": 0.0475,
                "best_ask_price": 0.0485,
                "mark_iv": 37.14,
                "open_interest": 1_165.7,
                "greeks": {"delta": 0.54572, "gamma": 0.00004, "vega": 96.80271, "theta": -53.53197},
            }
        }
        meta = {
            "instrument_id": 683_219,
            "contract_size": 1.0,
            "strike": 80_000.0,
            "expiration_timestamp": 1_795_766_400_000,
            "option_type": "call",
            "quote_currency": "BTC",
            "settlement_currency": "BTC",
        }
        rows = sources.normalize_deribit_option_ticker(
            payload["result"], receive_ts=1_792_865_200_000, instrument_meta=meta
        )
        row = rows[0]
        self.assertEqual(row["strike"], 80_000.0)
        self.assertEqual(row["expiry"], 1_795_766_400_000)
        self.assertEqual(row["option_type"], "call")
        self.assertEqual(row["delta"], 0.54572)
        self.assertEqual(row["greeks_source"], "deribit_ticker")

    def test_binance_and_bybit_are_permanently_proxy(self):
        klines = sources.normalize_binance_klines(
            [[1_792_800_000_000, "80000", "80100", "79900", "80050", "123.4",
              1_792_800_059_999, "9876543.2", 100, "60", "4800000", "0"]],
            symbol="BTCUSDT", target_symbol="BTCUSD", receive_ts=1_792_866_000_000,
            resolution_ms=60_000, endpoint="data.binance.vision",
        )
        self.assertTrue(klines[0]["proxy_only"])
        self.assertFalse(klines[0]["live_signal_allowed"])
        self.assertEqual(klines[0]["target_venue"], "delta")

        bybit = sources.normalize_bybit_oi(
            [{"openInterest": "64499.77", "timestamp": "1792864500000"}],
            symbol="BTCUSDT", target_symbol="BTCUSD", receive_ts=1_792_866_000_000,
            endpoint="GET /v5/market/open-interest",
        )
        self.assertTrue(bybit[0]["proxy_only"])
        self.assertIn("proxy", bybit[0]["mapping_reason"])
        self.assertEqual(bybit[0]["open_interest"], 64_499.77)

        binance_oi = sources.normalize_binance_oi(
            [{"symbol": "BTCUSDT", "sumOpenInterest": "97470.95",
              "sumOpenInterestValue": "7595160607.185", "timestamp": 1_793_517_000_000}],
            symbol="BTCUSDT", target_symbol="BTCUSD", receive_ts=1_793_517_010_000,
            endpoint="GET /futures/data/openInterestHist",
        )
        self.assertTrue(binance_oi[0]["proxy_only"])
        self.assertFalse(binance_oi[0]["live_signal_allowed"])
        self.assertEqual(binance_oi[0]["open_interest"], 97_470.95)
        self.assertEqual(binance_oi[0]["event_timestamp_utc"], 1_793_517_000_000)
        self.assertEqual(binance_oi[0]["source_dataset"], "futures_open_interest")


class HistoricalChunkingTests(unittest.TestCase):
    """P2-10: 2-day candle windows tile the request, boundaries dedupe."""

    DAY_MS = 86_400_000

    def test_two_day_chunks_tile_the_range_without_gaps(self):
        start = 1_700_000_000_000
        end = start + 14 * self.DAY_MS
        chunks = historical.plan_time_chunks(start, end, historical.ARCHIVE_CHUNK_MS)
        self.assertEqual(len(chunks), 7)
        self.assertEqual(chunks[0][0], start)
        self.assertEqual(chunks[-1][1], end)
        for current, following in itertools.pairwise(chunks):
            self.assertEqual(current[1], following[0])
        for chunk_start, chunk_end in chunks:
            self.assertEqual(chunk_end - chunk_start, 2 * self.DAY_MS)

    def test_partial_final_chunk_is_clipped_at_request_end(self):
        start = 1_700_000_000_000
        end = start + 5 * self.DAY_MS
        chunks = historical.plan_time_chunks(start, end, historical.ARCHIVE_CHUNK_MS)
        self.assertEqual([b - a for a, b in chunks], [2 * self.DAY_MS, 2 * self.DAY_MS, self.DAY_MS])
        self.assertEqual(chunks[-1][1], end)

    def test_range_shorter_than_one_chunk_is_a_single_window(self):
        start = 1_700_000_000_000
        end = start + 3_600_000
        self.assertEqual(
            historical.plan_time_chunks(start, end, historical.ARCHIVE_CHUNK_MS),
            [(start, end)],
        )

    def test_invalid_ranges_and_chunks_are_rejected(self):
        with self.assertRaises(ValueError):
            historical.plan_time_chunks(2_000, 2_000, 1_000)
        with self.assertRaises(ValueError):
            historical.plan_time_chunks(2_000, 1_000, 1_000)
        with self.assertRaises(ValueError):
            historical.plan_time_chunks(1_000, 2_000, 0)

    def test_boundary_duplicates_are_collapsed_per_symbol(self):
        rows = [
            {"symbol": "BTCUSD", "event_timestamp_utc": 60_000, "open_price": 1.0},
            {"symbol": "BTCUSD", "event_timestamp_utc": 120_000, "open_price": 2.0},
            {"symbol": "BTCUSD", "event_timestamp_utc": 120_000, "open_price": 2.0},
            {"symbol": "ETHUSD", "event_timestamp_utc": 120_000, "open_price": 3.0},
        ]
        unique, dropped = historical.dedupe_rows(rows, ("symbol", "event_timestamp_utc"))
        self.assertEqual(dropped, 1)
        self.assertEqual(
            [(r["symbol"], r["event_timestamp_utc"]) for r in unique],
            [("BTCUSD", 60_000), ("BTCUSD", 120_000), ("ETHUSD", 120_000)],
        )

    def test_expected_bar_count_is_derived_from_interval(self):
        start = 1_700_000_040_000
        self.assertEqual(historical.expected_bar_count(start, start + 14 * self.DAY_MS, 60_000), 20_160)
        self.assertEqual(historical.expected_bar_count(start, start + 4 * self.DAY_MS, 60_000), 5_760)
        self.assertEqual(historical.expected_bar_count(start, start, 60_000), 0)

    def test_missing_intervals_reports_unfilled_windows(self):
        start = 1_700_000_040_000
        stamps = [start, start + 60_000, start + 180_000]
        gaps = historical.missing_intervals(
            stamps, start_ms=start, end_ms=start + 4 * 60_000, resolution_ms=60_000
        )
        self.assertEqual(gaps, [(start + 120_000, start + 180_000)])

    def test_missing_intervals_covers_failed_chunk(self):
        start = 1_700_000_040_000
        chunk = 2 * self.DAY_MS
        first = [start + i * 60_000 for i in range(2_880)]
        last = [start + chunk + i * 60_000 for i in range(2_880)]
        gaps = historical.missing_intervals(
            first + last, start_ms=start, end_ms=start + 2 * chunk, resolution_ms=60_000
        )
        self.assertEqual(gaps, [])


class ArchiveFreshnessTests(unittest.TestCase):
    """P2-10: archived history is not judged by live receive-lag thresholds."""

    DAY_MS = 86_400_000

    def test_archived_rows_are_not_stale_but_lag_is_recorded(self):
        event = 1_000_000
        receive = event + 20 * self.DAY_MS
        out, report = validate_rows(
            [base_row(event_timestamp_utc=event, receive_timestamp_utc=receive,
                      local_timestamp_utc=receive)],
            DatasetSpec("binance_klines_14d", require_price=True, freshness_mode="archive"),
        )
        self.assertNotIn("STALE_EVENT", out[0]["data_quality_flags"])
        self.assertEqual(out[0]["data_status"], "REAL")
        self.assertEqual(report.stale_rows, 0)
        self.assertEqual(report.freshness_mode, "archive")
        self.assertEqual(report.lag_ms["max"], 20 * self.DAY_MS)

    def test_live_rows_are_still_stale_on_the_same_lag(self):
        event = 1_000_000
        receive = event + 20 * self.DAY_MS
        out, report = validate_rows(
            [base_row(event_timestamp_utc=event, receive_timestamp_utc=receive,
                      local_timestamp_utc=receive)],
            DatasetSpec("delta_ticker_live", max_event_lag_ms=5_000),
        )
        self.assertIn("STALE_EVENT", out[0]["data_quality_flags"])
        self.assertEqual(out[0]["data_status"], "STALE")
        self.assertEqual(report.stale_rows, 1)
        self.assertEqual(report.freshness_mode, "live")

    def test_archive_mode_keeps_future_event_quarantine(self):
        out, report = validate_rows(
            [base_row(event_timestamp_utc=2_000_000, receive_timestamp_utc=1_000_000,
                      local_timestamp_utc=1_000_000)],
            DatasetSpec("delta_candles_14d", require_price=True, freshness_mode="archive"),
        )
        self.assertIn("FUTURE_EVENT_TIME", out[0]["data_quality_flags"])
        self.assertEqual(out[0]["data_status"], "INVALID")
        self.assertEqual(report.future_events, 1)

    def test_unknown_freshness_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            DatasetSpec("t", freshness_mode="eventual")


FUNDING_GRID_MS = 8 * 3_600_000
GRID_MIDNIGHT_MS = 1_700_006_400_000  # 2023-11-15T00:00:00Z, an 8 h UTC boundary

BINANCE_FORCE_ORDER_REST = [
    {
        "orderId": 60_708_181,
        "symbol": "BTCUSDT",
        "status": "FILLED",
        "clientOrderId": "autoclose-1700000000000",
        "price": "0.00000",
        "avgPrice": "24000.00",
        "origQty": "0.010",
        "executedQty": "0.010",
        "cumQuote": "240.00",
        "timeInForce": "IOC",
        "type": "LIMIT",
        "reduceOnly": False,
        "closePosition": True,
        "side": "SELL",
        "positionSide": "LONG",
        "stopPrice": "0.00000",
        "workingType": "CONTRACT_PRICE",
        "priceProtect": True,
        "origType": "LIMIT",
        "time": 1_700_000_000_000,
        "updateTime": 1_700_000_000_100,
    }
]

BYBIT_ALL_LIQUIDATION = {
    "topic": "allLiquidation.BTCUSDT",
    "type": "snapshot",
    "ts": 1_792_865_163_456,
    "data": [
        {
            "T": 1_792_865_163_380,
            "s": "BTCUSDT",
            "S": "Buy",
            "v": "0.1612",
            "p": "80115.30",
        }
    ],
}

DERIBIT_OPTION_INSTRUMENT = {
    "instrument_name": "BTC-27NOV26-80000-C",
    "instrument_id": 683_219,
    "contract_size": 1.0,
    "strike": 80_000,
    "expiration_timestamp": 1_795_766_400_000,
    "option_type": "call",
    "quote_currency": "BTC",
    "settlement_currency": "BTC",
    "base_currency": "BTC",
    "instrument_type": "option",
    "state": "open",
}


def _push_estimate(offset=600, mad=20, label="delta_l2"):
    return clock.OffsetEstimate(
        label=label,
        offset_ms=offset,
        mad_ms=mad,
        samples=1_000,
        method="test",
        reference="capture receive clock",
    )


class FundingSettlementGridTests(unittest.TestCase):
    """J7: funding rows carry a deterministic 8 h UTC settlement timestamp."""

    def test_grid_snaps_to_nearest_utc_boundary(self):
        self.assertEqual(sources.funding_settlement_ms(GRID_MIDNIGHT_MS), GRID_MIDNIGHT_MS)
        self.assertEqual(sources.funding_settlement_ms(GRID_MIDNIGHT_MS + 250), GRID_MIDNIGHT_MS)
        # 1_700_000_000_000 is 6.4 s before the next boundary and 22.4 s after the last.
        self.assertEqual(sources.funding_settlement_ms(1_700_000_000_000), GRID_MIDNIGHT_MS)
        self.assertIsNone(sources.funding_settlement_ms(None))

    def test_grid_is_anchored_on_utc_midnight(self):
        self.assertEqual(GRID_MIDNIGHT_MS % FUNDING_GRID_MS, 0)
        self.assertEqual(sources.funding_settlement_ms(GRID_MIDNIGHT_MS - FUNDING_GRID_MS), GRID_MIDNIGHT_MS - FUNDING_GRID_MS)

    def test_binance_funding_row_carries_settlement_time(self):
        rows = sources.normalize_binance_funding(
            [[GRID_MIDNIGHT_MS, 8, "0.00010000"]],
            symbol="BTCUSDT",
            target_symbol="BTCUSD",
            receive_ts=GRID_MIDNIGHT_MS + 600_000,
            endpoint="GET /fapi/v1/fundingRate",
        )
        row = rows[0]
        self.assertEqual(row["settlement_timestamp_utc"], GRID_MIDNIGHT_MS)
        self.assertNotIn("SETTLEMENT_TIME_GRID_SNAPPED", row["data_quality_flags"])
        self.assertTrue(row["proxy_only"])
        self.assertFalse(row["live_signal_allowed"])

    def test_bybit_offgrid_funding_is_snapped_and_flagged(self):
        rows = sources.normalize_bybit_funding(
            [{"fundingRate": "0.00010000", "fundingRateTimestamp": str(GRID_MIDNIGHT_MS + 123)}],
            symbol="BTCUSDT",
            target_symbol="BTCUSD",
            receive_ts=GRID_MIDNIGHT_MS + 600_000,
            endpoint="GET /v5/market/funding/history",
        )
        row = rows[0]
        self.assertEqual(row["settlement_timestamp_utc"], GRID_MIDNIGHT_MS)
        self.assertIn("SETTLEMENT_TIME_GRID_SNAPPED", row["data_quality_flags"])
        vendor = json.loads(row["vendor_fields_json"])
        self.assertEqual(vendor["vendor_settlement_timestamp_utc"], GRID_MIDNIGHT_MS + 123)

    def test_deribit_hourly_observation_is_not_a_settlement(self):
        # Deribit publishes an hourly funding series; a 01:00 row is an
        # observation, not a settlement, and must not be snapped to 00:00/08:00.
        hourly = GRID_MIDNIGHT_MS + 3_600_000
        rows = sources.normalize_deribit_funding(
            [{"timestamp": hourly, "interest_8h": 0.0001}],
            symbol="BTC-PERPETUAL",
            receive_ts=hourly + 120_000,
        )
        row = rows[0]
        self.assertEqual(row["event_timestamp_utc"], hourly)
        self.assertIsNone(row["settlement_timestamp_utc"])
        self.assertIn("SETTLEMENT_OFF_GRID", row["data_quality_flags"])

    def test_deribit_grid_row_keeps_its_settlement(self):
        rows = sources.normalize_deribit_funding(
            [{"timestamp": GRID_MIDNIGHT_MS, "interest_8h": 0.0001}],
            symbol="BTC-PERPETUAL",
            receive_ts=GRID_MIDNIGHT_MS + 120_000,
        )
        row = rows[0]
        self.assertEqual(row["settlement_timestamp_utc"], GRID_MIDNIGHT_MS)
        self.assertNotIn("SETTLEMENT_OFF_GRID", row["data_quality_flags"])


class LiquidationNormalizerTests(unittest.TestCase):
    """J9: one canonical liquidation shape for both vendor order formats."""

    def test_binance_rest_force_order_is_canonical_proxy(self):
        rows = sources.normalize_binance_liquidations(
            BINANCE_FORCE_ORDER_REST,
            target_symbol="BTCUSD",
            receive_ts=1_700_000_500_000,
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["source_venue"], "binance")
        self.assertEqual(row["source_dataset"], "liquidations")
        self.assertEqual(row["event_type"], "liquidation")
        self.assertEqual(row["event_timestamp_utc"], 1_700_000_000_000)
        self.assertEqual(row["publication_timestamp_utc"], 1_700_000_000_100)
        self.assertEqual(row["price"], 24_000.0)
        self.assertEqual(row["size"], 0.01)
        self.assertEqual(row["side"], "sell")
        self.assertAlmostEqual(row["notional_usd"], 240.0)
        self.assertEqual(row["source_row_id"], "BTCUSDT:60708181")
        self.assertTrue(row["proxy_only"])
        self.assertFalse(row["live_signal_allowed"])
        self.assertEqual(row["target_venue"], "delta")
        self.assertEqual(row["mapping_quality"], "proxy")

    def test_binance_ws_force_order_payload(self):
        payload = {
            "e": "forceOrder",
            "E": 1_700_000_100_000,
            "o": {
                "s": "BTCUSDT",
                "S": "BUY",
                "q": "0.02",
                "ap": "24100.5",
                "p": "24100.5",
                "T": 1_700_000_050_000,
            },
        }
        row = sources.normalize_binance_liquidations(
            payload, target_symbol="BTCUSD", receive_ts=1_700_000_200_000
        )[0]
        self.assertEqual(row["event_timestamp_utc"], 1_700_000_050_000)
        self.assertEqual(row["publication_timestamp_utc"], 1_700_000_100_000)
        self.assertEqual(row["side"], "buy")
        self.assertEqual(row["price"], 24_100.5)
        self.assertAlmostEqual(row["notional_usd"], 482.01)

    def test_bybit_all_liquidation_list_flips_vendor_side(self):
        # Bybit documents S as "side of the taker in the liquidation", where a
        # Buy value means the sell-side taker, so the canonical aggressor flips.
        rows = sources.normalize_bybit_liquidations(
            BYBIT_ALL_LIQUIDATION, target_symbol="BTCUSD", receive_ts=1_792_865_200_000
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["event_type"], "liquidation")
        self.assertEqual(row["event_timestamp_utc"], 1_792_865_163_380)
        self.assertEqual(row["price"], 80_115.30)
        self.assertEqual(row["size"], 0.1612)
        self.assertEqual(row["side"], "sell")
        self.assertAlmostEqual(row["notional_usd"], 80_115.30 * 0.1612, places=6)
        self.assertEqual(row["source_row_id"], "BTCUSDT:1792865163380:0.1612:80115.30")
        self.assertTrue(row["proxy_only"])
        self.assertFalse(row["live_signal_allowed"])


class OptionIdentityJoinTests(unittest.TestCase):
    """J4: official venue contract multiplier is joined, never guessed."""

    def _deribit_option_trades(self):
        payload = {
            "trades": [
                {"timestamp": 1_792_865_163_352, "price": 0.0481, "direction": "sell",
                 "instrument_name": "BTC-27NOV26-80000-C", "trade_seq": 421,
                 "amount": 12.0, "trade_id": "900001", "contracts": 12.0,
                 "iv": 37.4, "index_price": 80_149.07}
            ]
        }
        return sources.normalize_deribit_trades(
            payload,
            receive_ts=1_792_865_200_000,
            instrument_type="option",
            source_endpoint="GET /public/get_last_trades_by_currency",
        )

    def test_join_attaches_official_multiplier_and_identity(self):
        instruments = sources.normalize_deribit_instruments(
            [DERIBIT_OPTION_INSTRUMENT], receive_ts=1_792_865_200_000, kind="option"
        )
        trades = self._deribit_option_trades()
        self.assertIsNone(trades[0]["contract_multiplier"])
        out = pit.join_option_instruments(trades, instruments)
        row = out[0]
        self.assertEqual(row["contract_multiplier"], 1.0)
        self.assertEqual(row["strike"], 80_000.0)
        self.assertEqual(row["expiry"], 1_795_766_400_000)
        self.assertEqual(row["option_type"], "call")
        self.assertEqual(json.loads(row["vendor_fields_json"])["multiplier_source"], "deribit_instrument_spec")
        self.assertNotIn("INSTRUMENT_SPEC_MISSING", row["data_quality_flags"])
        self.assertEqual(row["trade_id"], "900001")

    def test_missing_spec_is_flagged_not_invented(self):
        out = pit.join_option_instruments(self._deribit_option_trades(), [])
        self.assertIsNone(out[0]["contract_multiplier"])
        self.assertIsNone(out[0]["strike"])
        self.assertIn("INSTRUMENT_SPEC_MISSING", out[0]["data_quality_flags"])

    def test_partial_spec_is_flagged(self):
        instruments = [
            coerce_row(
                {
                    "source_venue": "deribit",
                    "source_dataset": "instruments_option",
                    "symbol": "BTC-27NOV26-80000-C",
                    "instrument_type": "option",
                    "event_type": "option_instrument",
                    "receive_timestamp_utc": 1_792_865_200_000,
                    "contract_multiplier": 1.0,
                }
            )
        ]
        out = pit.join_option_instruments(self._deribit_option_trades(), instruments)
        self.assertEqual(out[0]["contract_multiplier"], 1.0)
        self.assertIn("OPTION_IDENTITY_INCOMPLETE", out[0]["data_quality_flags"])


class OpenInterestPublicationTests(unittest.TestCase):
    """J8: bucket-derived publication time is explicit and proxy-tagged."""

    def test_binance_interval_publication_is_flagged_proxy_only(self):
        rows = sources.normalize_binance_oi(
            [{"symbol": "BTCUSDT", "sumOpenInterest": "97470.95",
              "sumOpenInterestValue": "7595160607.185", "timestamp": 1_793_517_000_000}],
            symbol="BTCUSDT",
            target_symbol="BTCUSD",
            receive_ts=1_793_517_400_000,
            endpoint="GET /futures/data/openInterestHist",
            interval_ms=300_000,
        )
        row = rows[0]
        self.assertEqual(row["event_timestamp_utc"], 1_793_517_000_000)
        self.assertEqual(row["publication_timestamp_utc"], 1_793_517_300_000)
        self.assertIn("PROXY_ONLY", row["data_quality_flags"])
        self.assertEqual(json.loads(row["vendor_fields_json"])["publication_time_basis"], "interval_end")

    def test_bybit_interval_publication_is_flagged_proxy_only(self):
        rows = sources.normalize_bybit_oi(
            [{"openInterest": "64499.77", "timestamp": "1793517000000"}],
            symbol="BTCUSDT",
            target_symbol="BTCUSD",
            receive_ts=1_793_517_400_000,
            endpoint="GET /v5/market/open-interest",
            interval_ms=300_000,
        )
        row = rows[0]
        self.assertEqual(row["publication_timestamp_utc"], 1_793_517_300_000)
        self.assertIn("PROXY_ONLY", row["data_quality_flags"])

    def test_publication_defaults_to_venue_timestamp(self):
        rows = sources.normalize_binance_oi(
            [{"symbol": "BTCUSDT", "sumOpenInterest": "1.0", "timestamp": 1_793_517_000_000}],
            symbol="BTCUSDT",
            target_symbol="BTCUSD",
            receive_ts=1_793_517_400_000,
            endpoint="GET /futures/data/openInterestHist",
        )
        self.assertEqual(rows[0]["publication_timestamp_utc"], 1_793_517_000_000)
        self.assertNotIn("PROXY_ONLY", rows[0]["data_quality_flags"])


class AlignmentPersistenceTests(unittest.TestCase):
    """P2-17: aligned and guard timestamps are canonical, persisted columns."""

    def test_aligned_columns_are_canonical_int64_fields(self):
        for name in (
            "settlement_timestamp_utc",
            "event_timestamp_aligned_utc",
            "receive_timestamp_aligned_utc",
            "event_guard_timestamp_utc",
        ):
            self.assertIn(name, FIELD_TYPES)
            self.assertEqual(FIELD_TYPES[name], "int64")

    def test_align_rows_persists_offset_without_touching_raw(self):
        row = base_row(event_timestamp_utc=1_000_600, receive_timestamp_utc=1_001_000)
        out = pit.align_rows([row], event=_push_estimate(offset=600, mad=20))
        aligned = out[0]
        self.assertEqual(aligned["event_timestamp_utc"], 1_000_600)
        self.assertEqual(aligned["receive_timestamp_utc"], 1_001_000)
        self.assertEqual(aligned["event_timestamp_aligned_utc"], 1_000_000)
        self.assertEqual(aligned["receive_timestamp_aligned_utc"], 1_001_000)
        self.assertEqual(aligned["event_guard_timestamp_utc"], 1_000_060)
        self.assertIn("delta_l2", aligned["time_alignment_method"])
        self.assertIn("600", aligned["time_alignment_method"])

    def test_alignment_columns_survive_normalized_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lake = Lake(
                {
                    "data_lake_root": str(root / "lake"),
                    "project_manifest_dir": str(root / "manifests"),
                    "project_report_dir": str(root / "reports"),
                    "schema_version": "2.0.0",
                }
            )
            lake.init()
            rows = pit.align_rows(
                [base_row(event_timestamp_utc=1_000_600, receive_timestamp_utc=1_001_000)],
                event=_push_estimate(),
            )
            path = NormalizedWriter(lake).write(rows, venue="delta", dataset="ticker")["path"]
            stored = pq.read_table(path).to_pylist()[0]
            self.assertEqual(stored["event_timestamp_aligned_utc"], 1_000_000)
            self.assertEqual(stored["receive_timestamp_aligned_utc"], 1_001_000)
            self.assertEqual(stored["event_guard_timestamp_utc"], 1_000_060)


class PitJoinWrapperTests(unittest.TestCase):
    """P2-17: the guard join is wired once and requires alignment evidence."""

    @staticmethod
    def _right(rows):
        return pit.align_rows(rows, event=_push_estimate(offset=0, mad=0))

    def test_join_requires_aligned_columns(self):
        right = [{"symbol": "BTCUSD", "receive_timestamp_utc": 1_000, "event_timestamp_utc": 900}]
        left = [{"symbol": "BTCUSD", "decision_timestamp_utc": 1_100}]
        with self.assertRaises(KeyError):
            pit.pit_join(left, right, keys=("symbol",), max_age_ms=1_000)

    def test_join_orders_by_aligned_receive_not_raw_receive(self):
        right = self._right(
            [{"symbol": "BTCUSD", "receive_timestamp_utc": 1_400, "event_timestamp_utc": 1_000, "mark_price": 1.0}]
        )
        before = pit.pit_join(
            [{"symbol": "BTCUSD", "decision_timestamp_utc": 1_300}],
            right,
            keys=("symbol",),
            max_age_ms=5_000,
        )
        self.assertEqual(join_summary(before)["status_counts"], {"MISSING": 1})
        after = pit.pit_join(
            [{"symbol": "BTCUSD", "decision_timestamp_utc": 1_500}],
            right,
            keys=("symbol",),
            max_age_ms=5_000,
        )
        row = after.to_pylist()[0]
        self.assertEqual(row["join_status"], "JOINED")
        self.assertEqual(row["right_age_ms"], 100)
        # mad=0 still keeps the 50 ms floor on the 3xMAD guard margin.
        self.assertEqual(row["r_event_guard_timestamp_utc"], 1_050)

    def test_missing_event_time_is_flagged_and_ordered_by_receive(self):
        chain = sources.normalize_delta_option_chain(
            {
                "result": [
                    {"symbol": "BTC-27NOV26-80000-C", "product_id": 403_258,
                     "close": 0.048, "mark_price": 0.0481, "spot_price": 80_529.3,
                     "strike_price": "80000", "contract_value": "0.001",
                     "open_interest": "1165.7", "contract_type": "call_options",
                     "underlying_asset_symbol": "BTC", "time": "2026-11-01T00:00:00Z",
                     "quotes": {"best_bid": "0.0475", "best_ask": "0.0485", "mark_iv": "37.14"}}
                ]
            },
            underlyings=["BTC"],
            receive_ts=1_792_865_200_000,
        )
        self.assertIsNone(chain[0]["event_timestamp_utc"])
        flagged = pit.flag_missing_event_time(chain)
        self.assertIn("VENUE_NO_EVENT_TIMESTAMP", flagged[0]["data_quality_flags"])

        right = self._right(flagged)
        out = pit.pit_join(
            [{"symbol": "BTC-27NOV26-80000-C", "decision_timestamp_utc": 1_792_865_200_001}],
            right,
            keys=("symbol",),
            max_age_ms=5_000,
        )
        self.assertEqual(out.to_pylist()[0]["join_status"], "MISSING_EVENT_TIME")
        self.assertEqual(join_summary(out)["leakage_rows"], 0)

    def test_liquidation_receipt_join_blocks_pre_receipt_decisions(self):
        liquidations = sources.normalize_bybit_liquidations(
            BYBIT_ALL_LIQUIDATION, target_symbol="BTCUSD", receive_ts=1_792_865_200_000
        )
        right = self._right(liquidations)
        before = pit.pit_join(
            [{"symbol": "BTCUSDT", "decision_timestamp_utc": 1_792_865_199_999}],
            right,
            keys=("symbol",),
            max_age_ms=5_000,
        )
        self.assertEqual(before.to_pylist()[0]["join_status"], "MISSING")
        after = pit.pit_join(
            [{"symbol": "BTCUSDT", "decision_timestamp_utc": 1_792_865_200_500}],
            right,
            keys=("symbol",),
            max_age_ms=5_000,
        )
        # Original fixture is old at receipt: arrival cannot refresh the event.
        self.assertEqual(after.to_pylist()[0]["join_status"], "STALE_EVENT")
        self.assertLessEqual(after.to_pylist()[0]["r_event_guard_timestamp_utc"],
                             after.to_pylist()[0]["decision_timestamp_utc"])

    def test_unavailable_venue_status_is_explicit(self):
        status = pit.unavailable_join_status("delta", "executions", "GET /v2/executions returned 404")
        self.assertEqual(status["status"], "UNAVAILABLE_BY_VENUE")
        self.assertEqual(status["rows"], 0)
        self.assertEqual(status["venue"], "delta")
        self.assertEqual(status["dataset"], "executions")


if __name__ == "__main__":
    unittest.main()
