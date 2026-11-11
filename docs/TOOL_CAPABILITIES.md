# TOOL CAPABILITIES
**Readiness checkpoint:** 2026-11-08T14:55+05:30 (8-tool re-verification + Graft rebuild for Phase 6; prior checkpoint 2026-10-28T22:30+05:30)  

---

## 2026-11-08 re-verification — 8 developer/review tools (Phase 6 pre-flight)

Bounded re-check before Phase 6 execution. No project code changed; only this file,
`docs/TOOL_REGISTRY.md` and the roadmap-amendment confirmations were updated.

| # | Tool | Interface checked | Status 2026-11-08 | Evidence |
|---|---|---|---|---|
| 1 | Graft (CLI + Graph) | `graft build` + `graft check` in the project root | **VERIFIED WORKING — REBUILT & IN SYNC** | `graft build`: 3,777 nodes (1,874 method / 1,135 function / 544 class / 224 file), 9,598 edges, 224 cards; `graft check` → **OK — wiring graph in sync**. Deep/concept layer not built (by choice); wiring graph is the source of truth. Covers `walkforward/` (7 modules) incl. today's `engine.py` edit. |
| 2 | Codebase-memory MCP | MCP tool surface | NOT CALLABLE THIS SESSION (agent/skills only, as recorded in the Phase 5 tool note) | Fallback: Graft CLI + direct source reads — both functional. |
| 3 | Context7 | MCP connector | NOT CALLABLE THIS SESSION | Prior §C verification stands (DuckDB `resolve-library-id` + `query-docs`); re-verify on first use. |
| 4 | Hyperresearch | `E:\AI_Tools\gptr-mcp\server.py` | NOT PROBED THIS SESSION — outside the authorized roots (`E:\V33…\V 3.3`, `D:\Crypto_Algo_Resources`) | Prior §E verification (5 tools listed, repaired stdio) stands. |
| 5 | ECC (Everything Claude Code) | `D:\Crypto_Algo_Resources\tools\ecc\repo` | **PRESENT (content-level)** | repo checkout with `AGENTS.md`, `CLAUDE.md`, `skills/` (accessibility, agent-eval, …), plus `bundle/` and `dist/ecc-qoder-plugin-2.2.3-25278e7.zip`. UI import remains a manual user step (§J). |
| 6 | Caveman + cavecrew-reviewer | instruction-level reviewer | VERIFIED WORKING (instruction skill) | Phase 5 review was executed directly in-thread (no subagent dispatch; provider connection error) — see `docs/NEXT_SESSION.md` Phase 5 review row. |
| 7 | CodeRabbit CLI | `D:\Crypto_Algo_Resources\tools\coderabbit\bin\coderabbit.cmd` | **VERIFIED WORKING (v0.9.0)** | `--version` → `0.9.0` through the D:-redirecting launcher. No new review executed (Free plan: 3 reviews/h; each review needs explicit authorization for external upload). |
| 8 | Karpathy guidelines + Architecture Visualization | instruction skills | VERIFIED WORKING (guidance/skill only) | Loaded previously; no executable backend; reuse per §F/§G. |

