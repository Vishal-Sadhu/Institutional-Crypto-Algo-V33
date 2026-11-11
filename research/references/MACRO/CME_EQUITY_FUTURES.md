TITLE: CME E-mini S&P 500 and Nasdaq-100 futures (research clocks)

AUTHOR / ORGANIZATION: CME Group

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL:
- ES: https://www.cmegroup.com/markets/equities/sp/e-mini-sandp500.html
- NQ: https://www.cmegroup.com/markets/equities/nasdaq/e-mini-nasdaq-100.html
- Rulebook portal: https://www.cmegroup.com/rulebook.html

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (product URLs VERIFIED; Globex hours must be copied from the live product page before any clock)

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: RESEARCH_ONLY / FUTURE_SHADOW

==================================================

DEFINITION

- **ES**: E-mini S&P 500 futures (CME). Not the cash SPX print (FRED SP500 is daily cash).
- **NQ**: E-mini Nasdaq-100 futures.

Typical Globex pattern: CME marketing states **nearly 24-hour** access. Exact daily maintenance halt clock was **not** present on the fetched overview/contractSpecs HTML (2026-09-02) → hours remain **PARTIAL**. Confirm on the live CME contract specs table before any join clock.

FUTURE_USE: MACRO_SHADOW

Timestamp: exchange time (often CT). Frequency: tick/1s vs daily continuation — define roll (front vs ratio).

Holidays: CME calendar. Gap risk at halt ≠ crypto.

Correlation: equity-beta to BTC is **unstable** (2020 vs 2022 vs 2024). Lead/lag: ES often leads coin beta in US hours — **hypothesis**, not edge.

Staleness: using cash close as futures; using unadjusted rolls.

V3.2: MISSING. RESEARCH_ONLY. Not execution (Delta only).

SOURCE_NOTES: `exchange_docs/CME/CME_RULEBOOK.md` remains SOURCE_ONLY portal. Confirm hours on product pages before any shadow join.
