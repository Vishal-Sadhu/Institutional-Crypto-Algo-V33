# TOOL REGISTRY — Phase-wise, Evidence-Backed

**Created:** 2026-10-31 (P2-11)  
**Updated:** 2026-11-07 (Phase 5 — blake3/sha256 hashing comparators, DuckDB 4 joins, Prometheus 7 families + Grafana, NTP MEASURED, WS reconnect/sequence-gap/L2-warmup detector + synthetic probe, river ADWIN executed with evidence; see §1 Phase 5); **2026-11-08 Phase 6 pre-flight** — 8 developer tools re-verified (see `docs/TOOL_CAPABILITIES.md` 2026-11-08 section), D-venv 35-package re-check confirmed, Phase 6 §1 row updated (PBO/DSR/bootstrap now implemented in `walkforward/`), and the DEC-017 venue amendment noted in the blocked-dependencies paragraph  
**Project:** `E:\V33_Complete_Download\V 3.3`  
**Roadmap:** `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx` (SHA-256 `1e891d…4dee6`), local text `docs/roadmap_raw.txt`  
**Scope:** Phase 0-2 audited against the roadmap; Phases 3-9 indexed for future work. P2-11 performed no installations; Phase 1B (2026-11-03) made the bounded installs recorded in §2A only. No paid calls, accounts, downloads or bulk data acquisition.  
**Supersedes nothing:** `docs/TOOL_CAPABILITIES.md` still holds the agent/MCP integration detail; `docs/PHASE2_RECONCILIATION_20261031.md` §4 remains the reconciliation snapshot. This file is the reusable per-phase index.

---

## Status axes (do not collapse these)

| Axis | Meaning | Proof required |
|---|---|---|
| **INDEXED** | Present in this registry with a roadmap citation and phase tag | row exists |
| **INSTALLED** | Resolvable in the named runtime (`D-venv`, `system`, `OS`, `service`) | version probe or package metadata |
| **FUNCTIONAL** | A bounded operation actually ran | command + result |
| **USED** | Consumed for the phase's stated purpose | file/report reference |

An entry can be INSTALLED but not FUNCTIONAL (broken), or FUNCTIONAL but not USED (adopted later). "Roadmap tool" ≠ "missing package" when the roadmap offers alternatives (e.g. BLAKE3 **or** SHA-256) or conditional phrasing ("if already present").

**Runtime labels**

| Label | Path / version |
|---|---|
| `D-venv` | `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` — 3.12.10, pytest 9.1.1, duckdb 1.5.6, pyarrow 25.0.1 (zstd codec built-in, verified), pandera 0.34.1, PyYAML 6.0.3, aiohttp 3.14.5, ccxt 4.5.88, ruff 0.17.1, mypy 2.4.0; Phase 1B additions in §2A (polars, scipy, statsmodels, hypothesis, websockets, blake3, dvc, shap, mapie, hmmlearn, ruptures, scikit-learn, river, lightgbm, optuna, mlflow, pytz) |
| `system` | `C:\Users\Human\AppData\Local\Programs\Python\Python312\python.exe` — 3.12.10, python-docx 1.2.0, polars 1.44.2, numpy 2.5.3, pandas 3.0.5, scipy 1.18.1, numba 0.68.0, websockets present |
| `OS` | Git 2.55.0.windows.5, ripgrep 15.0.0, curl 8.21.0, Docker 29.8.1, `w32tm` present, Node 20.19.0, npm 10.8.2 |
| `service` | remote venue API or licensed dataset |

Requirement classes preserve roadmap wording: **MANDATORY**, **OPTIONAL**, **ALTERNATIVE** (offered as "A or B"), **CONDITIONAL** ("where available", "if already present"), **PROXY-ONLY**, **DEFERRED**.

---

## 1. Phase-wise registry — original roadmap tools

### Phase 0 — File Ingestion, Deduplication and Research Baseline
Sources: `docs/roadmap_raw.txt` Phase 0 "Tools" (6 bullets, 11 entries).

