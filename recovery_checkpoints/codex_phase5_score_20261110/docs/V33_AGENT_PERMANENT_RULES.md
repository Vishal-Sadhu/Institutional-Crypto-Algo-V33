# V3.3 — Permanent Agent Rules: Tools, Data, Safety & Evidence

**Applies to:** `E:\V33_Complete_Download\V 3.3`  
**Version:** 2026-11-10  
**Purpose:** Standing policy for Qoder / other coding agents. This file defines *how* to work; current status is in `docs/MASTER_PROGRESS_SUMMARY.md` and `NEXT_SESSION.md`.

> **Loading rule:** Read this file at the start of each task, together with relevant portions of `AGENTS.md`, `PERCH.md`, approved DEC-017 amendments, the roadmap and the two progress files. Do not assume a standalone Markdown file is automatically read by an agent. Add an explicit pointer from `AGENTS.md` once the current agent task has stopped and the files can be edited safely.

## 1. Authority and project boundaries

1. Preserve the existing institutional BTC algorithm and correct it incrementally. No wholesale rebuild, duplicate scorer, competing strategy or uncontrolled refactor.
2. Original roadmap: `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx`. It remains authoritative **except** where a newer, approved decision (especially DEC-017) supersedes it. Record conflicts rather than silently choosing.
3. Current venue roles:
   - **Deribit:** `OPTIONS_REFERENCE`; live reference allowed. Options/Greeks/GEX/IV evidence, not an order venue.
   - **Binance Futures:** primary `GLOBAL_PERP_REFERENCE`; live reference allowed, `reference_only=True`, `execution_allowed=False`.
   - **Bybit Futures:** fallback `GLOBAL_PERP_REFERENCE`; same restrictions; never silently merge venues.
   - **Delta Exchange India:** `EXECUTION_TRIGGER`; **only** permitted execution venue in architecture, but **real order execution is disabled during development and PAPER validation**.
4. The roadmap's older statement that Binance/Bybit are *always proxy-only* has been superseded. Real observations from those venues are real **reference data**. Substituting a different venue's history for missing Delta records is a **historical proxy** and must be explicitly tagged and excluded from live Delta execution authority.
5. Respect existing Gate 1–4, hard risk limits, freshness limits, kill switches, position limits, DEC-017 conditions and `NO_TRADE`. Never lower thresholds merely to force trades.
6. Project source/final artifacts stay on **E:**; approved virtual environments, caches and temporary assets stay on **D:**. Use existing Python: `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe`. Do not guess alternate environment paths.
7. Each AI coding agent must use a model actually available in its own environment.

- Deep AI Code: Argon when available.
- OpenAI Codex: Available Codex-supported model.
- Gemini CLI: Available Gemini model.
- OpenCode: Available configured model.

Never require a model that the current agent does not support.

If the selected model's quota is exhausted, stop and save progress. Never switch models silently without user approval.

## 2. Data provenance and synthetic-data boundaries

| Purpose | Permitted input | Required status/evidence |
|---|---|---|
| Unit/property tests | Explicitly labelled mock/synthetic fixtures | `UNIT_TEST_ONLY`; no profitability claims |
| Integration tests | Real captured data preferred; isolated fixtures permitted to test failure/edge cases | Identify whether FIXTURE or REAL and what was actually exercised |
| Institutional replay / walk-forward / performance | Genuine market events with verified provenance, availability timestamps and valid PIT overlap | `REAL_DATA_VALIDATED` only if coverage, source, contract and execution assumptions are proven |
| ML training and out-of-sample performance | Genuine, point-in-time valid exchange data and labels | No synthetic replacements for absent channels; report train/validation/test periods |
| Missing or non-overlapping required channels | No fabricated data, no success-by-default | `INSUFFICIENT_DATA` / `BLOCKED_BY_DATA` / `NO_TRADE` as appropriate |

- Preserve raw immutable records, checksums, source venue, instrument, contract multiplier, unit, event time, receive/availability time, decision time, sequence state and age.
- ASOF join only records available **at or before** decision time and within declared freshness; enforce no future leakage, venue identity and correct unit conversion.
- No `None -> 0`, zero staleness, clean-data status or default-neutral score may turn unknown mandatory evidence into a successful confirmation.
- GEX dealer sign is estimated from assumptions; unsigned OI-gamma and assumed-sign exposure must be labelled separately. Iceberg/spoofing/stop-hunt are *inference features*, not proof of trader intent.
- PAPER/live read-only market collection is permitted, but no real create/modify/cancel orders, fund transfers or authenticated trading actions in tests. Mock execution endpoints. Do not equate an empty account with a permission barrier.

