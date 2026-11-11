# Phase 6 — Walk-Forward Backtesting & 30/90-Day Accumulation — STATUS REPORT

**Date:** 2026-11-09 (run label) — executed 2026-11-10
**Project:** `E:\V33_Complete_Download\V 3.3`
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (Python 3.12.10)
**Honest status: CODE COMPLETE — EXECUTED ON REAL DATA 2026-11-10 — CHECKLIST 11/11 PASS — VERDICT `NOT_PROMOTED`**

> Every number in this report was produced by `tools/phase6_run.py` over stored real/proxy
> series (no synthetic bars, no stitched windows, no fabricated metrics). The run is
> deterministic and chronological — no shuffle, no dropped period, no gate/threshold change.
> Where a requirement could not be met on real data (the 90-day accumulation), the measured
> shortfall is reported instead of a substituted window.
>
> **The strategy is not profitable on this data and is NOT promoted.** Phase 6 was a
> *validation* exercise: the gates did their job and refused promotion.

---

## 1. Run identity

| Item | Value |
|---|---|
| Command | `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe tools/phase6_run.py` |
| Run window | `2026-11-10T07:26:43Z` → `2026-11-10T07:29:57Z` (194.126 s wall) |
| Determinism | chronological folds, fixed seeds (`bootstrap_report` seed `20261107`); two executions produced identical metrics, full precision |
| MLflow | `file:///D:/Crypto_Algo_Resources/mlflow`, experiment `phase6_walk_forward` (params + PBO/DSR/checklist/30-day metrics + 5 artefacts logged) |
| Environment note | The first attempt (`07:21:58Z`–`07:25:37Z`) wrote all six report files, then aborted in MLflow: MLflow 3.17.2 refuses its own file store in maintenance mode unless `MLFLOW_ALLOW_FILE_STORE=true`. The reported run is the re-execution with that standard MLflow opt-out set; metrics were identical, and MLflow logging completed. |

## 2. Provenance (GATE 2 — zero synthetic data)

`assert_real_provenance()` passed: every series is REAL/PROXY **and** backed by a file that
exists inside the authorised roots (`E:\V33_Complete_Download\V 3.3`, `D:\Crypto_Algo_Resources`).
A synthetic/in-memory series, a missing source file or an out-of-root source raises and aborts the run.

| Series | Bars | Provenance | Longest continuous run |
|---|---|---|---|
| `deribit_BTC-PERPETUAL_1m` (primary) | 43,204 | **REAL** | 30.0021 d |
| `delta_BTC_USDT_1m` | 43,500 | **REAL** | 30.2076 d |
| `binance_futures_klines_BTCUSDT` | 18,720 | **PROXY** (reference-only, cannot promote alone) | 10.9993 d |
| `delta_l2_orderbook_BTCUSD` | 268 | **REAL** (bounded multi-level L2 capture) | 0.0 d (single bounded session) |

3-pillar policy unchanged (DEC-017): Deribit = options reference, Binance/Bybit = global perp
reference, Delta = execution trigger only; reference signals alone never place an order.

## 3. Diagnostic sample days (complete UTC days, no cherry-picking)

One complete UTC day per calendar month present in the real series, warm-up = the longest
stateful lookback.

| UTC day | Decisions | Trades | Expectancy after costs |
|---|---|---|---|
| 2026-07-27 (ms `1785110400000`) | 1,439 | 6 | **−1.195440** |
| 2026-08-01 (ms `1785542400000`) | 1,439 | 0 | n/a (no trades) |

Diagnostic days are reported separately and are **never** used for promotion.

## 4. Walk-forward (purged train → validation → untouched test)

Train 14 d / validation 7 d / test 2 d, rolling chronologically; purge `62,000 ms`
(`FINALIZE_DELAY_MS`), declared embargo `0 ms`; `verify_no_overlap` + `verify_purge` called per
fold.

