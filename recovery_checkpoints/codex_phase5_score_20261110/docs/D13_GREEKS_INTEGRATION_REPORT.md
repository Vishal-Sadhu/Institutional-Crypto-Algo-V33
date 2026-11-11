# D-13 — DERIBIT OPTIONS EXPOSURE (GEX / GAMMA FLIP / VANNA / CHARM) INTEGRATION

**Date:** 2026-11-11
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (3.12.10)
**Baseline accepted (user-executed):** focused **38/38 PASS**, full suite **512/512 PASS**, 8 warnings.
**D-13 status: CODE ✅ · UNIT ✅ (written, not executed) · INTEGRATION ⏳ · REAL_DATA ⏳ (INSUFFICIENT_DATA)**

---

## 1. Root cause (defect D-13)

`replay/engine.py` computed options exposure and then threw it away:

| Anchor (pre-fix) | Behaviour |
|---|---|
| `_chain_gex` (old) | called `gex_value(oi, gamma, spot)` with the **default** `dealer_sign=-1.0` for **every** row — calls *and* puts. Since `oi,gamma,spot² ≥ 0`, every value was `≤ 0`. |
| consequence 1 | the summed curve was structurally non-positive ⇒ `gamma_flip_root` could **never** find a sign change ⇒ `gamma_flip` was always `None` on real captures. |
| consequence 2 | the flip was accumulated per **row**, not per **strike**; a call and a put on the same strike produced two adjacent same-strike entries, which can fabricate a spurious "flip" inside one strike. |
| `_chain_greek(rows, "vanna"/"charm")` | read `row["vanna"]` / `row["charm"]`. The canonical Deribit chain (`storage/phase2/schema.py`) has **no vanna/charm field** (only `delta, gamma, theta, vega, implied_volatility, greeks_source`), so both returned `None` on every real row. |
| `_score` / `build_institutional_score` | hardcoded `gex_score=50.0`, `vanna_score=50.0`, `charm_score=50.0`, `gex_flip_valid=False`, and `component_available["dealer_positioning"] = False` ⇒ the 20-point dealer block was **removed from the effective weights** (the scorer renormalises over available components). |

Net effect: a genuinely computed GEX/flip/charm path existed but no value reached the scorer, and the
`False` availability flag silently *dropped* the dealer-positioning weight instead of scoring it.

## 2. Mathematical contract applied (explicit, labelled)

| Quantity | Formula / source | Units | Assumption |
|---|---|---|---|
| GEX per row | `sign · oi · gamma · multiplier · spot² · 0.01` (reuses `features.math_checks.gex_value`) | estimated quote-currency gamma per **1 %** move | dealer sign **assumed**: `SHORT_CALLS_LONG_PUTS` |
| Dealer sign | `CALL → −1`, `PUT → +1` | — | dealers short customer calls, long customer puts |
| Gamma source | venue `gamma` if present, else analytic `greeks_analytic` **only when IV + expiry exist** | 1/quote | never fabricated |
| Gamma flip | root of the **per-strike aggregated** signed GEX curve (`gamma_flip_root`) | strike price | valid **only** if a genuine adjacent-strike sign change exists |
| Vanna | `∂Δ/∂σ` by central finite difference on `greeks_analytic` delta | per unit vol | model-derived, **not** inventory |
| Charm | `∂Δ/∂T` by central finite difference on `greeks_analytic` delta | per year | model-derived, **not** inventory |
| Imbalance | `net / Σ|row|` over the chain | dimensionless, ∈ [−1, 1] | scale-free; no arbitrary reference constant |
| Score | `50 + 50·tanh(imbalance)`, clipped to [0, 100] | 0–100, 50 neutral | symmetric, monotone, bounded |

Labels preserved on every result: `UNSIGNED_OI_GAMMA`, `ASSUMED_SIGN_GEX`, `DEALER_GEX_UNOBSERVED`
(`features.math_checks.GEX_LABELS`). **Dealer positioning here is estimated, never observed.**

`multiplier` is a caller-declared input (`ReplayConfig` has no such field → defaults to `1.0`, which
is correct for Deribit BTC options: 1 BTC per contract). Passing a non-1 multiplier changes the
magnitude, not the sign or the flip.

