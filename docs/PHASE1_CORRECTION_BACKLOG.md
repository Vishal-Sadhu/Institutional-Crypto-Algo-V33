# Phase 1 — Prioritized Correction Backlog

**Status:** COMPLETE (backlog only; no item implemented in Phase 1)
**Date:** 2026-10-20

Every item below is evidence-backed and assigned to a later phase. **No production
strategy, threshold, risk limit, or execution behavior was changed in Phase 1.** The
backlog intentionally does not lower any gate to create trades.

Severity:
- **P0** — invalidates the meaning of a PAPER/live decision or can bypass a risk control.
- **P1** — makes diagnosis/evidence unreliable or leaves a material control gap.
- **P2** — hygiene, operability, or documentation.

---

## 1. P0 — Correctness blockers

### C-01 — Delta execution price is absent from the official WS path

| Field | Value |
|---|---|
| Evidence | `adapters/delta_ws_marketdata.py:261-275` subscribes only `ob_l1`, `ob_l2`, `trades`; parsers force `last/mark/index/funding/oi=0` at `:455-531`; `_parse_ticker` is never called (`:533-613`); `main_async.py:1071-1074` uses `mark_price or last` |
| Runtime proof | `delta_mark`/`delta_last` non-zero in **2 of 626,201** reference rows (`data/reports/phase1_log_probe_reasons.json`) |
| Impact | Every futures candidate would fail `DELTA_PRICE_MISSING`; execution price is not defined on the observed feed |
| Required action | Establish a documented Delta execution-price source (official ticker channel or REST poll with mark/last/index), with exchange+receive timestamps and field-presence flags. Make absence fail closed and explicit |
| Phase | 2 (data/channel work) |
| Acceptance | 24 h sample with ≥ 99.9% non-zero mark/last; reference-price CSV fields populated; futures candidate price uses the documented source |
| Depends on | Delta API/channel verification (P2-03) |

### C-02 — Directional scorer asymmetry suppresses bearish conviction

| Field | Value |
|---|---|
| Evidence | `scoring/institutional_scorer.py:292-359`, `:364-499`; prototype arithmetic 94.1 bullish vs 38.9 bearish (`data/reports/phase1_probe.json`; `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md` §2) |
| Runtime proof | Max `final_score` over 712,378 rows = **74.54**; 0 rows ≥ 75; 0 rows ≥ 80 (`data/reports/phase1_log_probe_scores.json`) |
| Impact | A symmetric bearish setup cannot reach the same score as bullish; the trade threshold is not direction-neutral |
| Required action | Define a bias-aware conviction transform so mirrored evidence yields mirrored scores. Fix component-weight interaction (direction-neutral components must not inflate the weaker side). Do **not** lower the threshold |
| Phase | 3 (feature/scoring validation) |
| Acceptance | `test_bull_and_mirrored_bear_have_equal_conviction` and `test_bearish_evidence_no_longer_suppresses_sell_score` pass without threshold changes |
| Depends on | C-03, C-04 |

### C-03 — Neutral metrics dilute the cross-exchange confirmation denominator

| Field | Value |
|---|---|
| Evidence | `analytics/delta_vs_deribit_engine.py:577-618` adds `m.weight` for every both-valid metric, including neutral; prototype gives confirmation 9.09 instead of 100 (`data/reports/phase1_probe.json`) |
| Runtime proof | Mean journal `confirmation` = 8.219; cross-gate logs show `CONFIRM=0 valid=0` |
| Impact | A genuinely confirming metric is diluted by unrelated neutral metrics; confirmation/conflict no longer mean what the gate assumes |
| Required action | Define denominator as directional/valid metrics only; keep neutral metrics reported separately. Document the semantic in the data contract |
| Phase | 3 |
| Acceptance | `test_neutral_metric_is_not_confirmation_denominator` passes; confirmation is 100 for one neutral-excluded agreement in the prototype |
| Depends on | None |

