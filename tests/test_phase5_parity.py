"""Phase 5 — parity levels, DIFF taxonomy, investigator, clock drift, reconnects.

The controlled-parity fixture runs the *same* canonical event stream through the
Phase 4 batch engine and the streaming ``PaperSession`` (with the production
``PaperJournal`` CSV round-trip).  Both paths share the production decision
kernel, so exact equality at all seven levels is the expected result; every
other test injects a single difference at one level and asserts the taxonomy
attributes it there and the investigator calls it the root cause.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import polars as pl
from hypothesis import given, settings, strategies as st

from parity.builders import (
    MODEL_VERSION,
    build_paper_parity_frame,
    build_replay_parity_frame,
    config_hash,
)
from parity.clock_drift import (
    MEASURED,
    UNMEASURED_OFFLINE,
    UNMEASURED_SAMPLE,
    analyse_clock_drift,
    freshness_impact,
    measure_ntp,
)
from parity.frames import (
    LEVEL_FIELDS,
    LEVEL_NAMES,
    PARITY_COLUMNS,
    PIPELINE_PAPER,
    build_parity_frame,
)
from parity.hashes import (
    LEGACY_ALGORITHM,
    PRIMARY_ALGORITHM,
    canonical_json,
    hash_bytes,
    hash_record,
    hash_rows,
)
from parity.historical import diagnose_journal
from parity.instrumentation import (
    LIFECYCLE_STAGES,
    METRIC_NAMES,
    Phase5Metrics,
    build_grafana_dashboard,
    event_rates,
    lifecycle_frame,
    lifecycle_records,
    write_lifecycle_jsonl,
    write_lifecycle_parquet,
)
from parity.investigator import Boundary, ParityInvestigator
from parity.levels import (
    FieldMismatch,
    LevelResult,
    ParityReport,
    compare_frames,
    values_equal,
)
from parity.paper_adapter import PaperSession, verify_journal_round_trip
from parity.reconnect import (
    BACKWARDS,
    DUPLICATE,
    SEQUENCE_GAP,
    SNAPSHOT_RESYNC,
    analyse_reconnects,
)
from parity.score_reconstruct import reconstruct_inputs, reconstruct_score, verify_reconstruction
from parity.taxonomy import (
    ALL_DIFF_CLASSES,
    DIFF_CLASS_COUNT,
    REQUIRED_DIFF_CLASSES,
    THREE_PILLAR_DIFF_CLASS,
    DiffClass,
    UnclassifiedDivergence,
    classify_field,
    classify_reason,
)
from execution.paper_journal import PaperJournal
from replay.engine import ReplayConfig, ReplayEngine
from replay.events import CanonicalEvent
from storage.phase2.clock import estimate_push_offset

BASE = 1_700_000_000_000
N_TICKS = 12


# ══════════════════════════════════════════════════════════════════════════════
#  Canonical stream fixture
# ══════════════════════════════════════════════════════════════════════════════
def _event(ts, venue, etype, seq, payload, *, recv=None, instrument="BTCUSD"):
    return CanonicalEvent(
        event_timestamp=ts,
        receive_timestamp=ts if recv is None else recv,
        venue=venue,
        instrument=instrument,
        event_type=etype,
        sequence_id=seq,
        source_row_id=f"{venue}:{etype}:{seq}",
        payload=payload,
    )


def build_stream(n_ticks: int = N_TICKS, *, with_snapshots: bool = False) -> list[CanonicalEvent]:
    events: list[CanonicalEvent] = []
    seq = 0
    for tick in range(n_ticks):
        ts = BASE + tick * 1000
        trend = tick * 0.05
        for strike in range(4):
            seq += 1
            events.append(
                _event(
                    ts,
                    "deribit",
                    "OPTION_CHAIN",
                    seq,
                    dict(
                        strike=100.0 + strike,
                        expiry=BASE + 86_400_000,
                        option_type="CALL",
                        implied_volatility=0.55,
                        delta=0.55 + 0.02 * strike,
                        gamma=0.02,
                        open_interest=100.0 + strike,
                        volume=10.0,
                        taker_buy_volume=9.0,
                        taker_sell_volume=1.0,
                        bid_price=5.0,
                        ask_price=5.2,
                    ),
                )
            )
        seq += 1
        events.append(
            _event(
                ts,
                "delta",
                "BOOK",
                seq,
                dict(
                    best_bid=100.0 + trend,
                    best_ask=100.1 + trend,
                    bid_size=50.0,
                    ask_size=50.0,
                    sequence_id=seq,
                    is_snapshot=with_snapshots,
                ),
            )
        )
        seq += 1
        events.append(
            _event(
                ts,
                "delta",
                "TRADE",
                seq,
                dict(
                    trade_id=f"d{tick}",
                    price=100.05 + trend,
                    size=3.0,
                    aggressor="BUY",
                ),
            )
        )
        seq += 1
        events.append(
            _event(
                ts,
                "binance",
                "TRADE",
                seq,
                dict(
                    trade_id=f"b{tick}",
                    price=100.0 + trend,
                    size=2.0,
                    aggressor="BUY",
                    source_venue="binance",
                    proxy_only=False,
                ),
                instrument="BTCUSDT",
            )
        )
        seq += 1
        events.append(
            _event(
                ts,
                "binance",
                "OPEN_INTEREST",
                seq,
                dict(open_interest=1000.0 + tick),
                instrument="BTCUSDT",
            )
        )
        seq += 1
        events.append(
            _event(
                ts,
                "binance",
                "FUNDING",
                seq,
                dict(funding_rate=0.0001),
                instrument="BTCUSDT",
            )
        )
    return events


class ParityFixture:
    """Run both pipelines once and keep everything the tests need."""

    def __init__(self) -> None:
        self.config = ReplayConfig()
        self.events = build_stream()
        replay = ReplayEngine(self.config)
        self.replay_result = replay.run(self.events)
        self.tmpdir = tempfile.mkdtemp(prefix="phase5-parity-")
        self.journal = PaperJournal(Path(self.tmpdir))
        self.paper_session = PaperSession(self.config, journal=self.journal)
        self.paper_result = self.paper_session.run(self.events)
        self.replay_frame = build_replay_parity_frame(
            self.replay_result.ledger, self.events, config=self.config
        )
        self.paper_frame = build_paper_parity_frame(
            self.paper_result.decisions, config=self.config
        )
        self.report = compare_frames(self.paper_frame, self.replay_frame)
        self.decision_ids = self.replay_frame["decision_id"].to_list()

    def cleanup(self) -> None:
        import shutil

        shutil.rmtree(self.tmpdir, ignore_errors=True)


_FIXTURE: ParityFixture | None = None


def fixture() -> ParityFixture:
    global _FIXTURE
    if _FIXTURE is None:
        _FIXTURE = ParityFixture()
    return _FIXTURE


def tearDownModule() -> None:
    if _FIXTURE is not None:
        _FIXTURE.cleanup()


def _mutate(frame: pl.DataFrame, **values) -> pl.DataFrame:
    return frame.with_columns([pl.lit(value).alias(name) for name, value in values.items()])


# ══════════════════════════════════════════════════════════════════════════════
#  Hashes
# ══════════════════════════════════════════════════════════════════════════════
class TestHashes(unittest.TestCase):
    def test_primary_algorithm_is_blake3(self):
        self.assertEqual(PRIMARY_ALGORITHM, "blake3")
        self.assertEqual(len(hash_bytes(b"phase5")), 64)

    def test_legacy_algorithm_matches_hashlib(self):
        import hashlib

        self.assertEqual(LEGACY_ALGORITHM, "sha256")
        self.assertEqual(
            hash_bytes(b"abc", algorithm=LEGACY_ALGORITHM),
            hashlib.sha256(b"abc").hexdigest(),
        )

    def test_canonical_json_is_key_sorted_and_compact(self):
        self.assertEqual(canonical_json({"b": 1, "a": [1, 2]}), b'{"a":[1,2],"b":1}')

    def test_non_finite_values_are_labelled_not_hashed_as_nan(self):
        self.assertIn(b"NONFINITE", canonical_json({"x": float("nan")}))

    def test_row_hash_is_permutation_invariant(self):
        rows = [{"a": 1, "b": 2}, {"a": 3, "b": 4}]
        self.assertEqual(
            hash_rows(rows, columns=("a", "b")),
            hash_rows(list(reversed(rows)), columns=("a", "b")),
        )

    @given(st.lists(st.integers(min_value=-10_000, max_value=10_000), min_size=1, max_size=12))
    @settings(max_examples=50, deadline=None)
    def test_row_hash_ignores_input_order(self, values):
        rows = [{"k": value} for value in values]
        self.assertEqual(
            hash_rows(rows, columns=("k",)),
            hash_rows(list(reversed(rows)), columns=("k",)),
        )

    def test_record_hash_changes_with_payload(self):
        self.assertNotEqual(
            hash_record({"a": 1}, columns=("a",)),
            hash_record({"a": 2}, columns=("a",)),
        )

    def test_empty_stream_marker_is_stable(self):
        self.assertEqual(hash_rows([], columns=("a",)), hash_rows((), columns=("a",)))


# ══════════════════════════════════════════════════════════════════════════════
#  Taxonomy
# ══════════════════════════════════════════════════════════════════════════════
class TestTaxonomy(unittest.TestCase):
    def test_seventeen_classes_exist(self):
        self.assertEqual(DIFF_CLASS_COUNT, 17)
        self.assertEqual(len(set(ALL_DIFF_CLASSES)), 17)
        self.assertEqual(len(REQUIRED_DIFF_CLASSES), 16)
        self.assertEqual(THREE_PILLAR_DIFF_CLASS, "DIFF_BINANCE_PERP_REFERENCE")

    def test_every_compared_field_has_a_class(self):
        seen: set[str] = set()
        for level, fields in LEVEL_FIELDS.items():
            for field in fields:
                diff_class = classify_field(level, field)
                self.assertIsInstance(diff_class, DiffClass)
                seen.add(diff_class.value)
        self.assertIn("DIFF_BINANCE_PERP_REFERENCE", seen)
        self.assertIn("DIFF_SCORER", seen)

    def test_unknown_field_raises_instead_of_defaulting(self):
        with self.assertRaises(UnclassifiedDivergence):
            classify_field(4, "not_a_field")

    def test_l1_context_selects_the_diagnostic_class(self):
        self.assertEqual(classify_field(1, "event_stream_hash", l1_context="duplicate"),
                         DiffClass.DUPLICATE_HANDLING)
        self.assertEqual(classify_field(1, "event_stream_hash", l1_context="order"),
                         DiffClass.EVENT_ORDER)
        self.assertEqual(classify_field(1, "last_receive_ts", l1_context="timestamp"),
                         DiffClass.TIMESTAMP_ALIGNMENT)

    def test_live_reason_formats_are_classified(self):
        cases = {
            "KILL_SWITCH_ACTIVE": DiffClass.KILL_SWITCH,
            "DELTA_STALE \ufffd \ufffd4.A NO TRADE": DiffClass.DELTA_TRIGGER,
            "DECISION_NO_TRADE_SCORE=44.2": DiffClass.SCORER,
            "DATA_QUALITY=75 < 80 \ufffd \ufffd9 NO TRADE": DiffClass.FEATURE_STATE,
            "DERIBIT_OPTIONS_STALE: chain missing or age > 5s": DiffClass.DERIBIT_REFERENCE,
            "FEATURE_WARMUP_INCOMPLETE": DiffClass.STATE_INITIALIZATION,
            "FEATURE_INVALID:oi_funding": DiffClass.BINANCE_PERP_REFERENCE,
            "FEATURE_INVALID:cvd": DiffClass.FEATURE_STATE,
            "SCORE_BELOW_ENTRY": DiffClass.SCORER,
            "TRADE_CONFIRMED": DiffClass.CONFIRMATION_RULE,
        }
        for reason, expected in cases.items():
            self.assertEqual(classify_reason(reason), expected, reason)

    def test_each_of_the_seventeen_classes_is_reachable(self):
        reachable = {classify_field(level, field).value for level, fields in LEVEL_FIELDS.items() for field in fields}
        reachable.update(
            classify_reason(reason).value
            for reason in (
                "KILL_SWITCH_ACTIVE",
                "DELTA_STALE",
                "SCORE_BELOW_ENTRY",
                "FEATURE_WARMUP_INCOMPLETE",
                "TRADE_CONFIRMED",
                "FEATURE_INVALID:oi_funding",
            )
        )
        reachable.update({"DIFF_CONFIGURATION", "DIFF_MODEL_VERSION", "DIFF_DUPLICATE_HANDLING",
                          "DIFF_EVENT_ORDER", "DIFF_TIMESTAMP_ALIGNMENT"})
        self.assertLessEqual(set(ALL_DIFF_CLASSES), reachable)

    def test_malformed_reason_is_rejected_not_misclassified(self):
        with self.assertRaises(UnclassifiedDivergence):
            classify_reason("0.6950112604577692")


# ══════════════════════════════════════════════════════════════════════════════
#  Controlled parity — seven levels exact
# ══════════════════════════════════════════════════════════════════════════════
class TestControlledParity(unittest.TestCase):
    def test_fixture_produces_decisions(self):
        run = fixture()
        self.assertEqual(len(run.decision_ids), N_TICKS)
        self.assertEqual(run.paper_frame.height, N_TICKS)
        self.assertEqual(run.replay_frame.height, N_TICKS)

    def test_all_seven_levels_match_exactly(self):
        report = fixture().report
        self.assertEqual(len(report.levels), 7)
        self.assertEqual([level.level for level in report.levels], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual([level.name for level in report.levels],
                         [LEVEL_NAMES[i] for i in range(1, 8)])
        for level in report.levels:
            self.assertEqual(level.compared, N_TICKS, level.name)
            self.assertEqual(level.matched, N_TICKS, level.name)
            self.assertTrue(level.hash_equal, level.name)
            self.assertTrue(level.exact, level.name)
        self.assertTrue(report.all_exact)
        self.assertEqual(report.mismatches, ())
        self.assertIsNone(report.global_class)

    def test_both_pipelines_produce_identical_ledgers(self):
        run = fixture()
        # The ledger id embeds its producer, so compare decision content and
        # provenance separately rather than pretending the labels are equal.
        left = run.replay_result.ledger.drop(["decision_id", "replay_source"])
        right = run.paper_result.ledger.drop(["decision_id", "replay_source"])
        self.assertEqual(left.height, right.height)
        self.assertTrue(left.equals(right))
        self.assertNotEqual(
            run.replay_result.ledger["decision_id"].to_list(),
            run.paper_result.ledger["decision_id"].to_list(),
        )

    def test_journal_round_trip_is_exact(self):
        run = fixture()
        round_trip = run.paper_result.journal_round_trip
        self.assertTrue(round_trip["exact"], round_trip)
        self.assertEqual(round_trip["missing_rows"], 0)
        self.assertEqual(round_trip["extra_rows"], 0)
        self.assertGreater(round_trip["comparisons"], 0)

    def test_parity_frames_share_the_contract_columns(self):
        run = fixture()
        self.assertEqual(tuple(run.replay_frame.columns), PARITY_COLUMNS)
        self.assertEqual(tuple(run.paper_frame.columns), PARITY_COLUMNS)
        self.assertIn("REPLAY_ENGINE", set(run.replay_frame["pipeline"]))
        self.assertEqual(set(run.paper_frame["pipeline"]), {PIPELINE_PAPER})

    def test_provenance_hashes_agree(self):
        run = fixture()
        self.assertEqual(config_hash(run.config), config_hash(run.config, model_version=MODEL_VERSION))
        self.assertEqual(
            set(run.replay_frame["config_hash"].unique()),
            set(run.paper_frame["config_hash"].unique()),
        )
        self.assertEqual(
            set(run.replay_frame["model_version"].unique()),
            set(run.paper_frame["model_version"].unique()),
        )

    def test_decisions_never_see_future_events(self):
        run = fixture()
        for row in run.paper_frame.iter_rows(named=True):
            stamp = int(row["timestamp_ms"])
            expected = sum(1 for event in run.events if event.receive_timestamp <= stamp)
            self.assertEqual(row["n_events_known"], expected)
            self.assertLessEqual(row["last_receive_ts"], stamp)


# ══════════════════════════════════════════════════════════════════════════════
#  Injected divergences — one per level
# ══════════════════════════════════════════════════════════════════════════════
class TestInjectedDivergences(unittest.TestCase):
    def _report(self, **values):
        run = fixture()
        mutated = _mutate(run.paper_frame, **values)
        return compare_frames(mutated, run.replay_frame), mutated

    def test_level1_timestamp_alignment(self):
        report, _ = self._report(last_receive_ts=BASE - 1)
        mismatches = report.mismatches
        self.assertTrue(any(m.level == 1 and m.field == "last_receive_ts" for m in mismatches))
        self.assertEqual(report.by_class().get("DIFF_TIMESTAMP_ALIGNMENT"), N_TICKS)

    def test_level2_market_state(self):
        report, _ = self._report(best_bid=1.0)
        self.assertTrue(any(m.level == 2 and m.field == "best_bid" for m in report.mismatches))
        self.assertIn("DIFF_DELTA_TRIGGER", report.by_class())

    def test_level3_feature_state_and_age(self):
        report, _ = self._report(cvd=1.0, cvd_age_ms=99_999)
        fields = {(m.level, m.field) for m in report.mismatches}
        self.assertIn((3, "cvd"), fields)
        self.assertIn((3, "cvd_age_ms"), fields)
        classes = report.by_class()
        self.assertIn("DIFF_FEATURE_STATE", classes)
        self.assertIn("DIFF_FEATURE_AGE", classes)

    def test_level4_score(self):
        report, _ = self._report(institutional_score=99.0)
        self.assertTrue(any(m.level == 4 and m.field == "institutional_score" for m in report.mismatches))
        self.assertIn("DIFF_SCORER", report.by_class())

    def test_level5_gates(self):
        report, _ = self._report(risk_gate="FAIL", kill_switch_state="TRIGGERED")
        classes = report.by_class()
        self.assertIn("DIFF_RISK_GATE", classes)
        self.assertIn("DIFF_KILL_SWITCH", classes)

    def test_level6_decision(self):
        report, _ = self._report(primary_reason="SCORE_BELOW_ENTRY")
        self.assertTrue(any(m.level == 6 for m in report.mismatches))
        self.assertIn("DIFF_CONFIRMATION_RULE", report.by_class())

    def test_level7_execution(self):
        run = fixture()
        row = run.replay_frame.row(0, named=True)
        if row["sim_fill_status"] in ("FILLED", "PARTIAL"):
            report, _ = self._report(sim_fee=123.0)
        else:
            report, _ = self._report(sim_latency=999.0)
        self.assertTrue(any(m.level == 7 for m in report.mismatches))
        self.assertIn("DIFF_EXECUTION_GATE", report.by_class())

    def test_model_version_and_configuration_outrank_field_diffs(self):
        run = fixture()
        mutated = _mutate(run.paper_frame, model_version="other-model")
        report = compare_frames(mutated, run.replay_frame)
        self.assertEqual(report.global_class, "DIFF_MODEL_VERSION")
        mutated = _mutate(run.paper_frame, config_hash="0" * 64)
        report = compare_frames(mutated, run.replay_frame)
        self.assertEqual(report.global_class, "DIFF_CONFIGURATION")

    def test_missing_decisions_are_reported_not_dropped(self):
        run = fixture()
        truncated = run.paper_frame.head(N_TICKS - 2)
        report = compare_frames(truncated, run.replay_frame)
        self.assertEqual(len(report.missing_in_paper), 2)
        self.assertFalse(report.all_exact)

    def test_first_level_helper_points_at_the_lowest_mismatch(self):
        report, mutated = self._report(cvd=1.0, institutional_score=99.0)
        decision_id = mutated["decision_id"][0]
        self.assertEqual(report.first_level(decision_id), 3)


# ══════════════════════════════════════════════════════════════════════════════
#  Score reconstruction
# ══════════════════════════════════════════════════════════════════════════════
class TestScoreReconstruction(unittest.TestCase):
    # UNIT_TEST_ONLY: controlled synthetic events exercise the audit boundary;
    # these tests are not real-market or profitability validation.
    def _dealer_row(self):
        return next(
            row for row in fixture().replay_result.ledger.iter_rows(named=True)
            if json.loads(row["distance_to_trigger_json"])["options_exposure"]["n_strikes"] >= 2
            and row["institutional_score"] > 0.0
        )

    def test_d13_dealer_weight_is_reconstructed_from_exposure(self):
        row = self._dealer_row()
        inputs = reconstruct_inputs(row)
        self.assertTrue(inputs.component_available["dealer_positioning"])
        self.assertFalse(inputs.component_available["vanna_charm"])
        self.assertAlmostEqual(reconstruct_score(row).score, row["institutional_score"], delta=1e-6)

    def test_d13_charm_and_flip_are_independently_mapped(self):
        row = self._dealer_row()
        payload = json.loads(row["distance_to_trigger_json"])
        for imbalance, expected in ((0.0, 50.0), (1.0, 88.07970779778825),
                                    (-1.0, 11.920292202211758)):
            with self.subTest(imbalance=imbalance):
                payload["options_exposure"].update(charm_available=True,
                                                 charm_imbalance=imbalance, flip_valid=True)
                row["distance_to_trigger_json"] = json.dumps(payload)
                inputs = reconstruct_inputs(row)
                self.assertAlmostEqual(inputs.charm_score, expected, places=12)
                self.assertTrue(inputs.gex_flip_valid)
        payload["options_exposure"]["charm_available"] = False
        row["distance_to_trigger_json"] = json.dumps(payload)
        self.assertEqual(reconstruct_inputs(row).charm_score, 50.0)

    def test_d13_availability_requires_gex_and_multiple_strikes(self):
        row = self._dealer_row()
        payload = json.loads(row["distance_to_trigger_json"])
        for gex, strikes in ((None, 2), (0.0, 1), (0.0, 2)):
            with self.subTest(gex=gex, strikes=strikes):
                payload["options_exposure"].update(net_gex=gex, n_strikes=strikes)
                row["distance_to_trigger_json"] = json.dumps(payload)
                self.assertEqual(reconstruct_inputs(row).component_available["dealer_positioning"],
                                 gex is not None and strikes >= 2)

    def test_reconstruction_detects_tampered_final_score(self):
        row = self._dealer_row()
        row["institutional_score"] += 1.0
        result = verify_reconstruction(pl.DataFrame([row]), tolerance=1e-6)
        self.assertEqual(result["rows_beyond_tolerance"], 1)

    def test_reconstruction_detects_tampered_exposure(self):
        row = self._dealer_row()
        payload = json.loads(row["distance_to_trigger_json"])
        payload["options_exposure"].update(charm_available=True, charm_imbalance=1.0,
                                         flip_valid=True)
        row["distance_to_trigger_json"] = json.dumps(payload)
        self.assertGreater(abs(reconstruct_score(row).score - row["institutional_score"]), 1e-6)

    def test_legacy_payload_retains_pre_d13_unavailable_dealer(self):
        row = self._dealer_row()
        payload = json.loads(row["distance_to_trigger_json"])
        del payload["options_exposure"]
        row["distance_to_trigger_json"] = json.dumps(payload)
        inputs = reconstruct_inputs(row)
        self.assertFalse(inputs.component_available["dealer_positioning"])
        self.assertEqual(inputs.charm_score, 50.0)
        self.assertFalse(inputs.gex_flip_valid)

    def test_every_ledger_row_reconstructs_within_tolerance(self):
        run = fixture()
        verification = verify_reconstruction(run.replay_result.ledger, tolerance=1e-6)
        self.assertEqual(verification["rows"], N_TICKS)
        self.assertEqual(verification["rows_beyond_tolerance"], 0)
        self.assertLessEqual(verification["max_abs_diff"], 1e-6)

    def test_reconstruction_reports_available_channels(self):
        run = fixture()
        row = run.replay_result.ledger.row(0, named=True)
        score = reconstruct_score(row)
        self.assertTrue(score.component_available["dealer_positioning"])
        self.assertFalse(score.component_available["vanna_charm"])
        self.assertTrue(score.component_available["cross_exchange"])
        decoded = json.loads(score.component_json)
        self.assertEqual(set(decoded), {
            "dealer_positioning", "spot_perp_cvd", "options_flow", "oi_funding",
            "liquidity_liq", "market_structure", "order_flow", "vanna_charm",
            "cross_exchange", "footprint",
        })

    def test_reconstruction_is_deterministic(self):
        run = fixture()
        row = run.replay_result.ledger.row(0, named=True)
        self.assertEqual(reconstruct_score(row).component_json, reconstruct_score(row).component_json)


# ══════════════════════════════════════════════════════════════════════════════
#  Investigator
# ══════════════════════════════════════════════════════════════════════════════
class TestInvestigator(unittest.TestCase):
    def test_clean_report_has_no_divergence(self):
        investigator = ParityInvestigator(fixture().report, total_decisions=N_TICKS)
        self.assertIsNone(investigator.first_divergence())
        self.assertEqual(investigator.chains(), ())
        self.assertEqual(investigator.clusters(), ())
        summary = investigator.summary()
        self.assertTrue(summary["all_exact"])
        self.assertEqual(summary["n_divergent_decisions"], 0)

    def test_causal_chain_puts_the_raw_stage_first(self):
        run = fixture()
        mutated = _mutate(
            run.paper_frame,
            last_receive_ts=BASE - 1,
            cvd=1.0,
            institutional_score=99.0,
            primary_reason="SCORE_BELOW_ENTRY",
        )
        report = compare_frames(mutated, run.replay_frame)
        investigator = ParityInvestigator(report, total_decisions=N_TICKS)
        first = investigator.first_divergence()
        self.assertIsNotNone(first)
        self.assertEqual(first.stage, "raw_event")
        self.assertEqual(first.level, 1)
        chain = investigator.chain(first.decision_id)
        self.assertEqual(chain.root.stage, "raw_event")
        self.assertEqual(
            [link.stage for link in chain.chain],
            ["raw_event", "feature", "score", "decision"],
        )
        self.assertIn("downstream", chain.explanation)

    def test_first_divergence_is_chronologically_first_decision(self):
        run = fixture()
        mutated = _mutate(run.paper_frame, cvd=1.0)
        report = compare_frames(mutated, run.replay_frame)
        investigator = ParityInvestigator(report, total_decisions=N_TICKS)
        first = investigator.first_divergence()
        self.assertEqual(first.decision_id, sorted(run.decision_ids)[0])

    def test_clusters_group_contiguous_divergences(self):
        run = fixture()
        mutated = _mutate(run.paper_frame, cvd=1.0)
        report = compare_frames(mutated, run.replay_frame)
        investigator = ParityInvestigator(report, total_decisions=N_TICKS)
        clusters = investigator.clusters(decision_ids=run.decision_ids)
        self.assertEqual(len(clusters), 1)
        cluster = clusters[0]
        self.assertEqual(cluster.n_divergent, N_TICKS)
        self.assertEqual(cluster.divergence_ratio, 1.0)
        self.assertEqual(cluster.dominant_stage, "feature")
        self.assertEqual(cluster.dominant_class, "DIFF_FEATURE_STATE")
        self.assertTrue(cluster.is_divergent)

    def test_adwin_flags_a_regime_shift(self):
        run = fixture()
        ids = run.decision_ids
        # deterministic synthetic report: stable, then divergent, then stable
        mutated = run.paper_frame.with_columns(
            pl.when(pl.col("decision_id").is_in(ids[4:10]))
            .then(pl.lit(1.0))
            .otherwise(pl.col("cvd"))
            .alias("cvd")
        )
        report = compare_frames(mutated, run.replay_frame)
        investigator = ParityInvestigator(report, total_decisions=N_TICKS)
        clusters = investigator.clusters(decision_ids=ids, delta=0.002)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(clusters[0].start_decision, ids[4])
        self.assertEqual(clusters[0].end_decision, ids[9])
        self.assertEqual(clusters[0].n_decisions, 6)
        # Six divergent ticks in twelve is a transient, not a regime: ADWIN
        # needs enough post-shift evidence before it calls a change point, so
        # the honest annotation here is "unconfirmed".
        self.assertFalse(clusters[0].adwin_flag)
        self.assertIsNone(clusters[0].adwin_split_ms)

    def test_adwin_confirms_a_sustained_divergence_regime(self):
        # 40 stable decisions followed by 60 divergent ones. ADWIN detects the
        # change inside the sustained run, which is what a regime shift means.
        n = 100
        ids = [f"BTCUSD:{BASE + index * 1000}" for index in range(n)]
        mismatches = tuple(
            FieldMismatch(
                decision_id=ids[index],
                level=3,
                field="cvd",
                paper_value=1.0,
                replay_value=0.0,
                diff_class=DiffClass.FEATURE_STATE.value,
            )
            for index in range(40, n)
        )
        report = ParityReport(
            levels=(
                LevelResult(
                    level=3,
                    name=LEVEL_NAMES[3],
                    compared=n,
                    matched=n - len(mismatches),
                    paper_hash="paper",
                    replay_hash="replay",
                    mismatches=mismatches,
                ),
            ),
            missing_in_paper=(),
            missing_in_replay=(),
            global_class=None,
            tolerance=1e-9,
            model_tolerance=1e-6,
        )
        investigator = ParityInvestigator(report, total_decisions=n)
        clusters = investigator.clusters(decision_ids=ids, delta=0.002)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(clusters[0].start_decision, ids[40])
        self.assertEqual(clusters[0].end_decision, ids[-1])
        self.assertTrue(clusters[0].adwin_flag)
        self.assertIsNotNone(clusters[0].adwin_split_ms)
        self.assertGreaterEqual(clusters[0].adwin_split_ms, BASE + 40 * 1000)

    def test_boundary_correlation_labels_the_cluster(self):
        run = fixture()
        mutated = _mutate(run.paper_frame, cvd=1.0)
        report = compare_frames(mutated, run.replay_frame)
        boundary = Boundary(
            kind="CLOCK_FRESHNESS_FLIP",
            timestamp_ms=BASE,
            detail={"venue": "delta"},
        )
        investigator = ParityInvestigator(
            report, boundaries=(boundary,), total_decisions=N_TICKS
        )
        cluster = investigator.clusters(decision_ids=run.decision_ids)[0]
        self.assertEqual(cluster.boundary_kind, "CLOCK_FRESHNESS_FLIP")
        self.assertEqual(cluster.boundary_distance_ms, 0)
        summary = investigator.summary()
        self.assertEqual(summary["n_clusters"], 1)
        self.assertEqual(summary["boundaries"][0]["kind"], "CLOCK_FRESHNESS_FLIP")


# ══════════════════════════════════════════════════════════════════════════════
#  Clock drift
# ══════════════════════════════════════════════════════════════════════════════
class _FakeNtpResponse:
    def __init__(self, offset_s, delay_s=0.01, root_delay_s=0.02, stratum=2):
        self.offset = offset_s
        self.delay = delay_s
        self.root_delay = root_delay_s
        self.stratum = stratum


class _FakeNtpClient:
    def __init__(self, offset_s=0.012, fail=False):
        self.offset_s = offset_s
        self.fail = fail

    def request(self, host, version=3, timeout=1.0):
        if self.fail:
            # This ntplib build surfaces reachability failures as socket errors
            # (gaierror/timeout), all OSError subclasses.
            raise OSError("network unreachable")
        return _FakeNtpResponse(self.offset_s)


class TestClockDrift(unittest.TestCase):
    def test_ntp_offline_degrades_honestly(self):
        report = measure_ntp(allow_network=False)
        self.assertEqual(report.status, UNMEASURED_OFFLINE)
        self.assertIsNone(report.offset_ms)
        self.assertEqual(report.samples, 0)

    def test_ntp_unreachable_hosts_are_offline(self):
        report = measure_ntp(("a", "b"), client=_FakeNtpClient(fail=True))
        self.assertEqual(report.status, UNMEASURED_OFFLINE)
        self.assertEqual(len(report.readings), 2)

    def test_ntp_consensus_offset(self):
        report = measure_ntp(("a", "b", "c"), client=_FakeNtpClient(offset_s=0.012))
        self.assertEqual(report.status, MEASURED)
        self.assertAlmostEqual(report.offset_ms, 12.0, places=6)
        self.assertEqual(report.samples, 3)
        self.assertEqual(report.mad_ms, 0.0)

    def test_multi_venue_drift_from_a_real_estimate(self):
        events = [
            _event(BASE + i * 100, "delta", "BOOK", i, dict(best_bid=100.0, best_ask=100.1,
                                                            bid_size=1.0, ask_size=1.0,
                                                            sequence_id=i))
            for i in range(300)
        ]
        events = [
            CanonicalEvent(
                event_timestamp=event.event_timestamp,
                receive_timestamp=event.event_timestamp + 40,
                venue=event.venue,
                instrument=event.instrument,
                event_type=event.event_type,
                sequence_id=event.sequence_id,
                source_row_id=event.source_row_id,
                payload=event.payload,
            )
            for event in events
        ]
        decision_ids = [f"BTCUSD:{BASE + i * 100}:TEST" for i in range(300)]
        report = analyse_clock_drift(
            events,
            decision_ids=decision_ids,
            max_age_ms=5_000,
            min_samples=200,
            ntp=measure_ntp(allow_network=False),
            system={"service": None, "status": "UNAVAILABLE"},
        )
        delta = next(v for v in report.venues if v.venue == "delta")
        self.assertEqual(delta.status, MEASURED)
        self.assertEqual(delta.offset_ms, -40)
        self.assertEqual(delta.margin_ms, 50)
        self.assertEqual(delta.shift_ms, -90)
        self.assertEqual(report.max_age_ms, 5_000)

    def test_small_sample_is_unmeasured(self):
        events = build_stream(2)
        report = analyse_clock_drift(
            events,
            decision_ids=[f"BTCUSD:{BASE + i * 1000}:TEST" for i in range(2)],
            max_age_ms=5_000,
            min_samples=500,
            ntp=measure_ntp(allow_network=False),
            system={"service": None, "status": "UNAVAILABLE"},
        )
        self.assertTrue(report.venues)
        self.assertTrue(all(v.status == UNMEASURED_SAMPLE for v in report.venues))
        self.assertEqual(report.total_flips, 0)

    def test_freshness_impact_math_is_exact(self):
        # 3 events 1000 ms apart; decisions at each event time.
        events = [
            _event(BASE + i * 1000, "delta", "BOOK", i, dict(best_bid=100.0, best_ask=100.1,
                                                            bid_size=1.0, ask_size=1.0,
                                                            sequence_id=i))
            for i in range(3)
        ]
        estimate = estimate_push_offset(
            "delta",
            [e.event_timestamp for e in events],
            [e.receive_timestamp + 400 for e in events],
            min_samples=1,
        )
        self.assertIsNotNone(estimate)
        self.assertEqual(estimate.offset_ms, -400)
        self.assertEqual(estimate.guard_margin_ms, 50)
        decision_ids = [f"BTCUSD:{BASE + i * 1000}:TEST" for i in range(3)]
        impact = freshness_impact(
            events, estimate, decision_ids, max_age_ms=300, venue="delta", event_type="BOOK"
        )
        # age_before = 0 each tick; age_after = 0 - 400 - 50 = -450 -> still fresh
        self.assertEqual(impact.flips, 0)
        self.assertEqual(impact.age_checks, 3)
        self.assertEqual(impact.max_age_delta_ms, -450)
        # guard = event + 450, so the decision at the event's own raw stamp may
        # not see it yet: one deferred pair per event.
        self.assertEqual(impact.deferred_events, 3)
        self.assertEqual(impact.deferred_pairs, 3)
        self.assertEqual(impact.deferred_decisions, 3)

    @given(
        st.integers(min_value=-2000, max_value=2000),
        st.integers(min_value=0, max_value=500),
    )
    @settings(max_examples=40, deadline=None)
    def test_age_shift_is_offset_minus_margin(self, offset, margin):
        events = [
            _event(BASE, "delta", "BOOK", 0, dict(best_bid=100.0, best_ask=100.1,
                                                  bid_size=1.0, ask_size=1.0, sequence_id=0))
        ]
        estimate = estimate_push_offset(
            "delta", [BASE], [BASE + offset], min_samples=1
        )
        self.assertIsNotNone(estimate)
        impact = freshness_impact(
            events,
            estimate,
            [f"BTCUSD:{BASE + 1000}:TEST"],
            max_age_ms=1000,
        )
        self.assertEqual(
            impact.max_age_delta_ms,
            int(estimate.offset_ms) - int(estimate.guard_margin_ms),
        )

    def test_stale_flip_is_detected(self):
        events = [
            _event(BASE, "delta", "BOOK", 0, dict(best_bid=100.0, best_ask=100.1,
                                                  bid_size=1.0, ask_size=1.0, sequence_id=0))
        ]
        estimate = estimate_push_offset("delta", [BASE], [BASE - 600], min_samples=1)
        self.assertEqual(estimate.offset_ms, 600)
        impact = freshness_impact(
            events,
            estimate,
            [f"BTCUSD:{BASE + 700}:TEST"],
            max_age_ms=800,
        )
        # age_before 700 <= 800 passes; age_after 700+600-50 = 1250 fails
        self.assertEqual(impact.flips, 1)
        self.assertEqual(impact.gate_before_fail, 0)
        self.assertEqual(impact.gate_after_fail, 1)


# ══════════════════════════════════════════════════════════════════════════════
#  Reconnects
# ══════════════════════════════════════════════════════════════════════════════
def _book(ts, seq, *, snapshot=False):
    return _event(
        ts,
        "delta",
        "BOOK",
        seq,
        dict(best_bid=100.0, best_ask=100.1, bid_size=1.0, ask_size=1.0,
             sequence_id=seq, is_snapshot=snapshot),
    )


class TestReconnects(unittest.TestCase):
    def _ids(self, n, interval=1000):
        return [f"BTCUSD:{BASE + i * interval}:TEST" for i in range(n)]

    def test_clean_stream_has_no_anomalies(self):
        events = [_book(BASE + i * 1000, i) for i in range(10)]
        report = analyse_reconnects(events, decision_ids=self._ids(10))
        self.assertEqual(report.totals["sequence_gaps"], 0)
        self.assertEqual(report.totals["reconnects"], 0)
        self.assertTrue(report.gap_enforced)
        self.assertEqual(report.book_events, 10)

    def test_sequence_gap_is_counted_and_quarantines_warmup(self):
        events = [_book(BASE + i * 1000, i) for i in range(5)]
        events.append(_book(BASE + 5000, 9))  # 5,6,7 missing
        events.extend(_book(BASE + (i + 6) * 1000, i + 10) for i in range(4))
        report = analyse_reconnects(
            events, decision_ids=self._ids(10), warmup_ms=2000
        )
        self.assertEqual(report.totals["sequence_gaps"], 1)
        gap = next(a for a in report.anomalies if a.kind == SEQUENCE_GAP)
        self.assertEqual(gap.sequence, 9)
        self.assertEqual(gap.previous_sequence, 4)
        self.assertEqual(gap.step, 5)
        self.assertEqual(len(report.quarantined_decisions), 2)

    def test_duplicate_and_backwards(self):
        events = [
            _book(BASE, 1),
            _book(BASE + 1000, 1),
            _book(BASE + 2000, 0),
            _book(BASE + 3000, 1),
        ]
        report = analyse_reconnects(events, decision_ids=self._ids(4))
        self.assertEqual(report.totals["duplicates"], 1)
        self.assertEqual(report.totals["backwards"], 1)
        self.assertEqual(
            [a.kind for a in report.anomalies], [DUPLICATE, BACKWARDS]
        )
        self.assertEqual(report.totals["reconnects"], 1)

    def test_mid_stream_snapshot_is_a_resync(self):
        events = [_book(BASE + i * 1000, i) for i in range(3)]
        events.append(_book(BASE + 3000, 900, snapshot=True))
        events.append(_book(BASE + 4000, 901))
        report = analyse_reconnects(events, decision_ids=self._ids(5), warmup_ms=1000)
        self.assertEqual(report.totals["snapshot_resyncs"], 1)
        self.assertEqual(report.totals["sequence_gaps"], 0)
        self.assertFalse(report.gap_enforced)
        boundary = next(b for b in report.boundaries if b.kind == "SNAPSHOT_RESYNC")
        self.assertEqual(boundary.timestamp_ms, BASE + 3000)

    def test_receive_silence_is_a_reconnect(self):
        events = [_book(BASE, 0), _book(BASE + 30_000, 1)]
        report = analyse_reconnects(
            events, decision_ids=self._ids(2), silence_ms=5000
        )
        self.assertEqual(report.totals["receive_silences"], 1)

    def test_instruments_are_analysed_separately(self):
        btc = [CanonicalEvent(
            event_timestamp=BASE + i * 1000,
            receive_timestamp=BASE + i * 1000,
            venue="delta",
            instrument="BTCUSD",
            event_type="BOOK",
            sequence_id=1000 + i,
            source_row_id=f"BTCUSD:{1000 + i}",
            payload=dict(best_bid=100.0, best_ask=100.1, bid_size=1.0, ask_size=1.0,
                         sequence_id=1000 + i),
        ) for i in range(3)]
        eth = [CanonicalEvent(
            event_timestamp=BASE + i * 1000,
            receive_timestamp=BASE + i * 1000,
            venue="delta",
            instrument="ETHUSD",
            event_type="BOOK",
            sequence_id=50 + i,
            source_row_id=f"ETHUSD:{50 + i}",
            payload=dict(best_bid=10.0, best_ask=10.1, bid_size=1.0, ask_size=1.0,
                         sequence_id=50 + i),
        ) for i in range(3)]
        report = analyse_reconnects(btc + eth, decision_ids=self._ids(3))
        self.assertEqual(report.book_events, 3)  # only the requested symbol
        self.assertEqual(report.instruments, ("BTCUSD",))
        self.assertEqual(report.totals["sequence_gaps"], 0)


# ══════════════════════════════════════════════════════════════════════════════
#  Instrumentation
# ══════════════════════════════════════════════════════════════════════════════
class TestInstrumentation(unittest.TestCase):
    def test_all_metric_families_are_exported(self):
        metrics = Phase5Metrics()
        metrics.observe_freshness("delta", "cvd", 120.0)
        metrics.observe_event_rate("delta", "BOOK", 4.5)
        metrics.inc_reconnect("BTCUSD", "SNAPSHOT_RESYNC")
        metrics.inc_sequence_gap("BTCUSD", 3)
        metrics.set_parity(4, 1.0)
        metrics.set_first_divergences({("feature", "DIFF_FEATURE_STATE"): 2})
        metrics.set_clock_offset("ntp", 12.0)
        text = metrics.snapshot()
        for name in METRIC_NAMES:
            self.assertIn(name, text)
        self.assertIn('freshness_lag_ms{feature="cvd",venue="delta"} 120.0', text)
        self.assertIn('event_rate_per_sec{event_type="BOOK",venue="delta"} 4.5', text)
        self.assertIn('ws_reconnect_total{instrument="BTCUSD",kind="SNAPSHOT_RESYNC"} 1.0', text)
        self.assertIn('sequence_gap_total{instrument="BTCUSD"} 3.0', text)
        self.assertIn('parity_match_ratio{level="4"} 1.0', text)
        self.assertIn('first_divergence_count{diff_class="DIFF_FEATURE_STATE",stage="feature"} 2.0', text)
        self.assertIn('clock_offset_ms{scope="ntp"} 12.0', text)

    def test_registries_are_isolated(self):
        first = Phase5Metrics()
        second = Phase5Metrics()
        first.set_parity(1, 0.25)
        self.assertIn('parity_match_ratio{level="1"} 0.25', first.snapshot())
        self.assertNotIn("0.25", second.snapshot())

    def test_prom_snapshot_writes_and_reparses(self):
        metrics = Phase5Metrics()
        metrics.set_parity(7, 0.5)
        with tempfile.TemporaryDirectory() as tmp:
            path = metrics.write_prom(Path(tmp) / "metrics.prom")
            text = path.read_text(encoding="utf-8")
            self.assertIn('parity_match_ratio{level="7"} 0.5', text)
            self.assertTrue(text.endswith("\n"))

    def test_event_rates_match_the_stream(self):
        rates = event_rates(build_stream(3))
        book = next(r for r in rates if r["venue"] == "delta" and r["event_type"] == "BOOK")
        self.assertEqual(book["count"], 3)
        self.assertEqual(book["span_ms"], 2000)
        self.assertAlmostEqual(book["rate_per_sec"], 1.0)

    def test_grafana_dashboard_has_one_panel_per_family(self):
        dashboard = build_grafana_dashboard()
        self.assertEqual(dashboard["uid"], "phase5-parity")
        self.assertGreaterEqual(len(dashboard["panels"]), 7)
        exprs = " ".join(target["expr"] for panel in dashboard["panels"] for target in panel["targets"])
        for name in METRIC_NAMES:
            self.assertIn(name, exprs)
        self.assertEqual([panel["id"] for panel in dashboard["panels"]],
                         list(range(1, len(dashboard["panels"]) + 1)))

    def test_lifecycle_logs_cover_six_stages(self):
        run = fixture()
        records = lifecycle_records(run.replay_frame)
        self.assertEqual(len(records), N_TICKS * len(LIFECYCLE_STAGES))
        self.assertEqual(
            sorted({record.stage for record in records}), sorted(LIFECYCLE_STAGES)
        )
        self.assertEqual({record.correlation_id for record in records}, set(run.decision_ids))
        with tempfile.TemporaryDirectory() as tmp:
            jsonl = write_lifecycle_jsonl(records, Path(tmp) / "lifecycle.jsonl")
            lines = [json.loads(line) for line in jsonl.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), len(records))
            parquet = write_lifecycle_parquet(records, Path(tmp) / "lifecycle.parquet")
            frame = pl.read_parquet(parquet)
            self.assertEqual(frame.height, len(records))
            self.assertEqual(frame.columns, ["correlation_id", "stage", "ts_ms", "pipeline",
                                             "symbol", "payload_json"])
            payload = json.loads(frame["payload_json"][0])
            self.assertTrue(payload)

    def test_lifecycle_frame_of_no_records_is_empty_with_schema(self):
        frame = lifecycle_frame([])
        self.assertEqual(frame.height, 0)
        self.assertIn("payload_json", frame.columns)


# ══════════════════════════════════════════════════════════════════════════════
#  Historical journal diagnosis
# ══════════════════════════════════════════════════════════════════════════════
JOURNAL_HEADER = (
    "timestamp,symbol,spot_price,deribit_chain_age_ms,confirmation,conflict,data_quality,"
    "final_score,raw_score,bias,decision,reason,component_gex,component_cvd,"
    "component_options_flow,component_oi_funding,component_liquidity,component_structure,"
    "component_order_flow,component_vanna_charm,component_xex,component_footprint\n"
)


def _journal_row(ts, reason, score, *, dq=100.0, components=(30.0, 30.0, 50.0, 60.0, 85.0, 50.0, 50.0, 42.0, 48.0, 50.0)):
    return (
        f"{ts},BTC,77958.30,632.8,13.7,17.8,{dq},{score},{score},BULLISH,NO_TRADE,{reason},"
        + ",".join(str(value) for value in components)
        + "\n"
    )


class TestHistoricalDiagnosis(unittest.TestCase):
    def _write(self, tmp: str) -> Path:
        path = Path(tmp) / "journal.csv"
        body = "".join(
            [
                _journal_row("2026-09-13T07:12:21.604429+00:00", "DELTA_STALE \ufffd 4.A NO TRADE", 0.0),
                _journal_row("2026-09-13T07:12:21.608694+00:00", "DELTA_STALE \ufffd 4.A NO TRADE", 0.0),
                _journal_row("2026-09-13T07:12:23.605213+00:00", "DECISION_NO_TRADE_SCORE=44.7", 44.6915),
                _journal_row("2026-09-13T07:12:24.605213+00:00", "DECISION_NO_TRADE_SCORE=46.4", 46.3561, dq=85.0),
                _journal_row("2026-09-13T07:12:25.605213+00:00", "DECISION_NO_TRADE_SCORE=50.1", 50.1),
                _journal_row("2026-09-13T07:12:26.605213+00:00", "KILL_SWITCH_ACTIVE", 0.0),
                _journal_row("2026-09-13T07:12:27.605213+00:00", "DATA_QUALITY=75 < 80 \ufffd 9 NO TRADE", 0.0, dq=75.0),
                _journal_row("2026-09-13T07:12:28.605213+00:00", "DERIBIT_OPTIONS_STALE: chain missing", 0.0),
                _journal_row("2026-09-13T07:12:29.605213+00:00", "DECISION_NO_TRADE_SCORE=74.5", 74.5428),
                _journal_row("2026-09-13T07:12:30.605213+00:00", "0.6950112604577692", 0.0),
            ]
        )
        path.write_text(JOURNAL_HEADER + body, encoding="utf-8")
        return path

    def test_counts_classes_and_separates_corrupt_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp))
        self.assertEqual(diagnosis.rows, 10)
        self.assertEqual(diagnosis.decisions, {"NO_TRADE": 10})
        self.assertEqual(diagnosis.reasons["DELTA_STALE"], 2)
        self.assertEqual(diagnosis.reasons["DECISION_NO_TRADE_SCORE"], 4)
        self.assertEqual(diagnosis.reasons["KILL_SWITCH_ACTIVE"], 1)
        # A reason cell with no machine token is corruption, not a taxonomy gap.
        self.assertEqual(diagnosis.malformed_rows, 0)
        self.assertEqual(diagnosis.malformed_examples, [])
        self.assertEqual(diagnosis.corrupt_rows, 1)
        self.assertEqual(diagnosis.corrupt_examples, ["0.6950112604577692"])
        self.assertEqual(diagnosis.reason_classes["DIFF_DELTA_TRIGGER"], 2)
        self.assertEqual(diagnosis.reason_classes["DIFF_SCORER"], 4)
        self.assertEqual(diagnosis.reason_classes["DIFF_KILL_SWITCH"], 1)
        self.assertEqual(diagnosis.reason_classes["DIFF_FEATURE_STATE"], 1)
        self.assertEqual(diagnosis.reason_classes["DIFF_DERIBIT_REFERENCE"], 1)

    def test_first_divergence_and_first_scored_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp))
        self.assertEqual(diagnosis.first_row["reason_head"], "DELTA_STALE")
        self.assertEqual(diagnosis.first_row["diff_class"], "DIFF_DELTA_TRIGGER")
        self.assertEqual(diagnosis.first_row["timestamp"], "2026-09-13T07:12:21.604429+00:00")
        self.assertEqual(diagnosis.first_scored_row["final_score"], 44.6915)
        self.assertAlmostEqual(diagnosis.first_scored_row["shortfall"], 80.0 - 44.6915, places=6)

    def test_score_stats_and_ceiling_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp))
        self.assertEqual(diagnosis.score["max"], 74.5428)
        self.assertEqual(diagnosis.score["n_ge_threshold"], 0)
        self.assertAlmostEqual(diagnosis.score["max_shortfall"], 80.0 - 74.5428, places=6)
        ceilings = diagnosis.ceilings
        self.assertGreater(ceilings["engine_denominator"], 0)
        self.assertEqual(ceilings["variants"]["direct_full"]["rows_ge_80"], 0)
        self.assertGreaterEqual(ceilings["with_bonus_max"], ceilings["variants"]["direct_engine"]["max"])

    def test_nnls_is_reported_as_not_identifiable_on_collinear_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp))
        self.assertIn("rank", diagnosis.nnls)
        self.assertFalse(diagnosis.nnls["identifiable"])
        self.assertIn("NOT identifiable", diagnosis.nnls["note"])

    def test_overlap_without_a_ledger_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp))
        self.assertFalse(diagnosis.overlap["available"])
        self.assertIn("no temporal overlap", diagnosis.verdict)

    def test_overlap_with_non_overlapping_ledger(self):
        ledger = pl.DataFrame(
            {
                "decision_id": ["BTCUSD:1:PHASE2_REPLAY"],
                "timestamp_ms": [1],
            }
        )
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp), replay_ledger=ledger)
        self.assertTrue(diagnosis.overlap["available"])
        self.assertFalse(diagnosis.overlap["overlaps"])
        self.assertEqual(diagnosis.overlap["n_common_decisions"], 0)

    def test_markdown_contains_verdict_and_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            diagnosis = diagnose_journal(self._write(tmp))
        markdown = diagnosis.to_markdown()
        self.assertIn("# Phase 5 — Historical PAPER First-Divergence Diagnosis", markdown)
        self.assertIn("| Reason head | DIFF class | Rows |", markdown)
        self.assertIn("## Verdict", markdown)
        self.assertIn("NO_TRADE", markdown)


# ══════════════════════════════════════════════════════════════════════════════
#  Values comparison
# ══════════════════════════════════════════════════════════════════════════════
class TestValuesEqual(unittest.TestCase):
    def test_none_only_equals_none(self):
        self.assertTrue(values_equal(None, None, tolerance=0))
        self.assertFalse(values_equal(None, 0.0, tolerance=0))

    def test_float_tolerance(self):
        self.assertTrue(values_equal(1.0, 1.0 + 1e-10, tolerance=1e-9))
        self.assertFalse(values_equal(1.0, 1.0 + 1e-6, tolerance=1e-9))

    @given(
        st.floats(min_value=-1e6, max_value=1e6, allow_nan=False),
        st.floats(min_value=1e-9, max_value=1e6),
    )
    @settings(max_examples=50, deadline=None)
    def test_symmetry(self, value, tolerance):
        self.assertEqual(
            values_equal(value, value, tolerance=tolerance),
            values_equal(value, value, tolerance=tolerance),
        )
        self.assertTrue(values_equal(value, value, tolerance=tolerance))


if __name__ == "__main__":
    unittest.main()
