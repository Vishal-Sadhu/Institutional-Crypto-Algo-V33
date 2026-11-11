TITLE: Crypto Market Microstructure (venue-bound)

AUTHOR / ORGANIZATION: Venue docs (Delta, Deribit) + Cont/Kukanov/Stoikov OFI paper

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL:
- https://docs.delta.exchange/
- https://docs.deribit.com/
- OFI: https://arxiv.org/abs/1011.6402

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL + PRIMARY

RELEVANT_V3_2_PHASE: Phase 5/6; Phase 1B L2 (not started)

==================================================

WHY_RELEVANT_TO_V3_2:

BTC/ETH perps 24x7, inverse vs linear, funding, L2-only public books.

==================================================

KEY_CONCEPTS:

Delta `ob_l2` = 15 levels ~500 ms aggregated size — **not L3**. Deribit book = [price, amount], amount USD on inverse perp.

OFI event-level vs snapshot: see topics/OFI.md (RESEARCHED). Snapshot OFI is PROXY.

Microprice, queue, spoof-risk: need L3 or at least order IDs — **BLOCKED** on current public L2.

CVD: signed taker trades (Deribit `direction`).

==================================================

RULES / FORMULAS:

Use OFI.md for Cont formula. No invented crypto-specific OFI.

==================================================

ASSUMPTIONS:

V3.2 stores L2 and trades, not MBO.

==================================================

FAILURE_MODES / LIMITATIONS:

Equities HFT literature on FIFO queues applied to anonymous crypto L2.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Phase 6 left-edge buckets; no nearest-neighbor joins.

==================================================

DATA REQUIREMENTS:

L2 + trades + timestamps with documented units.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: raw L2/trades; some imbalance/CVD features (check exact vs proxy in feature_manifest).
PARTIAL: Cont event OFI.
MISSING: L3, spoof IDs.
BLOCKED: L3 claims.
RESEARCH_ONLY: Phase 1B.

==================================================

EXACTNESS / PROVENANCE:

EXACT: L2 levels persisted.
PROXY: snapshot OFI, tape CVD vs engines.

==================================================

IMPLEMENTATION IMPLICATIONS:

No Phase 1B.

==================================================

OPEN QUESTIONS:

Event vs snapshot path actually used in feature_builder for book features.

==================================================

SOURCE_NOTES:

DELTA_ORDERBOOK.md, DERIBIT_ORDERBOOK.md, OFI.md