### C-04 — Cross-engine direction uses absolute levels; no change API

| Field | Value |
|---|---|
| Evidence | `analytics/delta_vs_deribit_engine.py:188-194` (`positive → BULLISH`), `:227-253` (defaults from absolute values); missing `_change_direction`; `_analyse_spot_price` uses perp symbols for both legs (`:258-280`); OI level rather than change (`:367-384`); Delta basis 0 |
| Runtime proof | `test_positive_absolute_price_is_not_automatically_bullish` errors on missing `_change_direction`; 86.4% of journal rows are NEUTRAL while absolute levels were positive |
| Impact | Price/OI "agreement" is an artifact of positive levels; cross-exchange confirmation is not a change signal |
| Required action | Implement change-based directions over explicit lookbacks, with units, alignment, and insufficient-history handling; separate spot and perp instruments or explicitly scope out spot |
| Phase | 3 |
| Acceptance | Direction tests pass; a flat price series yields NEUTRAL, not BULLISH; OI direction uses change; spot/perp identity documented |
| Depends on | C-01, Phase 2 synchronized series |

### C-05 — Freshness conflation and unconditional chain fetch

| Field | Value |
|---|---|
| Evidence | `main_async.py:352` sets `delta_fresh = cvd_result.delta_perp_fresh`; `analytics/cvd_engine.py:526-531` derives it from ticks + tape health; `main_async.py:342-347` and `:796` call `get_options_chain` unconditionally |
| Runtime proof | 30.7% of signals blocked as `DELTA_STALE`; kill activations 130/130 `DELTA_STALE`; two baseline freshness tests fail with stub `AttributeError` |
| Impact | Quiet tape marks the execution feed stale; a stale ticker may pass input freshness; score build is coupled to an adapter method it does not need |
| Required action | Separate execution ticker/BBO freshness from CVD tape freshness; inject or optionally reuse the chain already fetched by the loop; add independent age fields to the journal |
| Phase | 3 (and 2 for journal fields) |
| Acceptance | `test_quiet_tape_does_not_mark_execution_feed_stale` and `test_stale_ticker_still_blocks_execution_freshness` pass; no duplicate chain fetch per loop |
| Depends on | C-01 |

### C-06 — Options PAPER path bypasses execution risk controls

| Field | Value |
|---|---|
| Evidence | `main_async.py:730-741` evaluates options and `:763-768` submits them without `run_full_gate`/`final_freshness_check`; those run only in `execution/execution_engine.py:294-475` for futures. Event risk, EV, final freshness, and execution gates are absent from the options path |
| Impact | Options entries can bypass the execution intelligence layer that futures must pass. LIVE options are fail-closed (`instrument_router.py:44-53`), so this is currently PAPER-only, but it is a control gap |
| Required action | Route options through an equivalent gate set or document and test an explicitly reduced gate set before any option LIVE work. Keep fail-closed |
| Phase | 4 (execution/replay), before any options activation |
| Acceptance | Options candidate trace shows each risk gate; parity test with futures gate order |
| Depends on | C-09 |

---

## 2. P1 — Evidence and control integrity

### C-07 — Four weighted components (28 points) are deweighted on every live row

| Field | Value |
|---|---|
| Evidence | `config/config.yaml:69-78` assigns 28 points to options flow (6), structure (8), order flow (12), footprint (2); journal source statuses are `DEWEIGHTED_0` for those four plus the liquidation status on 712,377/712,378 rows |
| Impact | The live score is computed from a renormalized 72-point subset; the configured strategy is not what is running |
| Required action | Feed the live microstructure/options-flow families or explicitly re-baseline the intended live weight set. Do not silently deweight |
| Phase | 2 (data) / 3 (weight contract) |
| Acceptance | Every configured component has a live source or a documented `UNAVAILABLE` exclusion rule; journal records the effective weight mask |
| Depends on | Phase 2 datasets |