| # | Tool | Class | Status (2026-10-31) | Note |
|---|---|---|---|---|
| 0-1 | Git | MANDATORY | INSTALLED `OS` 2.55.0.windows.5 · USED | commits `30b7e68`, `bb75dc2`; tag `BASELINE-AUDIT-PRE-P0` |
| 0-2 | SHA-256 | MANDATORY | INSTALLED stdlib `hashlib` · USED | DOC-001…004 hashes in `data/reports/run_manifest.json`; lake hashing |
| 0-3 | Python `zipfile` | ALTERNATIVE | INSTALLED stdlib · USED | roadmap DOCX extraction (`docs/AUDIT_EVIDENCE.md`) |
| 0-4 | python-docx | ALTERNATIVE | INSTALLED `system` 1.2.0 · NOT USED | `zipfile` path chosen; absent from `D-venv` |
| 0-5 | Docling | ALTERNATIVE | NOT INSTALLED · NOT USED | not needed; `zipfile` satisfied the bullet |
| 0-6 | SQLite | OPTIONAL | INSTALLED stdlib · NOT USED for document registry | JSON manifests used instead; legacy `storage/raw_event_store.py` imports it |
| 0-7 | DuckDB | OPTIONAL (Phase 0) | INSTALLED `D-venv` 1.5.6 · USED later in Phase 1-2 | not used as the Phase 0 document registry |
| 0-8 | YAML/JSON manifests | MANDATORY | INSTALLED `D-venv` PyYAML 6.0.3 · USED | `config/phase2.yaml`, `run_manifest.json`, dataset manifests |
| 0-9 | Ruff | MANDATORY | INSTALLED `D-venv` 0.17.1 · USED | lint evidence; 8 pre-existing findings remain |
| 0-10 | mypy | MANDATORY | INSTALLED `D-venv` 2.4.0 · USED | type evidence; 27 pre-existing errors unchanged |
| 0-11 | pytest | MANDATORY | INSTALLED `D-venv` 9.1.1 / `system` 8.3.4 · USED | latest: 6 failed / 71 passed |

### Phase 1 — Complete Channel Audit and Existing-Algo Diagnosis
Sources: Phase 1 "Tools" (8 bullets, 9 entries).

| # | Tool | Class | Status | Note |
|---|---|---|---|---|
| 1-1 | Python AST / import analysis | MANDATORY | INSTALLED stdlib · USED | import graph for 10 live-path modules (`docs/PHASE1_EVIDENCE_VERIFICATION.md:340`) |
| 1-2 | Grep / ripgrep | MANDATORY | INSTALLED `OS` 15.0.0 · USED | audits and inventories |
| 1-3 | pydeps or module graph tooling | ALTERNATIVE | pydeps NOT INSTALLED · **satisfied by Graft 0.21.1 + codebase-memory** | no missing dependency |
| 1-4 | pytest | MANDATORY | INSTALLED · USED | baseline `data/reports/phase1_test_rerun.txt` (6 failed / 24 passed) |
| 1-5 | Git | MANDATORY | INSTALLED · USED | commit freeze + audit tag |
| 1-6 | DuckDB | MANDATORY | INSTALLED `D-venv` 1.5.6 · USED with fallback | DuckDB failed on one corrupt journal row; tolerant Python `csv` used and documented |
| 1-7 | Polars | MANDATORY | INSTALLED `system` only 1.44.2 · NOT USED | probes used pandas/CSV; not a blocker for Phase 1 conclusion |
| 1-8 | Prometheus / Grafana | CONDITIONAL ("if already present") | NOT PRESENT · NOT USED | no stack, no VPS access; not a defect |
| 1-9 | JupyterLab | MANDATORY | NOT INSTALLED · NOT USED | Python probes substituted; analysis reproducible from `data/reports/phase1_*.json` |

### Phase 2 — Full Data Lake, Historical Acquisition and Market-Data Joins
Sources: Phase 2 "Tools" (12 bullets, 15 entries).

| # | Tool | Class | Status | Note |
|---|---|---|---|---|
| 2-1 | Tardis | CONDITIONAL ("where available") | NOT INSTALLED · FUNCTIONAL: reachability only · NOT USED | no account/purchase; **BLOCKED** on licensing + coverage confirmation |
| 2-2 | Delta native API/WebSocket/archive | MANDATORY | `service` · FUNCTIONAL · USED | REST candles/tickers; WS mark/last gap remains C-01 |
| 2-3 | Deribit native API/archive | MANDATORY | `service` · FUNCTIONAL · USED | chart data, funding, options chain |
| 2-4 | Binance | PROXY-ONLY | `service` · FUNCTIONAL · USED (proxy) | `data.binance.vision`; upstream gap 2026-10-28 recorded, not filled |
| 2-5 | OKX | PROXY-ONLY | `service` · FUNCTIONAL: no · NOT USED | **BLOCKED** — DNS failure; do not substitute |
| 2-6 | Bybit | PROXY-ONLY | `service` · FUNCTIONAL · USED (proxy) | funding 84 rows, OI 400, trades 2,000 — partial coverage |
| 2-7 | Python `asyncio` | MANDATORY | INSTALLED stdlib · USED | pipeline orchestration |
| 2-8 | `websockets` | MANDATORY | NOT in `D-venv`; `system` only · NOT USED | Delta `ob_updates` L2 capture implemented via aiohttp WS (P2-13, 2026-11-01); `websockets` itself still unused and not required by that path |
| 2-9 | Polars | MANDATORY | NOT in `D-venv`; `system` 1.44.2 · NOT USED | transformations done in PyArrow; **routing decision needed** |
| 2-10 | PyArrow + Parquet + Zstandard | MANDATORY | INSTALLED `D-venv` 26.0.0; `pa.Codec.is_available("zstd")` → True · USED | `storage/phase2/lake.py:294,301`, `tools/phase2_pipeline.py:1416` |
| 2-11 | DuckDB | MANDATORY | INSTALLED `D-venv` 1.5.6 · USED | `storage/phase2/pit.py` ASOF join; coverage/report SQL |
| 2-12 | DVC | MANDATORY | NOT INSTALLED · NOT USED | custom content-addressed manifests instead; **gap or explicit waiver required** |
| 2-13 | Pandera | MANDATORY | INSTALLED `D-venv` 0.34.1 · FUNCTIONAL (import) · NOT USED | quality contracts hand-written in `storage/phase2/quality.py`; adoption decision pending |
| 2-14 | BLAKE3 **or** SHA-256 | ALTERNATIVE | SHA-256 INSTALLED + USED; BLAKE3 absent | alternative satisfied |
| 2-15 | NTP/chrony/system clock diagnostics | MANDATORY | INSTALLED `OS` `w32tm` present · NOT USED | FUNCTIONAL not verified (no `w32tm /query` run); HTTP `Date` calibration used instead; no drift measurement recorded |

