TITLE: Deribit Public Trades

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/api-reference/market-data/public-get_last_trades_by_instrument

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: CVD confirmation, Phase 5 trades, tape features

==================================================

WHY_RELEVANT_TO_V3_2:

Documented taker `direction` for signed flow. Inverse perp amount in **USD**.

==================================================

KEY_CONCEPTS:

`public/get_last_trades_by_instrument`: instrument_name; optional start/end_seq, start/end_timestamp (ms), count 1–1000 (default 10), sorting asc/desc/default.

Required trade fields: trade_id, instrument_name, timestamp (ms), trade_seq, direction (`buy`|`sell` — **taker**), tick_direction 0–3 (plus/zero-plus/minus/zero-minus), index_price, price, amount, mark_price.

Optional: contracts, iv (options), liquidation M/T/MT, starbase_timestamp ns, combo fields.

Amount: perpetual/inverse **USD**; options/linear **coin**.

==================================================

RULES / FORMULAS:

CVD: sum signed amount using taker direction. Sign convention must be explicit (buy taker = +). Not official Deribit “CVD” field.

==================================================

ASSUMPTIONS:

`direction` is taker side (schema: “Trade direction of the taker”).

==================================================

FAILURE_MODES / LIMITATIONS:

Lee-Ready vs exchange direction. USD amount vs coin. Block/combo trades.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

trade_seq is per-instrument sequence. Replay by seq, not wall clock. Phase 5: seq_global for store order.

==================================================

DATA REQUIREMENTS:

Public trades WS `trades.<instrument_name>...` (name from existing stub; REST verified).

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Deribit trades WS; Phase 5 tape; Phase 6 tape CVD **PROXY** vs CVDEngine.
PARTIAL: liquidation-flag features.
MISSING: exact CVDEngine historical reconstruction.
BLOCKED: presenting tape CVD as exact scorer CVD.
RESEARCH_ONLY: VPIN (volume buckets) — not implemented.

==================================================

EXACTNESS / PROVENANCE:

DERIBIT_NATIVE: direction, amount, trade_seq, timestamp ms.
DERIVED: CVD, intensity.
PROXY: Phase 6 tape CVD vs live CVDEngine.
BLOCKED: L3 aggressor identity.

==================================================

IMPLEMENTATION IMPLICATIONS:

Keep PROXY in classify.py. No code change.

==================================================

OPEN QUESTIONS:

WS channel compact field names.

==================================================

SOURCE_NOTES:

https://docs.deribit.com/api-reference/market-data/public-get_last_trades_by_instrument