### C-08 — GEX "valid" flags overstate what is known; flip validity depends on Delta

| Field | Value |
|---|---|
| Evidence | `analytics/dealer_gex.py:620-636` local Black-Scholes fallback; `:697-698` `gex_valid = len(rows)>0`; call gamma forced negative at `:636`; `:467-502` flip_valid requires both venues |
| Runtime proof | `gex_valid` true 99.3% of rows; `flip_valid` true only 1.46%; Delta/Deribit flip disagreement 14–21% vs 0.4% tolerance |
| Impact | "Valid" does not mean exchange-provided Greeks; a Deribit-derived flip is controlled by Delta chain quality; sign convention is assumed |
| Required action | Separate `chain_present`, `greeks_source` (VENUE/LOCAL), `gex_sign_model`, and `flip_agreement`; label GEX as assumed-sign, not observed dealer positioning. Decide whether Delta should gate a Deribit reference |
| Phase | 3 |
| Acceptance | Journal exposes `greeks_source` and sign model; flip_valid semantics documented and tested |
| Depends on | Phase 2 chain data |

### C-09 — Event risk only supports the funding window

| Field | Value |
|---|---|
| Evidence | `execution/event_risk.py:20-36`, `:106-114`: only Deribit funding window is implemented; major expiry/FOMC/CPI have no trusted calendar; strict mode returns UNKNOWN |
| Impact | In LIVE/strict mode, configured unsupported events block entries; in non-strict mode they are not enforced. The control cannot be described as event-risk coverage |
| Required action | Add a versioned event calendar with `CLEAR/BLOCK/UNKNOWN`, timezone, and revision metadata; wire it to both futures and options paths |
| Phase | 2 (data) / 4 (gate) |
| Acceptance | Journal records event state; tests cover funding, expiry, FOMC, CPI, and missing-calendar UNKNOWN |
| Depends on | Phase 2 event data |

### C-10 — Delta funding/OI are fetched but do not update the scorer's ticker fields

| Field | Value |
|---|---|
| Evidence | `adapters/delta_adapter.py:1079-1125` stores funding/OI snapshots separately; `main_async.py:364-375` reads `ticker_dlt.funding_rate`, which is always 0 from WS; constant 60 scoring path |
| Impact | The OI/funding component is effectively constant despite valid REST data; partial `REAL_PARTIAL` statuses (646,462 rows) mask the constant |
| Required action | Consume the funding/OI snapshots directly (with venue timestamps) and define the component from levels/changes; stop reading the zero ticker field |
| Phase | 3 |
| Acceptance | Component responds to funding/OI changes in a controlled replay; no constant-output path when snapshots are valid |
| Depends on | C-01, Phase 2 data |

### C-11 — Kill switch flaps and the process restarts excessively

| Field | Value |
|---|---|
| Evidence | `risk/kill_switch.py:139-227`; runtime: 130 activations (all `DELTA_STALE`), 52 auto re-arms, **1,132 process starts** across the log window; BBO age sometimes > 500 ms while ticker age ~45 ms |
| Impact | PAPER coverage is fragmented; decisions are dominated by feed flaps, and the journal gap (2026-09-23…26) limits evidence |
| Required action | Diagnose restart cause and stale-BBO trigger semantics; use hysteresis/debounce and record activation counters in the journal. Do not weaken risk limits |
| Phase | 2 (ops/data) / 4 |
| Acceptance | 24 h run without unexpected restart; kill activation/re-arm events recorded with cause and feed ages |
| Depends on | C-01 |

### C-12 — Decision journals lack gate-stage and lifecycle correlation

