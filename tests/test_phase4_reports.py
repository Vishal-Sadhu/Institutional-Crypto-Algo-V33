"""Phase 4 — the eight required deliverables are generated deterministically."""
import tempfile
import unittest
from pathlib import Path

import polars as pl

from replay.engine import ReplayResult
from replay.ledger import ledger_frame, ledger_hash, make_ledger_row
from validation.phase4_reports import REQUIRED_REPORTS, generate_phase4_reports


CHECKS = [(str(index), f"check {index}", "PASS") for index in range(1, 13)]


def _result():
    ledger = ledger_frame(
        [
            make_ledger_row(
                decision_id="BTCUSD:1700000000000:PHASE2_REPLAY",
                institutional_score=72.0,
                primary_reason="SCORE_BELOW_ENTRY",
            ),
            make_ledger_row(
                decision_id="BTCUSD:1700000002000:PHASE2_REPLAY",
                institutional_score=0.0,
                freshness_gate="FAIL",
                primary_reason="DERIBIT_OPTIONS_STALE",
            ),
        ]
    )
    features = pl.DataFrame(
        {
            "feature_name": ["cvd", "cvd"],
            "validation_status": ["VALID", "INVALID"],
        }
    )
    return ReplayResult(
        ledger=ledger,
        features=features,
        summary={"n_decisions": 2, "n_trade": 0, "n_no_trade": 2},
        ledger_hash=ledger_hash(ledger),
        features_hash="0" * 64,
        decision_clock=(1_700_000_000_000, 1_700_000_002_000),
        session_resets=(),
    )


class DeliverableTests(unittest.TestCase):
    def test_required_report_set_is_exactly_eight(self):
        self.assertEqual(len(REQUIRED_REPORTS), 8)
        self.assertEqual(
            set(REQUIRED_REPORTS),
            {
                "decision_ledger.parquet",
                "no_trade_summary.csv",
                "gate_summary.csv",
                "trade_summary.csv",
                "execution_summary.csv",
                "phase4_no_trade_root_cause_report.md",
                "replay_audit.html",
                "phase4_replay_and_execution_validation_20261106.txt",
            },
        )

    def test_all_deliverables_are_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_phase4_reports(_result(), Path(tmp), checks=CHECKS)
            self.assertEqual(set(paths), set(REQUIRED_REPORTS))
            for name, path in paths.items():
                self.assertTrue(path.exists(), name)
                self.assertGreater(path.stat().st_size, 0, name)

    def test_ledger_parquet_round_trips_all_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_phase4_reports(_result(), Path(tmp), checks=CHECKS)
            frame = pl.read_parquet(paths["decision_ledger.parquet"])
            self.assertEqual(frame.height, 2)
            self.assertEqual(len(frame.columns), 44)
            self.assertEqual(
                ledger_hash(frame),
                _result().ledger_hash,
            )

    def test_csv_deliverables_have_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_phase4_reports(_result(), Path(tmp), checks=CHECKS)
            self.assertIn("reason", paths["no_trade_summary.csv"].read_text(encoding="utf-8"))
            self.assertIn("gate", paths["gate_summary.csv"].read_text(encoding="utf-8"))
            self.assertIn("decision", paths["trade_summary.csv"].read_text(encoding="utf-8"))
            self.assertIn("fill", paths["execution_summary.csv"].read_text(encoding="utf-8"))

    def test_audit_html_is_self_contained(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = generate_phase4_reports(_result(), Path(tmp), checks=CHECKS)
            html = paths["replay_audit.html"].read_text(encoding="utf-8")
            self.assertIn("<html", html.lower())
            self.assertIn("decision", html.lower())
            self.assertNotIn("http://", html)
            self.assertNotIn("https://", html)

    def test_checklist_must_be_supplied_in_full(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TypeError):
                generate_phase4_reports(_result(), Path(tmp))
            with self.assertRaises(ValueError):
                generate_phase4_reports(_result(), Path(tmp), checks=CHECKS[:11])


if __name__ == "__main__":
    unittest.main()
