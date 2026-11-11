TITLE: Execution Slippage (research)

AUTHOR / ORGANIZATION: Venue: Delta official order + book docs. Impact literature: Almgren–Chriss (PARTIAL).

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL (venue) + SECONDARY (impact)

RELEVANT_V3_2_PHASE: execution refinement (roadmap 5)

==================================================

WHY_RELEVANT_TO_V3_2:

Slippage/fees/spread required before P&L claims. signal_edge_curve is NOT slippage-adjusted.

==================================================

KEY_CONCEPTS:

Implementation shortfall vs mid at T. Delta L2 15-level may not capture full size. post_only/TIF change fill probability.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED as a single official slippage equation.

==================================================

ASSUMPTIONS:

PAPER fills may not equal LIVE.

==================================================

FAILURE_MODES / LIMITATIONS:

Using Deribit book to estimate Delta slippage.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Must use book at or before send time, not post-fill book.

==================================================

DATA REQUIREMENTS:

Order send ts, mid, fills, fees. LIVE disabled so LIVE slippage unobserved.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: PAPER isolation; execution engine exists.
PARTIAL: measured slippage analytics.
MISSING: full fill simulator in Phase 11 reports.
BLOCKED: LIVE slippage sample.
RESEARCH_ONLY: until execution research phase.

==================================================

EXACTNESS / PROVENANCE:

PROXY: spread/2 as cost.

==================================================

IMPLEMENTATION IMPLICATIONS:

No code.

==================================================

OPEN QUESTIONS:

PAPER fill model vs Delta matching.

==================================================

SOURCE_NOTES:

DELTA_ORDER_EXECUTION.md, MARKET_IMPACT.md. keywords: slippage, implementation shortfall, spread
