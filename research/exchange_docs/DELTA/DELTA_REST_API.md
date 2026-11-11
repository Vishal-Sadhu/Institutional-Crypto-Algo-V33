TITLE: Delta Exchange REST API (v2)

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

PUBLICATION_DATE: docs live; changelog entries through 20.05.26 in fetched dump

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: Phase 5 ingest, execution adapters, PAPER/LIVE venue

==================================================

WHY_RELEVANT_TO_V3_2:

Delta is the **execution venue**. REST is the official surface for products, tickers, L2 books, orders, fills, positions, and funding/mark/OI history. Overrides IBKR/books for execution semantics.

==================================================

KEY_CONCEPTS:

- Host examples in docs: `https://api.india.delta.exchange` (India site). Testnet hosts documented separately (`testnet-api` / `cdn-ind.testnet`).
- Assets vs products: product_id or symbol. Orders/orderbook APIs **expect product IDs** (docs General Information).
- Contract types include `perpetual_futures`, `futures`, `call_options`, `put_options`.
- Pagination: cursor `after` / `before` / `page_size` on products, orders, fills, wallet txns.
- Auth: `api-key`, `signature`, `timestamp` headers. User-Agent required for authenticated HTTP (changelog 20.02.25).
- Numbers: big decimals as **strings**. Integers (contract size, product_id) unquoted.
- **Timestamp conflict in the same official page:** (1) “Unless otherwise specified, all timestamps from API are returned in ISO 8601 with microseconds”; (2) “All timestamps reported in the apis will be in microseconds”; REST L2 sample `last_updated_at`: 1654589595784000 (µs epoch); ticker sample `"timestamp": 1609459200` looks like **seconds**. Do not assume one unit globally. Fail closed if unit unresolved.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED as a single timestamp unit. Use field-level evidence.

==================================================

ASSUMPTIONS:

- Fetched 2026-09-01 dump of https://docs.delta.exchange/ (India-oriented examples). Global vs India hosts may differ; config.execution_mode already distinguishes production vs testnet hosts.

==================================================

FAILURE_MODES / LIMITATIONS:

- Wrong host (India vs global vs testnet) → wrong book/orders.
- SignatureExpired / InvalidApiKey / IP whitelist failures.
- Assuming ISO vs epoch µs vs seconds without per-field checks.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

- REST snapshots are as-of request time, not event-time of matching engine.
- History candles/fills: use documented `start_time`/`end_time` (docs: microseconds epoch on some history endpoints).

==================================================

DATA REQUIREMENTS:

Public: products, tickers, L2, trades, OHLC. Private: orders, positions, fills, wallet.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: `adapters/delta_adapter.py` REST/WS ingest; PAPER blocks `create_order`.
PARTIAL: timestamp-unit handling (EventRisk historical `next_funding` unresolved).
MISSING: none claimed from this page alone.
BLOCKED: LIVE orders until pre-LIVE gates.
RESEARCH_ONLY: Delta options as intelligence (Deribit remains primary options venue).

==================================================

EXACTNESS / PROVENANCE:

EXACT: official endpoint names and auth headers.
PROXY: ccxt wrappers vs raw `/v2/*` if used.

==================================================

IMPLEMENTATION IMPLICATIONS:

Do not change adapters in this research task. Record µs vs ms vs s as a **code vs docs conflict** until each persisted field is verified.

==================================================

OPEN QUESTIONS:

- Canonical production REST host for this V3.2 deployment (India vs global).
- Per-field timestamp unit for ticker vs book vs funding.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Introduction, Types (Timestamps/Numbers), Rest Api, Authentication, Rate Limits, changelog 17.04.26 / 20.02.25.
