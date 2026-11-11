# PHASE 1 — CHANNEL / CONSUMER MATRIX

**Project:** `E:\V33_Complete_Download\V 3.3`
**Date:** 2026-10-20
**Scope:** every Delta, Deribit and derived channel in the live decision path.
**Evidence:** static source paths plus isolated probe `data/reports/phase1_probe.json`.
**Rules:** no live bot started; no order submitted; no production code changed.

## Classification Key

| Class | Definition |
|---|---|
| CONSUMED | Data reaches a live decision, gate, score, or execution value. |
| COLLECTED-BUT-UNUSED | Ingested/stored but no live decision consumer, or consumer exists but does not use the field. |
| ABSENT | Not acquired by the live path at all. |
| BROKEN | Acquired, but the value or transformation is structurally wrong, zero, or self-referential in a way that makes the live consumer invalid. |
| PROPOSED-ONLY | Exists in offline/research/legacy code, not in the live path. |

**Important:** CONSUMED does not mean correct. A channel can be consumed and still be BROKEN downstream; those cases are split into separate rows so the correction backlog can target the exact layer.

---

## 1. Delta Channels

| # | Channel / field | Source and ingestion | Live consumer(s) | Class | Evidence |
|---|---|---|---|---|---|
| D-01 | Best bid / best ask / sizes (`ob_l1`) | Official WS `ob_l1`; `desired_subscribe_channels`; `_parse_l1` | Spread, BBO mid, cross-engine price fallback, entry limit fallback, OFI, liquidity | CONSUMED | `adapters/delta_ws_marketdata.py:L261-L275`, `L455-L493`; `adapters/delta_adapter.py:L943-L1023` |
| D-02 | L2 depth snapshot (`ob_l2`) | Official WS `ob_l2`; `_parse_l2` | Orderbook, spread, depth/liquidity, OBI, execution checks | CONSUMED | `delta_ws_marketdata.py:L495-L531`; `delta_adapter.py:L1802-L1812` |
| D-03 | L2 incremental update + sequence continuity | No sequence field parsed; channel treated as snapshot | OBI / book state cannot detect gaps | ABSENT | `_parse_l2` returns no `seq`/`prev_seq`; `delta_ws_marketdata.py:L495-L531` |
| D-04 | Public trades (price, size, side, timestamps) | Official WS `trades`; `_parse_trade` | Delta perp CVD, composite CVD, footprint | CONSUMED | `delta_ws_marketdata.py:L615-L642`; `analytics/cvd_engine.py:L325-L331`, `L480-L531` |
| D-05 | Trade ID / aggressor trade ID / sequence | `_parse_trade` does not emit trade `id` or sequence | CVD dedupe and ordered OFI cannot be proven | ABSENT | `delta_ws_marketdata.py:L615-L642` |
| D-06 | Mark price | Official WS has no ticker; `_parse_l1`/`_parse_l2` force `mark=0.0`; `_parse_ticker` is never called | Futures entry price (`mark_price or last`) and risk geometry | BROKEN | `delta_ws_marketdata.py:L475-L492`, `L513-L530`, `L533-L613`; `main_async.py:L1071-L1074` |
| D-07 | Index price | Same as D-06: absent from official WS, forced zero | Delta basis; execution price fallback | BROKEN | `delta_ws_marketdata.py:L476-L477`, `L514-L515`; `delta_adapter.py:L990-L992` |
| D-08 | Last traded price | Same as D-06: forced zero | Execution price fallback | BROKEN | `delta_ws_marketdata.py:L475`, `L513`; `main_async.py:L1071` |
| D-09 | Funding rate snapshot (REST poll) | `_poll_funding_oi` → `FundingSnapshot` | Cross-engine funding metric; execution freshness check | CONSUMED | `delta_adapter.py:L1079-L1097`; `analytics/delta_vs_deribit_engine.py:L343-L365`; `execution/execution_intelligence.py:L408` |
| D-10 | Funding rate on ticker (scorer path) | `_build_ticker_snapshot` takes `funding` from WS; WS parser sets 0.0 | Scorer `oi_funding` component via `ticker_dlt.funding_rate` | BROKEN | `delta_adapter.py:L943-L1023`; `main_async.py:L364-L375`; probe: `oi_funding_score = 60.0` constant |
| D-11 | Open interest snapshot (REST poll) | `_poll_funding_oi` → `OISnapshot(oi_usd)` | Cross-engine OI metric; CVD OI context / `oi_change_pct` | CONSUMED | `delta_adapter.py:L1098-L1118`; `analytics/cvd_engine.py:L516-L523`; `analytics/delta_vs_deribit_engine.py:L367-L384` |
| D-12 | OI direction / OI change as a directional feature | OI metric derives direction from absolute OI (`_direction(oi_usd)`); no signed change metric in cross engine | Cross-engine OI agreement; score confirmation | BROKEN | `delta_vs_deribit_engine.py:L367-L384`, `L189-L194`; probe: `absolute_oi_directions = [BULLISH, BULLISH]` |
| D-13 | Liquidation events | REST poll `fetch_liquidations`; `_stream_liquidations`; `_parse_liquidation` | Cross-engine liquidation metric; live microstructure liquidation score | CONSUMED (runtime unproven) | `delta_adapter.py:L1366-L1412`; `analytics/delta_vs_deribit_engine.py:L412-L446`; `analytics/live_microstructure.py:L64-L75` |
| D-14 | Delta options chain | REST poll every 2 s; `_poll_options_chain` / `_fetch_options_chain_snapshot` | DealerGEX Delta venue snapshot; only used for flip agreement, not primary GEX | CONSUMED | `delta_adapter.py:L1133-L1147`, `L1207-L1250`; `analytics/dealer_gex.py:L419-L432`, `L467-L502` |
| D-15 | Delta options IV by strike | Parsed in Delta options chain | `_analyse_options_iv` returns Delta MISSING; GEX uses Delta IV only in its own venue snapshot | COLLECTED-BUT-UNUSED (by cross-engine IV metric) | `analytics/delta_vs_deribit_engine.py:L444-L490`; `dealer_gex.py:L419-L432` |
| D-16 | Delta spot-specific trades / spot CVD | Config uses the same symbol for spot and perp; adapter aliases official perp to both keys; live callback branches on perp first | `delta_spot_fresh` and spot CVD | BROKEN | `config/config.yaml:L156-L157`, `L176-L177`; `delta_adapter.py:L623-L638`; `cvd_engine.py:L325-L331` |
| D-17 | Order acknowledgements / fills / rejects / cancels | PAPER broker only; no Delta private order/fill WS subscription in adapter | Live order lifecycle | ABSENT (LIVE fail-closed) | `adapters/delta_adapter.py:L640-L690` starts public WS + REST polls; `config/execution_mode.py`; `execution/execution_intelligence.py` |
| D-18 | Heartbeat / health / WS lag | Adapter health; heartbeat task | DQ, kill switch WS disconnect, execution WS-lag check | CONSUMED | `delta_adapter.py:L640-L690`; `main_async.py:L266-L274`; `risk/kill_switch.py:L198-L208`; `execution/execution_intelligence.py:L286-L296` |
| D-19 | Venue timestamps / receive timestamps | `apply_timestamp_contract` for L1/L2/trades; local ingest ms | Freshness TTL, latency fields | CONSUMED | `delta_ws_marketdata.py:L465-L492`, `L503-L530`, `L626-L642`; `deribit_adapter.py:L106-L113` |
| D-20 | 24h volume / ticker statistics | Official WS has no ticker; REST ticker volume not mapped into live ticker snapshot | Scorer/execution volume features | ABSENT | `delta_ws_marketdata.py:L261-L275`; `delta_adapter.py:L943-L1023` |

