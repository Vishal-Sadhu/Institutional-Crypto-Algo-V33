# Sweep evidence proxy (Wave 1B)

- **Topic:** Conservative sweep *evidence* (not sweep truth)
- **Status:** RESEARCHED — V3.2 implements PROXY only
- **V3.2 status:** `PHASE1B_WAVE1B_IMPLEMENTED_PROXY_ONLY`

## What is implemented

Ingest-ordered, shadow-only features on Delta:

| key | unit | meaning |
| --- | --- | --- |
| `delta_sweep_aggressive_count_1s` | signed print count | `n_buy - n_sell` from stored `side` |
| `delta_sweep_l1_touch_progress_1s` | signed touch count | `(+n_bid_up + n_ask_down) - (n_bid_down + n_ask_up)` |
| `delta_sweep_evidence_proxy_1s` | coincidence sign | `±1` iff all three component signs equal and nonzero; `0` if all present but not coincident |

Mid component is `last_mid - first_mid` inside the same 1s bucket from displayed L1 (not ticker, not venue time).

## Provenance / clock

- provenance: **PROXY**
- clock: **INGEST_ORDERED_PROXY**
- exact L3 sweep / cancel / iceberg / spoof: **BLOCKED** (no order-id add/cancel/trade flags)

## Missing vs zero

- No tape channel yet → aggressive count not claimed (MISSING); coincidence MISSING.
- Fresh tape, no prints this bucket → aggressive count **REAL 0** (same freshness idea as CVD).
- L1 transitions with no price walk → touch **REAL 0**.
- No L1 transition this bucket → touch MISSING (not a fake zero).
- Unknown `side` only → `UNCLASSIFIED_SIDE` (MISSING), not zero.

## Print-count rationale

Signed **print count** is intentional: tape `amount` vs L1 size vs `notional` is **RESIDUAL_BLOCKED_BY_UNIT_CONTRACT**. Count does not invent a conversion. Repeated distinct prints (no shared `alias_group`) remain separate observations. Missing tape is not zero activity.

## Continuity

Event-transition state (prev L1, in-bucket sweep/OFI acc, accel baseline): Valid A → gap/invalid B → valid C does **not** walk C against A.

Robust-z *distribution* history is **not** wiped on a single invalid L1. It **is** reset on gap/reconnect because the window is unweighted count-based and must not silently span a time hole.

## TTL

Delta feature TTL is 500 ms (frozen). A 1s bucket whose last quote is older than 500 ms at the right edge is STALE. Classification: **CORRECT_CONSERVATIVE_BEHAVIOR**. Do not invent a new TTL; empirical re-calibration is FUTURE_PHASE.

## PAPER

`RawCapture` / `FeatureCapture` are wired in `main_async.py`, default OFF (`V32_RAW_STORE`, `V32_FEATURE_STORE`). Shadow only. LIVE stays disabled.


- Liquidity residual (book size vs tape amount vs notional): **RESIDUAL_BLOCKED_BY_UNIT_CONTRACT**
- Arbitrary print-count thresholds
- Composite “anomaly” score

Alias groups: one classified print per alias group (matches lossless alias collapse).
