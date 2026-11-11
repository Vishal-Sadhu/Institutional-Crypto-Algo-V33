TITLE: Delta Options Market Data

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: options research; Deribit remains intelligence venue

==================================================

WHY_RELEVANT_TO_V3_2:

Delta lists call/put products. V3.2 policy: Deribit is primary options intelligence. Delta options are reference unless later approved.

==================================================

KEY_CONCEPTS:

- Symbols: `C-BTC-{strike}-{ddMMYY}`, `P-BTC-...`
- `GET /v2/tickers?contract_types=call_options,put_options`
- Option chain REST exists (`Get option chain` in docs).
- Ticker may include `greeks`, `quotes.ask_iv`/`bid_iv`, `strike_price`.
- Mark WS can subscribe `{"symbols":["BTC-310524"]}` for an expiry chain.

Greeks model (Black-76 vs BS vs inverse) **not specified** on this API page. Do not treat as Deribit-native or as V3.2 GEX.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED for Delta option payoff/Greeks formulas. Use Deribit notes for intelligence.

==================================================

ASSUMPTIONS:

Delta options are not the execution default for V3.2 options PAPER engine (legacy options PAPER is separate).

==================================================

FAILURE_MODES / LIMITATIONS:

Mixing Delta and Deribit chains. Treating ticker greeks as dealer GEX.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Expiry/settlement rules not fully verified from this page.

==================================================

DATA REQUIREMENTS:

products + tickers with contract_types options.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: some Delta options REST URL in adapter comments/constants — not Batch-1 GEX.
PARTIAL: option chain fetch.
MISSING: Delta-native GEX/Vanna/Charm (not published as those names).
BLOCKED: dealer positioning from Delta ticker greeks.
RESEARCH_ONLY: yes.

==================================================

EXACTNESS / PROVENANCE:

EXCHANGE-NATIVE: listed IV/greeks fields if present.
MODEL-DEPENDENT: any V3.2 GEX.
PROXY: using Delta options instead of Deribit.

==================================================

IMPLEMENTATION IMPLICATIONS:

Do not promote Delta options to execution or to exact GEX. No code change.

==================================================

OPEN QUESTIONS:

Settlement/exercise style on Delta vs Deribit inverse.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Definitions options symbols; Get option chain; tickers contract_types.
