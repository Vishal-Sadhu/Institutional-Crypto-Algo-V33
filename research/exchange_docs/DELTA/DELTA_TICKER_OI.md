TITLE: Delta Ticker and Open Interest

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: Phase 5 tickers/OI, crowding research

==================================================

WHY_RELEVANT_TO_V3_2:

OI and mark/spot on the execution venue. OI acceleration is a research candidate, not a Batch-1 exact engine.

==================================================

KEY_CONCEPTS:

`GET /v2/tickers` filters: `contract_types`, `underlying_asset_symbols`, `expiry_date` (DD-MM-YYYY).

Documented result fields (example): `close`, `contract_type`, `greeks.{delta,gamma,rho,theta,vega}` (strings), `mark_price`, `mark_vol`, `oi`, `oi_value`, `oi_value_usd`, `quotes.{ask_iv,bid_iv,best_ask,best_bid,...}`, `spot_price`, `strike_price`, `symbol`, `timestamp`, `volume`, `turnover`.

Greeks/IV in ticker example are for **options-shaped** payloads; do not assume they exist on perps.

`timestamp` example `1609459200` looks like **Unix seconds**, conflicting with µs book timestamps. Field-level verification required.

WS replacement channel: `ticker` (legacy `v2/ticker` deprecated 31 Jul 2026).

==================================================

RULES / FORMULAS:

OI change / acceleration: **NOT_SOURCE_VERIFIED** as an official Delta formula. Any ΔOI is V3.2-derived.

==================================================

ASSUMPTIONS:

Example JSON is illustrative; live perp tickers may omit greeks/IV.

==================================================

FAILURE_MODES / LIMITATIONS:

Using options greeks from this example as perp risk. Mixing oi units (`oi` vs `oi_value_usd`).

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Ticker is a snapshot. OI history via `OI:${symbol}` candles — check resolution before velocity features.

==================================================

DATA REQUIREMENTS:

`GET /v2/tickers` or WS `ticker`. History `OI:symbol`.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: ticker/OI ingest paths in Delta adapter.
PARTIAL: OI velocity/acceleration features.
MISSING: account long/short ratio (not in this ticker schema).
BLOCKED: claiming official long/short ratio.
RESEARCH_ONLY: crowding from OI alone.

==================================================

EXACTNESS / PROVENANCE:

EXACT: `oi` if persisted from ticker.
DERIVED: ΔOI, acceleration.
PROXY: using Deribit OI as Delta crowding.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only.

==================================================

OPEN QUESTIONS:

Perp vs option ticker field presence on live BTCUSDT.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Get tickers; ticker JSON example; WS ticker.
