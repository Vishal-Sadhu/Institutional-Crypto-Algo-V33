# PHASE 0–5 INDEPENDENT VERIFICATION UNDER DEC-017 — 2026-11-11

**Mode:** READ-ONLY audit. No source changed, no replay run, no ML. All work preserved.
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe`
**Accepted as user-supplied evidence (not independently re-executed — command reviewer refused
every `python`/`pytest` call this session):** `replay/engine.py` SYNTAX PASS,
`walkforward/pit_adapter.py` SYNTAX PASS, Phase 4/5 focused **96 passed**, full suite
**474 passed / 0 failed / 8 warnings**.

> Regression-test PASS means *nothing existing broke*. It is **not** evidence that the
> institutional integration is complete, correct or consumed. Each claim below is judged on
> code, not on the green suite.

---

## 1. D-14 venue-role isolation — **NOT TESTED (test does not exist)**

**Claim checked:** is there a test that rejects Delta (execution venue) trades as the
`GLOBAL_PERP_REFERENCE`?

**Evidence — the guard exists in code, the test does not:**

| Item | Finding |
|---|---|
| Guard (replay) | `replay/engine.py`: `perp_trades = ref_trades` with the D-14 comment; `ref_trades` filters `e.venue in ("binance", "bybit")` |
| Guard (adapter) | `walkforward/pit_adapter.py`: `PitAdapterError` unless `reference_venue in ("binance","bybit")`; `perp_reference_features(..., trade_rows=[])` — Delta rows are never passed as reference tape |
| Test coverage | `grep -rln "ref_trades" tests` → **no file** (exit 1). No test asserts "Delta trades cannot satisfy pillar 2". |
| Nearest existing tests | `tests/test_phase3_three_pillar.py`: `test_proxy_rows_marked_proxy_only` (:114) asserts `provenance.proxy_only`; `test_reference_alone_never_executes` (:247) asserts `can_execute()` needs the trigger. Neither can catch D-14 — the defect lived in `replay/engine.py`, not in `features/three_pillar.py`. |
| Phase 5 taxonomy | `tests/test_phase5_parity.py:321,330` only asserts the **diff class exists** (`DIFF_BINANCE_PERP_REFERENCE`), not that substitution is rejected. |

**Verdict:** `PARTIAL` — fixed in code, **zero regression protection**. The 96/474 PASS cannot
speak to D-14 because no test exercises it. This remains the single highest-value missing test.

---

## 2. D-15 timestamp determinism — **IMPLEMENTED BUT INERT (dead capability)**

**Claim checked:** does repeated replay produce identical timestamps?

| Item | Finding |
|---|---|
| Fix | `replay.engine.build_institutional_score(..., decision_ts=...)` overwrites `result.ts_ms` |
| Call sites | `grep -rn "build_institutional_score" --include=*.py .` → **exactly 2**: its definition (`replay/engine.py:1044`) and the `_score` delegator (`:906`) |
| `decision_ts` passed? | **NO** — the `:906` delegator passes `scorer` and `asset` only. The normalisation branch never executes. |
| Test | `grep -c "ts_ms" tests/test_phase4_replay.py` → **0**. No test asserts timestamp determinism. |
| Actual determinism | Phase 4's ledger hash `a5d064efdfb1f47a…` was identical across runs/processes, so the wall-clock field is evidently **excluded from the hash** — D-15 is cosmetic, not a correctness defect |

**Verdict:** `COSMETIC / UNVERIFIED` — the mechanism exists but nothing calls it. Either wire
`decision_ts` through `_score` and add a repeated-replay equality test, or delete the branch as
dead code. It does not threaten the existing determinism proof.

---

## 3. Is the PIT adapter consumed by the institutional decision path? — **NO. DEAD CODE.**

| Probe | Result |
|---|---|
| `grep -rln "pit_adapter" --include=*.py .` | **no file** (exit 1) — nothing imports it |
| `grep -rn "pillar_feed" walkforward/engine.py` | **no match** — `WalkForwardEngine` has no feed parameter |
| `walkforward/engine.py` imports | only `labels.*` + `walkforward.*`; **no** `features.three_pillar`, **no** `scoring`, **no** `analytics`, **no** `pit_adapter` |
| `walkforward/engine.py:351-353` | still `deribit_pass = rv is not None`, `binance_pass = feats.get("close") is not None`, `delta_pass = feats.get("volume") is not None` |

**Verdict:** `FAIL (unchanged)` — the Phase 6 decision kernel is still the standalone OHLCV
kernel. `walkforward/pit_adapter.py` is a correct-by-inspection component wired to nothing.
Therefore the institutional integration is **not** demonstrated by the 474-test PASS, and the
Phase 6 outputs remain the standalone kernel's.

---

## 4. Phase 4 GEX / Vanna / Charm — **HARDCODED NEUTRAL, NOT CALCULATED**

| Item | Finding |
|---|---|
| Replay scoring | `replay/engine.py` (now `build_institutional_score`) sets `gex_score=50.0`, `vanna_score=50.0`, `charm_score=50.0`, `vanna_charm_combined=50.0`, `gex_flip_valid=False`, and `component_available["dealer_positioning"]=False`, `["vanna_charm"]=False` |
| Parity reconstruction | `parity/score_reconstruct.py:143` `gex_score=50.0` — the same constant |
| Is the GEX engine used? | `grep -rl "dealer_gex" replay` → none; `grep -rl "dealer_gex" parity` → none. `DealerGEXEngine` is consumed by `main_async.py`, `analytics/delta_vs_deribit_engine.py`, `backtesting/production_parity.py`, `datasets/_phase10_validate.py` — **not by replay or parity** |

**Verdict:** `FAIL (fidelity gap)` — Phase 4/5 replay never computes options positioning.
20 of the 100 scorer weight points (Dealer Positioning 20 + Vanna/Charm 5, per
`scoring/institutional_scorer.py:1-16`) are neutral-by-construction. This is **honest** in the
sense that `component_available` marks the family unavailable (no fabricated measurement is
claimed, and `InstitutionalScorer` is untouched), but it is **not** production parity: the live
path (`main_async.py`) does compute GEX while replay/parity do not.

Consequence for Phase 3: P3-09 ("GEX labelled `UNSIGNED_OI_GAMMA`/`ASSUMED_SIGN_GEX` …
NOT as measured dealer positioning") is satisfied **in `analytics/`**, but replay silently
substitutes a neutral constant instead of propagating the labelled/`INVALID` state. That is an
ARCH-07-adjacent gap ("never silently substitute missing data") and is D-13, deferred to Step 2C.

---

## 5. Does Phase 5 parity compare independently validated pipelines? — **NO. Shared kernel + shared constants.**

| Item | Finding |
|---|---|
| Design statement | `NEXT_SESSION.md` Phase 5: *"The decision kernel is shared on purpose: parity proves the orchestration and journal boundary are lossless, not that a duplicated model agrees with itself."* |
| Reconstruction side | `parity/score_reconstruct.py:176` `reconstruct_score()` → `reconstruct_inputs(row)` rebuilds `ScoreInputs` **from the recorded ledger row**, then calls the same `InstitutionalScorer` |
| Self-description | `verify_reconstruction()` note: *"channel scores are reconstructed from six-decimal near-miss payloads; raw/adjusted/component fields are audit-derived, not independently recorded"* |
| Identical defect risk | Both sides hardcode `gex_score=50.0` (`replay/engine.py` shared scorer, `parity/score_reconstruct.py:143`) → the dealer-positioning family is equal **by construction**, so parity is structurally incapable of detecting that gap |

**Verdict:** `PASS for orchestration, FAIL for model validation` — P5-01 (7 levels exact) is a
genuine proof that the streaming PAPER path and the batch replay path transport events, features,
decisions and journal rows losslessly. It is **not** proof that the decision inputs are correct or
independently derived: the score is recomputed from the same recorded inputs by the same scorer,
and both sides share the same neutral constants. Parity must never be cited as strategy or
feature validation.

---

## 6. Phase 0–5 requirements still open under DEC-017

From `docs/ROADMAP_REQUIREMENTS.md` (35 rows carry ❌) plus DEC-017-specific gaps:

| Req | Status | Note under DEC-017 |
|---|---|---|
| **ARCH-01** | ❌ Not verified | End-to-end chain (… → InstitutionalScorer → Deribit ref + Delta trigger → … → walk-forward) is **not** verified end-to-end: Phase 6 never called the scorer (D-01…D-05). |
| **ARCH-06** | ❌ Not verified | The 10 proxy-provenance fields (`source_venue` … `live_signal_allowed`) are present in the canonical schema (`storage/phase2/schema.py`) but their **completeness per row** is not asserted anywhere. |
| **ARCH-07** | ❌ Not verified — **was violated** | "Never silently substitute missing data." D-14 (`ref_trades or delta_trades`) was exactly that violation. Now fixed in code, **untested**. |
| **P2-01…P2-09** | ❌ Not started (labels) | **Documentation defect:** these rows still read "Not started" although Phase 2 code exists (`storage/phase2/*`, `tools/phase2_pipeline.py`), joins are 5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE, and `PROGRESS.md` calls Phase 2 "PARTIAL". The registry contradicts the code. |
| **P2-02** | ❌ Not started | Tardis account/coverage/cost — genuinely blocked (external). |
| **P1-07** | ✅ COMPLETE (audit) | Caveated: final reason is a single free-text field; not a structured per-venue gate record. |
| **P1-14** | ✅ COMPLETE (documented) | Machine-readable lineage ledger is P4-03/C-22 — partially delivered by the 44-column decision ledger. |
| **P3-09** | ✅ Complete **in analytics** | Not honoured in replay/parity, which substitute neutral 50 instead of propagating the labelled/INVALID GEX state (see §4). |
| **P4-01** | ✅ Complete | Determinism proven by ledger hash; excludes the D-15 wall-clock field, which is unaddressed (§2). |
| **P5-01…P5-03** | ✅ Complete | As scoped — orchestration/journal parity only (§5). |

**Net position under DEC-017:** the *architecture policy* (ARCH-02…05) is recorded and Phase 3
proves the pillar semantics and fail-closed execution refusal in isolation. The *end-to-end
institutional chain* (ARCH-01) is still unverified, proxy provenance completeness (ARCH-06) is
unasserted, and the no-silent-substitution rule (ARCH-07) was violated until this week and remains
unprotected by a test.

---

## Phase-by-phase verdicts

| Phase | Verdict | Basis |
|---|---|---|
| **0** | `PASS` | 12/12 requirements complete with file evidence; document hashes recorded. |
| **1** | `PASS (with documented limitations)` | 15/15 rows complete; P1-07 free-text caveat and P1-14 ledger caveat recorded, not hidden. |
| **2** | `PARTIAL` | Code + joins exist (5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE, 0 leakage); Tardis blocked; **registry rows P2-01…P2-09 are stale and must be corrected**, ARCH-06 unasserted. |
| **3** | `PASS (feature-level)` | 11/11; dual-path math, 4-Greek finite-difference, PIT labels, pillar semantics, `can_execute()` refusal all genuinely tested. **Caveat:** P3-09 discipline stops at `analytics/` — replay does not consume the labelled GEX state (§4). |
| **4** | `PASS for replay/execution, FAIL for institutional fidelity` | 12/12 invariants, hash-stable, 44-column ledger, execution sim cross-checked by HftBacktest/NautilusTrader. But the scored path uses **hardcoded neutral GEX/Vanna/Charm** (§4) and, historically, Delta-substituted reference flow (§1). |
| **5** | `PASS for orchestration, FAIL for model validation` | 7/7 levels exact, 17 DIFF classes, 8/8 probe attribution, journal round-trip lossless. But both sides share one kernel and the same neutral constants (§5) — it cannot validate inputs, and it certifies identical defects as "parity". |

## Blocking findings (ranked)

1. **No D-14 regression test** — the venue-role invariant is unprotected (§1).
2. **PIT adapter is unconsumed** — Phase 6 is still the candle kernel (§3); ARCH-01 unverified.
3. **Replay/parity GEX is a hardcoded constant** while production computes it (§4) — replay is not production-faithful on 25 of 100 weight points.
4. **`ROADMAP_REQUIREMENTS.md` Phase 2 rows are stale** (§6) — a registry-integrity defect.
5. **D-15 branch is dead code** (§2).

## Honest statement on the supplied evidence

`96 passed` (Phase 4/5) and `474 passed / 0 failed` are accepted and useful: they show the D-14
edit and the new adapter did not regress existing behaviour. They are **not** evidence for items
1–5 above, because **none of those items has a test**. Green suites prove absence of regression,
not presence of integration.

---

`NEXT: STEP 2C — OPTIONS GEX/VANNA/CHARM AND INSTITUTIONAL FEATURE VALIDATION`