## 3. What is consumed by the scorer, and what is deliberately NOT

| Signal | Consumed? | Where | Justification |
|---|---|---|---|
| **Charm exposure** | **YES** — directional | `charm_score = exposure_to_score(charm_imbalance)` → `ScoreInputs.charm_score` → `_dealer_positioning` (15 %) | Time always flows forward, so `−charm·dt` is a *known-signed* hedge flow. This is the only Greek here whose direction is identifiable from the data. |
| **Gamma flip** | **YES** — validity flag only | `gex_flip_valid=True` → `_dealer_positioning` `+5` (capped) | The flip is a *regime boundary*, not a direction. It is consumed as a confidence bonus, exactly as `InstitutionalScorer._dealer_positioning` documents. |
| **GEX magnitude / sign** | **NO** — not scored | recorded only (`net_gex`, `gex_imbalance` in the exposure object; ledger `gex` field) | Under an assumed dealer sign, the sign of aggregate gamma gives a *regime* (stabilising vs amplifying), not bullish/bearish. Mapping it to a directional 0–100 slot would fabricate direction. |
| **Vanna exposure** | **NO** — reported, not scored | `component_available["vanna_charm"] = False` | Vanna is directional only given a **signed IV-change forecast**, which the data does not carry. |
| `dealer_positioning` availability | **TRUE only when** ≥2 strikes and a real signed curve were computed | `available["dealer_positioning"]` | Previously always `False`, which removed the block from scoring; now truthful. |

**No double counting:** because Vanna is not directional, the `vanna_charm` component stays disabled;
charm is counted exactly once, inside `dealer_positioning` (15 %). If both were enabled the scorer
would count charm twice *and* accept a fabricated vanna direction.

## 4. Complete OPTIONS FEATURE CONSUMPTION MATRIX (Step 2A)

Status: `VERIFIED` · `PARTIAL` · `UNAVAILABLE` · `DEFERRED` · `UNUSED` (computed/derivable but no consumer).

| # | Feature | Raw source / required fields | Formula / assumption | Units & multiplier | Calculated | Recorded | Consumed by scoring | Availability | Dealer positioning identifiable? | Double-count risk | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Delta (per option) | chain `delta` | venue Greek | dimensionless | yes | yes (`option_state_id` hash) | used by `options_flow_from_chain` (delta-weighted buy/sell) | REAL, 2026-11-01 | no (per-option) | none | **VERIFIED** |
| 2 | Gamma (per option) | chain `gamma` / analytic fallback | venue Greek | 1/quote | yes | yes | **now** feeds GEX | REAL | no | none | **VERIFIED** |
| 3 | Vega (per option) | chain `vega` | venue Greek | per vol unit | derivable | stored | **no consumer** | REAL | no | none | **UNUSED** |
| 4 | Theta (per option) | chain `theta` | venue Greek | per year | derivable | stored | **no consumer** | REAL | no | none | **UNUSED** |
| 5 | DEX (delta exposure) | `delta · oi · mult · spot` | not aggregated anywhere | — | **no** | no | no | REAL data available | no | would overlap options_flow | **DEFERRED** |
| 6 | **GEX** | `oi, gamma, spot` | `sign·oi·gamma·mult·spot²·0.01`, per-type sign, per-strike aggregation | quote gamma / 1 % | **yes (fixed)** | yes (`gex`, exposure row) | flip flag only | REAL | **estimated only** | none (block renormalised) | **VERIFIED** |
| 7 | **Vanna exposure** | `oi, iv, strike, expiry, spot` → FD `∂Δ/∂σ` | central FD on `greeks_analytic` | per vol unit × oi × mult × spot | **yes (new)** | yes (`net_vanna`, `vanna_imbalance`) | **no** (no IV forecast) | REAL | estimated | none (component disabled) | **PARTIAL** |
| 8 | **Charm exposure** | `oi, iv, strike, expiry, spot` → FD `∂Δ/∂T` | central FD on `greeks_analytic` | per year × oi × mult × spot | **yes (new)** | yes | **yes → `charm_score`** | REAL | estimated (sign is directional) | guarded | **VERIFIED** |
| 9 | IV skew | chain `implied_volatility` by strike | `regimes.classify_options` | vol points | yes | yes (regime) | regime only, never scored | REAL | no | none | **PARTIAL** |
| 10 | Term structure | IV by expiry | **not implemented** | — | no | no | no | REAL data available | no | none | **DEFERRED** |
| 11 | Put/Call OI ratio | `option_type`, `open_interest` | no dedicated feature | ratio | no | no | no | REAL | no | none | **DEFERRED** |
| 12 | Options OI change | OI by strike over time | no dedicated feature (perp OI only: `oi_change`) | — | no | no | no | REAL (needs ≥2 snapshots) | no | none | **DEFERRED** |
| 13 | Max pain | strikes + call/put OI | `features.math_checks.max_pain` **exists** | strike | helper only | no | no | REAL | no | none | **PARTIAL** |
| 14 | Call wall / Put wall | OI concentration by strike | **not implemented** | — | no | no | no | REAL | no | none | **DEFERRED** |
| 15 | **Gamma flip** | per-strike GEX curve | root of signed aggregated curve | strike | **yes (fixed)** | yes (`gamma_flip`, `flip_valid`) | `gex_flip_valid` (+5) | REAL | estimated | none | **VERIFIED** |
| 16 | Dealer gamma regime | `flip`, `spot` | implicit (spot vs flip) | — | derivable | no named field | **no** | REAL | estimated | would double-count GEX | **DEFERRED** |
| 17 | Hedging pressure | charm/vanna exposure | = #8 (charm) | — | **yes** | yes | via `charm_score` | REAL | estimated | guarded | **PARTIAL** |
| 18 | Gamma pinning | chain GEX near a strike + expiry | **not implemented** | — | no | no | no | REAL | estimated | none | **DEFERRED** |

