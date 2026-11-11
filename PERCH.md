# PERCH — Mandatory Execution Protocol

> **This file is authoritative for every session and every model.** The four gates
> below are non-negotiable. If a gate conflicts with a session instruction, the
> gate wins unless the user explicitly amends this file.

**Project root:** `E:\V33_Complete_Download\V 3.3`
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (ONLY this Python)
**Storage rule:** read/write ONLY `E:\V33_Complete_Download\V 3.3` and
`D:\Crypto_Algo_Resources`. Never probe `C:\Users\Human`, never write to `C:`.
All data, venvs, caches, MLflow/DVC stores and temp files live on `D:`.

---

## GATE 0 — Permanent project rules (read before anything else)

`docs/V33_AGENT_PERMANENT_RULES.md` is binding policy for this repository and is referenced from
`AGENTS.md`. Read it together with this file at the start of every task. It governs data
provenance and synthetic-data boundaries, tool selection and evidence requirements, phase gates,
and the protected working components.

Each task must therefore:

1. read the permanent rules and the relevant roadmap phase before acting;
2. discover existing tools before proposing or installing anything new;
3. use the relevant installed tools that are **actually callable in the current environment**;
4. verify real integration — an import is not an integration and a green mock is not proof;
5. preserve working production code and all existing evidence;
6. keep synthetic/mock tests explicitly labelled and separate from real-market validation;
7. record actual tool usage and data provenance;
8. update `docs/MASTER_PROGRESS_SUMMARY.md` and `NEXT_SESSION.md` before stopping.

---

## GATE 1 — Exact Code Anchors, Do Not Guess

Before writing or editing code, read the authoritative checkpoint and roadmap, then
reuse the existing verified functions by their real anchors — never re-implement or
guess at an API:

- `docs/NEXT_SESSION.md` (§ Phase 6 handoff) and `docs/roadmap_raw.txt` (Phase 6).
- The seven Phase 6 modules in `walkforward/` are already written and compile clean;
  reuse them exactly:
  * `data.py`: `load_all_series` (L338), `longest_continuous_days` (L313)
  * `windows.py`: `WindowSpec` (L42), `coverage_report` (L294),
    `build_diagnostic_windows` (L360), `continuous_window`
  * `engine.py`: `decide` (3-pillar kernel), `evaluate`, `walk_forward`,
    `purged_folds`, `trial_return_matrix`
  * `overfitting.py`: PBO/CSCV, Deflated Sharpe Ratio, stationary/block
    `bootstrap_report`
  * `regimes.py`: all 8 regimes including `order_book_microstructure_regime` and
    `river` ADWIN drift
  * `purged_cv.py`: `make_samples`, `purged_walk_forward`, `purged_kfold`
- Use the Graft graph (`graft ask` / `graft skeleton` / `graft callers`) to locate
  spans instead of opening whole files.

## GATE 2 — Zero Synthetic Data Invariant

NEVER generate fake or synthetic candle/trade/order-book series for `runner.py`,
`tools/phase6_run.py`, or any Phase 6 deliverable. Load ONLY real stored
Parquet/CSV data via `load_all_series()` from `D:\Crypto_Algo_Resources` and
`E:\V33_Complete_Download\V 3.3\backtesting\data` / `datasets`.
`walkforward.runner.assert_real_provenance()` enforces this: any series whose
`provenance` is not REAL/PROXY, whose `source_path` is missing, or that resolves
outside the authorised roots raises and aborts the run.
Performance comes from a **declared decision stride** over real 1m bars (feature
lookbacks and Triple-Barrier exits still use every 1m bar), never from synthetic
data. A shortfall (e.g. 90-day accumulation) is **reported honestly**, never
fabricated from stitched or invented bars.

## GATE 3 — 3-Pillar Roadmap Policy (DEC-017) & Storage Rule

| Pillar | Venue | Flags |
|---|---|---|
| Options reference | **Deribit** (`OPTIONS_REFERENCE`): chain, IV, Greeks, GEX/Vanna/Charm, gamma flip, max pain, options flow | `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False` |
| Global perp reference | **Binance Futures** (`GLOBAL_PERP_REFERENCE`), explicit **Bybit** fallback: OI, 8h funding settlement, CVD, footprint, 4-quadrant `ΔPrice × ΔOI × CVD × Funding`, market structure, lead-lag | `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False` |
| Execution trigger | **Delta Exchange India** (`EXECUTION_TRIGGER`): L2 `ob_updates`, spread, depth, local price trigger | `execution_allowed=True` |

A reference signal alone may never place an order. Orders require Deribit reference
AND Binance reference AND fresh Delta local L2/spread/trigger AND all risk/execution
gates. Missing/stale reference data may fall back to Bybit only with explicit
provenance tagging; missing/stale Delta confirmation fails closed.

**Tooling:** data via Polars / DuckDB; statistics via SciPy / statsmodels;
versioning/tracking via DVC / MLflow (`file:///D:/Crypto_Algo_Resources/mlflow`);
multiple-testing via PBO / DSR / block bootstrap. No `bars[i+1:]`-style list copies
in hot paths — use index scans or Polars/DuckDB.

## GATE 4 — Verification Before Stopping

Do not declare work complete until the artefact-level proof exists:

1. the runner executes to completion on **real** data;
2. **all** expected deliverables exist on disk and are non-empty;
3. `python -m pytest tests/ -q` reports **0 failed**;
4. any checklist claimed as PASS has per-item evidence written into the report.

Report PASS / FAIL / BLOCKED / NOT RUN accurately. Never fabricate data,
timestamps, fills, tests, metrics or completed validation.
