# TOOL INVENTORY & SAFE CHECKPOINT AUDIT — 2026-11-11

**Project:** `E:\V33_Complete_Download\V 3.3`
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (Python 3.12.10)
**Agent environment:** Deep AI Code
**Mode:** maintenance only — no trading-logic change, no training, no orders, no downloads.

## Verified baseline accepted for this audit (user-executed)

| Suite | Result |
|---|---|
| D-14 / D-16 + execution-safety focused | **38 PASSED** |
| Full regression suite | **512 PASSED / 0 failed / 8 warnings** |

These are **regression** evidence (code behaves as written). They are **not** proof of
real-market integration, data coverage or strategy profitability. Real-market integration of the
Binance/Bybit reference tape remains **NOT VERIFIED**.

---

## 1. Permanent-rules integration — DONE

`docs/V33_AGENT_PERMANENT_RULES.md` exists (111 lines) and is **not** duplicated here.

| Wiring | Location | Status |
|---|---|---|
| Pointer + 8 mandatory obligations | `AGENTS.md` header block (above the Gate 1–4 text) | **DONE** |
| `GATE 0 — Permanent project rules` section | `PERCH.md` (before Gate 1) | **DONE** |

Existing Gates 1–4, DEC-017, safety policy and working code were preserved unchanged.

Both pointers state the same eight obligations: read rules + roadmap phase first; discover tools
before installing; use relevant *callable* tools; verify integration (import ≠ integration);
preserve working code and evidence; separate synthetic/mock tests from real-market validation;
record tool usage and provenance; update `MASTER_PROGRESS_SUMMARY.md` + `NEXT_SESSION.md`.

## 2. Environment capability finding (decisive for every status below)

| Capability | Status in Deep AI Code, this session | Evidence |
|---|---|---|
| Shell read-only (`ls`, `git status`, simple `grep`, `which`) | **WORKS** | used throughout |
| Shell Python / pytest / py_compile | **BLOCKED** | `python.exe -c "…"`, `-m pytest`, `-m py_compile` all refused: *"too much or invalid context for automatic review"* |
| Directory creation / archive commands (`mkdir`, `tar`) | **BLOCKED** | `mkdir …` refused 4×; `write` to `D:` refused |
| MCP servers (codebase-memory, Context7, Graft MCP) | **NOT EXPOSED** | `tool_search "codebase memory graph query symbols"` returned only `deepai-code` app tools |
| Graft CLI on PATH | **AVAILABLE** | `which graft` → `/c/Users/Human/AppData/Roaming/npm/graft`; `graft check` verified earlier this session ("graph in sync", 3,862 nodes) |
| Web/`html_render` app tools | available | not needed |

**Consequence:** every "callable" claim below is either (a) verified earlier in this project with
a recorded command, or (b) verified by filesystem/dist-info presence. Where the agent could not
execute, the status is `NOT_TESTED_THIS_SESSION`, never "working".

---

## 3. Roadmap tool coverage matrix

Status vocabulary: `VERIFIED_INSTALLED` · `VERIFIED_CALLABLE` · `VERIFIED_INTEGRATED` ·
`CONFIGURED_NOT_CALLABLE` · `DOCUMENTED_ONLY` · `NOT_FOUND` · `NOT_TESTED`.

### A. Developer / agent tools

| Tool | Phase | Exact location | Installed | Callable | Integrated | Evidence | Next action |
|---|---|---|---|---|---|---|---|
| Graft CLI + graph | all | PATH `/c/Users/Human/AppData/Roaming/npm/graft`; graph in `graft/` | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `graft check` → in sync, 3,862 nodes (this week) | rebuild only after code change |
| Codebase-Memory-MCP | 1+ | external MCP `codebase-memory` | CONFIGURED_NOT_CALLABLE | NOT_TESTED | not in project | `tool_search` exposed no such tool | use Graft CLI + source |
| Context7 | any | remote MCP in prior config | CONFIGURED_NOT_CALLABLE | NOT_TESTED | not in project | not exposed by `tool_search` | use source/official docs offline |
| Hyperresearch (`gptr-mcp`) | research | `E:\AI_Tools\gptr-mcp` (outside authorised roots) | NOT_TESTED | NOT_TESTED | not in project | path outside `E:\…\V 3.3` / `D:\…` | keep offline per policy |
| ECC `python-patterns` | all | `D:\Crypto_Algo_Resources\tools\ecc\repo\skills\python-patterns\SKILL.md` | VERIFIED_INSTALLED | VERIFIED_CALLABLE (as Markdown) | applied as review criteria | file exists; ECC repo/bundle/dist present | none |
| Caveman / cavecrew-reviewer | review | in-thread role | n/a | VERIFIED_CALLABLE (in-thread) | used for reviews | prior session reviews recorded | none |
| CodeRabbit CLI | review | `D:\…\tools\coderabbit\bin\coderabbit.cmd` (0.9.0) | VERIFIED_INSTALLED | VERIFIED_CALLABLE (prior run) | **NOT USED** | would upload source externally | only with explicit authorization |
| Git | 0,8 | OS | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `git status --short` (this task) | **no commit since `bb75dc2`** |
| Ruff | 0,9 | site-packages 0.17.1 | VERIFIED_INSTALLED | NOT_TESTED_THIS_SESSION | INTEGRATED (used in earlier phases) | dist-info present | run when execution restored |
| mypy | 0,9 | site-packages 2.4.0 | VERIFIED_INSTALLED | NOT_TESTED_THIS_SESSION | INTEGRATED (earlier phases) | dist-info present | idem |
| pytest | 0,4,5,9 | site-packages 9.1.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE (user-run 512 PASS) | VERIFIED_INTEGRATED | 512 passed / 8 warnings | agent re-run blocked |
| Hypothesis | 3,4 | site-packages 6.170.14 | VERIFIED_INSTALLED | VERIFIED_CALLABLE (probe) | VERIFIED_INTEGRATED | used in `tests/test_phase4_*.py`, `test_phase6_*` | none |