**Runtime packages re-verified 2026-11-08:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe`
imports all Phase-6-relevant roadmap packages — polars, duckdb, pyarrow, scipy, statsmodels, arch,
hypothesis, pandera, plotly, hmmlearn, ruptures, river, scikit-learn, lightgbm, optuna, mlflow,
numpy, pandas, websockets, blake3, dvc, shap, mapie, numba, prometheus_client, pydantic, pytest,
aiohttp, httpx, tenacity, tqdm, yaml, matplotlib, joblib — **35 confirmed, 0 missing** (the probe
also showed `seaborn` absent; it is not a roadmap package and is not required). One mlflow
agent-hint INFO line appears at import time; harmless.

**Conclusion: TOOLCHAIN_STATUS OK — no gaps blocking Phase 6. Recommended execution mode:
CLI direct (Graft CLI, ripgrep, D-venv python); MCP surfaces re-verify lazily on first use.**

**Scope:** tool readiness only. Phase 2 remains **PAUSED / PARTIAL**. No project code,
trading logic, strategy, risk, execution or PAPER/LIVE configuration changed.  
**Project:** `E:\V33_Complete_Download\V 3.3`  
**Method:** supported discovery + one small read-only test per tool; no credentials printed.

---

## Status legend and evidence rule

| Label | Meaning |
|---|---|
| **Installed skill/persona** | Instruction files are present and can be loaded. No executable backend. |
| **Configured connector/CLI** | An entry exists in Qoder settings, PATH or a plugin manifest. Not proof it works. |
| **Authenticated/authorized** | A login or credential is present. Not proof the intended operation works. |
| **VERIFIED WORKING** | An actual bounded operation was executed and its result checked against source or primary docs. |

A listed agent, plugin "Ready" badge or successful process start is **not** proof of the
intended operation. No tool eliminates hallucinations; unsupported claims remain unverified.

---

## Readiness summary

| Tool | Intended role | Actual interface | Status | One-line evidence |
|---|---|---|---|---|
| **Graft** | Repo navigation, call/dependency tracing, change impact | Local CLI + connected MCP | **VERIFIED WORKING** | Index rebuilt to 162 files / 2,465 nodes / 6,363 edges; `graft check` OK; `asof_join` trace matched `pit.py:26-88`. **Rebuilt 2026-11-08: 224 files / 3,777 nodes / 9,598 edges, `graft check` OK (see the 2026-11-08 section above).** |
| **codebase-memory MCP** | Structural graph queries and persistent navigation | Connected MCP (`codebase_memory`) | **VERIFIED WORKING; PHASE 2 INDEXED** | Reindexed `V33-storage` (305 nodes/1,269 edges), `V33-tools` (100/364), `V33-tests` (117/294); `asof_join` at `phase2/pit.py:26-88`. Untracked files still report `metadata_changed`. |
| **Context7 / docs-researcher** | Current official library docs | Plugin skill + remote HTTP MCP | **VERIFIED WORKING (QODER CONNECTOR)** | Connector exposes 2 tools; `resolve-library-id` returned DuckDB IDs. |
| **CodeRabbit / code-reviewer** | Scoped bug/regression review | Plugin instructions + external CLI | **AUTHENTICATED (FREE); 1 SCOPED REVIEW COMPLETED — FINDINGS SAVED** | CLI 0.9.0; six `storage/phase2` files reviewed; 0 critical / 1 major / 4 minor; report in `docs/reviews/`; no code changes. |
| **Hyperresearch** | Bounded public-source research | Local FastMCP stdio server | **VERIFIED WORKING (QODER CONNECTOR)** | Connector exposes all 5 tools; repair preserved; no research repeated. |
| **Architecture Visualization** | Evidence-backed architecture/flow mapping | Skill collection (no MCP/CLI) | **VERIFIED WORKING (instruction skill)** | Produced one small Phase 2 PIT flow with source refs in D: temp. |
| **Karpathy guidelines** | Behavioral coding guidance | Skill only | **VERIFIED WORKING (guidance)** | Loaded; applied to keep the only external edit to one line. |
| **Caveman reviewer** | Bounded read-only review | Local agent | **VERIFIED WORKING** | Reviewed `pit.py`; 1 critical + 6 warning-level + 1 nit; critical reproduced. |
| **codebase-memory-scout / auditor** | Tiered graph lookup/audit | Local agents | **CONFIG CORRECTED; RESTART REQUIRED** | Tool names now match `mcp__codebase_memory__*`; a pre-restart spawn still had only Read/Grep/Glob. |
| **Agency-Agents** | Role/persona library | Markdown + helper scripts | **REFERENCE ONLY** | 428 `.md` files, 4 helper scripts, no MCP server. |
| **ECC (plugin)** | Qoder-native skills/agents/hook bundle | Repository-root plugin ZIP on D: | **MANUAL STEP REQUIRED** | Pinned commit `25278e7` (manifest 2.2.3); 15.7 MB ZIP built and verified on D:; Qoder has no CLI here, import is UI-only and lands in `C:\Users\Human\.qoder\plugins`. |
| **Ruflo (MCP)** | Local stdio MCP server (swarms/memory) | npm `ruflo@3.63.7` on D: + `cmd.exe` wrapper | **VERIFIED WORKING — QODER RELOAD PENDING** | Real handshake via the exact config entry: `initialize` → `ruflo 3.0.0`, `tools/list` → **379 tools**, read-only `swarm_status` → `no_swarm`. |
| **Apify** | Web scraping marketplace | Plugin (not connected) | **NOT NEEDED** | No concrete roadmap need beyond official venue APIs/public archives. |
| **Sentry** | Runtime observability | Plugin (not connected) | **DEFERRED** | No existing project integration or runtime-observability requirement. |
| **Cloudflare / frontend / UI plugins** | Unrelated platform/UI work | Plugins | **NOT NEEDED** | Left unchanged. |

---

## A. Graft — VERIFIED WORKING

- **Actual interface:** CLI v0.21.1 at `C:\Users\Human\AppData\Roaming\npm\graft`; MCP connector `graft` configured in `C:\Users\Human\.qoder\settings.json` with the project root as its argument. Connected in-session.
- **Correct project / freshness:** `E:\V33_Complete_Download\V 3.3`; index was **STALE** before this task (Phase 2 files unindexed). Rebuilt with `graft build`; `graft check` now reports **OK — wiring graph in sync**.
- **Index stats:** 162 files, 2,465 nodes, 6,363 edges. The deep/concept layer is not built; the wiring graph is the source of truth and is sufficient here.
- **Exact verification:**
  - `graft ask "point-in-time as-of join DuckDB leakage" --source` → `assert_no_leakage` at `storage/phase2/pit.py:109-112` and pipeline join runner at `tools/phase2_pipeline.py:1335-1368`.
  - `graft callers asof_join` → tests at `tests/test_phase2_data_lake.py:276-306` and pipeline `run` at `tools/phase2_pipeline.py:1352`.
  - MCP `graft_trace_calls {symbol:"asof_join"}` returned the same edges.
  - Source read confirmed DuckDB `ASOF LEFT JOIN` at `storage/phase2/pit.py:79` and the status `CASE` at `:67-73`.
- **Limitations:** `--deep` not built (no LLM key needed for normal use). The rebuild modified tracked graph files `graft/.graph/wiring.json` and `graft/INDEX.md`; no executable project code changed.
- **Use later:** First stop for repo orientation, exact spans, callers/callees and blast radius. Re-run `graft build` only after code changes; run `graft check` to confirm freshness.

---

## B. Codebase-memory MCP — VERIFIED WORKING; PHASE 2 INDEXED

- **Actual interface:** MCP server `codebase-memory` → `python E:\CBM-private\shim.py`, cache/runtime under `E:\CBM-private` (configured in Qoder settings). Connected in-session as `codebase_memory`.
- **Project identity:** `list_projects` returned 23 projects, including 16 V33 sub-modules (`V33-storage`, `V33-tools`, `V33-tests`, ...). There is **no single V33 root project** covering `main_async.py` / `data_collector.py`.
- **Why Phase 2 was `not_tracked`:** the previous generation was `2026-10-03T14:36:35Z`; Phase 2 files were created 2026-10-24. `index_status` showed no ignore/skip exclusion for them.
- **Reindex performed (2026-10-25):** `index_repository` with `mode=moderate`, `persistence=false` for the three relevant sub-projects. No project files, ignore rules or Git state were written.

  | Project | Nodes | Edges | Indexed at (UTC) |
  |---|---|---|---|
  | `V33-storage` | 305 | 1,269 | 2026-10-25T07:18:34Z |
  | `V33-tools` | 100 | 364 | 2026-10-25T07:18:57Z |
  | `V33-tests` | 117 | 294 | 2026-10-25T07:19:18Z |

- **Exact verification:**
  - `search_graph` "asof_join point in time join" → `V33-storage.phase2.pit.asof_join` at `phase2/pit.py:26-88`; source read matched.
  - `get_file_outline` returned all 7 `pit.py` functions, including `join_summary` (91-106) and `assert_no_leakage` (109-112).
  - `get_file_outline` on `V33-tests:test_phase2_data_lake.py` returned all 37 declarations, including `PointInTimeJoinTests` (255-306).
  - `search_graph` on `V33-tools` returned `Pipeline._pit_evidence` at `phase2_pipeline.py:1330-1379`.
- **Coverage caveat:** every Phase 2 path now reports `status: no_recorded_issue` but `freshness: metadata_changed`; a tracked control file (`event_normalizer.py`) reports `metadata_match`. The flag follows the files' **untracked Git state**, not index age. Read source before relying on a critical claim.
- **Limitation:** no root project covers `main_async.py`; graph queries remain per sub-module. Reindexing is needed after material code changes.
- **Use later:** Structural queries on indexed modules; run `check_index_coverage` first, then source-verify critical claims. Prefer Graft for cross-module navigation.

---

## C. Context7 / docs-researcher — VERIFIED WORKING (QODER CONNECTOR)

- **Actual interface:** Plugin `context7@qoder-marketplace` v1.0.0 (skill `context7-mcp`, agent `docs-researcher`, command `docs`) plus a remote MCP entry `https://mcp.context7.com/mcp` in the plugin `.mcp.json`.
- **Qoder connector status (post-restart):** loaded as `plugin:context7:context7`; `mcp_list` exposes `resolve-library-id` and `query-docs`. A live `resolve-library-id` call for DuckDB returned five IDs, including `/duckdb/duckdb-web` and `/websites/duckdb_current`.
- **Service verification (direct MCP client, no private code sent):**
  - `list_tools` → `resolve-library-id`, `query-docs`.
  - `resolve-library-id` → `/duckdb/duckdb-python` and `/duckdb/duckdb-web`.
  - `query-docs` → DuckDB `ASOF JOIN` examples with `https://duckdb.org/docs/...` source links.
