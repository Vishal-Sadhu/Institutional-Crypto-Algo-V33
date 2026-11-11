# PHASE 1 — ARCHITECTURE AND DEPENDENCY MAP

**Project:** `E:\V33_Complete_Download\V 3.3`
**Phase:** 1 — Complete Channel Audit and Existing-Algo Diagnosis
**Date:** 2026-10-20 (IST)
**Source snapshot:** commit `bb75dc2` (Phase 0 complete) plus uncommitted Phase 1 documents
**Audit method:** static call-path analysis, isolated in-memory probes, baseline pytest rerun. No live bot was started, no order was submitted, and no production strategy, threshold, risk or execution code was changed.

---

## 1. Scope and Evidence Classes

This map covers the live decision path only. Historical/backtesting, dataset generation and research reference code are listed separately in Section 8.

| Evidence class | Meaning in this audit |
|---|---|
| STATIC | Confirmed by reading the exact production call path and line numbers. |
| PROBE | Confirmed by an isolated Python probe with stub/real dataclasses; no network, no execution. Probe source: `D:\Crypto_Algo_Resources\tmp\phase1_probe.py`; output copied to `data/reports/phase1_probe.json`. |
| RUNTIME-UNPROVEN | The code path exists, but no PAPER/VPS log or live feed capture was available to prove behaviour at runtime. |
| NOT PROVEN | No evidence exists; must be collected in Phase 2/5. |

**Critical boundary:** the probe proves object-level computations (score, direction, freshness flags, parsed fields). It does not prove live exchange connectivity, message ordering, or runtime data arrival. All live-feed availability claims below are therefore STATIC unless explicitly marked otherwise.

---

## 2. Entry Points and Startup

| Stage | Location | Evidence |
|---|---|---|
| Process entry | `main_async.py:L1710` `main()` → `asyncio.run(_async_main())` | STATIC |
| Async bootstrap | `main_async.py:L1696` `_async_main()` | STATIC |
| Trading system start | `main_async.py:L1441` `TradingSystem.start()` | STATIC |
| PAPER start interlock | `main_async.py:L1452-L1455` — PAPER loops do not start unless `V32_PAPER_START=1` (`config/execution_mode.py:L131-L136`) | STATIC |
| Raw storage (optional) | `main_async.py:L104` imports `RawCapture`; registered at `L1471-L1474` only when `RawCapture.enabled()` | STATIC |
| Per-asset pipeline | `main_async.py:L400+`; analytics loop `L509-L560`; signal loop `L563-L780` | STATIC |
| Signal cadence | `TradingSystem.SIGNAL_INTERVAL_S` (class constant), signal loop sleeps at `main_async.py:L572` | STATIC |
| Live mode | `config/execution_mode.py` — PAPER default; LIVE requires exact confirmation token and credentials; options are fail-closed in LIVE (`execution/instrument_router.py:L44-L53`) | STATIC |

The audit did not launch `_async_main()` or `TradingSystem.start()`. Startup interlock behaviour is therefore STATIC, not RUNTIME-PROVEN.

---

## 3. Live Decision Path

```
Delta official WS (ob_l1, ob_l2, trades)
        │
        ├─ DeltaAdapter stores TickerSnapshot / OrderBookSnapshot / TradeRecord
        └─ callbacks → CVDEngine (delta perp stream; delta spot stream is same symbol)
Delta REST polls (funding+OI every 25 s, liquidations 1.5 s, options chain 2 s)
        │
Deribit WS (perp/spot ticker, orderbook, trades, perp liquidations)
Deribit REST polls (options chain 2 s per currency, funding)
        │
        ├─ CVDEngine.compute()                 → CVDResult
        ├─ DealerGEXEngine.compute()           → DealerGEXResult
        ├─ DeltaVsDeribitEngine.run_full_analysis()
        │                                      → CrossExchangeAnalysis
        └─ LiveMicrostructureFeatures.compute()
                                               → order_flow / structure /
                                                 footprint / liquidation /
                                                 options_flow scores
        │
DataQualityEngine.compute() ────────────────→ data_quality_score
        │
build_score_inputs() → InstitutionalScorer.compute() → InstitutionalScore
        │
main_async gates:
  1. kill switch update + active gate
  2. INVALID_GEX gate
  3. stale / data-quality gate
  4. decision gate (TRADE_CANDIDATE / WATCH / NO_TRADE)
  5. cross-exchange trade_allowed gate
  6. instrument router (FUTURES / OPTIONS / BOTH)
        │
        ├─ build_futures_candidate() ─┐
        └─ OptionsPaperEngine.evaluate() ─┐
                                          ▼
                              plan_dual_execution()
                                          │
                     ┌────────────────────┴────────────────────┐
                     ▼                                         ▼
       _build_and_submit_trade()                  _submit_option_trade()
       ExecutionEngine.execute()                  OptionsPaperEngine.enter()
       → ExecutionIntelligence.run_full_gate()    → paper broker only
       → RiskManager sizing/reservation
       → PAPER broker order
```

