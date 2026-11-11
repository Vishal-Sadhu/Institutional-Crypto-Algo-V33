TITLE: Optimal Execution of Portfolio Transactions (Almgren–Chriss)

AUTHOR / ORGANIZATION: Robert Almgren, Neil Chriss

SOURCE_TYPE: PRIMARY_PAPER

OFFICIAL_URL / SOURCE_URL:
- *Journal of Risk* 3(2) 5–39, Dec 2000 / published record 2001, doi:10.21314/jor.2001.041
- Related: Perold, “The Implementation Shortfall: Paper vs. Reality,” *JPM* 1988 (benchmark concept named in secondary summaries of AC)

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY (journal abstract); full PDF not fetched from publisher. Secondary lecture/wiki used only for **named assumptions**, marked below.

RELEVANT_V3_2_PHASE: execution intelligence (roadmap 5) — **do not implement**

==================================================

WHY_RELEVANT_TO_V3_2:

`signal_edge_curve` is not implementation shortfall. AC is the classic **risk vs impact** trajectory for liquidating a **known block** over a **finite horizon**.

==================================================

WHAT THE PAPER ADDRESSES (journal abstract)

Minimize a combination of **volatility risk** and **transaction costs** from **permanent** and **temporary** market impact. For a **simple linear cost model**, construct an **efficient frontier** of time-dependent liquidation strategies (min expected cost for given uncertainty). Optimal strategies via quadratic utility or VaR → **liquidity-adjusted VaR (L-VaR)**.

==================================================

KEY CONCEPTS (abstract-backed)

- Permanent impact: moves the mid in a way that persists (adverse to remaining inventory).
- Temporary impact: extra cost on the executed slice (spread/friction), not fully persistent.
- Trajectory: schedule of shares vs time, not a single market order.
- Risk/impact tradeoff: trade faster → more impact, less price-risk; slower → opposite.
- Arrival-price / implementation shortfall is the usual cost benchmark in this literature (Perold 1988 named in secondary AC summaries; Perold PDF not fetched).

==================================================

ASSUMPTIONS (paper abstract: linear cost model. Additional structure commonly attributed to AC in lectures — **PARTIAL / not PDF-verified here**)

Secondary sources state arithmetic Brownian mid, linear temporary/permanent impact, deterministic trajectory for the base model, serial correlation implying **dynamic** (not static) lists. Treat those as **unverified against PDF** until the Journal of Risk PDF is read.

==================================================

LIMITATIONS FOR CRYPTO / PERPS

- Model is **cash-equity block liquidation**, not 24x7 inverse perps with **funding** during the horizon.
- Delta public book is **L2 15 levels ~500 ms**, not a continuous supply curve; size in **contracts**.
- Mark vs last vs index: liquidation **mark_price** (Delta WS) ≠ AC mid.
- Funding, insurance funds, ADL, and discrete matching are outside linear AC.
- Calibrating η, γ from equities onto BTCUSDT is **PROXY / unsafe**.
- PAPER fills ≠ LIVE; LIVE disabled so no LIVE calibration sample.

==================================================

RULES / FORMULAS:

Closed-form sinh trajectory, η, γ, λ: **NOT_SOURCE_VERIFIED** from the 2000 PDF this session. Do not implement from blogs.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Calibrating impact on the **same** window used to evaluate the strategy leaks. Use only information known at send time.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: PAPER order path; not AC.
MISSING: impact model, IS accounting in Phase 11 reports.
BLOCKED: calling signal_edge_curve P&L.
RESEARCH_ONLY: this note.

==================================================

IMPLEMENTATION IMPLICATIONS:

No execution-code change.

==================================================

SOURCE_NOTES:

doi:10.21314/jor.2001.041 . Local: `topics/MARKET_IMPACT.md`, `topics/EXECUTION_SLIPPAGE.md`, `papers/PEROLD_1988_IMPLEMENTATION_SHORTFALL.md`. Secondary blogs (marketmaker.cc, etc.) are **not** the paper.
