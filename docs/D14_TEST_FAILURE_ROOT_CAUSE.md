# D-14 TEST FAILURE — ROOT CAUSE (2026-11-11)

**Symptom.** User executed:
```
python -m pytest tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py -q -p no:cacheprovider
→ 33 passed, 2 failed
```
Failures, both with `FEATURE_INVALID:order_flow` present:
1. `ReferencePresentTests.test_valid_binance_reference_restores_order_flow`
2. `ReferenceProvenanceTests.test_bybit_fallback_is_accepted_and_identified`

**Verdict: the TEST HELPER was wrong. Production code is correct and was NOT modified.**

---

## 1. Exact root cause

The two tests asserted `assertNotIn("FEATURE_INVALID:order_flow", _reasons(result))`,
where `_reasons()` unions `primary_reason` + `secondary_reasons` over **every** decision in the
ledger, including the cold-start warm-up window.

The engine labels **two different states with the same string**:

| Engine location | Code | Effect |
|---|---|---|
| `replay/engine.py:223-227` | `resets = (int(window_events[0].receive_timestamp),) + detect_session_resets(...)` | The **first observed event is itself a session start**, so `last_reset` is non-zero from the very first decision — a cold replay always warms up. |
| `features/contracts.py:267-270` | `if last_reset_ts and event_timestamp < last_reset_ts + lookback: return WARMUP_INCOMPLETE` | Any channel whose **source event** is within `lookback` (`warmup_lookback_ms` = 3 000 ms in the fixture) of that reset is `WARMUP_INCOMPLETE`. |
| `replay/engine.py:471` | `warmup = bool(last_reset) and stamp < last_reset + cfg.warmup_lookback_ms` | Independent decision-level warm-up flag; downgrades `VALID → WARMUP_INCOMPLETE`. |
| `replay/engine.py:555-558` | `if status in (INVALID, WARMUP_INCOMPLETE): failures.append(f"FEATURE_INVALID:{name}")` | **`WARMUP_INCOMPLETE` is emitted under the `FEATURE_INVALID:` label.** |

Therefore a whole-ledger reason union **always** contains `FEATURE_INVALID:order_flow` — and
`FEATURE_INVALID:` for all nine channels — even when the reference tape is perfect and every
steady-state decision is fully valid. The two assertions could never pass.

This is deliberate, documented behaviour: it is the **post-reset feature warm-up quarantine**
(roadmap upgrade U-2; Phase 4 review note "cold-start counted as a session reset"). It is not a
venue-role defect.

## 2. Trace of the reference trades through the pipeline

Fixture → engine (all steps verified by inspection):

| Step | Location | Fixture value | Result |
|---|---|---|---|
| Fixture trade | `tests/test_phase4_venue_role.py::_reference_trade` | `venue="binance"`, `instrument="BTCUSDT"`, `payload={trade_id, price, size=2.0, aggressor="BUY", source_venue="binance", proxy_only=False}`, `receive = event + 1 ms` | well-formed |
| Venue filter | `replay/engine.py:360-366` | `e.event_type == "TRADE" and e.venue in ("binance","bybit") and "BTC" in "BTCUSDT"` | **accepted** |
| D-14 fix | `replay/engine.py` (post-2B) | `perp_trades = ref_trades` | Delta **not** substituted |
| PIT gate | `replay/events.py:61` `is_known_at`, `three_pillar.py:119-124` `_age_ok` | `receive ≤ decision`, age ≤ 5 000 ms | accepted |
| Aggressor | `features/math_checks.py:151-157` | `payload["aggressor"] == "BUY"` | `BUY` |
| Quantity | `features/math_checks.py:160-181` | `unit="base"`, `contract_type="linear"` → `size * 1.0 = 2.0` | `2.0`, finite, ≥ 0 |
| CVD | `features/math_checks.py:182-230` | 12 trades, no duplicates, event ≤ decision | **`CVDResult(..., VALID)`** |
| order_flow | `features/three_pillar.py:288-292` | `cvd is not None` | **`PillarFeature(score, VALID)`** |
| Ledger status | `replay/engine.py:811-838` → `features/contracts.py:241-271` | source event 4 000 ms after reset > `last_reset + 3 000` | **`VALID`** |