### B. Data engineering

| Tool | Phase | Location / version | Installed | Callable | Integrated | Evidence | Next action |
|---|---|---|---|---|---|---|---|
| DuckDB | 2,4,5 | site-packages 1.5.6 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `storage/phase2/pit.py` ASOF join; Phase 5 4 joins | none |
| Polars | 2,3,6 | 2.1.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `storage/phase2/*`, `walkforward/*`, `replay/*` | none |
| Pandas | aux | 3.1.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | INTEGRATED (transitive/aux) | dist-info | note: breaks `evidently` |
| PyArrow / Parquet / Zstd | 2 | 25.0.1 / zstandard 0.25.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE (zstd codec verified earlier) | VERIFIED_INTEGRATED | `storage/phase2/lake.py` writes Parquet+Zstd | none |
| Pandera | 0,3 | 0.34.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | 17-field feature contract (Phase 3) | none |
| CCXT | 2 (Delta) | 4.5.88 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `adapters/delta_adapter.py` (order path guarded) | none |
| WebSocket clients | 2 | `websockets` 17.4 + `aiohttp` WS + `websocket-client` 1.9.2 | VERIFIED_INSTALLED | VERIFIED_CALLABLE (`websockets` probed) | PARTIAL — L2 capture uses `aiohttp` WS | `adapters/delta_ws_marketdata.py` | none |
| PIT joins / freshness | 2 | `storage/phase2/pit.py`, `validation/semantics.py` | — | — | VERIFIED_INTEGRATED | `asof_join`, `assert_no_leakage`, `classify_feature` | none |

### C. Quant / backtesting

| Tool | Phase | Version | Installed | Callable | Integrated | Evidence | Next action |
|---|---|---|---|---|---|---|---|
| HftBacktest | 4 | 2.4.4 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `execution/crosscheck.py`, `tools/phase4_run.py`; Phase 4 `FILLED qty 1.0` | none |
| NautilusTrader | 4 | 1.231.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | same files; Phase 4 PnL residual `0.0` | none |
| Statsmodels | 3,6 | 0.15.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `walkforward/overfitting.py` (`_st` skew/kurt/norm) | none |
| SciPy | 3,6 | 1.18.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `walkforward/*`, `features/math_checks.py` | none |
| NumPy | all | 2.2.6 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | pervasive | none |
| Walk-forward / purged CV / embargo | 6 | `walkforward/{windows,purged_cv,engine}.py` | — | — | VERIFIED_INTEGRATED (unit) | Phase 6 execution + 47 tests | real institutional wiring pending (D-01…D-05) |
| PBO / DSR / block bootstrap | 6 | `walkforward/overfitting.py` | — | — | VERIFIED_INTEGRATED | Phase 6 report `pbo 0.0`, `dsr 0.0` | inputs must become institutional |
| Execution cost / slippage | 4 | `execution/phase4_simulator.py` | — | — | VERIFIED_INTEGRATED | 10 shortfall fields; hftbacktest/Nautilus cross-checks | spread/funding still zero in Phase 6 (D-09) |
| Numba | 4 | 0.68.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `execution/crosscheck.py` OFI parity | none |

### D. ML / research add-ons

