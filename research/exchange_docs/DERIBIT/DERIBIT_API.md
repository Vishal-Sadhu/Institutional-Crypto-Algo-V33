TITLE: Deribit JSON-RPC API (production)

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: intelligence/confirmation ingest; not execution

==================================================

WHY_RELEVANT_TO_V3_2:

Deribit is **intelligence/confirmation**, not the order venue. Authoritative for native fields (ticker, book, trades, funding, options).

==================================================

KEY_CONCEPTS:

Interfaces: JSON-RPC over WebSocket (recommended), JSON-RPC over HTTP, FIX, Starbase (colocation; not internet).

Production: `https://www.deribit.com/api/v2` and `wss://www.deribit.com/ws/api/v2`
Test: `https://test.deribit.com/api/v2` and `wss://test.deribit.com/ws/api/v2`

Timestamps in verified methods: **milliseconds since Unix epoch** (`timestamp` example 1536569522277).

Starbase optional trade timestamp: **nanoseconds**.

Public methods need no auth. Private: OAuth2 `access_token`.

==================================================

RULES / FORMULAS:

Venue formulas live on product pages (funding, inverse options). API pages define **fields**, not GEX.

==================================================

ASSUMPTIONS:

Fetched production docs 2026-09-01. Upcoming version may differ.

==================================================

FAILURE_MODES / LIMITATIONS:

Using test keys on production. Treating Deribit as execution. Starbase fields absent on internet matching.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

`timestamp` is exchange event time in ms. V3.2 ingest time is separate. Historical replay: `event_ts_ms <= T`.

==================================================

DATA REQUIREMENTS:

JSON-RPC method + params. Rate-limit credits (see Rate Limits page — not fully expanded here).

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: `adapters/deribit_adapter.py` ccxt.pro ticker/book/trades; REST funding poll; options book summary.
PARTIAL: native vs ccxt field mapping (`funding_8h` vs `fundingRate`).
MISSING: Starbase.
BLOCKED: Deribit orders (assert blocked).
RESEARCH_ONLY: GEX/Vanna/Charm.

==================================================

EXACTNESS / PROVENANCE:

DERIBIT_NATIVE: documented ticker/book/trade/funding fields.
V3_2_DERIVED: GEX, vanna, charm, gamma flip.
PROXY: ccxt normalized fields.
BLOCKED: dealer positioning.

==================================================

IMPLEMENTATION IMPLICATIONS:

No adapter changes in this task.

==================================================

OPEN QUESTIONS:

Credit costs per method (fetch Rate Limits page before raising poll frequency).

==================================================

SOURCE_NOTES:

https://docs.deribit.com/ — Welcome; environments.
https://docs.deribit.com/llms.txt
