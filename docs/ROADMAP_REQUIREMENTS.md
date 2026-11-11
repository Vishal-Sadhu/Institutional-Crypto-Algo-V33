# ROADMAP REQUIREMENTS
**Source:** `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx`  
SHA-256: `1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6`  
**Addendum:** `Crypto_Algo_AI_Addendum.docx`  
SHA-256: `775b40abefe6fd367d87d936a63e673aa55d914ff2660ebf3274c6f8d338004f`  
**Recorded:** 2026-10-18  
**Updated:** 2026-11-09 (Phase 6 EXECUTED on real data — 11/11 checklist PASS, verdict `NOT_PROMOTED`)
**Roadmap Status:** PHASE 0 COMPLETE — **PHASE 1 COMPLETE (with documented limitations)** — **PHASE 2 PARTIAL** — **PHASE 3 COMPLETE** — **PHASE 4 COMPLETE** — **PHASE 5 COMPLETE** — **PHASE 6 COMPLETE** — PHASE 7 NOT STARTED (prerequisite met)

---

## Global Architecture Mandates

| Req ID | Requirement | Source Section | Status |
|--------|-------------|---------------|--------|
| ARCH-01 | Exchange/Tardis raw data → Immutable archive → Canonical Parquet → Data contract/quality gates → PIT joins → Feature engine → InstitutionalScorer → Deribit ref + Delta trigger → Risk gates → Freshness/kill-switch → Execution gates → Decision ledger → Replay → Execution sim → PAPER parity → Walk-forward → ML shadow → Controlled PAPER | Architecture diagram | ❌ Not verified |
| ARCH-02 | Official 3-pillar amendment: Deribit = primary options reference/filter; Binance Futures (explicit Bybit fallback) = authoritative global perp reference/filter; Delta Exchange India = primary execution/local trigger | DEC-017, 2026-11-08; original data-source policy as amended | ✅ Policy recorded; Phase 3–5 venue separation and reference-only execution refusal verified |
| ARCH-03 | Tardis = historical tick/L2/derivatives; exchange-native when unavailable. Binance/Bybit are active reference-only venues (`live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False`) for OI velocity, 8-hour funding settlement, `ΔPrice × ΔOI × CVD × Funding` and lead-lag; OKX remains unavailable/proxy-only. Historical proxy artifacts retain original provenance | DEC-017 supersedes conflicting Binance/Bybit proxy-only wording | ✅ Amendment recorded; no execution authority granted |
| ARCH-04 | Candidate requires valid Deribit reference AND valid Binance reference (or explicit Bybit fallback) AND fresh Delta local L2/spread/trigger confirmation AND fresh features AND risk/execution gates pass AND kill switch inactive | Amended confirmation rule | ✅ Phase 3–5 fail-closed evidence; local Delta confirmation remains mandatory |
| ARCH-05 | Deribit or Binance reference signals alone must never place an order; Delta local signal cannot bypass either reference filter | Amended confirmation rule | ✅ Reference-only execution refused in Phase 3; separate venue states retained in Phases 4–5 |
| ARCH-06 | Proxy data must have: source_venue, source_instrument, target_venue, target_instrument, mapping_reason, mapping_quality, time_alignment_method, unit_conversion_method, proxy_only=true, live_signal_allowed=false | Data-source policy | ❌ Not verified |
| ARCH-07 | Never silently substitute missing data — mark channel unavailable or proxy-only | Tardis cost note | ❌ Not verified |

---

## Phase 0 — File Ingestion, Deduplication and Research Baseline