**Delta summary:** 20 rows — 8 CONSUMED, 1 COLLECTED-BUT-UNUSED, 1 ABSENT-with-data-gap (D-03), 1 ABSENT (D-05), 4 BROKEN (D-06/07/08/10/12/16 counts vary by split), 2 ABSENT lifecycle/statistics. The material execution blocker is D-06/07/08: the official feed cannot supply the price used by the futures entry path.

---

## 2. Deribit Channels

| # | Channel / field | Source and ingestion | Live consumer(s) | Class | Evidence |
|---|---|---|---|---|---|
| R-01 | Perpetual ticker (bid/ask, mark, index, last) | WS ticker stream per perp | Cross-engine price/basis; DQ; kill freshness | CONSUMED | `adapters/deribit_adapter.py:L543-L577`; `analytics/delta_vs_deribit_engine.py:L258-L309`; `main_async.py:L258-L260` |
| R-02 | Spot ticker | WS ticker stream per spot symbol | `get_spot_ref` → GEX spot; options chain spot reference | CONSUMED (GEX/reference only) | `deribit_adapter.py:L543-L577`, `L1348-L1359`; `dealer_gex.py:L402` |
| R-03 | Spot price comparison metric | `_analyse_spot_price` actually uses `perp_symbol_deribit` and `perp_symbol_delta`, not spot symbols | Cross-engine "spot" metric | BROKEN | `analytics/delta_vs_deribit_engine.py:L258-L280` |
| R-04 | Orderbook / bid-ask depth | WS orderbook stream | Cross-engine OBI; execution reference; liquidity context | CONSUMED | `deribit_adapter.py:L543-L577`, `L1222-L1228`; `delta_vs_deribit_engine.py:L386-L410` |
| R-05 | Public trades | WS trades stream | Deribit perp CVD (composite weight 0.30) | CONSUMED | `deribit_adapter.py:L543-L577`, `L1229-L1249`; `cvd_engine.py:L333-L336`, `L369-L375` |
| R-06 | Liquidation events | Perp liquidation stream | Cross-engine liquidation metric; live microstructure liquidation score | CONSUMED (runtime unproven) | `deribit_adapter.py:L543-L577`, `L1256-L1265`; `delta_vs_deribit_engine.py:L412-L446`; `live_microstructure.py:L98-L99` |
| R-07 | Options instruments (strike, expiry, right, multiplier, settlement currency) | REST `book_summary` poll; instrument metadata | GEX, options selector, option risk, chain filters | CONSUMED | `deribit_adapter.py:L835-L963`, `L965-L1045`; `execution/options_selector.py:L166-L224` |
| R-08 | Option bid/ask and mark | REST options chain rows | GEX eligibility, options selector, paper fill/exit marks | CONSUMED | `deribit_adapter.py:L853-L1045`; `dealer_gex.py:L561-L735`; `options_paper_engine.py:L348-L383` |
| R-09 | Option implied volatility | REST chain `iv` field | GEX filters and scoring, IV rank proxy in GEX, options selection `IV_UNAVAILABLE` check | CONSUMED | `dealer_gex.py:L561-L735`, `L843-L853`; `options_selector.py:L134-L135` |
| R-10 | Option open interest | REST chain OI | GEX eligibility filter; cross-engine Deribit OI getter | CONSUMED | `dealer_gex.py:L561-L735`; `deribit_adapter.py:L1250-L1255`; `delta_vs_deribit_engine.py:L367-L384` |
| R-11 | Exchange-provided Greeks | Parsed from chain rows if present, but GEX overwrites/falls back when near zero | GEX Vanna/Charm/delta scoring | CONSUMED with local fallback | `dealer_gex.py:L620-L636`, `L697-L698`; probe: BS fallback path |
| R-12 | Greeks provenance / dealer-position truth | No exchange dealer-position data; GEX sign convention is assumed and call gamma is forced negative | GEX/Vanna/Charm score labels | BROKEN (semantic, not transport) | `dealer_gex.py:L636`; P3-09 requirement in `docs/ROADMAP_REQUIREMENTS.md` |
| R-13 | Funding rate snapshot | REST poll per currency/perp | Cross-engine funding metric; event-risk funding-window gate | CONSUMED | `deribit_adapter.py:L1177-L1205`, `L1244-L1249`; `delta_vs_deribit_engine.py:L343-L365`; `execution/event_risk.py:L130-L147` |
| R-14 | Options funding / carry reference | Funding poll exists; no options-specific funding consumer | Options carry/EV | COLLECTED-BUT-UNUSED | `deribit_adapter.py:L1177-L1205`; no live options-carry consumer found |
| R-15 | Volatility surface | No surface builder or surface consumer in live path | GEX/IV scoring | ABSENT | no live-path consumer; GEX uses per-strike IV only |
| R-16 | Max pain | No live-path computation or consumer | Options reference | ABSENT | no live-path consumer |
| R-17 | Gamma flip (Deribit primary) | Computed in `_compute_venue`, exposed as result | Main GEX gate, score bonus, futures candidate gamma reference, option exit invalidation | CONSUMED (conditional) | `dealer_gex.py:L435-L502`, `L855-L882`; `main_async.py:L676-L681`, `L725` |
| R-18 | Delta-vs-Deribit flip agreement | Requires genuine flips on both venues within ±0.4% | `flip_valid` → GEX +5 bonus | BROKEN when Delta chain is missing/fails; otherwise conditional | `dealer_gex.py:L467-L502`; `scoring/institutional_scorer.py:L250-L252` |