**Two independent execution legs:** futures and options are evaluated from the same signal, then `plan_dual_execution` allocates risk/capacity between them (`execution/dual_planner.py:L100-L198`). The futures leg is the frozen Delta perpetual path; the options leg is a PAPER-only overlay.

---

## 4. Component Responsibility Map

| Component | File / function | Inputs | Outputs | Downstream consumer |
|---|---|---|---|---|
| Delta market-data WS | `adapters/delta_ws_marketdata.py` — `desired_subscribe_channels` L261-L275, `_parse_l1` L455-L493, `_parse_l2` L495-L531, `_parse_trade` L615-L642 | Delta WS frames | BBO/depth/trade dicts | `DeltaAdapter` stores/callbacks |
| Delta adapter | `adapters/delta_adapter.py` — `connect` L640-L690, `_build_ticker_snapshot` L943-L1023, `_poll_funding_oi` L1079-L1125, `_stream_liquidations` L1366-L1393, `_poll_options_chain` L1133-L1147 | WS + REST | `TickerSnapshot`, `OrderBookSnapshot`, `TradeRecord`, `FundingSnapshot`, `OISnapshot`, `OptionsChainSnapshot`, liquidation records | CVD, cross engine, GEX, live features, DQ, kill switch, event risk, execution gates |
| Deribit adapter | `adapters/deribit_adapter.py` — `connect` L543-L577, `_stream_options_chain` L835-L851, `_fetch_options_chain_snapshot` L853-L963, `_parse_option_book_row` L965-L1045, `_poll_funding` L1177-L1205, getters L1215-L1291, `get_spot_ref` L1348-L1359 | Deribit WS + REST | Ticker/orderbook/trades/liquidations/options chain/funding | GEX, cross engine, CVD, live features, options selector, DQ, event risk, execution gates |
| CVD engine | `analytics/cvd_engine.py` — `CVDStream` L81-L200, `ingest_trade` L113, `CVDEngine.compute` L480-L564 | Delta/Deribit trade records | `CVDResult` (perp/spot/Deribit CVD, slope, divergence, freshness flags) | `build_score_inputs` L350-L354 |
| Dealer GEX | `analytics/dealer_gex.py` — `compute` L376-L543, `_compute_venue` L561-L735, `_score_gex` L855-L882, `_score_vanna` L884-L899, `_score_charm` L901-L914 | Deribit options chain (primary), Delta options chain (flip agreement only), Deribit spot reference | `DealerGEXResult` (GEX/Vanna/Charm scores, gamma flip, validity flags) | `build_score_inputs`, main GEX gate, options exit logic |
| Cross-exchange engine | `analytics/delta_vs_deribit_engine.py` — `_build_metric` L227-L253, `_analyse_*` L258-L490, `_aggregate_scores` L577-L618, `run_full_analysis` L639-L728, `apply_gates` L118-L136 | Delta/Deribit tickers, funding, OI, orderbooks, liquidations, options IV | `CrossExchangeAnalysis` (metrics, confirmation, conflict, net bias, `trade_allowed`) | `build_score_inputs` L357-L362; main cross gate L697-L702 |
| Live microstructure | `analytics/live_microstructure.py` — `compute` L94-L102, `_order_flow` L24-L37, `_structure` L39-L51, `_footprint` L53-L62, `_liquidations` L64-L75, `_options` L77-L92 | Delta orderbook/trades/liquidations, Deribit options chain/liquidations | Named feature scores + availability/status | `build_score_inputs` L384-L394 |
| Institutional scorer | `scoring/institutional_scorer.py` — `compute` L364-L499, `_effective_weights` L292-L304, `_apply_correlation_control` L313-L359 | `ScoreInputs` | `InstitutionalScore` (components, raw/correlation/final score, bias, block flags) | main decision gate L690-L695 |
| DQ engine | `main_async.py:L226-L281` `DataQualityEngine.compute` | Delta ticker/orderbook/funding, Deribit ticker/options chain, adapter health | 0–100 score | kill switch, scorer, execution gate |
| Kill switch | `risk/kill_switch.py` — `update` L139-L227 | daily PnL, drawdown, DQ, Delta WS state, Delta freshness, Deribit chain freshness | latched kill state/reason | main kill gates L603-L627; execution engine |
| Instrument router | `execution/instrument_router.py` — `route_instrument` L15-L73 | bias, mode, kill, GEX validity | route decision | main L704-L713 |
| Futures candidate | `execution/futures_candidate.py` — `build_futures_candidate` L57-L145 | Delta ticker/orderbook, risk manager, GEX | candidate with gate reason | dual planner |
| Options selector/engine | `execution/options_selector.py` — `select_option` L166-L224, `reject_reason` L111-L145; `execution/options_paper_engine.py` — `evaluate` L120-L169, `enter` L171-L239 | options chain, bias, risk config | PAPER option candidate/plan/fill | dual planner, lifecycle journal |
| Dual planner | `execution/dual_planner.py` — `plan_dual_execution` L100-L198 | futures candidate, option candidate/plan, risk budget, capacity | approved legs / reject reason | main L743-L768 |
| Execution engine | `execution/execution_engine.py` — `execute` L253-L292, `_execute_impl` L294-L475 | `TradeRequest` | `TradeResult` | main `_build_and_submit_trade` L1138-L1149 |
| Execution intelligence gate | `execution/execution_intelligence.py` — `run_full_gate` L201-L376, `final_freshness_check` L396-L424 | fresh adapters, scores, risk, event risk, EV | pass/fail + block reason | execution engine |
| Risk manager | `risk/risk_manager.py` — `compute_position_size` L342-L415, `can_open_position` L468-L506, `try_reserve_position` L518-L545 | prices, stop, equity, open positions | sizing / block reasons | futures candidate, execution engine, dual planner |
| Event risk | `execution/event_risk.py` — `EventRiskGate.evaluate` L116-L180 | Deribit funding (`next_funding`) | CLEAR / BLOCK / UNKNOWN | execution gate L324-L347 |
| Signal journal | `main_async.py:L782-L880` `_log_signal` | score, inputs, GEX, chain, position, price references | journal signal row + price-reference row | `LifecycleJournal` (file/DB path configured at runtime) |