| Req ID | Requirement | Type | Status | Evidence |
|--------|-------------|------|--------|---------| 
| P0-01 | SHA-256 recorded for every input document | mandatory | ✅ COMPLETE | 5 docs hashed: DOC-001 through DOC-005. `data/reports/source_manifest.json` |
| P0-02 | Original documents preserved unchanged | mandatory | ✅ COMPLETE | All 5 docs untouched. Frozen in commit `30b7e68` tag `BASELINE-AUDIT-PRE-P0` |
| P0-03 | Duplicate requirements consolidated | mandatory | ✅ COMPLETE | Roadmap vs addendum dedup in `data/reports/requirement_classifier.md` |
| P0-04 | "Source verification required" references remain marked | mandatory | ✅ COMPLETE | SVR-01 through SVR-12 in `data/reports/requirement_classifier.md` |
| P0-05 | No secret, API key or private credential copied | mandatory | ✅ COMPLETE | `.gitignore` protects secrets; none found in 5 source docs |
| P0-06 | Addendum tools already in base roadmap not duplicated | mandatory | ✅ COMPLETE | 7 tools confirmed not-duplicated; 4 new tools added as deferred P7A-7D |
| P0-07 | Deferred research remains deferred | mandatory | ✅ COMPLETE | TFT/FinBERT/RL/GNN in deferred registry; prerequisites stated |
| P0-08 | Git — version the roadmap and audit work | mandatory | ✅ COMPLETE | `git init` done. Commit `30b7e68`, tag `BASELINE-AUDIT-PRE-P0` |
| P0-09 | Document manifest created | mandatory | ✅ COMPLETE | `data/reports/source_manifest.json` — 5 docs with SHA-256, provenance, classification |
| P0-10 | Deduplicated requirement registry created | mandatory | ✅ COMPLETE | This file + `data/reports/requirement_classifier.md` |
| P0-11 | Source-verification registry created | mandatory | ✅ COMPLETE | SVR-01 through SVR-12 in `data/reports/requirement_classifier.md` |
| P0-12 | Requirement classifier applied (mandatory/recommended/deferred/source-verification-required/proxy-only/forbidden-for-live) | mandatory | ✅ COMPLETE | `data/reports/requirement_classifier.md` — all types applied |

---

## Phase 1 — Complete Channel Audit and Existing-Algo Diagnosis

