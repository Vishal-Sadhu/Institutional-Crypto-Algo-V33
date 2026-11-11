TITLE: Perps basis, expiry structure, ratios, OI acceleration (closure)

AUTHOR / ORGANIZATION: Delta + Deribit official docs (existing FUNDING / PRODUCTS notes)

SOURCE_TYPE: OFFICIAL_DOC + PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/ ; Deribit ticker `mark_price`, `index_price`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL for premium components; BLOCKED for public long/short ratio

FUTURE_USE: SCORING_UPGRADE / EXECUTION_REFINEMENT

==================================================

BASIS / PREMIUM / PERP–SPOT (source-defined)

Deribit (docs): \(\mathrm{Premium}=(M-I)/I\) with mark \(M\), index \(I\). Instant `current_funding` related to that premium (book_summary). Delta: same structure in funding guide (\(P_t=(M_t-I_t)/I_t\)); TWAP then clamp — `FUNDING_PERPS.md`.

**Perp–spot spread:** if spot \(S\) ≠ index \(I\), report both \((M-I)/I\) and \((M-S)/S\) and **do not mix**. Index composition lag is a staleness risk.

**Contango / backwardation:** classical language is **dated futures vs spot** (\(F>S\) contango). Perps are **not** a futures curve; premium sign is the analogue, not the same object. Dated Delta `contract_types=futures` exist (`DELTA_PRODUCTS_PERPS.md`) but V3.2 execution is perp — MISSING as trading target.

==================================================

EXPIRY STRUCTURE

- Perp: no expiry; 8h funding (venue-specific).
- Dated futures: `contract_types=futures`; filter tickers by `expiry_date`.
- Options: Deribit 08:00 UTC; chain via instruments `expiration_timestamp` ms.
- Curve: sort dated marks vs index by tenor. Sparse crypto listings → PARTIAL.

==================================================

LONG/SHORT RATIO

**Public market L/S:** not in Delta ticker schema dump (no `long_short` / `ls_ratio` in official docs search 2026-09-02). **BLOCKED** as exchange-native public field.

**Account vs position:**

| Object | Native? | Meaning |
| --- | --- | --- |
| Account position `size` sign | private REST positions | **this account** long/short, not market |
| Top-trader L/S (other CEXs) | not Delta-documented here | NOT_APPLICABLE to Delta execution unless a future official field |
| OI | public | two-sided; **cannot** split long vs short |

Do not proxy Binance global L/S onto Delta. RESEARCH_ONLY crowding via OI/funding **without** calling it L/S.

==================================================

OI ACCELERATION

Not a venue formula. Derived: \(\Delta \mathrm{OI}\), \(\Delta^2 \mathrm{OI}\) on a stated clock (1s vs 1m candles `OI:symbol`). Sampling choice is **empirical**. Lookahead if using a bar that closes after T. Units: Delta `oi` vs `oi_value_usd` vs Deribit USD (perp) / coin (option).

==================================================

LIQUIDATION CASCADE

See `LIQUIDATION_INTELLIGENCE.md`. No cascade field. Inferring cascade from OI drop = PROXY. Limitations: private liq, ccxt timestamp UNRESOLVED, frozen score 50.

==================================================

SOURCE_NOTES:

Delta docs dump: contract_types perpetual_futures | futures | options. No public L/S endpoint found.