---

## 5. Dependency Graph (Provider → Consumer)

```
DeltaAdapter.ticker ───────────────→ DataQualityEngine
        │                            kill_switch.update
        │                            build_score_inputs (funding field)
        │                            DeltaVsDeribitEngine (price, basis, OBI)
        │                            futures_candidate / _build_and_submit_trade
        │                            ExecutionIntelligence.run_full_gate
        └───────────────────────────→ main _log_signal price reference

DeltaAdapter.orderbook ────────────→ DataQualityEngine
        │                            live_microstructure._order_flow / _structure
        │                            DeltaVsDeribitEngine (OBI)
        │                            execution gates (spread/depth/liquidity)
        └───────────────────────────→ futures/options evaluation

DeltaAdapter.trades ───────────────→ CVDEngine.on_delta_trade
        └───────────────────────────→ live_microstructure._footprint

DeltaAdapter.funding/OI ───────────→ DeltaVsDeribitEngine funding/OI metrics
        │                            DataQualityEngine (funding only)
        │                            execution_intelligence.final_freshness_check
        └───────────────────────────→ event_risk? (Deribit funding only)

DeltaAdapter.liquidations ─────────→ live_microstructure._liquidations
        └───────────────────────────→ DeltaVsDeribitEngine._analyse_liquidations

DeltaAdapter.options chain ────────→ DealerGEXEngine (Delta flip only)

DeribitAdapter.ticker ─────────────→ DataQualityEngine
        ├───────────────────────────→ DeltaVsDeribitEngine (price/basis)
        └───────────────────────────→ GEX spot reference / options chain spot_ref

DeribitAdapter.orderbook ──────────→ DeltaVsDeribitEngine (OBI)
DeribitAdapter.trades ─────────────→ CVDEngine.on_deribit_trade
DeribitAdapter.liquidations ───────→ live_microstructure._liquidations
        └───────────────────────────→ DeltaVsDeribitEngine._analyse_liquidations

DeribitAdapter.options chain ──────→ DealerGEXEngine (primary)
        ├───────────────────────────→ DataQualityEngine
        ├───────────────────────────→ OptionsPaperEngine.evaluate
        ├───────────────────────────→ live_microstructure._options
        └───────────────────────────→ main _log_signal

DeribitAdapter.funding ────────────→ DeltaVsDeribitEngine._analyse_funding
        └───────────────────────────→ EventRiskGate.evaluate

Derived analytics ─────────────────→ build_score_inputs → InstitutionalScorer
                                          │
                                          ├─→ main decision gate
                                          ├─→ execution gate (score, confirmation, DQ)
                                          ├─→ futures candidate (conviction, liquidity)
                                          └─→ dual planner (risk budget)
```