### Phase 3 — Feature, Mathematical and Label Validation
Tools: Polars; DuckDB; NumPy/SciPy; Statsmodels; Hypothesis; Pandera; JupyterLab/Matplotlib/Plotly; independent implementation; Triple-Barrier implementation; arch (optional).
Status: **COMPLETE 2026-11-05 — all mandatory tools installed and USED.** `D-venv`:
polars 2.1.0, duckdb 1.5.6, numpy 2.2.6, scipy 1.18.1, statsmodels 0.15.0, hypothesis 6.170.14,
pandera 0.34.1, plotly 5.24.1, matplotlib 3.11.2, arch 8.0.0, hmmlearn 0.3.3,
ruptures 1.1.10, scikit-learn 1.9.1, pandas 3.1.0. Optional/later-phase packages also
installed in `D-venv`: numba 0.68.1, hftbacktest 2.4.4, nautilus_trader 1.231.0,
zstandard 0.25.0, ntplib 0.4.0, prometheus-client 0.26.0, pydeps 3.0.9,
jupyterlab 4.6.5, python-docx 1.2.0.
Phase 3 usage evidence: `tools/phase3_run.py` (polars/duckdb/scipy/statsmodels/pandera/
plotly/matplotlib/arch/hmmlearn/ruptures/scikit-learn), `features/contracts.py`,
`features/math_checks.py`, `features/auditor.py`, `labels/triple_barrier.py`,
`features/three_pillar.py`, `validation/phase3_charts.py`.
Known limitation: **evidently 0.7.23 is installed but does not import under pandas 3.1**
(`ImportError: cannot import name 'infer_dtype_from_object'` from `pandas.core.dtypes.common`).
Evidently is a Phase 7/8 addition, not a Phase 3 requirement; do not use it until a
pandas-compatible release is pinned in a later phase.

### Phase 4 — Custom Deterministic Replay and Complete Execution Simulator
Tools: custom Python replay engine; Polars/Parquet; DuckDB; pytest; Hypothesis; HftBacktest; NautilusTrader; Numba ("only after correctness is established and profiling proves need" → CONDITIONAL).
Status: **COMPLETE 2026-11-06 — all mandatory tools installed and USED.**

| Tool | Version / runtime | Axis | Evidence |
|---|---|---|---|
| Custom replay engine | `replay/events.py`, `replay/engine.py`, `replay/ledger.py`, `replay/reasons.py` | FUNCTIONAL · USED | 12/12 invariants; ledger hash `a5d064efdfb1f47a…` identical for run 1, run 2, permuted input and a second process |
| Polars / Parquet + PyArrow | 2.1.0 / 25.0.1 (`D-venv`) | FUNCTIONAL · USED | `decision_ledger.parquet` (120 × 44), feature and frame hashing |
| DuckDB | 1.5.6 | FUNCTIONAL · USED | advisory root-cause queries over the ledger |
| pytest | 9.1.1 | FUNCTIONAL · USED | 6 Phase 4 test modules; full suite 354 passed / 0 failed |
| Hypothesis | 6.170.14 | INSTALLED · FUNCTIONAL | available for property tests; Phase 4 invariants covered by deterministic regression tests |
| HftBacktest | 2.4.4 (`D-venv`) | FUNCTIONAL · USED | queue/partial-fill/latency slice: `FILLED 1.0`, 504 feed rows, `RISK_ADVERSE`, 1 ms latency; delete-then-add `DEPTH_EVENT` feed |
| NautilusTrader | 1.231.0 (`D-venv`) | FUNCTIONAL · USED | 30 quotes → 2 fills; realized PnL −28.51331 = expected, residual 0.0 |
| Numba | 0.68.1 (`D-venv`) | FUNCTIONAL · USED | `@njit` OFI over 2,000 rows bit-identical, `max_abs_diff=0.0`; speedup 247.11× recorded as a single-shot observation, not a gate |
| scikit-learn / SciPy | 1.9.1 / 1.18.1 | FUNCTIONAL · USED | near-miss clustering and ranking (read-only advisory) |

