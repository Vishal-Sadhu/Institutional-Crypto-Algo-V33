# Phase 11 V3.2 Integration Notes

Adapter-neutral **narrow** statistical-validation reference.
Not wired into scoring, execution, or LIVE.
Does not import V3.2 stores/adapters.

Source dump: `research/_phase11_gpt56.txt`.

## Conflicts vs current V3.2 EventRiskGate

| Reference | `execution/event_risk.py` |
|---|---|
| `LOW` / `HIGH` | `CLEAR` / `BLOCK` |
| `BLOCKED` (unknown `next_funding` units) | no unit enum; live uses adapter float vs `now_ms` |
| Original dump applied `|rate| >= 0.001` | **not** in `evaluate()` — **removed** here |
| Funding as-of T | live `get_funding()` + default `_now_ms()` |

Map at the adapter: `HIGH` → `BLOCK`, `LOW` → `CLEAR`. Keep `UNKNOWN`. Treat unresolved units as fail-closed (`BLOCKED` / `UNKNOWN`).

## Out of scope (do not pretend EXACT)

Full Batch-1 scorer, DealerGEXEngine, CVDEngine, DeltaVsDeribitEngine, LiquiditySnapshot score, HAC/Newey–West, block bootstrap, FOMC/CPI/major-expiry, fills/fees/P&L.

## Join

1s: `bucket_ts_ms = T - 1000`. Reject `bucket_ts_ms == T`.
Other grids: `bucket_ts_ms + grid_ms <= T`, latest closed only. No kNN, no forward-fill.

This package does **not** infer live emit time. Phase 6 flush uses `LATE_TOLERANCE_MS`; that is not a stored field.

## Labels

Path complete: `T + H + 2000`.
All-horizon persist: `T + 62000`.
Do not invent `availability_ts_ms`.
`return_bps` is raw forward return.

## IC / overlap / curve

`corr(signed_feature, raw_return_bps)`.
Confirmatory stride = horizon.
`signal_edge_curve` is not tradable P&L.

## Purge / embargo / history

Purge: 62_000 ms.
Embargo independent; 300_000 ms sensitivity only.
14-day span gates **confirmatory** stats only; unit/short fixtures still run (`INSUFFICIENT_HISTORY`).

## EventRisk replay

`now_ms = T`. Phase 5 funding rows with `event_ts_ms <= T` only.
No live adapter, no wall clock.
Unknown `next_funding` units → `BLOCKED` until an adapter **proves** ms vs s.
Missing as-of funding → `UNKNOWN`.
No calendar fabrication.

## Required repo adapters (not implemented here)

- Phase5FundingReader
- Phase6FeatureReader
- Phase7LabelReader

Status remains **NARROW_PHASE11_FRAMEWORK_READY** until those adapters exist and `next_funding` units are verified.