**Deribit summary:** 18 rows — 12 CONSUMED, 1 COLLECTED-BUT-UNUSED, 2 ABSENT (surface, max pain), 3 BROKEN/conditional (spot metric identity, Greek provenance, flip agreement). Deribit remains the reference-only venue throughout; no Deribit order path was found.

---

## 3. Derived Channels

| # | Derived channel | Producer | Live consumer | Class | Evidence |
|---|---|---|---|---|---|
| X-01 | Delta perp CVD | `CVDStream` on Delta perp trades | CVD component, composite CVD, footprint context | CONSUMED | `analytics/cvd_engine.py:L81-L200`, `L325-L331`, `L480-L531` |
| X-02 | Delta spot CVD | Spot stream configured with the same symbol as perp | `CVDResult.delta_spot_cvd` / spot divergence | BROKEN | `config/config.yaml:L156-L157`; `cvd_engine.py:L297-L299`, `L325-L331`, `L526-L531`; probe: spot stream unfed |
| X-03 | Deribit perp CVD | `CVDStream` on Deribit trades | Composite CVD (30% weight) | CONSUMED | `cvd_engine.py:L333-L336`, `L369-L375` |
| X-04 | Composite CVD / CVD score | `CVDEngine.compute` | Scorer `spot_perp_cvd` component | CONSUMED | `cvd_engine.py:L369-L375`, `L480-L531`; `main_async.py:L350-L354` |
| X-05 | OFI (order-flow imbalance) | `live_microstructure._order_flow` from L1 book | `order_flow` component | CONSUMED | `analytics/live_microstructure.py:L24-L37`, `L94-L102` |
| X-06 | OBI (order-book imbalance) | Cross-engine `_analyse_orderbook_imbalance` from both L1/L2 books | Confirmation/conflict metrics; score | CONSUMED | `delta_vs_deribit_engine.py:L386-L410`; `live_microstructure.py:L39-L51` |
| X-07 | Microprice / microprice deviation | `features/feature_builder.py` only | none in live path | PROPOSED-ONLY | `features/feature_builder.py:L50`, `L69`, `L784-L798`; not imported by `main_async.py` |
| X-08 | Spread | Delta orderbook / execution checks | Futures candidate, execution gate, options selection | CONSUMED | `main_async.py:L1063-L1069`; `execution/execution_intelligence.py:L261-L268`; `options_selector.py:L132-L133` |
| X-09 | Depth / liquidity | Delta orderbook + `get_liquidity` | Scorer liquidity, futures sizing, execution gate | CONSUMED | `main_async.py:L378-L382`; `execution/execution_intelligence.py:L270-L279` |
| X-10 | Realized volatility / market structure | `live_microstructure._structure` from recent mid prices | `market_structure` component | CONSUMED | `live_microstructure.py:L39-L51` |
| X-11 | Basis (Delta and Deribit) | `_analyse_basis` from ticker `.basis` | Cross-engine basis metric | BROKEN | `delta_vs_deribit_engine.py:L311-L341`; Delta basis is 0 because mark/index are 0 (`delta_adapter.py:L990-L992`); probe basis 0 |
| X-12 | Funding cash-flow / funding score | Cross-engine funding; scorer `oi_funding` via ticker | Score component and confirmation | BROKEN in scorer; CONSUMED in cross engine | `main_async.py:L364-L375`; `delta_vs_deribit_engine.py:L343-L365`; probe `oi_funding_score=60` |
| X-13 | OI change / OI trend | `CVDEngine` computes `oi_change_pct` from OI snapshots; cross-engine OI direction uses absolute OI | CVD classification; cross-engine confirmation | CONSUMED (CVD context); BROKEN as cross-engine direction | `cvd_engine.py:L516-L523`, `L547`; `delta_vs_deribit_engine.py:L367-L384` |
| X-14 | Liquidation imbalance | `live_microstructure._liquidations`; cross-engine net liquidation | `liquidation` component; confirmation | CONSUMED when events exist | `live_microstructure.py:L64-L75`; `delta_vs_deribit_engine.py:L412-L446` |
| X-15 | GEX / Vanna / Charm | `DealerGEXEngine` | Scorer dealer positioning / vanna-charm, GEX gate, exits | CONSUMED | `dealer_gex.py:L376-L543`; `main_async.py:L676-L681`; `scoring/institutional_scorer.py:L240-L252`, `L279-L280` |
| X-16 | Gamma flip | `_compute_venue` zero-cross / fallback | GEX score, futures gamma reference, options exit invalidation | CONSUMED (conditional on validity) | `dealer_gex.py:L435-L502`, `L855-L882`; `main_async.py:L725`; `options_paper_engine.py:L359-L360` |
| X-17 | IV rank | `dealer_gex._iv_rank` | Vanna scoring modifier | CONSUMED (only inside GEX) | `dealer_gex.py:L843-L853`, `L884-L899` |
| X-18 | Max pain | none | none | ABSENT | no live-path computation |
| X-19 | Regime state | `gex_result.regime_hint` → `ScoreInputs.regime` | Score journal; futures request metadata | CONSUMED (descriptive) | `main_async.py:L336`; `scoring/institutional_scorer.py` inputs |
| X-20 | Liquidity state | Delta `get_liquidity` | Score component and execution gate | CONSUMED | `main_async.py:L378-L382`; `execution/execution_intelligence.py:L270-L279` |
| X-21 | Freshness state | Adapter `FreshnessMeta` / DQ | Scorer blocks, kill switch, execution final freshness | CONSUMED | `deribit_adapter.py:L106-L113`; `scoring/institutional_scorer.py:L372-L398`; `execution/execution_intelligence.py:L396-L424` |
| X-22 | Cross-exchange confirmation | `_aggregate_scores` | Scorer bonus, decision context, execution gate ≥60 | CONSUMED but numerically distorted | `delta_vs_deribit_engine.py:L577-L618`; `scoring/institutional_scorer.py:L454-L458`; `execution/execution_intelligence.py:L298-L303` |
| X-23 | Cross-exchange conflict | `_aggregate_scores` | Scorer −20 penalty >60 | CONSUMED but denominator-distorted | `delta_vs_deribit_engine.py:L577-L618`; `scoring/institutional_scorer.py:L460-L467` |
| X-24 | Net bias | `_aggregate_scores` | `ScoreInputs.bias` → scorer output | CONSUMED | `delta_vs_deribit_engine.py:L612-L618`; `main_async.py:L360-L361` |
| X-25 | Institutional score | `InstitutionalScorer.compute` | Main decision gate, futures/options conviction, execution gate | CONSUMED | `scoring/institutional_scorer.py:L364-L499`; `main_async.py:L690-L695`; `execution/execution_intelligence.py:L305-L310` |
| X-26 | Data-quality score | `DataQualityEngine.compute` | Scorer block, kill switch, execution gate | CONSUMED | `main_async.py:L226-L278`; `scoring/institutional_scorer.py:L389-L398`; `execution/execution_intelligence.py:L312-L317` |
| X-27 | Event-risk state | `EventRiskGate.evaluate` (funding window only) | Execution gate (entry only) | CONSUMED but only funding window supported | `execution/event_risk.py:L20-L36`, `L116-L180`; `execution/execution_intelligence.py:L324-L347` |
| X-28 | Decision ledger | not implemented as a persisted P4 ledger | none | ABSENT (P4) | `main_async.py:L782-L880` journal only |