| Tool | Phase | Version | Installed | Callable | Integrated | Evidence | Next action |
|---|---|---|---|---|---|---|---|
| LightGBM | 7 | 4.7.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | PARTIAL — only legacy `datasets/_phase_ml_*.py`; **not** production | `grep -rln lightgbm` → 2 legacy scripts | Phase 7 only |
| Optuna | 7 | 5.0.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | **NO** | `grep "import optuna"` → none | Phase 7 only |
| MLflow | 6,7 | 3.17.2 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `walkforward/runner.py`; store `file:///D:/Crypto_Algo_Resources/mlflow` | none |
| DVC | 2,6 | 3.67.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | **NO** (custom content-addressed manifests used) | `grep "import dvc"` → none | adopt in Phase 8 or waive |
| hmmlearn | 3,6 | 0.3.3 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | **IMPLEMENTED, UNCONSUMED** — `regimes.hmm_state_series` has no caller | `grep hmm_state_series` → definition only | must stay offline (no causal leakage) |
| ruptures (PELT) | 3,6 | 1.1.10 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `regimes.pelt_changepoints` ← `walkforward/runner.py`; report-only | keep out of features |
| river (ADWIN) | 5,6 | 0.26.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | VERIFIED_INTEGRATED | `regimes.adwin_drift`; 18 drift points recorded | causal-safe, keep |
| SHAP | 7 | 0.54.1 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | **NO** (correct — Phase 7 reserved) | `grep "import shap"` → none | Phase 7 only |
| MAPIE | 7 | 1.6.0 | VERIFIED_INSTALLED | VERIFIED_CALLABLE | **NO** (correct — Phase 7 reserved) | `grep mapie` → none | Phase 7 only, verify API |
| Evidently | 7,8 | 0.7.23 | VERIFIED_INSTALLED | **CONFIGURED_NOT_CALLABLE** | NO | known `ImportError` under pandas 3.1 (`infer_dtype_from_object`) | pin a compatible release later |
| PyTorch | 7A | — | **NOT_FOUND** | — | — | no `torch` in site-packages | do **not** install automatically |

## 4. Add-on Tool Coverage Matrix (roadmap upgrades / project additions)

| Addition | Phase | Kind | Status | Guardrail |
|---|---|---|---|---|
| Cross-venue basis adjustment (U-1) | 2,3 | technique | IMPLEMENTED (`three_pillar.basis_adjust_price`) | never compare raw cross-venue prices |
| Post-reset warm-up quarantine (U-2) | 3,5 | technique | IMPLEMENTED (`classify_feature` → `WARMUP_INCOMPLETE`) | quarantine, never interpolate |
| Near-miss / distance-to-trigger (U-3) | 3,5 | technique | IMPLEMENTED (`default_near_miss`, ledger json) | diagnostic only |
| 4-quadrant flow (U-4) | 3,7 | technique | IMPLEMENTED (`four_quadrant_flow`) | feature contract first |
| Distance-weighted multi-level OBI (U-5) | 3,4 | technique | PARTIAL (`regimes.multi_level_obi`) | needs sustained L2 |
| Executable triple-barrier + meta-labeling (U-6) | 4,7 | technique/libs | PARTIAL (barriers executable; meta-labeling = Phase 7) | shadow-only |
| Phase 8.5 VPS capture + transfer learning (U-7) | 8.5 | technique | NOT STARTED | no hidden proxy promotion |
| 7 microstructure features (absorption, iceberg, fake wall, gamma pin, liq sweep, liquidity void, sweep/reclaim) | 7 | features | **INVENTORY ONLY** (see `V33_AGENT_PERMANENT_RULES.md` §4) | L2 is a likelihood proxy, not intent |

## 5. Data Provenance Matrix (current real coverage)

| Dataset | Rows | Provenance | Period | Consumer | Verified |
|---|---|---|---|---|---|
| `backtesting/data/deribit_BTC-PERPETUAL_1m.csv` | 43,204 | **REAL** | 2026-07-26 → 08-25 | Phase 6 price/vol | yes (file-backed, hashed) |
| `backtesting/data/delta_BTC_USDT_1m.csv` | 43,500 | **REAL** | 2026-07-26 → 08-25 | Phase 6 (unused) | yes |
| `tmp/phase2_p2_10_smoke/.../binance/futures_klines` | 18,720 | **PROXY** | 2026-11 | reference bars | yes |
| `data/phase2/normalized/delta/l2_orderbook` | 268–558 | **REAL** | 2026-11-01 | pillar 3 / microstructure regime | yes |
| `…/deribit/options_chain` | 27,104 events | **REAL** | 2026-11-01 | pillar 1 | yes |
| `…/binance/futures_open_interest` | 288 (capture), 8,064 (14 d) | **PROXY** | 2026-10-31 → 11 | pillar 2 | yes |
| `…/binance/futures_funding` | 100 (capture), 366 | **PROXY** | 8 h grid | pillar 2 | yes |
| `…/bybit/open_interest`, `…/bybit/funding` | 400 / 84 | **PROXY** | Oct–Nov | pillar 2 fallback | yes |
| **Reference-venue TRADE tape (Binance/Bybit)** | **none stored** | — | — | pillar 2 `order_flow`/`footprint` | **ABSENT** → `INVALID` on real data |
| Full three-pillar overlap | **≈600 s / 120 decisions** | mixed | **2026-11-01** | institutional replay | measured (Phase 4) |