- **Credentials/compatibility:** No API key was needed for the tested public query. Qoder compatibility for the remote HTTP connector is proven by the live call above.
- **Use later:** Library/framework/API documentation. Prefer official pages and version-specific IDs; verify the cited version.

---

## D. CodeRabbit / code-reviewer — AUTHENTICATED (FREE); ONE SCOPED REVIEW COMPLETED

- **Installed binary:** `D:\Crypto_Algo_Resources\tools\coderabbit\coderabbit.exe` and `cr.exe`, version **0.9.0**, SHA-256 `5B19C5F4D36CD7354B04A2C3A562D7FFA2705EB222C5C2EB0463BBB08818674C`.
- **Launchers:** `D:\Crypto_Algo_Resources\tools\coderabbit\bin\coderabbit` / `cr` (Git Bash scripts) and `coderabbit.cmd` / `cr.cmd` (cmd/PowerShell). Each sets `LOCALAPPDATA=D:\Crypto_Algo_Resources\cache\coderabbit-localappdata` and `CODERABBIT_CLI_DISABLE_AUTO_UPDATE=true`, then runs the D: exe. Storage is not configurable by the CLI, so the wrapper is the supported-method workaround.
- **Authenticity:** Authenticode `Valid`; signer `CN=CodeRabbit Inc., O=CodeRabbit Inc., L=San Francisco, S=California, C=US`; issuer `CN=Microsoft ID Verified CS AOC CA 04, O=Microsoft Corporation, C=US`.
- **Install method and D:-only constraint:** The official Windows installer hardcodes `%LOCALAPPDATA%\Programs\coderabbit` (C:). To honor the D:-only rule, its verified artifact was downloaded from `https://cli.coderabbit.ai/releases/0.9.0/coderabbit-windows-x64.zip`, signature-checked against the installer's expected publisher, and placed under D:. The installer script itself was not executed.
- **Version limit:** `https://cli.coderabbit.ai/releases/latest/VERSION` returned `0.9.1`, but `releases/0.9.1/coderabbit-windows-x64.zip` returned **HTTP 404**. `0.9.0` is the newest installable Windows asset. Do not run `coderabbit update` until CodeRabbit publishes the Windows build; it may fail or install to C:.
- **PATH:** user PATH entry is now `D:\Crypto_Algo_Resources\tools\coderabbit\bin` (the wrapper directory), replaced in place; registry kind preserved. Backups: `D:\Crypto_Algo_Resources\tmp\tool_verify\user_path_backup_20261025.txt` (original) and `user_path_backup_20261025_1320.txt` (pre-replacement). Simulated machine+user PATH: PowerShell resolves `coderabbit`/`cr` to the `.cmd` wrappers; Git Bash resolves them to the extensionless scripts; both returned `0.9.0`. The running Qoder shell still needs the restart.
- **Storage and auto-update:** `coderabbit doctor` (through the wrapper) reports Storage `D:\Crypto_Algo_Resources\cache\coderabbit-localappdata\coderabbit` and `Auto-update is disabled`. Early direct exe runs had created `C:\Users\Human\AppData\Local\coderabbit` (doctor.json, logs, machine-id; no credentials); it was deleted, and wrapper runs did not recreate it.
- **Authentication:** **signed in** via GitHub as `Vishal-Sadhu` (org `Vishal-Sadhu`, region US). `auth status`: Plan **Free**, Seat **not assigned**. The user completed the browser login; credentials stay in the D: storage and were never printed.
- **Local review without a remote (official docs):** supported. The CLI docs say local reviews require a Git repository/worktree, not a remote; `--dir` can target a worktree subdirectory. If the repository cannot be matched to an installed accessible repo, the CLI "falls back to limited/free review behavior." `usage` reports included reviews **unavailable** because there is no remote to verify quota against; that is a reporting limitation, not a documented review prerequisite.
- **Free-plan limits (official plans table):** CLI **3 reviews/developer/hour**, **150 files/review**; IDE 3/hour; PR 1/hour. Usage billing is inactive; no subscription or credits were purchased and `--use-credits` will not be used.
- **Data handling:** one authorized review uploaded only the six `storage/phase2` Python files. The CLI's `reviewedFiles` list matched the scope exactly; no secrets, datasets, logs or other source were in scope. No autofix, no credits, no billing.
- **Scoped review (executed once, 2026-10-25T13:59 IST):**
  ```powershell
  cd "E:\V33_Complete_Download\V 3.3"
  & "D:\Crypto_Algo_Resources\tools\coderabbit\bin\coderabbit.cmd" review --agent --include-untracked --dir "E:\V33_Complete_Download\V 3.3\storage\phase2" --base master
  ```
  Installed help and official docs define `--dir` as "Review only changes inside this directory." `reviewedFiles` confirmed exactly `__init__.py`, `lake.py`, `pit.py`, `quality.py`, `schema.py`, `sources.py`. Result: **5 findings — 0 critical, 1 major, 4 minor**.