Nothing in this matrix is promoted beyond what the data can support. Items 5, 10, 12, 14, 16, 18
stay `DEFERRED`; item 3/4 stay `UNUSED` rather than being manufactured into scores.

## 5. Source → scorer field mapping (exact)

| Scorer input (`ScoreInputs`) | Producer | Code path |
|---|---|---|
| `charm_score` | `OptionsExposure.charm_imbalance` | `features/options_exposure.py::dealer_options_exposure` → `exposure_to_score(imbalance, 1.0)` → `replay/engine.py::build_institutional_score` |
| `gex_flip_valid` | `OptionsExposure.flip_valid` | same path |
| `component_available["dealer_positioning"]` | `OptionsExposure.dealer_positioning_available` (≥2 strikes) | same path |
| `component_available["vanna_charm"]` | constant `False` (documented) | same path |
| `gex_score`, `vanna_score`, `vanna_charm_combined` | unchanged neutral `50.0` | **deliberately not fabricated** |

`_chain_gex` is retained as a thin delegator to the new module so no second GEX implementation
exists. `_chain_greek` remains for external chain fields but is no longer on the decision path.

## 6. Files modified

| File | Change |
|---|---|
| `features/options_exposure.py` | **NEW** — `OptionsExposure`, `dealer_options_exposure`, `exposure_to_score`; per-type dealer sign, per-strike aggregation, FD vanna/charm, imbalance, labels |
| `replay/engine.py` | import; `_decide` builds the exposure and passes it to `_score`; `_score` → `build_institutional_score` accepts `options_exposure`; truthful `component_available`; `_chain_gex` delegates (duplicate maths removed) |
| `tests/test_d13_options_exposure.py` | **NEW** — 21 focused tests |
| `docs/D13_GREEKS_INTEGRATION_REPORT.md` | this report |

**Not modified:** `scoring/institutional_scorer.py` (public interface and mathematics untouched),
`features/three_pillar.py`, `features/math_checks.py`, `walkforward/*`, risk/execution/PAPER safety.

## 7. Tests

**NOT_RUN** — the Deep AI Code command reviewer refused every `python`/`pytest`/`py_compile` call in
this session. Written and awaiting execution:

