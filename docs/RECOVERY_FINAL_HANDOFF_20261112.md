# Recovery final test handoff — 2026-11-12

Authoritative folder: `D:\V33_Algo_Final`. Runtime:
`D:\V33_Runtime\venv\Scripts\python.exe`. Branch:
`recovery/phase5-consolidation-20261112`; parent checkpoint `db1b118`.
User explicitly authorizes the current model, folder and runtime for bounded recovery;
the conflicting historical E: / old-runtime / Argon rules remain unchanged permanently.

## Recovery and identity verdict

`db1b118` contains the recovered D-13 consumer wiring, full-precision exposure audit
payload and independent score reconstruction, reference-trade adapter, explicit venue
fallback separation, checked forward aggregate-ID pagination, continuity quarantine,
concurrent bounded capture tools and regression tests. D-14 and D-16 remain intact.
Original checkpoint files matched 14/14 recorded hashes during the recovery session.
Source patches were extracted from the read-only recovered session; raw session contents
and old Codex home were never included in this commit.

`features/options_exposure.py` and `tests/test_d13_options_exposure.py` are reconstructed
from the recovered report/consumer contract, not recovered originals. Independent analytic
Greek oracles test the reconstruction, but cannot prove original behavior equivalence.
Dealer signs are assumptions; GEX sign is not a directional forecast. Vanna remains
unscored without an IV-change forecast. The decimal IV assumption must be reconciled with
native Deribit mark-IV units before real-data acceptance. The recovered D-13 report is
historical evidence; its original 21-test claim is not a current identity manifest.

Identity evidence: `data/reports/recovery_test_identity_20261112.json` records all 570
pre-maintenance collected node IDs, baseline symbol/decorator comparison and recovered
patch test-function comparison. Results:

| Identity group | Retained/added | Evidence limit |
|---|---:|---|
| `a47f49d1` baseline | 512 retained | No missing baseline test symbols or changed decorators |
| D-13 reconstructed | 20 added | Original report says 21; original test list unavailable |
| Phase 5 score parity | 6 added | Recovered patch function names present |
| Reference integration | 19 added | Recovered patch function names present |
| Continuity | 13 added | Recovered patch function names present |

Total 570 before maintenance. Historical 571 is **NOT_IDENTITY_EQUIVALENT**: the report's
one additional D-13 identity is unknown. This localizes the discrepancy but does not prove
that it was only a counting error. Four newly added scratch-path behavior tests are
maintenance coverage and are kept separate from the historical comparison.

## Small runtime change

`replay/reference_trades.py::runtime_tmp_dir` resolves `V33_RUNTIME_TMP`, defaulting to
`<project>/tmp`. It rejects empty/relative values and paths outside existing resolved
project/resource roots before creating a directory. `tools/phase5_capture.py::run_capture`
validates scratch before creating the capture directory, and passes TEMP/TMP and the same
setting to all workers. PAPER and empty LIVE confirmation remain enforced. The original
capture destination, new-directory, duration and market-data path guards are unchanged.
Recovered reference tests now use this resolver instead of the old hardcoded scratch path.
Legacy data-lake paths and unrelated tests with existing configuration are unchanged.

Example PowerShell configuration:

```powershell
$env:V33_RUNTIME_TMP = 'D:\V33_Algo_Final\tmp\runtime'
$env:TEMP = 'D:\V33_Algo_Final\tmp'
$env:TMP = $env:TEMP
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:HYPOTHESIS_STORAGE_DIRECTORY = 'D:\V33_Algo_Final\tmp\hypothesis'
$py = 'D:\V33_Runtime\venv\Scripts\python.exe'
& $py -m pytest tests/test_reference_trade_integration.py tests/test_reference_continuity.py tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py tests/test_d13_options_exposure.py tests/test_phase5_parity.py -q -p no:cacheprovider
& $py -m pytest tests/ -q -p no:cacheprovider
& $py -m ruff check replay/reference_trades.py tools/phase5_capture.py tests/test_reference_trade_integration.py --select F --output-format concise
git diff --check
```

