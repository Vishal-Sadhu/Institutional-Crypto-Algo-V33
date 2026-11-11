TITLE: Delta Products, Futures, Perpetuals

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: instrument routing, Phase 5, execution

==================================================

WHY_RELEVANT_TO_V3_2:

Defines symbols V3.2 may trade on Delta (execution). Dated futures vs perps vs options.

==================================================

KEY_CONCEPTS:

- `GET /v2/products`, `GET /v2/products/{symbol}`, `GET /v2/tickers`, `GET /v2/tickers/{symbol}`
- product_id vs symbol. Example table: 27 BTCUSD perpetual_futures; options `P-BTC-...` / `C-BTC-...`
- Perp: no expiry; funded via funding rate (`contract_types=perpetual_futures`).
- Dated futures: maturity in symbol.
- Product payload fields (examples): `funding_method` e.g. `mark_price`, `funding_clamp_value`, `annualized_funding`, `rate_exchange_interval` (seconds).
- Index: `.DE` + pair; BTCUSD index exception `.DEXBTUSD`.
- Mark: `MARK:Contract_Symbol`.

==================================================

RULES / FORMULAS:

Venue funding/mark formulas live in user guides, not fully specified as equations on this REST page. See `research/topics/FUNDING_PERPS.md` and `DELTA_FUNDING.md`. Do not invent from clamp field alone.

==================================================

ASSUMPTIONS:

Examples are India-site (`api.india.delta.exchange`).

==================================================

FAILURE_MODES / LIMITATIONS:

Trading a symbol that is options or dated futures while scorer assumes BTCUSDT perp.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Product metadata can change (tick size, listed status). Snapshot at decision time.

==================================================

DATA REQUIREMENTS:

`GET /v2/products` with pagination.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Delta BTC/ETH perp symbols in config/adapters (`BTCUSDT` etc. — **may differ from docs example BTCUSD**). Record as mapping check, not silent rename.
PARTIAL: product_id vs symbol usage in order path.
MISSING: dated-futures trading (not a current execution target).
BLOCKED: LIVE.
RESEARCH_ONLY: Delta options.

==================================================

EXACTNESS / PROVENANCE:

EXACT: REST paths.
CONFLICT: V3.2 config uses `BTCUSDT`; official examples use `BTCUSD`. Do not assume identity.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only. Resolve BTCUSD vs BTCUSDT against live `GET /v2/products` before any order-path change.

==================================================

OPEN QUESTIONS:

Exact listed symbol for V3.2 BTC perp on the configured Delta host.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Definitions, Products, contract_types enum.