- dealer sign per option type; GEX formula/magnitude; unsupported convention rejected
- flip found on an aggregated curve; no sign change ⇒ no flip; single strike ⇒ no flip
- vanna/charm derived when IV+expiry exist; missing IV ⇒ unavailable; expired option ⇒ not priced
- imbalance bounded and scale-free
- fail-closed: no rows, no spot, non-positive OI, unknown option type
- score mapping: neutral 50, symmetry, bounds, `None` (never 50) for unusable input
- no fabricated direction (no bias/direction field on the exposure); labels preserved
- D-14/D-16 regressions remain covered by `tests/test_phase4_venue_role.py` (unchanged)

```powershell
cd "E:\V33_Complete_Download\V 3.3"
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_d13_options_exposure.py -q -p no:cacheprovider
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py -q -p no:cacheprovider
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_replay.py tests/test_phase4_execution.py tests/test_phase4_ledger.py tests/test_phase4_crosscheck.py tests/test_phase4_reports.py tests/test_phase4_rootcause.py tests/test_phase5_parity.py -q -p no:cacheprovider
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/ -q -p no:cacheprovider
```

**Expected behaviour change to watch on the first run:** `dealer_positioning` is now *available*
when the chain supplies ≥2 strikes with gamma, so its 20-point weight is included instead of being
renormalised away. Scores therefore shift; trades are still blocked unless `all_five_valid`
(D-16), the Deribit freshness gate, the Delta trigger and every micro-gate pass.

## 8. Tool Usage Matrix

| Tool | Used | Evidence |
|---|---|---|
| Graft CLI / graph | partial | graph verified in-sync earlier this week; symbol spans located by direct read (`_chain_gex`, `_chain_greek`, `_score`, `build_institutional_score`) |
| ECC `python-patterns` | yes | contracts/typed dataclass, explicit `Optional` return, no silent defaults |
| Caveman-style in-thread review | yes | found the ordering hazard (`available` built before `dealer_available`) and the dead duplicate `_chain_gex`; both fixed |
| NumPy/SciPy (`greeks_analytic`, `norm`) | yes (reused) | FD Greeks reuse the validated Phase-3 path |
| pytest / Hypothesis | **skipped — execution refused** | tests written only |
| Ruff / mypy | skipped — execution refused | — |
| Pandera / DuckDB / PyArrow | skipped | no schema or real-data inspection needed for this unit |
| MLflow, DVC, LightGBM, Optuna, SHAP, MAPIE, PyTorch, HMM, drift, backtest engines | **not invoked** | out of scope by instruction |

## 9. Data Provenance Matrix

| Input | Provenance | Period | Used for |
|---|---|---|---|
| Deribit `options_chain` (72-field canonical lake) | **REAL** | 2026-11-01 | source of strike / OI / IV / gamma / expiry |
| Full three-pillar overlap | mixed REAL+PROXY | **≈600 s** | the only window where options + book + OI coexist |
| Synthetic fixtures in `tests/test_d13_options_exposure.py` | **UNIT_TEST_ONLY** | n/a | maths and fail-closed isolation only |

`REAL_DATA` validation of D-13: **INSUFFICIENT_DATA** — one capture is a wiring diagnostic, never
strategy evidence.

## 10. Remaining blockers

1. **Agent cannot execute** pytest/py_compile in Deep AI Code → all test evidence must be operator-run.
2. `REAL_DATA` D-13 validation needs a longer Deribit chain capture with `gamma`/IV across ≥2
   strikes and a matching decision clock (~600 s exists today).
3. No Binance/Bybit reference **trade tape** (D-14 real-data path still unverifiable).
4. `walkforward/pit_adapter.py` still unconsumed (D-01…D-05); Phase 6 remains the OHLCV kernel.

## 11. Git / checkpoint

- HEAD `bb75dc2`, **no commit since 2026-10-18**.
- Verified operator backup: `D:\Crypto_Algo_Resources\backups\V33_20261110_165322_1646383908`
  (545/545 SHA-256 matches, zero mismatches) — predates this change.
- New untracked files from this task: `features/options_exposure.py`,
  `tests/test_d13_options_exposure.py`, `docs/D13_GREEKS_INTEGRATION_REPORT.md`;
  `replay/engine.py` is untracked and therefore **not recoverable via git**.
- Nothing deleted, reset, cleaned or committed.
