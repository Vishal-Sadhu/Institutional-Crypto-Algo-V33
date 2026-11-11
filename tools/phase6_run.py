"""Phase 6 — CLI entry point for the walk-forward / accumulation execution.

Runs the full Phase 6 pipeline (walk-forward folds, 30/90-day accumulation,
PBO/DSR/bootstrap, 8-regime drift incl. order-book microstructure, the 11-item
roadmap checklist, MLflow metadata and all deliverables).

Usage (D-venv):
    D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe tools/phase6_run.py
        [--report-dir PATH] [--no-mlflow] [--max-diagnostic-days N]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from walkforward.runner import DEFAULT_REPORT_DIR, run_phase6  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Phase 6 walk-forward execution")
    parser.add_argument("--report-dir", default=str(DEFAULT_REPORT_DIR))
    parser.add_argument("--no-mlflow", action="store_true")
    parser.add_argument("--max-diagnostic-days", type=int, default=None)
    args = parser.parse_args()

    run = run_phase6(
        report_dir=Path(args.report_dir),
        use_mlflow=not args.no_mlflow,
        max_diagnostic_days=args.max_diagnostic_days,
    )

    summary = {
        "started_utc": run.get("started_utc"),
        "finished_utc": run.get("finished_utc"),
        "wall_seconds": run.get("wall_seconds"),
        "checklist_pass": sum(1 for c in run.get("checklist") or [] if c["result"] == "PASS"),
        "checklist_total": len(run.get("checklist") or []),
        "promotion": (run.get("promotion") or {}).get("verdict"),
        "pbo": (run.get("pbo") or {}).get("pbo"),
        "dsr": (run.get("dsr") or {}).get("dsr"),
    }
    print(json.dumps(summary, indent=2))
    return 0 if summary["checklist_pass"] == summary["checklist_total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())