# AUDIT EVIDENCE
**Project Root:** `E:\V33_Complete_Download\V 3.3`  
**Session Started:** 2026-10-18T21:05:24+05:30  
**Phase:** Bootstrap (Session 1); Phase 0 (Session 2); **Phase 1 audit complete (Session 3, 2026-10-20)**  
**Last Updated:** 2026-10-20T22:13+05:30

---

## Document Inventory (SHA-256 Verified)

| File | SHA-256 | Size (bytes) | Date Modified |
|------|---------|-------------|--------------|
| `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx` | `1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6` | 20,145 | 2026-10-17 |
| `Crypto_Algo_AI_Addendum.docx` | `775b40abefe6fd367d87d936a63e673aa55d914ff2660ebf3274c6f8d338004f` | 15,798 | 2026-10-10 |
| `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.md` | `a2cb280e0eb3dd9727cf34320af209dcd6aded090547de90ba58ed468e9c9b2b` | 40,167 | 2026-10-17 |
| `knowledge-base/Research 1 A.txt` (**Mathematical Appendix** ✅) | `7a7632e6190be57015f41a1e70f3e8d0062aee145b8a74b695d692ffae3398e4` | 47,254 | 2026-10-03 |
| `knowledge-base/Research 2.txt` (Research Knowledge Base) | `4dd7de12a1318139e121d3e14b4585679b69ed4ff02dbd5a878468a997076ebe` | 117,997 | 2026-10-17 |

**GAP RESOLVED:** The mathematical appendix is `knowledge-base/Research 1 A.txt`. Title: "APPENDIX — MATHEMATICAL, RESEARCH, AND IMPLEMENTATION DEEPENING". This is the 4th required document. P0-01 is now fully satisfied (all 4 documents hashed).

---

## Repository State Evidence

| Check | Evidence | Result |
|-------|---------|--------|
| Git repository | `git -C "e:\V33_Complete_Download\V 3.3" status` → `fatal: not a git repository` | ❌ NO GIT |
| Project root | `E:\V33_Complete_Download\V 3.3` — confirmed by directory listing | ✅ |
| Python version | `python --version` → `Python 3.12.10` | ✅ |
| Main entry point | `main_async.py:L1710-L1719` — `def main()` → `asyncio.run(_async_main())` | ✅ Found |
| Backtesting entry | `backtesting/generate_candidate_dataset.py` — `def main()` | ✅ Found |

---

## Graft Graph Evidence (Session 2026-10-18)

**Command:** `graft map` from `E:\V33_Complete_Download\V 3.3`  
**Result:** 154 files · 2,144 symbols · 5,850 edges · Python

### Key Hotspots (call-in count)
| Symbol | File | Call-ins |
|--------|------|---------|
| `now_ms` | `diagnostics/types.py:L18-L21` | 30 |
| `InstitutionalScorer` | `scoring/institutional_scorer.py:L204-L512` | 24 |
| `FeatureBuilder` | `features/feature_builder.py:L286-L1117` | 22 |
| `ScoreInputs` | `scoring/institutional_scorer.py:L66-L129` | 22 |
| `snapshot_base` | `diagnostics/types.py:L118-L124` | 22 |
| `compute` | `scoring/institutional_scorer.py:L364-L499` | 20 |
| `emergency_kill_active` | `config/execution_mode.py:L66-L78` | 14 |

### Top Directory Hubs
| Directory | Files | Key Hub Symbols |
|-----------|-------|----------------|
| `diagnostics/` | 25 | `now_ms`, `snapshot_base`, `_append` |
| `backup_task1/` | 7 | `_now_ms` (deribit_adapter), `FreshnessMeta` |
| `adapters/` | 6 | `_now_ms`, `_execution_mode`, `_rest` |
| `datasets/` | 24 | `_record`, `check` (microstructure x2) |
| `execution/` | 16 | `evaluate` (dynamic_exit), `_iso`, `_lc` |
| `backtesting/` | 7 | `to_iso`, `HistoricalLoader` |
| `analytics/` | 6 | `_build_metric`, `_direction` (delta_vs_deribit x2) |
| `scoring/` | 1 | `InstitutionalScorer` (central scorer) |
| `features/` | 6 | `FeatureBuilder` (central feature hub) |
| `risk/` | 3 | `_underlying_key`, `compute_live_stop_and_target` |

---

## Tool Integration Evidence

### Graft
- Binary: `C:\Users\Human\AppData\Roaming\npm\graft` ✅ Working
- `graft map` executed successfully ✅
- `graft ask "main entry point trading engine" --source` executed successfully ✅
- Tokens saved this session: ~579,196 (graft estimate)

### Codebase-Memory-MCP
- `list_projects` executed successfully → 23 projects found ✅
- `get_architecture` for Hyperresearch: 6,704 nodes, 18,493 edges ✅
- `get_architecture` for agency-agents: 8,860 nodes, 9,805 edges ✅
- V3.3 modules indexed: 16 sub-projects ✅

### Hyperresearch
- Indexed in codebase-memory-mcp as `E-AI_Tools-Hyperresearch` ✅
- Has executable CLI at `E:/AI_Tools/Hyperresearch/cli.py`
- **Status:** Real delegation possible but NOT yet invoked or tested for this project