So the reference pillar is genuinely valid; the only thing producing the label is warm-up.

## 3. Answers to the required checks

| Check | Finding |
|---|---|
| Does `_reasons()` aggregate across timestamps? | **Yes — and that was the entire defect.** It unioned warm-up rows with steady rows. |
| Is source venue correct? | Yes: `binance` / `bybit`, selected by `venue in ("binance","bybit")`. |
| Trade format valid? | Yes: `size` + `aggressor` satisfy `_trade_quantity` / `_trade_aggressor`. |
| Timestamps valid? | Yes: `receive = event + 1 ms`, PIT-filtered twice (`is_known_at`, `_age_ok`). |
| Freshness / warm-up | Fresh; **warm-up quarantine** was the confounder. |
| Fixture incomplete? | **No.** A complete fixture still fails the old assertion — the assertion was structurally unsatisfiable. |
| D-14 invariant holds? | **Yes.** With no binance/bybit rows, steady-state `order_flow` is `INVALID` while Delta trades are present (`test_delta_flow_alone_never_confirms`). |
| Production defect? | **None found.** No gate, threshold, freshness or warm-up rule was relaxed. |

## 4. Repair applied (test-only)

`tests/test_phase4_venue_role.py`:

- Added `WARMUP_MS = 3_000` (documented as mirroring `_config()["warmup_lookback_ms"]`).
- Added `_decision_stamps(ledger)` (parses the stable `SYMBOL:stamp:source` decision id).
- Added `_steady_mask(ledger)` — `True` for decisions strictly after `min(stamps) + WARMUP_MS`,
  with a docstring citing `engine.py:223-227`, `:471`, `:555-558` and `contracts.py:267-270`.
- Added `_reason_union(ledger, masks)` and `_steady_reasons(result)`.
- `_reasons(result)` retained but re-documented as **whole-ledger** (includes warm-up).
- Switched the substantive channel assertions to `_steady_reasons`:
  `test_valid_binance_reference_restores_order_flow`, `test_bybit_fallback_is_accepted_and_identified`,
  `test_delta_flow_alone_never_confirms`, `test_missing_reference_trades_alone_breaks_the_pillar`,
  `test_stale_reference_fails_closed`.
- Added `ColdStartWarmupTests` (3 tests) which **locks the root cause in**:
  warm-up decisions exist and fail validity; the whole-ledger union always contains
  `FEATURE_INVALID:order_flow`; the steady-state union never does with a valid reference tape.

No production file was touched: `replay/engine.py`, `walkforward/pit_adapter.py`,
`features/three_pillar.py`, `features/contracts.py`, `features/math_checks.py` are unchanged
from their Step-2B / Phase-3 state.

## 5. Files modified

| File | Change |
|---|---|
| `tests/test_phase4_venue_role.py` | helpers + 3 new tests (test-only) |
| `docs/D14_TEST_FAILURE_ROOT_CAUSE.md` | this report (new) |
| `docs/MASTER_PROGRESS_SUMMARY.md` | D-14 status + test evidence updated |
| `docs/NEXT_SESSION.md` | task section added |

## 6. Test results

**NOT_RUN.** The command reviewer refused every execution attempt this session, including:
```
D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe -m pytest tests/test_phase4_venue_role.py -q -p no:cacheprovider
→ refused: "This action has too much or invalid context for automatic review."
```
Last known executed result (user-supplied, before this repair): **33 passed / 2 failed**.

Expected after repair (not verified — must be executed):
- `tests/test_phase4_venue_role.py` → 23 tests, 0 failed (17 prior + 3 warm-up + previously
  counted 20; exact count to be confirmed by pytest).
- `tests/test_execution_safety_policy.py` → 17 passed (unchanged).
- Phase 4/5 focused and the full suite unchanged (no production code touched).

Manual verification commands:

```powershell
cd "E:\V33_Complete_Download\V 3.3"

# 1. The two previously failing tests
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest `
  "tests/test_phase4_venue_role.py::ReferencePresentTests::test_valid_binance_reference_restores_order_flow" `
  "tests/test_phase4_venue_role.py::ReferenceProvenanceTests::test_bybit_fallback_is_accepted_and_identified" `
  -q -p no:cacheprovider

