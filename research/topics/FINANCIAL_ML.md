TITLE: Financial ML (leakage, CPCV, DSR/PBO) — index note

AUTHOR / ORGANIZATION: López de Prado AFML (Wiley 2018) and related papers (DSR, PBO). Not implemented as V3.2 ML.

SOURCE_TYPE: BOOK_NOTE

OFFICIAL_URL / SOURCE_URL: https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY (book identity); internals not copied

RELEVANT_V3_2_PHASE: Roadmap 8 ML Challenger — **not started**

==================================================

WHY_RELEVANT_TO_V3_2:

Phase 11 is **narrow feature-level IC**, not ML. Leakage rules still apply to any future model.

==================================================

KEY_CONCEPTS:

Leakage: labels overlapping features; standardization using full sample; purged k-fold; combinatorial purged CV (CPCV); deflated Sharpe (DSR); probability of backtest overfitting (PBO). Book recipes **not reproduced**.

V3.2 already: causal joins, missing-no-fill, 14-day confirmatory span, no HAC.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED from book text. Do not invent DSR formula here.

==================================================

ASSUMPTIONS:

ML remains shadow until OOS validation (README).

==================================================

FAILURE_MODES / LIMITATIONS:

Multiple testing across 21 Phase 6 features without correction.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Same as PURGE_EMBARGO.md

==================================================

DATA REQUIREMENTS:

Phase 5/6/7 stores. Cannot reconstruct full Batch-1 scorer.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: narrow Phase 11 validation package.
PARTIAL: this research.
MISSING: ML challenger, CPCV, DSR, PBO, walk-forward, block bootstrap code.
BLOCKED: promoting features from in-sample IC.
RESEARCH_ONLY: ML.

==================================================

EXACTNESS / PROVENANCE:

FEATURE_LEVEL_ONLY ≠ FULL_BATCH1.

==================================================

IMPLEMENTATION IMPLICATIONS:

No ML code this task.

==================================================

OPEN QUESTIONS:

Which AFML chapters will be legally excerpted later.

==================================================

SOURCE_NOTES:

Wiley AFML listing. Structured methods: `research/topics/CPCV_DSR_PBO.md`, `research/papers/BAILEY_LOPEZDEPRADO_DSR_2014.md`, `research/papers/BAILEY_PBO_CSCV_2015.md`. Execution impact is not ML: `research/papers/ALMGREN_CHRISS_EXECUTION.md`.
keywords: CPCV, DSR, PBO, leakage, AFML
