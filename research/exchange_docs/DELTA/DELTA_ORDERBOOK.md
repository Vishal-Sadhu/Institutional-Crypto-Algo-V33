TITLE: Delta L2 Orderbook (REST + WS)

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: Phase 5/6 L2 features, Phase 1B (not started), OFI research

==================================================

WHY_RELEVANT_TO_V3_2:

L2 is the only documented depth. OFI/microprice/queue claims must not assume L3.

==================================================

KEY_CONCEPTS:

REST: `GET /v2/l2orderbook/{symbol}` query `depth` = levels each side.

Sample result: `buy[]` / `sell[]` with `price` (string), `size` (int contracts), `depth` (string); `last_updated_at` **1654589595784000** (µs).

WS:
- `ob_l2`: top 15 levels, ~500 ms, compact `a`/`b` arrays `[price, size]`.
- `ob_updates`: full book.
- `ob_l1`: top of book only.

No order IDs, no queue position, no hidden liquidity.

==================================================

RULES / FORMULAS:

Cont OFI needs **event-level** quote transitions. Snapshot `ob_l2` at 500 ms is **not** the Cont event clock. Snapshot OFI is a **proxy**. Formula: see `topics/OFI.md`. Do not apply Cont \(e_n\) to 500 ms snapshots as if they were event-level.

==================================================

ASSUMPTIONS:

Size is contracts as documented in WS sample comments.

==================================================

FAILURE_MODES / LIMITATIONS:

- Spoofing detection without order IDs.
- Stale book if max-interval 10 s with unchanged data.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Join features on left-edge buckets; do not asof-forward. Late book vs watermark: Phase 6 late-tolerance exists; no invented emit_ts.

==================================================

DATA REQUIREMENTS:

REST L2 or WS `ob_l2`/`ob_updates`. Sequencing: `ts`/`last_updated_at`.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Delta book ingest in adapter/raw store (L2).
PARTIAL: Cont-style OFI (topic RESEARCHED; production exactness depends on event vs snapshot path).
MISSING: L3.
BLOCKED: L3 claims.
RESEARCH_ONLY: Phase 1B L2 features.

==================================================

EXACTNESS / PROVENANCE:

EXACT: L2 aggregated levels.
PROXY: snapshot OFI vs Cont event OFI.

==================================================

IMPLEMENTATION IMPLICATIONS:

Phase 1B not started. Keep L2 vs L3 distinction in any future feature.

==================================================

OPEN QUESTIONS:

Does adapter use `ob_l2` or REST poll? Confirm before OFI implementation.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Orderbook GET /l2orderbook; WS ob_l2/ob_updates/ob_l1.
