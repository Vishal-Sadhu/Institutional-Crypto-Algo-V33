"""Phase 6 — real-data provenance verification (NO synthetic data, ever).

Supersedes the earlier synthetic smoke stub. It loads ONLY the real stored
series through `walkforward.data.load_all_series()` and real Delta L2 snapshots
through `load_l2_levels()`, then asserts that every series is backed by a file
that exists on disk inside the authorised roots with REAL/PROXY provenance.

Run: D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe tools/phase6_runner_smoke.py
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from walkforward.data import load_all_series, load_l2_levels  # noqa: E402
from walkforward.runner import assert_real_provenance  # noqa: E402


def main() -> int:
    series = load_all_series()
    rows = assert_real_provenance(series)
    l2 = load_l2_levels(symbol="BTCUSD", max_rows=5000)
    print("REAL SERIES LOADED (file-backed, provenance-tagged):")
    for r in rows:
        print(
            f"  {r['name']}: n_bars={r['n_bars']} provenance={r['provenance']} "
            f"source={r['source_path']}"
        )
    print(f"  delta L2 snapshots (REAL): {len(l2)}")
    ok = bool(rows) and l2
    print("PROVENANCE_OK" if ok else "PROVENANCE_FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())