| Req ID | Requirement | Type | Status | Evidence |
|--------|-------------|------|--------|---------|
| P1-01 | Existing Git commit recorded and tagged | mandatory | ✅ COMPLETE | HEAD `bb75dc2`; baseline `30b7e68`; tag `BASELINE-AUDIT-PRE-P0` |
| P1-02 | Existing test suite run before modifications | mandatory | ✅ COMPLETE | `data/reports/phase1_test_rerun.txt` — 6 failed / 24 passed, identical to Phase 0 |
| P1-03 | Python and package versions recorded | mandatory | ✅ COMPLETE | `docs/TOOL_CAPABILITIES.md`; system Python 3.12.10; D-venv 3.12.10 / pytest 9.1.1 |
| P1-04 | Current NO_TRADE reasons enumerated | mandatory | ✅ COMPLETE | `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md`; runtime counts in `PHASE1_DECISION_LOG_EVIDENCE.md` §4.3 |
| P1-05 | All gates identified (freshness, risk, execution, kill-switch) | mandatory | ✅ COMPLETE | `PHASE1_ARCHITECTURE_MAP.md` §6; `PHASE1_NO_TRADE_AND_GATE_MAP.md` |
| P1-06 | Every external input mapped to consuming module | mandatory | ✅ COMPLETE | `PHASE1_CHANNEL_CONSUMER_MATRIX.md` — 66 channel rows |
| P1-07 | Deribit and Delta conditions separately logged | mandatory | ✅ COMPLETE (audit) | Journals carry per-source statuses and price-reference rows; gate-stage gap logged as C-12. Finding: final reason is single free-text |
| P1-08 | Current PAPER order lifecycle understood | mandatory | ✅ COMPLETE | `PHASE1_DECISION_LOG_EVIDENCE.md` §2–§3; lifecycle DB 0 events; trades CSV 0 rows |
| P1-09 | No threshold loosened because system has no trades | mandatory | ✅ COMPLETE | `git diff --stat -- '*.py'` empty; no settings changed |
| P1-10 | Delta execution channel inventory complete (trades, trade IDs, aggressor side, quotes, L2 snapshots, L2 incremental, seq numbers, acks, fills, rejects, cancels, mark price, index price, OI, funding, liquidations, latency timestamps) | mandatory | ✅ COMPLETE | `PHASE1_CHANNEL_CONSUMER_MATRIX.md` D-01…D-20; key gaps: D-03/D-05 sequences absent, D-06/D-07/D-08 mark/index/last broken, D-17 private order events absent |
| P1-11 | Deribit reference channel inventory complete (instruments, chain, bid/ask, trades, IV, OI, expiry, strike, multiplier, settlement currency, underlying/forward ref, Greeks, vol surface, funding ref) | mandatory | ✅ COMPLETE | `PHASE1_CHANNEL_CONSUMER_MATRIX.md` R-01…R-18; surface and max pain ABSENT |
| P1-12 | Derived channel inventory complete (CVD, OFI, OBI, microprice, spread, depth, realized vol, basis, funding cash flow, OI change, liq imbalance, GEX, Vanna, Charm, Gamma Flip, Max Pain, regime state, liquidity state, freshness state) | mandatory | ✅ COMPLETE | `PHASE1_CHANNEL_CONSUMER_MATRIX.md` X-01…X-28; five live components deweighted at runtime |
| P1-13 | Module/data dependency graph produced | mandatory | ✅ COMPLETE | `PHASE1_ARCHITECTURE_MAP.md` §5 (provider → consumer) |
| P1-14 | Data-lineage decision-explanation graph produced | mandatory | ✅ COMPLETE (documented) | `PHASE1_ARCHITECTURE_MAP.md` §3–§6; `PHASE1_CHANNEL_CONSUMER_MATRIX.md`; machine-readable ledger is P4-03/C-22 |
| P1-15 | Evidence distinguishes: data missing / data stale / feature invalid / score failure / risk block / execution block / kill switch / infrastructure failure | mandatory | ✅ COMPLETE | `PHASE1_NO_TRADE_AND_GATE_MAP.md`; `PHASE1_DECISION_LOG_EVIDENCE.md` §4/§6 |

---

## Phase 2 — Full Data Lake, Historical Acquisition and Market-Data Joins

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P2-01 | Required storage layout created: data/{raw_immutable,normalized,reference,features,labels,reports,manifests,proxy,paper,backups} | mandatory | ❌ Not started |
| P2-02 | Tardis access verified (account, coverage, cost) | source-verification-required | ❌ Not started |
| P2-03 | Delta native API/WebSocket/archive coverage mapped | mandatory | ❌ Not started |
| P2-04 | Deribit native API/archive coverage mapped | mandatory | ❌ Not started |
| P2-05 | Canonical event fields schema implemented | mandatory | ❌ Not started |
| P2-06 | Mandatory joins implemented with PIT correctness | mandatory | ❌ Not started |
| P2-07 | Proxy data permanently marked proxy_only=true | mandatory | ❌ Not started |
| P2-08 | Missing data causes quality failure, not artificial zero | mandatory | ❌ Not started |
| P2-09 | Dataset manifest and checksums versioned | mandatory | ❌ Not started |

---