| Fold | Test window (UTC) | Train / Val / Test bars | Purged (train/val) | Decisions | Trades | Expectancy after costs | Max DD (abs) | Sharpe | Impl. shortfall (bps) |
|---|---|---|---|---|---|---|---|---|---|
| 0 | 2026-08-16 17:31 → 08-18 17:31 | 20,158 / 10,078 / 2,880 | 2 / 2 | 2,880 | 1 | −1.663786 | 1.664 | n/a | 4.639 |
| 1 | 2026-08-18 17:31 → 08-20 17:31 | 20,158 / 10,078 / 2,880 | 2 / 2 | 2,880 | 38 | −1.152089 | 43.779 | −24.351 | 7.081 |
| 2 | 2026-08-20 17:31 → 08-22 17:31 | 20,158 / 10,078 / 2,880 | 2 / 2 | 2,880 | 98 | −0.983397 | 100.170 | −9.877 | 10.950 |
| 3 | 2026-08-22 17:31 → 08-24 17:31 | 20,158 / 10,078 / 2,880 | 2 / 2 | 2,880 | 33 | −1.139694 | 38.261 | −23.908 | 6.752 |
| **Total** | 4 folds, contiguous, non-overlapping | — | 16 label-overlapping samples removed | **11,520** | **170** | **−1.055447** (trade-weighted) | — | — | — |

Totals: 170 trades, net PnL after costs **−179.426 USD**, 0 embargoed samples, 0 stale-data
blocks (`stale_data_block_rate = 0.0` in every fold), valid-signal rate 85.9–90.2 %,
confirmation-pass rate 32.0–43.8 %.

## 5. 30-day accumulation

Continuous real window `2026-07-26T17:31Z` → `2026-08-25T17:35Z`, span **30.0028 d**,
warm-up 30,000 ms, declared `decision_stride = 15`.

| Metric | Value |
|---|---|
| Decisions / trades | **2,881** / **13** |
| Expectancy after costs | **−1.205934** per trade |
| Max drawdown (abs) | **−15.677** |
| Sharpe / Sortino | **−30.646** / **−16.454** |
| MAE / MFE | −5.875e−06 / −5.875e−06 |
| Realized volatility | 0.014363 |
| VaR 95 / VaR 99 / Expected shortfall / tail loss | 0.0018937 / 0.0019096 / 0.0019136 / 0.0019136 |
| Valid-signal rate | 0.914613 |
| Deribit filter / Binance perp reference / Delta trigger pass rate | 0.998612 / 1.000000 / 1.000000 |
| Confirmation pass rate | 0.324887 |
| Fill rate / rejection rate | 1.000000 / 0.000000 |
| Stale-data block rate | 0.001388 |
| Implementation shortfall | 5.781 bps |
| Traded notional | 13,000 USD |
| Funding / liquidation cost | 0.0 / 0.0 USD |
| Execution latency / book participation | 0.0 ms / 0.0 (bar-based replay: latency is not measured live here) |
| Gate rejection distribution | `DATA_QUALITY` 246 · `NO_CONFIRMATION` 1,828 · `SCORE_BELOW_THRESHOLD` 755 · `SCORE_WATCH` 39 · `SCORE_ABOVE_THRESHOLD` 13 |

## 6. 90-day accumulation — measured shortfall (not fabricated)

| Requested | Available continuous | Shortfall | Satisfied | Evaluated |
|---|---|---|---|---|
| 90.0 d | **30.0021 d** | **59.9979 d** | **False** | **False** |

Reason recorded verbatim: *“no continuous 90-day run of real bars exists; window NOT fabricated
(roadmap: no silent window substitution)”*. Bars were never stitched across gaps to satisfy the
requirement.

## 7. Multiple-testing controls

**Declared trials** — 12 kernel variants (threshold ∈ {70, 75, 80, 85} × barrier multiple ∈
{1.5, 2.0, 3.0}), subsampled at a declared `bar_stride = 6` **for CSCV ranking only** (never for
reported per-window metrics). Every variant is negative:

| Threshold | Mean block return | Block Sharpe |
|---|---|---|
| 70 | −0.001249 | −15.138 |
| 75 | −0.001028 | −1.796 |
| 80 | −0.000990 | −1.290 |
| 85 | −0.000379 | −0.721 |

- **PBO (CSCV): 0.000000** — low overfitting risk; 12 trials × 10 blocks, 252 splits, supported.
- **DSR: 0.000000** — **not significant after deflation**; observed per-period SR **−1.604063**
  vs expected max SR₀ **1.664811** under 12 trials; skew 1.352937, kurtosis 3.652090.
