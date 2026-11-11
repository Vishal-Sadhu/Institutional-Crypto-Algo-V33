"""Phase 3 — validation runner and chart renderer smoke tests."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# The validation package __init__ pulls in validation.joins -> diagnostics -> ml,
# which re-enters validation.joins (pre-existing cycle). The runner imports
# features/labels/scoring first, which breaks the cycle; load the charts module
# by path so the smoke test is independent of package import order.
def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, module)
    spec.loader.exec_module(module)
    return module


_charts = _load_module("phase3_charts_under_test", ROOT / "validation" / "phase3_charts.py")
VIEW_NAMES = _charts.VIEW_NAMES
AuditChartContext = _charts.AuditChartContext
Trace = _charts.Trace
View = _charts.View
render_html = _charts.render_html
render_png = _charts.render_png


def _load_runner():
    path = ROOT / "tools" / "phase3_run.py"
    spec = importlib.util.spec_from_file_location("phase3_run_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ChartRendererTests(unittest.TestCase):
    def test_all_15_views_render_html_and_png(self):
        kinds = ("line", "bar", "scatter", "barh")
        views = {}
        for index, name in enumerate(VIEW_NAMES):
            kind = kinds[index % len(kinds)]
            secondary = index % 5 == 0
            traces = [
                Trace([0, 1, 2], [1.0, 2.0, 3.0], f"{kind} {index}", kind=kind),
            ]
            if secondary:
                traces.append(
                    Trace([0, 1, 2], [3.0, 2.0, 1.0], "secondary", kind="line", axis="y2")
                )
            views[name] = View(
                name,
                traces=traces,
                hlines=[{"y": 2.0, "label": "threshold"}],
                note=f"view {name}",
                x_title="x",
                y1_title="y",
                y2_title="y2" if secondary else "",
            )
        context = AuditChartContext(views)
        self.assertEqual([v.name for v in context.ordered()], list(VIEW_NAMES))
        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "charts.html"
            png_path = Path(tmp) / "charts.png"
            render_html(context, str(html_path))
            render_png(context, str(png_path))
            self.assertGreater(html_path.stat().st_size, 5_000)
            self.assertGreater(png_path.stat().st_size, 5_000)
            markup = html_path.read_text(encoding="utf-8")
            for name in VIEW_NAMES:
                self.assertIn(f"id='view_{name}'", markup.replace('"', "'"))

    def test_missing_view_is_rejected(self):
        with self.assertRaises(ValueError):
            AuditChartContext({}).ordered()


class BtcScopeTests(unittest.TestCase):
    def test_btc_signals_excludes_eth_and_zero_spot(self):
        raw = pl.DataFrame(
            {
                "symbol": ["BTC", "BTC", "ETH", "BTC"],
                "spot_price": [100.0, 0.0, 2_000.0, 101.0],
                "final_score": [70.0, 60.0, 74.0, 73.0],
                "ts_ms": [1, 2, 3, 4],
            }
        )
        runner = _load_runner()
        btc, summary = runner._btc_signals(raw)
        self.assertEqual(btc.height, 2)
        self.assertEqual(summary["raw_rows"], 4)
        self.assertEqual(summary["symbol_counts"], {"BTC": 3, "ETH": 1})
        self.assertAlmostEqual(summary["max_final_score"], 73.0)


class AuditSeriesTests(unittest.TestCase):
    def test_perp_series_requires_inputs(self):
        runner = _load_runner()
        empty = {"oi_rows": [], "funding_rows": [], "deribit_funding": None}
        self.assertIsNone(runner._perp_audit_series(empty))
        self.assertIsNone(runner._trade_audit_series({"trade_rows": []}))


if __name__ == "__main__":
    unittest.main()
