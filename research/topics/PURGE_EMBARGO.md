TITLE: Purging and Embargo (validation)

AUTHOR / ORGANIZATION: Primary literature: Marcos López de Prado, *Advances in Financial Machine Learning*, Wiley (2018), ch. on purged CV. V3.2 causal baseline is Phase 7, not that book.

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL:
- Publisher: https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086
- Topic placeholder was empty; this note distinguishes **book method** vs **V3.2 code**

PUBLICATION_DATE: AFML 2018 (book). V3.2 purge constant from label_manifest.

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY (book, not fully excerpted) + PROJECT_RESEARCH (code)

RELEVANT_V3_2_PHASE: Phase 11 statistical validation (framework done; HAC still deferred)

==================================================

WHY_RELEVANT_TO_V3_2:

Overlapping 1s labels (5/15/30/60s horizons) leak if train/test splits ignore label span. Phase 11 keeps purge and embargo **separate**.

==================================================

KEY_CONCEPTS:

**AFML (public description, not a copied chapter):** when a label depends on a future path of length h, observations whose paths overlap a test fold must be **purged** from training; an extra **embargo** gap after test can reduce serial leakage. Exact AFML algorithms/figures: **not copied** (copyright). Status of book internals: SOURCE_ONLY/PARTIAL.

**V3.2 code (implementation truth):**
- Horizons 5/15/30/60s; SETTLE_MS=2000; FINALIZE_DELAY_MS=62000
- PURGE_MS = 62000 = max horizon + settle (causal path completion / all-horizon persist), **not** an AFML-estimated constant
- DEFAULT embargo = 0; 300_000 ms = optional sensitivity, **not empirical 238s/300s**
- Confirmatory sampling: stride = horizon (non-overlapping)
- Do not merge embargo into purge

==================================================

RULES / FORMULAS:

V3.2:
path_complete_at(T,h) = T + h + 2000
purge_until(T) = T + 62000
embargo_until(T, e) = T + e

AFML numerical recipes: **NOT_SOURCE_VERIFIED** (book not reproduced).

==================================================

ASSUMPTIONS:

Labels are Y only; no X from future path.

==================================================

FAILURE_MODES / LIMITATIONS:

Calling 62s “López de Prado purge.” Using overlapping 1s IID Sharpe. HAC still NOT implemented.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Join feature bucket ending at/before T. Missing → exclude. No ffill.

==================================================

DATA REQUIREMENTS:

Phase 6 snapshots + Phase 7 labels with status OK.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: validation/semantics.py PURGE_MS, embargo helpers, metadata embargo_policy.
PARTIAL: AFML combinatorial purged CV (CPCV) not implemented.
MISSING: CPCV, walk-forward engine as production.
BLOCKED: inventing 238s empirical embargo.
RESEARCH_ONLY: 300s sensitivity.

==================================================

EXACTNESS / PROVENANCE:

EXACT: 62s from Phase 7 finalize.
PROXY: treating AFML default embargo as V3.2 law.
BLOCKED: HAC lag.

==================================================

IMPLEMENTATION IMPLICATIONS:

Do not convert research methods into production constants. No code in this task.

==================================================

OPEN QUESTIONS:

Empirically chosen embargo for crypto 1s labels — not computed.

Related methods (DSR, PBO/CSCV, CPCV) live in `research/topics/CPCV_DSR_PBO.md`. They are **not** substitutes for `PURGE_MS=62000`.

Walk-forward / bootstrap: `research/topics/WALK_FORWARD_VALIDATION.md`, `research/topics/BLOCK_BOOTSTRAP.md`. No production windows.

==================================================

SOURCE_NOTES:

Wiley AFML page. Code: labels/label_manifest.py FINALIZE_DELAY_MS; validation/semantics.py
keywords: purge, embargo, CPCV, overlapping labels, Phase 11
