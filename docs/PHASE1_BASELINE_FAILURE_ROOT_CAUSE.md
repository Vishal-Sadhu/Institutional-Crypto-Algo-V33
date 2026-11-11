# PHASE 1 — BASELINE FAILURE AND ROOT-CAUSE REPORT

**Project:** `E:\V33_Complete_Download\V 3.3`
**Date:** 2026-10-20
**Baseline commit:** `bb75dc2` (production code unchanged since `30b7e68` baseline tag)
**Test rerun:** 2026-10-20, D-venv Python 3.12.10, pytest 9.1.1
**Result:** 6 failed, 24 passed in 1.57 s — identical to Phase 0 baseline
**No fixes applied.** These are Phase 2/3 correction candidates, not Phase 1 changes.

Reproduction command:

```
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/ -q
```

Captured output: `data/reports/phase1_test_rerun.txt` (local evidence; `data/reports` is partially git-ignored).

---

## 1. Failure Clusters

The six failures reduce to four root causes. Two failures share each of clusters A and D.

| Cluster | Tests | Symptom | Root cause |
|---|---|---|---|
| A | `test_bull_and_mirrored_bear_have_equal_conviction`, `test_bearish_evidence_no_longer_suppresses_sell_score` | bull 94.1 vs bear 38.9 | Scorer treats 0–100 components as absolute quality, not conviction along the chosen bias; direction-neutral components dominate the bear case |
| B | `test_neutral_metric_is_not_confirmation_denominator` | confirmation 9.09 vs expected 100 | `_aggregate_scores` includes neutral metric weights in the denominator |
| C | `test_positive_absolute_price_is_not_automatically_bullish` | `_change_direction` missing | Cross-engine direction is derived from absolute price/OI level, not change; the expected change-based API does not exist |
| D | `test_quiet_tape_does_not_mark_execution_feed_stale`, `test_stale_ticker_still_blocks_execution_freshness` | `'object' object has no attribute 'get_options_chain'` | Score builder unconditionally calls the Deribit adapter; `delta_fresh` is sourced from CVD tape activity rather than execution ticker freshness |

---

## 2. Cluster A — Directional Scorer Asymmetry

### 2.1 Exact reproduction

Inputs from `tests/test_institutional_microstructure.py:L14-L49`:

- weights: dealer 31, CVD 23, OI/funding 15, liquidity 15, vanna/charm 8, cross 8; options/market/order-flow/footprint 0
- bull: all directional components = 90, bias `BULLISH`
- bear: all directional components = 10, bias `BEARISH`
- liquidity = 100, confirmation = 100, conflict = 0, DQ = 100, fresh flags true

### 2.2 Arithmetic

Both cases trigger the options-family collapse because GEX, Vanna and Charm are all on the same side of 50 (`scoring/institutional_scorer.py:L325-L344`). Vanna/Charm is replaced by 50 in both cases.

| Component | Weight | Bull value | Bull contribution | Bear value | Bear contribution |
|---|---:|---:|---:|---:|---:|
| Dealer positioning | 31 | 90 | 27.9 | 10 | 3.1 |
| Spot/perp CVD | 23 | 90 | 20.7 | 10 | 2.3 |
| OI/funding | 15 | 90 | 13.5 | 10 | 1.5 |
| Liquidity/liquidation | 15 | 100 | 15.0 | 100 | 15.0 |
| Vanna/charm (collapsed) | 8 | 50 | 4.0 | 50 | 4.0 |
| Cross-exchange | 8 | 100 | 8.0 | 100 | 8.0 |
| **Raw total** | **100** | | **89.1** | | **33.9** |
| Confirmation bonus | | | +5.0 | | +5.0 |
| **Final** | | | **94.1** | | **38.9** |

The difference is 55.2 points. The directional components themselves are correctly mirrored (90 vs 10), but:

1. **Direction-neutral components carry 23 points** (liquidity 15 + cross 8) at 100 for both cases. They raise the bear score far more than the bull score in relative terms and prevent a mirrored bear from reaching the 80 threshold.
2. **The options-family collapse replaces 10 with 50** for the bear case, adding 3.2 points; it replaces 90 with 50 for the bull case, subtracting 3.2. This correlation control is direction-symmetric but amplifies the compression because it removes the strongest bearish options evidence.
3. **There is no bias-aware conviction transform.** The scorer assumes "higher component = bullish" but then uses the same 0–100 scale as "higher score = better trade". For a `BEARISH` bias, a component value of 10 is strong bearish evidence, yet it is treated as a low-quality score. No inversion, absolute-distance transform (`50 + |value - 50|`), or direction-normalized component is applied before weighting.

### 2.3 Why the tests are not asking for a threshold change

`test_bearish_evidence_no_longer_suppresses_sell_score` asserts that aligned bearish evidence must score higher than opposed bearish evidence. `test_bull_and_mirrored_bear_have_equal_conviction` asserts mirrored evidence must have equal conviction. Both are internal-consistency properties. They do not require lowering the 80 gate and should not be satisfied by changing thresholds.

