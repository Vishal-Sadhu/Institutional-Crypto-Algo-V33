TITLE: Deribit Instruments Metadata

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/api-reference/market-data/public-get_instruments

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: instrument discovery, options chain, perps

==================================================

WHY_RELEVANT_TO_V3_2:

Overrides symbol-parsing assumptions. Perps vs dated futures vs options.

==================================================

KEY_CONCEPTS:

`public/get_instruments` (and get_instrument).

`kind`: future, option, spot, future_combo, option_combo. Perpetuals are `kind=future` with settlement_period perpetual (example expiration far-future 32503708800000).

Fields include: instrument_name, instrument_id, kind, option_type, strike (options), expiration_timestamp (ms), contract_size, settlement_period, base/quote/counter/settlement_currency, min_trade_amount (USD for inverse perp; coin for options).

Do not infer call/put from name if option_type is present.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED for parsing BTC-29MAR24-60000-C vs API fields — API wins.

==================================================

ASSUMPTIONS:

Fetched schema 2026-09-01.

==================================================

FAILURE_MODES / LIMITATIONS:

Treating all `future` as dated. Combo kinds.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Expired instruments move to expired_instruments / archivized state (ticker book_state).

==================================================

DATA REQUIREMENTS:

currency, kind, expired flag.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Deribit instrument symbols in config (BTC-PERPETUAL).
PARTIAL: full options chain metadata cache.
MISSING: combo instruments.
BLOCKED: Deribit execution.
RESEARCH_ONLY: n/a

==================================================

EXACTNESS / PROVENANCE:

EXACT: API metadata.
PROXY: regex on instrument_name.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only.

==================================================

OPEN QUESTIONS:

Which `settlement_period` enum values appear for BTC-PERPETUAL in live get_instruments.

==================================================

SOURCE_NOTES:

https://docs.deribit.com/api-reference/market-data/public-get_instruments
