TITLE: Market Impact (Almgren–Chriss and limits)

AUTHOR / ORGANIZATION: Robert Almgren, Neil Chriss — “Optimal Execution of Portfolio Transactions,” *Journal of Risk* 3 (2000/2001). Temporary/permanent impact framework widely cited.

SOURCE_TYPE: PRIMARY_PAPER

OFFICIAL_URL / SOURCE_URL: SSRN commonly hosts related Almgren work (search “Optimal Execution of Portfolio Transactions”). Full PDF not fetched this session.

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY (citation verified; equations not transcribed from PDF here)

RELEVANT_V3_2_PHASE: execution intelligence (roadmap item 5); not Phase 11 metadata

==================================================

WHY_RELEVANT_TO_V3_2:

Execution cost ≠ signal_edge_curve. Impact/slippage needed before calling a curve P&L.

==================================================

KEY_CONCEPTS:

Permanent vs temporary impact; trajectory optimization vs arrival price. Crypto L2 perps differ from equities Almgren–Chriss assumptions (continuous trading, quadratic impact).

Implementation shortfall (Perold 1988 identity): paper portfolio vs executed portfolio; AC uses arrival-price IS as the cost object in secondary summaries. Perold PDF not fetched.

==================================================

RULES / FORMULAS:

Closed-form trajectory: see `research/papers/ALMGREN_CHRISS_EXECUTION.md` (PARTIAL; PDF not copied). Do not take η, γ, λ from blogs.

==================================================

ASSUMPTIONS:

Equity institutional execution; not Delta matching engine.

==================================================

FAILURE_MODES / LIMITATIONS:

Calibrating equity AC on BTCUSDT L2 15-level book.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Impact models using future volume/volatility leak if estimated inside the test window.

==================================================

DATA REQUIREMENTS:

Own fills, mid, depth, time. V3.2 PAPER fills if logged.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: PAPER order path exists; not AC optimizer.
PARTIAL: execution_engine vs impact model.
MISSING: Almgren–Chriss.
BLOCKED: labeling signal_edge_curve as P&L.
RESEARCH_ONLY: yes.

==================================================

EXACTNESS / PROVENANCE:

MODEL-DEPENDENT if implemented. PROXY: spread/bps heuristics.

==================================================

IMPLEMENTATION IMPLICATIONS:

No code.

==================================================

OPEN QUESTIONS:

Need legal PDF before any formula in production comments.

==================================================

SOURCE_NOTES:

Almgren & Chriss (2000). keywords: market impact, optimal execution, temporary impact, permanent impact
