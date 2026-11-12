# NEXT SESSION

**2026-11-12 Checkpoint 1 ? Full-Repo Regression Triage & Baseline Fixes (TASK 1 COMPLETE):**
- **Tool verification (`D:\V33_Runtime\venv\Scripts\python.exe`):**
  - `Codebase-Memory MCP`, `Context7 MCP`, `Hyperresearch / gptr-mcp`, `Caveman / cavecrew-reviewer`, `Agency-Agents`, `Architecture Visualization`: `NOT AVAILABLE` in this Codex session (`list_mcp_resources` / `list_mcp_resource_templates` empty; CLIs absent on PATH). Used verified repo handoff files, `graft/INDEX.md` + `rg`/AST call-site tracing, local package docs/source, ECC/Karpathy minimal-diff rules (`FILES_ONLY`), and structured local review. `CodeRabbit`: `PRESENT ONLY` (external upload not invoked). `Ruflo`: `EXCLUDED`.
  - Quant/runtime tools: `DuckDB 1.5.6`, `Polars 2.1.0`, `PyArrow 25.0.1`, `Pandera 0.34.1`, `BLAKE3 1.0.11`, `SHA-256`, `pytest 9.1.1`, `Ruff`, `mypy`, `Hypothesis 6.170.14`, `HftBacktest 2.4.4`, `NautilusTrader 1.231.0`, `statsmodels 0.15.0`, `SciPy 1.18.1`, `scikit-learn 1.9.1`, `hmmlearn 0.3.3`, `ruptures 1.1.10`, `River 0.26.1` (`INTEGRATED` / `TESTED`); `DVC 3.67.1` (`PRESENT ONLY`, Python import works, CLI not on PATH); Phase 7 gated packages (`LightGBM 4.7.0`, `MLflow 3.17.2`, `Optuna 5.0.0`, `SHAP 0.54.1`, `MAPIE 1.6.0`) `PRESENT ONLY` / gated.
- **Full-suite failure triage (new vs pre-existing):**
  - **New regressions from Phase 2 / Phase 4 changes:** **0** (`tests/` passed `632 passed, 0 failed` in 53.62s; `reference_phase11_gpt56/` passed `20 passed, 0 failed`).
  - **Pre-existing baseline issues exposed by bare `python -m pytest`:**
    1. Collection `import file mismatch` because root lacked `pytest.ini` and recursed into archived `recovery_checkpoints/codex_phase5_score_20261110/tests/test_phase5_parity.py`. Fixed by adding `pytest.ini` (`testpaths = tests storage/tests reference_phase11_gpt56`, `norecursedirs = recovery_checkpoints backup_task1 tmp tmp_* ...`).
    2. Windows lock no-op/handle leak in `storage/shard_writer.py::WriterLease` causing `storage/tests/test_microbatch.py::MicrobatchTests::test_writer_lease_rejects_second_process_owner` (`1 failed, 1 teardown WinError 32`): `WriterLease` previously caught `ImportError` on `fcntl` and passed silently on Windows. Fixed by adding `msvcrt.locking` (`LK_NBLCK` / `LK_UNLCK` on byte 0) and closing `_fh` on lock contention?strengthening single-writer safety on Windows without touching locked Phase 2/4/5 gates.
- **Post-fix full verification:** `D:\V33_Runtime\venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --basetemp D:\V33_Algo_Final\tmp_codex_20261112\pt_all` -> **668 passed, 0 failed, 8 warnings, 6 subtests passed in 40.32s**. `ruff check --no-cache --select F,E9,W` on all modified/new files: **PASS (0 errors)**; repo-wide `E9,F63,F7,F82`: **PASS (0 errors)** (legacy untouched modules still carry 132 historical `F401/F841/F541` warnings and 5,198 all-rule style notices; not mass-reformatted).
- **Immediate next step (TASK 2):** Query cataloged `E:` (strictly read-only) and `D:` archives for overlapping 3-pillar PIT windows with genuine `event_timestamp_utc` + observed `receive_timestamp_utc`, codify Pandera contracts for Delta liquidations / execution ack-fill-reject / contract multiplier & mark-IV + `proxy_only=true` / `live_signal_allowed=false` enforcement on `D:`, and write `data/reports/data_gap_summary.csv` and `data/manifests/source_manifest.json` (SHA-256 + BLAKE3).

**2026-11-12 Phase2 continuation (post-interruption) - VC11 option identity PIT join:**
Interrupted-session tree preserved; prior 237-test regression re-verified PASS (14.55s). Root cause of
the apparent stall: project `tmp/` is no longer writable by this sandbox identity (ACL from an earlier
session); use `TEMP/TMP/V33_TEST_TMP/V33_RUNTIME_TMP/HYPOTHESIS_STORAGE_DIRECTORY=D:\V33_Algo_Final\tmp_codex_20261112`
plus `--basetemp D:\V33_Algo_Final\tmp_codex_20261112\pt`; Ruff needs `--no-cache`.
Fix: `storage/phase2/pit.py::join_option_instruments` now joins only same-venue, non-INVALID specs
received at/before the observation receipt (latest eligible wins), records spec receipt/row id, flags
`INSTRUMENT_SPEC_NOT_YET_AVAILABLE`, `OPTION_IDENTITY_CONFLICT:<fields>` (no overwrite),
`OPTION_EXPIRED_AT_OBSERVATION`, and marks missing/incomplete/conflict/expired rows `INVALID`
(previously flag-only, last spec by symbol regardless of venue/time). New
`tests/test_phase2_option_identity.py`: 3 UNIT_TEST_ONLY + 1 saved REAL test (3 Deribit
BTC-13NOV26-84000-P tickers from `tmp/live_freshness_20261112/run2` joined to stored REAL spec
`E:\Crypto_Algo_Resources\data\phase2\normalized\deribit\instruments_options\date=2026-11-01\part-533e2a46ec61f386-1738rows.parquet`,
SHA-256 356f290d...090c = manifest; multiplier 1.0/strike 84000/put/BTC settle). Stored spec rows lack
row-level raw source_file (manifest-level lineage only). Relevant regression **241 passed, 0 failed,
14.14s**; Ruff F/W PASS. VC11 now PASS bounded for Deribit options identity only; Delta option
multiplier/mark-IV unit and full instrument-mapping acceptance remain PARTIAL. Phase2 PARTIAL,
Phase5 BLOCKED. No capture/install/orders/commit/push. Next: unchanged evidence dependencies
(verifiable event/receipt/publication lineage, timestamp-capable options chain, J2/J9 real data).

**2026-11-12 Phase2 implementation verified / acceptance still PARTIAL:**
`docs/PHASE2_IMPLEMENTATION_20261112.md`, newest `AI_HANDOFF_MASTER.md` checkpoint.
Final relevant regression **237 passed,0 failed,14.71s**; Ruff F/whitespace PASS.
Production fixes: raw receipts/decision clock (no implicit Date offset), verified JSONL
lineage, Delta regression quarantine, no liquidation receipt/envelope-as-event fallback,
PIT event age/missing-time/status gates, honest join-report status, receipt-ordered valid
L2 bootstrap/gap resets, required OI/funding/liquidation values (observed zero retained).
Saved REAL Delta3/Deribit perp3 integration and200row storage benchmark evidence in
`data/reports/phase2_{timestamp_integration,storage_benchmark}_20261112.json`.
Native Delta timestamp regresses1826ms; upstream/cache cause unresolved; row refused.
No raw timestamp repair, full suite, capture/download/install/orders/commit/push.
Earlier Phase4/IV/risk corrections and all existing work preserved. Phase5 BLOCKED.
**Next exact dependency:** verifiable original event/receipt/publication evidence and
timestamp-capable Deribit options input, then sustained mandatory PIT joins. J2 execution
and J9 liquidation real evidence unavailable; full instrument/clock acceptance incomplete.
Do not repeat ticker forensics, inventories or cosmetic571 test-count reconciliation.
Any additional acquisition/provider access needs a bounded scope; don't invent old clocks.

**Active Phase2 corrections2026-11-12:** implementation now authorized. Initial focused
timestamp-safety13 passed2.27s (includes saved REAL Delta capture). Regression quarantine,
liquidation missing-time preservation and PIT event-age/status checks implemented;
Phase2 integration running, not yet accepted. See AI_HANDOFF_MASTER newest checkpoint.
Old handoff-only/one-task restrictions below are historical. Phase2 PARTIAL/Phase5 BLOCKED.

**2026-11-12 provider-independent handoff COMPLETE:** read `docs/AI_HANDOFF_MASTER.md`
first alongside permanent rules. Verified branch `recovery/phase5-consolidation-20261112`,
HEAD `0e51568c21ba0c89164aa1b9c268ee1aab305f0c`; local origin tracking ref matches,
remote not fetched. Index empty; existing Phase4 loader/tests/reports/data remain uncommitted.
Handoff reconciles historical phase/test/tool claims, preserves uncertainties and gives
read-only resume commands. No tests/development/install/capture/commit/push this task.
Refresh handoff + NEXT_SESSION + progress after every meaningful task; save partial state
early, stop on exhaustion without model switching. No reliable credit warning exposed.
**Exact next task remains:** offline saved Delta REST ticker timestamp-regression forensics,
raw file/line-linked request/event/receipt table and evidence-backed or unresolved cause;
no clock replacement or new capture. See handoff acceptance criteria. Phase5 BLOCKED.

**2026-11-12 combined recursive resources/tool inventory — COMPLETE WITH LIMITS:**
`docs/V33_EXISTING_DATA_REUSE_MAP.md` and `docs/V33_FINAL_TOOL_INVENTORY.md`.
E: read-only recursive metadata: 110,896 files / 64 groups; six inaccessible test/cache
directories explicitly listed. Reused 447 bounded profiles across 17 venue/channel pairs;
341 symbol/channel groups, historical ranges and missing/future flags documented. Recovery
root303 files; current project CSV43,204 candle rows has no receipt clocks. Old CSV source
folder no longer exists; historical profiles are not claims of currently available files.
Current runtime51 package probes; developer MCPs unexposed in this Codex session. Old
Qoder connectivity does not transfer. E: ECC/CodeRabbit files survive; old D: tools/data
paths and MLflow artifact URIs are stale. No installation/reconnection or source/test change.
Ruflo excluded. All earlier uncommitted corrections/evidence preserved; no Git mutations.
**Phase5 BLOCKED / INSUFFICIENT_DATA.** No new real-market acceptance or repeated regression.

**ONE next bounded task (only when requested):** offline Delta REST ticker timestamp-
regression forensics using saved `tmp/live_freshness_20261112/run2` payloads and
`data/reports/live_freshness_20261112.json`. Tabulate each request/receipt/native timestamp,
symbol/product/endpoint/response sequence with raw file/line provenance; distinguish caching,
update semantics and unresolved causes. Compare L2/trades only under their own contracts.
Use current Python stdlib/Polars; preserve raw clocks and fail-closed disposition. No capture,
install, full tests or timestamp-policy change. Acceptance is a reproducible explanation or
explicit unresolved limitation, not Phase5 PASS. Do not redo four-row/IV/completed audits.

**2026-11-12 bounded LIVE read-only diagnostic COMPLETE / PARTIAL freshness:**
`docs/LIVE_FRESHNESS_DIAGNOSTIC_20261112.md`; compact evidence
`data/reports/live_freshness_20261112.json`; raw run `tmp/live_freshness_20261112/run2`.
UTC 12:21:36.479–12:21:52.234 (15.765 s). Existing public tape/L2 clients and normalizers
reused with RAW local receipt, no correction/clamp. Network-denied run1 preserved; approved
retry collected all three venues. Binance 2,499 trades/11 checked pages, newest age146–555ms;
Delta L2 56 rows age79–536ms, 0 reconnect/gap/checksum errors; Deribit ticker ages165–1805ms.
No 30-minute current-feed delay observed in this short sample. Funding age~4h21m is latest
settlement age (HTTP~390ms), not transport delay. Delta REST ticker age2.819–7.195s and one
timestamp regression remain; Deribit summary898/898 missing event time. Clock offsets and
wide conditional uncertainty intervals saved, none applied. **Phase 5 BLOCKED**.
Evidence integrity19/19 PASS. Production source/IV/raw-clock safety and uncommitted tests
hash-verified unchanged; no full tests, installs, private keys/orders, commit or push.
Next bounded task only if requested: Delta REST snapshot regression analysis from saved
raw data or clock/event-time acceptance contract; no automatic longer capture.

**2026-11-12 old ~30-minute lag investigation (no code change):**
`docs/OLD_30_MINUTE_LAG_INVESTIGATION_20261112.md` documents a concrete Deribit option
trade `459035924`: event 08:15:37.959Z, actual raw fetch 08:45:37.575Z on 2026-11-01.
Archived P2-16 collector intentionally fetched a six-hour window; HTTP RTT was 840 ms.
This is historical retrieval age, not proof of a 30-minute live transport delay. Literal
30-minute report entries describe capture duration. A distinct recalled live incident
could not be uniquely identified; current live latency NOT VERIFIED (no capture).
Existing archive/live freshness + ticker/tape separation tests: **6 passed, 2.99 s**.
Exact stored row stays STALE in live mode; archive mode retains age without stale flag;
timestamps preserved. No new correction justified, no TTL relaxation. All prior
uncommitted loader/IV/timestamp tests unchanged (hash checked), no staging/commit/push.
**Phase 5 BLOCKED.** Further delay work needs a dated incident with exchange/instrument
and actual event/receipt/decision clocks; do not retime archive records or repeat inventory.

**2026-11-12 Phase 4 RAW TIMESTAMP SAFETY:**
`docs/PHASE4_RAW_TIMESTAMP_SAFETY_20261112.md` records removed clamp, options receipt-as-
event and OI/funding event+1000 receipts. `tools/phase4_run.py` now refuses missing/future
clocks and independently checks linked raw JSONL payload hash, actual receipt metadata,
native event field, symbol and observation before constructing options/OI/funding events.
Original times/lineage preserved; no raw repair or root widening. Failures abort admission.
Offline real checks: 8,760 chain rows lack event times; stored OI/funding samples lack raw
file/checksum links. All REJECTED, no real replay run. **Phase 5 remains BLOCKED**.
Focused timestamp/IV/D-13/replay/D-14/D-16/safety/parity: **191 passed, 6 subtests,
12.40 s**; Ruff F/whitespace PASS. Full suite NOT RUN by instruction. Deribit IV conversion,
D-13 math and all risk gates unchanged. Changed loader/new timestamp tests; preserved
existing untracked IV tests, upgrading only their timestamp fixture and preservation checks.
No commit/stage/push; existing `backtesting/data/` untouched. Next bounded task, only if
requested: usable Deribit event-time semantics or independently linked actual OI/funding
receipt evidence. Never restore guessed clocks/lineage merely to make the runner execute.

**2026-11-12 D-13 IV contract:** `docs/D13_IV_UNIT_CONTRACT_20261112.md` traces native
payload→normalization→exposure. Proven Deribit percent/decimal mismatch fixed only at
`tools/phase4_run.py::load_events`: reuse `implied_vol_normalize(..., 'percent')`, preserve
native IV/unit in payload and label consumer IV decimal. Archive/normalizers unchanged;
D-13 direct callers still require decimal. Delta REST `quotes.mark_iv` formal unit remains
unresolved from official documentation; no Delta rescaling or inference by magnitude.
Focused D-13/IV/parity/D-14/D-16/safety **143 passed, 6 subtests, 27.48 s**; Ruff F and
diff whitespace checks PASS. Full suite NOT RUN by instruction. Real raw/Parquet examples
and official API/pricing references are in the report; no real-market acceptance claimed.
Changed source/test: `tools/phase4_run.py`, `features/options_exposure.py` (docstring only),
`tests/test_d13_iv_contract.py`; report and progress docs. No commit/push; prior work kept.
**Phase 5 BLOCKED**: clock/freshness, Deribit timestamp semantics and concurrent OI/funding
remain unresolved. Do not redo inventory/four-row extraction. Next bounded task only if
requested: Deribit timestamp contract or saved clock-domain/uncertainty contract; no capture.

**2026-11-12 four-row offline forensics COMPLETE (not Phase 5 acceptance):**
`docs/PHASE5_FOUR_ROW_CLOCK_FORENSICS_20261112.md` records raw line 3 aggregate IDs
3514883802–3514883805, all event `1794319892943` / receipt `1794319892917` (+26 ms),
raw/normalized hashes and exact provenance cross-checks. Reference worker applied zero
offset; separate live worker's +190 ms server-minus-local summary is diagnostic only.
The adapter rejects the whole file before interval filtering; no reference events admitted.
Clock-domain/sign semantics and per-response uncertainty remain unproven (align_table
subtracts offsets; do not pass server-minus-local +190 directly as a receive offset).
**Phase 5 remains BLOCKED.** No code/data changes, tests, capture, installs or downloads.
Do not repeat the inventory or four-row extraction. Next bounded task, if requested:
specify sign/domain, calibration validity interval and conservative uncertainty contract
from this evidence; retain rejection if not provable. No automatic implementation/capture.

**2026-11-12 pending-work inventory (documentation only):**
`docs/PENDING_PHASE_2_4_5_20261112.md` is the bounded Phase 2/4/5 open-item map.
No code/tests/data changed, no regression rerun. **Refined next smallest task:** offline
decision table explaining the four event-ahead-of-receipt reference rows (max 26 ms)
from existing evidence, with raw clocks and uncertainty preserved; trace
`replay/reference_trades.py::map_file`, `storage/phase2/clock.py::align_table`,
`storage/phase2/pit.py::pit_join`. Record missing/inaccessible evidence honestly.
Do not reuse legacy `tools/phase4_run.py` clamped event times or event+1,000 ms modeled
OI/funding receipts as observed availability. Then resolve Deribit timestamp/IV contracts,
then concurrent slow-reference loader, then assess a separately authorized synchronized
capture. Phase 5 remains BLOCKED; no live orders, downloads, merge or push.

## AUTHORITATIVE HANDOFF — 2026-11-12 recovery follow-up

**Project/runtime:** `D:\V33_Algo_Final` / `D:\V33_Runtime\venv\Scripts\python.exe`.
**Branch:** `recovery/phase5-consolidation-20261112`, source checkpoint `db1b118`.
Current-model authorization applies only to this bounded recovery. Permanent Argon policy
and original backups are unchanged. Historical sections below are retained, superseded
where they conflict with this checkpoint.

**Last task:** identity reconciliation and configurable scratch directory. Restored D-13,
score parity, reference loader, pagination and continuity are CODE/UNIT; D-13 is explicitly
RECONSTRUCTED. Its original module/tests are unavailable; no byte-for-byte equivalence claim.
The 570 checkpoint identities retain all 512 baseline identities and every test function
named in recovered patches; additions are D-13 20, parity 6, continuity 13, reference 19.
Historical 571 cannot be fully reconciled: the missing original D-13 identity is UNKNOWN.
Do not add tests merely to reproduce the historical total.

**Validation:** user checkpoint **570 passed / 8 warnings / 6 subtests / 0 failures /
0 errors / 34.25 s**. Agent focused path/safety/D-13/parity suite **173 passed /
6 subtests / 15.95 s**. Optional post-change full run stalled and was stopped:
**INTERRUPTED / INCOMPLETE**, no passing result claimed. Seven-path staged security scan
PASS, no credential-pattern findings. Full result details and security review:
`docs/RECOVERY_FINAL_HANDOFF_20261112.md`; exact identity manifest:
`data/reports/recovery_test_identity_20261112.json`.

**Changed paths this follow-up:** `replay/reference_trades.py`, `tools/phase5_capture.py`,
`tests/test_reference_trade_integration.py`, these two progress documents,
`docs/RECOVERY_FINAL_HANDOFF_20261112.md`, `data/reports/recovery_test_identity_20261112.json`.

**Scratch configuration:** set `V33_RUNTIME_TMP` to an absolute path inside the existing
project/resource roots, e.g. `D:\V33_Algo_Final\tmp\runtime`. Default is project `tmp`;
directory is created on use. Worker TEMP/TMP inherit it along with PAPER guards. Capture
output still requires a NEW directory under the existing resource root and 10..900 seconds.
This setting does not relocate the data lake or change provenance authorization.

**Phase 5 remains BLOCKED / INSUFFICIENT_DATA. Next exact bounded task:** read
`docs/PHASE5_REFERENCE_CONTINUITY_REPORT.md`,
`docs/PHASE5_REFERENCE_TRADE_INTEGRATION_REPORT.md`,
`docs/D13_GREEKS_INTEGRATION_REPORT.md` and the final recovery handoff. Investigate the
26 ms event-ahead-of-receipt discrepancy using measured clocks and an explicit freshness
contract; preserve raw event and receipt timestamps. Establish Deribit venue-event versus
response timestamp semantics (and decimal-vs-percent IV contract), then wire and validate
concurrent same-venue OI/funding with original availability times and all-pillar PIT guards.
Absent receipt evidence stays absent; retrospective retrieval does not restore old availability.
Only after these gates pass may a longer PAPER acceptance run be assessed.

**Do not repeat/expand:** no count chasing, backup overwrite, gate relaxation, synthetic
market evidence, live orders, Phase 6 rewiring, ML, deployment or main merge. D-14 and D-16
must remain intact. Untracked `backtesting/data/` is preserved outside the commit. Review
the local follow-up diff and security report before separately authorizing recovery-branch
push to `https://github.com/Vishal-Sadhu/Institutional-Crypto-Algo-V33.git`; never force-push.

