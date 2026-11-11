"""Phase 4 — decision ledger: 43 required columns, determinism, one primary reason."""
import json
import unittest

import polars as pl

from replay.ledger import (
    LEDGER_COLUMNS,
    LEDGER_FRAME_COLUMNS,
    NEAR_MISS_KEYS,
    LedgerError,
    empty_ledger,
    ledger_frame,
    ledger_hash,
    make_decision_id,
    make_ledger_row,
    validate_ledger,
)
from replay.reasons import (
    REASON_PRECEDENCE,
    TRADE,
    TRADE_CONFIRMED,
    select_reasons,
)


EXPECTED_COLUMNS = (
    "decision_id",
    "timestamp_utc",
    "symbol",
    "deribit_reference_state",
    "binance_perp_reference_state",
    "delta_trigger_state",
    "confirmation_state",
    "last_price",
    "best_bid",
    "best_ask",
    "spread_bps",
    "cvd",
    "cvd_age_ms",
    "ofi",
    "ofi_age_ms",
    "oi",
    "oi_age_ms",
    "funding",
    "funding_age_ms",
    "liquidity_state",
    "regime_state",
    "option_state_id",
    "gex",
    "vanna",
    "charm",
    "gamma_flip",
    "institutional_score",
    "location_state",
    "freshness_gate",
    "feature_validity_gate",
    "risk_gate",
    "execution_gate",
    "kill_switch_state",
    "final_decision",
    "primary_reason",
    "secondary_reasons",
    "distance_to_trigger_json",
    "sim_entry",
    "sim_exit",
    "sim_fee",
    "sim_slippage",
    "sim_latency",
    "sim_fill_status",
)


class LedgerSchemaTests(unittest.TestCase):
    def test_exactly_forty_three_required_columns(self):
        self.assertEqual(len(LEDGER_COLUMNS), 43)
        self.assertEqual(tuple(LEDGER_COLUMNS), EXPECTED_COLUMNS)

    def test_replay_source_is_provenance_only(self):
        self.assertNotIn("replay_source", LEDGER_COLUMNS)
        self.assertEqual(len(LEDGER_FRAME_COLUMNS), 44)
        self.assertEqual(LEDGER_FRAME_COLUMNS[-1], "replay_source")

    def test_empty_ledger_has_full_schema(self):
        frame = empty_ledger()
        self.assertEqual(frame.height, 0)
        self.assertEqual(tuple(frame.columns), tuple(LEDGER_FRAME_COLUMNS))

    def test_missing_column_rejected(self):
        frame = ledger_frame([make_ledger_row()]).drop("cvd")
        with self.assertRaises(LedgerError):
            validate_ledger(frame)

    def test_extra_column_rejected(self):
        frame = ledger_frame([make_ledger_row()]).with_columns(pl.lit(1).alias("rogue"))
        with self.assertRaises(LedgerError):
            validate_ledger(frame)

    def test_gate_vocabulary_enforced(self):
        row = make_ledger_row(freshness_gate="MAYBE")
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_kill_switch_vocabulary_enforced(self):
        row = make_ledger_row(kill_switch_state="SLEEPING")
        with self.assertRaises(LedgerError):
            ledger_frame([row])


class LedgerDecisionRulesTests(unittest.TestCase):
    def test_no_trade_requires_primary_reason(self):
        row = make_ledger_row(primary_reason="")
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_trade_requires_confirmed_primary_reason(self):
        bad = make_ledger_row(
            final_decision=TRADE,
            primary_reason="SCORE_BELOW_ENTRY",
            sim_fill_status="FILLED",
        )
        with self.assertRaises(LedgerError):
            ledger_frame([bad])
        good = make_ledger_row(
            final_decision=TRADE,
            primary_reason=TRADE_CONFIRMED,
            execution_gate="PASS",
            sim_fill_status="FILLED",
        )
        self.assertEqual(ledger_frame([good]).height, 1)

    def test_primary_reason_not_repeated_in_secondary(self):
        row = make_ledger_row(
            primary_reason="SCORE_BELOW_ENTRY",
            secondary_reasons=["SCORE_BELOW_ENTRY"],
        )
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_duplicate_decision_id_rejected(self):
        row = make_ledger_row()
        with self.assertRaises(LedgerError):
            ledger_frame([row, dict(row)])

    def test_no_trade_is_never_simulated(self):
        row = make_ledger_row(sim_fill_status="FILLED")
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_trade_requires_simulated_fill_status(self):
        row = make_ledger_row(
            final_decision=TRADE,
            primary_reason=TRADE_CONFIRMED,
            execution_gate="PASS",
            sim_fill_status="NOT_SIMULATED",
        )
        with self.assertRaises(LedgerError):
            ledger_frame([row])


