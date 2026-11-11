TITLE: Liquidation intelligence (venue-native vs derived)

AUTHOR / ORGANIZATION: Delta Exchange; Deribit

SOURCE_TYPE: OFFICIAL_DOC + PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL:
- https://docs.delta.exchange/
- https://docs.deribit.com/api-reference/market-data/public-get_last_trades_by_instrument

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL (fields) / PROJECT (V3.2 wiring)

RELEVANT_V3_2_PHASE: scoring liquidity family; EventRisk; **liquidation_score frozen**

==================================================

WHY_RELEVANT_TO_V3_2:

Scoring still treats **liquidation_score as unused (frozen 50)**. Research question: what a liquidation **is** on each venue, what is public vs private, and what is **not** a cascade model.

==================================================

WHAT A LIQUIDATION IS (venue language)

- Forced close when margin vs **mark** (Delta: mark is the liquidation-marking price) breaches maintenance; not the same as a voluntary market sell.
- **ADL** is a separate forced reduction (`R: adl` on Delta user trades), not interchangeable with liquidation.
- A **cascade** is a **research hypothesis** (forced flow → mark move → more forced flow). No exchange field named cascade.

==================================================

WHAT IS NATIVE

**Delta (execution)**

- `mark_price` WS: “price on which all open positions are **marked for liquidation**.” Publish ~2s. Symbol `MARK:...`.
- REST positions: `liquidation_price` (account-specific).
- Product: `liquidation_penalty_factor`.
- Order errors: `immediate_liquidation`, `liquidation_risk_limits_breached`, `position_under_liquidation`.
- Private WS `orders.reason` can be `"liquidation"`; `v2/user_trades` `R`: `"normal"` | `"adl"` | `"liquidation"`.
- Fill `fill_type` liquidation; wallet `transaction_type` liquidation_fee.
- REST **public** trades schema: `side`, `size`, `price`, `timestamp` — **no liquidation flag** in the documented example.
- **No documented public market-wide liquidations firehose** in the 2026-09-01 docs dump (unlike a dedicated `liquidations` public channel). Account liquidations are **private**.

**Deribit (intelligence)**

- Public trade optional `liquidation`: `"M"` | `"T"` | `"MT"` (maker/taker/both under liquidation). Amount units: inverse perp **USD**.

==================================================

WHAT IS NOT NATIVE

- “Liquidation cascade” as an exchange metric.
- Net long vs short liquidations at market level on Delta public REST (not in ticker schema).
- Insurance-fund / ADL **market** tape on Delta public API (ADL is `reason: adl` on **user** trades).

==================================================

V3.2 CODE

- `ScoreInputs.liquidation_score` default 50; `institutional_scorer._liquidity_liquidation`: **liquidation never wired (Phase 1A frozen)**. Weight sits in liquidity family.
- `validation/classify.py`: `liquidation_score` labeled EXACT as unused placeholder — **not** a reconstructed liquidation engine.
- `analytics/delta_vs_deribit_engine.py` `_analyse_liquidations` uses `get_recent_liquidations` — **inspect before treating as EXACT cascade**. Not Batch-1 historical store.
- Adapter header comments mention liquidations; public Delta REST trades **lack** a liquidation field in official example.
- Delta `get_recent_liquidations` is filled by ccxt **`fetch_liquidations`**, not by a documented public Delta REST trades flag. Parser `ts_ms` uses ccxt `timestamp` or **`_now_ms()` fallback** — unit **UNRESOLVED** (see timestamp matrix). Treat as **PROXY / FAIL_CLOSED** for research features until a live `info` payload is captured.
- Deribit: ccxt `watch_liquidations` / `fetch_liquidations` plus official public trade `liquidation` M/T/MT (`exchange_docs/DERIBIT/DERIBIT_TRADES.md`). Native flag ≠ cascade engine.

==================================================

RULES / FORMULAS:

Cascade / crowding formulas: **NOT_SOURCE_VERIFIED**. Do not invent.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Using own `liquidation_price` after T is not a public feature. Public Deribit `liquidation` trades are event-time prints; still not a full cascade model.

==================================================

EXACTNESS / PROVENANCE:

DERIBIT_NATIVE: trade `liquidation` M/T/MT.
DELTA_NATIVE: mark for liq; private user liq/ADL; position `liquidation_price`.
PROXY: inferring cascades from OI drop or CVD; Delta ccxt `fetch_liquidations`.
BLOCKED: exact Batch-1 liquidation_score reconstruction from Phase 5/6/7.
FROZEN: production liquidation_score.

==================================================

IMPLEMENTATION IMPLICATIONS:

No scoring/adapter changes. LIVE disabled.

==================================================

OPEN QUESTIONS:

Live ccxt Delta `fetch_liquidations` `info` keys vs official docs (may be empty). Deribit WS vs REST liquidation completeness.

==================================================

SOURCE_NOTES:

Delta: mark_price, positions, v2/user_trades, order errors.
Deribit: public/get_last_trades_by_instrument `liquidation`.
keywords: liquidation, ADL, mark_price, cascade
