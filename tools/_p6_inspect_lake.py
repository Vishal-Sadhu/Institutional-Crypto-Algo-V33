"""READ-ONLY: print the columns actually present in the lake datasets Phase 6 needs.

No writes, no network. Used once to write the PIT adapter against real schemas.
"""
from __future__ import annotations

import glob

import polars as pl

ROOT = "D:/Crypto_Algo_Resources/data/phase2/normalized"
TARGETS = [
    "delta/l2_orderbook",
    "delta/trades",
    "deribit/options_chain",
    "binance/futures_open_interest",
    "binance/futures_funding",
    "bybit/open_interest",
    "bybit/funding",
]
WANT = [
    "symbol", "instrument_id", "event_timestamp_utc", "receive_timestamp_utc",
    "best_bid", "best_ask", "bid_size", "ask_size", "bid_price", "ask_price",
    "price", "size", "side", "delta", "implied_volatility", "open_interest",
    "volume", "funding_rate", "strike", "option_type", "proxy_only",
    "vendor_fields_json", "sequence_id",
]


def main() -> int:
    for target in TARGETS:
        files = sorted(glob.glob(f"{ROOT}/{target}/date=*/*.parquet"))
        if not files:
            print(f"{target}: ABSENT")
            continue
        df = pl.read_parquet(files[0])
        present = [c for c in WANT if c in df.columns]
        missing = [c for c in WANT if c not in df.columns]
        print(f"{target}: rows={df.height} files={len(files)}")
        print(f"   present: {present}")
        print(f"   missing: {missing}")
        if "receive_timestamp_utc" in df.columns:
            print(
                f"   ev=[{df['event_timestamp_utc'].min()}..{df['event_timestamp_utc'].max()}] "
                f"recv=[{df['receive_timestamp_utc'].min()}..{df['receive_timestamp_utc'].max()}]"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