class LedgerPointInTimeTests(unittest.TestCase):
    def test_missing_value_must_have_missing_age(self):
        row = make_ledger_row(cvd=None, cvd_age_ms=10)
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_present_value_must_have_age(self):
        row = make_ledger_row(cvd=1.0, cvd_age_ms=None)
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_negative_age_rejected(self):
        row = make_ledger_row(cvd=1.0, cvd_age_ms=-1)
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_feature_pairs_are_independently_validated(self):
        for feature in ("cvd", "ofi", "oi", "funding"):
            row = make_ledger_row(**{feature: None, f"{feature}_age_ms": 5})
            with self.assertRaises(LedgerError):
                ledger_frame([row])


class NearMissTests(unittest.TestCase):
    def test_near_miss_json_carries_every_key(self):
        frame = ledger_frame([make_ledger_row()])
        payload = json.loads(frame["distance_to_trigger_json"][0])
        for key in NEAR_MISS_KEYS:
            self.assertIn(key, payload)

    def test_invalid_json_rejected(self):
        row = make_ledger_row(distance_to_trigger_json="{not json")
        with self.assertRaises(LedgerError):
            ledger_frame([row])

    def test_missing_near_miss_key_rejected(self):
        payload = {key: None for key in NEAR_MISS_KEYS}
        payload.pop("score_shortfall")
        row = make_ledger_row(distance_to_trigger_json=json.dumps(payload))
        with self.assertRaises(LedgerError):
            ledger_frame([row])


class LedgerHashTests(unittest.TestCase):
    def _frame(self):
        return ledger_frame(
            [
                make_ledger_row(),
                make_ledger_row(
                    decision_id="BTC:1700000001000:PHASE2_REPLAY",
                    institutional_score=79.5,
                    primary_reason="DATA_QUALITY_BELOW_MIN",
                ),
            ]
        )

    def test_hash_is_stable_across_rebuilds(self):
        self.assertEqual(ledger_hash(self._frame()), ledger_hash(self._frame()))

    def test_hash_ignores_row_permutation(self):
        frame = self._frame()
        self.assertEqual(ledger_hash(frame), ledger_hash(frame.reverse()))

    def test_hash_changes_with_score(self):
        frame = self._frame()
        changed = frame.with_columns(
            pl.when(pl.col("decision_id") == "BTC:1700000001000:PHASE2_REPLAY")
            .then(pl.lit(79.6))
            .otherwise(pl.col("institutional_score"))
            .alias("institutional_score")
        )
        self.assertNotEqual(ledger_hash(frame), ledger_hash(changed))

    def test_decision_id_is_deterministic(self):
        first = make_decision_id("BTCUSD", 1_700_000_000_000, "PHASE2_REPLAY")
        second = make_decision_id("BTCUSD", 1_700_000_000_000, "PHASE2_REPLAY")
        other = make_decision_id("BTCUSD", 1_700_000_000_001, "PHASE2_REPLAY")
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)


class ReasonSelectionTests(unittest.TestCase):
    def test_exactly_one_primary_reason(self):
        primary, secondary = select_reasons(
            ["SCORE_BELOW_ENTRY", "DERIBIT_OPTIONS_STALE", "SCORE_BELOW_ENTRY"]
        )
        self.assertEqual(primary, "DERIBIT_OPTIONS_STALE")
        self.assertEqual(secondary, ("SCORE_BELOW_ENTRY",))

    def test_primary_never_repeats_in_secondary(self):
        primary, secondary = select_reasons(["SPREAD_TOO_WIDE", "SPREAD_TOO_WIDE"])
        self.assertEqual(primary, "SPREAD_TOO_WIDE")
        self.assertEqual(secondary, ())

    def test_precedence_matches_declared_order(self):
        reasons = list(reversed(REASON_PRECEDENCE))
        primary, secondary = select_reasons(reasons)
        self.assertEqual(primary, REASON_PRECEDENCE[0])
        self.assertEqual(tuple(secondary), tuple(REASON_PRECEDENCE[1:]))

    def test_unknown_reason_sorts_last_but_is_kept(self):
        primary, secondary = select_reasons(["SOMETHING_NEW", "SCORE_BELOW_ENTRY"])
        self.assertEqual(primary, "SCORE_BELOW_ENTRY")
        self.assertEqual(secondary, ("SOMETHING_NEW",))

    def test_empty_failures_have_no_reason(self):
        self.assertEqual(select_reasons([]), ("", ()))


if __name__ == "__main__":
    unittest.main()
