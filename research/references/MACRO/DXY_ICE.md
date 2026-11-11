TITLE: ICE U.S. Dollar Index (DXY / USDX)

AUTHOR / ORGANIZATION: ICE Data Indices, LLC (administrator)

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL:
- Methodology PDF: https://www.ice.com/publicdocs/nyse/indices/ICE_FX_Indexes_Methodology.pdf (v3.0, valid 2018-04-02)
- Futures: https://www.ice.com/products/194/us-dollar-index-futures

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (weights and constant VERIFIED from ICE PDF; live tick license / hours PARTIAL)

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: FUTURE_SHADOW / RESEARCH_ONLY

==================================================

DEFINITION

Constant term **C = 50.14348112**. Weights (ICE methodology v3.0, 2018-04-02; stated held constant since inception): Euro 57.60%, JPY 13.60%, GBP 11.90%, CAD 9.10%, SEK 4.20%, CHF 3.60%. Geometric product of FX rates (foreign per USD) — use the PDF typesetting, not a blog.

**≠ FRED DTWEXBGS.** Mixing DXY and DTWEXBGS is a data bug.

Publication (methodology table): ~1 second during stated ICE windows (ET). Futures DX on ICE, ~21h (product page: Sun 6:00 PM ET open for Monday; weekday windows on product page — confirm before clocks).

==================================================

TIMESTAMP / LAG

Intraday DXY ≠ FRED daily Fed index. Crypto 24x7 vs ICE publication halt → **staleness** at weekends. Do not join a Monday 00:00 UTC BTC bar to Friday DXY close without stating lag.

==================================================

BTC/ETH HYPOTHESIS (not an edge)

USD strength sometimes coincides with risk-off and weaker BTC in **some** regimes; correlation is **unstable**. No predictive claim.

==================================================

V3.2: RESEARCH_ONLY / FUTURE_SHADOW. Not Batch-1.

FUTURE_USE: MACRO_SHADOW

SOURCE_NOTES: ICE methodology PDF. Do not use DTWEXBGS as “DXY”.