**Saved:** 2026-10-24T11:07+05:30; tool-connection update 2026-10-25T13:59+05:30; bounded PIT fix 2026-10-25T14:35+05:30; Phase 1 evidence verification 2026-10-25; ECC/Ruflo tool readiness 2026-10-28; P2-08 fix 2026-10-29; Phase 2 join/dataset reconciliation 2026-10-31; P2-10 candle pagination + archive freshness 2026-10-31; P2-11 roadmap tool registry 2026-10-31; P2-12 20-second live freshness/dedupe smoke 2026-10-31; P2-13 Delta L2 WebSocket capture 2026-11-01; P2-14 deterministic historical L2 replay 2026-11-01; P2-15 bounded market-data acquisition 2026-11-01; P2-16 fast clock alignment + data gaps 2026-11-01; P2-17 direct online verification 2026-11-01; Phase 1B toolchain + baseline fixes + NO_TRADE diagnosis 2026-11-03; Phase 3 feature, mathematical & label validation + 3-pillar wiring 2026-11-05; Phase 4 deterministic replay, execution simulator + HftBacktest/NautilusTrader/Numba cross-checks 2026-11-06; Phase 5 Live PAPER vs Replay parity 2026-11-07; Phase 6 executed on real data 2026-11-10
**Checkpoint:** **PHASE 6 COMPLETE — PHASE 2 STILL PARTIAL** (Phase 6 completed 2026-11-09, executed 2026-11-10 — real-data walk-forward + 30/90-day accumulation over the stored Deribit 43,204 / Delta 43,500 / Binance 18,720 bars with `DECISION_STRIDE=15`: 4 purged chronological folds (train 20,158 / val 10,078 / test 2,880 bars; purge 62,000 ms; embargo 0; 2+2 purged per fold, 16 total) → 11,520 test decisions, 170 trades, net −179.426 USD, trade-weighted expectancy −1.055447; 30-day continuous window 30.0028 d → 2,881 decisions / 13 trades / expectancy −1.205934 / max DD −15.677 / Sharpe −30.646 / Sortino −16.454 / fill 1.0 / impl. shortfall 5.781 bps / stale-block 0.001388; 90-day gate reported as a MEASURED SHORTFALL (available 30.0021 d, shortfall 59.9979 d, `satisfied=False`, window NOT fabricated); PBO (CSCV 12 trials × 10 blocks, 252 splits) 0.000000 and DSR 0.000000 over 12 declared trials (observed SR −1.604063 vs expected max SR₀ 1.664811 → not significant after deflation); 8 regimes: `volatility_regime` 4 real states + 8 drift points (ADWIN 6 + PELT 2), `data_quality_regime` 2 states, score stream ADWIN 8, REAL Delta L2 microstructure 268 snapshots (224 `MICRO_BID_SKEW` / 44 `MICRO_ASK_SKEW`, 2 OBI ADWIN points), and 6 regimes `UNKNOWN` by design because the primary 1m series carries none of their inputs (reported, never invented); checklist **11/11 PASS** with per-item evidence; promotion **`NOT_PROMOTED`** (negative expectancy after costs + DSR gate not passed); MLflow `file:///D:/Crypto_Algo_Resources/mlflow` experiment `phase6_walk_forward`; `pytest tests/test_phase6_walk_forward.py -q` → **47 passed** (full suite not re-run this pass; last recorded 474 passed / 0 failed); 3 non-blocking reporting defects recorded in `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md` §10; no live bot, orders, LIVE, gate loosening, bulk download or commit. Phase 5 completed 2026-11-07 — Live PAPER vs Replay parity: two independently orchestrated pipelines (Phase 4 batch `ReplayEngine` vs streaming `PaperSession` + production `PaperJournal` CSV round-trip) over the same canonical event stream; all 7 parity levels exact (120/120 matched, blake3 hash-equal, 0 mismatches, 0 missing); journal round-trip lossless (720 comparisons, 0 missing/extra); 17 DIFF classes (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE` three-pillar) declared/reachable, unknown field raises; 8/8 injected divergence probes root at the lowest level (causal ordering raw→state→feature→score→gate→decision→execution) + river ADWIN clustering; Prometheus 7 families + valid Grafana dashboard; NTP MEASURED (offset 36.324 ms, MAD 0.079) with per-feed drift on 2/4 feeds and every unmeasured feed justified; WS reconnect/sequence-gap/L2-warmup detector verified by a synthetic probe; DuckDB 4 joins (Phase 4 temporal overlap 0 — no overlap, not fabricated); historical 712,378-row PAPER journal diagnosed (all NO_TRADE, first divergence `DELTA_STALE` at 2026-09-13T07:12:21Z, counterfactual ceiling 81.7123 promotes none to TRADE, 1 corrupt row accounted); bounded Caveman review performed DIRECTLY in-thread (no subagent) — NO critical/major defect; 9/9 checklist PASS; full suite **427 passed / 0 failed**; evidence `data/reports/phase5_live_paper_vs_replay_parity_20261107.txt`, `docs/PHASE5_COMPLETE_SUMMARY_REPORT.md`; no live bot, orders, LIVE, production acquisition, gate loosening, bulk download or commit. Phase 4 completed 2026-11-06 — custom deterministic replay engine over the bounded 10-minute capture (36,117 events → 14,349 feed events → 120 decisions, 0 TRADE / 120 NO_TRADE); ledger hash `a5d064efdfb1f47a…` identical for run 1, run 2, a permuted-input run and a second process; 12/12 replay invariants including zero look-ahead, order independence, windowed session resets with a 90 s-gap probe and post-reset `FEATURE_WARMUP_INCOMPLETE`; 44-column decision ledger (`distance_to_trigger_json`, `sim_*`, separate Deribit/Binance reference and Delta trigger states); complete execution simulator with the three micro-gates inside `execution_gate` and 10 shortfall fields; hftbacktest FILLED qty 1.0, NautilusTrader PnL identity residual 0.0, numba OFI bit-identical on 2,000 rows; advisory-only AI root-cause ranking (3 terminal reasons, 3 clusters, median shortfall 80.00, median trigger distance 0.03 bps); full suite **354 passed / 0 failed**; evidence `data/reports/phase4_replay_and_execution_validation_20261106.txt`; no live bot, orders, LIVE, production acquisition, gate loosening or commit. Phase 3 history: Phase 3 completed 2026-11-05 — 17-field Pandera feature contract 14/14 validated with warmup quarantine `FEATURE_WARMUP_INCOMPLETE`; 6/6 dual-path math checks with Greeks finite-difference PASS; six feature audits 6/6 each + regime PASS (3 states / 3 changepoints); 23 PIT triple-barrier labels on 11 fields, 16/7 purged split with 0 crossing; validation checklist 11/11; 15/15 annotated chart views (offline HTML + PNG); 3-pillar wiring Deribit + Binance → Delta with reference-only execution refused and five channels unfrozen; scorer reachability 7/7; full suite **248 passed / 0 failed**; evidence `data/reports/phase3_feature_and_label_validation_20261103.txt`; no live bot, orders, LIVE, production acquisition, gate/threshold change or commit. Phase 2 partial history: safe pause; P2-08 negative size/OI quarantine fixed 2026-10-29; nine mandatory joins reconciled 2026-10-31; P2-10 historical candle pagination and archive freshness fixed and smoke-verified 2026-10-31 — 14-day smoke reached 40,320 Delta / 40,322 Deribit rows with `stale_rows = 0`; P2-12 20-second live smoke PASS 2026-10-31 — live freshness gate fired on 65 genuinely stale trades, ticker 28 repeats dropped / trades 500 prints → 157 unique, 3 live PIT joins leakage 0; P2-13 Delta `ob_updates` L2 capture implemented and smoke-verified 2026-11-01 — 20 s / 148 raw frames / 147 rows, 0 sequence gaps, 0 checksum mismatches, 0 reconnects; P2-14 deterministic replay of the captured raw L2 integrated 2026-11-01 — 147/147 rows reconstructed, independent full-depth digests match, output byte-identical across two runs; P2-15 bounded acquisition 2026-11-01 — 30 min L2 (12,111 rows, 0 gaps/checksum/crossed/reconnects, deterministic replay) + 27.5 min concurrent live capture (4,597 Delta trades, 729 tickers, 23,380 Delta / 49,616 Deribit option rows), 14-day Binance and Bybit OI 8,064 rows each, 6 h Deribit trades 48,186 rows with contiguous sequences; joins 3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING, J1 availability 4,367/4,367 in overlap but ~2.5 s Delta WS clock skew blocks the venue-event guard; no downloads or background jobs running; P2-16 clock alignment 2026-11-01 — the ~2.5 s Delta L2 skew was **our receive clock**, calibrated from Delta's HTTP `Date` (−2,908 ms, MAD 1,005); a millisecond multi-venue body-time consensus (+86 ms, MAD 29) puts the same feed at −177 ms (MAD 2) and independent trade-vs-book price consistency peaks at δ=+300 ms (BTC 91.5 %) / +900 ms (ETH 87.7 %); joins re-measured as **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING** with J1 upgraded to VERIFIED (2,163/2,163 joined, 0 leakage, ≤624 ms) and J6 downgraded to PARTIAL (option chains carry no event time); 1,243 Deribit option trades acquired with full trade_id/sequence/IV; J9 still MISSING because Delta has no endpoint, Binance WS is silently blocked from this host, and Bybit `liquidation.*` is retired); P2-17 direct online verification 2026-11-01 — bounded public-endpoint streaming (90 s capture + REST history, no bulk downloads), per-feed alignment persisted on the row, and all nine joins executed deterministically: **5 VERIFIED (bounded live) / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE** (J1/J3/J4/J5/J7 VERIFIED; J6 no venue event time on option chains, J8 publication only interval-end `PROXY_ONLY`; J2 no Delta execution endpoint, J9 no usable liquidation feed); 23 new tests, full suite 145 passed / 6 pre-existing failures, 0 regressions); Phase 1B 2026-11-03 — roadmap + Institutional AI/Quant toolchain installed and import-verified in `D-venv` (polars 2.1.0, scipy 1.18.1, statsmodels 0.15.0, hypothesis 6.170.14, websockets 17.4, blake3 1.0.11, dvc 3.67.1, shap 0.54.1, mapie 1.6.0, hmmlearn 0.3.3, ruptures 1.1.10, scikit-learn 1.9.1, river 0.26.1, lightgbm 4.7.0, optuna 5.0.0, mlflow 3.17.2); six pre-existing baseline failures fixed at root cause (freshness separation, bearish conviction mirroring, neutral confirmation denominator, missing `_change_direction`) — full suite **151 passed / 0 failed**; empirical `NO_TRADE` diagnosis over 712,377 stored decisions — 30.81 % data stale, 59.90 % score failure, 9.25 % kill switch, 0.04 % feature invalid; max score 74.54 never reached WATCH 75, median 30.80 points below WATCH, 716 rows within 5 points; Deribit reference 99.43 % vs Delta trigger 100 %; evidence `data/reports/phase1b_no_trade_and_baseline_fix_20261101.txt`; **Phase 1 — evidence-verified with documented limitations** (15/21 requirements and 44/51 mandatory channels VERIFIED; Phase 2 analytics entry gate not met)
**Git:** HEAD `bb75dc2` (master). No commit created for Phase 1, Phase 2, Phase 3, Phase 4 or Phase 5.
**Roadmap:** `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx`
**Roadmap SHA-256:** `1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6`

---

## 2026-11-11 (maintenance) — PERMANENT RULES WIRED · TOOL INVENTORY · CHECKPOINT **BLOCKED**

**LAST COMPLETED TASK:** permanent-rules integration + full roadmap/add-on tool audit + documentation.
Checkpoint backup **could not be created** (environment refused `mkdir`/`tar`/writes to `D:`).

**Verified baseline accepted (user-executed):** focused D-14/D-16 + execution-safety **38 PASSED**;
full suite **512 PASSED / 0 failed / 8 warnings**. Regression evidence only — real-market
integration of the Binance/Bybit reference tape is **NOT VERIFIED**.

| Section | Content |
|---|---|
| EXACT MODIFIED FILES | `AGENTS.md`, `PERCH.md` (permanent-rules pointers; Gates 1–4 preserved); `docs/TOOL_AND_CHECKPOINT_AUDIT_20261111.md` (**NEW**); `docs/TOOL_REGISTRY.md` (§5); `docs/TOOL_CAPABILITIES.md` (2026-11-11 section); `docs/MASTER_PROGRESS_SUMMARY.md` (§4A/4B/9); `docs/NEXT_SESSION.md`. **No production source, test or config changed.** |
| TESTS EXECUTED | **NONE by the agent** (python/pytest/py_compile refused). Accepted user evidence: 38 focused PASS, 512 full PASS, 8 warnings. |
| PERMANENT RULES | `docs/V33_AGENT_PERMANENT_RULES.md` exists (111 lines, not duplicated). Referenced from `AGENTS.md` header with the 8 mandatory obligations, and from `PERCH.md` as `GATE 0` (placed before Gate 1). |
| TOOL INVENTORY | Full matrices in the audit doc: roadmap A (developer/agent), B (data), C (quant/backtest), D (ML add-ons), plus the add-on coverage matrix and the Data Provenance Matrix. |
| DEEP AI CODE AVAILABILITY | Shell read-only **works**; Python/pytest/py_compile **BLOCKED**; `mkdir`/`tar`/writes to `D:` **BLOCKED**; Graft **CLI works**, Graft MCP / codebase-memory / Context7 **not exposed**; ECC patterns present; CodeRabbit present but **not used** (external upload). |
| NOT-INTEGRATED (deliberate) | Optuna, DVC, SHAP, MAPIE (Phase 7/8); hmmlearn implemented-but-unconsumed; LightGBM only in legacy `datasets/_phase_ml_*.py`. **PyTorch NOT_FOUND** (do not install). Evidently 0.7.23 CONFIGURED_NOT_CALLABLE under pandas 3.1. |
| CHECKPOINT | **BLOCKED** — `mkdir -p D:/Crypto_Algo_Resources/backups/…` refused (×2), `mkdir D:/…/tmp/ckpt_test` refused, `write` to `D:` refused, `ls D:/…/backups` → “No such file or directory”. No backup/manifest/checksum exists and none is claimed. Manual PowerShell in `docs/TOOL_AND_CHECKPOINT_AUDIT_20261111.md` §6. |
| CURRENT BLOCKERS | (1) agent execution refused; (2) checkpoint blocked; (3) no Binance/Bybit trade tape; (4) ~600 s full-pillar overlap; (5) `pit_adapter` unconsumed (D-01…D-05); (6) D-13 open. |
| NEXT EXACT TASK | **D-13 — GEX/Vanna/Charm institutional integration** (data contracts + phase gates apply). |
| FILES TO READ NEXT | `docs/V33_AGENT_PERMANENT_RULES.md`; `docs/TOOL_AND_CHECKPOINT_AUDIT_20261111.md`; `replay/engine.py:520-522, 731, 759, 892, 1044`; `analytics/dealer_gex.py:240, 349, 929, 948`; `scoring/institutional_scorer.py:66, 371`. |
| DO NOT REPEAT | Do not re-run the tool inventory or re-derive the Deep-AI-Code availability finding; do not re-verify Phase 0–5 status; do not rebuild Graft; do not retry the checkpoint without operator action. |
| GIT STATUS | HEAD `bb75dc2`; **no commit since 2026-10-18**; 20 tracked files modified, ~120 untracked entries incl. `walkforward/`, `replay/`, `parity/`, `features/`, `storage/phase2/`, all Phase-6 tools/tests and `docs/PHASE6_*`. **No `git checkout` recovery path.** |

---

## 2026-11-11 (newest) — D-16 PRODUCTION DEFECT FOUND & FIXED: stale reference could authorise a trade

**Test run:** `37 passed / 1 failed`. Failure: `InvalidReferenceTests::test_stale_reference_fails_closed`
expected `FEATURE_INVALID:oi_funding`, observed **`TRADE_CONFIRMED`**.

**Root cause — the ENGINE was wrong this time (D-16).** `replay/engine.py` `tradable` required
`options_valid` (Deribit) and `delta_fresh` (Delta) but **not** `all_five_valid`, so a stale/invalid
Binance/Bybit reference pillar was silently scored as neutral `50.0` and could still authorise a
trade (ARCH-04 / DEC-017 violation). Additionally, `if final_decision == TRADE: primary, secondary
= TRADE_CONFIRMED, tuple()` **discarded the failure list**, which is why the ledger showed only
`TRADE_CONFIRMED` and never `FEATURE_INVALID:oi_funding`. Fixture was correct: OI/funding sit
outside `max(oi_max_age_ms, funding_max_age_ms)=500 ms` at every steady decision.
Full detail: `docs/D14_TEST_FAILURE_ROOT_CAUSE.md` §11-§16.

| Section | Content |
|---|---|
| EXACT MODIFIED FILES | `replay/engine.py` (**production**: `and all_five_valid` in `tradable`); `tests/test_phase4_venue_role.py` (added "stale reference must never trade" assertion); `docs/D14_TEST_FAILURE_ROOT_CAUSE.md`; `docs/MASTER_PROGRESS_SUMMARY.md`; `docs/NEXT_SESSION.md`. |
| TESTS EXECUTED | **NONE this session** (pytest/py_compile refused). Last executed (user): 37 PASS / 1 FAIL. |
| PASS / FAIL / NOT_RUN | Post-fix suite **NOT_RUN**. Manual commands in `docs/D14_TEST_FAILURE_ROOT_CAUSE.md` §15. |
| SAFETY OF THE FIX | Only **narrows** authorisation (`all_five_valid` already computed at `:494`); no threshold, freshness rule, warm-up rule, score, component or kill switch changed. |
| VERIFIED FINDINGS | OI/funding rows at `BASE` are genuinely outside the slow window at steady decisions (`engine.py:350`); `perp_reference_features(funding_rows=[], oi_rows=[])` → `oi_funding INVALID (MISSING_FUNDING_OR_OI)`; stale reference now blocks via `all_five_valid` and the reason survives into `primary_reason`. |
| NOT VERIFIED | All test execution; Phase 4/5 regression after the `tradable` change (impact argued in §14: 120 decisions / 0 TRADE unchanged). |
| CURRENT BLOCKERS | command execution refused; no reference-venue trade tape; ~600 s full-pillar overlap; `pit_adapter` unconsumed. |
| NEXT EXACT TASK | **D-13 — GEX/Vanna/Charm institutional integration** (`_chain_gex` `:731` / `_chain_greek` `:759` compute + record; `_score()` discards → hardcoded 50.0). |
| DO NOT REPEAT | Do not re-diagnose this failure; do not remove `all_five_valid`; do not treat `TRADE_CONFIRMED` as evidence of valid features. |
| GIT STATUS | HEAD `bb75dc2`, no commit since 2026-10-18; `replay/engine.py` and the D-14 test file are **untracked** — no `git checkout` recovery path. |

---

## 2026-11-11 (newest-1) — D-14 TEST FAILURE ROOT-CAUSED & REPAIRED (test-only)

**Root cause:** `_reasons()` unioned reasons across the **whole** ledger including the cold-start
warm-up window, and `replay/engine.py:555-558` emits **`WARMUP_INCOMPLETE` under the same
`FEATURE_INVALID:{name}` label**. The engine's cold start is itself a session reset
(`:223-227`), so the first decisions are always quarantined (`features/contracts.py:267-270`).
The assertion was structurally unsatisfiable; **production was correct and untouched**.
Full report: `docs/D14_TEST_FAILURE_ROOT_CAUSE.md`.

| Section | Content |
|---|---|
| EXACT MODIFIED FILES | `tests/test_phase4_venue_role.py` (test-only: `WARMUP_MS`, `_decision_stamps`, `_steady_mask`, `_reason_union`, `_steady_reasons`, +`ColdStartWarmupTests`); `docs/D14_TEST_FAILURE_ROOT_CAUSE.md` (**NEW**); `docs/MASTER_PROGRESS_SUMMARY.md`; `docs/NEXT_SESSION.md`. **Zero production files changed.** |
| TESTS EXECUTED | **NONE this session** (execution refused). Last executed (user): 33 PASS / 2 FAIL. |
| PASS / FAIL / NOT_RUN | Repaired suite **NOT_RUN**. Expected 0 failures; must be verified with the commands in `docs/D14_TEST_FAILURE_ROOT_CAUSE.md` §6. |
| VERIFIED FINDINGS | Reference trades reach `perp_reference_features` correctly (`venue in (binance,bybit)`, `aggressor=BUY`, `size=2.0`, `receive = event+1 ms`); `cvd_from_trades` → VALID; `order_flow` → VALID; the only source of the label is warm-up. Strict-vs-steady window already proven by fixture arithmetic (`steady` starts at `min(stamps) + 3000`). |
| D-14 THEOREM HELD | With **no** binance/bybit tape and Delta trades present, steady-state `order_flow` is `INVALID` — Delta never satisfies the reference. |
| NOT VERIFIED | All test execution; integration/real-data behaviour; that steady-state gates are all `PASS` (intentionally not asserted, since unexecuted). |
| CURRENT BLOCKERS | command execution refused; no reference-venue trade tape; ~600 s full-pillar overlap; `pit_adapter` unconsumed. |
| NEXT EXACT TASK | **D-13 — GEX/Vanna/Charm institutional integration audit** (`_chain_gex` `:731` / `_chain_greek` `:759` compute and record the values; `_score()` `:892` discards them and hardcodes 50.0). |
| DO NOT REPEAT | Do not re-diagnose these two failures; do not "fix" warm-up quarantine in the engine; do not re-verify Phase 0–5 status; do not rebuild Graft. |
| GIT STATUS | HEAD `bb75dc2`, no commit since 2026-10-18; `tests/test_phase4_venue_role.py` untracked. |

---

## 2026-11-11 (latest) — API/EXECUTION SAFETY POLICY RECORDED + ENFORCEMENT TESTS WRITTEN

**Policy in force:** `docs/API_AND_EXECUTION_SAFETY_POLICY.md`. Live **market-data** collection
(Delta/Deribit/Binance/Bybit public or read-only) stays enabled; real order placement /
modification / cancellation / position changes are prohibited in development/testing.

| Section | Content |
|---|---|
| EXACT MODIFIED FILES | `docs/API_AND_EXECUTION_SAFETY_POLICY.md` (**NEW**); `tests/test_execution_safety_policy.py` (**NEW**, 17 tests); `docs/NEXT_SESSION.md` (this section). **No production source modified.** |
| TESTS EXECUTED | **NONE** — command reviewer still refuses every `python`/`pytest`/`py_compile` call. New suite status: `NOT_RUN`. |
| VERIFIED (static) | PAPER default (`parse_mode("")`, `config.yaml:88-90`); `assert_exchange_order_allowed(PAPER) → ExecutionModeError`; `_install_order_guard` **wraps** ccxt `create_order` (`delta_adapter.py:556-581`) so a bypass is impossible; `cancel_order` returns False in PAPER (`:1684-1688`); Deribit orders unconditionally blocked (`execution_mode.py:123-129`); options LIVE fails closed (`instrument_router.py:44-54`); LIVE needs `V32_LIVE_CONFIRM` + credentials + non-testnet (`:159-205`); TESTNET cannot bind production hosts; `V32_EMERGENCY_KILL`/kill-file blocks **every** mode; no `withdraw`/`transfer` in `adapters/`; `_execution_mode()` falls back to PAPER on any settings error (`delta_adapter.py:425-429`); market data **not** gated by mode (`paper_safety_invariants` message). |
| Kill switch state | `EMERGENCY_KILL` file **absent** ⇒ armed, not active. Orders are prevented by the **PAPER default**, not by the kill switch. |
| NOT VERIFIED | Runtime env values `V32_EXECUTION_MODE` / `V32_LIVE_CONFIRM` / `V32_EMERGENCY_KILL` (`.env` not opened — secrets); no live API permission probe (would need an authenticated call, which the policy forbids; execution disabled instead); new tests unexecuted. Manual PowerShell commands in policy §5. |
| Enforcement in tests | `tests/test_execution_safety_policy.py` uses a local fake exchange and **asserts `calls == 0`** — the mocked `create_order` is provably never reached in PAPER. `unittest.mock.patch.dict` isolates env; no network, no credentials. |
| CURRENT BLOCKERS | (1) command execution refused; (2) `walkforward/pit_adapter.py` unconsumed; (3) no reference-venue trade tape; (4) ~600 s full-pillar overlap. |
| NEXT EXACT TASK | **D-13 — GEX/Vanna/Charm institutional integration audit** (*computed then discarded*: `_chain_gex`/`_chain_greek` run at `replay/engine.py:520-522`, values land in the ledger, but `_score()` never passes them). |
| DO NOT REPEAT | Do not re-verify Phase 0–5 status, D-14/D-15 findings, execution-mode gating, or rebuild Graft. |

---

## 2026-11-11 (later) — D-14 VENUE-ROLE REGRESSION TESTS WRITTEN — execution BLOCKED (`NOT_RUN`)

**LAST COMPLETED TASK:** D-14 venue-role regression verification (tests authored, **not executed**).
Standing summary created/updated: `docs/MASTER_PROGRESS_SUMMARY.md`.

| Section | Content |
|---|---|
| EXACT MODIFIED FILES | `tests/test_phase4_venue_role.py` (**NEW**, 17 tests); `docs/MASTER_PROGRESS_SUMMARY.md` (**NEW**); `docs/NEXT_SESSION.md` (this section); `docs/PHASE6_STEP2B_REPAIR_REPORT.md` (unchanged). No production source touched. |
| TESTS EXECUTED | **NONE.** `pytest tests/test_phase4_venue_role.py -q`, `py_compile`, and even `python -V` were refused by the command reviewer (*"This action has too much or invalid context for automatic review"*). |
| PASS / FAIL / NOT_RUN | `NOT_RUN` for every command. Prior 2026-11-10 evidence accepted as **regression only**: 96 PASS (P4/P5 focused), 474 PASS / 0 FAIL (full suite), 2 SYNTAX PASS. |
| VERIFIED (by inspection) | D-14 fix present: `replay/engine.py` `perp_trades = ref_trades`. Reference selection filters `e.venue in ("binance","bybit")`. `perp_reference_features(trade_rows=[])` ⇒ `order_flow.status == INVALID`. `_perp_provenance` takes venue from `source_venue`, defaults `proxy_only=True` (fail-safe). Adapter rejects `reference_venue="delta"` via `PitAdapterError`. Ledger exposes `deribit_reference_state` / `binance_perp_reference_state` / `delta_trigger_state` / `feature_validity_gate` / `confirmation_state` for assertions. |
| **D-13 CORRECTION** | Prior audit said GEX was *not computed*. Precise finding: `replay/engine.py:731 _chain_gex` and `:759 _chain_greek` **do compute** `gex/gamma_flip/vanna/charm` and the values **are recorded** in the ledger row — but `_score(...)` does not pass them, so the shared scorer hardcodes `gex_score/vanna_score/charm_score=50.0` and `component_available["dealer_positioning"]=False`. Defect = **computed but discarded**, not absent. |
| D-15 STATUS | **INERT (confirmed).** `build_institutional_score` accepts `decision_ts`, but the only caller (`ReplayEngine._score`, `replay/engine.py:906`) does not pass it ⇒ the normaliser never runs and `InstitutionalScore.ts_ms` stays wall-clock. Cosmetic only: Phase 4 ledger hashes are stable (`ts_ms` excluded from hashing). Not refactored in this task, per scope. |
| CURRENT BLOCKERS | (1) command execution refused — no test can run; (2) no reference-venue **trade tape** stored ⇒ pillar-2 `order_flow`/`footprint` INVALID on real data; (3) only ~600 s full-pillar overlap; (4) `walkforward/pit_adapter.py` still unconsumed. |
| NEXT EXACT TASK | **D-13 — GEX/Vanna/Charm institutional integration audit** (identify exactly where the computed `gex/vanna/charm` are dropped and whether `DealerGEXEngine` can feed `ScoreInputs` without redesign). Do **not** start other phases. |
| FILES TO READ NEXT | `replay/engine.py:500-560` (where gex/vanna/charm are computed), `replay/engine.py:1044 build_institutional_score`, `analytics/dealer_gex.py:349 DealerGEXEngine`, `:240 DealerGEXResult`, `:929 VannaEngine`, `:948 CharmEngine`, `scoring/institutional_scorer.py:66 ScoreInputs`, `:371 compute`. |
| DO NOT REPEAT | Do not re-audit Phase 0–5 status; do not re-derive D-14/D-15 findings; do not rebuild the Graft graph; do not re-attempt to "prove" GEX is absent (it is computed, see above). |
| GIT STATUS / CHECKPOINT | HEAD `bb75dc2`; **no commit since 2026-10-18**; `tests/`, `walkforward/`, `replay/`, `parity/` untracked ⇒ **no `git checkout` recovery path**. Checkpoint risk is real; do not delete untracked work. |
| Manual verification commands (PowerShell) | `cd "E:\V33_Complete_Download\V 3.3"` then `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_phase4_venue_role.py -q` ; `... -m pytest tests/test_phase4_replay.py tests/test_phase5_parity.py -q` ; `... -m pytest tests/ -q` |

---

## 2026-11-11 — STEP 2B **PARTIALLY_REPAIRED** — command execution BLOCKED (test run NOT_RUN)

**Verdict: `PARTIALLY_REPAIRED`.** Report: `docs/PHASE6_STEP2B_REPAIR_REPORT.md`. Phase 6 is
**NOT** complete, **NOT** promoted, and the institutional kernel is **not yet wired**.

| Item | Result |
|---|---|
| Environment blocker | Every `python`/`pytest`/`py_compile` call was refused by the command reviewer (*"too much or invalid context for automatic review"*), reproduced with `python -c "print(1)"`. Tests, compile checks, the bounded diagnostic and MLflow were therefore **NOT_RUN**. Only file read/write and simple read-only shell builtins stayed usable. |
| D-14 (venue contamination) | **FIXED in code** — `replay/engine.py` `perp_trades = ref_trades` (Delta can no longer populate `GLOBAL_PERP_REFERENCE`); adapter additionally rejects any non-Binance/Bybit `reference_venue` and passes `trade_rows=[]` for pillar 2. Regression test **NOT WRITTEN**. |
| D-15 (wall-clock scorer stamp) | **FIXED at the boundary** — `build_institutional_score(..., decision_ts=)` overwrites `result.ts_ms` with market time; `InstitutionalScorer` mathematics untouched. |
| Single shared scorer | `ReplayEngine._score` is now a delegator to module-level `replay.engine.build_institutional_score` (one implementation of `ThreePillarState → ScoreInputs → InstitutionalScorer.compute`). No second scorer/strategy created. |
| `walkforward/pit_adapter.py` (NEW) | PIT translation only: `to_ms()` unit proof, `_book_rows`/`_trade_rows`/`_option_rows`/`_oi_rows`/`_funding_rows` renames, dedupe + `order_key` ordering, `PillarFeed.state_at()` calling only the five verified three-pillar builders, `complete_pillar_overlap()` gate, fail-closed `NO_PRICE_KNOWN_AT_DECISION`. **Not compiled/executed.** |
| `walkforward/engine.py` | **NOT CHANGED** — the kernel rewrite is behaviour-changing for the whole 474-test suite and could not be compiled or tested; applying it blind would risk the only working harness. Exact remaining steps are specified in the report §8. |
| `walkforward/runner.py`, `tools/phase6_run.py`, tests | **NOT CHANGED** (depend on engine wiring; four reporting defects still open) |
| D-13 GEX/Vanna/Charm | Unchanged neutral block, `component_available[...]=False`; verified connection path documented (`analytics.dealer_gex.py:349` → `DealerGEXResult.dealer_gex_score`, `VannaEngine:929`, `CharmEngine:948`); **deferred to Step 2C** by instruction. Scorer mathematics unchanged. |
| Institutional validation | `30_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA`; `90_DAY_INSTITUTIONAL_VALIDATION = INSUFFICIENT_DATA` (only 600 s of full-pillar overlap on 2026-11-01). **No institutional number produced.** |
| Preserved evidence | All 2026-11-10 Phase 6 outputs untouched and still labelled as the standalone kernel's; re-labelling to `STANDALONE_OHLCV_KERNEL_DIAGNOSTIC` is pending runner work. |
| Next action | Restore command execution → `py_compile` both changed files → run Phase 4/5 regression tests → write `TestVenueRoleInvariant` → apply report §8 wiring → 12 acceptance tests → bounded diagnostic. |

---

## 2026-11-10 — Phase 6 AUDIT **FAIL** + Step 2A preflight complete — STEP 2B READY (no source changed)

**Status: the Phase 6 harness is sound; the Phase 6 decision kernel is the wrong code path.**
Both reports written; **zero source files modified**. Step 2B prepared, NOT started.

| Item | Result |
|---|---|
| Audit (`docs/PHASE6_DECISION_PATH_AUDIT.md`) | **FAIL** — 12 allegations tested → **11 CONFIRMED / 1 DISPROVED** (deliverable filename, correct as of `RUN_DATE="20261109"`); **15 enumerated defects D-01…D-15**. The walk-forward/purged-CV/PBO/DSR/bootstrap/regime harness is correct; `engine.decide` is a standalone OHLCV trend/momentum/realized-vol scorer that imports nothing from `scoring/`, `features/`, `analytics/`, `execution/`, `storage/phase2/`. |
| Preflight (`docs/PHASE6_INTEGRATION_PREFLIGHT.md`) | **Headline: the adapter already exists.** `replay/engine.py` imports `features.three_pillar` (L38) and `InstitutionalScorer` (L65), builds the full `ThreePillarState` (L360-424) and maps it to `ScoreInputs` in `_score()` (L888-941). Step 2B redirects `walkforward.engine.decide` onto that contract — **no new business logic**. |
| Historical-replay compatibility | `three_pillar` builders are **pure** (math/dataclasses/typing + `features.math_checks` only; no network, no clock, no filesystem, no global mutable state) and gated by `row["receive_timestamp"] <= decision_timestamp` (`_age_ok`, `three_pillar.py:119-124`). Only a **row-shape rename/select adapter** is required (`*_utc` → `event_timestamp`/`receive_timestamp`, hoist `vendor_fields_json`). |
| Determinism caveat | `InstitutionalScorer.compute` sets `ts_ms=_now_ms()` (`:375`) — cosmetic only (does not touch `final_score`/`decision`); adapter must overwrite `result.ts_ms = decision_timestamp` (D-15). |
| **Blocking data finding** | Full three-pillar coexistence exists **only** in the bounded **2026-11-01 600 s capture** (book 5,864 / trade 2,761 / option 27,104 / OI 288 / funding 100 = 36,117 events → 120 decisions). The 30/90-day 1-minute series (2026-07-26 → 08-25) has **zero** option-chain/OI/funding/L2 coverage → institutional accumulation is **`INSUFFICIENT_DATA`**, not a fabricated backtest. |
| Venue-role defect to fix in 2B | `replay/engine.py:367` `perp_trades = ref_trades or delta_trades` silently substitutes **Delta (execution venue)** trades into the **Binance reference slot**. Fix: `perp_trades = ref_trades`, pillar 2 degrades to `INVALID` (fail-closed) — D-14. |
| Cost defects to fix in 2B | spread 0 (`data.py:118` `bid=ask=close`), funding 0 (`runner.py:281` never passes `funding_rate`), `liquidation_cost_usd=0.0` (`engine.py:481`); fitted scaler unused (`engine.py:595` vs `decide(scaler=…)` `:286`); `sigma→0.5` and `quality=100 if rv` defaults (`engine.py:432,347`). |
| Reporting defects to fix in 2B | bootstrap `supported` key absent (`overfitting.py:395`) vs consumer `runner.py:546`; coverage key `series` (`data.py:78`) vs printed `r.get('name')` (`runner.py:623`) → live evidence shows `None: n_bars=…`; `embargo_ms=0` on every fold yet checklist item 2 PASS (`runner.py:271`); checklist item 10 `or bool(diag_all(run))` can never fail. |
| Step 2B file list | `walkforward/engine.py` (`build_features`, `decide`, `evaluate`, `build_trade`, `Decision`), `walkforward/runner.py`, `tools/phase6_run.py`, `tests/test_phase6_walk_forward.py`, **NEW** `walkforward/pit_adapter.py`, `replay/engine.py:367`. **Untouched:** `windows.py`, `purged_cv.py`, `metrics.py`, `overfitting.py`, `regimes.py`, `features/three_pillar.py`, `scoring/institutional_scorer.py`, `analytics/*`, `storage/phase2/*`. |
| Preserved evidence | The 2026-11-10 execution outputs stay byte-identical and are to be re-labelled `STANDALONE_OHLCV_KERNEL_DIAGNOSTIC` — the 170 walk-forward trades / −179.426 USD describe the candle kernel, **not** the institutional strategy. |
| Phase boundaries preserved | PELT/HMM remain offline + report-only (never causal features); SHAP/MAPIE remain Phase 7; GEX/Vanna/Charm neutral-50 wiring (`replay/engine.py:919-931`) deferred to Step 2C (D-13). |

---

## 2026-11-09 — Phase 6 COMPLETE: real-data walk-forward, 30/90-day accumulation, PBO/DSR (executed 2026-11-10)

**Status: COMPLETE, EXECUTED, `NOT_PROMOTED`.** `tools/phase6_run.py` ran to exit 0 on real
stored series; all six report files plus this phase report now carry **measured** numbers.
Nothing is estimated or back-filled; the 90-day requirement is a measured shortfall.

| Item | Result |
|---|---|
| Run | 2026-11-10T07:26:43Z → 07:29:57Z, 194.126 s wall, Python 3.12.10, `DECISION_STRIDE=15` declared. First attempt aborted at the MLflow step (MLflow 3.17.2 file-store maintenance mode); re-ran with the standard `MLFLOW_ALLOW_FILE_STORE=true` opt-out — identical metrics, MLflow logged. |
| Provenance (GATE 2) | PASS — Deribit 43,204 REAL (30.0021 continuous d) / Delta 43,500 REAL (30.2076 d) / Binance 18,720 PROXY (10.9993 d, reference-only) / Delta L2 268 REAL snapshots |
| Diagnostic days | 2 complete UTC days: 2026-07-27 → 1,439 decisions / 6 trades / expectancy −1.195440; 2026-08-01 → 1,439 decisions / 0 trades |
| Walk-forward | 4 purged folds, test windows 2026-08-16→08-24 (2 d each, contiguous); trades 1 / 38 / 98 / 33; expectancy −1.663786 / −1.152089 / −0.983397 / −1.139694; max DD 1.664 / 43.779 / 100.170 / 38.261; Sharpe n/a / −24.351 / −9.877 / −23.908; impl. shortfall 4.639 / 7.081 / 10.950 / 6.752 bps; totals 11,520 decisions, 170 trades, −179.426 USD |
| 30-day accumulation | 2026-07-26T17:31Z → 08-25T17:35Z (30.0028 d): 2,881 decisions / 13 trades / expectancy −1.205934 / DD −15.677 / Sharpe −30.646 / Sortino −16.454 / RV 0.014363 / VaR95 0.0018937 / ES 0.0019136 / confirmation 32.49 % / Deribit 99.86 % / Binance 100 % / Delta 100 % / notional 13,000 USD / funding 0 |
| 90-day accumulation | **SHORTFALL**: requested 90.0 d, available 30.0021 d, shortfall 59.9979 d, `satisfied=False`, `evaluated=False` |
| PBO / DSR / bootstrap | PBO 0.000000 (12 trials × 10 CSCV blocks, 252 splits); DSR 0.000000 (12 trials; observed SR −1.604063 vs expected max SR₀ 1.664811; skew 1.352937, kurtosis 3.652090) → not significant; all 12 variants negative on every block; block-bootstrap CIs computed but **not persisted** (defect 1 below) |
| Regimes + drift | `volatility_regime` VOL_NORMAL 1,481 / VOL_LOW 718 / VOL_HIGH 459 / VOL_EXTREME 209 / UNKNOWN 14 with **ADWIN 6 + PELT 2**; `data_quality_regime` DQ_CLEAN 2,877 / DQ_WARMUP 4; score stream **ADWIN 8**; real L2 microstructure 268 snapshots → 224 `MICRO_BID_SKEW` / 44 `MICRO_ASK_SKEW`, **2 OBI ADWIN points**; `spread_depth` / `funding_oi` / `options` / `liquidation` / `exchange_structure` / window-level microstructure `UNKNOWN` 100 % by design (inputs absent from the primary 1m series — never invented) |
| Checklist | **11/11 PASS** with per-item evidence (purge 16 samples, embargo 0, train-only scaler, untouched test, 12 declared trials, PBO/DSR, costs & fills, negative results reported, multi-gate promotion, no 24-day promotion, baseline acceptability) |
| Promotion | **`NOT_PROMOTED`** — expectancy after costs not positive (−1.205934); DSR gate not passed |
| Tests | `pytest tests/test_phase6_walk_forward.py -q` → **47 passed** (16.15 s). Full suite **NOT re-run** in this authorised pass; last recorded 474 passed / 0 failed (2026-11-09) |
| Deliverables | `walk_forward_summary.csv`, `30_day_validation.csv`, `90_day_validation.csv`, `regime_summary.csv`, `phase6_robustness_and_pbo_dsr_report.md`, `phase6_walk_forward_and_accumulation_20261109.txt`, `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md`; MLflow experiment `phase6_walk_forward` |
| Non-blocking reporting defects (open) | (1) `_robustness_md` checks a `supported` key `bootstrap_report()` never returns → renders `unsupported: None` while 6 CI rows are computed and dropped; (2) `_evidence_txt` prints `r.get('name')` but `as_row()` uses `series` → coverage lines read `None:`; (3) `_summary_md()` is never written and cites the stale `..._20261108.txt` filename |
| Next action | Phase 7 may start (prerequisite met) in shadow mode only. Before it: (a) acquire ≥90 continuous real days so the 90-day gate can actually run; (b) give the six `UNKNOWN` regimes their real inputs or declare them out of scope for bar-level windows; (c) optionally fix the three reporting defects above |

---

## 2026-11-09 — Phase 6 code complete: runner, tests, PERCH gates (SUPERSEDED — see the execution section above)

**Status: CODE COMPLETE, EXECUTION BLOCKED.** No Phase 6 numeric result is reported here
because the runner execution is blocked by the sandbox guard, which is still enforcing the
earlier read-only audit instruction. Nothing below is estimated, back-filled or synthetic.

| Item | Result |
|---|---|
| `PERCH.md` (new) + `AGENTS.md` | Four mandatory gates embedded at the top of both files: (1) exact code anchors / reuse the 7 `walkforward/` modules, (2) zero synthetic data, (3) 3-pillar DEC-017 + D-venv-only + E:/D:-only storage, (4) verification before stopping. |
| `walkforward/runner.py` (new) | Orchestrates the 7 existing modules only — no evaluation logic of its own. Wires `load_all_series`/`load_l2_levels`, `build_diagnostic_windows`, `continuous_window`+`evaluate` (30d), 90d shortfall reporting, `walk_forward`, `trial_return_matrix`→PBO/DSR/bootstrap, 8 regimes + `adwin_drift`/`pelt_changepoints`, 11-item checklist, multi-gate promotion verdict, MLflow, 7 deliverables. |
| `tools/phase6_run.py` (new) | CLI entry point (`--report-dir`, `--no-mlflow`, `--max-diagnostic-days`). |
| `tools/phase6_runner_smoke.py` (rewritten) | Was a synthetic smoke stub; now a **real-data provenance verifier** (no synthetic generation anywhere). |
| `tests/test_phase6_walk_forward.py` (new) | **47 tests** — decide() 3-pillar flags, causality, trade costs, evaluate(), walk_forward purge/embargo/untouched-test/determinism, purged-CV guards, PBO/DSR/block-bootstrap math, all 8 regimes incl. order-book microstructure, ADWIN/PELT, checklist 11/11, promotion gates, and a **real-provenance invariant** suite (synthetic provenance / missing source / empty map all rejected). |
| Real-data provenance | **VERIFIED** by `tools/phase6_runner_smoke.py` → `PROVENANCE_OK`: deribit_BTC-PERPETUAL_1m 43,204 bars REAL, delta_BTC_USDT_1m 43,500 bars REAL, binance_futures_klines_BTCUSDT 18,720 bars PROXY, Delta L2 BTCUSD 268 real snapshots. |
| Test suite | `pytest tests/test_phase6_walk_forward.py -q` → **47 passed**; `pytest tests/ -q` → **474 passed / 0 failed / 8 warnings**. |
| Defects fixed in the 7 existing modules (found by the tests/runner, minimal and behaviour-preserving) | (a) `engine.evaluate` referenced an undeclared `progress` callable — now a real keyword parameter; (b) `build_trade` used `bars[i+1:]`, a full list copy per candidate (quadratic at 40k+ bars) → index scan, identical semantics; (c) `_classify` recomputed 200 realised-vol values per bar → history passed from `evaluate` (bit-identical); (d) `pelt_changepoints` was unbounded and superlinear → declared uniform `max_points=5000` stride recorded in every point's detail; (e) `evaluate` gained a declared `decision_stride` so 30-day real-data evaluation is fast without touching feature lookbacks or label exits. |
| BLOCKED | `tools/phase6_run.py` execution (writes reports / long processing) is refused by the sandbox guard citing the earlier read-only instruction. Consequently **none of the 7 deliverables exist yet** and `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md` states this honestly rather than inventing numbers. |
| Next action | Re-run with explicit authorization: `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe tools/phase6_run.py` → writes `walk_forward_summary.csv`, `30_day_validation.csv`, `90_day_validation.csv`, `regime_summary.csv`, `phase6_robustness_and_pbo_dsr_report.md`, `phase6_walk_forward_and_accumulation_20261109.txt`, `docs/PHASE6_COMPLETE_SUMMARY_REPORT.md` and logs to `file:///D:/Crypto_Algo_Resources/mlflow`. |
| Graft | `graft build` → 3,862 nodes incl. `walkforward/runner.py`, `tools/phase6_run.py`, `tests/test_phase6_walk_forward.py`; `graft check` → **graph in sync**. |

---

## 2026-11-08 — Tool sync, roadmap amendment reconfirmation, Phase 6 handoff (NO Phase 6 code edits)

**Scope:** read-only system/toolchain audit + documentation sync. No project code changed; no
backtests run; no commit; `walkforward/` untouched.

| Item | Result |
|---|---|
| Graft | `graft build` → 3,777 nodes / 9,598 edges / 224 cards, 224 files (includes all 7 `walkforward/` modules and today's `engine.py` edit); `graft check` → **OK — wiring graph in sync**. Deep layer not built (by choice). |
| 8 developer tools | Re-verified and recorded in `docs/TOOL_CAPABILITIES.md` § 2026-11-08. Graft OK; CodeRabbit CLI v0.9.0 OK via D: launcher; ECC repo+bundle present on D: (UI import still manual); codebase-memory/Context7/Hyperresearch not callable/probed this session (fallbacks recorded); Caveman + Karpathy/ArchViz instruction-level OK. |
| D-venv packages | **35 confirmed, 0 missing** (import probe): polars, duckdb, pyarrow, scipy, statsmodels, arch, hypothesis, pandera, plotly, hmmlearn, ruptures, river, scikit-learn, lightgbm, optuna, mlflow, numpy, pandas, websockets, blake3, dvc, shap, mapie, numba, prometheus_client, pydantic, pytest, aiohttp, httpx, tenacity, tqdm, yaml, matplotlib, joblib + 1 (`seaborn` absent — not a roadmap package). |
| **DEC-017 reconfirmed (3-Pillar Institutional Venue Policy)** | Present in `docs/DECISIONS.md` (DEC-017, 2026-11-08), `docs/MASTER_INSTRUCTIONS.md` (Non-Negotiable Rule 1 + venue authority flags table), `docs/ROADMAP_REQUIREMENTS.md` (ARCH-02…ARCH-05 amended), and `docs/TOOL_REGISTRY.md` (blocked-deps paragraph updated this session). Pillars: **Deribit = `OPTIONS_REFERENCE`** (options chain, IV, Greeks, GEX/Vanna/Charm, Gamma Flip, Max Pain, options flow; `live_reference_allowed=True`); **Binance Futures = `GLOBAL_PERP_REFERENCE` with explicit Bybit fallback** (OI, 8 h funding settlement, CVD, footprint, 4-quadrant `ΔPrice × ΔOI × CVD × Funding`, market structure, lead-lag; `live_reference_allowed=True`, `reference_only=True`, `execution_allowed=False`; supersedes the old proxy-only restriction); **Delta Exchange India = `EXECUTION_TRIGGER`** (`execution_allowed=True`; orders only when Deribit reference + Binance reference + Delta local L2/spread/trigger all confirm). Reference signals alone never place an order. |
| Phase 6 state on disk | 7 modules in `walkforward/` (`data.py`, `windows.py`, `engine.py`, `metrics.py`, `regimes.py`, `overfitting.py`, `purged_cv.py`), all compiling clean under `D-venv`; all **untracked in git**. **Absent: `runner.py`**, `tools/phase6_run.py`, `tests/test_phase6_*.py`, Phase 6 reports. PBO/DSR/bootstrap live inside `overfitting.py`; purged CV/embargo inside `purged_cv.py`. |
| Next action | **Phase 6 execution (next session):** write `walkforward/runner.py` + `tools/phase6_run.py` + `tests/test_phase6_*.py`, then run the walk-forward over the 30/90-day accumulation bars. Full line-anchored handoff below. |

### Phase 6 handoff — `walkforward/engine.py` line anchors (890 lines, complete, compiles)

`engine.py` itself needs **no completion** — it ends at `trial_return_matrix` (L831-890) and is a
cohesive, self-contained evaluation engine. The completion work is *orchestration and proof*,
anchored to these exact lines:

| Location | What it is | What the runner/tests must do with it |
|---|---|---|
| L1-16 | Module docstring — L15-16 state the Phase 6 kernel is evaluation machinery; Phase 7 replaces the kernel with ML | Do not “improve” the kernel; treat `decide()` as frozen baseline behavior |
| L85-176 | `Decision` (L85) and `Trade` (L128) dataclasses with `as_row()` (L106, L153) | Ledger/Parquet serialization targets |
| L180-210 | `WindowResult` (L180) + `summary_row()` (L194) | Per-window report row |
| L244-278 | `build_features()` (L244); `_assert_causal()` (L236) guards future feature bars | Causality unit test hook |
| L281-394 | `decide()` — 3-pillar confirmation kernel (Deribit filter, `binance_perp_reference_pass`, `delta_trigger_pass`, threshold, confirmation) | Baseline kernel; every flag must appear in tests |
| L396-500 | `_executable()` (L396) + `build_trade()` (L403) — triple-barrier trade construction with funding | Trade-level unit tests |
| L501-546 | `WalkForwardEngine.__init__` (L504) — bar sort, `horizon_ms >= bar_ms` guard, funding rate | Constructor contract tests |
| L547-766 | `evaluate()` (L547) — the core window evaluator incl. `_classify()` (L672) and `_equity_curve()` (L760); accepts `train_end_ms` for past-only scaling | Main integration target |
| L767-818 | `walk_forward()` (L767) — chronological train→val→test rolled forward; calls `purged_walk_forward`, `verify_no_overlap`, `verify_purge` (purge default `FINALIZE_DELAY_MS`) | End-to-end walk-forward tests |
| L819-830 | `purged_folds()` (L819) — contiguous purged K-fold for CSCV | Feeds `overfitting.probability_of_backtest_overfitting` |
| L831-890 | `trial_return_matrix()` (L831) — declared 4×3 threshold/barrier variants (12 trials, honest count for DSR) | Feeds `overfitting.deflated_sharpe_ratio` + `bootstrap_report` |

**To finish Phase 6, build against:** `walkforward/windows.py` (`WindowSpec` L42, `coverage_report` L294, `build_diagnostic_windows` L360, warmup helpers L109-138), `walkforward/data.py` (`load_all_series` L338, `coverage_audit` L328, `longest_continuous_days` L313 — 30/90-day accumulation gating), `walkforward/overfitting.py` (`probability_of_backtest_overfitting` L90, `deflated_sharpe_ratio` L205, `bootstrap_report` L395), `walkforward/purged_cv.py` (`make_samples`, `purged_walk_forward`, `purged_kfold`, `verify_no_overlap`, `verify_purge`), `walkforward/metrics.py` + `walkforward/regimes.py` (8-regime classifier + drift).

**Hard rules for the next session:** no gate/threshold loosening; no shuffle, no look-ahead, no
period dropping; every NO_TRADE keeps a primary terminal reason; fail closed on missing/stale
Delta L2 or reference data; Bybit fallback must be explicitly provenance-tagged; no live orders,
no bulk downloads, no commit without authorization.

---

## Phase 5 — Live PAPER vs Replay parity — 2026-11-07

**Scope:** two independently orchestrated pipelines over the same canonical event stream — the
Phase 4 batch `ReplayEngine` and the streaming `PaperSession` (arrival cursor plus the production
`PaperJournal` CSV boundary). The decision kernel is shared on purpose: parity proves the
orchestration and journal boundary are lossless, not that a duplicated model agrees with itself.
No live bot, orders, LIVE enablement, gate/threshold change, production acquisition, bulk download,
subagent dispatch or commit. The bounded P2-15 capture is read locally; Phase 2 (P2-08…P2-17) and
Phase 3/4 artefacts are unchanged.

| Item | Result |
|---|---|
| 7 parity levels | L1 raw event / L2 market state / L3 feature / L4 score / L5 gate / L6 decision / L7 simulated execution — all compared=120 matched=120 ratio=1.000000, blake3 hash-equal, 0 mismatches, 0 missing; `all_exact=True`, `global_class=None` |
| Journal round-trip | 120 decisions → 120 rows, 720 comparisons, 0 value mismatches, 0 missing/extra rows, `exact=True` |
| DIFF taxonomy | 17 classes declared/reachable (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE` three-pillar); `classify_field` total over 40 fields, unknown field raises `UnclassifiedDivergence` |
| Investigator | causal ordering raw→state→feature→score→gate→decision→execution (lowest level = root); 8/8 injected probes attributed to that level's class incl. causal chain state→score; river ADWIN clustering |
| Instrumentation | Prometheus 7 families (52-line `.prom`) + valid 7-panel Grafana JSON; NTP MEASURED offset 36.324 ms / MAD 0.079 / 3 hosts; per-feed drift 2/4, every unmeasured feed justified; 0 freshness-gate flips, 17 deferred pairs; WS reconnect/gap/L2-warmup detector verified by synthetic probe (2 reconnects, 1 gap, 1 resync, 2 warmup windows, 3 quarantined decisions) |
| DuckDB joins | 4 executed: exact id 120/120; as-of book 119/120; journal temporal 120/120; Phase 4 temporal overlap 0 (no temporal overlap — not fabricated) |
| Historical journal | 712,378 rows all NO_TRADE; first divergence `DELTA_STALE` (DIFF_DELTA_TRIGGER) at 2026-09-13T07:12:21.604429Z; best 74.5428 vs ≥80; counterfactual ceiling 60.7616 / 81.7123 (+5 bonus) promotes none to TRADE; 1 corrupt row accounted, 0 malformed; no temporal overlap with capture |
| Review | bounded Caveman review DIRECTLY in the main agent thread (no `Task`/subagent dispatch — provider connection error on this model); all 9 correctness-critical parity modules inspected — NO critical/major defect; verified implementation kept intact |
| Tests | Phase 5 focused **73 passed**; full suite **427 passed / 0 failed / 8 warnings** (was 354), D-venv |
| Checklist | **9/9 PASS** (`tools/phase5_run.py`) |
| Evidence | `data/reports/phase5_live_paper_vs_replay_parity_20261107.txt`, `parity_summary.csv`, `phase5_first_divergence_report.md`, `phase5_parity_audit.html`, `phase5_prometheus_metrics.prom`, `grafana_phase5_parity_dashboard.json`, `docs/PHASE5_COMPLETE_SUMMARY_REPORT.md` |

**Tool note:** graft/ruflo/codebase-memory no longer appear as callable MCP tools this session
(skills/agents only); the review was done by direct source inspection. Ruflo (0 workers) and
external CodeRabbit cloud uploads were skipped per guardrail.

---

## Phase 4 — deterministic replay, complete execution simulator + cross-checks — 2026-11-06

**Scope:** a custom replay engine over the bounded Phase 2 capture (`SAMPLE_MINUTE_CAPTURE`,
36,117 events, 10-minute decision window), a 44-column decision ledger, a complete execution
simulator with micro-gates inside `execution_gate`, three independent cross-checks and an
advisory-only AI root-cause ranking. No live bot, orders, LIVE enablement, production
acquisition, gate/threshold loosening, bulk download, Ruflo/CodeRabbit upload, subagent or
commit. Code/docs on `E:`; data/venv/cache/temp on `D:`. P2-08…P2-17 and Phase 3 preserved.

| Item | Result |
|---|---|
| Runtime / tools | Python 3.12.10 in `D:\Crypto_Algo_Resources\venvs\v33`; executed polars 2.1.0, duckdb 1.5.6, pyarrow 25.0.1, numpy 2.2.6, scipy 1.18.1, scikit-learn 1.9.1, numba 0.68.1, hftbacktest 2.4.4, nautilus_trader 1.231.0, pytest 9.1.1 |
| Replay inputs | book 5,864 / trade 2,761 / option 27,104 / OI 288 / funding 100 = 36,117 events → 14,349 feed events; window `1793517478386..1793518078386` (600.0 s); capture `1793517125335..1793519122157`; 5,821 rows clock-skew normalized; reference receipt `event + 1,000 ms` (`HISTORICAL_REFERENCE_RECEIPT_LAG_MS`, availability never moves earlier); config hash `c80d92be0cb8addf059195d5472e804a07b2d908201fdea971d18b13149b073f`; dataset checksum `9a9c6f13a47c167af99d36c9d5e10c34b0d2630fe1149b4065886e1d06a093db` |
| Determinism | ledger `a5d064efdfb1f47a939de1e17f70c6f3e9c77009f06cf3d40af8bb36aea993c5` for run 1, run 2, the permuted-input run **and** a second process; features hash `20fdb636cacb88011109df2344c05d173241ba625275650a705d4e4887032406`; frames equal |
| Replay invariants | **12/12** — hash identity; zero look-ahead (all input `receive_timestamp <= decision`); ordering independent of permutation; windowed session resets (cold start = first window event, n=1) plus a 90 s feed-hole probe that produces a second reset; post-reset `FEATURE_WARMUP_INCOMPLETE` (1 decision after the probe gap); every non-INVALID feature carries source timestamp + `_age_ms`; exactly one `primary_reason` + `secondary_reasons`; `deribit_reference_state`, `binance_perp_reference_state` (`reference_only`) and `delta_trigger_state` recorded separately; missing data never creates a confirmation; micro-gates enforced inside `execution_gate` |
| Decision ledger | `data/reports/decision_ledger.parquet` — 44 columns (43 + `replay_source`), 120 rows, 0 TRADE / 120 NO_TRADE; `distance_to_trigger_json`, `sim_*`, signal and age fields present |
| NO_TRADE reasons | `DERIBIT_OPTIONS_STALE` 110 (0.917), `FEATURE_INVALID:funding` 9 (0.075), `FEATURE_WARMUP_INCOMPLETE` 1 (0.008) |
| Gates | freshness 9 pass / 111 fail; feature_validity 0/120; risk 120/0; execution 0/120 |
| Execution simulator | Market/limit orders, spread, 5 bps fees, slippage, 2× latency, partial fills, queue position, resting limits, rejects, stale context (`QUOTE_STALE`), no-data (`NO_MARKET_DATA`), inventory, MTM, funding, liquidation, impact and unfilled opportunity cost; 10 shortfall fields preserved; decision benchmark must be knowable (`QUOTE_NOT_KNOWABLE`) and execution uses the first quote at/after `decision + 2×latency`. 0 fills because no decision reached TRADE; correctness is proven by 29 focused tests plus cross-checks |
| Cross-checks | hftbacktest `FILLED exec_qty=1.0 feed_rows=504 queue=RISK_ADVERSE latency_ns=1,000,000`; NautilusTrader `quotes=30 fills=2 buy 77,815.0 sell 77,814.5 realized −28.51331 expected −28.51331 residual 0.0`; numba `2,000 rows bit_identical=True max_abs_diff=0.0` (speedup 247.11× is a single-shot observation, not the gate) |
| AI root-cause | DuckDB + scikit-learn/scipy ranking, **advisory only**, never feeds back: 3 terminal reasons, 3 clusters, near-miss median shortfall 80.00 points / median trigger distance 0.03 bps, lineage `replay/engine.py::_score`; report `data/reports/phase4_no_trade_root_cause_report.md` |
| Charts / reports | `data/reports/replay_audit.html`; `no_trade_summary.csv`, `gate_summary.csv`, `trade_summary.csv` (header + 0 fills), `execution_summary.csv` (120 `NOT_SIMULATED`) |
| Validation checklist | **12/12 PASS** (`tools/phase4_run.py` prints `RESULT: PASS`) |
| Tests | `pytest tests/ -q` → **354 passed / 0 failed / 8 warnings** (27-75 s wall clock depending on cache/load; was 248); Phase 4 focused 39 passed; runner `PASS in 22.9 s` (22.9–30.8 s across runs) |
| Review | One bounded read-only `caveman:cavecrew-reviewer` pass. Fixes: cold-start counted as a session reset and the probe expectation windowed; `market_structure` provenance taken from the Delta price event and any score without a knowable source made `INVALID` (no null `age_ms` on valid rows); `QUOTE_NOT_KNOWABLE` PIT guard plus 12 corrected mechanics tests; hftbacktest fed delete-then-add `DEPTH_EVENT` qty 0 instead of `DEPTH_CLEAR_EVENT` (which stalls `elapse()` on sparse BBO), ns rebased, bounded steps; empty-book guard; checklist required in full (TypeError/ValueError) |
| Deferred (not changed) | `cvd_score` `scale=max(abs(cvd),1)`; `component_available['cross_exchange']=True` with a neutral 50; `delta_fresh` string comparison; `perp_trades = ref_trades or delta_trades` venue substitution (needs a Phase 3 `perp_reference_features` change); `reference_only` not re-checked at execution time in replay; fabricated `(stamp, stamp)` timestamps on source-less INVALID contract rows. Each changes feature/trading semantics, so none was modified |
| Guardrails | No live bot, orders, LIVE, production acquisition, gate/threshold change, bulk download, subagent, Ruflo, CodeRabbit upload or commit; code/docs on `E:`, data/venv/cache/temp on `D:` |
| Evidence | `data/reports/phase4_replay_and_execution_validation_20261106.txt`; `decision_ledger.parquet`; `no_trade_summary.csv`; `gate_summary.csv`; `trade_summary.csv`; `execution_summary.csv`; `phase4_no_trade_root_cause_report.md`; `replay_audit.html` |
| Status | ✅ PHASE 4 COMPLETE — PHASE 2 STILL PARTIAL |
| Next | **Phase 5 — Live PAPER vs Replay Parity**, on explicit request. Phase 2 production acquisition and the remaining join gaps (J2/J9 `UNAVAILABLE_BY_VENUE`, J6/J8 `PARTIAL`) still need explicit approval |

---

## Phase 3 — feature, mathematical & label validation + 3-pillar reference wiring — 2026-11-05

**Scope:** read-only validation of the Phase 1 decision store and the bounded Phase 2 lake
capture, plus 3-pillar venue-role wiring (Deribit options reference + Binance perp reference →
Delta execution trigger) and scorer reachability. No live bot, orders, LIVE enablement,
production acquisition, gate/threshold change, bulk download, subagent or commit.
Code/docs on `E:`; data/venvs/caches/temp on `D:`. P2-08 through P2-17 preserved.

| Item | Result |
|---|---|
| Runtime / tools | Python 3.12.10 in `D:\Crypto_Algo_Resources\venvs\v33`; executed polars **2.1.0**, duckdb **1.5.6**, scipy **1.18.1**, statsmodels **0.15.0**, hypothesis **6.170.14**, pandera **0.34.1**, plotly **5.24.1**, matplotlib **3.11.2**, arch **8.0.0**, numpy 2.2.6, pandas 3.1.0, hmmlearn 0.3.3, ruptures 1.1.10, scikit-learn 1.9.1. Roadmap extras installed and import-verified: jupyterlab 4.6.5, zstandard 0.25.0, ntplib 0.4.0, prometheus-client 0.26.0, python-docx 1.2.0, pydeps 3.0.9, evidently 0.7.23 (pandas 3.1 import limit), numba 0.68.1, hftbacktest 2.4.4, nautilus_trader 1.231.0 |
| Input scope | Phase 1 store 712,378 rows (BTC 356,155 / ETH 356,223) → **BTC-only 353,605 rows**, 2026-09-13T07:12:21Z → 2026-09-27T15:15:14Z; lake filtered to `BTCUSD` / `BTCUSDT` / `BTC` / `BTC-PERPETUAL` before use; Phase 1 BTC max `final_score` 73.61 with 0 rows ≥ 75 |
| 17-field contract | 14 contract rows validated under `pandera.polars.DataFrameSchema(strict=True, coerce=False)` with extra columns rejected; post-reset quarantine status `FEATURE_WARMUP_INCOMPLETE`, `valid_after = last_reset + lookback`; example calculation hash `a3b8dfdb0cd50a91` |
| 7 math groups / dual path | **6/6 dual-path PASS**: OBI L1 `0.4845614375373934` (Polars = NumPy), OFI `−8390.0` (Polars = Python, 0 gaps), CVD `−956.0` (Polars = DuckDB, trade_id deduped), realized variance `2.560828180476768e−06` (Polars = NumPy; ACF₁ 0.2121, ADF p 4.80e−05, GARCH persistence 0.9799), basis `−4.1693e−04`, OI change `−2.3399e−04`. Options/Greeks **finite-difference PASS** on ATM 78,500 CALL (delta 6.36e−06, gamma 3.03e−06, vega 1.60e−09, theta 3.52e−10 relative diff). GEX labels `UNSIGNED_OI_GAMMA`, `ASSUMED_SIGN_GEX`, `DEALER_GEX_UNOBSERVED` present |
| Feature auditor + regime | Six features **6/6 each** (meaning, unit, timestamp with 0 future / 0 not-knowable, missingness, incremental IC/MI, adversarial unit + shift): net_gex 0.0099/0.0633, cvd_order_flow 0.0331/0.0133 (1,053 missing kept `INVALID`, never zero-filled), oi_funding 0.0989/0.0735, market_structure −0.1973/2.9884, order_flow −0.0222/0.2722, footprint −0.0160/0.2231. Series: phase1 n=12,031 (1-min bars, 5-min forward), perp n=287 (Binance OI 5-min clock, 1 h Deribit index forward), trade n=124 (Delta BTCUSD, forward to 5th subsequent trade). Regime **PASS** 3 states / 3 changepoints / log-likelihood −40.34 |
| PIT triple-barrier labels | 11 fields, **23 labels valid** (2 UPPER + 21 VERTICAL censored retained); LONG exits `best_bid`, SHORT exits `best_ask` (quotes synthesized as mid ± 1 bp and declared, because the Phase 1 store has no quote columns); spread + fees + slippage + funding in `after_cost_return`; purged train/test **16/7 with 0 crossing** |
| 3-pillar wiring | Deribit `OPTIONS_REFERENCE` reference-only (VALID); Binance `GLOBAL_PERP_REFERENCE` funding/OI/market_structure `proxy_only`; Delta `GLOBAL_PERP_REFERENCE` order_flow/footprint reference-only, `proxy_only=false`; Delta `EXECUTION_TRIGGER` triggered. Five channels **unfrozen**: options_flow **59.07**, oi_funding **52.37**, market_structure **45.00**, order_flow **41.29**, footprint **41.18** (28 weight points; all were constant 50/60 in Phase 1). Reference-only execution refused `DELTA_LOCAL_TRIGGER_REQUIRED: REFERENCE_SIGNAL_ONLY`; Delta trigger accepted. Basis-adjusted ATM strike **77,929.27** from Deribit 78,500 via `Price_Delta = Price_Deribit × (Index_Delta / Index_Deribit)` |
| Scorer reachability | **7/7**: valid 94.21 `TRADE_CANDIDATE`; sub-threshold 77.55 `WATCH`; Deribit stale 0.00 `NO_TRADE` (`DERIBIT_OPTIONS_STALE`); Delta stale 0.00 `NO_TRADE` (`DELTA_STALE`); data quality 50 < 80 → 0.00 `NO_TRADE`; cross-exchange conflict 72.71 `NO_TRADE`; Deribit fallback 74.21 `NO_TRADE`. Wired 3-pillar state 45.61 `NO_TRADE` |
| Charts | **15/15** views rendered deterministically to `data/reports/phase3_audit_charts.html` (Plotly JS inlined, 4,783,315 B, offline) and `data/reports/phase3_audit_charts.png` (373,807 B); per-view quality table in `data/reports/feature_quality_summary.csv` |
| Validation checklist | **11/11 PASS** — P3-01 contract, P3-02 CVD, P3-03 OFI, P3-04 OBI, P3-05 realized vol, P3-06 basis/funding, P3-07 OI/liquidations, P3-08 Greeks FD, P3-09 GEX labels, P3-10 triple-barrier, P3-11 3-pillar unfreeze + fail-closed scorer |
| Tests | `pytest tests/ -q` → **248 passed / 0 failed / 1 warning in 38.62 s** (was 151); `tools/phase3_run.py` → `PASS in 74.9 s` |
| Review | One bounded read-only `caveman:cavecrew-reviewer` pass on the new Phase 3 modules. Fixes applied: Boolean `gex_valid`/`greeks_valid`/`flip_valid` were compared to the string `"True"` (all-False pass rates) → `fill_null(False)`; hourly Deribit index compared against a 5-min step made `price_prev == price_now` on 11 of 12 steps → 1 h lookback; trade series used the batch receive clock and silently dropped 29 of 129 decisions → knowledge time = venue event time (n 100 → 124); forward returns no longer zero-filled at series tails; `finite_difference_greek_check` was never invoked → wired into P3-08 and required to PASS; IV unit reported as percent while the contract declares decimal → normalized; Plotly JS loaded from CDN despite an offline claim → inlined; sequence gaps counted only inside the usable window → counted over the full ordered stream, skipped when a snapshot exists |
| Deferred (not changed) | footprint's "large trade" threshold uses the tape median, making it behave like order_flow. Changing it alters feature/trading logic, so it is recorded for Phase 4+ and was **not** modified |
| Guardrails | No live bot, orders, LIVE, production acquisition, gate/threshold change, bulk download, subagent or commit; code/docs on `E:`, data/venv/cache/temp on `D:` |
| Evidence | `data/reports/phase3_feature_and_label_validation_20261103.txt`; `data/reports/phase3_audit_charts.html`; `data/reports/phase3_audit_charts.png`; `data/reports/feature_quality_summary.csv` |
| Status | ✅ PHASE 3 COMPLETE — PHASE 2 STILL PARTIAL |
| Next | **Phase 4 — Custom Deterministic Replay & Execution Simulator**, on explicit request. Phase 2 production acquisition and the remaining join gaps (J2/J9 `UNAVAILABLE_BY_VENUE`, J6/J8 `PARTIAL`) still need explicit approval |

---

## Phase 1B — toolchain, six baseline fixes, empirical NO_TRADE diagnosis — 2026-11-03

**Scope:** install/verify the roadmap and newly approved Institutional AI/Quant tools in the
Phase 2 runtime; fix the six pre-existing baseline failures at root cause without weakening a
safety gate; and prove empirically why the Phase 1 decision store never left `NO_TRADE`.
No live bot, orders, LIVE enablement, production acquisition, Phase 3 start, threshold change,
bulk download, subagent or commit. Code/docs on `E:`; packages/caches/temp on `D:`.
P2-08 through P2-17 work preserved.

| Item | Result |
|---|---|
| Toolchain | 16 required packages installed and import-verified in `D:\Crypto_Algo_Resources\venvs\v33` — core: polars **2.1.0**, scipy **1.18.1**, statsmodels **0.15.0**, hypothesis **6.170.14**, websockets **17.4**, blake3 **1.0.11**, dvc **3.67.1**; Institutional AI/Quant: shap **0.54.1**, mapie **1.6.0**, hmmlearn **0.3.3**, ruptures **1.1.10**, scikit-learn **1.9.1**, river **0.26.1**, lightgbm **4.7.0**, optuna **5.0.0**, mlflow **3.17.2**. Supporting: duckdb 1.5.6, pyarrow **25.0.1**, numpy 2.5.4, pandas 3.1.0, pytz 2026.6 (DuckDB timestamp inference). pyarrow moved 26.0.0 → 25.0.1 during dependency resolution; full suite re-run green |
| Baseline root causes | (1) `main_async.build_score_inputs` bound `delta_fresh` to CVD tape freshness → bound to the Delta ticker status; a quiet tape now yields neutral CVD 50 + `INVALID_STALE_TAPE`; (2) `InstitutionalScorer` measured bearish conviction on the raw 0–100 axis → `_conviction()` mirrors directional sub-scores along the bias; (3) `_aggregate_scores` diluted confirmation with neutral metrics → neutral metrics stay valid coverage but leave the denominator; (4) `DeltaVsDeribitEngine._change_direction` did not exist → implemented first-observation NEUTRAL, rise/fall thereafter; (5) the freshness test double lacked `get_options_chain` → completed with `(None, MISSING)` (assertions untouched) |
| Tests | Focused: `pytest tests/test_freshness_and_backtest_truth.py tests/test_institutional_microstructure.py -q` → **9 passed**. Full: `pytest tests/ -q` → **151 passed / 0 failed** (was 145 / 6) |
| NO_TRADE store | `datasets/PHASE10_GEX_PAPER_SIGNALS.csv`: 712,377 parsed rows (1 corrupt line dropped), 2026-09-13 → 2026-09-27, all `NO_TRADE`; BTC 356,154 / ETH 356,223 |
| 8 buckets | data stale **219,477 (30.81 %: Delta 218,379 + Deribit 1,098)**; score failure **426,680 (59.90 %)**; kill switch **65,915 (9.25 %)**; feature invalid **305 (0.04 %)**; data missing / risk block / execution block / infrastructure failure **0** because no candidate ever reached those gates |
| Near-miss | final_score min 14.09 / p50 44.20 / p90 50.78 / max **74.54**; median **30.80 pts below WATCH (75)**; within 5 pts of WATCH **716**, within 10 **1,137**, within 20 **23,781**; within 5 pts of TRADE **0** |
| Freshness | Delta stale episodes 7,921 BTC / 7,528 ETH (218,379 rows ≈ 215.8 h); chain-age p95 2,239.7 ms, 4,560 rows > 6,500 ms; capture gaps include **68.70 h** (2026-09-24 → 2026-09-27) and 23.25 h; median row cadence 2,002 ms; wall-clock coverage 61.57 % |
| Kill switch | engine logs: **130 firings (BTC 108 / ETH 22), 130/130 `reason=DELTA_STALE`**, 649 stale-feed lines; the 65,915 rows are the persisted active state per cycle |
| Counterfactual | freshness-blocked rows' nearest prior scored observation (≤300 s): Delta-stale median score **43.36** (218,375 of 218,379 have a prior), i.e. even with a fresh feed the modal state stays ~31.6 pts below WATCH; only 59 would have been within 5 pts |
| Weights / deficit | Least-squares on `raw_score` (RMSE 3.77): dealer 45.24 %, liquidity 20.07 %, CVD 16.23 %, vanna/charm 9.82 %, cross-exchange 8.64 %; options_flow, oi_funding, market_structure, order_flow, footprint are **constant** in the store (50/60) and carry no market-state information |
| Deribit vs Delta | P2-17 joins: J1 (Delta trade → L2) **100 %** 175/175; J5 (Deribit reference → Delta execution) **99.43 %** 175/176; J3/J4 100 %; J6/J8 PARTIAL by venue design. Deribit availability is not the Phase 1 bottleneck |
| Phase 2 lake | 12 normalized datasets: delta L2/ticker 100 % clean, delta trades 86.86 % (36 `STALE_EVENT`), options chains 0 % flag-free but structural (`VENUE_NO_EVENT_TIMESTAMP`), Delta chain 16 INVALID, Deribit chain 127 INVALID `MISSING_BBO`; proxy OI datasets 100 % `PROXY_ONLY` and `live_signal_allowed=false` |
| Institutional Roadmap Upgrades registered | (1) cross-venue Deribit–Delta basis adjustment `Price_Delta = Price_Deribit × (Index_Delta / Index_Deribit)` + aligned receive-time joins; (2) post-reset feature warmup quarantine `FEATURE_WARMUP_INCOMPLETE`; (3) counterfactual near-miss matrix on every `NO_TRADE` (implemented for this diagnosis); (4) 4-quadrant flow matrix (ΔPrice × ΔOI × CVD × Funding + Deribit ΔOI × ΔIV × taker side); (5) distance-weighted multi-level OBI L1–L5 + quote-flicker penalty; (6) quote-executable triple-barrier labels (`best_bid` long / `best_ask` short) + LightGBM/SHAP/MAPIE meta-labeling; (7) Phase 8.5 14-day VPS real-data capture + proxy-to-real transfer loop. Registered in `docs/TOOL_REGISTRY.md` §2A |
| Evidence | `data/reports/phase1b_no_trade_and_baseline_fix_20261101.txt`; `data/reports/no_trade_summary.csv`; `data/reports/gate_summary.csv`; analysis runner `D:\Crypto_Algo_Resources\tmp\p1b_no_trade_analysis.py` |
| Guardrails | No live bot, orders, LIVE, production acquisition, Phase 3 start, gate/threshold change, bulk download, subagent or commit |

---

## Direct online verification — 2026-11-01 (P2-17)

**Scope:** read-only public REST/WS queries and one bounded 90 s capture. No bulk downloads,
no multi-hour jobs, no subagents, no installs, no orders, no LIVE, no trading/scorer/risk/
execution change, no commit. Delta = execution/trigger, Deribit = options reference,
Binance/Bybit = offline proxies.

| Item | Result |
|---|---|
| Runner | `D:\Crypto_Algo_Resources\tmp\p2_17_online_verify.py`, run `20261101T114602Z-6f635844`, capture 90.67 s, script 107.22 s; all data fetched direct from Delta / Deribit / Binance / Bybit public endpoints |
| Clock | multi-venue consensus +78 ms (binance 101.5 / bybit 77.5 / deribit 57.5, 6 samples, MAD 15); Delta L2 push −155 ms (MAD 2, 558 samples, guard 50); Deribit perp ticker −74 ms (MAD 34, 90 samples, guard 102); aligned event/receive/guard columns persisted on 9 of 12 datasets |
| Live data | Delta 274 trades (238 REAL / 36 old-print STALE), 18 tickers (72 repeats dropped), 558 L2 rows (0 gaps / 0 checksum / 0 crossed / 0 reconnects), 1,682 chain rows; Deribit 90 perp tickers, 3,476 chain rows, 1,738 instrument specs; Bybit allLiquidation 0 events in 90 s |
| Historical | Binance funding 200, Binance OI 576, Bybit funding 200, Bybit OI 400, Deribit funding 144 (hourly, 3-day window) |
| J1 | **VERIFIED** 175/175 (100 %, leakage 0, 1–749 ms) on aligned venue event vs the newest book state provably known; full-window secondary 176/274 with 98 pre-capture prints reported MISSING |
| J2 | UNAVAILABLE_BY_VENUE — Delta publishes no execution/fill endpoint |
| J3 | **VERIFIED** 3,476/3,476 (100 %, leakage 0, 1.24–1.92 s) option quotes vs underlying reference |
| J4 | **VERIFIED** 3,476/3,476 (100 %, leakage 0) after fixing spec availability to the fetch receipt; official expiry/strike/multiplier attached |
| J5 | **VERIFIED** 175/176 (99.43 %, leakage 0, 13–2,680 ms); full-window secondary 175/274 |
| J6 | PARTIAL — chains publish no venue event time on either venue; 5,158/5,158 ordered on aligned receive, `VENUE_NO_EVENT_TIMESTAMP` |
| J7 | **VERIFIED** 218/218 (100 %, leakage 0); 126 Deribit hourly rows are excluded as non-settlements instead of being snapped hours away |
| J8 | PARTIAL — 976/976 joined but no vendor publication stamp; `publication_time_basis=interval_end`, `PROXY_ONLY` |
| J9 | UNAVAILABLE_BY_VENUE — Delta 404 on every liquidation path, Binance `allForceOrders` blocked, Bybit live stream only (0 events), Deribit none; normalizer + receipt-time join verified against a documented-shape payload |
| Tally | **5 VERIFIED (bounded live) / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE** |
| Defects fixed | J4 availability re-stamped at join time; Deribit hourly funding falsely snapped to 8 h settlements (126/144 rows); J1/J5 now select the latest guard-safe record instead of discarding the decision; polled ticker repeats written 4× |
| Tests | `pytest tests/test_phase2_clock.py tests/test_phase2_data_lake.py -q` → **92 passed**; full suite **145 passed / 6 failed**, the 6 being the documented pre-existing Phase 1 baseline failures (0 regressions) |
| Lint | Ruff on the four changed files: 197 findings, all pre-existing categories (UP006 146, UP045 33, UP035 9, UP017 4, B023 3, F401 1, I001 1) — no new logical finding |
| Lake | `D:\Crypto_Algo_Resources\data\phase2` — 61 files / 6.5 MB, 12 normalized datasets, 25 manifests, 12 raw files; production acquisition still not started |
| Evidence | `data/reports/phase2_p2_17_online_verification_20261101.txt`; joins `D:\Crypto_Algo_Resources\tmp\p2_17_join_evidence.json`; log `p2_17_run_v5.log` |
| Status | ✅ P2-17 COMPLETE — Phase 2 stands at 5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE; the remaining gaps are vendor data availability, not code |
| Next | **Phase 1B** on user request: diagnose the 6 baseline failures (2 freshness-separation, 4 directional-scoring / `_change_direction` missing) and the `NO_TRADE` root cause. Do not start the live bot, submit orders, enable LIVE, begin Phase 3, buy paid data, or lower gates |

---

## Fast clock alignment + data gaps — 2026-11-01 (P2-16)

**Scope:** measurement + bounded free acquisition. No orders, no strategy/risk/execution
change, no paid purchase, no production-lake write, no commit, no new package.
Delta = execution/trigger, Deribit = options reference, Binance/Bybit = offline proxies.

| Item | Result |
|---|---|
| Fresh captures | `D:\...\tmp\phase2_p2_16_live_20261101` 600 s: 2,373 trades / 261 Delta tickers / 8,350 Delta chain / 17,380 Deribit chain / 600 Deribit perp tickers; `phase2_p2_16_l2_20261101` 600 s: 4,024 L2 rows, 0 gaps / 0 checksum / 0 crossed / 0 reconnects |
| Clock root cause | P2-15 seeded receive time from Delta's HTTP `Date` header, re-measured at **−2,908.5 ms** (MAD 1,005, 1 s resolution, n=5). Multi-venue **body** consensus = **+86 ms** (MAD 29, 6 samples, binance+bybit+deribit, none dropped). Delta is excluded from consensus: `/v2/time` 404, `Date` unusable |
| L2 skew resolved | Same feed, P2-15 `event − receive` p50 −2,595 ms → P2-16 **−177 ms** (MAD 2, n=4,024, p05 −186 / p95 −171). Shift 2,418 ms = receive-clock error. Residual is publish/transport lag |
| Independent check | Trade price inside L2 spread: BTC 86.10 % at δ=0, **91.46 % at δ=+300 ms**, 78.2 % at δ=+2,600 ms; ETH 72.7 % → **87.67 % at δ=+900 ms** → 74.8 %. Sub-second optimum, no clock model involved |
| Alignment code | `clock.align_table` adds `event_timestamp_aligned_utc`, `receive_timestamp_aligned_utc`, `event_guard_timestamp_utc` (3×MAD margin) and never rewrites raw columns; `clock.sample_reference_clocks` now drops venues whose own samples disagree (MAD > 500 ms) and refuses a consensus with MAD > 1,000 ms or < 3 samples. `pit.py` unchanged |
| Per-feed estimates | L2 −177 ms / MAD 2 (accepted); Deribit perp ticker +104 ms / MAD 273 (accepted); Delta trades, Delta ticker and option chains rejected (poll latency or no event time) |
| New data | **Deribit option trades 6 h: 1,243 rows / 307 instruments (BTC 702, ETH 541)**, 0 invalid, 10 price-jump only, `trade_id` + `sequence_id` + `implied_volatility` on 100 %, 0 sequence gaps |
| Delta limits verified | `/v2/liquidations`, `/v2/history/liquidations`, `/v2/public/liquidations`, `/v2/funding_rates`, `/v2/history/funding`, `/v2/history/trades` → **404**; `/v2/trades/BTCUSD` 200 but no identity; `/v2/time` 404; `/v2/products/{option}` 400 |
| J9 attempts | Delta 404; Binance WS connects but sends **zero frames** (even `btcusdt@aggTrade`; REST 200, so WS only is blocked); Bybit `liquidation.*` retired (`handler not found`); Bybit `allLiquidation.*` subscribes and 61 `publicTrade` control frames prove the socket works, but **0 liquidation events in 360 s**; OKX retried — DNS resolves (`www.okx.com` → 49.44.79.236) but TLS to that IP times out at 8 s (IPv4-pinned), `aws.okx.com` unresolved, `ws.okx.com` 404, apex 301. No dataset → stays MISSING |
| Joins | **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING**. J1 → VERIFIED (2,163/2,163 overlap JOINED, age 0–624 ms, 0 FUTURE; full window 2,231 JOINED / 142 STALE). **J6 → PARTIAL** (option chains have no event time: 8,350/8,350 Delta, 17,380/17,380 Deribit). J3 17,380/17,380 raw-guard JOINED (1.08–3.11 s), aligned guard excludes 2,868. J5 248/261 (95.0 %) at 2 s, 257/261 (98.5 %) at 5 s. J2/J4/J7/J8 unchanged |
| P2-15 reconciliation | Its J1 "4,367/4,367, leakage 0" is **withdrawn** — the P2-15 evidence shows 20 JOINED / 4,358 FUTURE; the number came from an unguarded availability join. Its J5 "593/729 → VERIFIED" was 81.3 % coverage; P2-16 re-measures 95.0 %. Its J6 "every live row" was false for option chains |
| Tests | `pytest tests/test_phase2_clock.py tests/test_phase2_data_lake.py -q` → **69 passed**; full suite 122 passed / 6 failed, all 6 the documented pre-existing scorer/freshness failures (PROGRESS.md lines 228-229) |
| Lint | Ruff on the four changed files: no new finding (8 pre-existing RUF046/B023; 149 UP*/I001 baseline) |
| Evidence | `data/reports/phase2_p2_16_clock_20261101.txt`; joins `D:\...\tmp\p2_16_join_evidence.json`; clock `p2_16_clock_probe.json`; price sync `p2_16_price_sync_fresh.json`; liquidations `p2_16_liquidations.json`, `p2_16_liquidation_evidence.json` |
| Production lake | Untouched (`D:\Crypto_Algo_Resources\data\phase2`, 0 files) |
| Status | ✅ P2-16 COMPLETE — PHASE 2 STILL PARTIAL |
| Next bounded task | **Done in P2-17** (section above): alignment persisted with the row and all nine joins run through it — 5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE. J2 and J9 have no vendor dataset; J6/J8 stay PARTIAL on documented field limits |

---

## Bounded market-data acquisition — 2026-11-01 (P2-15)

**Scope:** free, read-only acquisition + verification. No orders, strategy/risk/execution
change, paid purchase, install, production-lake write, or commit. Delta = execution/trigger,
Deribit = options reference, Binance/Bybit = offline proxies.

| Item | Result |
|---|---|
| L2 capture | `D:\...\tmp\phase2_p2_15_l2_20261101`, run `20261101T071206Z-5216`, 30.0 min (1,800 s): 12,112 frames → 12,111 rows (BTCUSD 5,864 / ETHUSD 6,247), 2 snapshots + 12,109 updates; sequence gaps 0, checksum mismatches 0, checksum missing 0, invalid books 0, crossed 0, duplicates 0, liveness gaps 0, reconnects 0, stale/future 0 |
| L2 replay | `D:\...\tmp\phase2_p2_15_replay_20261101`, 46.9 s offline: 12,111/12,111 rows, 2 segments, 0 out-of-order, 0 identity conflicts; row_digest `d71dd0e0…12dbfcb2a`; final books BTC 2,401 bid / 1,911 ask (seq 4,241,306), ETH 1,591 ask levels |
| Concurrent live | `D:\...\tmp\phase2_p2_15_live_20261101`, 1,650 s: 879 products, 1,772 option instruments, 729 Delta tickers, 4,597 Delta trades (4,592 valid / 5 STALE), 23,380 Delta chain (23,272 valid / 108 price-jump), 1,478 Deribit perp tickers (1,477 valid / 1 STALE, 25 coverage gaps), 49,616 Deribit chain (46,168 valid / 3,438 MISSING_BBO / 10 price-jump); errors `[]` |
| Bybit OI 14 d | 8,064 rows / 336 h, 5 min, 44 requests; 0 invalid, 0 gaps, proxy only |
| Binance OI 14 d | 8,064 rows / 336 h, 5 min, 20 requests; 0 invalid, 0 gaps, proxy only |
| Deribit trades 6 h | 48,186 rows (BTC 37,577 / ETH 10,609), 400 requests; 0 invalid, 0 gaps; `seq_span == unique seqs == rows` per symbol |
| Pagination defects | Binance OI ignored forward `startTime` (1,000 rows) → backward paging fixed to 8,064; Deribit descending append produced 11,619 false `SEQUENCE_GAP` → rows ordered by `(symbol, event_ts, seq)` → 0 gaps; overlap cursor prevents same-ms loss |
| J1 real L2↔trades | Within the 25-min overlap **4,367/4,367 trades joined** at ≤753 ms availability, leakage 0; venue-event guard flags 4,358 because Delta WS `ts` leads local receive by ~2.5 s (p50 +2,595 ms) — **superseded by P2-16**: the 4,367 figure came from an unguarded availability join, the P2-15 evidence file holds 20 JOINED / 4,358 FUTURE, and the "2.5 s" was receive-clock error (see the P2-16 section above) |
| J3 / J5 / J6 | J3 49,616/49,616 joined (≤24.2 s, leakage 0); J5 593 JOINED / 129 STALE / 3 MISSING / 4 FUTURE of 729; J6 all live rows carry distinct event/receive/local times (trade event→receive p50 3,173 ms) — **P2-16 corrections**: J5 at 81.3 % coverage did not meet the 95 % rubric (re-measured 95.0 % / 98.5 %), and the J6 claim is false for option chains, which carry no event time |
| J7 / J8 / J9 | J7 funding on 8 h grid: Binance 366/366, Bybit 84/84, Deribit 84/672 (hourly series); J8 OI `publication == event` 100 % (no separate field); J9 no liquidation dataset in any root |
| Join tally | **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING**; no production-verified join claimed |
| Tests | `pytest tests/test_phase2_data_lake.py tests/test_l2_replay.py tests/test_delta_l2.py -q` → **76 passed** in 3.71 s; new `normalize_binance_oi` assertions included |
| Lint | Ruff on changed files: 118 findings, all pre-existing typing-modernization/style consistent with the files; no logical finding in new code |
| Evidence | `data/reports/phase2_p2_15_acquisition_20261101.txt`; joins `D:\Crypto_Algo_Resources\tmp\p2_15_join_evidence.json`; logs `p2_15_{l2_capture,live_capture,replay,acquire2,acquire3}.log` |
| Production lake | Untouched (`D:\Crypto_Algo_Resources\data\phase2`, 0 files) |
| Status | ✅ P2-15 COMPLETE — PHASE 2 STILL PARTIAL |
| Next bounded task | **Not started (P2-16):** decide whether to (a) implement per-feed clock-skew estimation to make the J1 event guard meaningful, (b) extend L2/live capture to multi-day coverage, or (c) acquire remaining Deribit 14-day trades/perp-ticker history with the fixed pagination; liquidations and OKX/Tardis remain blocked/unlicensed; production acquisition needs explicit approval |

---

## Historical L2 deterministic replay — 2026-11-01 (P2-14)

**Scope:** read-only replay of the P2-13 immutable raw L2 JSONL into Phase 2 storage.
No download, network request, install, order, trading/risk/scorer/execution change,
production lake write, or commit. No trade logic, thresholds or gates changed.

| Item | Result |
|---|---|
| New code | `storage/phase2/l2_replay.py` (raw frame reader with per-record hash re-verification, `symbol:seq` dedupe, out-of-order detection, fail-closed segmenting, full-depth book digest, canonical rows digest); `tools/phase2_pipeline.py` `l2-replay --raw-root PATH`; `tests/test_l2_replay.py` (15 tests) |
| Input | `raw_immutable/delta/l2_orderbook/date=2026-11-01/run=20261101T024952Z-11768.jsonl`, sha256 `a41349db…0201707`, 148 lines — reused, not re-downloaded |
| Replay run | root `D:\Crypto_Algo_Resources\tmp\phase2_p2_14_replay_20261101`, rc=0, 0.5 s, no network; 148 frames → 147 rows, 2 snapshots + 145 updates, 2 segments (both initial snapshots) |
| Validity | sequence gaps 0, checksum mismatches 0, invalid books 0, duplicates 0, identity conflicts 0, out-of-order 0, updates-before-snapshot 0, unknown symbols 0 |
| Full depth | final books BTCUSD 2,373 bid / 1,868 ask (seq 4182554, best 77713.0/77713.5), ETHUSD 1,521/1,539 (seq 4126566, best 2266.00/2266.05); book digests `c84f85d0…` / `7479bf0f…` |
| Independent rebuild | temp script (no import of `l2_replay`) rebuilt both books from raw: 147/147 rows matched on top-10 levels, BBO, sizes, depth counts, venue event ms; digests matched exactly |
| Determinism | second run into a separate root produced identical Parquet name/bytes/sha256 `2060cab3…b6b57ea`, row_digest `ed29177e…3ed94`, logical sha256 `42fc9514…a03f4b3` and final-book digests; manifest v2 differs only in dataset_version/recorded_at/normalized path |
| Quality (archive) | 147 total / 147 valid / 0 invalid; crossed 0; sequence gaps 0; future events 0; stale 0; proxy violations 0; flags `{}`; `live_signal_allowed=False` on every row |
| Real coverage | one 20 s capture, 2 symbols, 19.477 s (event 02:49:55.669Z–02:50:15.146Z). No Delta historical L2 archive, no Tardis licence, no Deribit L2 — **gap declared, not filled** |
| Tests / lint | `pytest tests/test_l2_replay.py tests/test_delta_l2.py -q` → 29 passed; ruff clean on new files; pipeline unchanged at 36 pre-existing findings |
| Manifests | `data/manifests/phase2/delta_l2_orderbook_replay.json` v1 (run A) + v2 (run B determinism); `raw={}` (no new raw written); production lake `D:\Crypto_Algo_Resources\data\phase2` still 0 files |
| Evidence | `data/reports/phase2_p2_14_l2_replay_20261101.txt`; verify script `D:\Crypto_Algo_Resources\tmp\p2_14_verify2.py` |
| Status | ✅ PASS for targeted checks — **PHASE 2 STILL PARTIAL** |
| Next bounded task | **Not started (P2-15):** decide on a longer bounded L2 window or an approved historical L2 source; do not expand coverage without approval. Pending items 3/4/6/7 remain. Production acquisition still needs explicit approval |

---

## Delta L2 WebSocket capture — 2026-11-01 (P2-13)

**Scope:** read-only public market data, 20-second bounded live capture into a fresh
isolated `D:` root. No installs, orders, trading/risk/scorer/execution changes, production
lake writes, or commits. `websockets` was **not** installed — aiohttp 3.14.5 already in
`D-venv` was reused.

| Item | Result |
|---|---|
| Channel | `ob_updates` on `wss://public-socket.india.delta.exchange`; legacy `l2_orderbook` deprecated (final notice 2026-10-31) |
| Contract verified | snapshot first (full depth), then `[[price,size]]` updates (size 0 removes), `seq` previous+1 per symbol, `cs` CRC32 over top-10 asks desc-free/bids-desc, `ts` epoch µs |
| New code | `storage/phase2/delta_l2.py` (book state machine, checksum, rows, capture loop); `tools/phase2_pipeline.py` `l2 --seconds N` subcommand; `tests/test_delta_l2.py` |
| Fail-closed | update-before-snapshot, seq gap, checksum mismatch, empty side, crossed/locked book → reset + resubscribe; counters only, no derived row, gaps never filled |
| Root / run | `D:\Crypto_Algo_Resources\tmp\phase2_p2_13_l2_20261101`, run `20261101T024952Z-11768`, rc=0, elapsed 20.33 s |
| Capture | 148 frames / 148 raw records (1 ack + 147 `ob_updates`); 2 snapshots + 145 updates; 147 rows (BTCUSD 73 / ETHUSD 74) |
| Validity | sequence gaps 0, checksum mismatches 0, checksum missing 0, invalid books 0, updates-before-snapshot 0, liveness gaps 0, reconnects 0, transport/venue errors 0 |
| Sequence recount | BTCUSD 4182482→4182554 (73), ETHUSD 4126493→4126566 (74), non-contiguous transitions 0 in both |
| Raw integrity | 235,683 B JSONL; per-line payload SHA-256 mismatches 0; raw sha256 `a41349db…0201707`; parquet sha256 `47ac25bb…b95615c` |
| Quality report | 147 total / 147 valid / 0 invalid / 0 partial; duplicates 0; crossed 0; stale 0; future 0; proxy violations 0; flags `{}` |
| Checksum | `checksum_ok` true on 147/147 rows; all venue messages carried `cs` |
| Tests | `pytest tests/test_delta_l2.py -q` → 14 passed; with `tests/test_phase2_data_lake.py` → 61 passed; ruff clean on new files (pipeline keeps 36 pre-existing findings) |
| Clock | HTTP Date calibration: local behind server 1,248 ms (1 sample); lag −400…−908 ms → venue `ts` leads local receive; within 5 s future-skew guard, no rows flagged |
| Limitations | single clock sample; normalized rows keep top-10 per side (full depth only in raw); non-JSON text frames not raw-captured; per-symbol liveness can consume the reconnect budget; project-level `data/manifests/phase2_manifest.json` aggregates datasets across smoke roots |
| Evidence | `data/reports/phase2_p2_13_delta_l2_20261101.txt`; log `D:\Crypto_Algo_Resources\tmp\p2_13_l2_smoke.log` |
| Status | ✅ PASS for targeted checks — **PHASE 2 STILL PARTIAL** |
| Next bounded task | **Not started:** decide on wiring `ob_updates` into the historical/backfill path + a longer bounded uptime window; pending items 3/4/6/7 remain; production acquisition needs explicit approval |

---

## Tool registry checkpoint — 2026-10-31 (P2-11)

**Scope:** registry only. No installations, downloads, upgrades, paid calls, code changes,
tests, or production writes. The pending live smoke was **not** run.

| Item | Result |
|---|---|
| Registry | `docs/TOOL_REGISTRY.md` created — Phase 0-9 roadmap tools, requirement classes, separate additions registry, Phase 0-2 status, Phase 2 readiness, MCP inventory |
| Instruction file | `AGENTS.md` "Tool selection" extended with the 10-step per-task workflow and `D:` runtime split |
| Phase 0-2 totals | 35 entries / 28 installed / 27 functional / 21 actually used / 8 missing-or-unverified |
| Phase 2 gaps | `websockets` not in `D-venv` (live capture is REST polling); DVC absent (custom manifests instead); Tardis unlicensed; OKX DNS-blocked; Pandera, Polars, NTP installed but unused. Update 2026-11-01: Delta `ob_updates` L2 is now captured over aiohttp WS (P2-13); `websockets` is still not installed |
| MCP | No new probes; `docs/TOOL_CAPABILITIES.md` statuses reused |
| Exact next action | Executed in P2-12 (below) — live smoke passed; next task is pending items 3–7 |

---

## Live smoke checkpoint — 2026-10-31 (P2-12)

**Scope:** read-only public market data, 20-second live capture into a fresh isolated root.
No code changes, installs, orders, production lake writes, or gate changes.

| Item | Result |
|---|---|
| Root | `D:\Crypto_Algo_Resources\tmp\phase2_p2_12_live_20261031` (fresh; run `20261031T152635Z-8396`) |
| Datasets | 8 live datasets; **all `freshness_mode=live`**; 0 duplicates; 0 future events |
| Freshness | `delta_trades_live` 65/157 rows `STALE_EVENT`, lag up to 72,133 ms (real old prints) — live gate fires; tickers max lag 3,031 ms / 963 ms, stale 0 |
| Dedupe | Ticker: 38 raw polls → 28 repeats dropped → 10 rows. Trades: 500 raw prints → 157 unique (BTC 81 / ETH 76) → 157 rows |
| Timestamps | event / receive / local preserved as distinct fields; venue microsecond `source_row_id` retained |
| PIT joins | 3 wired joins **OK**, leakage 0; independent check: 0 right-received-after-left, 0 age over limit. 6 historical joins MISSING_INPUT by design (live-only root) |
| Tests | `pytest -k "freshness or stale or duplicate or dedupe or PointInTime or missing_event_timestamp or boundary"` → **17 passed, 30 deselected** |
| Evidence | `data/reports/phase2_p2_12_live_20261031.txt`; logs `D:\Crypto_Algo_Resources\tmp\p2_12_live_run.log` |
| Limitations | clock samples 0 (no clock correction); Delta trades lack trade_id; 94/1,770 Deribit option rows `MISSING_BBO`; REST polling only (no WS) |
| Status | ✅ PASS for targeted checks — **PHASE 2 STILL PARTIAL** |
| Next bounded task | **Not started:** close pending items 3–7 (Deribit `trade_seq` doc, Delta trade identity, `report()` clock, reference calendar), then production acquisition with explicit approval |

---

## Tool readiness checkpoint — 2026-10-25

**Scope:** tool verification only. Phase 2 status and the exact next action below are
unchanged; no acquisition, bot, orders or production write occurred. Full evidence is in
`docs/TOOL_CAPABILITIES.md` and Session 5 of `docs/CHANGES_AND_UPDATES.md`.

| Tool | Status | Current note |
|---|---|---|
| Graft | **VERIFIED WORKING** | Index rebuilt 2026-10-25 (162 files / 2,465 nodes / 6,363 edges); `graft check` OK; `asof_join` edges matched `storage/phase2/pit.py` |
| codebase-memory MCP | **VERIFIED WORKING; PHASE 2 INDEXED** | Reindexed `V33-storage` (305 nodes/1,269 edges), `V33-tools` (100/364), `V33-tests` (117/294); Phase 2 paths report `metadata_changed` only because they are untracked |
| Context7 / docs-researcher | **VERIFIED WORKING (QODER CONNECTOR)** | Connector exposes 2 tools; `resolve-library-id` returned DuckDB IDs |
| CodeRabbit | **AUTHENTICATED (FREE); 1 SCOPED REVIEW COMPLETED — FINDINGS SAVED** | CLI 0.9.0; six `storage/phase2` files reviewed; `reviewedFiles` matched scope exactly; 0 critical / 1 major / 4 minor; no code changes; no remote or billing |
| Hyperresearch | **VERIFIED WORKING (QODER CONNECTOR)** | Connector exposes all 5 tools; repaired `server.py` and backup preserved; no research repeated |
| Architecture Visualization | **VERIFIED (skill)** | One small Phase 2 PIT flow written to `D:\Crypto_Algo_Resources\tmp\tool_verify\`; not rendered (no Graphviz/mmdc) |
| Karpathy guidelines | **VERIFIED (guidance)** | Loaded and applied; no executable backend |
| Caveman reviewer | **VERIFIED WORKING** | Read-only review of `pit.py`; new critical finding recorded below, not fixed |
| codebase-memory-scout/auditor | **CONFIG CORRECTED; RESTART REQUIRED** | Tool names now match `mcp__codebase_memory__*`; a pre-restart spawn still had only Read/Grep/Glob |
| Agency-Agents | **REFERENCE ONLY** | Markdown roles + helper scripts; no MCP/runtime |
| Apify / Sentry / Cloudflare / UI plugins | **NOT NEEDED / DEFERRED** | Left unchanged |

**Exact paths:**

- CodeRabbit CLI: `D:\Crypto_Algo_Resources\tools\coderabbit\coderabbit.exe` (0.9.0; `cr.exe` alias).
  The latest Windows asset is 0.9.0 — `releases/0.9.1/coderabbit-windows-x64.zip` returns 404;
  do not run `coderabbit update` yet.
- CodeRabbit launchers (on PATH): `D:\Crypto_Algo_Resources\tools\coderabbit\bin\coderabbit`
  and `cr` (Bash), plus `.cmd` wrappers for cmd/PowerShell. They set
  `LOCALAPPDATA=D:\Crypto_Algo_Resources\cache\coderabbit-localappdata` and disable auto-update.
- PATH backups: `D:\Crypto_Algo_Resources\tmp\tool_verify\user_path_backup_20261025.txt` and
  `user_path_backup_20261025_1320.txt` (pre-wrapper replacement).
- Prepared review config: `D:\Crypto_Algo_Resources\tmp\tool_verify\coderabbit-review.yaml`.
- CodeRabbit findings (2026-10-25): `docs/reviews/coderabbit_storage_phase2_2026-10-25.ndjson`
  (raw) and `.md` (report). One review, 5 findings: 0 critical, 1 major, 4 minor.
  Major: `storage/phase2/quality.py:51` `CRITICAL_FLAGS` does not match the generated
  `NEGATIVE_BID_SIZE` / `NEGATIVE_ASK_SIZE` / `NEGATIVE_OPEN_INTEREST` flags, so those rows
  are not quarantined. Minors: `lake.py:291-298`, `schema.py:250-253`, `sources.py:789`,
  `sources.py:238-242`. No fixes applied.
- Memory agents: `C:\Users\Human\.qoder\agents\codebase-memory-scout.md` and
  `...auditor.md`; backups `*.bak.20261025-toolcheck`.
- Hyperresearch: `E:\AI_Tools\gptr-mcp\server.py`; backup `server.py.bak.20261025-toolcheck`.
- Codebase-memory cache: `E:\CBM-private` (three V33 sub-projects reindexed; no project writes).

**User action before the next Phase 2 task:**

1. Restart Qoder so the new user-PATH entry and corrected agent definitions are loaded.
2. CodeRabbit auth is complete: signed in as `Vishal-Sadhu`, Plan Free. Do not add a remote;
   `usage` will keep reporting included reviews unavailable without one.
3. The authorized CodeRabbit review is complete (six files, Free allowance). Next decide
   whether to triage/fix the findings as a separate approved task; do not resume Phase 2 yet.

**PIT-task tool use (2026-10-25):** `graft check` reported the graph in sync;
`graft callers asof_join` found the three PIT test call sites plus
`Pipeline._pit_evidence`. D-venv pytest 9.1.1, ruff 0.17.1 and mypy 2.4.0 ran the
verification; `caveman:cavecrew-reviewer` performed the bounded read-only diff review.
Context7 was not required. CodeRabbit was not rerun and nothing was uploaded.

**Post-restart minimal tests:**

- `coderabbit --version` → `0.9.0`; `coderabbit doctor` → Storage on D:, auto-update disabled;
  `coderabbit auth status` → signed in, Plan Free. `usage` = unavailable without a remote; expected.
- Context7: call `resolve-library-id` for DuckDB through the connector.
- Hyperresearch: `mcp_list` keyword `hyperresearch` → all five tools (do not repeat a query).
- Scout: one bounded lookup on `V33-storage:phase2/pit.py`; MCP tools must be callable,
  otherwise use direct MCP from the main session.
- CodeRabbit review is complete (one run, six files, no remote). Do not rerun without new
  explicit approval; findings are in `docs/reviews/`.

---

## Tool readiness checkpoint — 2026-10-28 (ECC + Ruflo)

**Scope:** tool integration only. Phase 2 remains PARTIAL and paused; no project code, data,
bot, orders or LIVE/PAPER change occurred. Full evidence: `docs/TOOL_CAPABILITIES.md`
sections J/K and Session 8 of `docs/CHANGES_AND_UPDATES.md`.

| Tool | Status | Current note |
|---|---|---|
| Ruflo | **VERIFIED WORKING (QODER CONNECTOR)** | `ruflo@3.63.7` (commit `e9a97ba`) installed on D:; real handshake through the Qoder entry returned `ruflo 3.0.0`, **379 tools**, and `swarm_status` → `no_swarm` (2026-10-29). `agent_list` returns `total=0`, so **no agent execution is configured** — do not plan bounded parallel workers until that changes |
| ECC | **VERIFIED WORKING (PLUGIN INSTALLED)** | Qoder marketplace install **ECC 2.0.0** at `C:\Users\Human\.qoder\plugins\cache\qoder-marketplace\ecc\2.0.0`; wrapper skill `ecc:ecc` loads cleanly and `skills/python-patterns/SKILL.md` loads with no errors (2026-10-29). The prepared 2.2.3-25278e7 ZIP on D: was not the installed artifact |

**Exact paths:**

- Ruflo install: `D:\Crypto_Algo_Resources\tools\ruflo\` (`node_modules\ruflo`, `bin\ruflo-mcp.cmd`,
  `bin\ruflo`). npm cache: `D:\Crypto_Algo_Resources\cache\npm`. Runtime state:
  `D:\Crypto_Algo_Resources\cache\ruflo-state\`.
- Qoder MCP entry (user scope): `C:\Users\Human\.qoder\settings.json` → `mcpServers.ruflo`,
  launch `C:\Windows\System32\cmd.exe /c D:\...\ruflo-mcp.cmd mcp start`, `timeout: 120000`.
  Settings backup: `D:\Crypto_Algo_Resources\cache\qoder-config-backups\settings_20261028_pre_ruflo.json`.
- ECC ZIP: `D:\Crypto_Algo_Resources\tools\ecc\dist\ecc-qoder-plugin-2.2.3-25278e7.zip`
  (15,683,494 bytes; SHA-256 `361731fd…5e7`). Browser MCP is emptied (`{"mcpServers": {}}`).
- Only C: footprint: `C:\Users\Human\.claude-flow\update-state.json` (150 bytes, hardcoded).

**User action for these two tools (do not resume Phase 2 for them):**

1. Run `/mcp reload`, then `/mcp` → confirm `ruflo`. Do not accept a JSON entry or a "Ready"
   badge as proof; the tool list should show 379 tools.
2. Import ECC in the IDE: **Plugins → Upload Plugin** → select the ZIP above. Qoder stores
   plugins under the fixed `C:\Users\Human\.qoder\plugins`; this could not be redirected and was
   reported rather than bypassed.
3. Expected non-fatal warning: ECC's SessionStart hook may log "could not resolve ECC plugin
   root" because `resolveEccRoot()` reads `CLAUDE_PLUGIN_ROOT`, not `QODER_PLUGIN_ROOT`.
4. Neither tool runs by default. No swarm, daemon, HTTP listener, scheduled job, remote sync or
   paid model call is started, and Ruflo's provider credentials are separate from Qoder's models.

---

## P2-08 fix — 2026-10-29 (bounded Phase 2 correction)

**Status:** COMPLETE at code/test level. Phase 2 remains **PARTIAL**; production
acquisition and the analytics entry gate are unchanged.

| Item | Result |
|---|---|
| Defect | `quality.py:213-216` generated `NEGATIVE_BID_SIZE` / `NEGATIVE_ASK_SIZE` / `NEGATIVE_OPEN_INTEREST`; `CRITICAL_FLAGS` held only `NEGATIVE_SIZE` / `NEGATIVE_OI`, so rows stayed `PARTIAL` and were never quarantined (CodeRabbit major M1) |
| Fix | Added the three generated names to `CRITICAL_FLAGS`; existing flags unchanged |
| Files changed | `storage/phase2/quality.py` (three flag names), `tests/test_phase2_data_lake.py` (new `NegativeSizeQuarantineTests`, two tests) — both still untracked |
| Reproduction | Before fix **1 failed / 1 passed**; `AssertionError: 'PARTIAL' != 'INVALID'` |
| Validation | New + quality classes **12 passed**; Phase 2 file **35 passed**; full suite **6 failed / 59 passed** with the identical six Phase 1 baseline failures |
| Quarantine evidence | Three negatives → `INVALID`, `report.invalid=3`, `quarantined_total=3`, reasons in the quarantine sample, original values kept in stored INVALID rows, excluded from the accepted subset; zero sizes `0.0`/`REAL`; missing sizes/OI null/`REAL` |
| Lint/types | Ruff: no new finding (pre-existing findings remain on untouched lines); mypy: 19 pre-existing errors outside the changed block — absolute mypy-clean is not claimed |
| Evidence | `data/reports/phase2_p2_08_negative_size_20261029.txt` |
| Behavior not touched | No scoring, threshold, risk, execution, exchange-routing, acquisition, bot or LIVE/PAPER change |

**Carry-forward defects (unchanged):** four CodeRabbit minor findings
(`lake.py:291-298`, `schema.py:250-253`, `sources.py:789`, `sources.py:238-242`);
`assert_no_leakage()` fail-open residual when `join_status` is absent (unreachable from
current callers); PIT provenance note — runtime artifacts predate the source commits, so
the exact historical code/config version is unknown.

---

## Phase 2 join/dataset reconciliation — 2026-10-31 (read-only)

**Report:** `docs/PHASE2_RECONCILIATION_20261031.md`. No code, acquisition, download,
installation, bot, orders or LIVE/PAPER change. Phase 2 remains **PARTIAL**.

| Item | Result |
|---|---|
| Mandatory joins | Roadmap `docs/roadmap_raw.txt:341-350` lists **nine** bullets (J1-J9), not eight. No file records an eight-item list; the only earlier count is "three joins" (pipeline-wired). The ninth is **J9 liquidation event time ↔ receipt time** — terminal bullet and the only join with no data source or normalizer. Identification is **INFERRED**, not diff-verified |
| Join status | **3 VERIFIED (smoke)**: J3 Deribit option↔underlying, J5 Deribit ref↔Delta execution, J6 event/receive/decision. **5 PARTIAL**: J1 (ticker proxy, no L2), J2 (no execution/fill events), J4 (fields only, no per-instrument OI/multiplier join), J7 (funding data, no settlement-time join), J8 (OI + publication fields, no join). **1 MISSING**: J9 |
| Join mechanism | `pit.py::asof_join()` is join-agnostic (keys, max age, event-time guard, leakage assertion). Only three named pairs are wired in `tools/phase2_pipeline.py::_pit_evidence()` (lines 1330-1379) |
| Production data | `D:\Crypto_Algo_Resources\data\phase2` — 10 layers, **0 files** |
| Reusable data | E: `datasets/` Phase 1 PAPER/derived CSVs (~4.2 GB, listed in the report); D: two smoke roots (live 8 datasets / manifest v8; historical 16 datasets / manifest v16) with verified checksums, Zstd Parquet and event-time ranges |
| Coverage verdict | Delta ticker/BBO/L2/trades-with-IDs/liquidations/funding-history and Deribit order book/liquidations are MISSING for 14 days; Deribit chain and funding exist as snapshots/13.96 d; Binance klines 14 d and funding 61 d are PROXY; Bybit funding 13.7 d, OI 16.6 h, trades 2 min are PROXY; OKX BLOCKED (DNS); Tardis BLOCKED (no account) |
| Roadmap tools | Phase 0-2 tools verified against `D:\Crypto_Algo_Resources\venvs\v33`: DuckDB 1.5.6, PyArrow 26.0.0, Pandera 0.34.1 (installed but unused), PyYAML, ccxt, aiohttp present; **Polars, NumPy/SciPy, websockets, DVC, python-docx, pydeps absent from the venv** (Polars/NumPy/SciPy exist only in system Python); Tardis/OKX/Prometheus/Grafana unavailable. Full 0-9 table in the report §4 |
| Phase 2 validation items | 11 VERIFIED, 4 PARTIAL, 2 MISSING (compression benchmark, liquidation semantics) — report §5 |
| Tests | Not rerun in this task (no code changed). Last suite result remains **6 failed / 59 passed** (2026-10-29) |
| Next task | One bounded task recorded below; not started |

---

## Phase 1 evidence verification — 2026-10-25

**Report:** `docs/PHASE1_EVIDENCE_VERIFICATION.md`. Bounded verification only; no code,
config, trading logic, acquisition or external review was run.

**Verdict:** the eight Phase 1 deliverables exist and the core diagnosis reproduces, but
`PHASE 1 COMPLETE` is corrected to **COMPLETE WITH DOCUMENTED LIMITATIONS**.

| Scope | VERIFIED | PARTIAL | UNVERIFIED | BLOCKED |
|---|---:|---:|---:|---:|
| Phase 1 requirements (21 rows: 10 task + 10 validation + 1 lineage) | 15 | 6 | 0 | 0 |
| Mandatory channel bullets (18 Delta + 14 Deribit + 19 derived) | 44 | 7 | 0 | 0 |

After correcting the two report-accuracy PARTIALs (A2, V6), the residual requirement
position is 17 VERIFIED / 4 PARTIAL: runtime BUY_CALL/BUY_PUT (A4), runtime PAPER
lifecycle (V8), failure-type separation for execution/infrastructure (V10), and
end-to-end lineage (L1). No requirement was marked BLOCKED; missing VPS logs are a
documented limitation, not an excuse for local claims.

**Phase 2 entry gate:** 0/7 fully met; 3 partial (#2 chain synchronization, #4 calendar,
#7 manifests); 4 not met (#1 Delta execution-price truth, #3 trade IDs/sequence,
#5 decision ledger + one traceable candidate, #6 forward labels). Local Phase 2
ingestion/PIT/quality work remains valid; strategy analytics and labels must not assume
the gate is satisfied. The roadmap permits documenting unavailable items and continuing
with unblocked analysis only.

**Document corrections applied here (details in the report §6):**
- daily journal table 2026-09-16 `86,231` → `85,631`; table total `712,978` → `712,378`;
- Delta matrix summary reconciled to 9 CONSUMED / 1 COLLECTED-BUT-UNUSED / 4 ABSENT /
  6 BROKEN = 20 rows;
- roadmap has 18 Delta bullets, not 20; 20 is the expanded matrix row count;
- “never mathematically reachable” → “not reached in the 712,378-row sample”;
- flip-disagreement full range `0.4%–33.535%`, not `14–21%`;
- R-07 multiplier/settlement are config/implicit assumptions, not exchange-ingested;
- R-15 has no IV-surface builder, but a design-only matched-GEX diagnostic exists;
- 28 weight points are deweighted on 712,377/712,378 rows; component fields are raw
  scores, not weighted contributions (219,783 zero / 426,680 nonzero / 65,915 blank);
- runtime artifacts predate the source commits; exact historical code/config version
  is unknown.

**Existing findings status:** PIT F1 fixed and verified; CodeRabbit major
`quality.py:51` fixed 2026-10-29 (P2-08); the four minors remain open;
`assert_no_leakage()` fail-open residual remains open but unreachable from the public
path. No new external review or upload.

**Next bounded task remains P2-08** (`quality.py:51` `CRITICAL_FLAGS` mismatch), with a
failing test first. Do not start production acquisition or Phase 2 strategy analytics
until the entry-gate items are resolved or explicitly waived.

---

## P2-10 fix — 2026-10-31 (historical candle pagination + archive freshness)

**Status:** COMPLETE at code/test/smoke level. Phase 2 remains **PARTIAL**; production
acquisition has not started. Evidence: `data/reports/phase2_p2_10_historical_20261031.txt`.

| Item | Result |
|---|---|
| Defect 1 (pagination) | Delta and Deribit 1m candles were fetched in one request per instrument, so each venue returned its cap: the 2026-10-24 root held exactly 4,000 Delta and 5,001 Deribit bars per instrument against 20,160 expected (14 d × 1,440) |
| Defect 2 (freshness) | `max_event_lag_ms` is a live latency budget but was applied to archive rows: 2,091/40,320 Binance klines and 366/366 Binance funding rows were `STALE_EVENT` → `PARTIAL` |
| Fix | New `storage/phase2/historical.py` (`plan_time_chunks`, `dedupe_rows`, `expected_bar_count`, `missing_intervals`, `ARCHIVE_CHUNK_MS = 2 days`); candles now collected in seven 2-day windows per 14-day range with `(symbol, event_timestamp_utc)` dedupe and per-instrument `bar_coverage`; `DatasetSpec.freshness_mode` (`live`/`archive`) limits `STALE_EVENT` rejection to live feeds while still recording `lag_ms`; seven archive datasets switched to `archive` with their artificial lag ceilings removed |
| Files changed | `storage/phase2/historical.py` (new), `storage/phase2/quality.py`, `tools/phase2_pipeline.py`, `tests/test_phase2_data_lake.py` — all still untracked |
| Tests | New 8 chunking + 4 archive tests: red = `ImportError: cannot import name 'historical'`; green = **12 passed**; Phase 2 file **47 passed**; full suite **6 failed / 71 passed** with the identical six Phase 1 baseline failures |
| Smoke (fresh D: root) | `D:/Crypto_Algo_Resources/tmp/phase2_p2_10_smoke`: Delta 40,320 rows (2 × 20,160, 7 chunks, 0 boundary duplicates, 0 missing intervals), Deribit 40,322 rows (2 × 20,161, 7 chunks, 12 inclusive-end duplicates removed), `stale_rows = 0` on all 16 datasets, 0 invalid/partial; Binance klines 37,440 (13/14 days), funding 366, aggTrades 100,000, Bybit 84/400/2,000 |
| Same-data A/B | Offline re-validation of the stored rows: klines 1,049 → 0 stale, funding 366 → 0 stale and 0 → 366 valid under `archive`; aggTrades and Bybit funding unchanged at 0 |
| PIT joins | 3 wired joins report `MISSING_INPUT` (historical-only root: no `*_live` inputs); 0 OK / 0 LEAKAGE / 0 ERROR; nothing forced |
| Known gaps | Binance daily klines for **2026-10-28** are absent upstream (HTTP 404 re-confirmed for BTCUSDT and ETHUSDT) → 1,440-bar gap per symbol, reported not filled; Deribit returns one extra leading bar per symbol from minute snapping (documented, not clipped) |
| Lint/types | Ruff: no new finding in production code (new `RUF007` in a new test replaced with `itertools.pairwise`); `historical.py` mypy-clean; 27 pre-existing mypy errors unchanged |
| Behavior not touched | No scoring, threshold, risk, execution, exchange-routing or live-freshness change; no J1-J9 wiring; no production lake write |

**Carry-forward defects (unchanged):** four CodeRabbit minor findings
(`lake.py:291-298`, `schema.py:250-253`, `sources.py:789`, `sources.py:238-242`);
`assert_no_leakage()` fail-open residual when `join_status` is absent (unreachable from
current callers); PIT provenance note — runtime artifacts predate the source commits.

---

## Exact Resume Point

**Current phase:** Phase 5 COMPLETE (2026-11-07). Next is Phase 6 — Walk-Forward Backtesting
& 30/90-Day Accumulation Validation, on explicit request.
**Status:** Phase 5 parity (7 levels), 17-class taxonomy, first-divergence investigator,
Prometheus/NTP/WS instrumentation and DuckDB joins are implemented and validated; Phase 4
replay, ledger, simulator and cross-checks remain complete; Phase 2 remains PARTIAL on vendor
data availability (J2/J9 `UNAVAILABLE_BY_VENUE`, J6/J8 `PARTIAL`); production acquisition has
NOT started and the production lake is still empty (bounded verification datasets only under
`D:/Crypto_Algo_Resources/data/phase2`).
**Safe state:** no acquisition process or background job is running; no partial download
exists; all Phase 5 evidence is under `data/reports/` on `E:`.

**First action next session (ONE task, do not start automatically):** **Phase 6 — Walk-Forward
Backtesting & 30/90-Day Accumulation Validation**, on explicit request only. Do not start the
live bot, submit orders, enable LIVE, begin production acquisition, or loosen any gate/threshold.
Phase 2 remains PARTIAL.

Phase 5 is complete: 7/7 parity levels exact (120/120 hash-equal, 0 mismatches), lossless journal
round-trip (720 comparisons), 17 DIFF classes (16 roadmap + 1 three-pillar) declared/reachable,
8/8 injected probes root at the lowest level, 9/9 checklist PASS, full suite **427 passed / 0 failed**,
evidence `data/reports/phase5_live_paper_vs_replay_parity_20261107.txt` and
`docs/PHASE5_COMPLETE_SUMMARY_REPORT.md`. Phase 4 (12/12 invariants, ledger hash
`a5d064efdfb1f47a939de1e17f70c6f3e9c77009f06cf3d40af8bb36aea993c5`) and Phase 3 remain complete,
and Phase 2's P2-08…P2-17 evidence is unchanged.

**First reads (in order):**

1. `docs/NEXT_SESSION.md` (this file) — Phase 4 section, then the Phase 5 roadmap Tools list
2. `data/reports/phase4_replay_and_execution_validation_20261106.txt` + `decision_ledger.parquet`
3. `replay/engine.py`, `replay/ledger.py`, `replay/reasons.py`, `replay/events.py`
4. `execution/phase4_simulator.py`, `execution/crosscheck.py`
5. `validation/phase4_reports.py`, `tools/phase4_run.py`
6. `tests/test_phase4_*.py`
7. `docs/TOOL_REGISTRY.md` (Phase 5 row) and `docs/ROADMAP_REQUIREMENTS.md` (P5 rows)

**Verify current truth before changing anything:**

```bash
git log --oneline -3
git status --short
"D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe" -m pytest tests/ -q
```

Expected: HEAD `bb75dc2`; **354 passed / 0 failed**; no commit for Phase 1-4.

---

## Phase 2 requirement status (P2-01…P2-09)

| ID | Requirement | Implementation / evidence | Status |
|---|---|---|---|
| P2-01 | Required storage layout created | 10 layers in `storage/phase2/lake.py`; root `D:/Crypto_Algo_Resources/data/phase2`; `init` verified | IMPLEMENTED — production data pending |
| P2-02 | Tardis access verified (account, coverage, cost) | Public site reachability only; no account, no purchase, API unused | BLOCKED — requires user authorization/purchase; coverage NOT verified |
| P2-03 | Delta native API/WebSocket/archive coverage mapped | REST endpoints probed and smoke-captured: products, ticker, trades, option chain, candles; **P2-13 added real incremental L2 via `ob_updates`** (snapshot + updates, sequence, CRC32 checksum, resubscribe) | MAPPED + smoke-verified — production coverage capture pending |
| P2-04 | Deribit native API/archive coverage mapped | instruments, perp ticker, book summary, option ticker, funding, chart, trades probed and smoke-captured | MAPPED + smoke-verified — 2-day candle chunking implemented 2026-10-31 (20,160 bars/instrument over 14 d) |
| P2-05 | Canonical event fields schema implemented | `storage/phase2/schema.py`, schema `2.0.0`; 33 roadmap fields + provenance/unit fields; null never coerced to zero | IMPLEMENTED + unit-tested |
| P2-06 | Mandatory joins implemented with PIT correctness | `storage/phase2/pit.py`; DuckDB ASOF on receive time; `MISSING/STALE/FUTURE_EVENT_TIME/JOINED`; leakage assertion; stale+future ordering fixed and regression-tested 2026-10-25; roadmap reconciled to **nine** bullets J1-J9 2026-10-31 — 3 smoke-verified, 5 partial, 1 missing (`docs/PHASE2_RECONCILIATION_20261031.md`) | IMPLEMENTED + unit/smoke tested; nine-join coverage incomplete; production acceptance pending |
| P2-07 | Proxy data permanently marked `proxy_only=true` | Normalizers set `proxy_only=true` and `live_signal_allowed=false`; quality gate flags untagged proxy venues | IMPLEMENTED + unit-tested — production proxy data pending |
| P2-08 | Missing data causes quality failure, not artificial zero | `storage/phase2/quality.py`; missing stays null; critical flags quarantine rows. Flag mismatch (CodeRabbit major M1) fixed 2026-10-29 and regression-tested: negative bid/ask size and negative open interest are `INVALID`, quarantined with originals preserved | IMPLEMENTED + unit/integration tested — production acceptance pending |
| P2-09 | Dataset manifest and checksums versioned | `ManifestStore` per-dataset versions, cumulative manifest, SHA-256 for raw/normalized | IMPLEMENTED + unit-tested — production manifests pending |

### Roadmap validation items (17)

Implemented at code/unit/smoke level: provenance; UTC conversion; separate
event/receive/local/ingest times; no future record in a decision; L2
snapshot-before-delta; duplicate detection; sequence-gap recording; crossed-book
detection; multiplier extraction; proxy permanent tagging; explicit missing-data
failure; versioned manifests/checksums.

Still pending: per-channel production coverage evidence; L2 reset fixtures; funding
sign/settlement verification; liquidation side semantics (no liquidation normalizer
yet); compression/partition benchmark.

---

## Completed this session

- `config/phase2.yaml` — lake root, 14-day/900s coverage, poll intervals, HTTP
  retry/rate limits, BTC/ETH definitions, PIT tolerances, proxy policy.
- `storage/phase2/schema.py` — canonical event schema 2.0.0 (33 roadmap fields plus
  provenance/unit fields; `coerce_row`; timestamp-unit conversion).
- `storage/phase2/lake.py` — 10 lake layers; immutable raw JSONL and exclusive blob
  capture with SHA-256; content-addressed Parquet/Zstd normalization; versioned
  per-dataset and cumulative manifests.
- `storage/phase2/quality.py` — dataset contracts, anomaly flags, quarantine counts,
  duplicate/sequence/L2/price-jump/proxy checks.
- `storage/phase2/pit.py` — point-in-time as-of joins with staleness and leakage
  outcomes; no interpolation or forward fill.
- `storage/phase2/sources.py` — Delta and Deribit native normalizers; Binance/Bybit
  proxy normalizers permanently tagged proxy-only.
- `tools/phase2_pipeline.py` — CLI `init|historical|live|report|all`; HTTP `Date`
  clock calibration (sandbox clock ~12.9 h behind UTC); retry/backoff/rate limits;
  bounded historical and live capture; PIT evidence; coverage report.
- `tests/test_phase2_data_lake.py` — 33 deterministic tests, all passing (7 PIT
  regression tests added 2026-10-25).
- Two bounded smoke runs on D: temp: 20-second live and 14-day historical.

## Tests actually run

| Command | Result |
|---|---|
| `pytest tests/ -q` (2026-10-24) | **6 failed / 50 passed in 3.34 s** |
| Tool-readiness/connection tasks (2026-10-25) | Project suite **not rerun**; the 2026-10-24 result stands. Only bounded read-only probes, CLI checks and codebase-memory indexing ran. |
| `pytest tests/ -q` (2026-10-25, PIT fix) | **6 failed / 57 passed in 2.66 s** — identical six Phase 1 baseline failures; PIT class **10 passed**, Phase 2 file **33 passed** (7 regression tests added) |
| `pytest tests/ -q` (2026-10-29, P2-08 fix) | **6 failed / 59 passed in 2.63 s** — identical six Phase 1 baseline failures; new quarantine class **2 passed**, Phase 2 file **35 passed** |

- 24 pre-existing tests + 26 Phase 2 tests = 50 at the 2026-10-24 baseline; 7 PIT
  regression tests added 2026-10-25 → 33 Phase 2 tests and 57 passing total.
- The 6 failures are exactly the known Phase 1 baseline failures; none was hidden,
  skipped, weakened, or modified:
  1. `test_freshness_and_backtest_truth.py::FreshnessSeparationTests::test_quiet_tape_does_not_mark_execution_feed_stale`
  2. `test_freshness_and_backtest_truth.py::FreshnessSeparationTests::test_stale_ticker_still_blocks_execution_freshness`
  3. `test_institutional_microstructure.py::DirectionalScoringTests::test_bearish_evidence_no_longer_suppresses_sell_score`
  4. `test_institutional_microstructure.py::DirectionalScoringTests::test_bull_and_mirrored_bear_have_equal_conviction`
  5. `test_institutional_microstructure.py::CrossExchangeDirectionTests::test_neutral_metric_is_not_confirmation_denominator`
  6. `test_institutional_microstructure.py::CrossExchangeDirectionTests::test_positive_absolute_price_is_not_automatically_bullish`

## Data paths

| Path | Content | Status |
|---|---|---|
| `D:/Crypto_Algo_Resources/data/phase2/` | Production lake, 10 layers | Initialized; **0 files** |
| `D:/Crypto_Algo_Resources/tmp/phase2_smoke2/` | 20-second live smoke: 8 datasets, manifest v8, 3 joins OK / leakage 0 | Smoke only |
| `D:/Crypto_Algo_Resources/tmp/phase2_hist_smoke/` | 14-day historical smoke: 16 datasets, manifest v16; candle coverage short (Delta 66.6 h, Deribit 83.3 h); 3 joins MISSING_INPUT | Smoke only |
| `D:/Crypto_Algo_Resources/tmp/phase2_smoke/`, `phase2_probe/`, `phase2_probe2/` | Earlier 20 s probes and endpoint discovery | Probe only |
| `E:/V33_Complete_Download/V 3.3/datasets/` | Phase 1 PAPER journals and derived CSVs (~4.2 GB): signals, reference prices, labels, L2 depth, shadow families | REAL Phase 1 artefacts, reusable for baselines only |

Full row counts, event-time ranges and per-dataset classification:
`docs/PHASE2_RECONCILIATION_20261031.md` §2.

No production dataset has been acquired. No incomplete/partial download exists.

### Smoke results (not acceptance evidence)

**Live 20 s:** Delta products 858; Deribit instruments 1,722 options + 2 perps;
Delta option chain 814 valid; Deribit chain 1,722 rows (103 missing BBO); Delta
trades 181 (22 stale); Deribit perp ticker 20; Delta ticker 40 (26 duplicate before
the dedupe patch). PIT: Delta ticker vs Deribit reference 34 JOINED / 6 MISSING;
Delta trade vs ticker 181 JOINED; Deribit option chain vs perp 1,722 JOINED; zero
leakage.

**Historical 14 days:** Delta perp/option products 241/858; Delta candles 8,000
(expected ~40,320 for two symbols); Delta trades snapshot 100 (94 valid, 6
duplicate); Deribit instruments 1,722 + 2; Deribit funding 672; Deribit candles
10,002 (expected ~40,320); Deribit trades 2,000 (1,493 valid, 507 sequence-gap
flags); ATM option tickers 8; Binance klines 40,320 (2,091 false `STALE_EVENT`);
Binance aggTrades 100,000; Binance funding 366 (all false `STALE_EVENT`); Bybit
funding 84, OI 400, trades 2,000.

---

## Pending fixes (ordered)

1. ~~**Candle coverage:** chunk Delta `/v2/history/candles` and Deribit
   `get_tradingview_chart_data` into 2-day windows (venue caps ~4,000/~5,000 bars).~~
   **DONE 2026-10-31 (P2-10):** seven 2-day windows per 14-day range; 20,160 bars per
   instrument; see `data/reports/phase2_p2_10_historical_20261031.txt`.
2. ~~**Archive staleness thresholds:** widen `max_event_lag_ms` for Binance
   klines/funding so expected archive age is not labeled `STALE_EVENT`; keep the
   actual lag recorded.~~ **DONE 2026-10-31 (P2-10):** replaced by
   `freshness_mode="archive"`; live budgets preserved and `lag_ms` still recorded.
3. **Deribit trade sequence:** verify whether `trade_seq` gaps are genuine venue
   semantics or sampling; document them; never repair.
4. **Delta trade identity:** public REST trades have no trade_id/sequence; the 6
   duplicate flags in the snapshot are expected. Keep the limitation documented; do
   not invent IDs.
5. ~~**Live ticker dedupe:** the per-symbol timestamp dedupe patch is applied but the
   20-second live smoke has not been re-run.~~ **DONE 2026-10-31 (P2-12):** live smoke in
   a fresh D: root — 38 raw ticker polls → 28 repeats dropped → 10 rows; trades 500 raw
   prints → 157 unique; live stale gate fired on 65 genuine old prints; 3 PIT joins
   leakage 0. Evidence: `data/reports/phase2_p2_12_live_20261031.txt`.
6. **Standalone report clock:** `report()` does not calibrate from HTTP `Date`;
   check any wall-clock fields it writes.
7. **Reference calendar:** Fed page failed with "certificate not yet valid" (sandbox
   clock); BLS `2026_sched.htm` returned 404. Retry with corrected clock or an
   official alternative; otherwise record PARTIAL.
8. **Liquidation semantics (validation item):** no liquidation normalizer or
   acquisition yet.
9. **Compression/partition benchmark (validation item):** Parquet/Zstd is used but
   no benchmark is recorded.
10. **Remaining join wiring:** J4 (option quotes ↔ OI ↔ expiry ↔ strike ↔ multiplier),
   J7 (funding ↔ actual settlement time), J8 (OI observation ↔ publication/update
   time) and the L2 side of J1 are not wired; J2 has no execution/fill events. See
   `docs/PHASE2_RECONCILIATION_20261031.md` §1.
11. **Requirement checklist:** `docs/PHASE2_REQUIREMENTS_CHECKLIST.md` not yet
    written (task #4); the join/dataset half is covered by the reconciliation report.
12. **Production acquisition + report:** run historical/live/report against the
    production lake; then PIT evidence, quality and coverage reports.
13. **Final verification:** `pytest tests/ -q`, ruff/mypy on changed ingestion code,
    docs/manifest update, checkpoint.

**CodeRabbit review (2026-10-25, not yet triaged):** one authorized review of the six
`storage/phase2` Python files found 5 issues — **0 critical, 1 major, 4 minor**. Major:
`quality.py:51` `CRITICAL_FLAGS` mismatch means negative bid/ask size and negative open
interest are not quarantined. Full report: `docs/reviews/coderabbit_storage_phase2_2026-10-25.md`.
No fixes applied; do not fold these into the ordered list above without explicit approval.

**P2-08 completed 2026-10-29:** the three generated flags were added to
`CRITICAL_FLAGS` and are regression-tested (see the P2-08 section above; evidence in
`data/reports/phase2_p2_08_negative_size_20261029.txt`). The four minor CodeRabbit
findings and the F1 API-hardening note were **not** addressed and remain open.

### Review finding F1 — PIT leakage bypass (FIXED + VERIFIED 2026-10-25)

**F1 — PIT leakage assertion bypass for stale+future rows** at
`storage/phase2/pit.py:67-73`: the status `CASE` tested staleness before future event
time, so a row that is both stale and future-dated was labeled `STALE`. `join_summary()`
counts leakage only from `FUTURE_EVENT_TIME`, so `assert_no_leakage()` passed.
Regression test:
`tests/test_phase2_data_lake.py::PointInTimeJoinTests::test_stale_and_future_event_is_leakage_not_stale`
with decision 10,000 ms; receive 1,000 ms; event 20,000 ms; `max_age_ms=1,000`.
Before fix: **1 failed / 9 passed** in the PIT class; actual `join_status="STALE"`,
`right_age_ms=9000`, `leakage_rows=0`, no assertion raised.
Fix: reordered the `CASE` so `FUTURE_EVENT_TIME` is tested before `STALE`; `MISSING`
(null receive timestamp) remains first. No other production change.
After fix: PIT class **10 passed**; Phase 2 file **33 passed**; full suite
**6 failed / 57 passed**, with the same six Phase 1 baseline failures. Ruff with the
pre-existing UP/I001 style rules isolated: **all checks passed**; mypy with
`--namespace-packages --explicit-package-bases --ignore-missing-imports`: **success**.
Evidence: `data/reports/phase2_pit_regression_20261025.txt`.
Residual local-review note (not fixed, not reachable from current callers):
`assert_no_leakage()` would silently pass a table lacking `join_status`; `asof_join()`
always emits that column, and Graft shows only `Pipeline._pit_evidence` and the tests
call the assertion. Tracked as an API-hardening follow-up, not a current leakage path.
Do not weaken leakage gates.

## Known blockers / limitations

| Item | Status |
|---|---|
| OKX | BLOCKED — `aws.okx.com` DNS `getaddrinfo` failed; `www.okx.com` timed out. No OKX data acquired. |
| Tardis | Reachability verified only; no account/purchase/API. Cannot claim coverage (P2-02). |
| Delta trade IDs / sequence | Not provided by public REST trades. |
| Historical L2 / tick order flow | REST captures are snapshots; candles cannot reproduce tick or L2 flow. |
| Delta/Deribit liquidation feeds | Not yet implemented. |
| Reference event calendar | PARTIAL — Fed/BLS fetch failures; Tardis page only. |
| Sandbox clock | ~12.9 h behind UTC; pipeline calibrates from venue HTTP `Date` headers (±1 s). |

## Git state

- Branch `master`, HEAD `bb75dc2` ("Phase 0 complete — classifiers, manifests,
  baseline evidence captured").
- No Phase 1/Phase 2 commit. No push/publish/deploy.
- Modified tracked files (2026-10-25 snapshot): `.gitignore` (earlier Graft cache entry,
  not changed by the tool-connection task), `AGENTS.md`, `docs/AUDIT_EVIDENCE.md`,
  `docs/CHANGES_AND_UPDATES.md`, `docs/DECISIONS.md`, `docs/MASTER_INSTRUCTIONS.md`,
  `docs/NEXT_SESSION.md`, `docs/PROGRESS.md`, `docs/ROADMAP_REQUIREMENTS.md`,
  `docs/TOOL_CAPABILITIES.md`, `data/reports/run_manifest.json`, plus the regenerated
  Graft files `graft/.graph/wiring.json` and `graft/INDEX.md`.
- Untracked Phase 2: `config/phase2.yaml`, `storage/phase2/` (`__init__.py`,
  `schema.py`, `lake.py`, `quality.py`, `pit.py`, `sources.py`),
  `tools/phase2_pipeline.py`, `tests/test_phase2_data_lake.py`.
- Untracked evidence: `data/reports/phase2_pit_regression_20261025.txt`,
  `data/reports/phase2_p2_08_negative_size_20261029.txt`,
  `docs/PHASE2_RECONCILIATION_20261031.md`.
- P2-08 changed only untracked files: three flag names in `storage/phase2/quality.py`
  and the new `NegativeSizeQuarantineTests` in `tests/test_phase2_data_lake.py`
  (plus the two added imports). No tracked Python diff.
- No background process is running; the test temp roots on D: are removed by the test
  fixture, and no `.claude-flow`/swarm state was created in the repo.
- Untracked Phase 1/other: `docs/PHASE1_*.md`, `data/reports/phase1_*`,
  `quant_knowledge/`, `INSTITUTIONAL_CRYPTO_QUANT_RESEARCH_KB/`,
  `Knowedge Power/`, `.ignore`.
- No secrets or bulk datasets in the repo; bulk data is on D:.

## Exact next action

1. **Phase 5 is COMPLETE (2026-11-07).** Live PAPER vs Replay parity: 7/7 levels exact
   (120/120 hash-equal, 0 mismatches, 0 missing), lossless journal round-trip (720 comparisons),
   17 DIFF classes (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE`) declared/reachable, 8/8 injected
   probes root at the lowest level, Prometheus 7 families + Grafana, NTP MEASURED + per-feed drift,
   WS reconnect/gap/warmup synthetic probe, DuckDB 4 joins, historical journal diagnosed; bounded
   Caveman review done DIRECTLY in-thread (no subagent) — no critical/major defect; 9/9 checklist
   PASS; full suite **427 passed / 0 failed**; evidence
   `data/reports/phase5_live_paper_vs_replay_parity_20261107.txt` and `docs/PHASE5_COMPLETE_SUMMARY_REPORT.md`.