Boundary: NautilusTrader is used on a bounded slice for independent execution/accounting
verification only — it is **not** the project's production execution engine. The replay engine
and `execution/phase4_simulator.py` remain the system under test.

### Phase 5 — Live PAPER vs Replay Parity
Tools: feature hashes; decision hashes; DuckDB; Prometheus/Grafana; structured JSON/Parquet logs; pytest; NTP/chrony diagnostics; WebSocket reconnect instrumentation.
Status: **EXECUTED / USED 2026-11-07** (D-venv). blake3 1.0.11 primary + sha256 fallback hashing comparators over 7 levels (L1–L7 all 120/120 hash-equal, 0 mismatches); DuckDB 1.5.6 executed 4 joins (exact id 120/120, as-of book 119/120, journal temporal 120/120, Phase 4 temporal overlap 0 — no temporal overlap, not fabricated); Prometheus-client 0.26.0 exported 7 families (52-line `.prom` snapshot) + valid 7-panel Grafana JSON; ntplib 0.4.0 NTP MEASURED (offset 36.324 ms, MAD 0.079, 3 hosts), per-feed drift measured on 2/4 feeds with every unmeasured feed justified (UNMEASURED_SAMPLE); WS reconnect/sequence-gap/L2-warmup detector verified by a synthetic probe (2 reconnects, 1 gap, 1 resync, 2 warmup windows, 3 quarantined decisions); river 0.26.1 ADWIN cluster detection in the first-divergence investigator; structured JSONL + Parquet lifecycle, pytest 73 focused / 427 full-suite passed. No live bot, order, LIVE enablement, threshold change or bulk download; the bounded P2-15 capture is read locally.

### Phase 6 — Walk-Forward Backtesting and 30/90-Day Accumulation
Tools: chronological walk-forward; purged CV; embargo; Polars/DuckDB; SciPy/statsmodels; DVC; MLflow; PBO and Deflated Sharpe; bootstrap/block bootstrap.
Status: **code on disk, not yet executed (2026-11-08 pre-flight).** Modules present in `walkforward/`
(all compile clean under `D-venv`): `data.py`, `windows.py`, `engine.py`, `metrics.py`, `regimes.py`,
`overfitting.py` (PBO/CSCV, DSR, stationary+circular block bootstrap), `purged_cv.py`. **Absent:
`runner.py`** (the 8-module plan folds PBO/DSR/bootstrap into `overfitting.py` and purged CV into
`purged_cv.py`, so the only genuinely missing module is the runner), no `tools/phase6_run.py`,
no `tests/test_phase6_*.py`, no Phase 6 reports. Present in `D-venv`: DuckDB 1.5.6, Polars 2.1.0,
NumPy/SciPy 1.18.1, Statsmodels 0.15.0, DVC 3.67.1, MLflow 3.17.2. Note: `walkforward/` is fully
**untracked in git** (no commit contains it); commit decision pending per no-commit guardrail.
Full handoff detail with `engine.py` line anchors: `docs/NEXT_SESSION.md` § Phase 6 handoff.

### Phase 7 — ML Baseline, ML Shadow Validation and Controlled Retraining
Tools: LightGBM; MLflow; Optuna; calibration; DVC; PyTorch + PyTorch Forecasting/TFT (optional 7A); Transformers + FinBERT (optional 7B); Gymnasium + SB3 (deferred 7C); PyTorch Geometric (deferred 7D).
Status: not required yet. All absent. **Numbering note:** roadmap body says "optional Phase 17A/17B/17C/17D"; project convention is **7A–7D** (`docs/PROGRESS.md`). Use 7A–7D, record the roadmap wording when citing.

### Phase 8 — VPS Re-deployment, Recording, Backup, Restore and State Management
Tools: Docker or pinned venv; lockfile/uv/pip-tools; systemd/supervisor; Prometheus+Grafana; Loki/Promtail or structured logs; Restic/Borg; object storage; DVC; Git tags/release manifests; SQLite/Parquet; checksums.
Status: not required yet. Present: Docker 29.8.1 (`OS`, unused), `requirements.txt` (not a lockfile), Git tag, SQLite stdlib, Parquet, SHA-256. Absent: uv/pip-tools, systemd/supervisor (Windows), Prometheus/Grafana, Loki/Promtail, Restic/Borg, object storage, DVC.

### Phase 9 — Final Activation Audit and AI Self-Improvement Loop
Tools: final audit checklist; pytest/coverage/Ruff/mypy; replay determinism tests; PAPER parity reports; Prometheus/Grafana; MLflow/DVC; DuckDB; Jupyter/HTML report; independent reviewer.
Status: not required yet. Present: pytest/Ruff/mypy, DuckDB, Git; no coverage tooling, no MLflow/DVC, no HTML report pipeline. Independent review performed ad hoc (CodeRabbit one scoped review; Caveman local review) — not an installed Phase 9 gate.

---

## 2. Approved additions registry (separate from the mandatory roadmap)