`30_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA` · `90_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA`

## 6. Safe checkpoint — **BLOCKED**

| Attempt | Result |
|---|---|
| `mkdir -p D:/Crypto_Algo_Resources/backups/…` (×2 variants) | refused by command reviewer |
| `mkdir D:/Crypto_Algo_Resources/tmp/ckpt_test` | refused |
| `write` → `D:/Crypto_Algo_Resources/backups/v33_ckpt_20261111/README.txt` | refused |
| `ls D:/Crypto_Algo_Resources/backups` | `No such file or directory` |

No backup was created, therefore **no manifest, checksum, file count or readability check exists**,
and none is claimed. Nothing was deleted, moved, reset, checked out or committed.

### Manual checkpoint commands (PowerShell — safe, non-destructive)

```powershell
$stamp  = Get-Date -Format "yyyyMMdd_HHmmss"
$root   = "D:\Crypto_Algo_Resources\backups\v33_ckpt_$stamp"
$src    = "E:\V33_Complete_Download\V 3.3"
New-Item -ItemType Directory -Force -Path $root | Out-Null

# Curated copy: source, tests, docs, config. No venv/.env/keys/caches/large datasets.
$dirs = @("walkforward","replay","parity","features","storage","execution","risk","scoring",
          "adapters","analytics","labels","validation","config","core","ml","tools","tests",
          "docs","knowledge-base")
foreach ($d in $dirs) {
  if (Test-Path "$src\$d") {
    robocopy "$src\$d" "$root\$d" /E /XD "__pycache__" ".git" /XF "*.pyc" ".env" "*.key" "*.pem" `
      /NFL /NDL /NJH /NJS /NP | Out-Null
  }
}
Copy-Item "$src\*.py","$src\*.md","$src\*.txt" $root -ErrorAction SilentlyContinue

# Exclude large market data explicitly (not copied above): backtesting\data, datasets\*.csv,
# data\raw*, data\reports\*.parquet, graft\ cache, venvs, .git
Get-ChildItem $root -Recurse -File | Get-FileHash -Algorithm SHA256 |
  Select-Object Path,Hash | Export-Csv "$root\_CHECKSUMS.csv" -NoTypeInformation
(Get-ChildItem $root -Recurse -File).Count | Out-File "$root\_COUNT.txt"
Get-ChildItem $root -Recurse -File | ForEach-Object { $_.FullName } | Out-File "$root\_MANIFEST.txt"
Write-Host "Backup: $root"
```

## 7. Files changed in this task

| File | Change |
|---|---|
| `AGENTS.md` | permanent-rules pointer + 8 obligations (preserves Gates 1–4) |
| `PERCH.md` | new `GATE 0 — Permanent project rules` (preserves Gates 1–4) |
| `docs/TOOL_AND_CHECKPOINT_AUDIT_20261111.md` | this audit (new) |
| `docs/TOOL_REGISTRY.md` | dated section + env-capability finding + tool index |
| `docs/TOOL_CAPABILITIES.md` | dated section + Deep-AI-Code availability |
| `docs/MASTER_PROGRESS_SUMMARY.md` | baseline 38/512, tool matrix pointer, checkpoint blocker |
| `docs/NEXT_SESSION.md` | task section |

No production source, test or config file was modified.

## 8. Unresolved risks

1. **No version-control safety net** — 20 tracked files modified, ~120 untracked entries
   (including `walkforward/`, `replay/`, `parity/`, `features/`, `storage/phase2/`, all Phase-6
   tests and tools). `git checkout` cannot recover them; HEAD is still `bb75dc2` (2026-10-18).
2. **Checkpoint BLOCKED** (see §6) — the risk in (1) is currently unmitigated.
3. Agent cannot execute Python/pytest in this environment → all verification is user-executed.
4. No reference-venue trade tape; ~600 s overlap → institutional validation capped at
   `INSUFFICIENT_DATA`.
5. `walkforward/pit_adapter.py` unconsumed → Phase 6 decision path still the OHLCV kernel
   (D-01…D-05), and D-13 (GEX computed then discarded) remains open.

## 9. Next exact task

**D-13 — GEX/Vanna/Charm institutional integration**, subject to the approved data contracts and
phase gates. Starting anchors: `replay/engine.py:731 _chain_gex`, `:759 _chain_greek` (values
computed and written to the ledger), `:892 _score` / `:1044 build_institutional_score`
(hardcode `50.0`, `component_available["dealer_positioning"]=False`),
`analytics/dealer_gex.py:349 DealerGEXEngine`, `:929 VannaEngine`, `:948 CharmEngine`.
