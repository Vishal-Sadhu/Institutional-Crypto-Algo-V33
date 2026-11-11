"""Phase 4 — read-only AI root-cause ranking, near-miss clustering and lineage."""
import json
import unittest

from analysis.root_cause import (
    LINEAGE_MAP,
    build_root_cause_report,
    cluster_failures,
    near_miss_frame,
    rank_terminal_reasons,
)
from replay.ledger import ledger_frame, ledger_hash, make_ledger_row


def _row(i, reason, *, score, staleness, spread, regime):
    return make_ledger_row(
        decision_id=f"BTCUSD:{1_700_000_000_000 + i}:PHASE2_REPLAY",
        primary_reason=reason,
        secondary_reasons=["SCORE_BELOW_ENTRY"] if reason != "SCORE_BELOW_ENTRY" else [],
        institutional_score=score,
        cvd=1.0,
        cvd_age_ms=staleness,
        spread_bps=spread,
        regime_state=regime,
        distance_to_trigger_json=json.dumps(
            {
                "score_shortfall": 80.0 - score,
                "trigger_distance_bps": spread * 2.0,
                "nearest_trigger": "DELTA_LOCAL_TRIGGER_CONFIRMED",
                "blocking_gates": ["execution_gate"],
                "components_at_threshold": {"options_flow": 50.0},
            }
        ),
    )


def _ledger():
    rows = []
    i = 0
    for _ in range(4):
        rows.append(_row(i, "SCORE_BELOW_ENTRY", score=72.0, staleness=100, spread=3.0, regime="RANGE"))
        i += 1
    for _ in range(2):
        rows.append(_row(i, "DERIBIT_OPTIONS_STALE", score=0.0, staleness=900, spread=2.0, regime="TREND_UP"))
        i += 1
    for _ in range(2):
        rows.append(_row(i, "DATA_QUALITY_BELOW_MIN", score=0.0, staleness=50, spread=1.0, regime="RANGE"))
        i += 1
    return ledger_frame(rows)


class ReasonRankingTests(unittest.TestCase):
    def test_ranking_is_descending_and_share_sums_to_one(self):
        ranking = rank_terminal_reasons(_ledger())
        counts = [item.count for item in ranking]
        self.assertEqual(counts, sorted(counts, reverse=True))
        self.assertAlmostEqual(sum(item.share for item in ranking), 1.0, places=9)
        self.assertEqual(ranking[0].reason, "SCORE_BELOW_ENTRY")
        self.assertEqual(ranking[0].count, 4)

    def test_ranking_is_deterministic(self):
        first = [(r.reason, r.count) for r in rank_terminal_reasons(_ledger())]
        second = [(r.reason, r.count) for r in rank_terminal_reasons(_ledger())]
        self.assertEqual(first, second)

    def test_every_reason_has_lineage(self):
        for reason in LINEAGE_MAP:
            self.assertTrue(LINEAGE_MAP[reason]["module"])
            self.assertTrue(LINEAGE_MAP[reason]["function"])


class NearMissTests(unittest.TestCase):
    def test_near_miss_frame_extracts_distance_fields(self):
        frame = near_miss_frame(_ledger())
        for column in ("decision_id", "reason", "score_shortfall", "staleness_ms", "spread_bps", "regime_state"):
            self.assertIn(column, frame.columns)
        self.assertEqual(frame.height, 8)
        self.assertTrue((frame["score_shortfall"] >= 0).all())


class ClusteringTests(unittest.TestCase):
    def test_clusters_are_deterministic(self):
        frame = near_miss_frame(_ledger())
        first = cluster_failures(frame, n_clusters=3, random_state=0)
        second = cluster_failures(frame, n_clusters=3, random_state=0)
        self.assertEqual(
            [(c.cluster_id, c.size, c.top_reason) for c in first],
            [(c.cluster_id, c.size, c.top_reason) for c in second],
        )
        self.assertEqual(sum(c.size for c in first), frame.height)

    def test_clusters_link_to_code_lineage(self):
        clusters = cluster_failures(near_miss_frame(_ledger()), n_clusters=2, random_state=0)
        self.assertTrue(clusters)
        for cluster in clusters:
            self.assertTrue(cluster.lineage["module"])
            self.assertTrue(cluster.lineage["function"])
            self.assertIsNotNone(cluster.median_score_shortfall)


class ReportTests(unittest.TestCase):
    def test_report_is_advisory_and_read_only(self):
        ledger = _ledger()
        before = ledger_hash(ledger)
        report = build_root_cause_report(ledger)
        self.assertEqual(ledger_hash(ledger), before)
        self.assertTrue(ledger.equals(_ledger()))
        lowered = report.lower()
        self.assertIn("advisory", lowered)
        self.assertIn("score_below_entry", lowered)
        self.assertIn("lineage", lowered)
        self.assertNotIn("threshold lowered", lowered)

    def test_report_rejects_empty_ledger(self):
        with self.assertRaises(ValueError):
            build_root_cause_report(_ledger().head(0))


if __name__ == "__main__":
    unittest.main()
