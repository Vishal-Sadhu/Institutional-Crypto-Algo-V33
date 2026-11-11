TITLE: Options surface / positioning — native vs derived classification

AUTHOR / ORGANIZATION: Deribit official API + support; methodology literature cited per row

SOURCE_TYPE: OFFICIAL_DOC + PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL:
- https://docs.deribit.com/api-reference/market-data/public-ticker
- https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency
- Inverse / settlement / delta-decay: see `topics/DERIBIT_OPTIONS.md` (do not duplicate)

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (classification VERIFIED against API; GEX/RR formulas live in the existing topic note)

AUTHORITY_LEVEL: OFFICIAL for listed fields; MODEL_DEPENDENT for GEX/vanna/charm

RELEVANT_V3_2_PHASE: options intelligence; scoring GEX engines exist but are **not** Deribit-native

==================================================

WHY_RELEVANT_TO_V3_2:

Phase 4 / confirmation. Do not treat derived dealer metrics as `public/ticker` fields. Do not overwrite `topics/DERIBIT_OPTIONS.md`.

==================================================

CLASSIFICATION TABLE

Class meanings: EXCHANGE_NATIVE = Deribit publishes the field. DERIVED = aggregation of native fields with no extra pricing model. MODEL_DEPENDENT = needs a pricing/GEX/Greek model beyond the field. PROXY = different ATM/Δ/horizon than the named concept. BLOCKED = cannot reconstruct EXACT from V3.2 stores or not published.

| Concept | Class | Deribit source | Notes |
| --- | --- | --- | --- |
| Per-instrument `mark_iv` / `bid_iv` / `ask_iv` | EXCHANGE_NATIVE | ticker; book_summary has `mark_iv` only | `bid_iv`/`ask_iv` **not** on book_summary |
| `greeks.{delta,gamma,vega,theta,rho}` | EXCHANGE_NATIVE | ticker / order book | **Absent** on `get_book_summary_by_currency`. Delta = **BS delta**, not NTD |
| Forward used in IV | EXCHANGE_NATIVE input | `underlying_price`, `interest_rate` | Displayed IV uses **Black with F** (support Inverse Options) |
| ATM IV | DERIVED / PROXY | none | No ATM field. Must define ATM (nearest strike, 50Δ, 45–55Δ, 3 nearest calls). V3.2 feature ≠ GEX ATM — see topic note |
| IV smile (σ vs K, one T) | DERIVED | grid of `mark_iv` | Same snapshot, same expiry |
| IV term structure (σ_ATM vs T) | DERIVED | ATM per expiry | Not DVOL |
| 25-delta skew / RR | MODEL_DEPENDENT / PROXY | none | Malz RR needs solved 25Δ strikes. Deribit does **not** publish RR. V3.2 20–30Δ mixed-expiry band = PROXY |
| Implied move | MODEL_DEPENDENT | none (except DVOL Insights rule-of-thumb) | **No universal formula** — `topics/IMPLIED_MOVE.md` |
| Put/call ratio (volume) | DERIVED | `stats.volume` or book_summary `volume` by call vs put | Not a published PCR index |
| Put/call ratio (OI) | DERIVED | `open_interest` by call vs put | Two-sided OI; not “sentiment native” |
| OI by strike | DERIVED | per-instrument `open_interest` | Native is **per instrument**; grouping by K is derived |
| OI by expiry | DERIVED | group by `expiration_timestamp` | |
| OI concentration | DERIVED | share of OI or \|GEX\| in top N | N is a research choice, not venue |
| Expiry concentration / pinning | MODEL_DEPENDENT / PROXY | none | Pinning is a **hypothesis** (max-OI / max-GEX strike). Not a field |
| Delta positioning (account NTD) | EXCHANGE_NATIVE (private) | account DeltaTotal / NTD formula on ticker docs | **Not** public chain positioning |
| Chain delta / dealer delta | MODEL_DEPENDENT / BLOCKED as native | none | Needs dealer vs customer split — **not published** |
| Forward-based first-order Greeks | EXCHANGE_NATIVE on ticker; MODEL_DEPENDENT if recomputed | ticker greeks = “standard BS without smile adj.” | V3.2 analytic Greeks on **spot**, r=0 = PROXY vs venue F |
| GEX | MODEL_DEPENDENT / BLOCKED as native | none | Heuristic in `topics/DERIBIT_OPTIONS.md`. Dealer-short is an **assumption** |
| Gamma flip | MODEL_DEPENDENT / BLOCKED as native | none | Cumulative GEX zero-cross; no field |
| Vanna | MODEL_DEPENDENT / BLOCKED as native | none | Haug DdeltaDvol; not in `greeks` object |
| Charm | MODEL_DEPENDENT / BLOCKED as native | none | Haug DdeltaDtime; not in `greeks` object |
| Dealer positioning | BLOCKED as native | none | OI is two-sided. No dealer book |
| DVOL 30d index | EXCHANGE_NATIVE (separate product) | Insights + vol-index subscribe | Not `mark_iv`. V3.2 does not consume unless wired |

==================================================

FORWARD-BASED GREEKS (official)

Ticker: IV uses `underlying_price` + `interest_rate`. Greeks: standard BS, **no smile adjustment**. Theta = min(1-day, lifetime). Settlement: last 30 min **delta decay** (support article). NTD = BS delta − option mark (coin).

Recomputing Black-76 on F matches venue **vol-order** convention better than spot BS. That is still MODEL_DEPENDENT relative to stored ticker greeks.

==================================================

DEALER-POSITIONING ASSUMPTIONS (not facts)

Typical GEX sign (negative call GEX, positive put GEX) assumes **dealers short retail**. Deribit does not identify the long side. If dealers are long, signs invert. Treat as MODEL_DEPENDENT assumption.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: book_summary ingest; live GEX/vanna/charm **engines** (model-dependent).
PARTIAL: ticker greeks often unused on the book-summary path.
MISSING: solved 25Δ RR; DVOL ingest; public PCR.
BLOCKED: exact historical GEX from Phase 5/6/7; native dealer GEX.
RESEARCH_ONLY: pinning, PCR, smile fit.

==================================================

IMPLEMENTATION IMPLICATIONS:

No trading-code change. Classification must match `validation/classify.py` (GEX/vanna/charm BLOCKED as EXACT reconstruct).

==================================================

SOURCE_NOTES:

Do not copy long inverse/GEX algebra here — `topics/DERIBIT_OPTIONS.md` remains the formula note. DVOL: `exchange_docs/DERIBIT/DERIBIT_DVOL.md`. Implied move: `topics/IMPLIED_MOVE.md`.
keywords: 25-delta, ATM IV, smile, term structure, GEX, vanna, charm, NTD, DVOL
