TITLE: Delta Exchange API Rate Limits

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: adapters, retry/backoff, PAPER/LIVE safety

==================================================

WHY_RELEVANT_TO_V3_2:

429 handling and weights bind how aggressively V3.2 may poll REST or open sockets.

==================================================

KEY_CONCEPTS:

REST:
- Exceed → HTTP **429**. Header **`X-RATE-LIMIT-RESET`**: time left in **milliseconds** until next request allowed.
- Unauthenticated: throttle by **IP**. Authenticated: by **user ID**.
- Default quota: **20000** in a **fixed 5-minute** window; resets full every 5 minutes.
- Endpoint **weights** deducted from quota. Unlisted endpoints cost **1**.
  - Weight 3: Get Products, Get Orderbook, Get Tickers, Get Open Orders, Get Open Positions, Get Balances, OHLC
  - Weight 5: Place/Edit/Delete Order, Add Position Margin
  - Weight 10: Get Order History, Get Fills, Get Txn Logs
  - Weight 25: Batch Order APIs

Product matching-engine limit: **500 operations per second per product**. Batch of 50 orders = 50 ops. Can 429 **even if REST quota remaining**.

WS: **150 connections / 5 min / IP** (changelog 01.06.25).

Increase: email support@delta.exchange.

==================================================

RULES / FORMULAS:

Quota used = sum(requests × weight) over the 5-minute window. Example from docs: 100 open-orders × 3 + 50 balances × 3 + 200 place × 5 + 20 batch × 25 = 1950.

==================================================

ASSUMPTIONS:

Weights as of 2026-09-01 dump. Always re-read before changing production polling.

==================================================

FAILURE_MODES / LIMITATIONS:

- Burst place-order in PAPER-to-LIVE path.
- Polling tickers/orderbook at high frequency (weight 3 each).

==================================================

CAUSALITY / LOOKAHEAD RISKS:

None statistical. Operational: backoff must use `X-RATE-LIMIT-RESET` ms, not invented sleep.

==================================================

DATA REQUIREMENTS:

HTTP status + `X-RATE-LIMIT-RESET` header.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: PAPER blocks live create_order (reduces write weight). Adapter reconnect exists.
PARTIAL: confirm adapter honors `X-RATE-LIMIT-RESET`.
MISSING: not verified here.
BLOCKED: LIVE.
RESEARCH_ONLY: n/a

==================================================

EXACTNESS / PROVENANCE:

EXACT: official weights and 429 header name.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only.

==================================================

OPEN QUESTIONS:

Global-site quota vs India-site quota if they differ (not stated in this dump).

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Rate Limits; changelog 18.10.2024, 01.06.25.
