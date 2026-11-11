# PROGRESS
**Project Root:** `E:\V33_Complete_Download\V 3.3`  
**Updated:** 2026-11-09 — Phase 6 COMPLETE: Walk-Forward Backtesting & 30/90-Day Accumulation EXECUTED on real data (`tools/phase6_run.py`, `DECISION_STRIDE=15`, 194.126 s wall, no synthetic bars): 4 purged chronological folds (train 20,158 / val 10,078 / test 2,880 bars; purge 62,000 ms; embargo 0; 16 label-overlapping samples removed) → 11,520 test decisions / 170 trades / net PnL **−179.426 USD** / trade-weighted expectancy **−1.055447**; 30-day continuous real window 30.0028 d → 2,881 decisions / 13 trades / expectancy **−1.205934** / max DD **−15.677** / Sharpe **−30.646** / Sortino **−16.454** / fill rate 1.0 / impl. shortfall 5.781 bps / stale-block 0.001388; 90-day gate reported as a MEASURED SHORTFALL (available 30.0021 d, shortfall **59.9979 d**, `satisfied=False`, window NOT fabricated); PBO (CSCV 12 trials × 10 blocks, 252 splits) **0.000000**; DSR **0.000000** over 12 declared trials (observed SR −1.604063 vs expected max SR₀ 1.664811 → not significant after deflation); 8 regimes classified — `volatility_regime` 4 real states + 8 drift points (ADWIN 6 + PELT 2), `data_quality_regime` 2 states, score stream ADWIN 8, order-book microstructure on REAL L2 (268 snapshots: 224 `MICRO_BID_SKEW` / 44 `MICRO_ASK_SKEW`, 2 OBI ADWIN points), other 6 regimes `UNKNOWN` by design (their inputs are absent from the primary 1m series — reported, not invented); validation checklist **11/11 PASS** with per-item evidence; promotion verdict **`NOT_PROMOTED`** (negative expectancy after costs + DSR gate not passed); MLflow `file:///D:/Crypto_Algo_Resources/mlflow` experiment `phase6_walk_forward`; `pytest tests/test_phase6_walk_forward.py -q` → **47 passed** (full suite NOT re-run this pass; last recorded 474 passed / 0 failed). Prior: 2026-11-07 — Phase 5 COMPLETE: Live PAPER vs Replay parity — two independently orchestrated pipelines (Phase 4 batch `ReplayEngine` vs streaming `PaperSession` + production `PaperJournal` CSV round-trip) over the same canonical event stream; all 7 parity levels exact (120/120 matched, hash-equal, 0 mismatches, 0 missing); journal round-trip lossless (720 comparisons, 0 missing/extra rows); 17 DIFF classes (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE` three-pillar) declared and reachable, unknown field raises; 8/8 injected divergence probes root at the lowest level (causal ordering raw→state→feature→score→gate→decision→execution); river ADWIN clustering; Prometheus 7 families + valid Grafana dashboard; NTP MEASURED (offset 36.324 ms, MAD 0.079) with per-feed drift on 2/4 feeds and every unmeasured feed justified; WS reconnect/sequence-gap/L2-warmup detector verified by a synthetic probe; DuckDB 4 joins; historical 712,378-row PAPER journal diagnosed (all NO_TRADE, first divergence `DELTA_STALE` at 2026-09-13T07:12:21Z, counterfactual ceiling 81.7123 promotes none to TRADE); 9/9 checklist PASS; full suite **427 passed / 0 failed**. Prior: 2026-11-06 — Phase 4 COMPLETE: custom deterministic replay engine (12/12 invariants, ledger hash `a5d064efdfb1f47a…` identical for two runs, a permuted run and a second process over 36,117 captured events → 120 decisions); 44-column decision ledger (`decision_ledger.parquet`); complete execution simulator with the three micro-gates inside `execution_gate` and 10 shortfall fields; hftbacktest FILLED qty 1.0, NautilusTrader PnL identity residual 0.0, numba OFI bit-identical on 2,000 rows; advisory-only AI root-cause ranking (3 reasons, 3 clusters, median shortfall 80.00, trigger distance 0.03 bps); full suite **354 passed / 0 failed**. Prior: 2026-11-05 — Phase 3 COMPLETE: 17-field Pandera contract + warmup quarantine; 6/6 dual-path math checks; 6/6 feature audits + regime review; 23 PIT triple-barrier labels; 3-pillar reference wiring (Deribit options + Binance OI/funding → Delta execution) unfroze all 5 dead channels; 7/7 scorer reachability scenarios; 15/15 audit views; full suite **248 passed / 0 failed**. Prior: 2026-11-03 — Phase 1B: roadmap + Institutional AI/Quant toolchain installed and import-verified in `D-venv` (polars/scipy/statsmodels/hypothesis/websockets/blake3/dvc + shap/mapie/hmmlearn/ruptures/scikit-learn/river/lightgbm/optuna/mlflow); six pre-existing baseline failures fixed at root cause (freshness separation, bearish conviction mirroring, neutral confirmation denominator, missing `_change_direction`) — **151 passed / 0 failed**; empirical `NO_TRADE` diagnosis over 712,377 decisions (data stale 30.81 %, score failure 59.90 %, kill switch 9.25 %, feature invalid 0.04 %; max score 74.54 < WATCH 75; 716 rows within 5 points; Deribit reference 99.43 % vs Delta trigger 100 %). Prior: 2026-11-01 — P2-16 clock alignment + data gaps: the ~2.5 s Delta L2 skew was our receive clock (Delta HTTP `Date` −2,908 ms) — a millisecond multi-venue consensus (+86 ms, MAD 29) gives −177 ms (MAD 2) and independent trade-vs-book consistency peaks sub-second; joins re-measured 3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING with J1 upgraded and J6 downgraded; 1,243 Deribit option trades acquired; P2-14 deterministic replay of the captured raw L2 integrated (147/147 rows, independent full-depth digests match, byte-identical across two runs; real coverage still one 20 s capture); P2-13 Delta `ob_updates` L2 WebSocket capture implemented and smoke-verified (147 rows, 0 sequence gaps, 0 checksum mismatches); P2-12 20-second live freshness/dedupe smoke PASS (live freshness gate intact, 3 joins leakage 0); P2-11 roadmap tool registry completed (registry only, no installs); P2-10 historical candle pagination + archive freshness fixed and smoke-verified; Phase 2 join/dataset reconciliation complete; P2-08 negative size/OI quarantine fix verified 2026-10-29; Phase 1 evidence verification 2026-10-25  
**Git:** HEAD `bb75dc2`; baseline tag `BASELINE-AUDIT-PRE-P0` → `30b7e68` (master); Phase 2 changes uncommitted

---

## Phase Status Summary

| Phase | Name | Status | Gate | Notes |
|---|---|---|---|---|
| Bootstrap | Tool verification & persistent state setup | ✅ COMPLETE | — | Session 1 |
| Phase 0 | File Ingestion, Deduplication & Research Baseline | ✅ COMPLETE | 12/12 requirements | Session 2, commit `30b7e68` |
| Phase 1 | Complete Channel Audit & Existing-Algo Diagnosis | ✅ **COMPLETE WITH DOCUMENTED LIMITATIONS** | 8 deliverables; evidence-verified 2026-10-25: 15/21 requirements and 44/51 channels VERIFIED | Session 3; no production changes; Phase 2 analytics entry gate not met |
| Phase 2 | Full Data Lake, Historical Acquisition & Market-Data Joins | **PARTIAL** | Core data-lake code implemented/tested; PIT leakage ordering fixed 2026-10-25; P2-08 negative size/OI quarantine fixed 2026-10-29; P2-10 candle pagination + archive freshness fixed and smoke-verified 2026-10-31 (14 d: 40,320 Delta / 40,322 Deribit rows, 0 stale); nine mandatory joins reconciled 2026-10-31 (3 smoke-verified / 5 partial / 1 missing); P2-12 live smoke PASS 2026-10-31 (freshness gate fired on 65 stale trades; dedupe 500→157 trades, 28 ticker repeats; 3 joins leakage 0); P2-13 real L2 via Delta `ob_updates` implemented and smoke-verified 2026-11-01 (147 rows, 0 seq gaps, 0 checksum mismatches, 0 reconnects); P2-14 deterministic replay of that raw L2 integrated 2026-11-01 (147/147 rows, independent full-depth digests match, byte-identical output across two runs); P2-15 bounded acquisition 2026-11-01 (30 min L2: 12,111 rows, 0 gaps, deterministic replay; 27.5 min concurrent live: 4,597 trades, 729 tickers, 23,380 Delta / 49,616 Deribit option rows; 14 d Binance + Bybit OI 8,064 rows each; 6 h Deribit trades 48,186 rows, 0 gaps; joins 3 verified bounded-live / 5 partial / 1 missing); P2-16 fast clock alignment + data gaps 2026-11-01 (the ~2.5 s Delta L2 "skew" proved to be a receive-clock error: Delta HTTP `Date` −2,908 ms vs a millisecond multi-venue consensus of +86 ms; the same feed now measures −177 ms with MAD 2 and trade-vs-book consistency peaks at +300 ms / +900 ms; J1 upgraded to VERIFIED on 2,163/2,163 overlap joins with 0 leakage, J6 downgraded to PARTIAL because option chains carry no event time; 1,243 Deribit option trades with full identity/IV; J9 still MISSING — Delta 404, Binance WS silently blocked, Bybit `liquidation.*` retired); production acquisition pending | See Phase 2 section and `docs/NEXT_SESSION.md` |
| Phase 3 | Feature, Mathematical & Label Validation | ✅ **COMPLETE (code/evidence level) 2026-11-05** | 11/11 validation checklist; 248 passed / 0 failed | 17-field Pandera contract (14 features) with `FEATURE_WARMUP_INCOMPLETE`; 6/6 dual-path math groups (OBI/OFI/CVD/RV/basis/OI) incl. 4-Greek finite-difference PASS; 6/6 auditor questions on 6 features + HMM/PELT regime review; 23 PIT triple-barrier labels (21 vertical / 2 upper), purged split 16/7; 3-pillar roles with reference-only execution blocked and Delta `DELTA_LOCAL_TRIGGER_CONFIRMED`; 7/7 scorer scenarios (94.21 TRADE / 77.55 WATCH / fail-closed on stale or low-quality states); 15/15 charts + report + CSV. Evidence: `data/reports/phase3_*` |
| Phase 4 | Custom Deterministic Replay & Execution Simulator | ✅ **COMPLETE 2026-11-06** | 12/12 replay invariants; 354 passed / 0 failed | 36,117 captured events → 14,349 feed events → 120 decisions (0 TRADE / 120 NO_TRADE); ledger hash `a5d064efdfb1f47a…` identical for run 1, run 2, a permuted run and a second process; 44-column `decision_ledger.parquet`; execution simulator with spread/depth/quote-age micro-gates inside `execution_gate`; hftbacktest, NautilusTrader and numba cross-checks; advisory-only AI root-cause ranking. Evidence: `data/reports/phase4_*` |
| Phase 5 | Live PAPER vs Replay Parity | ✅ **COMPLETE 2026-11-07** | 9/9 checklist; 427 passed / 0 failed | 7 parity levels exact (120/120 hash-equal, 0 mismatches, 0 missing); lossless journal round-trip (720 comparisons); 17 DIFF classes (16 roadmap + 1 three-pillar) declared/reachable, unknown field raises; 8/8 injected probes root at lowest level; river ADWIN; Prometheus 7 families + Grafana; NTP MEASURED + per-feed drift (2/4, every unmeasured justified); WS reconnect/gap/warmup synthetic probe; DuckDB 4 joins; historical journal diagnosed. Evidence: `data/reports/phase5_*`, `parity_summary.csv`, `docs/PHASE5_COMPLETE_SUMMARY_REPORT.md` |
| Phase 6 | Walk-Forward Backtesting & 30/90-Day Accumulation | ⚠️ **HARNESS COMPLETE — DECISION PATH UNDER REPAIR (`PARTIALLY_REPAIRED` 2026-11-11)** | Walk-forward/purged-CV/PBO/DSR/regime harness: verified. Decision kernel: **was a standalone OHLCV kernel**, audit verdict FAIL (11/12 allegations confirmed) | The 2026-11-10 execution (4 purged folds, 170 trades, expectancy −1.055447, PBO 0.0 / DSR 0.0, verdict `NOT_PROMOTED`) is the **STANDALONE_OHLCV_KERNEL_DIAGNOSTIC**, NOT institutional strategy performance. Step 2B: D-14 venue-contamination and D-15 wall-clock stamp fixed in code, single shared `build_institutional_score`, new `walkforward/pit_adapter.py`; `engine.py` kernel rewiring **NOT applied** and **all tests NOT_RUN** (command reviewer refused every `python`/`pytest` call). `30/90_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA`. Evidence: `docs/PHASE6_DECISION_PATH_AUDIT.md`, `docs/PHASE6_INTEGRATION_PREFLIGHT.md`, `docs/PHASE6_STEP2B_REPAIR_REPORT.md` |
| Phase 7 | ML Baseline, Shadow Validation & Controlled Retraining | 🔒 **BLOCKED** | Prerequisite is a *validated institutional* Phase 6 decision path, which is **not** in place (Step 2B `PARTIALLY_REPAIRED`; Step 2C remains) | Shadow mode only: no order authority, no autonomous threshold/risk changes; must be judged on the same purged walk-forward windows | — |
| Phase 7A | TFT Experiment | 🔒 Deferred | After P7 LightGBM OOS | — |
| Phase 7B | FinBERT Sentiment | 🔒 Deferred | Conditional on news requirement | — |
| Phase 7C | RL Execution Research | 🔒 Deferred | After P5+P7 | — |
| Phase 7D | GNN Order-Book Research | 🔒 Deferred | After P7C | — |
| Phase 8 | VPS Re-deployment, Recording, Backup, Restore | 🔒 BLOCKED | Depends on Phase 7 | — |
| Phase 9 | Final Activation Audit & AI Self-Improvement Loop | 🔒 BLOCKED | Depends on Phase 8 | — |

---

## Phase 6 — Walk-Forward Backtesting & 30/90-Day Accumulation (2026-11-09 run; executed 2026-11-10)

**Status:** ✅ COMPLETE at code/evidence/execution level. No live bot, orders, LIVE enablement,
gate/threshold change, bulk download, synthetic data, window substitution or commit.

| Item | Result |
|---|---|
| Run | `tools/phase6_run.py` over real stored series; `2026-11-10T07:26:43Z` → `07:29:57Z`, 194.126 s wall; `DECISION_STRIDE=15` declared (feature lookbacks and triple-barrier exits still use every 1m bar) |
| Provenance (GATE 2) | `assert_real_provenance()` PASS — Deribit 43,204 REAL (30.0021 continuous d), Delta 43,500 REAL (30.2076 d), Binance 18,720 PROXY (10.9993 d, reference-only), Delta L2 268 REAL snapshots |
| Walk-forward | 4 purged chronological folds (train 14 d / val 7 d / test 2 d; purge 62,000 ms; embargo 0; 2+2 samples purged per fold, 0 embargoed, 0 overlap) → 11,520 test decisions, 170 trades, net −179.426 USD, trade-weighted expectancy **−1.055447**; per-fold expectancy −1.663786 / −1.152089 / −0.983397 / −1.139694 |
| 30-day accumulation | Continuous real span 30.0028 d → 2,881 decisions, 13 trades, expectancy **−1.205934**, max DD **−15.677**, Sharpe **−30.646**, Sortino **−16.454**, RV 0.014363, VaR95 0.0018937, ES 0.0019136, fill 1.0, stale-block 0.001388, impl. shortfall **5.781 bps**, notional 13,000 USD, funding 0; gate rejects `NO_CONFIRMATION` 1,828 / `SCORE_BELOW_THRESHOLD` 755 / `DATA_QUALITY` 246 / `SCORE_WATCH` 39 / `SCORE_ABOVE_THRESHOLD` 13 |
| 90-day accumulation | **Measured shortfall, not fabricated**: requested 90.0 d, available continuous 30.0021 d, shortfall **59.9979 d**, `satisfied=False`, `evaluated=False` |
| Multiple testing | PBO (CSCV, 12 declared trials × 10 blocks, 252 splits) **0.000000**; DSR **0.000000** over 12 trials (observed per-period SR −1.604063 vs expected max SR₀ 1.664811; skew 1.352937, kurtosis 3.652090) → **not significant after deflation**; all 12 trial variants negative on every block |
| 8 regimes + drift | `volatility_regime` VOL_NORMAL 1,481 / VOL_LOW 718 / VOL_HIGH 459 / VOL_EXTREME 209 / UNKNOWN 14 → **8 drift points (ADWIN 6 + PELT 2)**; `data_quality_regime` DQ_CLEAN 2,877 / DQ_WARMUP 4; score stream **ADWIN 8**; REAL L2 microstructure 268 snapshots → `MICRO_BID_SKEW` 224 / `MICRO_ASK_SKEW` 44 + **2 OBI ADWIN points**; `spread_depth`, `funding_oi`, `options`, `liquidation`, `exchange_structure` and window-level microstructure are **UNKNOWN 100 %** because the primary Deribit 1m bars carry none of their inputs (degraded by design, never invented) |
| Checklist | **11/11 PASS** with per-item evidence strings (purge, embargo, train-only scaler, untouched test, declared trials, PBO/DSR, costs & fills, negative results, no single-metric promotion, no 24-day promotion, baseline acceptability) |
| Promotion | **`NOT_PROMOTED`** — expectancy after costs not positive (−1.205934); DSR gate not passed |
| Verification | `pytest tests/test_phase6_walk_forward.py -q` → **47 passed** in 16.15 s; full suite **NOT re-run in this pass** (last recorded 474 passed / 0 failed, 2026-11-09) |
| Deliverables | `data/reports/walk_forward_summary.csv` (4 folds + header), `30_day_validation.csv`, `90_day_validation.csv`, `regime_summary.csv` (13 rows), `phase6_robustness_and_pbo_dsr_report.md`, `phase6_walk_forward_and_accumulation_20261109.txt`; `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md`; MLflow experiment `phase6_walk_forward` |
| Known non-blocking defects (reported, not patched in this authorised pass) | (1) robustness MD renders `unsupported: None` for the block bootstrap although 6 CI rows were computed and never persisted; (2) evidence txt coverage lines print `None:` as the series name (`as_row()` calls it `series`); (3) `_summary_md()` is dead code with a stale evidence filename |

---

## Phase 5 — Live PAPER vs Replay parity (2026-11-07)

**Status:** COMPLETE at code/evidence level. No live bot, orders, LIVE enablement,
gate/threshold change, production acquisition, bulk download, subagent dispatch or commit.
The bounded P2-15 capture is read locally; Phase 2 (P2-08…P2-17) and Phase 3/4 artefacts are unchanged.

Two independently orchestrated pipelines consume the same canonical event stream: the Phase 4
batch `ReplayEngine` and the streaming `PaperSession` (arrival cursor plus the production
`PaperJournal` CSV boundary). The decision kernel is shared on purpose — parity proves the
orchestration and journal boundary are lossless, not that a duplicated model agrees with itself.

| Item | Result |
|---|---|
| Input | window 1793517478386..1793518078386; 13,016 feed events (974 dropped before origin); 120 decisions at 5,000 ms; config hash `a138c294…e668`; dataset checksum `9a9c6f13…093db` |
| 7 parity levels | L1 raw event / L2 market state / L3 feature / L4 score / L5 gate / L6 decision / L7 simulated execution — all compared=120 matched=120 ratio=1.000000, blake3 hash-equal, 0 mismatches, 0 missing; `all_exact=True`, `global_class=None` |
| Journal round-trip | 120 decisions → 120 rows; 720 comparisons; 0 value mismatches, 0 missing/extra rows; `exact=True` |
| DIFF taxonomy | 17 classes declared and reachable (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE` three-pillar); `classify_field` total over 40 fields, unknown field raises `UnclassifiedDivergence` instead of silent fallback |
| First-divergence investigator | causal ordering raw→state→feature→score→gate→decision→execution (lowest level = root); 8/8 injected probes attributed to that level's class, incl. causal chain state→score (root `DIFF_DELTA_TRIGGER`, downstream `DIFF_SCORER`); river ADWIN cluster detection |
| Instrumentation | Prometheus 7 families (52-line `.prom`) + valid 7-panel Grafana JSON; NTP MEASURED offset 36.324 ms / MAD 0.079 / 3 hosts; per-feed drift measured 2/4 (delta BOOK, deribit OPTION_CHAIN offset 0 margin 50), every unmeasured feed justified (binance OI 2 samples, delta TRADE MAD>750); 0 freshness-gate flips, 17 deferred pairs |
| WebSocket | 1,994 books, gap enforcement True, totals all-zero, 0 quarantined; synthetic probe fires (2 reconnects, 1 sequence gap, 1 snapshot resync, 2 warmup windows, 3 quarantined decisions) |
| DuckDB joins | 4 executed: exact id 120/120; as-of book 119/120 (1 unmatched left); journal temporal 120/120; Phase 4 temporal overlap 0 (no temporal overlap — not fabricated) |
| Historical PAPER journal | 712,378 rows all NO_TRADE; hard-blocked DELTA_STALE 218,379 / KILL_SWITCH 65,915 / DERIBIT_OPTIONS_STALE 1,098 / DATA_QUALITY 305; scorer-reached 426,680 best 74.5428 vs ≥80 (shortfall 5.457204); counterfactual ceiling 60.7616 (73/100 weight pts) / 81.7123 with +5 bonus → no model-version change promotes any to TRADE; first divergence `DELTA_STALE` (DIFF_DELTA_TRIGGER) at 2026-09-13T07:12:21.604429Z; 1 corrupt row accounted, 0 malformed; no temporal overlap with capture |
| Review | bounded Caveman review performed DIRECTLY in the main agent thread (no subagent dispatch per instruction); all 9 correctness-critical parity modules inspected — NO critical/major defect; verified implementation kept intact |
| Tests | Phase 5 focused **73 passed**; full suite **427 passed / 0 failed / 8 warnings** (was 354) |
| Checklist | **9/9 PASS** (`tools/phase5_run.py`) |
| Evidence | `data/reports/phase5_live_paper_vs_replay_parity_20261107.txt`, `parity_summary.csv`, `phase5_first_divergence_report.md`, `phase5_parity_audit.html`, `phase5_prometheus_metrics.prom`, `grafana_phase5_parity_dashboard.json`, `docs/PHASE5_COMPLETE_SUMMARY_REPORT.md` |