**Single points of failure visible in the graph:**
- `build_score_inputs` directly calls `deribit.get_options_chain(currency)` at `main_async.py:L342`; every score computation depends on that adapter method existing and returning a chain, even when the caller already has a chain.
- `_log_signal` repeats the same unconditional adapter call at `main_async.py:L796`.
- The futures execution price is taken only from `ticker.mark_price or ticker.last` at `main_async.py:L1071`; the chosen official Delta WS channels do not populate either field.
- The score's `delta_fresh` flag is taken from CVD trade activity (`main_async.py:L352`), not from ticker freshness.
- The scorer's `oi_funding` component reads `ticker_dlt.funding_rate` (`main_async.py:L367`), which is a field the official WS parser always sets to zero.

---

## 6. Gate Order in the Live Path

The exact precedence is documented in `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md`. The top-level order in `_signal_loop` is:

1. kill-switch update and kill condition (`main_async.py:L588-L620`)
2. latched kill gate (`L622-L627`)
3. GEX validity gate (`L676-L681`)
4. scorer stale/DQ block (`L683-L688`)
5. score decision threshold (`L690-L695`)
6. cross-exchange `trade_allowed` (`L697-L702`)
7. instrument route (`L704-L713`)
8. futures/options candidate construction (`L716-L741`)
9. dual-plan capacity/risk (`L743-L759`)
10. execution-engine gate, sizing, final freshness and reservation (`execution/execution_engine.py:L294-L475`)

A later gate never runs if an earlier gate has already produced `continue`. This matters for diagnosis: the first logged reason is the effective cause, and later conditions may be invisible in the log.

---

## 7. Freshness and Status Semantics

- `DataStatus` has six values: `VALID`, `STALE`, `MISSING`, `INVALID`, `CONFLICTED`, `DEGRADED` (`adapters/deribit_adapter.py:L70-L76`).
- `FreshnessMeta.check` marks a feed STALE when `age_ms > ttl_ms` **or** `age_ms > exchange_limit_ms` (`adapters/deribit_adapter.py:L106-L113`). The dual limit is intentional.
- Delta ticker and orderbook TTLs are both 500 ms; Delta trades/CVD 1,000 ms; Deribit options chain 5,000 ms; funding 30,000 ms (`config/settings.py:L47-L61`).
- The kill switch checks Delta freshness directly at 750 ms in `main_async.py:L598-L601` while `TTL.DELTA_FRESHNESS` is 500 ms; the execution gate re-checks 500 ms at `execution/execution_intelligence.py:L250-L253`. This is a deliberate-looking difference but is a precedence risk that must be documented, not silently changed.
- `DataQualityEngine` does not check execution-price presence, trade IDs, sequence continuity, option Greek provenance, or basis integrity. It can return 100 with a missing mark/last price because BBO is valid (`main_async.py:L246-L263`).

---

## 8. Code Outside the Live Decision Path

| Area | Evidence | Classification |
|---|---|---|
| Historical feature builder | `features/feature_builder.py` is not imported by `main_async.py`; used by `datasets/_phase1b_wave1a_microstructure.py` / `_phase1b_wave1b_microstructure.py` | NOT LIVE PATH |
| Microprice | `features/feature_builder.py` builds `delta_l1_microprice_dev` and robust z; no live-path consumer | PROPOSED-ONLY / OFFLINE |
| Raw capture | `storage/raw_capture.py` registered from `main_async.py:L1471-L1474` only when enabled; callbacks at `storage/raw_capture.py` store data for later research | COLLECTED FOR STORAGE, not a decision input |
| Legacy duplicate analytics | `analytics/Delta-Vs-Deribit-Engine-V3-3-FINAL.py` exists; live imports resolve `analytics.delta_vs_deribit_engine` (`main_async.py:L71-L73`) | NOT LIVE PATH |
| Backtesting / validation | `backtesting/`, `validation/`, `datasets/` are separate research pipelines | NOT LIVE PATH |
| Agent/diagnostics | `_v33_diag` and `_benchmark` trade callbacks registered at `main_async.py:L1532-L1540` are observation only | OBSERVATION |

