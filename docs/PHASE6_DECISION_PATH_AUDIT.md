# PHASE 6 — INSTITUTIONAL DECISION-PATH AUDIT

**Date:** 2026-11-10
**Mode:** READ-ONLY (no source modified, no re-run, no installs)
**Runtime for all checks:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (Python 3.12.10)
**Graft:** `graft check` → `graph check: OK — the wiring graph is in sync with the code` (no rebuild needed)

---

## VERDICT

**FAIL — the Phase 6 evaluation harness is sound, but it evaluates the wrong decision path.**

The walk-forward / purged-CV / PBO / DSR / bootstrap / regime machinery is real, deterministic
and leakage-controlled. The **decision kernel inside it is a standalone OHLCV momentum +
realized-volatility scorer** that shares no code, no inputs and no semantics with the
institutional `InstitutionalScorer` / `features/three_pillar.py` pipeline that Phases 3–5
validated. Every "three-pillar" flag in Phase 6 is a **presence check on the candles being
loaded**, not venue confirmation.

Consequence: the published Phase 6 numbers (170 walk-forward trades, negative net P&L,
`delta_trigger_pass_rate = 1.0`, `binance_perp_reference_pass_rate = 1.0`) describe the
standalone kernel. They are **not** a validation of the institutional strategy and must not be
used for any promotion decision in either direction.

---

## 1. CURRENT REAL DECISION CALL GRAPH (as built)

Verified by import scan of `walkforward/engine.py` (L19–L72) — it imports **only**
`labels.*` and its own `walkforward.*` submodules. It imports nothing from
`scoring/`, `features/`, `analytics/`, `execution/`, `storage/phase2/`.

```
tools/phase6_run.py                      (tools/phase6_run.py:21)
  └─ walkforward.runner.run_phase6       (runner.py)
       ├─ data.load_all_series           → deribit 43,204 REAL / delta 43,500 REAL / binance 18,720 PROXY
       ├─ data.load_l2_levels            → 268 real Delta BTCUSD snapshots  (reporting only)
       ├─ windows.build_diagnostic_windows
       ├─ windows.continuous_window(30d)
       └─ engine.WalkForwardEngine(bars = PRIMARY SERIES ONLY)
            ├─ evaluate()               (engine.py:556)
            │    ├─ fit_scaler(...)     engine.py:595  → RESULT NEVER USED
            │    └─ per bar:
            │         ├─ build_features(bars, i)          engine.py:244   ← OHLCV only
            │         ├─ decide(feats, rv_history)        engine.py:281   ← THE KERNEL
            │         ├─ build_trade(...)                 engine.py:420
            │         └─ _classify(...)                   engine.py:700   ← AFTER the decision
            ├─ walk_forward()           engine.py:790
            ├─ purged_folds()           engine.py:842
            └─ trial_return_matrix()    engine.py:854
```

`build_features` (`engine.py:244–278`) produces exactly four inputs:
`close`, `rv` (realized vol), `trend` (`close/close[-30]-1`), `mom5` (`close/close[-6]-1`),
`volume`, `volume_ratio`. There is no book, no trade tape, no OI, no funding, no option chain,
no Greeks, no CVD, no basis, no lead-lag.

## 2. REQUIRED INSTITUTIONAL DECISION CALL GRAPH (what should run)

Every node below already exists and was verified working in Phases 3–5:

```
bars + book + trades + OI + funding + option_chain + Deribit index + Delta index
  └─ features.three_pillar.build_three_pillar_state   (features/three_pillar.py:399)
       ├─ options_flow_from_chain                      (:133)   Deribit OPTIONS_REFERENCE
       ├─ perp_reference_features                      (:239)   Binance GLOBAL_PERP_REFERENCE
       ├─ execution_trigger                            (:338)   Delta EXECUTION_TRIGGER
       ├─ basis_adjust_price                           (:108)
       └─ → ThreePillarState / unfrozen_channels       (:451)   5 previously-dead channels
  └─ analytics.dealer_gex.DealerGEXEngine / VannaEngine / CharmEngine   (GEX, gamma flip)
  └─ analytics.cvd_engine.CVDEngine                    (CVD)
  └─ analytics.live_microstructure.LiveMicrostructureFeatures          (OBI/OFI/microprice)
  └─ scoring.institutional_scorer.InstitutionalScorer.compute(ScoreInputs)   → 0–100 institutional score
  └─ engine.WalkForwardEngine.evaluate  → metrics / PBO / DSR / regimes   (UNCHANGED)
```

Only the last line is currently connected. The four lines above it are missing from Phase 6.

## 3. DEFECT EVIDENCE (allegation by allegation)