| Field | Value |
|---|---|
| Evidence | `execution/paper_journal.py:18-46`; `main_async.py:804-862`; no gate-stage ID, event-risk state, weight mask, data ages, order intent, or trade_id; `trade_lifecycle.sqlite3` has 0 events; 1 corrupt CSV row |
| Impact | The journal can name the terminal reason but cannot prove which duplicated pre-check fired, what the event-risk state was, or link signal → order → fill |
| Required action | Adopt the Phase 2 ledger schema in `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` §2.6; use SQLite or add sequence/checksum; add `signal_id` |
| Phase | 2 (schema) / 4 (ledger) |
| Acceptance | One controlled PAPER candidate traceable end-to-end; zero corrupt rows; all gate fields populated |
| Depends on | None |

### C-13 — Cross-gate evidence ambiguity and threshold split

| Field | Value |
|---|---|
| Evidence | `analytics/delta_vs_deribit_engine.py:118-142` blocks confirmation < 50 / conflict > 60; `execution/execution_intelligence.py:201-376` blocks confirmation < 60; `main_async.py:697-702` is a third call site. Runtime: 68,583 analytics-gate logs, 0 pipeline-gate journal reasons |
| Impact | Three different confirmation thresholds/consumers exist; log counts are easily misread as pipeline blocks |
| Required action | Define one source of truth for cross-gate thresholds and log the pipeline gate separately; document the intentional differences or unify |
| Phase | 3 (decision) |
| Acceptance | A gate map test asserts precedence and thresholds; logs identify caller |
| Depends on | C-03, C-04 |

### C-14 — Metrics and trade journals are never written in PAPER

| Field | Value |
|---|---|
| Evidence | `execution/execution_engine.py:843-859` only logs on close; both CSVs are header-only; `log_metrics` is never called from the live loop |
| Impact | No equity/PnL/win-rate evidence exists even for PAPER; monitoring is impossible |
| Required action | Emit periodic metrics snapshots and trade rows from the PAPER broker, including zero-trade periods |
| Phase | 2/4 |
| Acceptance | Metrics CSV grows on a schedule; trade rows appear for paper fills |
| Depends on | C-12 |

---

## 3. P2 — Hygiene and follow-up

### C-15 — Baseline test suite fails 6/30

| Field | Value |
|---|---|
| Evidence | `data/reports/phase1_test_rerun.txt`: 6 failed, 24 passed in 1.57 s; failures are the four root-cause clusters plus adapter coupling |
| Impact | The suite encodes the intended correctness properties but is red; fixes must make tests pass without weakening intent |
| Required action | Fix C-02…C-05; keep the tests as acceptance criteria |
| Phase | 3 |
| Acceptance | 30/30 pass (or documented, justified skip) with no threshold changes |
| Depends on | C-02, C-03, C-04, C-05 |

### C-16 — Dead/unwired paths create false confidence

| Field | Value |
|---|---|
| Evidence | `_parse_ticker` never called (`delta_ws_marketdata.py:533-613`); `ingest_from_adapters` not used by live loop; `FeatureBuilder`/microprice not in live path; `render_dashboard` unused |
| Impact | Static readers may assume features are live when they are not |
| Required action | Delete or wire explicitly; document live-path membership |
| Phase | 3/4 |
| Acceptance | Architecture map and call graph agree; no dead path claimed as live |
| Depends on | C-07 |

### C-17 — Spot/perp symbol identity is unresolved

| Field | Value |
|---|---|
| Evidence | `config/config.yaml:156-157`, `:176-177` use identical symbols; `adapters/delta_adapter.py:623-638` aliases official perp onto both keys; `analytics/cvd_engine.py:325-331` spot branch unreachable |
| Impact | No independent spot CVD; cross-engine spot analysis is perp-vs-perp |
| Required action | Either acquire an independent spot instrument or explicitly declare spot CVD out of scope; never alias silently |
| Phase | 2/3 |
| Acceptance | Config and journal expose instrument identity; CVD source labels are truthful |
| Depends on | Phase 2 data |

### C-18 — GEX/Greeks provenance is not surfaced

