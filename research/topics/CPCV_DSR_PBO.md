TITLE: CPCV, CSCV/PBO, DSR, multiple testing

AUTHOR / ORGANIZATION:
- DSR: David H. Bailey, Marcos López de Prado, *Journal of Portfolio Management* 40(5) 2014, 94–107. SSRN 2460551
- PBO / CSCV: Bailey, Borwein, López de Prado, Zhu, *Journal of Computational Finance* 2015. SSRN 2326253
- CPCV / purge-embargo CV: López de Prado, *Advances in Financial Machine Learning*, Wiley 2018 (book; not copied)
- Related: SSRN 2308682 “What to Look for in a Backtest”; SSRN 2606462 “Backtesting”

SOURCE_TYPE: PRIMARY_PAPER + BOOK_NOTE

OFFICIAL_URL / SOURCE_URL:
- https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551
- https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253
- https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY (abstracts verified); **full PDF bodies blocked** (SSRN Cloudflare). Book not excerpted.

RELEVANT_V3_2_PHASE: Phase 11 actual validation / ML later — **not implemented**

==================================================

WHY_RELEVANT_TO_V3_2:

Many Phase 6 features × 4 horizons × sampling choices = multiple testing. Narrow IC on one feature is not a strategy backtest. These methods apply when **selecting among trials**.

==================================================

SEPARATE THREE THINGS

1. **V3.2 causal purge (code):** `PURGE_MS = 62000` = max label horizon + settle. Not AFML’s empirical embargo. See `topics/PURGE_EMBARGO.md`.
2. **Purged K-fold / CPCV (AFML book):** combinatorial splits of time with **purge** of overlapping labels and optional **embargo**. Recipes **NOT_SOURCE_VERIFIED** (copyright / unread chapter).
3. **PBO via CSCV (2015 paper):** combinatorially **symmetric** cross-validation on a matrix of trial returns; PBO ≈ fraction of splits where the IS winner is below-median OOS. Abstract verified; algorithm details from PDF **NOT_SOURCE_VERIFIED** this session.

Do not equate CPCV with CSCV/PBO. Do not equate 62s with book purge length.

==================================================

DSR (abstract-backed)

DSR corrects Sharpe inflation from (i) selection under multiple testing and (ii) non-normal returns (JPM 2014 abstract). It is a **probability-style** correction related to Probabilistic Sharpe Ratio evaluated against the expected-max Sharpe of N trials — **exact equation NOT copied** (PDF blocked).

Requires an honest **N = number of trials including failures**. Using N=1 after searching 200 features understates inflation.

==================================================

PBO (abstract-backed)

Standard hold-out is unreliable for backtests (authors). CSCV estimates probability a backtest is overfit. **Need the full trial-return matrix**, not only the winner.

==================================================

MULTIPLE-TESTING RISK (operational)

- Searching 21 features × 4 horizons without correction inflates “significant IC.”
- Phase 11 metadata: `score_scope=FEATURE_LEVEL_ONLY`; IC success must not set `production_trading_ready`.
- Confirmatory 14-day span is a **history gate**, not a multiple-testing correction.

==================================================

RULES / FORMULAS:

DSR/PBO/CPCV closed forms: **NOT_SOURCE_VERIFIED** from primary PDF this session. Do not implement from blogs/GitHub as if they were the paper.

==================================================

ASSUMPTIONS:

SSRN abstracts accurately describe published papers. GitHub reimplementations are **SECONDARY** and may disagree with the paper.

==================================================

FAILURE_MODES / LIMITATIONS:

- Applying DSR to `signal_edge_curve` as if it were net P&L.
- N too small (only published winners).
- CPCV without purge still leaks overlapping 1s labels.
- Converting AFML textbook `embargo=0.01` (or similar) into 300s — **forbidden**.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

CV splits must still respect event time. Combinatorial reuse of the same crisis week can understate path dependence.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: separate purge vs embargo helpers; 14d INSUFFICIENT_HISTORY; no IID Sharpe on overlap.
MISSING: CPCV, CSCV/PBO, DSR code.
BLOCKED: production constants from unread book examples.
RESEARCH_ONLY: until PDFs retrieved legally and tests exist.

==================================================

IMPLEMENTATION IMPLICATIONS:

No code. Do not start Phase 1B.

==================================================

SOURCE_NOTES:

See also `research/topics/VALIDATION_SOURCE_VS_EMPIRICAL.md` (source-defined vs empirical; no V3.2 ℓ/L).