2. **Next bounded task (do not start automatically):** **Phase 6 — Walk-Forward Backtesting &
   30/90-Day Accumulation Validation**, on explicit user request only. It must run chronological
   walk-forward (no random shuffle), purged cross-validation with embargo, and 30/90-day continuous
   accumulation reports, applying PBO/Deflated Sharpe where the sample justifies. Phase 2 remains
   PARTIAL on vendor data availability (J2/J9 `UNAVAILABLE_BY_VENUE`, J6/J8 `PARTIAL`), so do not
   claim a completed Phase 2 entry gate. No production acquisition, gate change, live bot, orders
   or LIVE enablement.

P2-12 (20-second live freshness/dedupe smoke) is complete:
`data/reports/phase2_p2_12_live_20261031.txt` — 8 live datasets, live mode preserved,
65 real stale trade rows flagged, ticker 28 repeats dropped, trades 500 prints → 157
unique, 3 live PIT joins OK with zero leakage; 17 focused tests passed. At that point Phase 2
was PARTIAL with production acquisition and six joins open — superseded by P2-17
(5 VERIFIED / 2 PARTIAL / 2 UNAVAILABLE_BY_VENUE; production acquisition still not started).

P2-10 (candle 2-day chunking + archive freshness) is complete and smoke-verified:
`data/reports/phase2_p2_10_historical_20261031.txt` (14 d → 40,320 Delta / 40,322
Deribit rows, `stale_rows = 0`, three wired joins `MISSING_INPUT` in a historical-only
root). The completed reconciliation (joins J1-J9, dataset inventory, roadmap-tool
coverage, missing-data acquisition manifest, Phase 1 carry-forward blockers) is in
`docs/PHASE2_RECONCILIATION_20261031.md`. Reuse both instead of re-inventorying.