| Field | Value |
|---|---|
| Evidence | `analytics/dealer_gex.py:620-636`, `:697-698`; no `greeks_source` in the journal |
| Impact | Users cannot distinguish exchange Greeks from local Black-Scholes |
| Required action | Add provenance fields and documentation; label GEX assumptions (unsigned OI gamma, assumed sign) |
| Phase | 3 |
| Acceptance | Journal fields and docs carry provenance |
| Depends on | C-08 |

### C-19 — Event-risk and options-path observability is absent

| Field | Value |
|---|---|
| Evidence | No event-risk fields in `SIGNAL_FIELDS`; options rejects only appear as free-text action/reason (`main_async.py:995-1036`) |
| Impact | Cannot audit event gating or options selection from journals |
| Required action | Covered by C-12; add explicit fields/tests |
| Phase | 2/4 |
| Acceptance | Event state and options reject reason codes present in ledger |
| Depends on | C-09, C-12 |

### C-20 — Timezone and log-retention ambiguity

| Field | Value |
|---|---|
| Evidence | CSV timestamps UTC; engine logs IST; rotations cover only 2026-09-22 onward while journals start 2026-09-13 |
| Impact | Joins across evidence sources are error-prone; early journal days have no text logs |
| Required action | Standardize UTC in new artifacts; document timezone per source; retain logs for the full collection window |
| Phase | 2 |
| Acceptance | Manifest states timezone/range per artifact; joins validated |
| Depends on | None |

### C-21 — Optional stores default off and are empty

| Field | Value |
|---|---|
| Evidence | `RawCapture` (`V32_RAW_STORE=1`), `FeatureCapture` (`V32_FEATURE_STORE=1`), `LabelCapture` (`V32_LABEL_STORE=1`), `LifecycleJournal` (`V33_LIFECYCLE=1`) are opt-in; lifecycle DB has 0 events |
| Impact | No synchronized raw/feature/label evidence exists for the audited window; Phase 2 cannot rely on it |
| Required action | Define the collection profile for Phase 2 and verify activation in a controlled PAPER run |
| Phase | 2 |
| Acceptance | Store row counts/manifests for the collection window; activation documented |
| Depends on | Phase 2 storage layout |

### C-22 — No P4 decision ledger exists

| Field | Value |
|---|---|
| Evidence | `data/reports/decision_ledger.parquet` absent; roadmap P4-03 not started; signal CSV is the only decision record |
| Impact | Replay/parity (P4/P5) cannot begin |
| Required action | Implement per roadmap P4-03 after C-12 schema |
| Phase | 4 |
| Acceptance | Deterministic replay consumes the ledger and reproduces decisions |
| Depends on | C-12 |

---

## 4. Recommended sequencing

1. **Phase 2 data first:** C-01, C-10 (funding/OI), C-07 (missing families), C-09
   (calendar), C-14/C-12 (ledger), C-21 (stores). No scoring edits before the data
   contract is accepted.
2. **Phase 3 correctness:** C-02, C-03, C-04, C-05, C-08, C-13, C-15. The 6 failing
   tests are the acceptance gate. Do not change thresholds to make them pass.
3. **Phase 4 execution/replay:** C-06 (options gate parity), C-22 (decision ledger),
   C-11 (kill-switch/restart diagnostics under test).
4. **Later:** C-16, C-17, C-18, C-19, C-20 as documentation/cleanup.

## 5. Guardrails for every later phase

- No gate, threshold, weight, or risk limit may be lowered to produce a trade.
- No LIVE order path may be enabled while C-01, C-06, or C-09 is open.
- No synthetic backfill may be presented as observed data.
- Every fix must cite the finding ID and add/keep a regression test.
- Every evidence artifact must be reproducible from raw inputs and carry a manifest.

## 6. What Phase 1 deliberately did not do

- Did not edit production strategy/scoring/risk/execution code.
- Did not lower thresholds or disable any gate.
- Did not start the live bot or submit orders.
- Did not install dependencies or download paid data.
- Did not implement any backlog item; this is a plan for later phases.
