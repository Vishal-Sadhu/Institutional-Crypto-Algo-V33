# PHASE 6 — STEP 2B REPAIR REPORT

**Date:** 2026-11-11
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (3.12.10)
**Verdict: `PARTIALLY_REPAIRED`** — the venue-contamination and determinism defects are fixed in
code and the PIT adapter is written, but the **engine kernel replacement and all test execution
were blocked by an environment failure**: every Python invocation in this session was refused by
the command reviewer (`This action has too much or invalid context for automatic review`). No test
was run, no backtest was run, and no claim of verification is made below beyond code inspection.

---

## 1. Git baseline and modified files

`git status --short` at start of step: 20 tracked files already modified (pre-existing Phase 1B/2/3
work), `PERCH.md`, `walkforward/`, `replay/`, `parity/`, `features/`, `storage/phase2/`, `tools/phase*.py`,
`tests/test_phase*.py` **untracked**. There is **no committed baseline** for `walkforward/` or `replay/`,
so no `git checkout` restore path existed; changes were applied surgically and re-read for structure.

| File | Change | Verified |
|---|---|---|
| `replay/engine.py` | D-14 venue-contamination fix; shared `build_institutional_score`; D-15 boundary normalisation; `_score` delegates | inspected (structure read back), **not executed** |
| `walkforward/pit_adapter.py` | **NEW** — PIT row translation + `PillarFeed.state_at` | inspected, **not executed** |
| `walkforward/engine.py` | **NOT CHANGED** (see §8 blocker) | — |
| `walkforward/runner.py` | **NOT CHANGED** (depends on §8) | — |
| `tools/phase6_run.py` | **NOT CHANGED** | — |
| `tests/test_phase6_walk_forward.py` | **NOT CHANGED** (no new tests; cannot run them) | — |
| `tools/_p6_inspect_lake.py`, `tools/_p6_preflight_coverage.py` | read-only schema/coverage helpers added in Step 2A-2B | n/a (execution refused) |
| `docs/PHASE6_STEP2B_REPAIR_REPORT.md` | this report | — |

## 2. Exact changes and root causes

### 2.1 D-14 — execution venue contaminating the global reference (FIXED in code)

`replay/engine.py`, the line that read:

```python
perp_trades = ref_trades or delta_trades
```

now reads:

```python
# Audit defect D-14 (fixed 2026-11-11): Delta is the EXECUTION venue and
# must never populate GLOBAL_PERP_REFERENCE. When the reference venue has
# no tape here, the pillar degrades to INVALID and scoring fails closed
# instead of borrowing execution-venue flow as if it were a global signal.
perp_trades = ref_trades
```

**Root cause:** `ref_trades` selects only `venue in ("binance","bybit")` events; when the reference
venue had no tape in the window, the expression silently fell back to Delta — the *execution* venue —
so `GLOBAL_PERP_REFERENCE` could be satisfied by the venue it is supposed to be independent of.
This is a DEC-017 role violation, not a data-quality nuance. With the fix, an empty reference tape
yields `CVDResult(..., INVALID, "NO_TRADES_AFTER_FILTER")`, `order_flow`/`footprint` scores become
`None`, and `InstitutionalScorer` receives `component_available[...] = False` instead of borrowed flow.

**Not verified by execution** — no test was runnable this session (§9).

### 2.2 D-15 — wall-clock timestamp inside the scorer record (FIXED at the boundary)

`InstitutionalScorer.compute` sets `result = InstitutionalScore(asset=asset, ts_ms=_now_ms())`
(`scoring/institutional_scorer.py:375`). That is the **production** scorer and was **not modified**
(no justification to change production behaviour). Instead the shared boundary function
`replay.build_institutional_score(..., decision_ts=...)` overwrites `result.ts_ms` with the
market/decision timestamp:

```python
result = scorer.compute(inputs, asset=asset)
if decision_ts is not None:
    # D-15 boundary normalisation: market/decision time, never wall clock.
    result.ts_ms = float(int(decision_ts))
```

`final_score`, `decision`, every component and every adjustment are untouched — only the record
stamp is normalised, so replay/walk-forward comparisons become reproducible without altering the
scorer's mathematics.

### 2.3 Single shared scorer — no second implementation

`ReplayEngine._score` (`replay/engine.py:892-919`) is now a **delegator**:

```python
return build_institutional_score(state=..., scorer=self._scorer, asset=self._asset_root)
```