Roadmap AI additions and addendum proposals. **Status: APPROVED PROPOSAL — not installed, not mandatory, must not be promoted without a phase decision.** Library vs technique is stated so future install lists are not inflated.

| Addition | Phase | Kind | Runtime status | Guardrail |
|---|---|---|---|---|
| Channel coverage heatmap, timestamp-lag distribution, missingness clusters, sequence-gap detection, unit-change / impossible-value / stale-feed / schema-drift detection | 1B (diagnostics) | technique (scripts over existing Parquet/DuckDB) | partly exists as quality flags (`storage/phase2/quality.py`); no heatmap or drift report | flag only; may quarantine, never repair silently |
| scikit-learn / `QuantileTransformer` / adversarial validation | 2, 7 | library + technique | INSTALLED `D-venv` 1.9.1 · import-verified; technique not implemented | no silent train/test contamination |
| `ruptures`, `hmmlearn`; OBI–Price–OI–CVD–Funding matrix | 3, 6 | libraries / technique | INSTALLED `D-venv` ruptures 1.1.10, hmmlearn 0.3.3 · import-verified; technique not implemented | feature-contract fields required before use |
| Executable bid/ask barriers + liquidity/staleness micro-gates | 4 | technique | not implemented | replay parity must be proven first |
| Post-reset warmup window | 5 | technique | IMPLEMENTED in the parity WS boundary detector; synthetic probe fires 2 warmup windows and quarantines 3 post-boundary decisions | must not mask event loss |
| SHAP, MAPIE, meta-labeling | 7 | libraries / technique | INSTALLED `D-venv` shap 0.54.1, mapie 1.6.0, lightgbm 4.7.0 · import-verified; technique not implemented | shadow-only until OOS validated |
| Evidently, River ADWIN | 7, 8 | libraries | INSTALLED `D-venv` river 0.26.1 · import-verified; Evidently not installed | drift alert ≠ automatic retrain |
| Explanation / drift / retraining workflow | 8 | technique | not designed | human approval gate |

### 2A. Phase 1B installed toolchain and Institutional Roadmap Upgrades (2026-11-03)