- **Block bootstrap:** computed in memory over the 13 pooled 30-day trade returns
  (stationary / circular / IID, `n_boot = 2000`, seed 20261107) but **not persisted** — see
  §10 defect 1. No bootstrap number is claimed here.

## 8. Regimes and drift (8 regimes, real inputs only)

| Regime | States observed (share of 2,881 decisions) | Drift points |
|---|---|---|
| `volatility_regime` | `VOL_NORMAL` 1,481 (51.41 %) · `VOL_LOW` 718 (24.92 %) · `VOL_HIGH` 459 (15.93 %) · `VOL_EXTREME` 209 (7.25 %) · `UNKNOWN` 14 (0.49 %) | **ADWIN 6 + PELT 2 = 8** |
| `data_quality_regime` | `DQ_CLEAN` 2,877 (99.86 %) · `DQ_WARMUP` 4 (0.14 %) | 0 |
| `spread_depth_regime` | `UNKNOWN` 2,881 (100 %) | 0 |
| `order_book_microstructure_regime` | `UNKNOWN` 2,881 (100 %) — evaluated separately on real L2, below | 0 |
| `funding_oi_regime` | `UNKNOWN` 2,881 (100 %) | 0 |
| `options_regime` | `UNKNOWN` 2,881 (100 %) | 0 |
| `liquidation_regime` | `UNKNOWN` 2,881 (100 %) | 0 |
| `exchange_structure_regime` | `UNKNOWN` 2,881 (100 %) | 0 |

Plus the decision **score stream**: ADWIN **8** drift points.

**Honest reading of the UNKNOWN columns (a real finding, not rounded away):** the six regimes
above need per-bar spread/depth, OI + funding, GEX/IV skew, liquidation notional, or a
cross-venue lead–lag state. The primary evaluation series is Deribit 1m bars, which carry none
of those fields, so `regimes.py` degrades those regimes to `UNKNOWN` **by design** rather than
inventing a state. Consequence: their drift counts are 0 because there is no state to drift —
not because drift was measured and found absent.

**Order-book microstructure on real L2** (268 bounded multi-level Delta snapshots): evaluated
`True`, states `MICRO_BID_SKEW` **224** / `MICRO_ASK_SKEW` **44**, OBI **ADWIN 2** drift points.
The microstructure regime is real but its capture is a single bounded session (0.0 continuous
days), so it is **not** aligned to the 30-day window bars — that is why the window column above
is `UNKNOWN`.

## 9. Validation checklist — 11/11 PASS (per-item evidence)

| # | Item | Result | Evidence (as recorded by the runner) |
|---|---|---|---|
| 1 | Purge overlap between feature and label windows | **PASS** | `purged_walk_forward` with `purge_ms = FINALIZE_DELAY_MS (62,000)`; 16 label-overlapping samples removed across 4 folds; `verify_purge` called per fold |
| 2 | Apply documented embargo | **PASS** | `embargo_ms = 0` declared and identical on every fold; 0 embargo-band samples excluded from train and test |
| 3 | Fit scalers and preprocessing on training only | **PASS** | `evaluate()` fits the robust-z scaler on rows strictly before `train_end_ms` (`fit_scaler(min_obs=2)`); the fit note is recorded in every window result |
| 4 | Keep final test untouched | **PASS** | Test blocks tile chronologically without overlap (`step = test length`); `verify_no_overlap` raises on any train/test overlap; test indices never reused |
| 5 | Record all trials and parameter searches | **PASS** | 12 declared kernel variants recorded in the trials table; no random search, nothing tuned on test |
| 6 | Apply PBO/DSR where sample and trial count justify it | **PASS** | PBO 12 trials × 10 CSCV blocks = 0.0; DSR over 12 trials = 0.0 (not significant after deflation) |
| 7 | Include realistic costs and fills | **PASS** | Taker fee 5.0 bps × 2 legs, slippage 1.0 bps × 2 legs, 8 h funding accrual and triple-barrier fills inside `build_trade` (declared constants, not fitted) |
| 8 | Report negative results | **PASS** | Negative results reported verbatim: 90-day shortfall row (`satisfied = False`); no metric dropped, none rounded favourably |
| 9 | Do not promote on one metric alone | **PASS** | `promotion_decision()` requires expectancy, drawdown, PBO and DSR gates simultaneously |
| 10 | Do not promote based only on 24 selected audit days | **PASS** | Results come from the full continuous accumulation span; diagnostic days reported separately, never promoted alone |
| 11 | Baseline remains acceptable if the proposed enhancement fails | **PASS** | The deterministic baseline kernel stays the reference; any Phase 7 ML proposal must beat it under these same windows |