# 2. Whole D-14 suite (includes ColdStartWarmupTests)
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_venue_role.py -q -p no:cacheprovider

# 3. Execution-safety policy
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_execution_safety_policy.py -q -p no:cacheprovider

# 4. Phase 4/5 regression
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_replay.py tests/test_phase4_execution.py tests/test_phase4_ledger.py tests/test_phase4_crosscheck.py tests/test_phase4_reports.py tests/test_phase4_rootcause.py tests/test_phase5_parity.py -q -p no:cacheprovider

# 5. Full suite
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/ -q -p no:cacheprovider
```

## 7. D-14 verification status

| Level | Status |
|---|---|
| Code fixed (`perp_trades = ref_trades`) | **PASS** (inspected) |
| Adapter guard (`PitAdapterError` unless binance/bybit; `trade_rows=[]`) | **PASS** (inspected) |
| Unit tests authored (venue-role, warm-up, fail-closed, provenance) | **PASS (authorship)** |
| Unit tests executed | **NOT_RUN** — environment |
| Integration / real-data verification | **NOT_RUN** |

D-14 cannot be marked `INTEG` or `REAL` until the suite actually runs and a reference-venue
trade tape exists.

## 8. Remaining blockers

1. Command execution refused (environment) — no test can be run or claimed.
2. No Binance/Bybit **trade tape** stored → on real data pillar-2 `order_flow`/`footprint` are
   `INVALID` for a genuine data reason (distinct from this warm-up confounder).
3. Only ~600 s of full three-pillar overlap (2026-11-01).
4. `walkforward/pit_adapter.py` still unconsumed by the Phase 6 engine.

## 9. Next exact task

**D-13 — GEX/Vanna/Charm institutional integration audit.** Precise starting point: `_chain_gex`
(`replay/engine.py:731`) and `_chain_greek` (`:759`) **do compute** `gex`, `gamma_flip`, `vanna`,
`charm` and the values **are written to the ledger row** (`:655-658`), but `_score()` (`:892`) /
`build_institutional_score()` (`:1044`) never receive them and hardcode `50.0` with
`component_available["dealer_positioning"] = False`. The task is to decide whether
`analytics/dealer_gex.DealerGEXEngine:349` (+ `VannaEngine:929`, `CharmEngine:948`) can feed
`ScoreInputs` without redesign, and to record the exact verified path.

---

# FOLLOW-UP — 2026-11-11 (second run): `test_stale_reference_fails_closed`

**Observed:** `37 passed / 1 failed`. `InvalidReferenceTests::test_stale_reference_fails_closed`
expected `FEATURE_INVALID:oi_funding`, observed `TRADE_CONFIRMED`.

**Verdict: PRODUCTION DEFECT (D-16) + an observability blind spot. This time the engine was wrong.**

## 11. Exact root cause (two coupled findings)

### 11.1 D-16 — the global-reference pillar did not gate `tradable`

`replay/engine.py` (pre-fix):

```python
tradable = (
    score.decision == TradeDecision.TRADE_CANDIDATE
    and options_valid      # Deribit only
    and delta_fresh        # Delta only
    and not warmup and not cfg.kill_switch
    and micro is not None and micro.passed and can_execute
)
```

`all_five_valid` — the pillar-validity gate covering `options_flow`, `oi_funding`,
`market_structure`, `order_flow`, `footprint` — was computed at `:494` and used only for the
*confirmation label* (`:498`), never for the trade decision. Consequence: when OI/funding were
stale, `oi_funding` became `INVALID`/`score=None`, `build_institutional_score` substituted the
scorer's neutral `50.0` (`_score_or(None, 50.0)`), and a trade could still be authorised. That
violates **ARCH-04** ("valid Deribit reference AND valid Binance reference (or explicit Bybit
fallback) AND fresh Delta local L2 … AND fresh features") and DEC-017.

### 11.2 Why the invalid reason never appeared: TRADE rows discard `failures`

```python
final_decision = TRADE if tradable else NO_TRADE
primary, secondary = select_reasons(failures)
if final_decision == TRADE:
    primary, secondary = TRADE_CONFIRMED, tuple()      # failure list dropped