**Backlog after that task (not started):**

- ~~Fix pending items 3-7, then a 20-second live smoke~~ — **live smoke done (P2-12)**;
  items 3, 4, 6, 7 remain.
- Acquire production data (real lake root `D:/Crypto_Algo_Resources/data/phase2`) —
  requires explicit approval; not started:
  - `python tools/phase2_pipeline.py historical --days 14`
  - `python tools/phase2_pipeline.py live --seconds 900`
  - `python tools/phase2_pipeline.py report`
  Use `V33_DATA_LAKE_ROOT` to isolate any further smoke run.
- Wire remaining joins J4, J7, J8 and the L2 side of J1; J2 has no execution/fill events.
- Write `docs/PHASE2_REQUIREMENTS_CHECKLIST.md`, update checkpoint docs and
  `data/reports/run_manifest.json`, run the final suite plus ruff/mypy, and report
  PARTIAL or COMPLETE exactly as evidence allows.

**Guardrails:** do not start the live bot, submit orders, enable LIVE, begin Phase 5 without
an explicit request, purchase Tardis/paid data, create accounts, upload private code,
push/publish/deploy, or stage secrets/bulk data. Do not lower quality gates or change
production scoring/risk/execution behavior.

---

## Phase 1 exit summary (retained)

| Item | Result |
|---|---|
| Architecture/dependency map | `docs/PHASE1_ARCHITECTURE_MAP.md` |
| Channel matrix | `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md` |
| NO_TRADE/gate map | `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md` |
| Baseline root causes | `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md` |
| Decision/log evidence | `docs/PHASE1_DECISION_LOG_EVIDENCE.md` |
| Phase 2 data requirements | `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` |
| Correction backlog | `docs/PHASE1_CORRECTION_BACKLOG.md` |
| Acceptance checklist | `docs/PHASE1_ACCEPTANCE_CHECKLIST.md` |
| Production code changed | None (`git diff --stat -- '*.py'` empty at Phase 1 exit) |
| Live bot/orders | None |