---

## Phase 4 — deterministic replay, complete execution simulator + cross-checks (2026-11-06)

**Status:** COMPLETE at code/evidence level. No live bot, orders, LIVE enablement,
gate/threshold change, production acquisition, bulk download, subagent or commit. The
production lake is untouched; Phase 4 replays the bounded capture.

| Item | Result |
|---|---|
| Replay inputs | 36,117 events (book 5,864 / trade 2,761 / option 27,104 / OI 288 / funding 100) → 14,349 feed events; window 600.0 s; 5,821 rows clock-skew normalized; reference receipt event+1,000 ms; config hash `c80d92be…b073f`; dataset checksum `9a9c6f13…a093db` |
| Determinism | ledger `a5d064efdfb1f47a939de1e17f70c6f3e9c77009f06cf3d40af8bb36aea993c5` for run 1 = run 2 = permuted input = second process; features `20fdb636…032406`; frames equal |
| 12 invariants | all PASS — hash identity, zero look-ahead, permutation-independent ordering, windowed cold-start + gap resets (90 s probe), post-reset `FEATURE_WARMUP_INCOMPLETE`, per-feature source timestamp/age, one primary + secondary reasons, three separate venue states, missing data never confirms, micro-gates inside `execution_gate` |
| Ledger | `data/reports/decision_ledger.parquet` — 44 columns, 120 rows; reasons `DERIBIT_OPTIONS_STALE` 110 / `FEATURE_INVALID:funding` 9 / `FEATURE_WARMUP_INCOMPLETE` 1; gates freshness 9/111, feature validity 0/120, risk 120/0, execution 0/120 |
| Execution simulator | Full coverage (market/limit, fees, spread, slippage, latency, partial fill, queue, resting, reject, stale context, inventory, MTM, funding, liquidation, impact, opportunity cost), 10 shortfall fields, PIT benchmark guard `QUOTE_NOT_KNOWABLE`; 0 fills because no TRADE decision |
| Cross-checks | hftbacktest FILLED 1.0 / 504 feed rows / RISK_ADVERSE / 1 ms; NautilusTrader 2 fills, realized −28.51331 = expected, residual 0.0; numba 2,000 rows bit-identical (0.0 diff) |
| Root cause (advisory) | 3 terminal reasons, 3 clusters, median shortfall 80.00 points, median trigger distance 0.03 bps, lineage `replay/engine.py::_score`; never feeds back into decisions |
| Review | one bounded read-only `caveman:cavecrew-reviewer` pass; cold-start reset, `market_structure` provenance ⇒ `INVALID`, `QUOTE_NOT_KNOWABLE` + 12 corrected tests, hft delete-then-add depth events, empty-book guard, checklist completeness |
| Deferred | `cvd_score` scaling, `cross_exchange` availability flag, `delta_fresh` string compare, venue substitution in `perp_trades`, `reference_only` re-check in replay, fabricated timestamps for source-less INVALID rows — all change trading semantics, none modified |
| Tests | Phase 4 focused **39 passed**; full suite **354 passed / 0 failed / 8 warnings** (27-75 s wall clock depending on cache/load) |
| Evidence | `data/reports/phase4_replay_and_execution_validation_20261106.txt`, `decision_ledger.parquet`, `no_trade_summary.csv`, `gate_summary.csv`, `trade_summary.csv`, `execution_summary.csv`, `phase4_no_trade_root_cause_report.md`, `replay_audit.html` |