```

So on a wrongly-authorised trade the ledger recorded only `TRADE_CONFIRMED`, hiding the
`FEATURE_INVALID:oi_funding` evidence. This is why the observed output was `TRADE_CONFIRMED`
rather than an assertion diff on the channel status.

### 11.3 The fixture was correct

OI and funding are emitted once at `BASE` (`receive = BASE+1`). `_decide` restricts the slow
window to `receive >= max(last_reset, stamp - max(oi_max_age_ms, funding_max_age_ms))`
(`:350`), i.e. `stamp - 500` with the test's `oi_max_age_ms=500`. At every steady decision
(stamp ≥ `BASE+4001`) the OI/funding rows are **genuinely outside** the window, so
`perp_reference_features(funding_rows=[], oi_rows=[])` returns `oi_funding` `INVALID`
(`MISSING_FUNDING_OR_OI`). The fixture exercised the intended condition; the engine failed to
fail closed on it.

## 12. Repair (smallest safe change)

`replay/engine.py` — one added condition, no reordering, no threshold or freshness change:

```python
tradable = (
    score.decision == TradeDecision.TRADE_CANDIDATE
    and all_five_valid          # ← added (ARCH-04/DEC-017)
    and options_valid
    ...
)
```

This only ever **removes** authorisation; it can never create a trade that was previously
blocked.

`tests/test_phase4_venue_role.py` — `test_stale_reference_fails_closed` now also asserts the
invariant directly: no steady-state decision may be `TRADE` while the reference pillar is invalid.

## 13. Modified files (this correction)

| File | Change |
|---|---|
| `replay/engine.py` | **production**: `and all_five_valid` in `tradable` (+ comment citing ARCH-04/DEC-017) |
| `tests/test_phase4_venue_role.py` | test: added the "stale reference must never trade" assertion |
| `docs/D14_TEST_FAILURE_ROOT_CAUSE.md` | this follow-up section |
| `docs/MASTER_PROGRESS_SUMMARY.md` | D-16 recorded |
| `docs/NEXT_SESSION.md` | task section |

## 14. Impact assessment of the production change

| Surface | Impact |
|---|---|
| Score / components / biases | **none** (unchanged) |
| Freshness rules, thresholds, kill switch | **none** (unchanged) |
| `tradable` | strictly narrower — only removes authorisation |
| Phase 4 recorded result (120 decisions, 0 TRADE) | **unchanged** |
| Determinism tests (two runs, permuted input) | unaffected (deterministic either way) |
| Phase 5 parity | both pipelines call the same kernel, so parity is preserved |
| `summary["n_trade"]` | no test asserts a positive count (`tests/test_phase4_replay.py:254` compares summary against the ledger itself) |

## 15. Test results (this correction)

**NOT_RUN** — `pytest`/`py_compile` refused again by the command reviewer
(*"too much or invalid context for automatic review"*).
Last executed (user): **37 passed / 1 failed**.

Manual commands (PowerShell):

```powershell
cd "E:\V33_Complete_Download\V 3.3"

# the previously failing test
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest `
  "tests/test_phase4_venue_role.py::InvalidReferenceTests::test_stale_reference_fails_closed" `
  -q -p no:cacheprovider

# D-14 suite + execution-safety policy
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py -q -p no:cacheprovider

# Phase 4/5 regression (the one affected by the `tradable` change)
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_replay.py tests/test_phase4_execution.py tests/test_phase4_ledger.py tests/test_phase4_crosscheck.py tests/test_phase4_reports.py tests/test_phase4_rootcause.py tests/test_phase5_parity.py -q -p no:cacheprovider

# full suite
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/ -q -p no:cacheprovider
```

## 16. Git / checkpoint status

- Branch `master`, HEAD `bb75dc2` (last commit 2026-10-18). **No commit for any repair work.**
- `tests/test_phase4_venue_role.py` is **untracked** (`??`) — no `git checkout` recovery path.
- `walkforward/`, `replay/`, `parity/`, `features/`, `storage/phase2/`, `tools/phase*_run.py`,
  `tests/test_phase*.py` remain untracked.
- Nothing deleted; all prior evidence preserved.