## 3. Tool selection: use what is **relevant**, with evidence

At each task: identify the exact phase, consult `docs/TOOL_REGISTRY.md` and `docs/TOOL_CAPABILITIES.md`, verify availability, select relevant installed tools, execute actual work, then report *used / skipped / unavailable* and reasons. Tool names in a report are not proof of tool execution. Do not reinstall or invoke everything ritualistically.

### Existing project-navigation / review tools

- **Graft CLI + Graph** (`graft/`): use `graft check`, `graft ask`, `graft callers` for exact call-site/consumer traces; `graft build` only if graph stale/new files require it.
- **Codebase-Memory-MCP** (`codebase-memory`): indexed symbols/outlines if exposed; verify findings against actual source.
- **Context7**: relevant library signature/version documentation; avoid redundant external lookups.
- **Hyperresearch** (`gptr-mcp`): follow existing offline policy during local execution.
- **ECC / Everything Claude Code**: `D:\Crypto_Algo_Resources\tools\ecc\repo\skills\python-patterns\SKILL.md`; applicable Python and testing patterns.
- **Caveman + cavecrew-reviewer**: focused independent examination of changed code, edge cases and missing guards.
- **CodeRabbit CLI**: `D:\Crypto_Algo_Resources\tools\coderabbit\bin\coderabbit.cmd` only if confirmed **fully local/no source upload**; otherwise skip and disclose.
- **Karpathy Guidelines / Architecture Visualization**: modular, minimal diffs, call graphs and zero unsupported claims per project docs.
- **Git/checksums**: inspect tracked AND untracked changes, preserve backups/checkpoints before edits. NEVER run destructive `git clean`, `reset --hard` or `checkout` across untracked work.

### Phase-appropriate data and quant tools

| Phase / work | Tools to consider (if already available and relevant) | Proof required |
|---|---|---|
| 0 Governance | Git, SHA-256, document parsing, manifest validation | Original version/manifest and accepted rules |
| 1 Architecture | Graft, AST/ripgrep, codebase-memory, pytest, DuckDB | Real producer-to-consumer/gate call sites |
| 2 Data and PIT | Exchange-native APIs/Tardis if available, Polars, PyArrow/Parquet, DuckDB, Pandera, DVC, WebSocket capture, checksums | Source/coverage/time/units/sequence/joins; real vs proxy distinctions |
| 3 Quant features | NumPy/SciPy, Polars, Pandera, Hypothesis, Statsmodels, independent calculation | Formula, units, age, feature contract, no leakage, scorer consumption |
| 4 Replay/execution | Existing replay, HftBacktest, NautilusTrader, pytest/Hypothesis, ledger | Determinism, realistic queue/spread/fills/fees/funding and source-role safety |
| 5 PAPER parity | Hashing, DuckDB, structured logs, clock diagnostics, pytest | First divergence; independently verified inputs rather than same constants on both sides |
| 6 Walk-forward | Purged CV, chronological folds, embargo, block bootstrap, PBO, DSR, SciPy/statsmodels, MLflow/DVC | Untouched OOS, net costs, overlap and invalid/blocked gates |
| 7 ML shadow | LightGBM, Optuna (bounded), MLflow/DVC, calibration/Brier/log loss, SHAP, MAPIE, optional approved later models | PIT labels, genuine training data, calibration, feature ablation, shadow-only verdict |
| 8–9 VPS/release | Locked env, Git manifest, monitoring, encrypted backups/restore, pytest/Ruff/mypy, independent review | Controlled PAPER first, restore and rollback proof; explicit human approval for LIVE |

### Added tools / causality rules

- **hmmlearn:** latent regime research only until causal filtered probabilities are validated; full-series smoothed states must not leak future outcomes into decisions.
- **ruptures (PELT):** offline changepoints/reporting; whole-series hindsight breaks are not live decision features.
- **river (ADWIN):** online causal drift detection using ordered past observations; record reset policy.
- **SHAP:** inspect feature contributions and instability in Phase 7; explanation is not market causality.
- **MAPIE:** uncertainty/prediction sets in Phase 7 after version/API and chronology assumptions checked; calibration guarantees may degrade under drift.

