TITLE: EUR/USD and USD/JPY (official FX prints)

AUTHOR / ORGANIZATION: Federal Reserve Board H.10 via FRED (daily NY noon cable); spot FX market is 24h OTC

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL:
- EUR: https://fred.stlouisfed.org/series/DEXUSEU (U.S. dollars to one euro)
- JPY: https://fred.stlouisfed.org/series/DEXJPUS (yen per USD)
- H.10: Board of Governors

ACCESS_DATE: 2026-09-02

STATUS: VERIFIED (series identity and units)

AUTHORITY_LEVEL: OFFICIAL (daily Fed; not tick FX)

RELEVANT_V3_2_PHASE: RESEARCH_ONLY / FUTURE_SHADOW

==================================================

DEFINITION / UNITS

- DEXUSEU: **USD per EUR** (not EURUSD ticker convention if you invert).
- DEXJPUS: **JPY per USD**.
- Frequency: **daily**, noon NY buying rates (H.10 notes). Not 24x7.

Market hours: OTC FX ~24h weekdays; FRED print is **one** snapshot. Holidays: missing days, not zeros.

Lag: using Tuesday’s H.10 as if known at Monday 15:00 UTC = lookahead/stale. ALFRED vintages if revisions matter (FX spots rarely revise like GDP).

Correlation instability: USDJPY often rates-driven; EURUSD macro/Europe risk. BTC hypothesis: USD liquidity / risk-off — **not** a trading signal.

V3.2: MISSING runtime. RESEARCH_ONLY.

SOURCE_NOTES: FRED DEXUSEU, DEXJPUS. Intraday research would need a licensed FX feed — not FRED.