---

## Phase 3 — feature, mathematical & label validation (2026-11-05)

**Status:** COMPLETE at code/evidence level. No live bot, orders, LIVE enablement,
gate/threshold change, production acquisition, bulk download or commit. Deribit/Binance
stay reference-only; only Delta can execute.

| Item | Result |
|---|---|
| Scope & provenance | Phase 1 store 712,378 rows (BTC 356,155 / ETH 356,223) → BTC-only 353,605 analysed; lake filtered to `delta=BTCUSD`, `binance=BTCUSDT`, `deribit=BTC`, `deribit_perp=BTC-PERPETUAL`; Phase 1 BTC baseline max score 73.61, 0 rows ≥75 |
| Contract (P3-01) | 17 fields, 14 features, Pandera strict `coerce=False`; warmup row → `FEATURE_WARMUP_INCOMPLETE` (`valid_after = last_reset + lookback`) |
| Math groups (P3-02…P3-08) | 6/6 dual-path PASS: OBI 0.484561 (Polars/NumPy), OFI −8,390 (Polars/Python, 0 gaps), CVD −956 (Polars/DuckDB), RV variance 2.5608e−06 (annualized 0.4145, ACF/ADF/GARCH), basis −4.1693e−04, OI Δ −2.3399e−04; 4-Greek finite-difference PASS on ATM CALL 78,500 |
| GEX labels (P3-09) | `UNSIGNED_OI_GAMMA`, `ASSUMED_SIGN_GEX`, `DEALER_GEX_UNOBSERVED` emitted on every GEX artifact |
| Auditor + regime | 6 features × 6/6 PASS; series phase1 n=12,031, perp n=287 (1 h overlapping), trade n=124 (5th-trade horizon); regime 3 states / 3 changepoints PASS |
| Labels (P3-10) | 11 fields, 23 labels (2 UPPER / 21 VERTICAL), validation valid, purged split 16/7 no crossing; bid/ask path declared as mid ± 1 bp because the store has no quote columns |
| 3-pillar + scorer (P3-11) | channels options_flow 59.07, oi_funding 52.37, market_structure 45.00, order_flow 41.29, footprint 41.18; reference-only execute → `REFERENCE_SIGNAL_ONLY`; Delta trigger `DELTA_LOCAL_TRIGGER_CONFIRMED`; 7/7 scenarios: 94.21 TRADE, 77.55 WATCH, stale/quality/conflict/fallback all NO_TRADE; wired state 45.61 NO_TRADE |
| Charts | 15/15 deterministic views → `phase3_audit_charts.html` (Plotly JS inlined, offline) and `.png` (5×3 contact sheet) |
| Tests | focused Phase 3 **97 passed**; full suite **248 passed / 0 failed** (`38.62 s` inside the runner) |
| Reviewer | one bounded read-only `caveman:cavecrew-reviewer` pass; both 🔴 findings fixed (boolean-vs-string gate chart; 1 h price lookback), plus audit zero-fill, trade knowledge-time remap, P3-08 finite-difference wiring, IV unit, offline Plotly, and sequence-gap window |
| Evidence | `data/reports/phase3_feature_and_label_validation_20261103.txt`, `phase3_audit_charts.html`, `phase3_audit_charts.png`, `feature_quality_summary.csv`; runner `tools/phase3_run.py` |

