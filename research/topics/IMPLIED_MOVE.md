TITLE: Implied move — conventions (no universal formula)

AUTHOR / ORGANIZATION: Multiple; Deribit Insights for DVOL rule-of-thumb only

SOURCE_TYPE: OFFICIAL_DOC + SECONDARY conventions labeled

OFFICIAL_URL / SOURCE_URL:
- DVOL: https://insights.deribit.com/exchange-updates/dvol-deribit-implied-volatility-index/
- Cboe VIX (equity analogue, not crypto): https://www.cboe.com/tradable_products/vix/

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL only for the DVOL daily-move **rule of thumb**; other rows are named conventions, not Deribit fields

RELEVANT_V3_2_PHASE: options intelligence — **not implemented as a single official metric**

==================================================

WHY_RELEVANT_TO_V3_2:

“Implied move” is used loosely (event days, expiry, 1-day). There is **no** Deribit ticker field `implied_move`. Mixing conventions looks like a signal change when it is a unit change.

==================================================

CONVENTIONS (pick one; do not blend)

| ID | Convention | Source | Horizon | Units | Assumptions | Class |
| --- | --- | --- | --- | --- | --- | --- |
| A | DVOL / 20 | Deribit Insights: “rough idea… divide by 20”; example DVOL=90 → 4.5% | ~1 **calendar day** | percent of BTC | Annualized DVOL is 30d variance-swap-style IV; 20 ≈ √400 not √365 | PROXY (Insights approximation) |
| B | DVOL / √365 | Same Insights page: “more precisely… square root of 365” | 1 calendar day | percent | 365-day year; log-vol scaling; DVOL already 30d annualized | MODEL_DEPENDENT on DVOL methodology |
| C | σ_ATM × √τ | Textbook 1-σ lognormal | τ in **years** (must state 365 vs 365.25 vs trading days) | percent of spot or forward | ATM definition; no smile; no drift | MODEL_DEPENDENT |
| D | ATM straddle mark | Market | to **that expiry** | coin or USD (state quoting) | Mid/mark not tradable; inverse coin ≠ USD | DERIVED from marks |
| E | 0.8 × ATM straddle | Common **event** heuristic (equity overlays) | event window | currency | 0.8 is **not** a theorem | PROXY — do not use as V3.2 law |
| F | VIX/√252 or VIX/16 | Equity folklore | 1 trading day | percent of SPX | VIX is SPX 30d variance; **not** BTC | BLOCKED as crypto native |

==================================================

RULES / FORMULAS:

Do **not** implement a V3.2 implied-move constant in this task.

DVOL methodology outline (Insights, 2023-03-20 update): two expiries around 30d, depth VWAP, discard ITM and |Δ|<5%, variance-swap interpolation, EMA 240 one-second raw prints. Full strike-contribution algebra on that page is **PARTIAL** (formulas truncated in fetch). Do not paste a Cboe VIX white-paper equation and call it DVOL.

==================================================

FAILURE_MODES:

- Using (A) and (B) interchangeably (~9% relative error: 20 vs 19.1).
- Mixing DVOL 30d with 0DTE ATM IV.
- Reporting coin straddle as USD percent.

==================================================

V3_2_MAPPING:

MISSING as a named feature. DVOL not consumed. RESEARCH_ONLY.

==================================================

SOURCE_NOTES:

Deribit Insights DVOL page. Local: `exchange_docs/DERIBIT/DERIBIT_DVOL.md`. keywords: implied move, DVOL, ATM straddle
