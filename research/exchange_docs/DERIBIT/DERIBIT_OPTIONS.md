TITLE: Deribit Options Contract + Market Data Methods

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: options intelligence (not Delta execution)

==================================================

WHY_RELEVANT_TO_V3_2:

Primary options confirmation venue. Inverse BTC/ETH options; settlement 08:00 UTC; payoff documented on support Inverse Options (see topics/DERIBIT_OPTIONS.md).

==================================================

KEY_CONCEPTS:

Discovery: `public/get_instruments` `kind=option` — strike, option_type, expiration_timestamp (ms).

Snapshots:
- `public/get_book_summary_by_currency` — chain: mark, mark_iv, OI, underlying; no greeks
- `public/ticker` / `public/get_order_book` — greeks + bid/ask IV

Payoff (support, already in topic): coin-quoted inverse European, cash-settled.

GEX/Vanna/Charm/gamma flip: **not native**.

==================================================

RULES / FORMULAS:

Use topics/DERIBIT_OPTIONS.md for inverse + Black-76. Do not duplicate long formulas here.

==================================================

ASSUMPTIONS:

V3.2 does not execute Deribit options.

==================================================

FAILURE_MODES / LIMITATIONS:

USD vs coin greeks. Using book summary as if ticker greeks were present.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Expiry TWAP 07:30–08:00 UTC is settlement, not a feature at T before that window completes.

==================================================

DATA REQUIREMENTS:

currency, kind=option, expired=false.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: options book summary fetch; analytics GEX engines (model-dependent).
PARTIAL: full chain greeks.
MISSING: historical GEX reconstruction EXACT.
BLOCKED: dealer positioning native.
RESEARCH_ONLY: pinning/OI concentration.

==================================================

EXACTNESS / PROVENANCE:

DERIBIT_NATIVE: instruments, mark, IV, OI, listed greeks on ticker.
V3_2_DERIVED: GEX, vanna, charm.
PROXY: tape/book proxies.
BLOCKED: claiming native dealer GEX.

==================================================

IMPLEMENTATION IMPLICATIONS:

No code change.

==================================================

OPEN QUESTIONS:

None beyond topic note.

==================================================

SOURCE_NOTES:

https://docs.deribit.com/api-reference/market-data/public-get_instruments
https://docs.deribit.com/api-reference/market-data/public-ticker
https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options
Local: research/topics/DERIBIT_OPTIONS.md
