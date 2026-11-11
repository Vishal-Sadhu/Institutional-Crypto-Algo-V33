TITLE: Stop / Exit Management (research)

AUTHOR / ORGANIZATION: V3.2 execution/risk code is source of current behavior. Books (e.g. Chan) are not venue docs.

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: n/a (inspect execution/risk). Delta stop_trigger_method: mark_price | last_traded_price | spot_price

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL (Delta triggers) + PROJECT_RESEARCH

RELEVANT_V3_2_PHASE: Roadmap 6 — **not this task**

==================================================

WHY_RELEVANT_TO_V3_2:

Stops interact with mark vs last vs spot. Crypto wicks vs mark stops.

==================================================

KEY_CONCEPTS:

Delta official stop triggers listed on Place Order. Trailing `trail_amount` in order example.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED for “optimal stop.” Do not invent ATR multiples as research law.

==================================================

ASSUMPTIONS:

LIVE disabled; PAPER stop behavior may differ from matching engine.

==================================================

FAILURE_MODES / LIMITATIONS:

Stop hunting narratives without fill data.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Stop placed using future MAE from labels is leakage.

==================================================

DATA REQUIREMENTS:

Path labels (MAE/MFE) are Y only — cannot be used as X.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: some stop/risk code (do not rewrite here).
PARTIAL: research vs production stop policy.
MISSING: roadmap 6 refinement.
BLOCKED: using Phase 7 MAE as a trading feature.
RESEARCH_ONLY: dynamic trailing.

==================================================

EXACTNESS / PROVENANCE:

EXACT: Delta trigger enum.
PROXY: label MAE as stop research.

==================================================

IMPLEMENTATION IMPLICATIONS:

No stop-logic changes.

==================================================

OPEN QUESTIONS:

Which trigger V3.2 actually sends.

==================================================

SOURCE_NOTES:

DELTA_ORDER_EXECUTION.md. keywords: stop, trailing, mark_price trigger, MAE leakage