## 4. Phase 7 institutional microstructure feature backlog

After the real three-pillar data path, replay and labels are validated, develop and test these **as point-in-time ML features**, not stand-alone indicator rules:

1. `Absorption_Score`: matched aggressive flow, restricted price impact, opposing-side refill.
2. `Iceberg_Refill_Likelihood`: executed-at-level vs displayed and replenished depth; L2 is only a likelihood proxy.
3. `Fake_Wall_Risk`: displayed wall size, cancellation before contact, execution ratio; do not claim confirmed spoofing.
4. `Gamma_Pin_Pressure`: Deribit options chain, expiry, Greeks and explicit dealer-sign scenarios; no observed dealer-position claims.
5. `Liquidation_Sweep_Intensity`: genuine venue liquidation feed coverage, aggressor flow and liquidity consumption; handle partial public feeds.
6. `Liquidity_Void_Score`: forward depth/gaps relative to historical baseline, causal normalization.
7. `Sweep_Reclaim_Score`: objectively identified prior liquidity level, sweep and subsequently observed reclaim; reclaim cannot appear before it occurs.

Also evaluate OFI/CVD, book resilience, spot-perp basis, OI/funding and cross-venue lead/lag features. **First inventory existing validated implementations and their real consumers; do not duplicate**. Model candidate features must be tested by coverage, ablation, temporal OOS, costs and regime stability. Never claim these patterns ensure profit.

## 5. Task acceptance and reporting

For every task:

1. **Resume** only relevant `NEXT_SESSION.md`, `docs/MASTER_PROGRESS_SUMMARY.md`, project rules, roadmap/DEC-017, and task evidence. Do not rerun previous audits by default.
2. **Bounded scope**: one defect or approved phase objective at a time. Preserve known-good modules and stop when done/blocked.
3. **Tests**: test behavior, not only imports or green mocks. Run targeted tests then broad regression when allowed; report actual commands, counts and warnings. If tool-run denied, `NOT_RUN`, give exact local PowerShell commands; do not bypass guard.
4. **Evidence**: include a Tool Usage Matrix and Data Provenance Matrix for relevant validation/research. Differentiate code written, syntax checked, unit-tested, integration-tested, real-data validated and production-approved.
5. **Progress documents (mandatory)**:
   - `docs/MASTER_PROGRESS_SUMMARY.md`: cumulative status Phase 0–9, stable defect IDs, tests with date and executor, data coverage/blockers, tools used, changed/untracked files, next dependency.
   - `NEXT_SESSION.md`: last task, exact changed files, executed tests/NOT_RUN, verified/blocked, Git state, next exact task/files to read, do-not-repeat.
   - For substantive work, a short `docs/<TASK>_REPORT.md` with file/line evidence, defects and acceptance verdict.
6. **STOP** after current authorized task. Never begin later phases, ML training, VPS activation or live orders automatically.

### Required closing response

`PROGRESS REPORT: TASK | COMPLETED | FILES CHANGED | TOOLS USED/SKIPPED | TEST COMMANDS + PASS/FAIL/NOT_RUN | REAL DATA/PROVENANCE | BLOCKERS | GIT/UNTRACKED/CHECKPOINT | MASTER_PROGRESS_SUMMARY & NEXT_SESSION UPDATED | NEXT EXACT STEP`

## 6. Current handoff snapshot (non-authoritative; update progress files)

As reported 2026-11-10: D-14 missing global-reference substitution was code-corrected; later 2 failing positive reference tests traced to a *test helper unioning cold-start/warm-up reasons across all timestamps*. Agent changed test helpers and added 3 cold-start tests, **but these revised tests have not yet executed**. Prior run: 33 passed / 2 failed for venue + execution-safety test files. Earlier full regression: 474 passed / 8 warnings (before newest tests). Live integration still blocked by lack of a Binance/Bybit trade tape and limited overlap. `walkforward/pit_adapter.py` is not wired to Phase 6, and Phase 4 computes but discards real GEX/Vanna/Charm before scorer. Do not silently mark these verified. Read current `NEXT_SESSION.md` for any newer evidence.
