# PHASE 6 — INSTITUTIONAL INTEGRATION PREFLIGHT (STEP 2A)

**Date:** 2026-11-10
**Mode:** READ-ONLY — no source modified, no backtest run, no installs, no network
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (3.12.10)
**Graft:** `graft check` → *graph in sync* (no rebuild needed)

---

## 0. HEADLINE FINDING — the adapter already exists

The Phase 6 repair is **much smaller than the audit implied**, because
`replay/engine.py` already wires the complete institutional decision path:

| Anchor | Content |
|---|---|
| `replay/engine.py:38` | `from features.three_pillar import (...)` |
| `replay/engine.py:65` | `from scoring.institutional_scorer import InstitutionalScorer, ScoreInputs, TradeDecision` |
| `replay/engine.py:177` | `self._scorer = InstitutionalScorer()` |
| `replay/engine.py:360-424` | builds the full `ThreePillarState` from PIT-known events |
| `replay/engine.py:888-941` | `_score()` — the exact `ThreePillarState → ScoreInputs → InstitutionalScorer.compute` mapping |

So Step 2B does **not** write new business logic. It redirects `walkforward.engine.decide`
to the `replay.engine.ReplayEngine._score` contract. The seven `walkforward/` reporting
modules stay untouched.

## 1. Correction of the prior audit's defect counts

`docs/PHASE6_DECISION_PATH_AUDIT.md` is internally inconsistent and is corrected here.
It stated "11 confirmed, 1 disproved" in the table header prose and "12 of 12 confirmed
(1 DISPROVED)" in the verdict. **Correct figles:**