- **Findings saved:** raw NDJSON `docs/reviews/coderabbit_storage_phase2_2026-10-25.ndjson`; readable report `docs/reviews/coderabbit_storage_phase2_2026-10-25.md`. The major finding is the `NEGATIVE_*`/`CRITICAL_FLAGS` mismatch at `storage/phase2/quality.py:51,213-216`; it was verified against source. No fixes applied.
- **Broader option:** `D:\Crypto_Algo_Resources\tmp\tool_verify\coderabbit-review.yaml` still covers the four Phase 2 paths and excludes secrets/datasets/logs; copy it to the repo root as `.coderabbit.yaml` only if a wider review is separately approved.
- **Substitute already performed:** local Caveman review of `storage/phase2/pit.py`; the critical stale+future finding is recorded in `docs/NEXT_SESSION.md`, not fixed.
- **Use later:** no further CodeRabbit review without new explicit approval; `--agent` returns findings only, no autofix and no `--use-credits`.

---

## E. Hyperresearch — VERIFIED WORKING (QODER CONNECTOR)

- **Actual interface:** The Qoder connector `hyperresearch` points to `E:\AI_Tools\gptr-mcp\run_mcp.bat`, which runs `server.py` with `E:\AI_Tools\hyperresearch\venv\Scripts\python.exe`. It is a FastMCP stdio server. The separate `E:\AI_Tools\Hyperresearch` repository is the research app; the connector is the `gptr-mcp` wrapper.
- **Credentials:** `OPENAI_API_KEY` and `TAVILY_API_KEY` are present in the connector environment (values not printed); `OPENAI_API_BASE` is a third-party OpenAI-compatible endpoint. `dotenv` loads them from `E:\AI_Tools\gptr-mcp\.env`.
- **Root cause and repair:** `server.py` had `sys.stdout = sys.stderr`, which breaks FastMCP's stdio protocol. A minimal FastMCP test reproduced the timeout with the redirect and worked without it. Removed the redirect; backup at `E:\AI_Tools\gptr-mcp\server.py.bak.20261025-toolcheck`. No project code touched.
- **Exact verification:**
  - MCP handshake now succeeds and lists: `deep_research`, `quick_search`, `write_report`, `get_research_sources`, `get_research_context`.
  - `quick_search` query on Deribit chart-data limits returned 10 results with source links, including official `docs.deribit.com` pages.
  - Primary-source check: the official `get_tradingview_chart_data` page does **not** state a 5,000-bar cap; the Phase 2 candle-chunking assumption remains unverified from primary docs.
- **Qoder connector status (post-restart):** loaded as `hyperresearch`; `mcp_list` exposes all five tools (`deep_research`, `quick_search`, `write_report`, `get_research_sources`, `get_research_context`). The repaired `server.py` is unchanged and its backup is preserved. No research query was repeated in this task.
- **Use later:** Bounded public-source research on exchange APIs, market-data semantics and methodology. Treat outputs as leads, not proof; open and cite the primary source.

---

## F. Architecture Visualization — VERIFIED WORKING (instruction skill)

- **Actual interface:** Plugin `architecture-visualization@qoder-marketplace` v0.1.0; 13 skills plus references. No MCP server or CLI backend.
- **Verification:** Loaded `flow-visualizer`; followed its evidence rules and produced one small Phase 2 PIT flow using existing Phase 1 evidence and Phase 2 source:
  - `D:\Crypto_Algo_Resources\tmp\tool_verify\phase2_pit_flow.mmd`
  - `...phase2_pit_flow.evidence.md`
  - `...phase2_pit_flow.risks.md`