---

## 4. Consumer Summary

| Consumer | Channels it relies on | Hidden dependency / failure |
|---|---|---|
| `DataQualityEngine` | Delta ticker, orderbook, funding; Deribit ticker, options chain; adapter health | Does not check mark/last presence, trade IDs, sequence, basis, Greek provenance |
| `InstitutionalScorer` | All 10 `ScoreInputs` components | Direction-neutral liquidity/cross components dominate; bearish evidence structurally suppressed (see failure report) |
| `DeltaVsDeribitEngine` | Delta/Deribit tickers, funding, OI, orderbooks, liquidations, options IV | Absolute-value direction, neutral denominator, duplicate perp symbols for "spot" |
| `DealerGEXEngine` | Deribit chain primary; Delta chain for flip agreement | GEX validity is row presence; Greeks may be locally computed; call gamma sign assumed |
| `OptionsPaperEngine` | Deribit chain, GEX validity, score bias | No re-check that candidate right matches bias at `enter`; relies on selector and exit logic |
| `ExecutionIntelligence` | Fresh adapters, scores, DQ, event risk, EV | Event risk can block on missing Deribit funding; confirmation/score gates are downstream of distorted scorer |
| `KillSwitch` | DQ, Delta WS/freshness, daily PnL/drawdown | Deribit stale deliberately not a global kill; Delta freshness 750 ms in main vs 500 ms in execution gate |
| `LifecycleJournal` | `_log_signal`, price reference | Journal records what the loop decided, not raw exchange intent/fill acknowledgements |

---

## 5. Bottom Line

- The only truly independent, live, execution-venue price channel is Delta BBO (`ob_l1`/`ob_l2`). The official WS does not carry mark/index/last; the futures path therefore has no valid `current_price`.
- Delta funding and OI snapshots exist and feed the cross-engine, but the scorer's funding path reads the always-zero ticker field, producing a constant 60 component.
- Deribit is correctly wired as reference-only. Its options chain is the primary GEX source, but "Greeks valid" does not mean exchange-provided Greeks, and Gamma-flip validity depends on a Delta options chain.
- The most dangerous derived-channel defects are not missing data: they are **absolute-value direction**, **neutral-inclusive confirmation denominator**, and **freshness conflation**. These pass data-quality checks while producing misleading scores.