---

## Phase 1 — evidence verification (2026-10-25)

**Status:** COMPLETE WITH DOCUMENTED LIMITATIONS. Full report:
`docs/PHASE1_EVIDENCE_VERIFICATION.md`. Bounded verification only; no code, config,
trading logic, acquisition or external review was run.

| Scope | VERIFIED | PARTIAL | UNVERIFIED | BLOCKED |
|---|---:|---:|---:|---:|
| Phase 1 requirements (21) | 15 | 6 | 0 | 0 |
| Mandatory channel bullets (51) | 44 | 7 | 0 | 0 |

After correcting two report-accuracy PARTIALs (A2, V6), the residual requirement
position is **17 VERIFIED / 4 PARTIAL**: runtime BUY_CALL/BUY_PUT (A4), runtime PAPER
lifecycle (V8), failure-type separation for execution/infrastructure (V10), and
end-to-end lineage (L1). Runtime artifacts predate the source commits, so the exact
historical code/config version is unknown; local PAPER logs do not prove VPS behavior.

**Phase 2 entry gate:** 0/7 fully met; 3 partial (#2 chain synchronization, #4 calendar,
#7 manifests); 4 not met (#1 Delta execution-price truth, #3 trade IDs/sequence,
#5 decision ledger + traceable candidate, #6 forward labels). Local ingestion/PIT/
quality work remains valid; strategy analytics and labels must not assume the gate is
satisfied.

**Corrected claims:** daily 2026-09-16 = 85,631 (not 86,231); Delta matrix summary
9 CONSUMED / 1 COLLECTED-BUT-UNUSED / 4 ABSENT / 6 BROKEN; roadmap has 18 Delta bullets
(20 is the expanded matrix row count); max score 74.5428 means “not reached in the
sample”, not “mathematically unreachable”; flip-disagreement range 0.4–33.535%;
R-07 multiplier/settlement are assumptions; R-15 has no IV surface but a design-only
matched-GEX diagnostic; 28 weight points deweighted on 712,377/712,378 rows; component
fields are raw scores, not weighted contributions (219,783 zero / 426,680 nonzero /
65,915 blank).

**Existing findings:** PIT F1 fixed/verified; CodeRabbit major `quality.py:51` and four
minors open; `assert_no_leakage()` fail-open residual open but unreachable from the
public path.

---

## Phase 2 — PARTIAL (checkpoint 2026-10-24; PIT fix 2026-10-25)

**Status:** PARTIAL. Data-lake core implemented, unit-tested and smoke-tested.
Production acquisition has not started. `D:\Crypto_Algo_Resources\data\phase2`
is initialized with the 10 required layers and **0 files**. No download or
background job is running.

### Requirement status (P2-01…P2-09)

| ID | Requirement | Status | Evidence / limitation |
|---|---|---|---|
| P2-01 | Required storage layout | IMPLEMENTED; data pending | `storage/phase2/lake.py`; 10 layers initialized under `D:/Crypto_Algo_Resources/data/phase2` |
| P2-02 | Tardis access verified (account, coverage, cost) | BLOCKED | Public site reachability only; no account/purchase/API; requires user authorization |
| P2-03 | Delta native coverage mapped | MAPPED + smoke-verified; production capture pending | REST products/ticker/trades/option chain/candles probed; no historical L2 |
| P2-04 | Deribit native coverage mapped | MAPPED + smoke-verified; 2-day candle chunking implemented 2026-10-31 | Instruments/perp ticker/book summary/option ticker/funding/chart/trades probed; 14-day candle range now collected in seven 2-day windows (20,160 bars/instrument) |
| P2-05 | Canonical event fields | IMPLEMENTED + tested | `storage/phase2/schema.py`, schema 2.0.0; 33 fields + provenance/unit fields; null-not-zero |
| P2-06 | Mandatory PIT joins | IMPLEMENTED + unit/smoke tested; 3/9 joins smoke-verified; production acceptance pending | `storage/phase2/pit.py`; ASOF on receive time; MISSING/STALE/FUTURE_EVENT_TIME/JOINED; stale+future leakage ordering fixed and regression-tested 2026-10-25; roadmap reconciled to nine joins J1-J9 on 2026-10-31 (`docs/PHASE2_RECONCILIATION_20261031.md`) |
| P2-07 | Proxy permanently tagged | IMPLEMENTED + tested | Binance/Bybit normalizers set `proxy_only=true`, `live_signal_allowed=false`; quality gate |
| P2-08 | Missing data explicit failure | IMPLEMENTED + unit/integration tested; production acceptance pending | `storage/phase2/quality.py`; missing stays null; critical flags quarantine. Flag mismatch (CodeRabbit major M1) fixed and regression-tested 2026-10-29: negative bid/ask size and negative open interest are INVALID and quarantined with originals preserved |
| P2-09 | Manifest/checksums versioned | IMPLEMENTED + tested; production manifests pending | `ManifestStore`; SHA-256 raw/normalized; per-dataset versions |

### Current bounded task — P2-08 negative size/OI quarantine (2026-10-29)

**Status:** FIXED + VERIFIED. `CRITICAL_FLAGS` generated `NEGATIVE_BID_SIZE`,
`NEGATIVE_ASK_SIZE` and `NEGATIVE_OPEN_INTEREST` (`quality.py:213-216`) but listed only
`NEGATIVE_SIZE` / `NEGATIVE_OI`, so `_is_critical()` was false and those rows stayed
`PARTIAL` instead of `INVALID` — no quarantine. The three generated names were added to
`CRITICAL_FLAGS`; every existing flag is unchanged.

Regression tests (`NegativeSizeQuarantineTests`) ingest Delta ticker payloads through
`sources.normalize_delta_ticker` → `validate_rows` (pipeline `delta_ticker_live` spec) →
`NormalizedWriter` Parquet on D: temp. Before fix: **1 failed / 1 passed**
(`'PARTIAL' != 'INVALID'`). After: **12 passed** (new + quality classes), **35 passed**
(Phase 2 file), **6 failed / 59 passed** (full suite, same six Phase 1 baseline
failures). Verified: three negatives → `INVALID`, `report.invalid=3`,
`quarantined_total=3`, reasons in the quarantine sample, original values kept in the
stored INVALID rows, accepted subset excludes them; zero sizes stay `0.0`/`REAL`;
missing sizes/OI stay null/`REAL`. Ruff introduces no new finding; mypy has 19
pre-existing errors outside the changed block. Evidence:
`data/reports/phase2_p2_08_negative_size_20261029.txt`. No scoring, threshold, risk,
execution or exchange-routing behavior touched; Phase 2 remains PARTIAL.

### Completed — P2-10 historical candle pagination + archive freshness (2026-10-31)

**Status:** FIXED + SMOKE-VERIFIED. Evidence: `data/reports/phase2_p2_10_historical_20261031.txt`.
No trading, scoring, risk, execution or exchange-routing logic touched; no J1-J9 wiring;
no production lake write; all acquisition output under `D:/Crypto_Algo_Resources/tmp`.

Two defects were proven from stored artifacts before any change:
1. **Pagination.** Both candle collectors issued one request for the whole window, so each
   venue returned its cap. The 2026-10-24 historical smoke held exactly 4,000 Delta bars and
   5,001 Deribit bars per instrument against a derived expectation of 20,160 (14 d × 1,440).
2. **Archive freshness.** `max_event_lag_ms` is a live latency budget but was applied to
   archive rows, so 2,091 of 40,320 Binance klines and all 366 Binance funding rows were
   `STALE_EVENT` → `PARTIAL`, with funding showing 0 valid rows.

Fix: new `storage/phase2/historical.py` (`plan_time_chunks`, `dedupe_rows`,
`expected_bar_count`, `missing_intervals`, `ARCHIVE_CHUNK_MS = 2 days`); Delta/Deribit 1m
candles now collect in seven 2-day windows, dedupe on `(symbol, event_timestamp_utc)` and
record per-instrument `bar_coverage`; `DatasetSpec.freshness_mode` (`live`/`archive`)
restricts the `STALE_EVENT` rejection to live feeds while still recording `lag_ms`; seven
archive datasets were switched to `archive` and their artificial lag ceilings removed.
Live specs keep their original budgets.

Results: 12 new tests (red → green), Phase 2 file **47 passed**, full suite
**6 failed / 71 passed** with the same six Phase 1 baseline failures. Fresh 14-day smoke:
Delta 40,320 rows (20,160/instrument, 0 missing, 0 boundary duplicates), Deribit 40,322
rows (20,161/instrument, 12 inclusive-end boundary duplicates removed), `stale_rows = 0`
across every dataset, zero invalid/partial. Same-data offline A/B: klines 1,049 → 0 stale,
funding 366 → 0 stale and 0 → 366 valid. Binance `2026-10-28` daily klines are absent
upstream (HTTP 404 for both symbols, re-confirmed) so that 1,440-bar gap is reported, not
filled. All three wired PIT joins report `MISSING_INPUT` in a historical-only root; no join
was forced and no leakage assertion bypassed.

### Completed — Phase 2 join/dataset reconciliation (2026-10-31)

**Status:** DONE (read-only). Report: `docs/PHASE2_RECONCILIATION_20261031.md`.
No code, download, installation, bot, order or LIVE/PAPER change; tests not rerun
because nothing executable changed (last suite: 6 failed / 59 passed, 2026-10-29).

- **Nine joins, not eight.** `docs/roadmap_raw.txt:341-350` has nine mandatory-join
  bullets. No artifact records an eight-item list; the only earlier count is "three
  joins" (pipeline-wired). The ninth is inferred to be **J9 liquidation event time ↔
  receipt time** — the terminal bullet and the only join with no data/normalizer.
  Inference is labelled as such, not presented as verified.
- **Join matrix:** 3 smoke-verified (J3 Deribit option↔underlying, J5 Deribit
  reference↔Delta execution, J6 event/receive/decision), 5 partial (J1 ticker proxy/no
  L2, J2 no execution events, J4 fields only, J7 no settlement time, J8 no OI
  publication join), 1 missing (J9). Mechanism is the join-agnostic `asof_join()`;
  only three named pairs are wired in `Pipeline._pit_evidence()`.
- **Data inventory:** production lake 0 files; smoke roots verified row counts,
  event-time ranges and SHA-256 manifests (live manifest v8, historical v16); E:
  `datasets/` holds ~4.2 GB of Phase 1 PAPER/derived CSVs reusable as baselines only.
- **Coverage gaps:** Delta execution price/L2/trades-with-IDs/liquidations/funding
  history and Deribit order book/liquidations absent for 14 days; Delta/Deribit candles
  cover 66.6 h/83.3 h instead of 14 days; Binance klines 14 d and funding 61 d, Bybit
  funding 13.7 d / OI 16.6 h / trades 2 min are proxy-only; OKX BLOCKED (DNS);
  Tardis BLOCKED (no account).
- **Roadmap tools:** DuckDB/PyArrow/Pandera/PyYAML/ccxt/aiohttp present in the D venv;
  Polars, NumPy/SciPy, websockets, DVC, python-docx and pydeps absent from the venv
  (Polars/NumPy/SciPy exist only in system Python). Full Phase 0-9 table in report §4.
- **Validation items:** 11 VERIFIED, 4 PARTIAL, 2 MISSING (compression benchmark,
  liquidation semantics).
- **Acquisition manifest:** 18 deduplicated items with official/free-source feasibility
  and prerequisites (report §6). No purchase is authorized.

### Completed task — PIT stale+future leakage (2026-10-25)

**Status:** FIXED + VERIFIED. Roadmap P2-06 requires the latest record available at or
before the decision timestamp and states "No future record enters an earlier decision."
At `storage/phase2/pit.py:67-73` the ordered `CASE` checked staleness before future
event time, so a stale+future row became `STALE`; `join_summary()` then reported
`leakage_rows=0` and `assert_no_leakage()` passed.

Fix: reordered the `CASE` so `FUTURE_EVENT_TIME` is tested before `STALE`; `MISSING`
(null receive timestamp) remains first. No other production change.

Regression test
`PointInTimeJoinTests::test_stale_and_future_event_is_leakage_not_stale` failed before
the fix (`'STALE' != 'FUTURE_EVENT_TIME'`). Results: before **1 failed / 9 passed** in
the PIT class; after **10 passed** (PIT), **33 passed** (Phase 2 file), and
**6 failed / 57 passed** in the full suite with the same six Phase 1 baseline failures.
Ruff with pre-existing UP/I001 rules isolated: all checks passed; mypy with explicit
package bases and ignored missing stubs: success. Evidence:
`data/reports/phase2_pit_regression_20261025.txt`.
No trading, scoring, threshold, risk or execution behavior is involved. Phase 2 remains
PARTIAL; production acquisition has not started.

### Implementation completed

- `config/phase2.yaml` — lake root, 14-day/900 s coverage, poll intervals, HTTP
  retry/backoff/rate limit, BTC/ETH asset map, PIT tolerances, proxy policy.
- `storage/phase2/schema.py` — canonical event schema 2.0.0 and coercion.
- `storage/phase2/lake.py` — immutable raw JSONL/blob capture, content-addressed
  Parquet/Zstd normalization, versioned manifests.
- `storage/phase2/quality.py` — dataset contracts, anomaly flags, quarantine.
- `storage/phase2/pit.py` — point-in-time joins with explicit staleness/leakage.
- `storage/phase2/historical.py` — historical window helpers: 2-day chunk planner,
  boundary dedupe, derived expected bar counts and missing-interval detection.
- `storage/phase2/sources.py` — Delta/Deribit native normalizers; Binance/Bybit
  proxy normalizers (proxy-only).
- `tools/phase2_pipeline.py` — `init|historical|live|report|all`; HTTP `Date`
  clock calibration; bounded acquisition; PIT evidence; coverage report.
- `tests/test_phase2_data_lake.py` — 47 deterministic tests, all passing (7 PIT
  regression tests added 2026-10-25; 2 P2-08 quarantine tests 2026-10-29; 8 chunking +
  4 archive-freshness tests 2026-10-31).

### Tests actually run

- `pytest tests/ -q` (2026-10-24): **6 failed / 50 passed in 3.34 s**.
- `pytest tests/ -q` (2026-10-25, PIT fix): **6 failed / 57 passed in 2.66 s**.
  PIT class **10 passed**; Phase 2 file **33 passed**.
- `pytest tests/ -q` (2026-10-29, P2-08 fix): **6 failed / 59 passed in 2.63 s**.
  New quarantine class **2 passed**; Phase 2 file **35 passed**.
- `pytest tests/ -q` (2026-10-31, P2-10 fix): **6 failed / 71 passed in 3.09 s**.
  New chunking + archive classes **12 passed**; Phase 2 file **47 passed**.
- 24 pre-existing tests + 26 Phase 2 tests = 50 at the 2026-10-24 baseline; 7 PIT
  regression tests added 2026-10-25, 2 P2-08 tests 2026-10-29 and 12 P2-10 tests
  2026-10-31 → 47 Phase 2 tests and 71 passing total.
- The 6 failures are exactly the known Phase 1 baseline failures
  (`test_freshness_and_backtest_truth.py` ×2,
  `test_institutional_microstructure.py` ×4). None was hidden, skipped or modified.

### Smoke evidence (not acceptance evidence)

| Root | Result |
|---|---|
| `D:\Crypto_Algo_Resources\tmp\phase2_smoke2` | 20 s live: Delta chain 814 valid, Deribit chain 1,722, Delta trades 181, Deribit perp 20, Delta ticker 40; PIT zero leakage |
| `D:\Crypto_Algo_Resources\tmp\phase2_hist_smoke` | 14 d historical, pre-P2-10: Delta candles 8,000 / Deribit 10,002 (capped, short coverage); Deribit trades 2,000 (507 sequence-gap flags); Binance klines 40,320 but 2,091 false `STALE_EVENT`; Binance funding 366 all `STALE_EVENT`; Bybit funding 84/OI 400/trades 2,000 |
| `D:\Crypto_Algo_Resources\tmp\phase2_p2_10_smoke` | 14 d historical, post-P2-10 (fresh root): Delta 40,320 (2 × 20,160, 7 chunks, 0 dupes), Deribit 40,322 (2 × 20,161, 7 chunks, 12 dupes removed), Binance klines 37,440 (13/14 days, 2026-10-28 404 upstream), funding 366, aggTrades 100,000, Bybit 84/400/2,000 — **`stale_rows = 0` on every dataset**, all 16 datasets valid; PIT joins 3 × `MISSING_INPUT` (historical-only root) |

No production dataset has been acquired; no partial download exists.

### Pending fixes

**Reconciliation completed 2026-10-31** (`docs/PHASE2_RECONCILIATION_20261031.md`):
nine joins, dataset inventory and tool coverage are now recorded; do not re-inventory
them. **P2-08 fixed 2026-10-29** (`CRITICAL_FLAGS` now includes `NEGATIVE_BID_SIZE`,
`NEGATIVE_ASK_SIZE`, `NEGATIVE_OPEN_INTEREST`). **P2-10 fixed 2026-10-31** (2-day candle
chunking + `freshness_mode="archive"`; evidence
`data/reports/phase2_p2_10_historical_20261031.txt`). The four minor CodeRabbit findings
and the `assert_no_leakage()` fail-open hardening note remain open and were not touched.

**Next bounded task (not started):** rerun the 20-second live smoke on a fresh D: root
now that candles and archive freshness are repaired, to confirm live freshness separation
is untouched and ticker dedupe behaves; keep it isolated from the production lake. Do not
execute it automatically.

1. ~~Chunk Delta and Deribit candles into 2-day windows~~ **DONE 2026-10-31**.
2. ~~Widen archive staleness thresholds for Binance klines/funding~~ **DONE 2026-10-31**
   (replaced by `freshness_mode="archive"`; live budgets preserved).
3. Verify/document Deribit `trade_seq` gaps; do not repair.
4. Document Delta missing trade IDs (6 expected duplicate flags).
5. Re-run live smoke after ticker dedupe patch.
6. Check standalone `report()` wall-clock output.
7. Retry reference calendar with corrected clock/official URL.
8. Implement liquidation normalizer/semantics (closes join J9).
9. Record compression/partition benchmark.
10. Write `docs/PHASE2_REQUIREMENTS_CHECKLIST.md`.
11. Wire the remaining mandatory joins once data exists: J4 (option quotes ↔ OI ↔
    expiry ↔ strike ↔ multiplier), J7 (funding ↔ actual settlement time), J8 (OI
    observation ↔ publication/update time), and J1 L2 side (trades ↔ quotes/L2).
12. Run production historical/live/report acquisition.
13. Final suite, ruff/mypy, docs and manifest updates.

### Blockers

- OKX DNS resolution fails; no OKX data.
- Tardis account/coverage/cost not verified; purchase not authorized.
- Delta public trades carry no trade_id/sequence.
- Historical L2/tick flow is not recoverable from candles or REST snapshots.
- Liquidation feeds not yet implemented.
- Reference calendar PARTIAL (Fed SSL clock failure, BLS 404).

### Next exact action

Pending items 1-2 are complete (2026-10-31) and the 14-day historical smoke on
`D:\Crypto_Algo_Resources\tmp\phase2_p2_10_smoke` reached full candle coverage with zero
false staleness. Next: fix items 3-4 (document Deribit `trade_seq` gaps and Delta missing
trade IDs), re-run the 20-second live smoke on a fresh D: root, and only after that run
`historical --days 14`, `live --seconds 900` and `report` against the production lake.
Join/dataset inventory and the acquisition manifest are already recorded in
`docs/PHASE2_RECONCILIATION_20261031.md`. See `docs/NEXT_SESSION.md` for exact commands
and Git state.

---

## Phase 1 — COMPLETE (2026-10-20)

### Work completed

- [x] Traced the full live path: entry → config → adapters → normalization/state →
  features → scorer → Deribit reference / Delta trigger → risk/freshness/kill switch
  → execution/PAPER.
- [x] Inventoried 20 Delta channels, 18 Deribit channels, and 28 derived channels with
  CONSUMED / COLLECTED-BUT-UNUSED / ABSENT / BROKEN / PROPOSED-ONLY classifications.
- [x] Enumerated all NO_TRADE reasons and established the top-level gate precedence.
- [x] Root-caused the four baseline failure clusters with exact arithmetic.
- [x] Inspected existing PAPER journals and engine logs (read-only) to separate static
  findings from runtime evidence.
- [x] Finalized Phase 2 data requirements and a prioritized 22-item correction backlog.
- [x] Completed the Phase 1 acceptance checklist.
- [x] Confirmed no production code, threshold, risk limit, or execution behavior changed.

### Deliverables

| Deliverable | File |
|---|---|
| Architecture/dependency map | `docs/PHASE1_ARCHITECTURE_MAP.md` |
| Channel-consumer matrix | `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md` |
| NO_TRADE / gate map | `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md` |
| Baseline failure root cause | `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md` |
| Decision/log evidence | `docs/PHASE1_DECISION_LOG_EVIDENCE.md` |
| Phase 2 data requirements | `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` |
| Correction backlog | `docs/PHASE1_CORRECTION_BACKLOG.md` |
| Acceptance checklist | `docs/PHASE1_ACCEPTANCE_CHECKLIST.md` |

Supporting evidence: `data/reports/phase1_probe.json`,
`data/reports/phase1_log_probe*.json`, `data/reports/phase1_test_rerun.txt`.

### Key findings

1. **No trades, ever (in the audit window).** 712,378 signals over 2026-09-13…27;
   all `NO_TRADE`; 0 candidates, 0 futures trades, 0 options trades. Max score 74.54,
   below the 75 watch and 80 trade thresholds.
2. **Delta execution price is absent.** Official WS subscribes only `ob_l1`, `ob_l2`,
   `trades`; mark/last/index are forced zero. Only 2 of 626,201 reference-price rows
   had non-zero mark/last. Futures entries cannot be priced (`DELTA_PRICE_MISSING`).
3. **Configured strategy ≠ live score.** Four weighted components worth 28 points
   (options flow, structure, order flow, footprint) plus the liquidation source status
   are `DEWEIGHTED_0` on 712,377/712,378 rows.
4. **Scorer asymmetry and confirmation denominator defects.** Bullish 94.1 vs bearish
   38.9; neutral metric dilutes confirmation to 9.09 instead of 100; absolute price/OI
   levels are treated as BULLISH; `_change_direction` is missing.
5. **Freshness conflation.** `delta_fresh` is CVD tape activity, not execution ticker
   freshness; score build calls `get_options_chain` unconditionally.
6. **GEX/Deribit caveats.** Primary GEX is Deribit; Delta chain only gates flip
   agreement. `gex_valid` means eligible rows, not exchange Greeks. `flip_valid` true
   in 1.46% of rows; Delta/Deribit flips disagree 14–21%.
7. **Options risk bypass.** Options PAPER entries bypass execution intelligence,
   event risk, final freshness, and EV; LIVE options remains fail-closed.
8. **Event risk is funding-window-only.** Major expiry/FOMC/CPI are unsupported.
9. **Evidence gaps.** Journals lack gate-stage IDs, event-risk state, weight masks,
   data ages, and order/fill lifecycle. One corrupt signal row; metrics/trades CSVs
   header-only; lifecycle DB 0 events.
10. **Operational churn.** 1,132 process starts and 130 Delta-stale kill activations
    (52 re-arms) across the log window; journal gap 2026-09-23…26.

### Tests

- Baseline suite re-run: **6 failed / 24 passed in 1.57 s** — identical to Phase 0.
- Failures: 2× `get_options_chain` AttributeError; 2× scorer asymmetry; 1× neutral
  denominator; 1× missing `_change_direction`.
- No test was modified, skipped, or made green by threshold changes.
- Evidence: `data/reports/phase1_test_rerun.txt`.

### Pending / blocked

- **Direction-specific BUY_CALL/BUY_PUT runtime proof:** static code verified; no
  candidate ever reached options selection. Requires a controlled PAPER candidate in
  a later phase.
- **Event-risk runtime behavior:** not recorded in any journal; only futures execution
  gate reads it; requires ledger instrumentation.
- **VPS/production logs:** not supplied; runtime claims scoped to local PAPER artifacts.
- **Phase 2 data:** not acquired; Delta execution truth, synchronized chains, IDs/
  sequences, event calendar, and labels are prerequisites.

### Next exact action

Stop here. Await user review of Phase 1. When authorized, begin Phase 2 by:

1. Reading `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` and
   `docs/PHASE1_CORRECTION_BACKLOG.md`.
2. Creating the Phase 2 storage layout and manifests (roadmap P2-01…P2-09).
3. Verifying Delta native channel coverage (execution price first) and Deribit chain
   coverage without enabling LIVE trading or paid accounts.

**No Phase 2 work, scoring fix, or strategy change is authorized by this checkpoint.**

---

## Phase 0 — COMPLETE (historical summary)

- 12/12 requirements met; source manifest for 5 documents; requirement classifier and
  SVR-01…SVR-12; baseline commit `30b7e68` tagged `BASELINE-AUDIT-PRE-P0`.
- Baseline evidence: 6 failed / 24 passed tests; 122 ruff issues (informational).
- D-venv prepared under `D:\Crypto_Algo_Resources\venvs\v33`.
- Evidence: `data/reports/source_manifest.json`, `requirement_classifier.md`,
  `run_manifest.json`; `docs/ROADMAP_REQUIREMENTS.md`.

---

## Tool registry — P2-11 (2026-10-31)

Registry only: no installs, downloads, upgrades, code or production writes. Full detail
in `docs/TOOL_REGISTRY.md`; per-task workflow added to `AGENTS.md`.

| Phase | Entries | Installed | Functional | Used | Missing / unverified |
|---|---:|---:|---:|---:|---:|
| 0 | 11 | 10 | 10 | 8 | 1 (Docling; alternative satisfied) |
| 1 | 9 | 6 | 6 | 5 (+Graft substitute) | 3 (pydeps substituted; Prometheus conditional-absent; JupyterLab absent) |
| 2 | 15 | 12 | 11 | 8 | 4 (Tardis, OKX, DVC, BLAKE3) + 3 installed-unused + websockets unwired |
| **Total** | **35** | **28** | **27** | **21** | **8** |

Phase 2 completion gaps: `websockets` absent from `D-venv` (live capture is REST polling),
DVC absent (custom content-addressed manifests instead), Tardis unlicensed, OKX DNS-blocked,
Pandera/Polars/NTP installed but unused. Phase 3+ tools remain absent as expected.

---

## Bounded market-data acquisition — P2-15 (2026-11-01)

Free, read-only acquisition plus verification. No orders, strategy/risk/execution change,
install, paid source, production-lake write or commit. Evidence:
`data/reports/phase2_p2_15_acquisition_20261101.txt`; joins
`D:\Crypto_Algo_Resources\tmp\p2_15_join_evidence.json`.

| Check | Result |
|---|---|
| L2 capture | 30.0 min, 12,112 frames → 12,111 rows (BTCUSD 5,864 / ETHUSD 6,247), 2 snapshots + 12,109 updates; sequence gaps 0, checksum mismatches 0, invalid books 0, crossed 0, duplicates 0, reconnects 0, liveness gaps 0 |
| L2 replay | 12,111/12,111 rows, 2 segments, 0 out-of-order, 0 identity conflicts; row_digest `d71dd0e0…`; final books BTC 2,401/1,911, ETH 1,591 ask levels |
| Concurrent live | 27.5 min: 729 Delta tickers, 4,597 Delta trades (5 stale), 23,380 Delta chain (23,272 valid), 1,478 Deribit perp tickers, 49,616 Deribit chain (46,168 valid / 3,438 MISSING_BBO); errors `[]` |
| Binance/Bybit OI | 8,064 rows each / 14 d, 5 min, 0 invalid, 0 gaps; proxy-only |
| Deribit trades | 48,186 rows / 6 h; BTC 37,577 and ETH 10,609 contiguous `trade_seq`, 0 gaps |
| Pagination defects | Binance forward paging fixed (1,000 → 8,064 rows); Deribit row order fixed (11,619 false gaps → 0); overlap cursor prevents same-ms loss |
| J1 real L2↔trades | 4,367/4,367 joined at ≤753 ms availability in the 25-min overlap; venue-event guard flags 4,358 due to ~2.5 s Delta WS clock skew (p50 +2,595 ms) — **superseded by P2-16**: this was an unguarded availability join, the evidence file holds 20 JOINED / 4,358 FUTURE, and the "2.5 s" was receive-clock error |
| Other joins | J3 49,616/49,616 joined; J5 593/729 joined (129 stale, 3 missing, 4 future); J7 funding on 8 h grid (Binance 366/366, Bybit 84/84); J8 publication==event 100 %; J9 still no liquidation dataset |
| Join tally | **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING** |
| Tests / lint | 76 passed (three Phase 2 suites, 3.71 s); ruff findings all pre-existing typing/style |
| Production lake | Untouched |

Phase 2 remains PARTIAL: no 14-day Delta/Deribit L2, options-chain history or liquidations;
OKX blocked; Tardis unlicensed. Production acquisition still needs explicit approval.

---

## Fast clock alignment + data gaps — P2-16 (2026-11-01)

Measurement + bounded free acquisition. No orders, strategy/risk/execution change, install,
paid source, production-lake write or commit. Evidence:
`data/reports/phase2_p2_16_clock_20261101.txt`; joins
`D:\Crypto_Algo_Resources\tmp\p2_16_join_evidence.json`.

| Check | Result |
|---|---|
| Clock root cause | P2-15 seeded receive time from Delta's HTTP `Date`; re-measured **−2,908.5 ms** (MAD 1,005, 1 s resolution). Multi-venue **body** consensus **+86 ms** (MAD 29, 6 samples, 3 venues, none dropped) |
| L2 skew | Same feed: P2-15 −2,595 ms → P2-16 **−177 ms** (MAD 2, n=4,024, p05 −186 / p95 −171); 2,418 ms of the old figure was receive-clock error |
| Independent check | Trade inside L2 spread: BTC 86.10 % at δ=0 vs **91.46 % at +300 ms**; ETH 72.7 % vs **87.67 % at +900 ms** |
| Alignment | `clock.align_table` writes aligned + guard columns, raw untouched (test-asserted); noisy-venue rejection in `sample_reference_clocks`; `pit.py` unchanged |
| Fresh captures | 600 s live: 2,373 trades / 261 Delta tickers / 8,350 Delta chain / 17,380 Deribit chain / 600 Deribit perp tickers; 600 s L2: 4,024 rows, 0 gaps / 0 checksum / 0 crossed / 0 reconnects |
| New data | Deribit option trades 6 h: **1,243 rows / 307 instruments**, 0 invalid, 10 price-jump, `trade_id` + `sequence_id` + `implied_volatility` 100 % |
| Delta limits | liquidation / funding-history / history-trades paths all 404; `/v2/trades` 200 without identity; `/v2/time` 404 |
| J9 | Delta 404; Binance WS silent (REST 200); Bybit `liquidation.*` retired; Bybit `allLiquidation.*` OK but 0 events in 360 s (control topic proved the socket); OKX retried — DNS resolves but TLS to the resolved IP times out. Still MISSING |
| Joins | **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING** — J1 VERIFIED (2,163/2,163, 0 leakage, ≤624 ms), **J6 PARTIAL** (no event time on 8,350 Delta / 17,380 Deribit chain rows), J3 17,380/17,380 raw guard, J5 95.0 % at 2 s / 98.5 % at 5 s |
| Tests / lint | 69 focused tests passed; full suite 122 passed / 6 pre-existing failures; ruff: no new finding |
| Production lake | Untouched |

Phase 2 remains PARTIAL: J9 has no dataset, J2/J4/J7/J8 rest on vendor limits, and no
14-day L2 / options-chain history exists. Production acquisition still needs explicit approval.

---

## Direct online Phase 2 verification — P2-17 (2026-11-01)

Bounded public-endpoint data pulled straight from the internet (90 s live capture + REST
slices; no bulk downloads, no subagents). No orders, LIVE enablement, trading/risk/execution
change, install or commit. Evidence: `data/reports/phase2_p2_17_online_verification_20261101.txt`;
joins `D:\Crypto_Algo_Resources\tmp\p2_17_join_evidence.json`; lake
`D:\Crypto_Algo_Resources\data\phase2` (61 files, 6.5 MB).

| Check | Result |
|---|---|
| Clock | UTC consensus from 3 venue bodies **+78 ms** (MAD 15); Delta L2 **−155 ms** (MAD 2, n=558, guard 50 ms), Deribit perp ticker **−74 ms** (MAD 34, n=90, guard 102 ms); persisted per row as aligned + guard columns, raw untouched |
| Live capture | 90.7 s: Delta 274 trades / 18 tickers / 558 L2 rows / 1,682 chain; Deribit 90 perp tickers / 3,476 chain / 1,738 instrument specs; Bybit `allLiquidation` 0 data frames |
| Historical | Binance funding 200, Bybit funding 200, Binance OI 576, Bybit OI 400, Deribit funding 144 (hourly series) |
| J1 | **VERIFIED** 175/175, 0 leakage, age 1–749 ms (secondary full window 176/274; 98 prints predate the L2 start) |
| J2 | **UNAVAILABLE_BY_VENUE** — Delta publishes no execution/fill endpoint |
| J3 | **VERIFIED** 3,476/3,476, 0 leakage, 1.24–1.92 s |
| J4 | **VERIFIED** 3,476/3,476 vs official `contract_multiplier` (Delta `/v2/products`, Deribit `/public/get_instruments`), 0 leakage |
| J5 | **VERIFIED** 175/176 (99.43 %), 0 leakage, 13–2,680 ms |
| J6 | **PARTIAL** 5,158/5,158 ordered on aligned receive, `VENUE_NO_EVENT_TIMESTAMP` — option chains carry no venue event time |
| J7 | **VERIFIED** 218/218 settlement-boundary joins; 126 Deribit hourly observations excluded as non-settlements instead of snapped up to 4 h |
| J8 | **PARTIAL** 976/976, 0 leakage — publication is interval-end, flagged `PROXY_ONLY` |
| J9 | **UNAVAILABLE_BY_VENUE** — Delta 404s, Binance blocked, Deribit none, Bybit live stream 0 events in 90 s; normalizer + receipt-time join wired and schema-probed |
| Tally | **5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE**; every join executed twice with matching content-multiset digests |
| Defects fixed | J4 join-time re-stamping → per-symbol fetch receipt; Deribit hourly funding snapped to 8 h grid → 60 s tolerance + `SETTLEMENT_OFF_GRID` (TDD); J1/J5 guard used as ASOF key (leakage impossible by construction); repeated poll snapshots deduped (72 dropped) |
| Tests / lint | 92 focused passed; full suite 145 passed / 6 pre-existing Phase 1 failures (0 regressions); ruff: no new logical finding |
| Production lake | Untouched; compact verified datasets only under `D:\Crypto_Algo_Resources\data\phase2` |

Phase 2 stands at 5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE — the remaining gaps are
vendor data availability, not code. Phase 1B may start (6 baseline failures + NO_TRADE root
cause) on explicit request; production acquisition still needs approval.

---

## Historical L2 deterministic replay — P2-14 (2026-11-01)

Read-only replay of the P2-13 raw L2 JSONL into Phase 2 storage. No download,
network request, install, production lake write or change to trading/risk logic.
Evidence: `data/reports/phase2_p2_14_l2_replay_20261101.txt`.

| Check | Result |
|---|---|
| New code | `storage/phase2/l2_replay.py` (hash-verified raw framing, `symbol:seq` dedupe, fail-closed segmenting, full-depth digest); `tools/phase2_pipeline.py` `l2-replay --raw-root`; `tests/test_l2_replay.py` (15 tests) |
| Input | P2-13 raw JSONL reused (`a41349db…0201707`, 148 lines); nothing re-downloaded |
| Replay | 148 frames → 147 rows, 2 snapshots + 145 updates, 2 segments; rc=0, 0.5 s, no network |
| Validity | sequence gaps 0, checksum mismatches 0, invalid books 0, duplicates 0, identity conflicts 0, out-of-order 0, updates-before-snapshot 0 |
| Full depth | BTCUSD 2,373/1,868 levels (best 77713.0/77713.5); ETHUSD 1,521/1,539 (best 2266.00/2266.05); digests `c84f85d0…` / `7479bf0f…` |
| Independent rebuild | 147/147 rows matched on top-10 levels, BBO, sizes, depth counts, venue event ms; final digests identical (script does not import the replay module) |
| Determinism | second run: identical Parquet sha256 `2060cab3…b6b57ea`, row_digest `ed29177e…3ed94`, logical sha256 `42fc9514…a03f4b3` |
| Quality | 147 valid / 0 invalid; flags `{}`; `live_signal_allowed=False` on all rows; archive freshness mode |
| Tests / lint | `pytest tests/test_l2_replay.py tests/test_delta_l2.py -q` → **29 passed**; ruff clean on new files; pipeline at 36 pre-existing findings |
| Coverage | one 20 s capture, 2 symbols, 19.477 s; no Delta historical L2 archive, no Tardis licence, no Deribit L2 — gap declared, not filled |

Phase 2 remains PARTIAL: real historical L2 coverage is still a single 20 s capture,
and production acquisition needs explicit approval.

---

## Delta L2 WebSocket capture — P2-13 (2026-11-01)

Bounded 20-second read-only capture of Delta's `ob_updates` channel on the new public
socket into a fresh temp root `D:\Crypto_Algo_Resources\tmp\phase2_p2_13_l2_20261101`
(run `20261101T024952Z-11768`). Market data only; no orders; no installs. Evidence:
`data/reports/phase2_p2_13_delta_l2_20261101.txt`.

| Check | Result |
|---|---|
| Channel | `ob_updates`; legacy `l2_orderbook` deprecated (final notice 2026-10-31). Snapshot first, then `[[price,size]]` updates (size 0 removes) |
| Integrity gates | `seq` must be previous+1 per symbol; `cs` CRC32 over top-10 ask/bid levels; `ts` epoch µs with 1.4e15–2.5e15 guard |
| Capture | 148 frames → 148 raw records (1 ack + 147 `ob_updates`); 2 snapshots / 145 updates; 147 rows (BTCUSD 73 / ETHUSD 74) |
| Validity | sequence gaps 0, checksum mismatches 0, checksum missing 0, invalid books 0, updates-before-snapshot 0, liveness gaps 0, reconnects 0, transport/venue errors 0 |
| Sequence recount | BTCUSD 4182482→4182554, ETHUSD 4126493→4126566; non-contiguous transitions 0 |
| Raw immutability | 235,683 B JSONL, per-line payload SHA-256 mismatches 0; raw sha256 `a41349db…0201707` |
| Normalized | 147 valid / 0 invalid / 0 partial; duplicates 0, crossed 0, stale 0, future 0; `checksum_ok` true 147/147; parquet sha256 `47ac25bb…b95615c` |
| Fail-closed | Gap/checksum/invalid book → reset + resubscribe, counters only, no derived row; backoff 0.5/1.0/2.0 s capped 5 s, max 3 reconnects |
| Tests | `tests/test_delta_l2.py` **14 passed**; with `tests/test_phase2_data_lake.py` **61 passed** in 1.29 s; ruff clean on new files |
| Not verified | Single clock sample (local 1,248 ms behind venue → negative lag, within 5 s guard); top-10 levels only in normalized rows; non-JSON frames not raw-captured; no sustained uptime test |

Phase 2 remains PARTIAL: no production acquisition, no production lake write
(`D:\Crypto_Algo_Resources\data\phase2` still 0 files).

---

## Live freshness & dedupe — P2-12 (2026-10-31)

Bounded 20-second live smoke on a fresh temp root
`D:\Crypto_Algo_Resources\tmp\phase2_p2_12_live_20261031` (run id
`20261031T152635Z-8396`), reusing the existing Delta/Deribit pipeline. Market data only;
no orders. Evidence: `data/reports/phase2_p2_12_live_20261031.txt`.

| Check | Result |
|---|---|
| Datasets | 8 live datasets, all `freshness_mode=live`, duplicates 0, future-dated 0 |
| Freshness gate | Active: `delta_trades_live` reported `STALE_EVENT: 65` of 157 prints (max lag 72,133 ms) — gate not softened |
| Fresh data | `delta_ticker_live` max lag 3,031 ms (10 rows); `deribit_perp_ticker_live` max lag 963 ms (20 rows) |
| Ticker dedupe | 38 polls → 28 `repeat_observations_dropped` → 10 unique rows |
| Trade dedupe | 500 raw prints → 157 unique (BTC 81 / ETH 76), key = symbol+timestamp+price+size |
| Source timestamps | Original exchange `event_timestamp_utc` preserved and distinct from receive/local time (e.g. ETHUSD event 1793460398485, receive 1793460400057) |
| PIT joins | 3/3 OK: ticker 10 rows, trade 157, Deribit option 1,770; leakage 0, independent post-check 0 look-ahead, max ages 1,970 / 4,076 / 1,074 ms |
| Tests | `tests/test_phase2_data_lake.py` focused run: **17 passed / 30 deselected** in 2.60 s |
| Not verified | Clock-offset samples 0 (NTP diagnostics absent); Delta trades carry no `trade_id`; 94 option rows `MISSING_BBO`; REST polling only (websockets unwired) |

Project-level `data/manifests` and `data/reports/phase2` were replaced by this run; P2-10
copies are preserved at `D:\Crypto_Algo_Resources\tmp\phase2_p2_10_smoke\`. Phase 2 remains
PARTIAL: production acquisition not authorized.

---

## Environment state

| Resource | Path | Status |
|---|---|---|
| System Python | `C:\Users\Human\AppData\Local\Programs\Python\Python312\python.exe` | 3.12.10 |
| D-venv | `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` | 3.12.10 / pytest 9.1.1 |
| Project data | `E:\V33_Complete_Download\V 3.3\datasets` | Existing PAPER journals/logs |
| Audit probes | `D:\Crypto_Algo_Resources\tmp` | Source scripts; outputs copied to `data/reports` |
| Tardis | — | NOT VERIFIED (Phase 2 dependency) |
| VPS logs | — | NOT SUPPLIED |

---

## Phase 1B — toolchain, baseline fixes, NO_TRADE diagnosis (2026-11-03)

**Status:** COMPLETE. No trading-logic, threshold, risk or execution change; no live bot,
orders, LIVE, acquisition, Phase 3 start, bulk download, subagent or commit.

| Check | Result |
|---|---|
| Installed toolchain (`D-venv`) | polars 2.1.0, scipy 1.18.1, statsmodels 0.15.0, hypothesis 6.170.14, websockets 17.4, blake3 1.0.11, dvc 3.67.1, shap 0.54.1, mapie 1.6.0, hmmlearn 0.3.3, ruptures 1.1.10, scikit-learn 1.9.1, river 0.26.1, lightgbm 4.7.0, optuna 5.0.0, mlflow 3.17.2; support: duckdb 1.5.6, pyarrow 25.0.1, numpy 2.5.4, pandas 3.1.0, pytz 2026.6 — all import-verified |
| Baseline root causes | freshness separation in `main_async.build_score_inputs`; bearish conviction mirroring in `InstitutionalScorer`; neutral metrics removed from the confirmation denominator in `_aggregate_scores`; `_change_direction` implemented (first observation NEUTRAL); test double completed |
| Tests | focused 9 passed; full **151 passed / 0 failed** (was 145 / 6) |
| NO_TRADE buckets | data stale 219,477 (30.81 %), score failure 426,680 (59.90 %), kill switch 65,915 (9.25 %), feature invalid 305 (0.04 %), other four buckets 0 |
| Near-miss | max final score 74.54; median 30.80 pts below WATCH; 716 rows within 5 pts of WATCH, 1,137 within 10, 23,781 within 20; 0 within 5 of TRADE |
| Freshness | 218,379 Delta-stale rows (~215.8 h); Deribit chain stale 1,098 rows; capture gaps up to 68.70 h; wall-clock coverage 61.57 %; 130 kill-switch firings, all `DELTA_STALE` |
| Counterfactual | nearest prior scored state for Delta-stale rows has median 43.36, i.e. freshness alone would not have produced a WATCH |
| Reference vs trigger | J1 Delta trade→L2 100 % (175/175); J5 Deribit reference→Delta execution 99.43 % (175/176); Deribit availability is not the bottleneck |
| Evidence | `data/reports/phase1b_no_trade_and_baseline_fix_20261101.txt`, `no_trade_summary.csv`, `gate_summary.csv`; `docs/TOOL_REGISTRY.md` §2A for the seven Institutional Roadmap Upgrades |
| Next | Phase 3 on explicit request; Phase 2 remains PARTIAL on vendor data availability |

---

## Open dependencies

| Item | Required by | Status |
|---|---|---|
| Delta execution-price source | Phase 2 / C-01 | OPEN — official WS lacks mark/last |
| Synchronized Delta + Deribit chains | Phase 2 / D5 | OPEN |
| Trade IDs / sequence / aggressor | Phase 2 / D7 | OPEN |
| Event calendar | Phase 2 / C-09 | OPEN |
| Tardis account/coverage | Phase 2 | NOT VERIFIED — source-verification only |
| VPS/production logs | Later | NOT SUPPLIED |
| Direction-specific runtime proof | Phase 4/5 | BLOCKED on candidate generation |

---

## Guardrails in force

- No threshold or gate is lowered to force trades.
- No LIVE order path is enabled while C-01/C-06/C-09 are open.
- No synthetic backfill presented as observed data.
- No paid data, hosted uploads, or accounts without explicit authorization.
- No new dependencies or datasets on `C:`.