- **12 allegations tested.**
- **11 CONFIRMED** (#1–#12 excluding the filename sub-item).
- **1 DISPROVED** — the deliverable filename defect (#12e): `phase6_walk_forward_and_accumulation_20261109.txt`
  is correct as of `runner.RUN_DATE = "20261109"`.
- Allegation #12 bundles **four** distinct reporting defects, of which **three are confirmed**
  (bootstrap `supported` key, coverage `name` vs `series` key, embargo-not-applied + checklist
  item 10 false pass) and **one is disproved** (filename).

Also corrected: the audit's §11 checklist line "12 of 12 checked allegations confirmed" is wrong;
the correct statement is **11 confirmed / 1 disproved**, with 15 distinct defects enumerated (§7 below).

## 2. Verified reusable interfaces (actual signatures, not assumed)

### 2.1 `features/three_pillar.py` — pure, offline, deterministic

Imports only `math`, `dataclasses`, `enum`, `typing`, `features.math_checks`
(`three_pillar.py:19-33`). **No network, no clock, no filesystem, no global mutable state.**

| Function | Signature (verified) | Returns |
|---|---|---|
| `options_flow_from_chain` | `(rows, *, decision_timestamp: int, max_age_ms: int = 5_000) -> PillarFeature` (`:133`) | Pillar 1 (Deribit `OPTIONS_REFERENCE`) |
| `perp_reference_features` | `(*, funding_rows, oi_rows, trade_rows, decision_timestamp, price_now, price_prev, max_age_ms=5_000, funding_max_age_ms=None, oi_max_age_ms=None) -> Dict[str, PillarFeature]` (`:239`) | Pillars 2 (OI/Funding, market_structure, order_flow, footprint, flow_quadrant) |
| `execution_trigger` | `(*, book, trades, decision_timestamp, max_spread_bps=20.0, min_depth=1.0, max_age_ms=500) -> ExecutionTrigger` (`:338`) | Pillar 3 (Delta `EXECUTION_TRIGGER`) |
| `basis_adjust_price` | `(deribit_price, index_delta, index_deribit)` (`:108`) | Cross-venue adjustment |
| `build_three_pillar_state` | keyword-only, 14 params (`:399`) | `ThreePillarState` |
| `unfrozen_channels` | `(state) -> Dict[str, Optional[float]]` (`:451`) | the 5 previously-dead channels |

**PIT contract discovered (critical):** `_age_ok` (`three_pillar.py:119-124`) reads
**`row["receive_timestamp"]`** and rejects any row with `receive_timestamp > decision_timestamp`.
Every input row must therefore carry a flat integer-ms **`receive_timestamp`** key. `execution_trigger`
additionally requires integer-ms **`event_timestamp`** (`:352`) plus `best_bid`, `best_ask`,
`bid_size`, `ask_size` (`:363-368`).

**Historical-replay compatibility: PASS.** All three builders are pure functions of
`(rows, decision_timestamp)`; freshness is enforced by `receive_timestamp`, so future values
cannot enter. No adapter is needed for the pillar logic — only a **row-shape adapter** (§4.4).

### 2.2 `scoring/institutional_scorer.py`

- `InstitutionalScorer.compute(self, inputs: ScoreInputs, asset: str = "BTC") -> InstitutionalScore` (`:371`).
- Requires `ScoreInputs` with 3 threshold gates: `deribit_options_fresh` (`:379`),
  `delta_fresh` (`:388`), `data_quality_score >= min_data_quality_score` (`:396`) — i.e. it is
  already **fail-closed**.
- **Determinism defect (minor, cosmetic):** `compute` sets `result = InstitutionalScore(asset=asset, ts_ms=_now_ms())`
  (`:375`) — a wall-clock timestamp inside the returned record. It does **not** influence
  `final_score`, `decision` or any component; it only makes the *record* non-reproducible.
  Minimal adapter: overwrite `result.ts_ms = decision_timestamp` after `compute`.
- **State lifecycle:** the instance keeps `self._last_score` (`:228`) but nothing reads it for
  scoring, so one instance per run is safe. `self._thresholds` comes from `get_settings().entry`
  (`:227`) — config-derived, not tuned by Phase 6.

### 2.3 `analytics/*` (Phase 3 producers)

`DealerGEXEngine` (`dealer_gex.py:349`), `VannaEngine` (`:929`), `CharmEngine` (`:948`),
`CVDEngine` (`cvd_engine.py:274`), `LiveMicrostructureFeatures` (`live_microstructure.py:18`),
`features.microstructure` L1 primitives (`:55-:136`). All present and pure. **Not** wired into
Phase 6 today; `replay.engine._score` currently hard-codes `gex_score=50.0`, `vanna_score=50.0`,
`charm_score=50.0`, `gex_flip_valid=False`, `vanna_charm_combined=50.0`
(`replay/engine.py:919-931`) — i.e. the dealer-positioning block is **neutral by construction**
in Phase 4 too. That is a genuine, separately-severity'd gap (§7 D-13), not something Phase 6 introduced.

### 2.4 PIT / as-of join

`storage/phase2/pit.py:42` `asof_join(left, right, *, left_time="decision_timestamp_utc",
right_time="receive_timestamp_utc", keys=(), max_age_ms, right_event_time="event_timestamp_utc")`
— DuckDB `ASOF LEFT JOIN`, receive-time based, returns `right_age_ms` + `join_status`. This is the
correct join primitive and is already leakage-audited (`assert_no_leakage`, `pit.py:109`).

### 2.5 Phase 6 harness (to be preserved unchanged)

`engine.evaluate(window, *, scaler_kind, train_end_ms, collect_regimes, progress_every, progress, decision_stride)`
(`:547`), `build_features` (`:244`), `decide` (`:281`), `build_trade` (`:420`),
`walk_forward` (`:790`), `purged_folds` (`:842`), `trial_return_matrix` (`:854`).
Only `build_features` + `decide` need replacement; `build_trade`, the windows, purged CV,
metrics, PBO/DSR/bootstrap and regimes are correct and stay byte-identical.

## 3. Source → feature → score mapping (the Step 2B contract)

| `ScoreInputs` field | Producer | Source row requirement | Verified anchor |
|---|---|---|---|
| `options_flow_score` | `options_flow_from_chain(...).score` | Deribit chain: `delta`, `taker_buy_volume`, `taker_sell_volume`, `volume`, `implied_volatility`, `open_interest`, `receive_timestamp` | `three_pillar.py:150-170` |
| `oi_funding_score` / `market_structure_score` / `order_flow_score` / `footprint_score` | `perp_reference_features(...)[...]` | Binance/Bybit `funding_rate`, `open_interest` (≥2 rows for ΔOI), aggressor trades | `three_pillar.py:239-320` |
| `cross_exchange_confirmation` / `cross_exchange_conflict` | `perp["flow_quadrant"]` + basis | above + `index_delta`, `index_deribit` | `three_pillar.py:399-447` |
| `delta_fresh` | `execution_trigger(...).triggered` precondition | Delta book: `best_bid`, `best_ask`, `bid_size`, `ask_size`, `event_timestamp`, `receive_timestamp` (≤500 ms) | `three_pillar.py:338-372` |
| `liquidity_score` | `execution_trigger` depth/spread classification | same | `replay/engine.py:926` |
| `data_quality_score` | feature-validity aggregate | freshness/schema flags | `replay/engine.py:903` |
| `bias` / `regime` | cross-exchange + regime state | — | `replay/engine.py:934-936` |
| `gex_score`, `vanna_score`, `charm_score`, `vanna_charm_combined` | **currently neutral 50.0** | `DealerGEXEngine` rows not yet joined | `replay/engine.py:919-931` |

## 4. Data availability & overlap (the blocking finding)

Recorded evidence (Phase 4/5 evidence files + lake layout verified read-only this session):

| Dataset | Rows (recorded) | Provenance | Period | Consumer |
|---|---|---|---|---|
| `deribit_BTC-PERPETUAL_1m.csv` | 43,204 | **REAL** | 2026-07-26T17:31Z → 2026-08-25T17:34Z | price only |
| `delta_BTC_USDT_1m.csv` | 43,500 | **REAL** | 2026-07-26 → 2026-08-25 | unused |
| Binance futures klines (smoke lake) | 18,720 | **PROXY** | 2026-11 (11 days) | unused |
| `delta/l2_orderbook` (phase2 lake) | 558 rows / 1 day-file | **REAL** | 2026-11-01 (`date=2026-11-01`) | pillar 3 |
| `deribit/options_chain` (phase2 lake) | 27,104 events in capture | **REAL** | 2026-11-01 only | pillar 1 |
| `binance/futures_open_interest` | 288 (capture) / 8,064 (14 d proxy) | PROXY | 2026-10-31 day-file; 14 d proxy series | pillar 2 |
| `binance/futures_funding` | 100 (capture) / 366 | PROXY | 8 h grid | pillar 2 |
| `delta/trades` | 2,761 events | **REAL** | 2026-11-01 | pillar 3 |
| `bybit/open_interest`, `bybit/funding` | 400 / 84 | **PROXY** | Oct–Nov | pillar 2 fallback |

**Decisive overlap result:**

- Full three-pillar coexistence exists **only inside the bounded 2026-11-01 capture**
  — Phase 4 measured `book 5,864 / trade 2,761 / option 27,104 / OI 288 / funding 100 = 36,117 events`
  over a 600 s window (`1793517478386..1793518078386`), yielding **120 decisions**.
- The 30-day / 90-day 1-minute price series (Jul 26 – Aug 25) has **zero** option-chain,
  OI, funding or L2 coverage → **`INSUFFICIENT_DATA`** for any institutional accumulation window.
- Overlap between the Jul–Aug price series and the Nov capture is **0 days** (68-day gap).

**Coverage-matrix disclosure:** `tools/_p6_preflight_coverage.py` was created as a read-only
3-column metadata dumper, but its execution was refused by the environment guard, so the exact
per-dataset row counts / timestamp ranges below other than the ones previously measured are taken
from recorded project evidence (Phase 4/5 evidence files, `docs/NEXT_SESSION.md` P2-15/P2-17
tables, `data/reports/phase6_*`) and from the day-file layout verified by listing the lake paths.
Run the script (or an equivalent) under explicit authorization before Step 2B finalizes the gate
table. No dataset was modified.

**Verdict:** a 30/90-day *institutional* walk-forward is **BLOCKED on data acquisition**, not on
code. Step 2B must therefore (a) rewire the kernel, (b) evaluate institutionally on the real
600 s window as a **bounded diagnostic**, and (c) emit `INSUFFICIENT_DATA` — never a fabricated
30/90-day institutional number. The existing Jul–Aug candle-kernel outputs are preserved and
re-labelled as diagnostic evidence (§4.9).

## 5. Three-pillar confirmation mapping (as it will run after Step 2B)

| Pillar | Venue | Flag emitted | Execution authority |
|---|---|---|---|
| 1 | Deribit | `state.options_flow.provenance.reference_only = True`, `live_signal_allowed = False` (`three_pillar.py:141-149`) | none |
| 2 | Binance (Bybit fallback) | `PillarProvenance(role=GLOBAL_PERP_REFERENCE, reference_only=True)` via `_perp_provenance` (`:225`) | none |
| 3 | Delta | `ExecutionTrigger(...)` + `PillarProvenance(role=EXECUTION_TRIGGER, reference_only=False)` (`:345-353`) | only `triggered=True` |

`DEC-017` is satisfied structurally: reference-only pillars cannot place an order; the Delta
trigger is required. **Known residual defect to fix in 2B:** `replay/engine.py:367`
`perp_trades = ref_trades or delta_trades` silently substitutes **Delta (execution venue)** trades
into the **Binance reference slot** when Binance trades are absent — a venue-role violation.
Fix: `perp_trades = ref_trades` and let pillar 2 degrade to `INVALID` (fail-closed).

## 6. Required PIT join contracts

1. **Decision clock** — integer ms, monotonic, `replay.events.decision_clock(events, interval_ms)`.
   Phase 4 default `decision_interval_ms = 1_000` (`replay/engine.py:135`).
2. **Visibility rule** — a row is knowable iff `receive_timestamp <= decision_timestamp`
   (`replay/events.py:61` `is_known_at`; mirrored by `three_pillar._age_ok`).
3. **Never** order by `event_timestamp` alone; always by `(event_timestamp, receive_timestamp, venue, instrument, event_type, sequence_id, source_row_id)`
   (`replay/events.py:45` `order_key`).
4. **Join primitive** — `pit.asof_join(..., right_time="receive_timestamp_utc", max_age_ms=...)`;
   outputs `right_age_ms` + `join_status`; `assert_no_leakage` must run on every produced frame.
5. **Row-shape adapter** (the one genuinely new helper): map lake columns
   `event_timestamp_utc → event_timestamp`, `receive_timestamp_utc → receive_timestamp`,
   hoist `vendor_fields_json` payload keys (`bids_top`/`asks_top`) and the flat
   `funding_rate`, `open_interest`, `delta`, `implied_volatility`, `volume`,
   `best_bid`, `best_ask`, `bid_size`, `ask_size`. No business logic; pure rename/select.

## 7. Enumerated defects, severity and dependency order

| ID | Defect | Severity | Depends on | File:line |
|---|---|---|---|---|
| D-01 | OHLCV kernel replaces institutional score | **BLOCKER** | — | `engine.py:281-394` |
| D-02 | `InstitutionalScorer` not called | **BLOCKER** | D-01 | — |
| D-03 | Deribit reference = `rv is not None` | **BLOCKER** | D-01 | `engine.py:351` |
| D-04 | Binance reference = `close is not None` | **BLOCKER** | D-01 | `engine.py:352` |
| D-05 | Delta trigger = `volume is not None` | **BLOCKER** | D-01 | `engine.py:353` |
| D-06 | Institutionale data/window overlap = 0 | **BLOCKER (data)** | — | §4 |
| D-07 | Venue data loaded, never joined | HIGH | D-01 | `runner.py:239-250` |
| D-08 | `sigma → 0.5`, quality `100 if rv`, neutral 50 defaults | HIGH | D-01 | `engine.py:347,432,303,315` |
| D-09 | Spread = 0, funding = 0, liquidation = 0 | HIGH | D-07 | `data.py:118`, `engine.py:481`, `runner.py:281` |
| D-10 | Fitted scaler unused | MEDIUM | D-01 | `engine.py:286,595` |
| D-11 | Regimes post-hoc only (report-only) | MEDIUM (document, don't filter) | — | `engine.py:626-641` |
| D-12 | Reporting: bootstrap key, coverage key, embargo=0 + checklist item 10 | MEDIUM | — | `runner.py:546,623,271`, `overfitting.py:395` |
| D-13 | GEX/Vanna/Charm neutral 50 in the score | MEDIUM (pre-existing) | 2C | `replay/engine.py:919-931` |
| D-14 | `perp_trades = ref_trades or delta_trades` venue substitution | MEDIUM | D-01 | `replay/engine.py:367` |
| D-15 | `InstitutionalScore.ts_ms` = wall clock | LOW (cosmetic) | — | `institutional_scorer.py:375` |

**Dependency order for Step 2B:** D-01..D-05 (one change) → D-14 → D-07 → D-09 → D-08 → D-10 →
D-12 → D-06 (gating + labels) → D-11/D-15 (document/adapter) → D-13 deferred to Step 2C.

## 8. Exact files and functions for Step 2B

| File | Function / span | Change |
|---|---|---|
| `walkforward/engine.py` | `build_features` (:244), `decide` (:281) | replace body with delegation to the institutional path; keep signatures + returned keys |
| `walkforward/engine.py` | `evaluate` (:547) | build the PIT feed once per window; pass `state`/`ScoreInputs`; keep metrics/regime calls |
| `walkforward/engine.py` | `build_trade` (:420) | accept realized spread/depth from the trigger; keep cost model |
| `walkforward/engine.py` | `Decision` dataclass (:85) | add `pillar_*` fields (additive, keeps `as_row()` superset) |
| `walkforward/runner.py` | `run_phase6` | PIT joins, overlap gate → `INSUFFICIENT_DATA`, 4 reporting fixes, re-label existing output |
| `tools/phase6_run.py` | `main` | provenance + overlap pre-check |
| `tests/test_phase6_walk_forward.py` | new classes | scorer wiring, fail-closed, join leakage, reporting keys |
| **NEW** `walkforward/pit_adapter.py` | `to_pillar_rows(df)`, `build_decision_feed(series, window)` | rename/select only — no business logic |
| `replay/engine.py` | `:367` | `perp_trades = ref_trades` (remove venue substitution) |

**Untouched:** `windows.py`, `purged_cv.py`, `metrics.py`, `overfitting.py`, `regimes.py`,
`features/three_pillar.py`, `scoring/institutional_scorer.py`, `analytics/*`, `storage/phase2/*`,
`execution/*`, `risk/*`.

## 9. Proposed regression tests (Step 2B)

1. **Scorer wiring** — `decide()` output equals `InstitutionalScorer.compute(...)` on a fixed
   `ScoreInputs`; `final_score`/`decision` identical.
2. **Pillar separation** — with option rows removed → `deribit_filter_pass=False`,
   `NO_TRADE`, reason `DERIBIT_OPTIONS_STALE`; same for missing OI/funding and missing book.
3. **Fail-closed** — no `sigma=0.5` fallback; missing risk input ⇒ `NO_TRADE` + terminal reason.
4. **Venue-role invariant** — with Binance trades absent, pillar 2 must be `INVALID`
   and **must not** be satisfied by Delta trades (D-14 regression).
5. **PIT leakage** — every admitted row has `receive_timestamp <= decision_timestamp`;
   `assert_no_leakage` on the produced frame; `asof_join` `right_age_ms >= 0`.
6. **Determinism** — two runs ⇒ identical decision ledger hash and identical
   `InstitutionalScore.ts_ms` (D-15 regression).
7. **Reporting keys** — `bootstrap_report` output consumed with correct keys; coverage CSV has
   a populated `series` column; embargo>0 on every fold **or** checklist item 2 = FAIL.
8. **Checklist honesty** — item 10 must FAIL when the 30-day window is unsatisfied.
9. **INSUFFICIENT_DATA gate** — a window with no option-chain coverage returns
   `satisfied=False, reason=INSUFFICIENT_DATA`, never a synthetic decision.
10. **Preserved evidence** — the existing Jul–Aug output files remain byte-identical and carry
    `STANDALONE_OHLCV_KERNEL_DIAGNOSTIC`.

## 10. Tool usage log (this preflight)

Graft: `graft check` → in sync. Codebase-memory MCP: **not exposed this session** (source-verified
instead). ECC `python-patterns`: applied as review criteria. Caveman/cavecrew-reviewer:
**in-thread** interface review (findings D-13, D-14, D-15 came from it). Context7: not required
(all signatures read from source). Hyperresearch: **offline per project rule**.
CodeRabbit: **NOT_USED — LOCAL_ONLY_RESTRICTION**. No installs, no ML runs, no heavy backtest.
`hmmlearn`/`ruptures`/`river` boundaries preserved (PELT/HMM stay report-only and must never enter
causal features); SHAP/MAPIE remain Phase 7.

## 11. PREFLIGHT VERDICT

| Question | Answer |
|---|---|
| Can `three_pillar` run on historical PIT data without network/live state? | **YES** — pure functions, `receive_timestamp`-gated |
| Is an adapter needed? | **YES, one** — a row-shape rename/select helper (§6.5); no business logic duplicated |
| Is `InstitutionalScorer` deterministic? | **YES for score/decision**; one cosmetic wall-clock field (D-15) |
| Is Phase 4 replay reusable as the decision path? | **YES** — already imports and calls both |
| Is the Phase 6 reporting harness reusable? | **YES** — untouched apart from 4 key/label fixes |
| Is institutional 30/90-day data available? | **NO — `INSUFFICIENT_DATA`** (600 s full-pillar overlap only) |
| Can Step 2B fully "complete" Phase 6? | **NO** — it can deliver a correct institutional pathway plus a bounded real diagnostic; the 30/90-day institutional claim stays BLOCKED on data acquisition |

**Audit contradictions corrected:** 12 allegations → **11 CONFIRMED / 1 DISPROVED** (filename),
with **15 enumerated defects (D-01…D-15)** and 5 severity classes.

---

`NEXT: STEP 2B — MINIMAL PHASE 6 INSTITUTIONAL REWIRING`