## 10. Promotion verdict and open defects

**`NOT_PROMOTED`** — recorded reasons:

1. expectancy after costs is not positive (**−1.205934** on the 30-day window);
2. the DSR gate is not passed (not significant after deflation).

No single good metric could have promoted the strategy; the negative expectancy, the −15.677
drawdown, PBO/DSR behaviour and the 90-day shortfall all point the same way.

**Defects observed during execution (reported, not hidden, and not patched inside the
authorised run because the authorisation covered execution + docs only):**

1. `_robustness_md()` tests `bootstrap.get("supported")`, but `bootstrap_report()` returns no
   `supported` key — so the robustness report renders `- unsupported: None` while six CI rows
   (expectancy/sharpe × stationary/circular/IID) were actually computed **and never persisted**.
   Fix: key on `expectancy_stationary`/drop the `supported` check and write the CI rows to a
   deliverable.
2. `_evidence_txt()` prints `r.get('name')` for coverage rows, but `BarSeries.as_row()` names
   that field `series` — every coverage line in the evidence txt begins with `None:`
   (bar counts and REAL/PROXY provenance are still printed correctly).
3. `_summary_md()` is implemented but never written by `write_deliverables()`, and it cites a
   stale evidence filename (`..._20261108.txt`). This report was therefore written from the
   measured run output; the generated summary remains dead code until wired.

None of the three affects any reported metric; items 1 and 2 affect only presentation.

## 11. Verification performed

| Check | Result |
|---|---|
| `tools/phase6_run.py` (real data, `DECISION_STRIDE = 15`) | **EXECUTED** — exit 0 on the reported run; all six report files written and non-empty |
| `pytest tests/test_phase6_walk_forward.py -q` | **47 passed** (16.15 s) |
| `pytest tests/ -q` (full suite) | **NOT RE-RUN in this pass** (authorisation limited to the focused suite). Last recorded full-suite result: 474 passed / 0 failed / 8 warnings (2026-11-09, unchanged code except the doc updates below) |
| Real-data provenance enforcement | PASS — `assert_real_provenance()` inside the run (synthetic / missing-file / out-of-root all raise) |
| Deliverables | `walk_forward_summary.csv` (4 folds + header), `30_day_validation.csv` (1 row), `90_day_validation.csv` (1 shortfall row), `regime_summary.csv` (13 rows), `phase6_robustness_and_pbo_dsr_report.md`, `phase6_walk_forward_and_accumulation_20261109.txt` — all present, all non-empty |

## 12. What Phase 6 does NOT claim

- It does not claim profitability, edge, or live promotability. The deterministic baseline is
  **negative after costs** on 30 days of real data and is explicitly `NOT_PROMOTED`.
- It does not claim a 90-day result. The 90-day requirement is a **measured 59.9979-day
  shortfall**, not a substituted window.
- It does not claim six of the eight regimes were measured on the decision stream — they were
  `UNKNOWN` because the primary series carries none of their inputs; the order-book
  microstructure regime was measured on real L2 separately.
- No live bot, no orders, no LIVE enablement, no gate/threshold loosening, no bulk download,
  no synthetic data, no commit.

## 13. Next phase

**Phase 7 — ML Baseline, ML Shadow Validation & Controlled Retraining.** Prerequisite (an
executed Phase 6) is met: the purged walk-forward windows, PBO/DSR trial protocol and regime
drift evidence now exist and must be reused unchanged to judge any ML challenger against this
deterministic baseline. Phase 7 stays shadow-mode only: no order authority, no autonomous
threshold/risk changes.

Before Phase 7, two cheap follow-ups are worth scheduling: (a) acquire ≥90 continuous days of
real bars so the 90-day gate can actually run; (b) feed the six `UNKNOWN` regimes their real
inputs (or declare them out of scope for the bar-level window) so the 8-regime drift requirement
is genuinely measured rather than structurally `UNKNOWN`.