**Install scope:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe`, pip cache and temp on
`D:`. No system packages, accounts, paid data or bulk downloads. Every entry below was
import-verified in the Phase 2 runtime and reported the version shown. "FUNCTIONAL" means a
bounded import/probe ran; "USED" is marked only where the Phase 1B diagnosis actually consumed it.

| Package | Version | Phase / purpose | Axis |
|---|---|---|---|
| polars | 2.1.0 | 2/3 dataframe transforms | INSTALLED · import-verified |
| scipy | 1.18.1 | 3/6 statistics, NNLS/optimisation | INSTALLED · import-verified · **USED** (least-squares fit) |
| statsmodels | 0.15.0 | 3/6 statistical validation | INSTALLED · import-verified |
| hypothesis | 6.170.14 | 3/4 property-based tests | INSTALLED · import-verified |
| websockets | 17.4 | 2 live L2/trade streams | INSTALLED · import-verified |
| blake3 | 1.0.11 | 0/2 content addressing | INSTALLED · import-verified |
| dvc | 3.67.1 | 2/6 dataset versioning | INSTALLED · import-verified |
| shap | 0.54.1 | 7 meta-label explainability | INSTALLED · import-verified |
| mapie | 1.6.0 | 7 conformal confidence | INSTALLED · import-verified |
| hmmlearn | 0.3.3 | 3/6 regime segmentation | INSTALLED · import-verified |
| ruptures | 1.1.10 | 3/6 change-point detection | INSTALLED · import-verified |
| scikit-learn | 1.9.1 | 2/7 validation and models | INSTALLED · import-verified |
| river | 0.26.1 | 7/8 online drift | INSTALLED · import-verified |
| lightgbm | 4.7.0 | 7 meta-labeling | INSTALLED · import-verified |
| optuna | 5.0.0 | 7 hyper-parameter search | INSTALLED · import-verified |
| mlflow | 3.17.2 | 7 experiment tracking | INSTALLED · import-verified |
| pytz | 2026.6 | DuckDB timestamp inference dependency | INSTALLED · import-verified · **USED** (Phase 1B query layer) |

Supporting runtime after resolution: duckdb 1.5.6, pyarrow **25.0.1** (moved from 26.0.0 during
dependency resolution; full suite re-run green), numpy 2.5.4, pandas 3.1.0.

**Mandatory Institutional Roadmap Upgrades** — registered here so no future session treats them
as optional or re-derives them from the roadmap:

| # | Upgrade | Applies | Status 2026-11-03 | Guardrail |
|---|---|---|---|---|
| U-1 | Cross-venue Deribit–Delta basis adjustment `Price_Delta = Price_Deribit × (Index_Delta / Index_Deribit)` + aligned receive-time joins | 2, 3 | REGISTERED — not implemented; P2-17 joins already use guard-safe aligned receive time | never compare raw cross-venue prices without the index ratio |
| U-2 | Post-reset feature warmup quarantine (`FEATURE_WARMUP_INCOMPLETE` after sequence gap/reset) | 3, 5 | REGISTERED — not implemented | quarantine, never silently interpolate |
| U-3 | Counterfactual "Near-Miss" (`Distance-to-Trigger`) matrix on every `NO_TRADE` | 3, 5 | REGISTERED — **offline matrix executed 2026-11-03** for the Phase 1 store; not wired into the live decision loop | diagnostic only; must not alter the decision |
| U-4 | 4-quadrant institutional flow matrix (`ΔPrice × ΔOI × CVD × Funding` + Deribit `ΔOI × ΔIV × Taker Side`) | 3, 7 | REGISTERED — not implemented | requires the frozen feature contract first |
| U-5 | Distance-weighted multi-level OBI (L1–L5) + quote-flicker penalty | 3, 4 | REGISTERED — not implemented | L2 capture must prove sequence integrity (P2-13/14) |
| U-6 | Quote-executable triple-barrier labels (`best_bid` long exit / `best_ask` short exit) + meta-labeling (LightGBM + SHAP + MAPIE) | 4, 7 | REGISTERED — not implemented; libraries installed | shadow-only until OOS validated |
| U-7 | Phase 8.5 14-day VPS full real-data capture + proxy-to-real transfer learning loop | 8.5 | REGISTERED — not started | VPS logs/credentials not supplied; no hidden proxy promotion |

---

## 3. Phase 0-2 summary (the audited scope)

Counting method: **one row per distinct named tool.** Where the roadmap offers alternatives, every alternative is listed but a satisfied alternative is not counted as "missing". Venue APIs count as `service` entries, not packages. Graft is credited as the substitute for pydeps only in the note, not as a second Phase 1 tool. The 26 roadmap bullets expand to **35 registry entries** (Phase 0: 6→11, Phase 1: 8→9, Phase 2: 12→15).

| Phase | Entries | Installed/available | Functional | Actually used | Missing / unverified |
|---|---:|---:|---:|---:|---:|
| 0 | 11 | 10 | 10 | 8 | 1 (Docling; alternative satisfied) |
| 1 | 9 | 6 | 6 | 5 (+Graft substitute) | 3 (pydeps substituted; Prometheus conditional-absent; JupyterLab absent) |
| 2 | 15 | 14 | 13 | 8 | 2 (Tardis unlicensed, OKX DNS-blocked); installed-unused: Pandera, Polars, NTP, DVC, BLAKE3 (Phase 1B installed the latter two; not yet consumed by the pipeline) |
| **Total** | **35** | **30** | **29** | **21** | **6** |

Phase 1B (2026-11-03) installed `websockets`, `Polars`, `DVC` and `BLAKE3` in **`D-venv`**, so
they are no longer "system-only" or missing; import probes are recorded in §2A. `python-docx`
remains system-only. NTP is installed as an OS binary but is **not** counted functional
(presence ≠ verified operation).

"Functional" was re-asserted this session only where a probe was run: both interpreters' module probes, `pa.Codec.is_available("zstd")`, `git log/tag`, CLI version probes. Other "functional" claims reuse the recorded evidence in `docs/PHASE2_RECONCILIATION_20261031.md` §4, `docs/TOOL_CAPABILITIES.md`, and `data/reports/phase2_p2_10_historical_20261031.txt`.

### Installed and needing no action
Git, SHA-256, Python `zipfile`, DuckDB, YAML/JSON, Ruff, mypy, pytest, ripgrep, Python AST, PyArrow+Parquet+Zstd, asyncio, Delta/Deribit/Binance/Bybit HTTP paths, Graft, codebase-memory, Context7.

### Installed but unused (decision, not a defect)
python-docx (`system`), SQLite, Polars (`D-venv` since Phase 1B), Pandera, NTP `w32tm`, Docker,
DVC, BLAKE3 — the latter two are installed and import-verified but the pipeline still uses
custom content-addressed manifests and SHA-256.

---

## 4. Phase 2 readiness

**Ready now (Phase 2 work can continue without installing anything):** DuckDB 1.5.6, PyArrow 25.0.1 with working zstd, SHA-256, asyncio, Delta/Deribit/Binance/Bybit REST paths, JSON/YAML manifests, pytest suite, Ruff/mypy, Graft for code navigation; Phase 1B added polars 2.1.0, scipy 1.18.1, statsmodels 0.15.0, hypothesis 6.170.14, websockets 17.4, blake3 1.0.11, dvc 3.67.1, shap 0.54.1, mapie 1.6.0, hmmlearn 0.3.3, ruptures 1.1.10, scikit-learn 1.9.1, river 0.26.1, lightgbm 4.7.0, optuna 5.0.0, mlflow 3.17.2 (see §2A).

**Missing for Phase 2 completion (nothing installable remains):**

| Gap | Why it matters | Decision needed |
|---|---|---|
| Tardis unlicensed/unpurchased | historical tick/L2/derivatives coverage | owner decision; do not purchase silently; proxy_only remains marked |
| OKX DNS-blocked | one of three approved proxies | record as unavailable; never substitute silently |
| Pandera installed but unused | roadmap requires dataframe contracts | adopt Pandera contracts or document hand-written equivalent as the accepted implementation |
| NTP/chrony unused | clock-quality requirement | run `w32tm /query /status` evidence or document HTTP `Date` calibration as the accepted method |

**Phase 1B diagnostics completed (2026-11-03):** counterfactual near-miss matrix, bucket
classification, freshness/gap forensics and empirical weight attribution over the Phase 1 store
(`data/reports/phase1b_no_trade_and_baseline_fix_20261101.txt`). Still not implemented:
coverage heatmap, lag-distribution report, missingness clustering, sequence-gap report,
schema-drift detector (techniques, not libraries).

**Blocked external dependencies:** Tardis account/coverage/licensing; OKX DNS; any paid venue or proxy licensing confirmation; production credentials (none configured); VPS/Prometheus access (not supplied). **Venue roles follow DEC-017 (2026-11-08):** Binance Futures is an authoritative global perp reference/filter venue (`live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False`) with explicit Bybit fallback — historical Phase 1/2 rows labelled `PROXY-ONLY` retain their original artifact provenance and are not retroactively relabelled, but no new work may treat Binance/Bybit as offline-proxy-only.

**Installed tools needing no action:** see §3.

---

## 5. MCP / agent integrations (inventory only — no new probes)

Detail and verification history: `docs/TOOL_CAPABILITIES.md`. This session deliberately made **no duplicate MCP calls** (P2-11 §7).

| Integration | Interface | Recorded status | Use rule |
|---|---|---|---|
| Graft | CLI 0.21.1 + MCP `graft` | VERIFIED WORKING; index 162 files / 2,465 nodes (2026-10-25) | first stop for navigation; `graft check` before trusting freshness; rebuild after code changes |
| codebase-memory | MCP `codebase_memory` | VERIFIED WORKING; V33 sub-projects indexed | per-sub-module only; Phase 2 files report `metadata_changed` (untracked); verify against source |
| Context7 | Qoder connector | VERIFIED WORKING | library/API facts only |
| CodeRabbit | CLI 0.9.0, free plan | AUTHENTICATED; 1 scoped review complete; findings in `docs/reviews/` | not in default loop; external transmission needs explicit approval |
| Hyperresearch | local FastMCP | VERIFIED WORKING | bounded public research; verify primary source |
| Architecture Visualization | skill collection | VERIFIED (instruction skill) | evidence-backed diagrams only |
| Karpathy guidelines | skill | VERIFIED (guidance) | behavioral constraint, no runtime |
| Caveman reviewer | local agent | VERIFIED WORKING | bounded read-only review |
| codebase-memory-scout/auditor | local agents | config corrected; restart required | use only if tool names resolve; else session MCP + source fallback |
| Agency-Agents | markdown library | REFERENCE ONLY | no runtime |
| ECC 2.0.0 | plugin bundle | built on D:, **manual UI import required** | not active until imported; do not claim active |
| Ruflo | MCP `ruflo` (npm 3.63.7 on D:) | MCP available in-session (379 tools listed); `swarm_health`/`swarm_status` → `no_swarm` (2026-11-01 P2-14) | read-only, **at most two workers**, only if already functional; no swarm existed so P2-14 proceeded directly; no setup, no repeated probes |
| Apify / Sentry / Cloudflare / UI / PolarDB / Supabase / Redis / Datadog / HF | plugins | NOT NEEDED / DEFERRED | leave unchanged |
| `dev-workflow:*`, `unit-test` | Qoder skills | Java-backend only | not applicable to this Python project |

---

## 6. Per-task tool workflow (reusable; mirrored in `AGENTS.md`)

1. Read `docs/NEXT_SESSION.md` for the current phase and exact next action.
2. Identify the phase and the bounded task; do not expand it.
3. Consult the roadmap phase Tools list and this registry before choosing tools.
4. Select the minimum set; prefer tools already installed and used.
5. Before a *new* phase, verify phase-critical dependencies (INSTALLED + FUNCTIONAL), not the whole stack.
6. For a missing dependency: validate license, provenance and security; prepare the install **on D:**; request authorization.
7. Use the tool on the task; record command + result as evidence.
8. For Phase 2-critical claims, prefer source/tests over graph output.
9. Run focused tests, update the checkpoint docs, then STOP.
10. Do not reinstall or re-inventory the whole stack each task — update this file when a status actually changes.

**Registry maintenance:** update a row only when INDEXED/INSTALLED/FUNCTIONAL/USED changes, with date + evidence. Never mark USED from installation alone. Never delete historical evidence.

---

## 7. Evidence index

| Claim area | Source |
|---|---|
| Roadmap tool lists, phase numbering, "17A-17D" wording | `docs/roadmap_raw.txt` (Phase starts: 129/172/280/391/559/687/750/835/957/1031) |
| Phase 0-9 coverage snapshot | `docs/PHASE2_RECONCILIATION_20261031.md` §4 |
| Phase 1 tool verdicts (AST, pydeps, Prometheus, Jupyter) | `docs/PHASE1_EVIDENCE_VERIFICATION.md:338-348` |
| Agent/MCP verification detail | `docs/TOOL_CAPABILITIES.md` |
| Phase 2 pipeline/tool evidence | `data/reports/phase2_p2_10_historical_20261031.txt`, `data/reports/run_manifest.json` |
| Runtime versions (this session) | module probes on both interpreters; `git --version` 2.55.0; `rg --version` 15.0.0; `pa.Codec.is_available("zstd")` → True |

---

## 5. 2026-11-11 — full inventory & Deep-AI-Code capability finding

Full matrices (roadmap + add-on coverage, data provenance, checkpoint status):
**`docs/TOOL_AND_CHECKPOINT_AUDIT_20261111.md`**.

**Verified baseline accepted:** D-14/D-16 + execution-safety focused **38 PASSED**; full suite
**512 PASSED / 0 failed / 8 warnings** (user-executed). Regression evidence only — real-market
integration of the Binance/Bybit reference tape remains **NOT VERIFIED**.

**Environment finding (changes how statuses must be read):** in Deep AI Code this session the
agent could **not** execute Python/pytest/py_compile and could **not** create directories or
archives (`mkdir`, `tar`, writes to `D:` all refused). `codebase-memory`, `Context7` and the Graft
MCP are **not exposed** (`tool_search` returned only `deepai-code` app tools); the Graft **CLI** is
on PATH and was verified earlier. Therefore `VERIFIED_CALLABLE` below means *verified by a recorded
earlier command*, not *re-verified now*.

| Status class | Meaning applied here |
|---|---|
| `VERIFIED_INSTALLED` | package `dist-info` / binary present on disk |
| `VERIFIED_CALLABLE` | a real invocation succeeded **earlier in this project** |
| `VERIFIED_INTEGRATED` | imported by project code at a named path (import ≠ integration; consumer named) |
| `CONFIGURED_NOT_CALLABLE` | configured but not reachable / known import failure |
| `NOT_TESTED` | present or referenced but never exercised |

### 5.1 Installed-and-integrated (evidence-backed)

Polars 2.1.0 · DuckDB 1.5.6 · PyArrow 25.0.1 + zstandard 0.25.0 · Pandera 0.34.1 ·
Pandas 3.1.0 · CCXT 4.5.88 · NumPy 2.2.6 · SciPy 1.18.1 · Statsmodels 0.15.0 ·
HftBacktest 2.4.4 · NautilusTrader 1.231.0 · Numba 0.68.1 · MLflow 3.17.2 ·
ruptures 1.1.10 (PELT, report-only) · river 0.26.1 (ADWIN, causal) ·
Hypothesis 6.170.14 · pytest 9.1.1 · Ruff 0.17.1 · mypy 2.4.0 · blake3 1.0.11 ·
ntplib 0.4.0 · prometheus-client 0.26.0.

### 5.2 Installed but NOT integrated (deliberate or pending)

| Tool | Version | Why not integrated |
|---|---|---|
| Optuna | 5.0.0 | Phase 7 only (`grep "import optuna"` → none) |
| DVC | 3.67.1 | custom content-addressed manifests used instead |
| SHAP | 0.54.1 | Phase 7 only (correctly absent) |
| MAPIE | 1.6.0 | Phase 7 only (correctly absent) |
| hmmlearn | 0.3.3 | `regimes.hmm_state_series` implemented, **no caller**; offline only |
| LightGBM | 4.7.0 | only legacy `datasets/_phase_ml_*.py`, not production |
| Evidently | 0.7.23 | **CONFIGURED_NOT_CALLABLE** under pandas 3.1 |
| PyTorch | — | **NOT_FOUND** — do not install automatically |
| `websockets` | 17.4 | installed; L2 capture uses `aiohttp` WS |

### 5.3 Agent-tool availability in Deep AI Code (2026-11-11)

| Tool | Status |
|---|---|
| Graft CLI + graph | VERIFIED_CALLABLE / VERIFIED_INTEGRATED |
| Codebase-Memory-MCP | CONFIGURED_NOT_CALLABLE (not exposed) |
| Context7 | CONFIGURED_NOT_CALLABLE (not exposed) |
| Hyperresearch (`E:\AI_Tools`) | NOT_TESTED (outside authorised roots) |
| ECC `python-patterns` | VERIFIED_INSTALLED, used as review criteria |
| Caveman / cavecrew-reviewer | in-thread role, used |
| CodeRabbit CLI 0.9.0 | VERIFIED_INSTALLED/CALLABLE, **NOT USED** (external upload) |
| Python / pytest execution by agent | **BLOCKED** this session |
