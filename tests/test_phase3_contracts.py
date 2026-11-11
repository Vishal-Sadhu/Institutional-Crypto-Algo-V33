"""Phase 3 — 17-field feature contracts and post-reset warmup quarantine."""
import unittest

import polars as pl
from hypothesis import given, settings, strategies as st

from features.contracts import (
    CONTRACT_FIELDS,
    INVALID,
    VALID,
    WARMUP_INCOMPLETE,
    FeatureContractError,
    apply_warmup_quarantine,
    calculation_hash,
    classify_feature,
    contract_frame,
    make_contract_row,
    validate_contract,
)


class ContractFieldTests(unittest.TestCase):
    def test_exactly_seventeen_mandatory_fields(self):
        self.assertEqual(len(CONTRACT_FIELDS), 17)
        self.assertEqual(
            CONTRACT_FIELDS,
            (
                "feature_name",
                "definition_version",
                "source_venue",
                "instrument_id",
                "raw_fields",
                "unit",
                "sign_convention",
                "normalization",
                "event_timestamp",
                "receive_timestamp",
                "maximum_age",
                "lookback",
                "missing_value_policy",
                "duplicate_policy",
                "contract_multiplier_version",
                "calculation_hash",
                "validation_status",
            ),
        )

    def _row(self, **overrides):
        base = dict(
            feature_name="delta_obi_l1",
            definition_version="1.0.0",
            source_venue="delta",
            instrument_id="BTCUSDT",
            raw_fields=["bid_size", "ask_size"],
            unit="ratio",
            sign_convention="positive_is_bid_heavy",
            normalization="none",
            event_timestamp=1_700_000_000_000,
            receive_timestamp=1_700_000_000_050,
            maximum_age=500,
            lookback=1000,
            missing_value_policy="INVALID",
            duplicate_policy="KEEP_FIRST",
            contract_multiplier_version="1.0",
            calculation_hash="",
            validation_status=VALID,
        )
        base.update(overrides)
        if not base["calculation_hash"]:
            base["calculation_hash"] = calculation_hash(base)
        return base

    def test_valid_contract_passes(self):
        frame = contract_frame([self._row()])
        self.assertEqual(frame.height, 1)
        self.assertEqual(frame.columns, list(CONTRACT_FIELDS))
        self.assertEqual(frame["validation_status"][0], VALID)

    def test_missing_field_rejected(self):
        row = self._row()
        row.pop("unit")
        with self.assertRaises(FeatureContractError):
            contract_frame([row])

    def test_extra_field_rejected(self):
        row = self._row()
        row["extra"] = 1
        with self.assertRaises(FeatureContractError):
            contract_frame([row])

    def test_null_raw_fields_rejected(self):
        row = self._row(raw_fields=None)
        with self.assertRaises(FeatureContractError):
            contract_frame([row])

    def test_empty_feature_name_rejected(self):
        row = self._row(feature_name="")
        row["calculation_hash"] = calculation_hash(row)
        with self.assertRaises(FeatureContractError):
            contract_frame([row])

    def test_unknown_validation_status_rejected(self):
        row = self._row(validation_status="VALIDATED_MAYBE")
        with self.assertRaises(FeatureContractError):
            contract_frame([row])

    def test_hash_is_stable_and_definition_sensitive(self):
        row = self._row()
        self.assertEqual(row["calculation_hash"], calculation_hash(row))
        other = self._row(definition_version="1.0.1")
        other["calculation_hash"] = calculation_hash(other)
        self.assertNotEqual(row["calculation_hash"], other["calculation_hash"])

    def test_hash_mismatch_rejected(self):
        row = self._row()
        row["calculation_hash"] = "0" * 16
        with self.assertRaises(FeatureContractError):
            validate_contract(contract_frame([row], validate=False))


