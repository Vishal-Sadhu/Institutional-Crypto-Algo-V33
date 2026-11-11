TITLE: Deribit Order Book (L2)

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/api-reference/market-data/public-get_order_book

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: confirmation book, not Delta execution book

==================================================

WHY_RELEVANT_TO_V3_2:

Cross-venue depth/liquidity confirmation. L2 only.

==================================================

KEY_CONCEPTS:

`public/get_order_book` params: `instrument_name` (required), `depth` enum 1,5,10,20,50,100,1000,10000.

`bids`/`asks`: arrays of `[price, amount]` pairs. Bids descending, asks ascending (docs).

Also returns ticker-like fields: mark, index, OI, funding_8h/current_funding on perps, greeks/IV on options, `change_id` in example.

`timestamp`: ms Unix.

WS books exist (`book.<instrument>...`) — not fully expanded this fetch; REST snapshot verified.

No L3 / order owner.

==================================================

RULES / FORMULAS:

Amount units: perp/inverse USD; options/linear coin (same as trades OI notes).

==================================================

ASSUMPTIONS:

Example empty asks is allowed (best_ask 0).

==================================================

FAILURE_MODES / LIMITATIONS:

Comparing Delta contracts size to Deribit USD amount without conversion.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

change_id sequencing for incremental books — if using snapshots only, no incremental guarantee.

==================================================

DATA REQUIREMENTS:

instrument_name, depth.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Deribit book WS via ccxt.pro.
PARTIAL: change_id integrity checks.
MISSING: L3.
BLOCKED: L3.
RESEARCH_ONLY: x-exchange imbalance confirmation (scorer xex is PROXY/BLOCKED for exact engine).

==================================================

EXACTNESS / PROVENANCE:

EXACT: L2 levels.
PROXY: using Deribit book as Delta execution liquidity.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only.

==================================================

OPEN QUESTIONS:

WS channel compact format vs REST (fetch notifications/book if implementing incremental).

==================================================

SOURCE_NOTES:

https://docs.deribit.com/api-reference/market-data/public-get_order_book
