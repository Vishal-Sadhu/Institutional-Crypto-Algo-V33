# Phase 1 — Decision & Log Evidence Report

**Status:** COMPLETE (evidence collection; no production code changed)
**Date:** 2026-10-20
**Scope:** What the system actually recorded about its own decisions, what that evidence
can prove, and what it cannot prove. Complements:
- `docs/PHASE1_ARCHITECTURE_MAP.md`
- `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md`
- `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md`
- `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md`

**Hard constraints observed:** no bot started, no orders submitted, no production
configuration changed. All evidence below is from existing files on disk plus
read-only, isolated probes. Probe scripts were created under
`D:\Crypto_Algo_Resources\tmp\`; their JSON outputs were copied into
`data/reports/` for local evidence.

---

## 1. Evidence classes

| Class | Meaning | Artifacts used here |
|---|---|---|
| STATIC | Read directly from source at exact file:line | `main_async.py`, `execution/*.py`, `scoring/*.py`, `analytics/*.py` |
| RUNTIME-JOURNAL | Persisted by prior PAPER runs | `datasets/PHASE10_GEX_PAPER_SIGNALS.csv`, `datasets/V33_EXECUTION_REFERENCE_PRICES.csv`, `datasets/*TRADES.csv`, `datasets/trade_lifecycle.sqlite3` |
| RUNTIME-LOG | Text logs from prior PAPER runs | `logs/engine.log`, `logs/engine.log.1` … `.5` |
| ISOLATED-PROBE | Read-only parser/evaluator run for this audit | `data/reports/phase1_probe.json`, `data/reports/phase1_log_probe*.json`, `data/reports/phase1_test_rerun.txt` |

No artifact in this report was produced by a live order, a live bot process started in
this session, or a hosted service.

---

## 2. Runtime artifact inventory

### 2.1 PAPER signal journal

`datasets/PHASE10_GEX_PAPER_SIGNALS.csv`

| Property | Value |
|---|---|
| Schema | `execution/paper_journal.py:18-46` (`SIGNAL_FIELDS`) |
| Writer | `main_async.py:782-864` (`_log_signal` → `PaperJournal.log_signal`) |
| Data rows | **712,378** |
| Time range (UTC) | `2026-09-13T07:12:21.604429+00:00` → `2026-09-27T15:15:14.809902+00:00` |
| Symbols | BTC 356,155 / ETH 356,223 |
| Size | 404,919,500 bytes |

Daily row counts:

| Day (UTC) | Rows |
|---|---:|
| 2026-09-13 | 29,495 |
| 2026-09-14 | 33,500 |
| 2026-09-15 | 86,212 |
| 2026-09-16 | 86,231 |
| 2026-09-17 | 86,223 |
| 2026-09-18 | 86,202 |
| 2026-09-19 | 86,224 |
| 2026-09-20 | 85,477 |
| 2026-09-21 | 76,957 |
| 2026-09-22 | 47,932 |
| 2026-09-23 | 26 |
| 2026-09-24 | 813 |
| 2026-09-25 | 0 |
| 2026-09-26 | 0 |
| 2026-09-27 | 7,686 |

Coverage is **not continuous**. The collapse after 2026-09-22 and the two-day gap
coincide with the restart churn documented in §5.4.

### 2.2 PAPER trade / metrics / options journals

| File | Rows | Writer | Finding |
|---|---:|---|---|
| `datasets/PHASE10_GEX_PAPER_TRADES.csv` | **0** | `execution/execution_engine.py:843` (`log_trade` on close) | No futures PAPER trade ever closed/logged |
| `datasets/PHASE10_GEX_PAPER_METRICS.csv` | **0** | `execution/execution_engine.py:859` (`log_metrics`) | No metrics snapshot ever written |
| `datasets/PHASE11_OPTIONS_PAPER_TRADES.csv` | **0** | options paper path | No options PAPER trade ever logged |

The headers exist because `PaperJournal.__init__` creates them
(`execution/paper_journal.py:98-121`). Header-only files are **not** evidence of a
working trade loop; `log_trade`/`log_metrics` are only called on the execution path.

### 2.3 Execution reference prices

`datasets/V33_EXECUTION_REFERENCE_PRICES.csv`

| Property | Value |
|---|---|
| Schema | `execution/paper_journal.py:59-62` |
| Writer | `main_async.py:865-884` (inside `_log_signal`, after journal append) |
| Rows | **626,201** |
| Time range (UTC) | `2026-09-15T06:27:23.847424+00:00` → `2026-09-27T15:15:08.214404+00:00` |
| `delta_status=VALID` | 623,923 |
| `delta_status=STALE` | 2,152 |
| `delta_status=MISSING` | 126 |
| Bid and ask both > 0 | 626,075 (99.98%) |
| `delta_execution_price` = 0 | 126 |
| `delta_mark` > 0 | **2** (0.0003%) |
| `delta_last` > 0 | **2** (0.0003%) |
| Deribit reference = 0 | 3,498 |

This is the strongest runtime confirmation of the static finding in
`adapters/delta_ws_marketdata.py:455-531`: the official Delta WS feed provides BBO
and L2 but **not** mark/last/index/funding/OI. The execution reference mid is
generally computable from BBO, while `delta_mark`/`delta_last` are effectively
always absent.

### 2.4 Lifecycle journal (optional)

`datasets/trade_lifecycle.sqlite3`

| Property | Value |
|---|---|
| Schema | `execution/lifecycle_journal.py:79-110` |
| Activation | `V33_LIFECYCLE=1` only (`execution/lifecycle_journal.py:48-53`) |
| Event table rows | **0** |
| Distinct trade IDs | **0** |
| `lifecycle_meta` | `schema_version=1`, `created_at_ms=1789303904965` → `2026-09-13T12:51:44.965Z` |
| Finding | Schema was created in a prior run, but no lifecycle event was ever persisted |

The database proves the writer initialized; it does **not** prove any trade flowed
through `SIGNAL_LINKED → SUBMITTED → FILLED/OPENED → CLOSED`
(`execution/lifecycle_journal.py:22-28`). Its empty state is consistent with zero
trades and with the journal being disabled.

### 2.5 Engine logs

`logs/engine.log` (current) plus rotations `.1`–`.5`

| Property | Value |
|---|---|
| Time range (IST) | `2026-09-22 08:51:40` → `2026-09-27 20:44:10` |
| Size | ~104 MB across six files |
| Startup markers | **1,132** `V3.2 … STARTING` / `PAPER LOOPS : ARMED (V32_PAPER_START)` |
| Kill-switch activations | **130**, all `reason=DELTA_STALE` |
| Kill-switch auto re-arms | **52** |
| Cross-gate `CONFIRMATION_LOW` log lines | **68,583** |
| `GEX flip disagreement` lines | **143,200** |
| Scorer family-penalty lines | **45,381** (`0 independent` = 26,942; `1 independent` = 18,439) |
| Execution-stage messages (`GATE_BLOCKED`, `DELTA_PRICE_MISSING`, `OPTIONS_REJECT`, `SIZING`, `ORDER_PLACEMENT_FAILED`, `FINAL_FRESHNESS_FAIL`, `OPTIONS_PAPER`) | **0** |

The log rotations only cover 2026-09-22 onward; earlier signal-journal days have no
matching text logs on disk. Log timestamps are IST; CSV timestamps are UTC.

---

## 3. What the signal journal records

`main_async.py:804-862` builds one row per loop iteration that reaches a terminal
decision. Groups:

| Group | Fields | Source |
|---|---|---|
| Identity/time | `timestamp`, `symbol` | `PaperJournal.log_signal` default; pipeline symbol |
| Deribit dealer state | `spot_price`, `deribit_chain_ts`, `deribit_chain_age_ms`, `net_gex`, `call_gex`, `put_gex`, `gamma_flip`, `distance_to_flip`, `distance_to_flip_pct`, `vanna`, `charm`, `gex_regime`, `gex_valid`, `greeks_valid`, `flip_valid`, `eligible_strikes` | `self._latest_gex` |
| Inputs | `cvd_order_flow`, `oi_funding`, `market_structure`, `confirmation`, `conflict`, `data_quality`, `liquidity_score` | `ScoreInputs` |
| Outputs | `final_score`, `raw_score`, `bias`, `decision` | `InstitutionalScore` |
| Components | `component_gex`, `component_cvd`, `component_options_flow`, `component_oi_funding`, `component_liquidity`, `component_structure`, `component_order_flow`, `component_vanna_charm`, `component_xex`, `component_footprint` | `InstitutionalScore` |
| Source statuses | `source_gex`, `source_cvd`, `source_options_flow`, `source_oi_funding`, `source_liquidity`, `source_structure`, `source_order_flow`, `source_footprint`, `source_liquidation` | `inp.component_status` |
| Intent | `entry_price`, `stop`, `target`, `risk_usd`, `position_size`, `spread_pct` | `_log_signal` arguments |
| Outcome | `paper_position`, `signal_action`, `reason` | risk position snapshot; caller |

### 3.1 What is absent from the signal journal

- No structured **gate-stage ID** (only free-text `reason`).
- No **event-risk** state, funding-window timestamp, or calendar state.
- No **cross-exchange gate** detail beyond whatever top-level reason wins first.
- No **raw order intent** (side, order type, TIF, quantity before sizing).
- No **exchange acknowledgement** or client/order ID.
- No **threshold/config snapshot** (score threshold, weights, TTLs, mode).
- No **component weight mask** showing which components were deweighted —
  only the source status string and zero components.
- No **data-age fields** for Delta ticker/book/funding/OI (only Deribit chain age).
- No **lifecycle link** on the signal row to a `trade_id`.
- No **row checksum/sequence**, so append integrity cannot be verified.

### 3.2 Journal integrity defect

Exactly **1 of 712,378** rows (2026-09-13T15:26:18.068174+00:00, BTC) is
column-shifted/corrupt:

- `signal_action` = `550.9284561057575`
- `reason` = `0.6950112604577692`
- `source_cvd` = a timestamp string
- `source_oi_funding` / `source_liquidity` = numeric values in the wrong columns

Cause is not proven from available evidence (single writer thread is not evident in
this file path; no write lock/checksum exists). It is a **journal-integrity defect**,
not a strategy finding, and is carried into the correction backlog.

---

## 4. Runtime decision results

### 4.1 Action and decision counters

| Field | Value | Count |
|---|---|---:|
| `signal_action=NO_TRADE` | Terminal no-trade | 712,377 |
| `signal_action` corrupt | Journal defect | 1 |
| `decision=NO_TRADE` | Scorer decision | 712,378 |
| `TRADE_CANDIDATE` / `TRADE` | Never recorded | **0** |
| Futures trade rows | Never recorded | **0** |
| Options PAPER trade rows | Never recorded | **0** |

### 4.2 Score distribution

| Metric | Value |
|---|---:|
| Maximum `final_score` | **74.5428** |
| Maximum `raw_score` | 69.5428 |
| p50 / p90 / p99 / p99.9 | 39.73 / 47.23 / 55.25 / 70.37 |
| Rows ≥ 60 | 1,140 |
| Rows ≥ 70 | 716 |
| Rows ≥ 75 (WATCH threshold) | **0** |
| Rows ≥ 80 (TRADE threshold) | **0** |

Score buckets (all rows): `<40` 360,094; `40–49` 303,683; `50–59` 47,461;
`60–69` 424; `70–74` 716; `75–79` 0; `≥80` 0.

Bias: NEUTRAL 615,814 (86.4%), BULLISH 78,427 (11.0%), BEARISH 18,137 (2.5%).

**Consequence:** the trade threshold was never mathematically reachable in 13 days of
PAPER. Even the watch threshold was never reached; the maximum is 0.46 points below
it. This is consistent with the scorer asymmetry and deweighting root causes in
`docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md`, not with a market that simply never
trended.

### 4.3 Terminal NO_TRADE reason categories

Normalized by the substring before `=`:

| Reason category | Count | Share | Code origin |
|---|---:|---:|---|
| `DECISION_NO_TRADE_SCORE` | 426,680 | 59.90% | `main_async.py:690-695` |
| `DELTA_STALE — §4.A NO TRADE` | 218,379 | 30.65% | scorer block via `main_async.py:683-688` |
| `KILL_SWITCH_ACTIVE` | 65,915 | 9.25% | kill gate before inputs; `main_async.py:603-627` |
| `DERIBIT_OPTIONS_STALE: chain missing or age > 5s …` | 1,098 | 0.15% | scorer block via `main_async.py:683-688` |
| `DATA_QUALITY…` | 305 | 0.04% | scorer block via `main_async.py:683-688` |
| corrupt row | 1 | 0.0001% | journal defect |

**Never observed** in the signal journal: `INVALID_GEX` / GEX block, cross-exchange
gate, router block, futures candidate reject, options candidate reject, dual-planner
reject, sizing fail, execution gate, fill/reject. Those branches have **zero runtime
evidence**; they are reachable only after the decision gate, which no row passed.

### 4.4 Input and component status observed

| Field | Observed |
|---|---|
| `gex_valid` | true 707,293 / false 5,085 |
| `greeks_valid` | true 707,293 / false 5,085 |
| `flip_valid` | **false 701,978 / true 10,400 (1.46%)** |
| `confirmation` | mean 8.219, max 100.0 |
| `source_gex` | REAL 645,365; INVALID 1,098; blank 65,915 (kill-gate rows) |
| `source_cvd` | REAL 335,028; INVALID 218,747; INVALID_STALE_TAPE 92,687 |
| `source_oi_funding` | REAL_PARTIAL 646,462 |
| `source_liquidity` | REAL 646,462 |
| `source_options_flow` | **DEWEIGHTED_0 712,377** |
| `source_structure` | **DEWEIGHTED_0 712,377** |
| `source_order_flow` | **DEWEIGHTED_0 712,377** |
| `source_footprint` | **DEWEIGHTED_0 712,377** |
| `source_liquidation` | **DEWEIGHTED_0 712,377** |

Four configured components — options flow (6), market structure (8), order flow (12),
footprint (2) — carry **28 of 100 configured weight points** in
`config/config.yaml:69-78`; the `source_liquidation` status was also `DEWEIGHTED_0`
(liquidation is not a separate top-level weight). All five source-status families
were deweighted on essentially every row. The live score was therefore computed from
a renormalized subset, consistent with `scoring/institutional_scorer.py:292-304`.

`flip_valid=true` in only 1.46% of rows matches the log evidence of Delta vs Deribit
gamma-flip disagreement of 14–21% against a 0.4% tolerance.

---

## 5. Runtime log findings

### 5.1 Every observed block is upstream of execution

Log message counts for execution-stage outcomes over six rotations:

```
GATE_BLOCKED / DELTA_PRICE_MISSING / OPTIONS_REJECT / SIZING /
ORDER_PLACEMENT_FAILED / FINAL_FRESHNESS_FAIL / OPTIONS_PAPER  -> 0
```

There is no runtime evidence of a futures or options candidate ever being built,
sized, gated, or submitted. This is consistent with §4.1 and with the signal journal
never recording a non-`DECISION_*` reason after the score gate.

### 5.2 Independent-family penalty

`scoring/institutional_scorer.py:313-359` applies a 20% penalty when too few
independent correlation families are active. Logs:

- `only 0 independent families active — 20% penalty`: **26,942**
- `only 1 independent families active — 20% penalty`: **18,439**

The "0 families" case still applies a penalty, which means the live path can penalize
a score when **no** family is measurable. This is a separate scoring-path defect to
be addressed in Phase 2; it is not a threshold change.

### 5.3 Cross-exchange gate

- `TRADE BLOCKED by cross-exchange gate: CONFIRMATION_LOW: 0 < 50 — §30 NO TRADE`:
  **68,583** lines.
- `CrossExchangeAnalysis … CONFIRM=0 CONFLICT=0 valid=0 bias=NEUTRAL trade=False`:
  repeated every loop.

Important nuance: this log is emitted inside
`analytics/delta_vs_deribit_engine.py:118-142` (`apply_gates`) when the analytics
engine runs, **before** `_signal_loop` decides to log a top-level reason. It therefore
appears even when the top-level action is `DECISION_NO_TRADE`; it is not proof that
the pipeline's own cross gate (`main_async.py:697-702`) was reached. The journal
contains **zero** cross-gate reasons, confirming the pipeline cross gate was never
reached.

### 5.4 Operational churn

- **1,132** process starts across the log window (~5 days).
- **130** kill-switch activations, all `reason=DELTA_STALE`; **52** auto re-arms.
- Periodic `FEED DIAG` shows BBO age sometimes > 500 ms
  (e.g. `BTCUSD: 687.3 ms` at 2026-09-27 20:44:10) despite `ticker_age_ms` ~45 ms.
  The current kill switch keys on Delta freshness derived from BBO/ticker activity,
  so quiet books flap the switch.

This churn limits the evidentiary value of any single window and explains the
2026-09-23…26 journal gap. It does not change the static gate order.

### 5.5 GEX flip disagreement

`143,200` warnings such as:

- BTC: `Deribit=83709.00 Delta=95763.37 diff=14.076% (tol=0.400%)`
- ETH: `Deribit=2191.17 Delta=2752.96 diff=20.683% (tol=0.400%)`

Delta chains show 63–130 eligible strikes vs Deribit 836–988. This is the runtime
counterpart of the static finding that `flip_valid` requires genuine agreement within
0.4% (`analytics/dealer_gex.py:467-502`), and that Delta's chain is used only for flip
agreement, not as primary GEX.

---

## 6. Decision-evidence map (gate → evidence)

| Gate / stage | Static location | Evidence field / log | Runtime observed |
|---|---|---|---|
| Kill switch | `risk/kill_switch.py:139-227`; `main_async.py:588-627` | `reason=KILL_SWITCH_ACTIVE` | 65,915 signal rows; 130 activations in logs |
| GEX validity | `main_async.py:676-681` | `gex.block_reason` | 0 rows (all rows had `gex_valid` true when they reached this gate) |
| Stale / DQ block | `main_async.py:683-688`; `scoring/institutional_scorer.py:364-499` | `DELTA_STALE`, `DERIBIT_OPTIONS_STALE`, `DATA_QUALITY` | 218,379 / 1,098 / 305 |
| Decision threshold | `main_async.py:690-695`; `scoring/institutional_scorer.py` decision logic | `DECISION_NO_TRADE_SCORE=…` | 426,680; max score 74.54 |
| Cross gate (pipeline) | `main_async.py:697-702` | `block_reason` / `CROSS_EXCHANGE_BLOCKED` | 0 |
| Router | `execution/instrument_router.py:15-73` | route reason | 0 |
| Futures candidate | `execution/futures_candidate.py:57-145` | reject reason | 0 |
| Options candidate | `execution/options_selector.py:166-224` | `OPTIONS_REJECT:*` | 0 |
| Dual planner | `execution/dual_planner.py:100-238` | planner reason | 0 |
| Execution engine | `execution/execution_engine.py:294-475` | execution reason | 0 |
| Options PAPER fill | `main_async.py:995-1036` | `OPTIONS_PAPER_FILL_FAILED` / action | 0 |
| Trade close / metrics | `execution/execution_engine.py:843-859` | trades/metrics CSV rows | 0 |

---

## 7. What the evidence can and cannot prove

### Proven

1. During 2026-09-13…27 PAPER, **every** signal decision was `NO_TRADE`; zero
   candidates, zero trades, zero trade closes.
2. The binding blocks were: score below threshold (59.9%), Delta stale (30.7%), and
   kill switch active (9.3%). GEX/router/execution stages were never reached.
3. Scores never reached 75, let alone 80 (max 74.54).
4. Four configured components (28 weight points: options flow, structure, order flow,
   footprint) plus the liquidation source status were deweighted on every row.
5. Delta `mark`/`last` were effectively never populated (2 of 626,201 reference rows),
   corroborating the official-WS channel gap.
6. `flip_valid` was true in only 1.46% of rows; Delta/Deribit flips disagreed by
   14–21% in logs.
7. Kill-switch activations in the log window were 100% `DELTA_STALE` and flapped
   (130 activations / 52 re-arms).
8. No execution-path message exists in the logs, so no order/fill evidence exists.

### Not proven / not available

1. **Direction-specific BUY_CALL / BUY_PUT confirmation.** No candidate ever reached
   the options selector. Static code maps BULLISH→call and BEARISH→put
   (`execution/options_selector.py:166-224`), but there is no runtime example.
2. **Event-risk behavior.** Event risk is only evaluated in the futures execution
   gate; no execution gate was reached, and options never call it. No journal field
   records event-risk state. See `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md`.
3. **Cross-gate outcome at the pipeline level.** The 68,583 log lines come from the
   analytics engine, not the pipeline cross gate; the pipeline cross gate never ran.
4. **Exchange acknowledgements, fills, slippage, order rejects.** No order was sent.
5. **Production/VPS history.** Only local PAPER artifacts exist. No hosted or
   production logs were supplied. No claim is made about behavior outside these files.
6. **Which candidate would pass next.** With zero candidates, the post-score failure
   surface is unexercised.
7. **Journal completeness under load.** One corrupt row and no sequence/checksum
   means append integrity cannot be guaranteed; 712,378 rows are assumed complete for
   aggregate counts but not bit-perfect.

---

## 8. Evidence gaps to close in Phase 2

These are instrumentation/data requirements, not strategy changes:

1. Add a structured `gate_stage` / `block_code` field (enum) to the signal journal,
   distinct from free-text `reason`.
2. Record `event_risk_state` (CLEAR/BLOCK/UNKNOWN), funding timestamp, and calendar
   coverage.
3. Record per-loop data ages for Delta ticker/BBO/L2/funding/OI and Deribit chain, not
   only Deribit chain age.
4. Record the effective weight mask and active-family count in the score row.
5. Add a `signal_id`/`trade_id` correlation key across signal, trade, and lifecycle
   journals.
6. Add a sequence number and row checksum (or SQLite) to prevent torn CSV rows.
7. Emit metrics snapshots on a schedule even when no trade closes.
8. Log the pipeline cross gate outcome separately from the analytics engine's
   internal gate logging.
9. Preserve log rotations and timestamps with a documented timezone (IST vs UTC
   mismatch is currently implicit).
10. Capture a read-only feed-health sample (subscription list, message counts, field
    presence bitmap) at startup and periodically.

Full Phase 2 data inventory: `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md`.

---

## 9. Reproducibility

Read-only probe scripts (D-drive, per storage rule):

- `D:\Crypto_Algo_Resources\tmp\phase1_log_probe.py`
- `D:\Crypto_Algo_Resources\tmp\phase1_log_probe2.py`
- `D:\Crypto_Algo_Resources\tmp\phase1_log_probe3.py`

Copied outputs:

- `data/reports/phase1_log_probe.json` — row counts, actions, reasons, reference prices, lifecycle DB
- `data/reports/phase1_log_probe_reasons.json` — reason categories, corrupt row, reference-price presence, lifecycle meta
- `data/reports/phase1_log_probe_scores.json` — score distribution, source statuses, validity flags
- `data/reports/phase1_test_rerun.txt` — baseline test result (6 failed / 24 passed)
- `data/reports/phase1_probe.json` — isolated Phase 0 probe (Delta L1 fields, scorer asymmetry, freshness)

All probes used only `open(..., "r")` and SQLite `mode=ro`.