and `build_institutional_score` (module level, end of file) holds the **one** copy of the
`ThreePillarState → ScoreInputs → InstitutionalScorer.compute` mapping, extracted verbatim from the
former `_score` body (including `gex_score=50.0`, `vanna_score=50.0`, `charm_score=50.0`,
`gex_flip_valid=False`, `vanna_charm_combined=50.0`, `cross_exchange_*`, `liquidity_score` bands,
`_score_or` fallbacks, `component_available`). Phase 6 was always going to call this; no competing
scorer, strategy or three-pillar implementation was created.

> **Repair note (disclosed):** during this step an intermediate edit briefly produced a duplicated
> `_simulate`/`_score` structure in `replay/engine.py`. It was re-read and repaired in-place back to a
> single `_score` delegator + single `_simulate` implementation. Because `replay/` is untracked there
> was no git restore available; the file was verified by reading `_score`, `_simulate` and the module
> tail. **It has not been compiled or executed.**

### 2.4 `walkforward/pit_adapter.py` (NEW) — translation only, zero business logic

- `to_ms()` proves the timestamp unit against a millisecond floor (`MS_FLOOR = 1e12`) and **refuses**
  to guess between s/ms/µs.
- `_book_rows` → `best_bid/best_ask` from the canonical `bid_price/ask_price`, `bid_size/ask_size`
  passthrough, top-of-book fallback from `vendor_fields_json` (`bids_top`/`asks_top`).
- `_trade_rows` → `cvd_from_trades` contract (`side`, `size`, `price`, `trade_id`, multiplier).
- `_option_rows` → `options_flow_from_chain` contract (`delta`, `implied_volatility`,
  `open_interest`, `volume`, `taker_buy_volume`/`taker_sell_volume` from payload).
- `_oi_rows`, `_funding_rows` → `perp_reference_features` contract.
- `_dedupe` on `(event, receive, sequence_id, instrument_id, source_row_id)`; `_order_key`
  ordering identical to `replay.events.order_key`.
- `PillarFeed.state_at(ts)` calls **only** `options_flow_from_chain`, `perp_reference_features`,
  `execution_trigger`, `basis_adjust_price` and constructs `ThreePillarState` exactly as
  `ReplayEngine` does. It contains no scoring.
- **Fail-closed guards:** `reference_venue` must be in `("binance","bybit")` (`PitAdapterError`
  otherwise) — Delta can never be named as the reference; `state_at` raises
  `NO_PRICE_KNOWN_AT_DECISION` rather than substituting `0.0`; `perp_reference_features` is called
  with `trade_rows=[]` (no reference tape is stored) so pillar 2 flow degrades to `INVALID` instead
  of being filled with Delta trades (D-14 enforced at the Phase 6 boundary too).
- `complete_pillar_overlap()` returns the first/last timestamp where book **and** options **and** OI
  all exist, for the `INSUFFICIENT_DATA` gate.

## 3. Repaired institutional call graph (target; `engine.py` wiring NOT yet done)

```
tools/phase6_run.py
  └─ walkforward.runner.run_phase6
       ├─ data.load_all_series()                      # prices + PROXY reference bars (provenance asserted)
       ├─ pit_adapter.load_pillar_feed()              # NEW: book / options / OI / funding (PIT rows)
       ├─ pit_adapter.PillarFeed.complete_pillar_overlap()   # NEW: INSUFFICIENT_DATA gate
       └─ WalkForwardEngine(..., pillar_feed=feed)     # ⬅ REMAINING WIRING
            └─ evaluate()
                 ├─ feed.state_at(ts)                  # ThreePillarState (verified consumers only)
                 ├─ replay.build_institutional_score(  # ONE shared scorer
                 │     state=..., scorer=InstitutionalScorer(), decision_ts=ts)
                 ├─ build_trade(...)                   # unchanged cost/label layer
                 └─ _classify(...)                     # unchanged 8 regimes (report-only)
```

Phase 4 path after this step:

```
ReplayEngine.replay
  ├─ (ref_trades only — D-14 fixed)
  ├─ ThreePillarState via the same five builders
  └─ _score → build_institutional_score → InstitutionalScorer.compute
```

## 4. Evidence of real InstitutionalScorer invocation