class WarmupQuarantineTests(unittest.TestCase):
    def test_valid_after_is_reset_plus_lookback(self):
        frame = contract_frame(
            [
                make_contract_row(
                    feature_name="delta_ofi_1s",
                    definition_version="1.0.0",
                    source_venue="delta",
                    instrument_id="BTCUSDT",
                    raw_fields=["bid_price", "bid_size", "ask_price", "ask_size"],
                    unit="contracts",
                    sign_convention="positive_is_buying",
                    normalization="robust_z",
                    event_timestamp=1_200,
                    receive_timestamp=1_210,
                    maximum_age=500,
                    lookback=500,
                    last_reset_ts=1_000,
                )
            ]
        )
        out = apply_warmup_quarantine(frame, last_reset_ts=1_000)
        self.assertEqual(out["valid_after_ts"][0], 1_500)
        self.assertEqual(out["validation_status"][0], WARMUP_INCOMPLETE)

    def test_after_warmup_is_valid(self):
        frame = contract_frame(
            [
                make_contract_row(
                    feature_name="delta_ofi_1s",
                    definition_version="1.0.0",
                    source_venue="delta",
                    instrument_id="BTCUSDT",
                    raw_fields=["bid_price"],
                    unit="contracts",
                    sign_convention="positive_is_buying",
                    normalization="robust_z",
                    event_timestamp=1_600,
                    receive_timestamp=1_610,
                    maximum_age=500,
                    lookback=500,
                    last_reset_ts=1_000,
                )
            ]
        )
        out = apply_warmup_quarantine(frame, last_reset_ts=1_000)
        self.assertEqual(out["validation_status"][0], VALID)

    def test_pre_reset_is_invalid(self):
        frame = contract_frame(
            [
                make_contract_row(
                    feature_name="delta_ofi_1s",
                    definition_version="1.0.0",
                    source_venue="delta",
                    instrument_id="BTCUSDT",
                    raw_fields=["bid_price"],
                    unit="contracts",
                    sign_convention="positive_is_buying",
                    normalization="robust_z",
                    event_timestamp=900,
                    receive_timestamp=910,
                    maximum_age=500,
                    lookback=500,
                    last_reset_ts=1_000,
                )
            ]
        )
        out = apply_warmup_quarantine(frame, last_reset_ts=1_000)
        self.assertEqual(out["validation_status"][0], INVALID)


class ClassifyFeatureTests(unittest.TestCase):
    def _kwargs(self, **overrides):
        base = dict(
            event_timestamp=1_000,
            receive_timestamp=1_010,
            decision_timestamp=1_020,
            maximum_age=500,
            last_reset_ts=0,
            lookback=100,
        )
        base.update(overrides)
        return base

    def test_missing_value_is_invalid_never_zero(self):
        result = classify_feature(None, **self._kwargs())
        self.assertEqual(result.status, INVALID)
        self.assertIsNone(result.value)
        self.assertNotEqual(result.value, 0.0)
        self.assertIn("MISSING", result.reason)

    def test_future_event_is_invalid(self):
        result = classify_feature(1.0, **self._kwargs(event_timestamp=1_100))
        self.assertEqual(result.status, INVALID)
        self.assertIn("FUTURE", result.reason)

    def test_unknown_receive_time_is_invalid(self):
        result = classify_feature(1.0, **self._kwargs(receive_timestamp=1_100))
        self.assertEqual(result.status, INVALID)
        self.assertIn("NOT_KNOWABLE", result.reason)

    def test_stale_feature_is_invalid(self):
        result = classify_feature(1.0, **self._kwargs(decision_timestamp=2_000))
        self.assertEqual(result.status, INVALID)
        self.assertIn("STALE", result.reason)

    def test_warmup_incomplete(self):
        result = classify_feature(1.0, **self._kwargs(last_reset_ts=950, lookback=100))
        self.assertEqual(result.status, WARMUP_INCOMPLETE)

    def test_valid(self):
        result = classify_feature(1.0, **self._kwargs())
        self.assertEqual(result.status, VALID)
        self.assertEqual(result.value, 1.0)

    @settings(max_examples=40, deadline=None)
    @given(
        value=st.floats(allow_nan=True, allow_infinity=True),
        age=st.integers(min_value=0, max_value=10_000),
    )
    def test_non_finite_never_valid(self, value, age):
        result = classify_feature(
            value,
            event_timestamp=1_000,
            receive_timestamp=1_010,
            decision_timestamp=1_000 + age,
            maximum_age=5_000,
            last_reset_ts=0,
            lookback=100,
        )
        if value != value or value in (float("inf"), float("-inf")):
            self.assertEqual(result.status, INVALID)


if __name__ == "__main__":
    unittest.main()
