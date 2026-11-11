TITLE: Cboe Volatility Index (VIX)

AUTHOR / ORGANIZATION: Cboe

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://www.cboe.com/tradable_products/vix/

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (product identity VERIFIED; full VIX white-paper algebra not transcribed)

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: RESEARCH_ONLY / FUTURE_SHADOW

==================================================

DEFINITION

30-day expected volatility of **S&P 500** from SPX options (variance-swap style). FRED daily close often **VIXCLS**.

Not Deribit DVOL. Not BTC ATM IV. Not a crypto implied-move formula (see `topics/IMPLIED_MOVE.md` row F).

Hours: Cboe/SPX options session + VIX futures (Cboe Futures) — not 24x7 crypto. Weekend VIX stale vs BTC.

Hypothesis: global risk-off / vol-of-vol sometimes coincides with crypto de-risking. Correlation unstable. No edge claimed.

V3.2: RESEARCH_ONLY. PROXY if anyone maps VIX→BTC vol.

SOURCE_NOTES: Update of `exchange_docs/CBOE/CBOE_VIX.md`. White paper PDF not stored.
