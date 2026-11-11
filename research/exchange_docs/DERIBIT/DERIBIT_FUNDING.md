TITLE: Deribit Perpetual Funding (API)

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/api-reference/market-data/public-get_funding_rate_history

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: EventRisk, Phase 5 funding, Phase 11 replay

==================================================

WHY_RELEVANT_TO_V3_2:

Confirmation-venue funding. Live EventRisk uses Deribit snapshots. Formula details: topics/FUNDING_PERPS.md + support Funding Specifications.

==================================================

KEY_CONCEPTS:

Ticker (perp): `funding_8h`, `current_funding`, `interest_value`. Timestamp **ms**.

`public/get_funding_rate_history`: PERPETUAL only. Params instrument_name, start_timestamp, end_timestamp (**ms**). Hourly rows: timestamp, prev_index_price, index_price, `interest_1h`, `interest_8h`.

Related (not fetched in full): get_funding_rate_value, get_funding_chart_data.

Payment is continuous 8h-quoted on inverse perps per support article (topic note). API history is **hourly**.

==================================================

RULES / FORMULAS:

Premium/clamp: support Funding Specifications (topic). Not restated from history method.

next_funding time: **not** a field on this history method. Adapter uses ccxt `nextFundingDatetime` — unit unresolved in persist.

==================================================

ASSUMPTIONS:

interest_8h is the 8h rate level at that hour (docs: “8hour interest rate”).

==================================================

FAILURE_MODES / LIMITATIONS:

Using Deribit funding window for Delta execution without mapping. Comparing next_funding seconds to now_ms.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Replay clock T; records event_ts_ms <= T. Stale dual-limit 5s Deribit freshness in V3.2.

==================================================

DATA REQUIREMENTS:

Ticker or funding history; index/mark for premium.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: funding poll ~25s; EventRisk; Phase 11 historical funding as-of T.
PARTIAL: next_funding unit.
MISSING: calendar FOMC/CPI.
BLOCKED: guessing units.
RESEARCH_ONLY: cross-exchange funding disagreement features.

==================================================

EXACTNESS / PROVENANCE:

DERIBIT_NATIVE: funding_8h, current_funding, interest_1h/8h.
PROXY: as Delta execution funding.
EXACT persist: rate payload; next_funding unit unresolved.

==================================================

IMPLEMENTATION IMPLICATIONS:

No code change.

==================================================

OPEN QUESTIONS:

ccxt nextFundingDatetime vs Deribit native field name/unit.

==================================================

SOURCE_NOTES:

https://docs.deribit.com/api-reference/market-data/public-get_funding_rate_history
https://docs.deribit.com/api-reference/market-data/public-ticker (`funding_8h`)
https://support.deribit.com/hc/en-us/articles/31424939178397-Funding-Specifications