**NONE this step.** The scorer is *reachable* from Phase 6 by construction (§3) but no invocation was
executed because Python execution was refused. The prior real invocation evidence stands unchanged:
Phase 4 replay produced 120 decisions through `InstitutionalScorer` (ledger
`a5d064efdfb1f47a…`), and Phase 5 reconstructed the same scores independently
(`parity/score_reconstruct.py`). **Test 11 in §8 of the brief ("real overlapping data reaches the
actual InstitutionalScorer") is NOT_RUN.**

## 5. Evidence of source-specific confirmation

| Pillar | Independent evidence required | Enforced by | Status |
|---|---|---|---|
| Deribit `OPTIONS_REFERENCE` | fresh option-chain rows (`receive_timestamp` ≤ decision, age ≤ 5 s) else `NO_FRESH_CHAIN_ROWS` | `three_pillar.py:133-170` | wired via adapter, **NOT executed** |
| Binance/Bybit `GLOBAL_PERP_REFERENCE` | fresh funding + ≥2 OI rows; **no Delta substitution** | `three_pillar.py:239-320` + D-14 fix + `reference_venue` guard | wired, **NOT executed** |
| Delta `EXECUTION_TRIGGER` | fresh book (≤ 2 s) with valid bid<ask, spread ≤ 20 bps, depth ≥ 1 | `three_pillar.py:338-372` | wired, **NOT executed** |

## 6. D-14 correction evidence

- Code: `perp_trades = ref_trades` (comment retained in place) — `replay/engine.py`.
- Adapter: `PitAdapterError` if `reference_venue` is not a reference venue; `trade_rows=[]` for pillar 2.
- **Test proving Delta cannot satisfy the reference (`TestVenueRoleInvariant`) is NOT WRITTEN/RUN** —
  drafted in §9 of the preflight (test #4). This is the single most important missing artefact.

## 7. D-13 status — deferred to Step 2C (unchanged, and now explicitly separated)

`build_institutional_score` carries the **unchanged** neutral dealer-positioning block:

```python
gex_score=50.0, vanna_score=50.0, charm_score=50.0,
gex_flip_valid=False, vanna_charm_combined=50.0,
```

and `component_available["dealer_positioning"] = False`, `["vanna_charm"] = False`.

**This is not a measured options-positioning result**: the scorer treats the block as unavailable
via `component_available`, and 50.0 is the scorer's documented neutral input, not a value Phase 4 or
Phase 6 measured. **No change was made to `InstitutionalScorer` mathematics and no neutral data was
fabricated to obtain a PASS.**

The verified path that *could* connect it (documented, not implemented): `analytics.dealer_gex.DealerGEXEngine`
(`dealer_gex.py:349`) → `VenueGEXSnapshot`/`GEXStrikeRow` → `DealerGEXResult.dealer_gex_score`, plus
`VannaEngine` (:929) and `CharmEngine` (:948), all of which read the same Deribit option chain the
adapter already loads. Connecting them changes the score, so it requires its own validation window →
**Step 2C**, as instructed.

**Test 12 ("invalid GEX/Greeks states cannot masquerade as valid evidence") is NOT_RUN.** The
structural answer is that `component_available` is `False` for both families, so the correlation
adjustment cannot count them as independent confirmations — but that needs a test.

## 8. BLOCKER — why `walkforward/engine.py` was not changed

The brief's §3A/§3E/§3F require replacing the kernel inside `decide()`/`evaluate()`. That is a
behaviour-changing rewrite of the module that the entire 474-test suite and the existing Phase 6
hashes depend on. **With code execution refused, that edit could neither be compiled nor tested**,
and an unverifiable rewrite risks destroying the only working harness. The correct engineering
decision was to stop rather than ship unverified changes to the trading decision path.

Remaining, fully specified, ready to apply:

1. `walkforward/engine.py`
   - `WalkForwardEngine.__init__(..., pillar_feed: Optional[PillarFeed] = None)`.
   - `evaluate()`: per decision index, `state = self._pillar_feed.state_at(ts)`; on
     `PitAdapterError` emit `Decision(decision="NO_TRADE", primary_reason=<code>)`.
   - `decide()`: replace the three presence checks
     (`engine.py:351 deribit_pass = rv is not None`, `:352 binance_pass = feats.get("close") is not None`,
     `:353 delta_pass = feats.get("volume") is not None`) with
     `options_flow.status == VALID`, `oi_funding.status == VALID`, `execution.triggered`;
     `score = build_institutional_score(...).final_score`; keep every returned key.
   - `engine.py:347` remove `data_quality = 100.0 if rv is not None`.
   - `engine.py:432` remove `sigma → 0.5` fallback (return `None` → no trade).
   - `engine.py:286/595` pass the fitted scaler into `decide` (or delete the fit).
   - `Decision` gains `institutional_score`, `pillar_deribit/binance/delta_status`, `block_reason`.
2. `walkforward/runner.py`
   - build the feed, call `complete_pillar_overlap()`, emit
     `30_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA` /
     `90_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA`;
   - real `funding_rate`; spread/depth from `execution_trigger`;
   - fix the four reporting defects (bootstrap `supported` key, coverage `series` vs `name` key,
     `embargo_ms=0` yet checklist item 2 PASS, checklist item 10 `or bool(diag_all(run))`).
3. `tests/test_phase6_walk_forward.py` — the 12 acceptance tests of the brief's §8.

## 9. Test results

**NOT_RUN.** Exact environment blocker:

> Every `python`/`pytest`/`py_compile` invocation in this session was rejected by the command
> reviewer with: *"This action has too much or invalid context for automatic review. Use a smaller
> action or ask the user to review it in Ask mode."* Reproduced with trivial commands
> (`python -c "print(1)"`, `... -m py_compile <file>`). Only read-only shell builtins (`ls`, `git status`,
> single simple `grep`) and file read/write tools remained usable.

Consequences, stated plainly:

- `pytest tests/test_phase6_walk_forward.py -q` → **NOT_RUN**
- `pytest tests/ -q` (full suite) → **NOT_RUN**
- `py_compile` of `replay/engine.py` and `walkforward/pit_adapter.py` → **NOT_RUN**
- bounded real diagnostic on the 2026-11-01 overlap window → **NOT_RUN**
- MLflow logging → **NOT_RUN**

## 10. Real-data diagnostic

**NOT_EXECUTED.** Per Step 2A, the only full three-pillar overlap is the bounded 2026-11-01 capture
(book 5,864 / trades 2,761 / options 27,104 / OI 288 / funding 100 = 36,117 events, 600 s → 120
decisions). It was **not** re-run. Consequently:

```
30_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA
90_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA
```

No institutional performance number is produced, claimed or implied. A 600-second capture would in
any case be a wiring diagnostic, not strategy evidence.

## 11. Preserved diagnostic history (obligation satisfied)

Untouched and not overwritten: `data/reports/phase6_walk_forward_and_accumulation_20261109.txt`,
`phase6_robustness_and_pbo_dsr_report.md`, `walk_forward_summary.csv`, `30_day_validation.csv`,
`90_day_validation.csv`, `regime_summary.csv`, `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md`
(170 walk-forward trades, net −179.426 USD, PBO 0.000000, DSR 0.000000).

These describe the **standalone OHLCV kernel** and must be labelled
`STANDALONE_OHLCV_KERNEL_DIAGNOSTIC` (re-labelling is part of the remaining runner work; the files
themselves are preserved byte-for-byte).

## 12. Remaining blockers

| # | Blocker | Type |
|---|---|---|
| B-1 | Python/pytest execution refused by the command reviewer | **environment** |
| B-2 | `walkforward/engine.py` kernel replacement not applied (untestable, per §8) | code |
| B-3 | D-14 regression test not written/run (the key acceptance test) | test |
| B-4 | No reference-venue trade tape stored → pillar-2 `order_flow`/`footprint` always `INVALID` | **data** |
| B-5 | 30/90-day institutional windows: **INSUFFICIENT_DATA** (only 600 s of full-pillar overlap) | **data** |
| B-6 | D-13 GEX/Vanna/Charm still neutral (deferred to Step 2C by instruction) | scope |
| B-7 | Four reporting defects in `runner.py` unfixed (untestable) | code |
| B-8 | `replay/engine.py` D-14 change unverified against Phase 4/5 regression tests | test |

**Phase 6 must not be marked complete and must not be promoted.** The correct status is
*institutional path prepared, kernel not yet rewired, verification blocked*.

## 13. Next-session handoff

1. Restore command execution (smallest possible first check:
   `python -m py_compile replay/engine.py walkforward/pit_adapter.py`).
2. Run the full suite **before** touching `engine.py` to confirm D-14 did not regress Phase 4/5
   (`pytest tests/test_phase4_replay.py tests/test_phase5_parity.py -q`).
3. Write and run `TestVenueRoleInvariant` (Delta trades cannot satisfy the binance/bybit pillar)
   **first** — it is the guard for the whole repair.
4. Apply the §8 wiring, then the 12 acceptance tests, then the bounded diagnostic.
5. Only then attempt the `INSUFFICIENT_DATA` gate and the reporting fixes.

---

`NEXT: STEP 2C — OPTIONS GEX/VANNA/CHARM AND INSTITUTIONAL FEATURE VALIDATION`