- **Result:** every step cites `tools/phase2_pipeline.py`, `storage/phase2/lake.py` or `storage/phase2/pit.py`; the live-consumption step is explicitly marked **NOT EVIDENCED**.
- **Limitation:** Graphviz `dot` and `mmdc` are not installed, so the Mermaid source was not rendered. Do not regenerate the full architecture; reuse `docs/PHASE1_ARCHITECTURE_MAP.md` and produce focused views.
- **Use later:** One focused data/service flow or impact view when a task needs a diagram; keep source refs and unknowns visible.

---

## G. Karpathy guidelines — VERIFIED WORKING (guidance only)

- **Actual interface:** Plugin `andrej-karpathy-skills@qoder-marketplace` v1.0.0, skill `karpathy-guidelines`. No executable service.
- **Verification:** Loaded the skill. Applied: explicit assumptions, minimum scoped change, no speculative abstractions, verifiable completion. The only code edit in this task was the one-line stdout fix in the external Hyperresearch server; project code was untouched.
- **Use later:** Behavioral checklist for coding/review tasks. It does not replace tests or evidence.

---

## H. Local agents — one verified, two blocked as configured

| Agent | Status | Evaluation |
|---|---|---|
| `cavecrew-reviewer` (Caveman) | **VERIFIED WORKING** | Read-only review of `storage/phase2/pit.py`; 1 critical, 6 warning-level items, 1 nit. Critical status-ordering issue reproduced. No files changed. |
| `codebase-memory-scout` | **CONFIG CORRECTED; RESTART REQUIRED** | Frontmatter changed from `mcp__codebase-memory-mcp__*` / `codebase-memory-mcp` to `mcp__codebase_memory__*` / `codebase-memory`; backup at `codebase-memory-scout.md.bak.20261025-toolcheck`. A pre-restart spawn still exposed only Read/Grep/Glob and no MCP tools. |
| `codebase-memory-auditor` | **CONFIG CORRECTED; RESTART REQUIRED** | Same replacements; backup at `codebase-memory-auditor.md.bak.20261025-toolcheck`. Not spawned to avoid duplicate work. |
| `cavecrew-investigator` | **NOT USED** | Graft + direct MCP + source reads already covered the bounded lookups; spawning it would duplicate work. |
| `cavecrew-builder` | **OUT OF SCOPE** | It edits code; this task explicitly forbids fixing review findings or changing project code. |

**Smallest useful set:** one read-only reviewer. Direct MCP/Graft remains preferred until
the corrected scout/auditor agents are retested after restart. If a post-restart spawn
still exposes no MCP tools, use direct MCP from the main session and source fallback.

---

## I. Agency-Agents — REFERENCE ONLY

- **Actual repository:** `E:\AI_Tools\agency-agents`; 428 Markdown persona/role files, plus 4 Python helper scripts for Hermes plugin build/check. No executable multi-agent runtime and no MCP server.
- **Configured `agency` MCP:** `npx -y agency-mcp-server` in Qoder settings. npm reports a third-party package `agency-mcp-server@0.3.1` (`npupko/agency-mcp-server`), not a capability of the `agency-agents` repository. It is not connected; it was not used.
- **Status:** REFERENCE ONLY. Use relevant role Markdown as prompt/context if useful; do not claim an Agency MCP service or retry an unsupported STDIO setup.
- **Use later:** Optional persona/checklist guidance for a bounded task; no independent execution authority.

---

## J. ECC — MANUAL STEP REQUIRED (plugin ZIP ready; UI import only)

- **Source:** `https://github.com/affaan-m/ECC`. Tag `v2.2.3` (`93f9f61`) does **not** contain
  the Qoder plugin. The Qoder integration exists only at commit `25278e7d7b6cf6e6a4e7a6c8e10f14ff22f0eb5b`,
  whose `.qoder-plugin/plugin.json` still declares version `2.2.3`. Pinned to that commit, shallow-cloned
  to `D:\Crypto_Algo_Resources\tools\ecc\repo`.
- **Why no native install:** the documented flow is `qoder plugins validate . --strict` →
  `qoder plugins install .` → `qoder plugins list`. **No Qoder CLI exists on this machine**
  (`qoder`/`qodercli` not on PATH; the IDE at `C:\Users\Human\AppData\Local\Programs\Qoder` ships no CLI
  binary). The fallback documented by ECC is the repository-root ZIP + **Upload Plugin**.
- **Bundle built:** `D:\Crypto_Algo_Resources\tools\ecc\dist\ecc-qoder-plugin-2.2.3-25278e7.zip`
  — 15,683,494 bytes, 2,809 entries, SHA-256
  `361731fd358c02a2e42ee87af181cbf2a203fc3c477046d7cda75499a5bdc5e7`. Root contains
  `.qoder-plugin/`, `skills/`, `agents/`, `commands/`, `hooks/`, `scripts/`, `rules/`, `.mcp.json`,
  `VERSION` — the exact set ECC's `.qoder-plugin/README.md` requires.
- **Review before enabling (done):**
  - Manifest: `skills`, `commands`, `mcpServers: ./.mcp.json`, `hooks: ./hooks/qoder-hooks.json`.
  - SessionStart hook: `matcher startup|resume|clear|compact|new`, `command: node`,
    args `${QODER_PLUGIN_ROOT}/scripts/hooks/plugin-hook-bootstrap.js node scripts/hooks/session-start-bootstrap.js`,
    timeout 30 s. Only the reviewed Qoder hook profile is shipped — no blocking tool hooks, no async stop jobs.
  - Hook scripts parse (`node --check` OK) and the whole hook chain uses **Node built-ins only**.
  - **Browser connector disabled:** upstream `.mcp.json` declares `chrome-devtools-mcp@1.10.1`.
    In the bundle it is `{"mcpServers": {}}`; the original is preserved as `.mcp.json.ecc-original`.
    No browser connector is enabled and no second Context7/CodeRabbit is installed.