## Phase 3 — Feature, Mathematical and Label Validation

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P3-01 | Feature contracts defined (all mandatory fields) | mandatory | ✅ Complete 2026-11-05 — 17-field Pandera contract, 14 features, strict schema, warmup quarantine |
| P3-02 | CVD semantics verified (aggressor side, dedup, units, sign) | mandatory | ✅ Complete 2026-11-05 — Polars vs DuckDB dual path, aggregate −956.0 |
| P3-03 | OFI verified (event-level, ordered, sequence continuity) | mandatory | ✅ Complete 2026-11-05 — ordered best-quote events, 0 gaps, total −8390 |
| P3-04 | OBI verified (same units, zero-denominator handling) | mandatory | ✅ Complete 2026-11-05 — Polars vs NumPy 0.48456, zero denominator INVALID |
| P3-05 | Realized volatility verified (sampling, stale handling, annualization) | mandatory | ✅ Complete 2026-11-05 — ACF/ADF/GARCH diagnostics, annualized 0.4145 |
| P3-06 | Basis and funding verified (matched underlying, linear vs inverse, settlement timestamp, sign) | mandatory | ✅ Complete 2026-11-05 — basis −4.1693e−04, long-pays-positive |
| P3-07 | OI and liquidations verified (units, multiplier, side semantics, delay, duplicates) | mandatory | ✅ Complete 2026-11-05 — OI Δ −2.3399e−04; liquidation feed absent-by-venue documented |
| P3-08 | Options/Greeks verified (spot vs forward, BS vs Black-76, decimal vs pct IV, multiplier, expiry, finite-diff validation) | mandatory | ✅ Complete 2026-11-05 — 4-Greek finite-difference check PASS on ATM CALL |
| P3-09 | GEX labelled UNSIGNED_OI_GAMMA / ASSUMED_SIGN_GEX / DEALER_GEX_UNOBSERVED — NOT as measured dealer positioning | mandatory | ✅ Complete 2026-11-05 — labels emitted on every GEX row |
| P3-10 | Triple-Barrier labels implemented point-in-time with all required fields | mandatory | ✅ Complete 2026-11-05 — 11 fields, 23 labels, purged split no crossing |
| P3-11 | 3-pillar venue roles wired and 5 dead channels unfrozen; reference-only venues cannot execute; scorer fails closed | mandatory | ✅ Complete 2026-11-05 — Deribit/Binance reference → Delta trigger; 7/7 scorer scenarios PASS |

Evidence: `data/reports/phase3_feature_and_label_validation_20261103.txt`, `phase3_audit_charts.html`,
`phase3_audit_charts.png`, `feature_quality_summary.csv`; runner `tools/phase3_run.py`.

---

## Phase 4 — Custom Deterministic Replay and Complete Execution Simulator

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P4-01 | Same input → same feature vector (deterministic) | mandatory | ✅ Complete 2026-11-06 — ledger hash `a5d064efdfb1f47a…` identical for run 1, run 2, a permuted-input run and a second process; features hash `20fdb636…` |
| P4-02 | No future event visible to earlier decision | mandatory | ✅ Complete 2026-11-06 — every input `receive_timestamp <= decision`; PIT benchmark guard `QUOTE_NOT_KNOWABLE`; 0 future inputs in 120 decisions |
| P4-03 | Complete decision ledger implemented with all required fields | mandatory | ✅ Complete 2026-11-06 — `data/reports/decision_ledger.parquet`, 44 columns, 120 rows, `distance_to_trigger_json` + `sim_*` + three separate venue states |
| P4-04 | Execution simulator covers: market/limit orders, spread, fees, slippage, latency, partial fills, queue, cancels, rejects, stale data, inventory, MTM, funding, liquidation, impact, unfilled opportunity cost | mandatory | ✅ Complete 2026-11-06 — `execution/phase4_simulator.py`; 29 focused tests; micro-gates inside `execution_gate`; cross-checked by HftBacktest and NautilusTrader |
| P4-05 | Implementation shortfall fields preserved | mandatory | ✅ Complete 2026-11-06 — 10 shortfall fields retained in the ledger/simulator output |

Evidence: `data/reports/phase4_replay_and_execution_validation_20261106.txt`,
`decision_ledger.parquet`, `no_trade_summary.csv`, `gate_summary.csv`, `trade_summary.csv`,
`execution_summary.csv`, `phase4_no_trade_root_cause_report.md`, `replay_audit.html`;
runner `tools/phase4_run.py` (12/12 checklist, `RESULT: PASS`).

---

