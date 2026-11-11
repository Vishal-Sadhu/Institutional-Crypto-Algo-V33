"""READ-ONLY preflight: dataset coverage matrix for Phase 6 institutional rewiring.

Prints, per dataset: file count, rows, event/receive timestamp ranges and the
proxy_only flag. Reads only three columns; no writes, no network, no backtest.

Run: D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe tools/_p6_preflight_coverage.py
"""
from __future__ import annotations

import glob

import polars as pl

ROOTS = {
    "phase2": "D:/Crypto_Algo_Resources/data/phase2/normalized",
    "smoke": "D:/Crypto_Algo_Resources/tmp/phase2_p2_10_smoke/lake/normalized",
}
TARGETS = [
    "deribit/options_chain",
    "deribit/funding",
    "deribit/perp_ticker",
    "binance/futures_open_interest",
    "binance/futures_funding",
    "binance/futures_aggtrades",
    "bybit/open_interest",
    "bybit/funding",
    "delta/l2_orderbook",
    "delta/trades",
    "delta/ticker",
    "delta/options_chain",
]
COLS = ["event_timestamp_utc", "receive_timestamp_utc", "proxy_only"]


def main() -> int:
    for tag, root in ROOTS.items():
        print(f"=== {tag}: {root}")
        for target in TARGETS:
            files = sorted(glob.glob(f"{root}/{target}/date=*/*.parquet"))
            if not files:
                print(f"  {target:32s} ABSENT")
                continue
            try:
                df = pl.read_parquet(files, columns=[c for c in COLS])
            except Exception as exc:  # noqa: BLE001 - report, never crash
                print(f"  {target:32s} READ_ERR {type(exc).__name__}")
                continue
            ev, rc = df["event_timestamp_utc"], df["receive_timestamp_utc"]
            proxy = sorted(set(df["proxy_only"].to_list())) if "proxy_only" in df.columns else "n/a"
            print(
                f"  {target:32s} rows={df.height:6d} files={len(files):2d} "
                f"ev=[{ev.min()}..{ev.max()}] recv=[{rc.min()}..{rc.max()}] proxy={proxy}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