### Highest-severity findings carried forward

1. **C-01 (P0):** Delta official WS has no mark/last/index; futures execution price
   absent (2/626,201 reference rows non-zero).
2. **C-02/C-03/C-04 (P0):** Scorer asymmetry, neutral confirmation denominator,
   absolute-value directions, missing `_change_direction`.
3. **C-05 (P0):** Freshness conflation and unconditional `get_options_chain`.
4. **C-06 (P1):** Options PAPER bypasses execution intelligence/event risk/final
   freshness/EV; LIVE options remains fail-closed.
5. **C-07 (P1):** Five components (28 weight points) deweighted at runtime.
6. **C-12/C-14 (P1):** Journals lack gate-stage/lifecycle fields; metrics/trade
   journals never written; lifecycle DB empty; 1 corrupt row.

Runtime snapshot: 712,378 signals, all NO_TRADE; max score 74.54; 0 candidates;
0 trades; 130 Delta-stale kill activations; 1,132 process starts.

### Phase 1 runtime evidence inventory

| Artifact | Content |
|---|---|
| `data/reports/phase1_test_rerun.txt` | 6 failed / 24 passed baseline |
| `data/reports/phase1_probe.json` | Delta L1 field probe, scorer asymmetry, freshness |
| `data/reports/phase1_log_probe.json` | 712,378 signals; reasons; 626,201 reference rows; lifecycle DB |
| `data/reports/phase1_log_probe_reasons.json` | Reason categories; 1 corrupt row; mark/last presence |
| `data/reports/phase1_log_probe_scores.json` | Score distribution; source statuses; GEX flags |
| `datasets/PHASE10_GEX_PAPER_SIGNALS.csv` | 712,378 signal rows (2026-09-13…27 UTC) |
| `datasets/V33_EXECUTION_REFERENCE_PRICES.csv` | 626,201 rows; mark/last almost always zero |
| `logs/engine.log*` | 2026-09-22…27 IST; kill/restart/cross-gate frequencies |

Probe scripts: `D:\Crypto_Algo_Resources\tmp\phase1_log_probe*.py` (read-only).

## D-Drive environment state

| Resource | Path | Status |
|---|---|---|
| Python venv | `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe` | 3.12.10 |
| pytest | D-venv | 9.1.1 |
| duckdb / pyarrow / pandera | D-venv | 1.5.6 / 26.0.0 / 0.34.1 |
| ruff / mypy | D-venv | 0.17.1 / 2.4.0 |
| aiohttp / ccxt / pyyaml | D-venv | 3.14.5 / 4.5.88 / 6.0.3 |
| Tools dir | `D:\Crypto_Algo_Resources\tools` | Available |
| Data dir | `D:\Crypto_Algo_Resources\data` | Phase 2 lake initialized; empty |
| Cache dir | `D:\Crypto_Algo_Resources\cache` | Available |
