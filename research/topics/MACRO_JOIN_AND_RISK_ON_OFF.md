TITLE: Macro join risks and risk-on/off composite (closure)

AUTHOR / ORGANIZATION: ICE / FRED / CME / Cboe / STOXX (existing asset notes)

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: `references/MACRO/*`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL per-asset; composite is **not** official

FUTURE_USE: MACRO_SHADOW

==================================================

DXY SOURCE TRUTH (hardened)

ICE U.S. Dollar Index, administrator ICE Data Indices. Geometric basket, constant **C = 50.14348112**. Weights (**ICE methodology v3.0, 2018-04-02**, held constant since 1973 per that PDF): EUR 57.60%, JPY 13.60%, GBP 11.90%, CAD 9.10%, SEK 4.20%, CHF 3.60%. **≠ FRED DTWEXBGS.** Formula on PDF is typeset poorly in extract (`Index = C * Π rate^weight`); use ICE PDF not a blog rewrite. Hours: methodology 1s in ET windows; futures DX ~21h (product page). **VERIFIED weights/constant; PARTIAL** live tick license.

==================================================

SESSION / HOLIDAY / FREQUENCY / STALE JOIN

| Issue | Rule |
| --- | --- |
| Hours | Crypto 24x7 vs US/EU cash vs CME “nearly 24h” with **maintenance halt** (exact halt **PARTIAL** — marketing page did not emit a clock table) |
| Holidays | Missing FRED/H.15 day ≠ 0 return |
| Frequency | Daily H.10/H.15 vs 1s labels: last **known** print only |
| Timezone | Convert to UTC; NY noon ≠ 12:00 UTC |
| Stale join | Feature at T may use print with `release_ts ≤ T` only. Next-day H.15 revision: ALFRED if used |
| Lead/lag | ES often co-moves with BTC in US hours — **hypothesis**. Never use future ES tick. Correlation **unstable** across 2020/2022/2024 — do not claim edge |
| Units | DEXUSEU is USD per EUR; invert if you need EURUSD |

EURUSD/USDJPY daily Fed: **VERIFIED** series. ES/NQ: CME product **VERIFIED** identity; hours **PARTIAL**. VIX **PARTIAL** (white paper unread). Yields **VERIFIED** FRED IDs. WTI EIA **VERIFIED** identity. Gold series continuity **PARTIAL**.

==================================================

RISK-ON / RISK-OFF COMPOSITE

**NOT** an official index. If MACRO_SHADOW later needs a composite, it is **MODEL_DEPENDENT / DERIVED**:

1. State members (example only, **not a V3.2 default**): ES, NQ, DXY (inverse), VIX (inverse), T10Y2Y, gold — each z-scored on a **causal** rolling window.
2. Equal weight vs PCA: PCA fit on full sample = leakage.
3. Sign convention documented.
4. Still RESEARCH_ONLY; correlation to BTC/ETH must be re-estimated OOS.

Until specified and tested: status **PARTIAL** (design), **NOT_APPLICABLE** as a native ticker.

Copper/NG/Nikkei/HSI: **NOT_APPLICABLE** to first shadow join (optional skipped).

==================================================

SOURCE_NOTES:

ICE FX Indexes Methodology PDF. CME ES page: “nearly 24-hour access.” No signal claimed.
