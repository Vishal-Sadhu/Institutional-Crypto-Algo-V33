TITLE: Macro / cross-asset shadow map (no signals)

AUTHOR / ORGANIZATION: ICE, Fed/FRED, STOXX, CME, Cboe, EIA

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: see per-asset notes under `references/MACRO/`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: mixed OFFICIAL pointers

RELEVANT_V3_2_PHASE: RESEARCH_ONLY / FUTURE_SHADOW — **not scoring**

==================================================

SHARED PITFALLS

- Timestamp: US/EU session vs crypto UTC 24x7.
- Frequency: daily official vs 1s labels.
- Holidays / halts: missing ≠ zero return.
- Revisions: prefer ALFRED for revised macros (GDP, not usually H.10 FX).
- Correlation instability: rolling β to BTC/ETH is not an edge.
- Lead/lag: never use a print with `release_ts > T`.
- DXY ≠ Fed DTWEXBGS.
- VIX ≠ DVOL ≠ mark_iv.
- Risk-on/risk-off: **not** an official ticker; if used later, DERIVED basket with stated members — still RESEARCH_ONLY.

==================================================

ASSET INDEX

| Asset | Local note | Research status | V3.2 |
| --- | --- | --- | --- |
| DXY | `DXY_ICE.md` | PARTIAL | RESEARCH_ONLY |
| EUR/USD, USD/JPY | `FX_EURUSD_USDJPY.md` | VERIFIED daily Fed | RESEARCH_ONLY |
| DAX, EURO STOXX 50 | `EQUITY_INDEX_EUROPE.md` | PARTIAL | RESEARCH_ONLY |
| ES, NQ futures | `CME_EQUITY_FUTURES.md` | PARTIAL (hours TBD) | RESEARCH_ONLY |
| VIX | `CBOE_VIX.md` | PARTIAL | RESEARCH_ONLY |
| 2Y, 10Y, T10Y2Y | `US_TREASURY_YIELDS.md` | VERIFIED FRED IDs | RESEARCH_ONLY |
| WTI, gold | `COMMODITIES_OIL_GOLD.md` | PARTIAL | RESEARCH_ONLY |
| Risk-on/off | this file | NOT_RESEARCHED as a single source | RESEARCH_ONLY |
| Copper, NG, Nikkei, HSI | — | NOT_RESEARCHED (optional, skipped) | — |

No predictive edge claimed. No macro trading signal in this task.

==================================================

SOURCE_NOTES:

FRED portal: `references/MACRO/FRED.md`. Venue policy unchanged.