### Agency-Agents
- Indexed in codebase-memory-mcp as `E-AI_Tools-agency-agents` ✅
- **CONFIRMED: Role instruction files (.md) only — not an executable multi-agent service**
- Location: `E:\AI_Tools\agency-agents` — contains persona/role `.md` definitions
- No execution runtime — personas installed into coding assistant via their app

---

## Package Gaps Evidence

**Command:** `pip list 2>&1 | findstr -i "duckdb pyarrow lightgbm mlflow..."`  
**Result:** duckdb, pyarrow, lightgbm, mlflow, optuna, hypothesis, ruff, dvc, statsmodels, pandera — all MISSING  
**Impact:** Phase 0 validation scripts (ruff, mypy), Phase 2 data lake (duckdb, pyarrow), Phase 3 (pandera, hypothesis) will require installation.

---

## Findings Requiring Action Before Phase 0

| Finding | Severity | Required Action |
|---------|---------|----------------|
| No git repository | HIGH | `git init` + initial commit |
| Mathematical appendix not found | HIGH | Locate or confirm missing |
| duckdb not installed | HIGH (P1-P6 depend on it) | Install before Phase 2 |
| pyarrow not installed | HIGH (P2 Parquet) | Install before Phase 2 |
| No .gitignore for data/ secrets | MEDIUM | Create before Phase 0 commit |
| Roadmap lists 4 input files; only 3 located | MEDIUM | Resolve in Phase 0 |

---

## Addendum Key Points (Not Duplicating Roadmap)

From `Crypto_Algo_AI_Addendum.docx` (2026-10-10):
- **Already present, do not re-add:** Polars, LightGBM, Optuna, MLflow, Triple-Barrier, chronological walk-forward, ML shadow mode
- **New experiment (after LightGBM baseline):** PyTorch + TFT → Phase 7A
- **Conditional (if news is defined requirement):** FinBERT → Phase 7B
- **Deferred:** SB3/RL → Phase 7C; PyTorch Geometric/GNN → Phase 7D
- No new model may bypass freshness/risk/execution/kill-switch gates

---

# PHASE 1 AUDIT EVIDENCE (Session 3 — 2026-10-20)

**Status:** COMPLETE — audit only; no production code, threshold, risk or execution change.
**Git checkpoint:** HEAD `bb75dc2`; baseline tag `BASELINE-AUDIT-PRE-P0` → `30b7e68`.
**Constraint verification:** `git diff --stat -- '*.py'` → empty. No bot started, no orders submitted.

## P1.1 Baseline test evidence (re-run, unchanged)

- Command: D-venv `pytest -q` from project root.
- Result: **6 failed / 24 passed in 1.57 s** — identical to Phase 0 baseline.
- Evidence: `data/reports/phase1_test_rerun.txt`.
- Failures: 2× `get_options_chain` AttributeError (freshness tests), 2× scorer
  asymmetry (38.9 vs 94.1), 1× neutral confirmation denominator (9.09 vs 100),
  1× missing `_change_direction`.
- These are acceptance tests for later phases; none were modified or skipped.

## P1.2 Static code evidence (primary deliverables)

| Area | Deliverable | Key evidence |
|---|---|---|
| Entry/config/adapters/scorer/execution | `docs/PHASE1_ARCHITECTURE_MAP.md` | `main_async.py:L563-L780`, `L782-L880`, `L995-L1150`; `adapters/delta_ws_marketdata.py:L261-L531`; `scoring/institutional_scorer.py:L292-L499` |
| Channel inventory | `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md` | 20 Delta + 18 Deribit + 28 derived rows, each with consumer/file:line |
| Gates / NO_TRADE | `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md` | 14-stage top-level precedence; futures/options/execution vocabularies |
| Baseline failures | `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md` | Clusters A–D with exact arithmetic and code refs |
| Decision/log evidence | `docs/PHASE1_DECISION_LOG_EVIDENCE.md` | Journal schemas, runtime counts, evidence limits |
| Phase 2 data needs | `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` | 12 gap rows, acceptance criteria, storage rules |
| Correction backlog | `docs/PHASE1_CORRECTION_BACKLOG.md` | 22 items, P0/P1/P2, sequencing |
| Acceptance checklist | `docs/PHASE1_ACCEPTANCE_CHECKLIST.md` | All task-level items and limitations |

## P1.3 Runtime journal evidence (read-only probes)

Artifacts:
`datasets/PHASE10_GEX_PAPER_SIGNALS.csv`,
`datasets/V33_EXECUTION_REFERENCE_PRICES.csv`,
`datasets/PHASE10_GEX_PAPER_TRADES.csv`,
`datasets/PHASE11_OPTIONS_PAPER_TRADES.csv`,
`datasets/PHASE10_GEX_PAPER_METRICS.csv`,
`datasets/trade_lifecycle.sqlite3`,
`logs/engine.log*`.

Probe outputs copied to `data/reports/phase1_log_probe*.json`.

