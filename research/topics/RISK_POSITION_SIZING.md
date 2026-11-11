TITLE: Position Sizing / Risk (research)

AUTHOR / ORGANIZATION: V3.2 risk/kill switch is code truth. Sizing literature (Kelly, volatility targeting) not copied.

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: research/library/3_Production_Coding_Library.md (fail-closed, kill switch)

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: PROJECT_RESEARCH

RELEVANT_V3_2_PHASE: Roadmap 7 — **not this task**

==================================================

WHY_RELEVANT_TO_V3_2:

Sizing is separate from feature IC. Narrow Phase 11 must not infer production_trading_ready from IC.

==================================================

KEY_CONCEPTS:

Kill switch / PAPER vs LIVE isolation. Correlation BTC/ETH. Leverage/liquidation on perps.

==================================================

RULES / FORMULAS:

Kelly/vol-target: **NOT_SOURCE_VERIFIED** here (no book transcription).

==================================================

ASSUMPTIONS:

LIVE remains disabled.

==================================================

FAILURE_MODES / LIMITATIONS:

Sizing from in-sample Sharpe on overlapping labels.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Volatility estimators using future realized vol.

==================================================

DATA REQUIREMENTS:

Equity, positions, venue margin — not in Phase 11 reports.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: risk/kill_switch, PAPER gates.
PARTIAL: institutional sizing.
MISSING: roadmap 7.
BLOCKED: LIVE capital.
RESEARCH_ONLY: Kelly.

==================================================

EXACTNESS / PROVENANCE:

n/a

==================================================

IMPLEMENTATION IMPLICATIONS:

No sizing code.

==================================================

OPEN QUESTIONS:

Current size function in execution/risk (inspect when that phase starts).

==================================================

SOURCE_NOTES:

config/execution_mode.py LIVE disabled. keywords: sizing, kill switch, PAPER LIVE isolation