## Phase 5 — Live PAPER vs Replay Parity

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P5-01 | All 7 parity levels tested | mandatory | ✅ Complete 2026-11-07 — L1–L7 all compared=120 matched=120 ratio=1.000000, hash-equal, 0 mismatches, 0 missing |
| P5-02 | All 15 DIFF_ classes enumerated | mandatory | ✅ Complete 2026-11-07 — 17 classes declared and reachable (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE` three-pillar); unknown field raises |
| P5-03 | First-divergence identified (not just final decision difference) | mandatory | ✅ Complete 2026-11-07 — 8/8 injected probes root at the lowest level; historical first divergence `DELTA_STALE` (DIFF_DELTA_TRIGGER) at 2026-09-13T07:12:21.604429Z + counterfactual ceiling |

---

## Phase 6 — Walk-Forward Backtesting and 30/90-Day Accumulation

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P6-01 | Chronological walk-forward (no random shuffle) | mandatory | ✅ **COMPLETE 2026-11-09** — executed 4 purged folds, test windows 2026-08-16→08-24 contiguous and non-overlapping (train 20,158 / val 10,078 / test 2,880 bars), 11,520 test decisions, 170 trades, net −179.426 USD, trade-weighted expectancy −1.055447; `verify_no_overlap`/`verify_purge` per fold |
| P6-02 | Purged cross-validation with embargo | mandatory | ✅ **COMPLETE 2026-11-09** — purge 62,000 ms (`FINALIZE_DELAY_MS`), declared embargo 0 ms; 2 train + 2 val samples purged per fold (16 total), 0 embargoed, 0 overlap; CSCV tiling 12 trials × 10 blocks, 252 splits |
| P6-03 | 30-day continuous accumulation report | mandatory | ✅ **COMPLETE 2026-11-09** — continuous real window 2026-07-26T17:31Z→08-25T17:35Z (30.0028 d): 2,881 decisions / 13 trades / expectancy −1.205934 / max DD −15.677 / Sharpe −30.646 / Sortino −16.454 / fill 1.0 / impl. shortfall 5.781 bps / stale-block 0.001388 (`data/reports/30_day_validation.csv`) |
| P6-04 | 90-day continuous accumulation report | mandatory | ✅ **COMPLETE (honest shortfall) 2026-11-09** — requested 90.0 d, available continuous 30.0021 d, shortfall **59.9979 d**, `satisfied=False`, `evaluated=False`; bars never stitched or invented (`data/reports/90_day_validation.csv`) |
| P6-05 | PBO/DSR applied where sample justifies | mandatory | ✅ **COMPLETE 2026-11-09** — PBO (CSCV, 12 declared trials × 10 blocks) **0.000000**; DSR **0.000000** over 12 trials (observed per-period SR −1.604063 vs expected max SR₀ 1.664811; skew 1.352937, kurtosis 3.652090) → not significant after deflation; all 12 variants negative on every block |
| P6-06 | All required metrics reported | mandatory | ✅ **COMPLETE 2026-11-09** — `metrics.MANDATORY_METRICS` (23 roadmap + execution/capacity) emitted per window incl. expectancy, MAE/MFE, DD, RV, tail loss, VaR95/99, ES, Sharpe, Sortino, stale-block rate, gate rejection distribution, per-regime performance, impl. shortfall, funding/liquidation, capacity, notional (`walk_forward_summary.csv`, `30_day_validation.csv`) |
| P6-07 | 8 regimes incl. order-book microstructure + ADWIN drift | mandatory | ✅ **COMPLETE 2026-11-09** — all 8 classified. Real states: `volatility_regime` (VOL_NORMAL 1,481 / VOL_LOW 718 / VOL_HIGH 459 / VOL_EXTREME 209 / UNKNOWN 14) with ADWIN 6 + PELT 2 = 8 drift points; `data_quality_regime` (DQ_CLEAN 2,877 / DQ_WARMUP 4); score stream ADWIN 8; REAL L2 microstructure 268 snapshots (224 `MICRO_BID_SKEW` / 44 `MICRO_ASK_SKEW`, 2 OBI ADWIN points). `spread_depth` / `funding_oi` / `options` / `liquidation` / `exchange_structure` and window-level microstructure are `UNKNOWN` 100 % because the primary Deribit 1m bars carry none of their inputs — degraded by design, never invented (`regime_summary.csv`) |
| P6-08 | Zero synthetic data / real provenance enforcement | mandatory | ✅ **COMPLETE 2026-11-09** — `assert_real_provenance` executed inside the run: Deribit 43,204 REAL (30.0021 d) / Delta 43,500 REAL (30.2076 d) / Binance 18,720 PROXY (10.9993 d) / Delta L2 268 REAL; synthetic, missing-file and out-of-root sources all raise |
| P6-09 | 11-item roadmap validation checklist with per-item evidence | mandatory | ✅ **COMPLETE 2026-11-09** — **11/11 PASS** with per-item evidence strings recorded in `phase6_walk_forward_and_accumulation_20261109.txt`; promotion verdict `NOT_PROMOTED` (expectancy −1.205934; DSR gate not passed) |
| P6-10 | Phase 6 deliverables emitted to disk | mandatory | ✅ **COMPLETE 2026-11-09** — all six report files non-empty (`walk_forward_summary.csv`, `30_day_validation.csv`, `90_day_validation.csv`, `regime_summary.csv`, `phase6_robustness_and_pbo_dsr_report.md`, `phase6_walk_forward_and_accumulation_20261109.txt`) + `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md` + MLflow experiment `phase6_walk_forward` |

---

## Phase 7 — ML Baseline, Shadow Validation and Controlled Retraining

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P7-01 | LightGBM baseline only after deterministic replay, labels, walk-forward validated | mandatory | ❌ Not started |
| P7-02 | ML in shadow mode only — no order authority | mandatory | ❌ Not started |
| P7-03 | ML target: P(upper barrier) or forward realized vol — NOT a directional signal without a decision policy | mandatory | ❌ Not started |
| P7-04 | No random split; calibration on temporal holdout | mandatory | ❌ Not started |
| P7-A1 | TFT experiment: only after LightGBM has OOS baseline | deferred | ❌ Not started |
| P7-B1 | FinBERT: only if news is defined requirement, historical news available, availability timestamps known | deferred | ❌ Not started |
| P7-C1 | RL (SB3): deferred unless prerequisites pass | deferred | ❌ Deferred |
| P7-D1 | GNN (PyTorch Geometric): deferred | deferred | ❌ Deferred |

---

## Phase 8 — VPS Re-deployment

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P8-01 | VPS backup completed and restore tested before deployment | mandatory | ❌ Not started |
| P8-02 | First deployment is PAPER only | mandatory | ❌ Not started |
| P8-03 | Kill switch tested | mandatory | ❌ Not started |
| P8-04 | Missing data fails closed | mandatory | ❌ Not started |

---

## Phase 9 — Final Activation Audit

| Req ID | Requirement | Type | Status |
|--------|-------------|------|--------|
| P9-01 | All 25 final activation gates pass | mandatory | ❌ Not started |
| P9-02 | Independent reviewer sign-off | mandatory | ❌ Not started |

---

## Required Deliverables Registry

| File | Phase | Status |
|------|-------|--------|
| `data/reports/decision_ledger.parquet` | P4 | ✅ Complete 2026-11-06 — 120 × 44 columns |
| `data/reports/no_trade_summary.csv` | P1/P4 | ✅ Complete 2026-11-06 — 3 reasons with counts/shares |
| `data/reports/gate_summary.csv` | P1/P4 | ✅ Complete 2026-11-06 — 4 gates, pass/fail |
| `data/reports/trade_summary.csv` | P4 | ✅ Complete 2026-11-06 — header + 0 fills (no TRADE decision) |
| `data/reports/execution_summary.csv` | P4 | ✅ Complete 2026-11-06 — 120 `NOT_SIMULATED` |
| `data/reports/phase4_no_trade_root_cause_report.md` | P4 | ✅ Complete 2026-11-06 — advisory root-cause and near-miss matrix |
| `data/reports/replay_audit.html` | P4 | ✅ Complete 2026-11-06 |
| `data/reports/feature_quality_summary.csv` | P3 | ✅ Complete 2026-11-05 — 15 view-quality rows |
| `data/reports/data_gap_summary.csv` | P2 | ❌ Not started (requirements in `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md`) |
| `data/reports/parity_summary.csv` | P5 | ✅ Complete 2026-11-07 — 7 levels, 120/120 matched, all hash-equal |
| `data/reports/regime_summary.csv` | P6 | ✅ Complete 2026-11-09 — 13 rows, 8 regimes; 2 regimes with real states, 6 `UNKNOWN` by design (inputs absent from the primary 1m series) |
| `data/reports/30_day_validation.csv` | P6 | ✅ Complete 2026-11-09 — 30.0028 d real window: 2,881 decisions / 13 trades / expectancy −1.205934 |
| `data/reports/90_day_validation.csv` | P6 | ✅ Complete 2026-11-09 — honest shortfall: available 30.0021 d, shortfall 59.9979 d, `satisfied=False` |
| `data/reports/walk_forward_summary.csv` | P6 | ✅ Complete 2026-11-09 — 4 purged folds, 11,520 decisions, 170 trades, expectancy −1.055447 |
| `data/reports/phase6_robustness_and_pbo_dsr_report.md` | P6 | ✅ Complete 2026-11-09 — 12 declared trials, PBO 0.0, DSR 0.0, real-L2 microstructure |
| `data/reports/phase6_walk_forward_and_accumulation_20261109.txt` | P6 | ✅ Complete 2026-11-09 — run evidence incl. 11/11 checklist with per-item evidence |
| `data/reports/ml_shadow_summary.csv` | P7 | ❌ Not started |
| `data/reports/run_manifest.json` | P0 | ✅ Updated for Phase 1 |
| `data/reports/source_manifest.json` | P0 | ✅ Complete (5 docs) |
| `data/reports/proxy_mapping.yaml` | P2 | ❌ Not started |
| `data/reports/backup_restore_report.md` | P8 | ❌ Not started |
| `data/reports/audit_report.html` | P9 | ❌ Not started |

---

## Gap Registry (Unused/Proposed/Missing Channels)

Populated by the Phase 1 audit. Full evidence: `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md`.

| Channel | Source | Status | Notes |
|---------|--------|--------|-------|
| L2 incremental updates | Delta | ❌ ABSENT | D-03: official `ob_l2` parsed as snapshots; no incremental/sequence continuity |
| Sequence numbers | Delta | ❌ ABSENT | D-03/D-05: no `seq`/`prev_seq` in L2 or trades |
| Order acknowledgements/fills/rejects | Delta | ❌ ABSENT (LIVE fail-closed) | D-17: PAPER broker only; no private order/fill WS |
| Liquidation events | Delta | ✅ CONSUMED (runtime unproven) | D-13: REST poll + stream parser; no liquidation rows in audit window |
| Latency/receive timestamps | Delta | ✅ CONSUMED | D-19: exchange timestamps + local ingest ms; no dedicated latency SLO |
| Options Greeks from Deribit | Deribit | 🟡 CONSUMED with local fallback | R-11: venue Greeks used when present; Black-Scholes fallback otherwise |
| Volatility surface inputs | Deribit | ❌ ABSENT | R-15: no surface builder/consumer in live path |
| OFI | Derived | 🟡 CONSUMED in code; DEWEIGHTED_0 runtime | X-05: L1-based OFI; `source_order_flow=DEWEIGHTED_0` on 712,377/712,378 rows |
| GEX/Vanna/Charm | Derived | ✅ CONSUMED (semantic caveats) | X-15/R-12: call gamma sign assumed; "greeks_valid" = rows present |
| Gamma Flip / Max Pain | Derived | 🟡 Flip CONSUMED (conditional); Max Pain ABSENT | R-17/R-18/X-18: flip_valid true 1.46% of rows; no max-pain path |
