TITLE: Deribit Implied Volatility Fields

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.deribit.com/api-reference/market-data/public-ticker

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: vol regime, options intelligence

==================================================

WHY_RELEVANT_TO_V3_2:

Exchange-published IV vs V3.2 surface metrics. Displayed IV uses **forward** (support Inverse Options; see topics/DERIBIT_OPTIONS.md).

==================================================

KEY_CONCEPTS:

Ticker / order-book (options only):
- `mark_iv` — IV for mark price
- `bid_iv` — IV for best bid
- `ask_iv` — IV for best ask
- `underlying_price` — for IV calculations
- `interest_rate` — used in IV calculations

`public/get_book_summary_by_currency`: mark_iv present; **no bid_iv/ask_iv, no greeks** (verified in existing topic note).

DVOL 30-day index is a separate Deribit Insights product; V3.2 does not consume it unless wired later. See `exchange_docs/DERIBIT/DERIBIT_DVOL.md` and `topics/IMPLIED_MOVE.md`.

Smile / 25-delta skew / term structure: **not** native fields. Must be derived from a strike/expiry grid of mark_iv.

==================================================

RULES / FORMULAS:

ATM IV, 25d RR, implied move: **NOT_SOURCE_VERIFIED** as Deribit published formulas. Malz RR is in topics/DERIBIT_OPTIONS.md as derived.

==================================================

ASSUMPTIONS:

IV units are percent as typical on Deribit (example trade `iv: 45.91`) — confirm per method (ticker schema does not restate unit on mark_iv).

==================================================

FAILURE_MODES / LIMITATIONS:

Mixing mark_iv percent vs decimal. Using book-summary only → no bid/ask IV spread.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Do not use later-day IV as a feature at T.

==================================================

DATA REQUIREMENTS:

Option instrument tickers or book summary + underlying_price.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: options ingest of mark_iv via book summary path.
PARTIAL: bid/ask IV, full smile.
MISSING: 25d skew engine as official field.
BLOCKED: treating derived skew as exchange-native.
RESEARCH_ONLY: vol term structure features.

==================================================

EXACTNESS / PROVENANCE:

EXCHANGE-NATIVE: mark_iv, bid_iv, ask_iv.
DERIVED: ATM, skew, term structure.
PROXY: DVOL if used as 30d vol.
BLOCKED: none for native IV fields.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only.

==================================================

OPEN QUESTIONS:

Exact numeric unit of ticker `mark_iv` (percent vs decimal) — schema text does not state; trade example is 45.91.

==================================================

SOURCE_NOTES:

public/ticker, public/get_order_book, public/get_last_trades_by_instrument (`iv` on option trades).
