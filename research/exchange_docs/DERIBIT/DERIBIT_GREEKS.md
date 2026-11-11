TITLE: Deribit public/ticker — Greeks, IV, funding, OI

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/api-reference/market-data/public-ticker

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: options intelligence, perp confirmation

==================================================

WHY_RELEVANT_TO_V3_2:

Single-instrument snapshot used (via ccxt) for perp ticker and option greeks/IV.

==================================================

KEY_CONCEPTS:

Method: `public/ticker` param `instrument_name`.

**Always (required):** instrument_name, timestamp (ms), state, stats, open_interest, index_price, best bid/ask price+amount, min/max_price, mark_price, last_price, estimated_delivery_price.

**Perp extras:** `funding_8h`, `current_funding`, `interest_value`.

**Options extras:** `underlying_price`, `underlying_index`, `interest_rate`, `bid_iv`, `ask_iv`, `mark_iv`, `greeks.{delta,gamma,vega,theta,rho}`.

OI units: perpetual/inverse futures **USD**; options and linear futures **base coin**.

Greeks: **no vanna, no charm**. Delta on ticker = **Black Scholes Delta**. Account DeltaTotal uses **Net Transaction Delta** = BS delta − mark price of options. Theta = min(1-day theta, lifetime theta). Gamma/vega/rho = standard BS without adjustments. Settlement: delta decay last 30 minutes (support article).

==================================================

RULES / FORMULAS:

NTD (official): Net Transaction Delta = Black Scholes Delta − Mark Price of Options.

GEX / gamma flip: **not** Deribit fields.

==================================================

ASSUMPTIONS:

`mark_iv` is exchange-published IV for mark, not V3.2 recomputed IV.

==================================================

FAILURE_MODES / LIMITATIONS:

Using ticker delta as USD PnL hedge without NTD/equity adjustment (Deribit warns). Treating missing greeks on perps as zero.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

IV/greeks at time t use then-current forward/mark. Do not attach later settlement IV to past T.

==================================================

DATA REQUIREMENTS:

`instrument_name`. For chain, prefer `get_book_summary_by_currency` (no greeks/bid_iv per existing V3.2 topic note).

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: ticker parse; options via book summary (greeks often **absent** on that path).
PARTIAL: per-strike greeks if only book summary used.
MISSING: vanna/charm engines historically.
BLOCKED: exact Batch-1 GEX reconstruction.
RESEARCH_ONLY: smile/25d skew from mark_iv grid.

==================================================

EXACTNESS / PROVENANCE:

DERIBIT_NATIVE: delta,gamma,vega,theta,rho, mark_iv, bid_iv, ask_iv.
DERIVED: skew, term structure, implied move.
PROXY: book-summary IV without bid/ask IV.
BLOCKED: GEX, dealer GEX, vanna, charm, flip.

==================================================

IMPLEMENTATION IMPLICATIONS:

Keep classification map in `validation/classify.py`. No code change.

==================================================

OPEN QUESTIONS:

Whether adapter stores ticker greeks or only book-summary rows.

==================================================

SOURCE_NOTES:

https://docs.deribit.com/api-reference/market-data/public-ticker
Support: Delta decay during settlement.
Cross-ref: `research/topics/DERIBIT_OPTIONS.md`