### 2.4 Impact on live decisions

- A genuinely bearish setup built from mirrored evidence tops out around 38.9 in this test configuration, so it can never reach `TRADE_CANDIDATE=80`; the options leg requires `score.final_score` only for planning, but the main decision gate blocks before routing.
- Direction-neutral quality components can push a weak bullish signal over 80. The score can therefore be high because liquidity/cross-exchange are healthy, not because directional evidence is strong.
- The correlation-family penalty (`families_active < 2 → ×0.80`, `scoring/institutional_scorer.py:L442-L448`) is not the primary cause here (3 families are active in both cases) but adds another asymmetric risk in live configurations with fewer active families.

---

## 3. Cluster B — Neutral Metric in the Confirmation Denominator

### 3.1 Exact reproduction

`tests/test_institutional_microstructure.py:L74-L98` constructs:

- neutral OI metric, weight 10, both directions `NEUTRAL`
- agreeing bearish OBI metric, weight 1, `agrees=True`

`_aggregate_scores` returns `(9.0909, 0.0, 2, BEARISH)`; the test expects `confirmation=100`.

### 3.2 Code path

`analytics/delta_vs_deribit_engine.py:L592-L610`:

```
for m in metrics:
    if not m.both_valid: continue
    valid_count += 1
    total_weight += m.weight          # includes neutral metrics
    if m.agrees:
        agree_weight += m.weight
    elif m.conflicts:
        conflict_weight += m.weight
...
confirmation = agree_weight / total_weight * 100
```

A neutral metric is both-valid, so its weight enters `total_weight`, but it never enters `agree_weight` or `conflict_weight`. The denominator is therefore all valid metrics, while the numerator is only agreeing metrics. With weights 10 neutral and 1 agreeing, confirmation = 1/11 = 9.09%.

### 3.3 Why it matters

- Confirmation drives the +5 scorer bonus (>75), the cross-engine `CONFIRMATION_LOW < 50` gate, and the execution gate `< 60` check.
- In a market where most metrics are neutral (common in quiet or mixed conditions), confirmation is mathematically forced down even when every directional metric agrees.
- The same defect dilutes conflict: a single conflicting metric among many neutrals produces a small conflict percentage, potentially avoiding the >60 conflict gate and −20 penalty.
- The current probe and test use weight 10 vs 1 to make the effect obvious; live weights are 1.0–1.5 per metric, so the dilution is smaller but structurally identical.

### 3.4 Correct semantic target (for Phase 3, not implemented now)

The denominator should be the weight of **decisive** metrics only (agreeing + conflicting), excluding neutral and missing. If no decisive metric exists, confirmation/conflict must be explicitly undefined/neutral, not 0%. The test asserts this contract.

---

## 4. Cluster C — Absolute-Value Direction and Missing Change API

### 4.1 Exact reproduction

`tests/test_institutional_microstructure.py:L68-L72` calls:

```
engine._change_direction("px", 80_000, DataStatus.VALID)   # expected NEUTRAL
engine._change_direction("px", 79_900, DataStatus.VALID)   # expected BEARISH
```

The method does not exist: `AttributeError: 'DeltaVsDeribitEngine' object has no attribute '_change_direction'`.

### 4.2 Actual code

`analytics/delta_vs_deribit_engine.py:L188-L194`:

```
@staticmethod
def _direction(value, threshold=0.0):
    if value > threshold: return BULLISH
    if value < -threshold: return BEARISH
    return NEUTRAL
```

`_build_metric` defaults both venue directions to `_direction(level)` at `L240-L241`. Prices and OI are positive levels, so both venues are always BULLISH. The isolated probe confirms:

- `absolute_oi_directions = [BULLISH, BULLISH]`, `absolute_oi_agrees = true`
- `absolute_price_directions = [BULLISH, BULLISH]`, `absolute_price_agrees = true`

### 4.3 Additional identity defects in the same cluster

1. **Spot metric is a perp metric.** `_analyse_spot_price` uses `perp_symbol_deribit` and `perp_symbol_delta` for both legs (`L260-L264`), not spot symbols. The "spot" and "perp" price metrics therefore measure the same instruments with different weights (1.0 and 1.5), doubling one signal.
2. **OI metric is a level, not a change.** `_analyse_oi` uses `oi_usd` levels (`L372-L384`). Positive OI on both venues always agrees bullish; there is no OI change or trend comparison in the cross-engine.
3. **Basis is one-sided in practice.** `_analyse_basis` reads `ticker.basis` (`L324-L331`); Delta basis is derived from mark/index, both zero on the official WS (`delta_adapter.py:L990-L992`), so only Deribit basis contributes. The probe measured Delta basis = 0.0.
4. **Funding is the exception.** `_analyse_funding` uses signed rates (`L343-L365`) and is directionally meaningful when snapshots are valid. It should not be grouped with the absolute-level defects.

### 4.4 Why it matters