| # | Allegation | Verdict | Exact evidence |
|---|---|---|---|
| 1 | Phase 6 uses an independent OHLCV momentum/volatility kernel | **CONFIRMED** | `engine.py:244-278` `build_features` returns only `close/rv/trend/mom5/volume/volume_ratio`; `engine.py:281-394` `decide` scores `0.45*trend + 0.25*participation + 0.30*volatility`. No venue input is present. |
| 2 | Existing `InstitutionalScorer` is not called | **CONFIRMED** | Repo-wide `grep InstitutionalScorer` → call sites only in `backtesting/backtest_engine.py:1300`, `backtesting/generate_candidate_dataset.py:543`, `backtesting/_diag_score_breakdown.py:32`, `datasets/_phase10_validate.py:353`, `datasets/_phase11_validate.py:121`. **Zero** references in `walkforward/` or `tools/phase6_run.py`. |
| 3 | Deribit options reference replaced by realized volatility | **CONFIRMED** | `engine.py:351` `deribit_pass = rv is not None`. `rv` is realized vol from the perp candles (`engine.py:237-252`), not the option chain. Live evidence: `deribit_filter_pass_rate = 0.9986` over 2,881 decisions — a real option-chain filter cannot pass 99.86 % of bars. |
| 4 | Binance reference replaced by a closing-price presence check | **CONFIRMED** | `engine.py:352` `binance_pass = feats.get("close") is not None` — true for every bar. Live evidence: `binance_perp_reference_pass_rate = 1.0`. |
| 5 | Delta execution trigger replaced by a volume presence check | **CONFIRMED** | `engine.py:353` `delta_pass = feats.get("volume") is not None` — and `load_ohlcv_csv` always sets `volume` (`data.py:126`), so this is `True` even where Delta volume is 0. Live evidence: `delta_trigger_pass_rate = 1.0` (100 % of 2,881 decisions "triggered"). `data.py:164-180` itself records "volume populated on 51/43,500 bars". |
| 6 | Required missing inputs converted into successful defaults | **CONFIRMED** | (a) `engine.py:347` `data_quality = 100.0 if rv is not None` — a perfect 100 quality score derived from one candle statistic. (b) `engine.py:432` `sigma = float(sigma_annualized) if sigma_annualized else 0.5` — a 50 % vol default silently substitutes for a missing risk input. (c) `engine.py:303` `vol_score = 50.0` when `vol_pct is None`; `engine.py:315` `participation = 50.0` when `volume_ratio is None`. (d) `runner.py:281` `eng_kwargs = {"provenance": ...}` — `funding_rate` never supplied, so `WalkForwardEngine.__init__` default `funding_rate=0.0` (`engine.py:523`) makes **every funding cost exactly 0**. |
| 7 | Venue data loaded but not joined into decisions | **CONFIRMED** | `runner.py:239` loads `load_all_series()` (3 series) and `runner.py:241` `load_l2_levels()`; `runner.py:250` then takes `primary = series[PRIMARY_SERIES]` and every engine is constructed on `primary.bars` only. The 18,720 PROXY Binance bars and 268 real L2 snapshots never reach `decide`. L2 is used only in the `microstructure` reporting block (`runner.py:322`). |
| 8 | Data-quality and regime states computed after decisions / reporting only | **CONFIRMED** | `engine.py:626-641`: `decide()` runs first, `build_trade()` second, `self._classify(...)` third. `_classify` returns a `RegimeObservation` consumed only by `analyzer.summaries()` → `performance_by_regime` / `regime_coverage` (`engine.py:655-670`). No regime state feeds `decide`, the gates, or trade sizing. |
| 9 | Fitted scalers are unused | **CONFIRMED** | `engine.py:595` `scaler = fit_scaler(...)`; the only other reference is the log note at `engine.py:596-598`. `decide()` declares `scaler: Optional[Any] = None` (`engine.py:286`) and **never reads it**. So "train-only scaler fitting" is satisfied procedurally but has **zero effect on any decision**. |
| 10 | Spread/funding/execution costs incomplete | **CONFIRMED** | (a) `data.py:118-127` sets `bid = ask = close` for CSV series and only adds a spread when `spread_bps` is passed — `load_deribit_series`/`load_delta_series` (`data.py:155-180`) pass no spread, so **spread cost is exactly zero on every trade**. (b) `funding_rate=0.0` default (see #6d) → **funding cost is exactly zero**. (c) `engine.py:481` `liquidation_cost_usd=0.0` hard-coded. (d) `engine.py:483` `book_participation` defaults to 0.0 with no book. Only taker fee (5 bps ×2) and slippage (1 bps ×2) are real. |
| 11 | Institutional historical data does not overlap the evaluated window | **CONFIRMED** | Evaluated 1m bars: Deribit `1785087060000 → 1787679240000` = **2026-07-26T17:31Z → 2026-08-25T17:34Z**. Institutional lake (L2 / option chain / OI / funding): `event_timestamp_utc` `1793533562524 → 1793533651986` = **2026-11-01T…** (file `date=2026-11-01`). Gap ≈ **68 days. Overlap = 0.** No venue microstructure observation exists for a single evaluated decision. |
| 12 | Phase 6 reporting has bootstrap, coverage-key and filename defects | **CONFIRMED** | (a) **Bootstrap:** `overfitting.bootstrap_report` returns keys `block_length`, `expectancy_{stationary,circular,iid}`, `sharpe_{…}` and **no `supported` key** (`overfitting.py:395-414`), but `runner.py:546,584` tests `boot.get("supported")` → the report always prints "unsupported: None" even when six CIs were computed. (b) **Coverage key:** `BarSeries.as_row()` emits `"series"` (`data.py:78`), while `runner.py:623` prints `r.get('name')` → the live evidence file literally contains `None: n_bars=43204 provenance=REAL …` for all four series. (c) **Embargo:** `runner.py:262` passes `embargo_ms=DEFAULT_EMBARGO_MS` (=0, `validation/semantics.py:10`) → the run recorded `embargoed=0` on all 4 folds while checklist item 2 still returns **PASS** with the evidence string "0 embargo-band samples excluded". (d) **Checklist false pass:** `runner.py` item 10 is `accum30.satisfied is True **or bool(diag_all(run))**`, and `diag_all` only tests that diagnostic rows exist → item 10 can never fail. (e) Filename: `phase6_walk_forward_and_accumulation_20261109.txt` matches the current requirement (`RUN_DATE = "20261109"`), so the filename allegation is **DISPROVED** as of this revision (it was correct only after the 2026-11-09 change; earlier revisions wrote `20261108`). |

### 12b. The 170 trades / negative P&L claim

**CONFIRMED as the standalone kernel.** From `data/reports/phase6_walk_forward_and_accumulation_20261109.txt`:

| fold | trades | expectancy (USD) |
|---|---|---|
| 0 | 1 | −1.6638 |
| 1 | 38 | −1.1521 |
| 2 | 98 | −0.9834 |
| 3 | 33 | −1.1397 |
| **Σ** | **170** | all negative |

30-day accumulation: 13 trades, expectancy −1.2059, max drawdown −15.6771, Sharpe −30.65.
Trial matrix: every one of the 12 declared variants has a **negative** mean block return
(−0.001249 … −0.000379) — consistent with a cost-dominated noise kernel, not with an
institutional edge test.

## 4. GENUINE EXISTING REUSABLE MODULES (do not rewrite)

| Module | Symbol | Anchor | Reuse in Step 2 as |
|---|---|---|---|
| `features/three_pillar.py` | `build_three_pillar_state` | :399 | The **single** producer of the 3-pillar confirmation |
| `features/three_pillar.py` | `unfrozen_channels` | :451 | Feeds the 5 previously-dead channels into the score |
| `features/three_pillar.py` | `basis_adjust_price` | :108 | Cross-venue price alignment (U-1) |
| `scoring/institutional_scorer.py` | `InstitutionalScorer.compute` / `ScoreInputs` | :66, :349 | The institutional score (0–100, ≥80 gate) |
| `analytics/dealer_gex.py` | `DealerGEXEngine`, `VannaEngine`, `CharmEngine` | :349, :929, :948 | Deribit GEX / Vanna / Charm, gamma flip |
| `analytics/cvd_engine.py` | `CVDEngine`, `CVDStream` | :274, :81 | Delta CVD / aggressor flow |
| `analytics/live_microstructure.py` | `LiveMicrostructureFeatures` | :18 | OBI / OFI / microprice |
| `features/microstructure.py` | `parse_l1`, `cks_l1_e`, `microprice`, `queue_pressure` | :55–:122 | L1 book evidence |
| `storage/phase2/pit.py` | `asof_join` | :42 | Leakage-safe join of venue rows onto decisions |
| `walkforward/regimes.py` | all 8 classifiers + `adwin_drift`/`pelt_changepoints` | — | Report-only (correct as-is) |
| `walkforward/overfitting.py`, `purged_cv.py`, `metrics.py`, `windows.py` | — | — | **Keep unchanged** — these are correct |

## 5. THREE-PILLAR ROLE & CONFIRMATION VERIFICATION

| Pillar | Declared role / flags | Phase 6 reality |
|---|---|---|
| Deribit | `OPTIONS_REFERENCE`, `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False` | **Not wired.** No option-chain row, IV, Greek, GEX, gamma-flip or max-pain input reaches `decide`. "Deribit" appears only as the *price series* being evaluated. |
| Binance Futures (+Bybit fallback) | `GLOBAL_PERP_REFERENCE`, `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False` | **Not wired.** Binance klines are loaded (PROXY, 18,720 bars) and discarded; no OI, no 8 h funding, no CVD, no 4-quadrant flow, no lead-lag. |
| Delta Exchange India | `EXECUTION_TRIGGER`, `execution_allowed=True` | **Not wired.** No L2 book, spread, depth or local trigger is consulted. The L2 lake (268 real snapshots) is used only for a microstructure *report*. |

`reference_only` / `execution_allowed` semantics are therefore vacuously satisfied — nothing
can place an order because nothing is a venue signal. This is safe but meaningless: the audit
cannot claim the three-pillar confirmation is verified in Phase 6, only that it is **absent**.

## 6. DATA PROVENANCE & TEMPORAL OVERLAP

| Dataset | Rows | Provenance | Period | Joined to decisions? |
|---|---|---|---|---|
| `deribit_BTC-PERPETUAL_1m.csv` | 43,204 | **REAL** | 2026-07-26 → 2026-08-25 | Yes (as raw price only) |
| `delta_BTC_USDT_1m.csv` | 43,500 | **REAL** | 2026-07-26 → 2026-08-25 | **No** (loaded, unused) |
| `binance/futures_klines` (smoke lake) | 18,720 | **PROXY** | 2026-11 | **No** |
| `delta/l2_orderbook` | 268 | **REAL** | 2026-11-01 | **No** (reporting only) |
| option chain / OI / funding for Jul–Aug | — | — | **absent** | — |

**Root cause of the design drift:** there is *no institutional dataset that covers Jul–Aug*, so
the kernel was written to use only what does exist (candles). The correct fix is to move the
evaluated window to where the institutional data exists (Nov) or to acquire Jul–Aug
institutional history — **not** to keep scoring candles.

Provenance labelling is correct and must be preserved: the Binance smoke-lake rows stay `PROXY`
because they substitute for missing live observations. Venue **role** (global perp reference)
and data **provenance** (PROXY) are orthogonal and both must be stated in every report (DEC-017).

## 7. TOOL INTEGRATION / AVAILABILITY MATRIX

| Tool | Installed | Actually used by Phase 6 | Note |
|---|---|---|---|
| Graft (CLI + graph) | yes | `graft check` = in sync; index 3,862 nodes | navigation only |
| codebase-memory MCP | configured | **NOT USED — MCP surface not exposed this session** | source verification used instead |
| Context7 | configured | **NOT_AVAILABLE — local-only session** | no lookups needed for this audit |
| Hyperresearch (`gptr-mcp`) | present on E: | **NOT_USED — offline per project rule** | — |
| ECC `python-patterns` | `D:\...\ecc\repo\skills\python-patterns\SKILL.md` | applied as review criteria | read-only |
| Caveman / cavecrew-reviewer | in-thread protocol | **USED (in-thread)** | findings in §3 |
| CodeRabbit CLI | 0.9.0 at `D:\...\coderabbit\bin\coderabbit.cmd` | **NOT_USED — LOCAL_ONLY_RESTRICTION** (would upload private source; no explicit authorization this step) | — |
| pytest | 9.1.1 | `tests/test_phase6_walk_forward.py` → 47 collected | not re-run (read-only) |
| Ruff / mypy | 0.17.1 / 2.4.0 | not invoked this step | — |
| Hypothesis | 6.170.14 | used by the Phase 6 test file | — |
| Polars / DuckDB / PyArrow / Pandera | 2.1.0 / 1.5.6 / 25.0.1 / 0.34.1 | Polars+Pandera in data layer; **DuckDB unused in Phase 6** | DuckDB is the right tool for the venue joins |
| DVC / MLflow | 3.67.1 / 3.17.2 | MLflow logged (run `phase6_walk_forward`); **DVC unused** | — |
| HftBacktest / NautilusTrader | 2.4.4 / 1.231.0 | unused in Phase 6 (Phase 4 only) | — |
| LightGBM / Optuna | 4.7.0 / 5.0.0 | unused (Phase 7) | — |
| `hmmlearn` | 0.3.3 | `regimes.hmm_state_series` exists (`regimes.py:542`) but **no call site outside its own definition** | implemented, not consumed |
| `ruptures` (PELT) | 1.1.10 | **USED** — `runner` → `regimes.pelt_changepoints` (`regimes.py:484`) | bounded, stride recorded |
| `river` (ADWIN) | 0.26.1 | **USED** — `runner` → `regimes.adwin_drift` (`regimes.py:453`) | 18 drift points recorded |
| `SHAP` | 0.54.1 | **NOT USED — Phase 7 only** (correct) | no call site |
| `MAPIE` | 1.6.0 | **NOT USED — Phase 7 only** (correct) | no call site |

**Leakage clarification (required):** `pelt_changepoints` and `hmm_state_series` are **offline,
whole-series** detectors. They must never feed historical decision features: PELT fits the entire
series and its breakpoints already encode future information. In the current code they are
consumed only by the reporting layer, which is correct. Any Step 2 change must keep them out of
`build_features`/`decide`, or replace them with a causal/online variant (ADWIN is safe; PELT is not).

## 8. MICROSTRUCTURE FEATURE AVAILABILITY MATRIX

Raw channels actually present in the repo/lake: L1/L2 snapshots (268 rows, 20 s, Nov), trades
(Delta WS, bounded), option chain (Deribit, Nov), OI/funding (Binance/Bybit PROXY, Nov),
CVD engine + GEX engine implemented in `analytics/`.

| # | Future feature | Implemented? | Required raw channels | Real coverage | Existing module | Next integration step |
|---|---|---|---|---|---|---|
| 1 | Absorption score | **Missing** | L2 depth + aggressor trades | 20 s L2 only | none; `features/microstructure.py` primitives | needs sustained L2+trades capture |
| 2 | Iceberg / refill likelihood | **Partial primitives** | L2 incremental updates, trade prints at same price | insufficient (20 s) | `queue_pressure`, `cks_l1_e` | longer L2 capture; must not claim order identity |
| 3 | Fake wall / spoofing risk | **Partial** | L2 add/cancel w/o fills | insufficient | `regimes.quote_flicker_ratio` (:240) | wire flicker into decisions; never assert intent |
| 4 | Gamma pin pressure | **Missing as feature** | option chain + GEX by strike | Nov chain exists | `analytics/dealer_gex.DealerGEXEngine` | derive pin from existing GEX strike rows |
| 5 | Liquidation sweep intensity | **Partial** | liquidation prints | **absent** (J9 UNAVAILABLE_BY_VENUE) | `regimes.classify_liquidation` (:373) | remains UNKNOWN until a feed exists |
| 6 | Liquidity void score | **Partial** | L2 depth vs rolling median | 20 s L2 | `regimes.depth_velocity` (:231) | needs continuous L2 |
| 7 | Sweep / reclaim score | **Missing** | trades + book state | bounded trades | none | needs L2+trades alignment |
| 8 | Book resilience | **Implemented (classifier)** | post-sweep depth recovery | 20 s L2 | `regimes.book_resilience_ms` (:254) | feed real recovery series |
| 9 | CVD divergence | **Engine exists, not wired** | trade tape (aggressor) | bounded | `analytics/cvd_engine.CVDEngine` | call it from `three_pillar` path |
| 10 | Cross-venue divergence | **Partial** | Deribit vs Delta index + basis | Nov only | `three_pillar.basis_adjust_price`, `regimes.classify_exchange_structure` (:412) | join on aligned receive time |

## 9. RANKED MINIMUM SAFE REPAIR PLAN (Step 2 — NOT started)

Ranked by (decision-path impact ÷ risk). Each is additive; none loosens a threshold.

1. **Replace the kernel inputs, keep the harness.** Make `engine.decide` consume a
   `ThreePillarState` from `features/three_pillar.build_three_pillar_state` plus an
   `InstitutionalScorer.compute(ScoreInputs)` score, and delete the `rv`/`close`/`volume`
   presence checks (`engine.py:351-353`). Keep `walkforward/{windows,purged_cv,metrics,overfitting,regimes}.py` untouched.
2. **Fix the temporal window (blocking prerequisite).** Either evaluate on the Nov institutional
   window or acquire Jul–Aug institutional history. Reporting a candle-kernel result on a period
   with zero institutional coverage must become a hard `BLOCKED`, not a PASS.
3. **Join venue data with `storage/phase2/pit.asof_join`** (DuckDB, leakage-safe) inside the
   decision loop instead of loading-and-discarding series (`runner.py:239-250`).
4. **Make missing inputs fail closed.** Remove `sigma → 0.5` (`engine.py:432`),
   `data_quality = 100.0 if rv is not None` (`engine.py:347`) and the neutral 50.0 defaults;
   return `NO_TRADE` with an explicit terminal reason instead.
5. **Real costs.** Supply `spread_bps`/`depth_usd` from L2, pass a real `funding_rate`, and stop
   hard-coding `liquidation_cost_usd = 0.0` (`engine.py:481`).
6. **Actually use the fitted scaler** (or delete it): pass `scaler` into `decide` (`engine.py:286`).
7. **Fix the four reporting defects:** bootstrap `supported` key, coverage `series` key
   (`runner.py:623`), embargo actually applied (or item 2 must FAIL), and checklist item 10's
   `or bool(diag_all(run))` false-pass.
8. **Wire regimes causally** (or explicitly document them as post-hoc reporting only, which is
   the current — defensible — position). Keep PELT/HMM out of features.
9. **Re-label the existing Phase 6 output** as `STANDALONE_OHLCV_KERNEL_DIAGNOSTIC` so `170 trades /
   negative P&L` can never be read as institutional validation.

## 10. FILES EXPECTED TO CHANGE IN STEP 2

| File | Change type |
|---|---|
| `walkforward/engine.py` | kernel inputs (`build_features`, `decide`), cost wiring, scaler use, fail-closed defaults |
| `walkforward/runner.py` | venue joins, temporal-window gating, 4 reporting fixes, regime labeling |
| `tools/phase6_run.py` | provenance/overlap pre-check gate |
| `tests/test_phase6_walk_forward.py` | tests for scorer wiring, fail-closed, join leakage, reporting keys |
| `docs/NEXT_SESSION.md`, `docs/PROGRESS.md`, `docs/ROADMAP_REQUIREMENTS.md`, `docs/CHANGES_AND_UPDATES.md`, `data/reports/run_manifest.json` | status + evidence |
| `data/reports/phase6_*` (regenerated) | re-labelled outputs |

**Not to be touched:** `walkforward/{windows,purged_cv,metrics,overfitting,regimes}.py`,
`features/three_pillar.py`, `scoring/institutional_scorer.py`, `analytics/*`,
`storage/phase2/*`, `execution/*`, `risk/*` (all correct or out of scope).

## 11. AUDIT CHECKLIST VERDICT

| Check | Result |
|---|---|
| Decision path is the institutional path | **FAIL** (OHLCV kernel) |
| InstitutionalScorer consumed | **FAIL** |
| Deribit options reference real | **FAIL** |
| Binance global perp reference real | **FAIL** |
| Delta execution trigger real | **FAIL** |
| Missing inputs fail closed | **FAIL** (3 successful defaults found) |
| Venue data joined to decisions | **FAIL** |
| Regimes causal / in-path | **FAIL** (report-only) — acceptable only if documented |
| Scaler effective | **FAIL** (fitted, unused) |
| Costs complete | **FAIL** (spread 0, funding 0, liquidation 0) |
| Institutional data overlaps window | **FAIL** (0 overlap, 68-day gap) |
| Reporting integrity | **FAIL** (bootstrap, coverage-key, embargo, checklist item 10) |
| Walk-forward / purged CV / embargo machinery | **PASS** (mechanics only; embargo disabled) |
| PBO / DSR / bootstrap implementations | **PASS** (math + Tests; wrong inputs) |
| 8 regimes incl. order-book microstructure | **PASS** (real L2, 268 rows) — reporting only |
| ADWIN drift | **PASS** (18 points) |
| PELT leakage containment | **PASS** (report-only, never in features) |
| Zero synthetic data in Phase 6 | **PASS** (`assert_real_provenance`, PROVENANCE_OK) |
| Tool availability recorded | **PASS** (§7) |

**OVERALL: FAIL — 12 of 12 checked allegations confirmed or partially confirmed
(1 DISPROVED: the deliverable filename, correct as of `RUN_DATE=20261109`).**
The repair is a rewiring of the decision kernel onto modules that already exist and already
passed Phases 3–5 — not a rewrite of the validation harness.

---

`NEXT: Phase 6 minimum safe architecture repair — awaiting authorization.`