- **Resources preserved:** `node_modules` for ECC's five script deps (`@iarna/toml`, `ajv`, `js-yaml`,
  `sql.js`, `zod`) is bundled (installed `--omit=dev --ignore-scripts`, cache on D:) so skills that call
  ECC scripts do not fail on missing modules. `npm` warned `ini@7.0.0` wants Node ≥22 (current 20.19.0);
  only paths that require `ini` are affected.
- **Known limitation:** `resolveEccRoot()` probes `CLAUDE_PLUGIN_ROOT` and `~/.claude*`, not
  `QODER_PLUGIN_ROOT`. If the harness does not set `CLAUDE_PLUGIN_ROOT`, the SessionStart script logs a
  warning and no-ops; skills/agents are unaffected.
- **Storage constraint (reported, not bypassed):** Qoder plugins are stored in the fixed profile path
  `C:\Users\Human\.qoder\plugins` (`installed_plugins.json`, `cache/`, `data/`), currently on C:. No
  supported setting redirects it. The import has therefore **not** been performed.
- **Exact UI step (user action):** Qoder IDE → **Plugins / Extensions → Upload Plugin** → select
  `D:\Crypto_Algo_Resources\tools\ecc\dist\ecc-qoder-plugin-2.2.3-25278e7.zip` → approve → restart or
  reload the window. Do not upload only `.qoder-plugin/` or a single `SKILL.md`.
- **Demonstration done (content-level, read-only):** ECC `skills/python-patterns/SKILL.md` applied to
  `storage/phase2/pit.py:17-59` — `_q()` quoting helper and the explicit `KeyError` column checks read as
  idiomatic explicit-over-implicit Python; no change proposed or made. This proves the skill text is usable,
  not that Qoder has discovered it.
- **Removal:** delete the uploaded plugin in the UI (or remove its `~/.qoder/plugins` entry), delete
  `D:\Crypto_Algo_Resources\tools\ecc`, and delete the ZIP. No project files or settings were touched.

## K. Ruflo — VERIFIED WORKING via real MCP handshake (Qoder reload pending)

- **Source:** `https://github.com/ruvnet/ruflo`, tag `v3.63.7` = commit `e9a97ba`, which equals the repo
  HEAD at inspection time. npm package `ruflo@3.63.7` (`bin: ruflo`, engines `node >=20`, depends on
  `@claude-flow/cli@3.63.7`). Local Node is v20.19.0 — satisfies the requirement.
- **Install:** `npm install ruflo@3.63.7 --prefix D:\Crypto_Algo_Resources\tools\ruflo --cache
  D:\Crypto_Algo_Resources\cache\npm` (800 packages, no global install, no C: payload). `ruflo --version`
  → `ruflo v3.63.7`.
- **Launcher:** `D:\Crypto_Algo_Resources\tools\ruflo\bin\ruflo-mcp.cmd` pins `node.exe`, the `ruflo.js`
  path, `RUFLO_STATE_DIR`/`CLAUDE_FLOW_MEMORY_PATH`/`NPM_CONFIG_CACHE`/`TMP` to D:, and `cd`s to
  `D:\Crypto_Algo_Resources\cache\ruflo-state\project` so Ruflo's `.claude-flow/policy` state never lands
  in the repo. `bin\ruflo` is the Git Bash equivalent.