| Finding | Exact evidence |
|---|---|
| Signal rows / range | 712,378 rows, 2026-09-13T07:12Z → 2026-09-27T15:15Z |
| Terminal actions | `NO_TRADE` 712,377; 1 corrupt row; **0 trades/candidates** |
| Trade/metrics/options journals | 0 data rows each (header only) |
| Lifecycle DB | 0 events; schema created 2026-09-13T12:51Z; enabled only with `V33_LIFECYCLE=1` |
| Score ceiling | max 74.5428; p50 39.73; p99 55.25; rows ≥75 = 0; rows ≥80 = 0 |
| Bias mix | NEUTRAL 615,814; BULLISH 78,427; BEARISH 18,137 |
| Terminal reason mix | `DECISION_NO_TRADE_SCORE` 426,680; `DELTA_STALE` 218,379; `KILL_SWITCH_ACTIVE` 65,915; `DERIBIT_OPTIONS_STALE` 1,098; `DATA_QUALITY` 305 |
| Component availability | options_flow, structure, order_flow, footprint: `DEWEIGHTED_0` on 712,377/712,378 rows (28 configured weight points); source_liquidation also `DEWEIGHTED_0` |
| CVD status | REAL 335,028; INVALID 218,747; INVALID_STALE_TAPE 92,687 |
| GEX flags | `gex_valid` true 707,293; `flip_valid` true only 10,400 (1.46%) |
| Confirmation | mean 8.219; max 100 |
| Reference prices | 626,201 rows; bid+ask present 626,075; `delta_mark`/`delta_last` non-zero in only **2** rows |
| Journal integrity | 1 corrupt/column-shifted row (2026-09-13T15:26:18Z, BTC) |

## P1.4 Runtime log evidence

| Pattern | Count | Interpretation |
|---|---:|---|
| `PAPER LOOPS : ARMED` / `STARTING` | 1,132 | Restart churn 2026-09-22…27 |
| `KILL SWITCH ACTIVATED` | 130 | All `reason=DELTA_STALE` |
| `KILL SWITCH RE-ARMED` | 52 | Flapping kill switch |
| `CONFIRMATION_LOW` cross-gate lines | 68,583 | Emitted by analytics `apply_gates`, not the pipeline gate |
| `GEX flip disagreement` | 143,200 | Delta vs Deribit 14–21% vs 0.4% tolerance |
| `0 independent families active` | 26,942 | Scorer penalizes with no active family |
| `1 independent families active` | 18,439 | Single-family penalty |
| Execution-stage messages | **0** | No candidate ever reached execution/sizing/orders |

Log time range: `2026-09-22 08:51:40` → `2026-09-27 20:44:10` IST.

## P1.5 Root causes established

1. **Scorer asymmetry (Cluster A):** direction-neutral components and family
   deweighting make mirrored bearish evidence score 38.9 vs 94.1 bullish.
2. **Neutral denominator (Cluster B):** `_aggregate_scores` includes neutral metric
   weight; 1 agreement / (1 + 10) = 9.09 instead of 100.
3. **Absolute direction (Cluster C):** `_direction(level)` marks positive prices/OI
   BULLISH; `_change_direction` does not exist; spot metric uses perp symbols; Delta
   basis is zero.
4. **Freshness conflation (Cluster D):** `delta_fresh` is tape activity; the chain is
   fetched unconditionally during score build; tests pass a stub without the method.
5. **Execution-price break (new, P0):** official Delta WS has no ticker channel;
   mark/last/index are forced zero; futures entry price uses `mark_price or last`.
   Runtime: 2/626,201 non-zero mark/last rows.
6. **Configured vs live weights (new, P1):** 28 of 100 weight points are deweighted
   at runtime; the live score is not the configured strategy.
7. **Options gate bypass (new, P1):** options PAPER entries bypass execution
   intelligence/event-risk/final-freshness/EV; LIVE options remain fail-closed.
8. **Event-risk coverage (new, P1):** only the Deribit funding window is enforced;
   FOMC/CPI/major-expiry are unsupported or UNKNOWN.
9. **Evidence gaps (new, P1):** journals lack gate-stage IDs, event-risk state,
   weight masks, data ages, order/fill lifecycle; 1 corrupt row; metrics never
   emitted; lifecycle DB empty.
10. **Operational churn (new, P1):** 1,132 process starts and 130 Delta-stale kill
    activations in ~5 days; journal gap 2026-09-23…26.

## P1.6 Runtime-proof limits (explicit)

- Direction-specific BUY_CALL/BUY_PUT is proven **statically only**; no signal ever
  became a candidate, so no runtime options selection exists.
- Event-risk state is not recorded in any journal; only the futures execution gate
  reads it.
- Text logs cover 2026-09-22 onward; journal covers 2026-09-13 onward.
- No VPS/production logs were supplied. No claim outside local artifacts.
- Baseline suite remains red by design (6 failures) and was not altered.

## P1.7 Phase gate

**Phase 1 is complete. Phase 2 is NOT started.** All proposed fixes, data acquisition
and threshold/scoring work are deferred to later phases per
`docs/PHASE1_CORRECTION_BACKLOG.md`. No gate was lowered to force trades.