- The cross-exchange engine can report "confirmation" from two identical feeds or from two positive price levels that carry no directional information. This inflates the confirmation score and can satisfy the 60 execution gate.
- The missing `_change_direction` means the intended change-based semantics were never implemented, not merely misconfigured.
- The "spot vs perp" comparison requested by the roadmap is absent. The config's identical spot/perp symbols (`config/config.yaml:L156-L157`, `L176-L177`) make a true spot comparison impossible without a separate symbol/source.

---

## 5. Cluster D — Freshness Conflation and Adapter Coupling

### 5.1 Failure 1: `quiet_tape_does_not_mark_execution_feed_stale`

Test intent: with fresh Delta ticker/BBO but no recent trades (quiet tape), the execution feed must remain fresh; CVD should fall back to neutral 50 and report `INVALID_STALE_TAPE`.

Actual sequence:

1. `build_score_inputs` calls `deribit.get_options_chain(currency)` unconditionally at `main_async.py:L342`.
2. The test passes a plain `object()` as the Deribit adapter (`tests/test_freshness_and_backtest_truth.py:L29`), so the call raises `AttributeError` before any freshness assertion.
3. Even if the chain call were removed, `inp.delta_fresh = cvd_result.delta_perp_fresh` (`main_async.py:L352`) would be `False` because the tape is quiet, so the scorer would return `DELTA_STALE` and score 0.
4. The test also expects `cvd_score=50.0` and `component_status["cvd"]="INVALID_STALE_TAPE"`. Current code copies `cvd_score=73.0` and labels the component `"INVALID"`; the fallback semantics do not exist.

### 5.2 Failure 2: `stale_ticker_still_blocks_execution_freshness`

Test intent: with fresh trades but a stale ticker, execution freshness must be false.

Actual sequence:

1. Same unconditional `get_options_chain` AttributeError occurs first.
2. If it were removed, `delta_fresh` would be set from `cvd_result.delta_perp_fresh=True`, so a stale ticker would **not** block at the scorer. The execution gate would catch it later (ticker status), but the score/inputs layer would have already treated the feed as fresh. The test is asserting the correct separation at the input layer.

### 5.3 Root cause

`delta_fresh` is being used for two different questions:

- "Is the Delta execution ticker fresh enough to trade?"
- "Is the Delta trade tape active enough to compute CVD?"

The code answers the second and stores it in the flag for the first. `analytics/cvd_engine.py:L526-L529` defines `delta_perp_fresh = bool(_ticks and trade_channel_healthy)`. A quiet tape is not a stale BBO. Conversely, a stale ticker with recent trades can still produce a "fresh" CVD flag.

This is a **semantic conflation**, not a threshold problem. The fix requires separate inputs (e.g., `delta_ticker_fresh`, `cvd_tape_active`, `cvd_status`) and consumer changes. It must not be patched by lowering TTLs or forcing a fresh flag.

### 5.4 Adapter coupling

`build_score_inputs` already receives `gex_result`, `cvd_result`, `cross_result`, and a Deribit adapter. It nevertheless re-fetches the options chain at `L342`, duplicating the chain already fetched in `_signal_loop` (`L586`) and in `_log_signal` (`L796`). This:

- makes the function untestable with a minimal stub,
- creates a second freshness snapshot that can disagree with the score's GEX-derived freshness (`inp.deribit_options_fresh` is first set from `gex_result.deribit_fresh` at `L333`, then overwritten at `L343-L347`),
- adds an unnecessary live dependency to the scoring layer.

---

## 6. Cross-Cutting Diagnosis

These are not four independent test bugs. They share one design problem: **the same variables carry multiple meanings**.

| Variable | Meanings currently mixed |
|---|---|
| `ScoreInputs.delta_fresh` | execution ticker freshness, CVD tape activity |
| `ScoreInputs.deribit_options_fresh` | GEX chain freshness, direct adapter chain freshness |
| Component score 0–100 | directional evidence (higher = bullish) and quality (higher = better) |
| `confirmation_score` denominator | all valid metrics, decisive metrics, metrics with available data |
| `gex_valid` | rows exist, Greeks exist, dealer positioning observed |
| `flip_valid` | Deribit genuine flip, Delta+Deribit agreement |

Any correction that fixes only the test assertion without separating semantics will move the defect rather than remove it.

---

## 7. What Was Not Done

- No test was modified.
- No threshold was changed.
- No production scoring, risk, execution or data code was edited.
- No attempt was made to force a trade or to make the failures disappear.
- No conclusion is drawn about live PnL or strategy profitability; these are structural correctness findings.

---

## 8. Recommended Follow-Up (Phase 2/3 Backlog References)

| Finding | Backlog ID |
|---|---|
| A — directional scorer asymmetry | P1-CB-04 |
| B — neutral denominator | P1-CB-03 |
| C — absolute-value direction / missing change API | P1-CB-02 |
| D — freshness conflation and adapter coupling | P1-CB-05 |
| Spot/perp symbol identity | P1-CB-06 |
| Delta execution price missing | P1-CB-01 |

See `docs/PHASE1_CORRECTION_BACKLOG.md` for severity, proposed correction and verification requirements.
