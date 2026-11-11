# MANDATORY EXECUTION GATES (authoritative — full text in PERCH.md)

**Permanent rules (read first, every task):** `docs/V33_AGENT_PERMANENT_RULES.md` —
standing policy for tools, data provenance, synthetic-data boundaries, phase gates and evidence.
It is binding alongside this file and `PERCH.md`. If it conflicts with a session instruction,
report the conflict rather than silently choosing.

**Every task must:** (1) read the permanent rules + the relevant roadmap phase before acting;
(2) discover existing tools before proposing any installation; (3) use the relevant installed and
actually callable tools; (4) verify real integration (import ≠ integration); (5) preserve working
production code and existing evidence; (6) label synthetic/mock tests separately from real-market
validation; (7) record actual tool usage and data provenance; (8) update
`docs/MASTER_PROGRESS_SUMMARY.md` and `NEXT_SESSION.md` before stopping.

**Project root:** `E:\V33_Complete_Download\V 3.3`
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` (ONLY this Python)
**Storage rule:** access ONLY `E:\V33_Complete_Download\V 3.3` and `D:\Crypto_Algo_Resources`.
Never probe `C:\Users\Human`, never write to `C:`.

See also: `docs/V33_AGENT_PERMANENT_RULES.md` (tools, provenance, phase gates, evidence rules).

**GATE 1 — Exact code anchors, do not guess.** Read `docs/NEXT_SESSION.md` and
`docs/roadmap_raw.txt` first; reuse the existing verified functions in `walkforward/`
(`data.py`, `windows.py`, `engine.py`, `metrics.py`, `regimes.py`, `overfitting.py`,
`purged_cv.py`) by their real spans via Graft. Do not re-implement or guess an API.

**GATE 2 — Zero synthetic data.** Never generate fake candles/trades/order books for
`runner.py`, `tools/phase6_run.py` or any Phase 6 deliverable. Load ONLY real stored
Parquet/CSV via `load_all_series()`; `assert_real_provenance()` enforces REAL/PROXY
provenance plus a source file that exists inside the authorised roots. Speed comes
from a declared decision stride over real 1m bars, never synthetic data. Shortfalls
(90-day accumulation) are reported honestly, never fabricated from stitched bars.

**GATE 3 — 3-Pillar policy (DEC-017).** Deribit = `OPTIONS_REFERENCE`
(`live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False`);
Binance Futures (+Bybit fallback) = `GLOBAL_PERP_REFERENCE` (`live_reference_allowed=True`,
`reference_only=True`, `execution_allowed=False`); Delta Exchange India =
`EXECUTION_TRIGGER` (`execution_allowed=True`). Reference signals alone never place an
order. Tooling: Polars/DuckDB for data, SciPy/statsmodels for statistics, DVC/MLflow for
tracking (`file:///D:/Crypto_Algo_Resources/mlflow`), PBO/DSR/block bootstrap for
multiple-testing. No `bars[i+1:]`-style list copies in hot paths.

**GATE 4 — Verification before stopping.** Do not claim completion until the runner
executes on real data, all expected deliverables exist and are non-empty,
`python -m pytest tests/ -q` reports 0 failed, and every checklist PASS has per-item
evidence in the report. Report PASS / FAIL / BLOCKED / NOT RUN accurately; never
fabricate data, fills, tests or metrics.

---

## Model policy

Each AI coding agent must use a model actually available in its own environment.

- Deep AI Code: Argon when available.
- OpenAI Codex: Available Codex-supported model.
- Gemini CLI: Available Gemini model.
- OpenCode: Available configured model.

Never require a model that the current agent does not support.

If the selected model's quota is exhausted, stop and save progress. Never switch models silently without user approval.

<!-- graft:start -->
## Graft — repo context graph

This repo is indexed in `graft/`: small linked markdown nodes that explain each
system and carry exact file:line spans, kept in sync with the code through git.

For ANY task here — understanding how something works, finding where code lives,
or scoping a change — get context from the graph before grepping or opening
source files. Re-ask freely (it's cheap) and reuse literal identifiers you
already have (symbol, error string, file name) as the query. New to this repo?
Run `graft map` first — a token-budgeted orientation (dir clusters, hubs,
hotspots), no LLM, no key.

- Run `graft ask "<your question>" --source` → ranked nodes with the relevant
  code spans inlined (each hit's ≤8-line crux by default; `--full` for whole
  definitions when the crux isn't enough). Match the tool to the task shape:
  for understanding or editing, the top node IS the answer — cite its
  `covers:` file:line spans and edit straight from `--source`. For
  exhaustive tasks ("every occurrence / every caller of this pattern"), ranked
  results are top-N, not complete — run `graft grep "<literal>"` instead
  (exhaustive over indexed files, grouped by enclosing symbol), falling back
  to raw `grep -rn` only for unindexed files.
- `graft skeleton <file>` → every definition's signature + span, ~10× cheaper
  than reading the file; use it to skim an API surface.
- `graft callers <symbol>` gives precomputed, exact edges — who calls this.
  Add `--direction out` for what it calls, or `--depth N` to walk
  transitively for the full blast radius. For structural questions, skip
  ranking and use this directly.
- Or browse: `graft/INDEX.md` lists every node; follow the links.
- Monorepos and folders of multiple repos rank fairly across sub-projects —
  hits carry `[scope/]` labels naming which one they're from. Narrow with
  `graft ask "<task>" --in <scope>/` once you know where you're working.

If a returned span is truncated ("+N more lines"), open the file at that exact
range before finalizing. Only open source files when a node genuinely lacks a
needed detail, and then at the exact file:line the node points to — never
re-read whole files.

After big code changes, refresh the graph with `graft build` (deterministic,
no API key, $0).
<!-- graft:end -->

## Tool selection

Use relevant verified integrations before redundant alternatives; verify index coverage,
use source/tests for critical claims, and record actual usage briefly. Tool status and
limits: `docs/TOOL_CAPABILITIES.md`. Phase-wise roadmap tool index, requirement classes,
and Phase 0-2 install/functional/used status: `docs/TOOL_REGISTRY.md`.

### Per-task tool workflow

1. Read `docs/NEXT_SESSION.md` for the current phase and exact next action.
2. Identify the phase and bounded task; do not expand it.
3. Consult the roadmap Tool list and `docs/TOOL_REGISTRY.md` before choosing tools.
4. Select the minimum set; prefer tools already installed and actually used.
5. Before a new phase, verify phase-critical dependencies (installed + functional), not the whole stack.
6. For a missing dependency: check license, provenance and security; prepare the install on `D:`; request authorization.
7. Use the tool; record the command and result as evidence.
8. For Phase 2-critical claims, prefer source and tests over graph/index output.
9. Run focused tests, update checkpoint docs, then stop.
10. Do not reinstall or re-inventory the stack each task; update the registry only when a status changes.

Runtime split: project code and docs on `E:`, all data/venvs/caches/temp on `D:`
(`D:\Crypto_Algo_Resources\venvs\v33` is the Phase 2 runtime).
