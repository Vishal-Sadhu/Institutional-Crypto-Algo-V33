TITLE: Deribit DVOL (30-day implied volatility index)

AUTHOR / ORGANIZATION: Deribit Insights (exchange product note)

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://insights.deribit.com/exchange-updates/dvol-deribit-implied-volatility-index/

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (methodology outline verified; variance-swap strike algebra not fully extracted)

AUTHORITY_LEVEL: OFFICIAL (Insights whitepaper-style page, last updated 2023-03-20)

RELEVANT_V3_2_PHASE: vol regime research — **not wired**

==================================================

WHY_RELEVANT_TO_V3_2:

DVOL ≠ per-strike `mark_iv`. DVOL ≠ Cboe VIX. Do not substitute one for the other.

==================================================

KEY_CONCEPTS:

- 30-day **forward-looking annualized** IV from the Deribit BTC (and later ETH) option smile.
- Two expiries straddling 30 days (Expiry1 ≤30d, Expiry2 >30d; ignore instruments <1h old).
- Prices from bid/ask **depth** (defaults: 2 BTC depth, 5 levels); wide-spread fallbacks (1m VWAP trades, then mark 60–90s ago).
- Discard ITM calls/puts and |delta| < 5%.
- Variance-swap style variance per expiry, interpolate, square root → DVOL.Raw every 1s; **EMA period 240**.
- Parameters may change with 48h notice.

API (VERIFIED path): `public/get_volatility_index_data` — currency, start/end **ms**, resolution `1|60|3600|43200|1D`. Result candles `[timestamp_ms, open, high, low, close]`. Example close ~0.21 → likely **decimal**; confirm vs Insights “DVOL=90” percent scale before any join.

FUTURE_USE: OPTIONS_UPGRADE

==================================================

EXACTNESS / PROVENANCE:

EXCHANGE_NATIVE: DVOL as a published index / futures underlying (BTCDVOL).
MODEL_DEPENDENT: replicating DVOL from chain (many parameters).
PROXY: using ATM `mark_iv` as DVOL.
BLOCKED: treating DVOL as VIX.

==================================================

V3_2_MAPPING:

MISSING ingest. RESEARCH_ONLY.

==================================================

SOURCE_NOTES:

https://insights.deribit.com/exchange-updates/dvol-deribit-implied-volatility-index/
Related: Demystifying DVOL Futures (Insights). API subscribe name historically `deribit_volatility_index.*` — confirm live docs before wiring.
