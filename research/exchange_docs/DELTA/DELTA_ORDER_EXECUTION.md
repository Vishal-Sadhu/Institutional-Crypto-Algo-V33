TITLE: Delta Order Execution (REST)

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: execution engine, PAPER/LIVE isolation

==================================================

WHY_RELEVANT_TO_V3_2:

**Only approved execution venue.** Overrides IBKR TWS and generic OMS books for order semantics.

==================================================

KEY_CONCEPTS:

`POST /v2/orders` (docs: `POST /orders` under v2). Auth headers: `api-key`, `signature`, `timestamp`.

Body fields (official example): `product_id`, `product_symbol`, `limit_price` (string), `size`, `side` (`buy`/`sell`), `order_type` (`limit_order`, …), stop/bracket fields, `time_in_force` (`gtc`, …), `post_only`, `reduce_only`, `client_order_id` (**max length 32**, changelog 08.10.25).

Also: cancel, edit, get active orders, bracket place/edit.

`limit_price` ≤ 0 rejected (15.04.26). FOK removed (01.05.2024).

Stop trigger methods: `mark_price` / `last_traded_price` / `spot_price`.

Weight 5 per place/edit/delete; product 500 ops/s.

PAPER: V3.2 must not call this on production. LIVE disabled.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED for fee/slippage model. Execution simulation ≠ signal_edge_curve.

==================================================

ASSUMPTIONS:

Orders require numeric product_id as documented.

==================================================

FAILURE_MODES / LIMITATIONS:

- Sending LIVE orders without confirmation token.
- Wrong product_id vs symbol.
- MMP/post_only rejects.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Fill timestamps vs decision `T`. Do not use future fills as features.

==================================================

DATA REQUIREMENTS:

Authenticated REST. User-Agent. Clock for signature timestamp.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: `delta_adapter` order path gated by `ExecutionMode.PAPER`; kill switch.
PARTIAL: full TIF/post_only matrix vs live OMS.
MISSING: LIVE.
BLOCKED: LIVE until roadmap gates 12–14.
RESEARCH_ONLY: n/a

==================================================

EXACTNESS / PROVENANCE:

EXACT: official order fields.
PROXY: IBKR notes — not applicable to Delta.

==================================================

IMPLEMENTATION IMPLICATIONS:

No trading-code change. IBKR docs remain non-venue.

==================================================

OPEN QUESTIONS:

Exact enum of `order_type` / `time_in_force` currently used by V3.2 PAPER mapper.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Place/Cancel/Edit Order; changelog 15.04.26, 08.10.25, 01.05.2024.