- **Qoder entry (user scope, merged not replaced):**
  `command: C:\Windows\System32\cmd.exe`, `args: ["/c","D:\...\bin\ruflo-mcp.cmd","mcp","start"]`,
  `timeout: 120000`. Forward-slash paths were rejected by `cmd.exe` ("The syntax of the command is
  incorrect") and were corrected to backslashes — the failing form is recorded here so it is not repeated.
- **Verification (actual protocol, not a readiness badge):** a client that reads the Qoder entry and spawns
  it received `initialize` → `{"name":"ruflo","version":"3.0.0"}`, `tools/list` → **379 tools**, and
  `tools/call {"name":"swarm_status"}` → `{"status":"no_swarm","totalSwarms":0}`. Run from the project
  directory; `git status` showed no `.claude-flow` artifact.
- **Nothing started automatically:** no `init` wizard, no swarm, no daemon, no HTTP listener, no background
  job, no remote sync, no paid model call. `mcp start` defaults to stdio.
- **Credentials:** Ruflo's agent/swarm execution expects its own provider credentials; Qoder's model access
  is **not** assumed reusable. None were configured in this task, so only read-only/status tools were used.
- **Side effect to know:** the CLI's update rate-limiter writes `C:\Users\Human\.claude-flow\update-state.json`
  (150 bytes). The path is hardcoded to the home directory; no supported override, and it holds no credentials.
- **Next step:** run `/mcp reload` in Qoder, then `/mcp` to confirm `ruflo` is listed before relying on it.
- **Removal:** delete the `ruflo` key from `C:\Users\Human\.qoder\settings.json` (restore
  `D:\Crypto_Algo_Resources\cache\qoder-config-backups\settings_20261028_pre_ruflo.json` to revert exactly),
  then delete `D:\Crypto_Algo_Resources\tools\ruflo` and `D:\Crypto_Algo_Resources\cache\ruflo-state`.

---

## Optional tools

| Tool | Status | Reason |
|---|---|---|
| Apify | **NOT NEEDED** | Phase 2 needs official exchange APIs/public archives; no justified marketplace scraping requirement. Not configured or used. |
| Sentry | **DEFERRED** | No existing project integration or concrete runtime-observability requirement in this task. |
| Cloudflare, frontend, accessibility, UI, design, PM, PolarDB, Supabase, Redis, Datadog, Terraform, Hugging Face, etc. | **NOT NEEDED** | Unrelated to tool readiness for Phase 2; left unchanged. |
| Browser-use / Playwright | **NOT USED** | Read-only local/API checks did not require browser automation. |

---

## Post-restart verification checklist

1. **CodeRabbit:** `coderabbit --version` → `0.9.0`; `coderabbit doctor` → Storage on D:,
   auto-update disabled; `coderabbit auth status` → signed in, Plan Free. `coderabbit usage`
   still reports included reviews unavailable without a remote; do not add one. One scoped
   review is complete; no further review without new explicit approval.
2. **Context7:** call `resolve-library-id` for DuckDB through the Qoder connector; expect library IDs.
3. **Hyperresearch:** `mcp_list` keyword `hyperresearch`; expect all five tools. Do not repeat a research query.
4. **Memory scout:** spawn one bounded lookup against `V33-storage:phase2/pit.py`; confirm
   `check_index_coverage` / `get_file_outline` are callable. If not, use direct MCP from the
   main session and source fallback; do not claim the agent path works.
5. **CodeRabbit review (only after approval):** temporary root `.coderabbit.yaml` from
   `D:\Crypto_Algo_Resources\tmp\tool_verify\coderabbit-review.yaml`; preflight the four
   Phase 2 paths; `coderabbit review --agent --include-untracked`; remove the config.
6. **Ruflo:** run `/mcp reload`, then `/mcp` — `ruflo` should appear with 379 tools. If it shows a spawn
   error, confirm `C:\Windows\System32\cmd.exe` and `bin\ruflo-mcp.cmd` still exist; do not switch to
   `npx ruflo@latest` (unpinned).
7. **ECC:** after the manual **Upload Plugin** import, confirm the ECC skills/agents appear; the
   SessionStart hook may log "could not resolve ECC plugin root" on Qoder — that is expected and non-fatal.

## Configuration and environment changes

| Change | Path | Impact |
|---|---|---|
| CodeRabbit CLI install | `D:\Crypto_Algo_Resources\tools\coderabbit\` | v0.9.0 `coderabbit.exe` + `cr.exe`; Authenticode valid; no C: install. |
| CodeRabbit launchers | `...\tools\coderabbit\bin\` | `coderabbit`/`cr` Bash scripts + `.cmd` wrappers; set D: storage and disable auto-update. |
| CodeRabbit storage | `D:\Crypto_Algo_Resources\cache\coderabbit-localappdata\` | Redirected via `LOCALAPPDATA`; C: cache from early direct runs deleted. |
| CodeRabbit user PATH | Windows user PATH | Entry replaced with `D:\Crypto_Algo_Resources\tools\coderabbit\bin`; registry kind preserved; backups `user_path_backup_20261025.txt`, `user_path_backup_20261025_1320.txt`. |
| CodeRabbit temp artifacts | `D:\Crypto_Algo_Resources\tmp\tool_verify\` | Installer script, official zip, extracted binary, review YAML, PATH backups and wrapper test scripts. |
| CodeRabbit review findings | `docs/reviews/coderabbit_storage_phase2_2026-10-25.ndjson`, `.md` | One authorized review of six files; 0 critical / 1 major / 4 minor; no code changes. |
| Hyperresearch MCP repair | `E:\AI_Tools\gptr-mcp\server.py` | Removed `sys.stdout = sys.stderr`; backup `server.py.bak.20261025-toolcheck`. Preserved unchanged. |
| Memory agent tool names | `C:\Users\Human\.qoder\agents\codebase-memory-scout.md`, `...auditor.md` | Replaced mismatched MCP tool/server names; backups `*.bak.20261025-toolcheck`; other agents untouched. |
| Codebase-memory reindex | `V33-storage`, `V33-tools`, `V33-tests` | `mode=moderate`, `persistence=false`; cache under `E:\CBM-private`; no project files or ignore rules written. |
| Graft index rebuild (earlier) | `graft/.graph/wiring.json`, `graft/INDEX.md` | Tracked graph files updated to include Phase 2 source. No rebuild in this task. |
| `.gitignore` graft cache entry (earlier) | `.gitignore` | Pre-existing modification from the earlier Graft work (`/graft/`); not added or changed in this task. |
| Qoder settings | `C:\Users\Human\.qoder\settings.json` | **One key added:** `mcpServers.ruflo`. Backup `D:\Crypto_Algo_Resources\cache\qoder-config-backups\settings_20261028_pre_ruflo.json`. All other keys and the four existing servers verified byte-identical. |
| Ruflo install | `D:\Crypto_Algo_Resources\tools\ruflo\` | `ruflo@3.63.7` + 800 npm packages local to D:; wrappers in `bin\`; npm cache `D:\Crypto_Algo_Resources\cache\npm` (580 MB). |
| Ruflo runtime state | `D:\Crypto_Algo_Resources\cache\ruflo-state\` | Policy/memory/state redirected via wrapper; only a 150-byte update-state file lands on C: (`~\.claude-flow`), hardcoded. |
| ECC checkout + bundle | `D:\Crypto_Algo_Resources\tools\ecc\repo`, `...\bundle`, `...\dist\...zip` | Pinned commit `25278e7`; browser MCP emptied; deps bundled; no C: payload. |
| Project settings / strategy / risk / execution | — | **No changes.** No PAPER/LIVE, threshold, routing or scoring changes. |

**Python runtime:** production remains system Python 3.12.10; Phase 2 tooling uses
`D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (Python 3.12.10, pytest 9.1.1,
duckdb 1.5.6, pyarrow 26.0.0, pandera 0.34.1, ruff 0.17.1, mypy 2.4.0, aiohttp 3.14.5,
ccxt 4.5.88, pyyaml 6.0.3). No new packages installed on `C:`.

**Temp evidence (D: only):** `D:\Crypto_Algo_Resources\tmp\tool_verify\` contains the
Context7 probes, Hyperresearch probes, PIT reproduction and architecture artifacts.

---

## Project protection verification

- `git diff --stat -- '*.py'` → **empty** (no project Python changes).
- Production lake **not started**, no downloads, no bot, no orders, no LIVE/PAPER changes.
- No secrets printed or committed; no full credential-bearing config copied.
- No Phase 2 implementation removed or reset; existing tracked/untracked work preserved,
  including the earlier `.gitignore` Graft-cache entry and regenerated Graft files.
- CodeRabbit received **no source or diff**; no review, commit, push or remote repo.
- Codebase-memory reindex used `persistence=false`; it wrote no project files or ignore rules.
- The only lasting C: edits are the two memory-agent frontmatter files, each with a dated backup,
  the single `mcpServers.ruflo` key in `~\.qoder\settings.json` (backed up first), and Ruflo's
  150-byte `~\.claude-flow\update-state.json`.
  A transient `C:\Users\Human\AppData\Local\coderabbit` cache from early direct exe runs was removed.
- Ruflo verification ran `swarm_status` only; no `swarm_init`, daemon, HTTP listener or scheduled job was
  started, and no provider credentials were added.
- ECC was not installed into Qoder; no plugin payload was written to `~\.qoder\plugins` in this task.
- No pytest rerun in this tool-connection task; the Phase 2 test state remains as recorded
  in `docs/NEXT_SESSION.md` (2026-10-24: 6 failed / 50 passed).

---

## Tool-selection rule

Use relevant verified integrations before redundant alternatives. Start with **Graft** for
repo navigation and call/dependency tracing; use **codebase-memory** only after checking
project identity and coverage; use **Context7/official docs** for library/API facts;
use **Hyperresearch** for bounded public research and verify primary sources; use the
**local read-only reviewer** for scoped review. Record actual tool usage, coverage gaps and
limitations briefly. Index results and agent output are navigation aids, not proof: verify
critical claims against source, tests or primary documentation.

**CodeRabbit is installed but signed out and is not in the default loop.** Use it only after
`coderabbit auth login` and explicit approval for external code transmission, with the
scoped Phase 2 config and `--include-untracked`.

---

## Superseded notes

- The 2026-10-18 entry described Graft/Codebase-Memory as untested, Hyperresearch as
  deferred and CodeRabbit as deferred. This checkpoint supersedes those statuses with the
  tested results above.
- The earlier Python package table referred to the system Python. Phase 2 work uses the
  D: venv listed above; do not install new packages on `C:`.

---

## 2026-11-11 — What is ACTUALLY available to **Deep AI Code** (not Qoder)

Previous sections in this file describe the **Qoder** tool surface. In Deep AI Code the picture is
different and must not be conflated. Full matrices: `docs/TOOL_AND_CHECKPOINT_AUDIT_20261111.md`.

**Verified baseline accepted for this checkpoint (user-executed):** D-14/D-16 + execution-safety
focused **38 PASSED**; full suite **512 PASSED / 0 failed / 8 warnings**. Regression evidence only;
real-market integration of the Binance/Bybit reference tape is **NOT VERIFIED**.

| Capability | Deep AI Code status 2026-11-11 | Notes |
|---|---|---|
| Shell read-only (`ls`, `which`, `git status`, simple `grep`) | **AVAILABLE** | used for this audit |
| Python / pytest / py_compile via shell | **BLOCKED** | every call refused (*"too much or invalid context for automatic review"*); tests must be user-executed |
| Directory creation / `tar` / writes to `D:` | **BLOCKED** | checkpoint could not be created (see audit §6) |
| Graft **CLI** | **AVAILABLE** | `/c/Users/Human/AppData/Roaming/npm/graft`; `graft check` verified in-sync earlier |
| Graft **MCP** | **NOT EXPOSED** | `tool_search` returned no such tool |
| Codebase-Memory-MCP | **NOT EXPOSED** | use Graft CLI + source verification |
| Context7 | **NOT EXPOSED** | no external doc lookups; read library signatures from source |
| Hyperresearch (`gptr-mcp`) | **NOT_TESTED** | path outside authorised roots; remains offline |
| ECC `python-patterns` | **AVAILABLE (content)** | `D:\Crypto_Algo_Resources\tools\ecc\repo\skills\python-patterns\SKILL.md` |
| Caveman / cavecrew-reviewer | **AVAILABLE (in-thread role)** | used for the review passes recorded in `docs/PHASE6_*` and `docs/D14_*` |
| CodeRabbit CLI 0.9.0 | **PRESENT, NOT USED** | would transmit private source externally without explicit authorization |
| Web search / `html_render` (app tools) | available | not required for this maintenance task |

**Rule applied:** a tool is never reported as integrated because it can be imported. Statuses are
`VERIFIED_INSTALLED` / `VERIFIED_CALLABLE` / `VERIFIED_INTEGRATED` / `CONFIGURED_NOT_CALLABLE` /
`DOCUMENTED_ONLY` / `NOT_FOUND` / `NOT_TESTED`, each with a named evidence source.

**Permanent rules:** `docs/V33_AGENT_PERMANENT_RULES.md` is now referenced from `AGENTS.md` and
carried as `GATE 0` in `PERCH.md`, so every future task must read it, discover tools before
installing, verify integration, keep synthetic tests labelled, and update the two progress files
before stopping.