Validation results: user checkpoint **570 passed, 8 warnings, 6 subtests, 0 failures,
0 errors in 34.25 s**. Agent collection **570 identities**; focused post-change run
**173 passed, 6 subtests in 15.95 s**, 0 failed. Ruff F checks and whitespace checks PASS.
Optional agent full-suite rerun: **INTERRUPTED / INCOMPLETE** after more than four
minutes without progress beyond approximately 139 cases. No failure was printed before
the stall; this is not a passing full-suite result. The agent stopped only its own test
process. The previous user-verified 570-test result remains historical checkpoint evidence;
post-change acceptance here is limited to the completed 173-case focused suite.

## Acceptance, provenance and tools

**Phase 5 BLOCKED / INSUFFICIENT_DATA.** Recovered real-capture reports describe four
reference rows ahead of raw receipt by up to 26 ms; Deribit chain venue timestamps absent;
concurrent OI/funding diagnostic evidence insufficient for full institutional acceptance.
Missing historical receipt times remain unknown. No timestamps were shifted, no missing
channel defaulted valid, and no fixture was promoted to real market evidence.

| Input | Provenance | Use this task |
|---|---|---|
| Git baseline/checkpoint and recovered patch files | Local source/evidence | Test identity comparison |
| Recovered capture reports | Historical real-market claims with limitations | Blocker handoff only; captures not revalidated |
| Path, PIT, parity and Greek fixtures | UNIT_TEST_ONLY | Regression behavior; no market-performance claim |

| Tool | Actual use / reason skipped |
|---|---|
| Git, Python AST, pytest collection | Baseline symbols/decorators and exact collected IDs |
| pytest/Hypothesis, Polars/Pandera through adapter | Focused fixture I/O, PIT, continuity, safety and parity behavior |
| Ruff F, Git diff checks, local staged scan | Static validation and review |
| Graft | INDEX read; CLI unavailable, replay/reference coverage absent; source/tests fallback |
| Codebase-memory/Context7 | Not exposed; no install or redundant tool inventory |
| CodeRabbit/network collectors/ML tooling | Skipped: external upload or outside bounded handoff |

No dependencies installed, backups modified, live orders, deployment, push or main merge.

## Security and GitHub checkpoint

Only the seven listed source/test/document/evidence paths belong in the follow-up commit.
Pre-existing untracked `backtesting/data/` stays untouched and unstaged. Raw sessions,
credentials, old Codex home and large data artifacts are excluded. Staged path and
credential-pattern review results are recorded below before commit. This is a bounded
local scan, not a claim that the entire historical repository is credential-free.

Staged review: **PASS**, exactly seven expected paths, no credential-pattern findings,
no raw-data/backup paths and no blob over 1 MiB; staged `git diff --check` PASS. Scanner
checked private-key headers, GitHub token formats, AWS key IDs and long literal credential
assignments without printing matched values. The identity JSON is 67,393 bytes, source
metadata and node IDs only. Four new maintenance tests account for the post-change
collection increase; they do not resolve the unknown historical D-13 case.

After local review, create the follow-up commit on the existing recovery branch. User
approval of the final diff and security review is required before any push. Approved plan:
verify remote URL, push only `recovery/phase5-consolidation-20261112`, then prepare a
reviewable PR with tests, reconstruction limitations and Phase 5 blockers. Never force-push
or merge/overwrite main as part of this handoff.

Next exact Phase 5 task: specify and validate clock/freshness semantics while preserving
raw clocks; verify Deribit venue/response timestamps and IV units; integrate concurrent
same-venue OI/funding with actual availability; prove fresh all-pillar PIT overlap before
any longer PAPER acceptance assessment. Phase 6/7 work remains outside this task.