---

## 9. Architectural Findings That Constrain Every Later Phase

| ID | Finding | Evidence | Consequence |
|---|---|---|---|
| A-01 | Delta official WS subscription is `ob_l1`, `ob_l2`, `trades`; no ticker channel | `adapters/delta_ws_marketdata.py:L261-L275` | mark/index/last/funding/OI are absent from the official WS; see A-02 |
| A-02 | Official L1/L2 parsers force `last=mark=index=funding=oi=0.0` and `fields_present=false` | `adapters/delta_ws_marketdata.py:L475-L492`, `L513-L530` | `TickerSnapshot.mark_price` and `.last` remain 0 unless carried from a prior ticker source that never exists |
| A-03 | Futures entry price uses only `ticker.mark_price or ticker.last` | `main_async.py:L1071-L1074`; `execution/futures_candidate.py:L99-L102` | every futures candidate is rejected with `DELTA_PRICE_MISSING` on the official WS path |
| A-04 | `_parse_ticker` exists but is never called by the live Delta adapter | `adapters/delta_ws_marketdata.py:L533-L613`; no call site in `delta_adapter.py` | a REST/legacy ticker parser is dead code in the live path |
| A-05 | Spot and perp Delta symbols are identical (`BTCUSDT`, `ETHUSDT`) | `config/config.yaml:L156-L157`, `L176-L177`; `config/settings.py:L107-L138` | no independent spot feed; CVD spot stream is unfed; adapter aliases official perp onto both keys (`delta_adapter.py:L623-L638`) |
| A-06 | Cross-engine directions are derived from absolute values | `analytics/delta_vs_deribit_engine.py:L189-L194`, `L227-L253` | positive prices/OI always classify BULLISH on both venues and "agree" |
| A-07 | Confirmation denominator includes neutral metrics | `analytics/delta_vs_deribit_engine.py:L592-L610` | a neutral metric can dilute confirmation from 100 to 9.09 |
| A-08 | Deribit options chain is requested unconditionally during score build | `main_async.py:L342-L347` | score build requires the adapter method even when caller has a chain; test stub fails |
| A-09 | `delta_fresh` is CVD tape activity, not execution ticker freshness | `main_async.py:L352-L354`; `analytics/cvd_engine.py:L526-L531` | quiet tape marks the execution feed stale; stale ticker may not be distinguished |
| A-10 | `oi_funding` component uses a field that is always zero | `main_async.py:L364-L375`; `delta_ws_marketdata.py:L478-L479` | component is constant 60 whenever ticker status is VALID |
| A-11 | GEX "greeks_valid" means eligible rows exist; Greeks may be locally computed Black-Scholes fallback | `analytics/dealer_gex.py:L620-L636`, `L697-L698` | cannot be described as exchange-provided dealer Greeks |
| A-12 | GEX call gamma is forced negative | `analytics/dealer_gex.py:L636` | sign convention is an assumption, not observed positioning |
| A-13 | Gamma-flip validity requires both Deribit and Delta genuine flips | `analytics/dealer_gex.py:L467-L502` | Delta options-chain availability controls a Deribit-derived "flip valid" flag |
| A-14 | Options LIVE is intentionally fail-closed | `execution/instrument_router.py:L44-L53`; `execution/options_paper_engine.py:L179-L183` | Phase 2+ must keep this fail-closed until explicitly authorized |
| A-15 | Event risk only enforces the funding window; major expiry/FOMC/CPI have no trusted live calendar | `execution/event_risk.py:L20-L36`, `L106-L114` | in strict/LIVE mode unsupported configured events produce UNKNOWN → new entries blocked |

---

## 10. What This Map Does Not Prove

1. That live Delta official WS actually delivers all three subscribed channel families continuously.
2. That live Deribit options chains contain non-zero exchange Greeks, IV and OI for all eligible strikes.
3. That the signal loop reaches the execution gate at runtime (no PAPER/VPS logs were supplied).
4. That the PAPER broker fill model matches any live venue.
5. That any claimed liquidity, slippage or EV value survives real market impact.

These are Phase 2/4/5 evidence requirements and are recorded in `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` and `docs/PHASE1_DECISION_LOG_EVIDENCE.md`.
