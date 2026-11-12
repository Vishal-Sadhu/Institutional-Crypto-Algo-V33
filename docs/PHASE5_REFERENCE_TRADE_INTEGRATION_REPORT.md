# Phase 5 reference-trade integration and synchronized capture

Date: 2026-11-10. Executor: OpenAI Codex. Python:
`D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe`.

**Adapter implemented and regression-tested; bounded public capture executed.
Phase 5 acceptance remains BLOCKED / INSUFFICIENT_DATA.**

## Changes and safety boundaries

- NEW `replay/reference_trades.py`: approved-root discovery, Pandera-validated mapping of
  REAL Binance/Bybit normalized native linear perpetual observations, receipt/event-time
  preservation, stable ordering, duplicate/conflict checks, ID-gap diagnostics, and
  Binance-first selection with an explicit whole-window Bybit fallback reason.
- `tools/phase4_run.py::load_events(reference_roots=None)`: adds that adapter to the loader
  used by Phase 5. Discovery is bounded to normalized reference datasets under existing
  D: lake/tmp roots and project datasets, rather than scanning environments/backups.
  Only events compatible with the existing market window are admitted. Historical windows
  do not expand to include later captures. Statistics include candidate paths/rejections,
  selected venue, eligibility and fallback reason. The old five-channel loader is retained.
- NEW `tools/phase5_capture.py`: runs the existing `Pipeline.live()` and `Pipeline.l2()`
  concurrently with the missing reference channel, using existing HttpClient, normalizers,
  RawWriter and NormalizedWriter. No duplicate Deribit or Delta collector was created.
  Reference data is public REST aggregate/recent trades, not a claimed lossless WS tape.
  Captures have 10..900 second limits, default 30 seconds, fresh D: run directories,
  PAPER child environments, bounded HTTP calls and a duration+120 second outer deadline.
  Only this workflow's own child processes are stopped at the deadline; no service persists.
- `tools/phase2_pipeline.py`: Deribit's chain cadence reads the existing configuration
  value instead of hardcoding 60 seconds. The existing default remains 60 seconds;
  this workflow explicitly requests 3 seconds. Recorded cadence reflects that setting.
  Delta's chain cadence and all existing freshness/risk thresholds remain unchanged.
- NEW `tests/test_reference_trade_integration.py`: 18 UNIT_TEST_ONLY cases, including a
  Hypothesis receipt-time property and missing-chain-event-time acceptance refusal.

Source anchors: `replay/reference_trades.py:36,43,63,133`;
`tools/phase5_capture.py:30,41,150,159,241`; loader integration immediately before
`stats['total_events']`. Exact current spans are in the refreshed Graft graph.

No changes to `replay/engine.py`, InstitutionalScorer, independent score reconstruction,
execution safety, D-14's venue separation, D-16's `all_five_valid`, or Phase 6/7.
No authenticated API, order endpoint, credential requirement, ML training or installation.

## Trade contract and real loader evidence

The adapter explicitly supports BTCUSDT/ETHUSDT native BASE quantities for Binance USD-M
and Bybit linear perpetual references. It does not infer unknown product multipliers or
convert quantities into Delta contracts. Evidence URLs accompany the declared native-unit
contract. Live readiness additionally fetched public product metadata and verified BTC
base, USDT quote and perpetual contract type; that response is retained in raw JSONL.

Required fields include source venue/product, REAL data status, original proxy permissions,
non-null event/receive time, non-empty trade ID, recognized aggressor, finite positive price
and non-negative native size. Non-unit declared multipliers, inverse types or non-USDT
declared quote/settlement currencies are refused. Pandera schema validation actually ran on
both historical and new captured Parquet data, rather than being import-only evidence.

Archival rows retain original retrieval receipt times and `proxy_only`/`live_signal_allowed`
flags. Mapping is distinct from live admission: a recently downloaded old print cannot
become fresh flow. Admission requires known receipt inside the requested interval and both
event/receipt age compatibility; no default clock shift or historical arrival is invented.
Canonical payloads carry normalized-file SHA-256, raw source path/payload hash when present,
original row/sequence identities, native units and `execution_allowed=False`.

Duplicate trade IDs are deduplicated deterministically; conflicting values are rejected.
Files/venues are never silently mixed. Binance aggregate-ID gaps are counted inside the
sample; Bybit cross-sequences are not treated as unique trade IDs or contiguous print IDs.

Actual real-data execution:

- Mapped all **102,000 BTC historical rows** from the four previously audited files without
  modifying them: 50,000 Binance + 1,000 Bybit in each smoke case. No duplicate IDs dropped.
- Production CVD agreed with an independent DuckDB DECIMAL(38,12) signed-volume calculation
  on these mapped events; maximum error **4.2177816794719547e-10** native BTC quantity.
  This bound is separate from the unchanged Phase 5 score tolerance of `1e-6`.
- Executed the Phase 5 loader against its existing November 1 market window. It now discovers
  the stored tapes, but admits **zero** contemporaneous reference events, correctly returning
  INSUFFICIENT_DATA. At the first check five candidate files existed; subsequent captures add
  candidates without changing the old window. No archive was retimed to force eligibility.
- The synchronized capture's new Binance tape was separately consumed by the same adapter:
  **166 eligible events** in the first smoke's bounded options/book interval.

## Two bounded real captures

All bulk/raw/normalized data is on D:. Project evidence contains metadata/results only.
Both captures used public market endpoints and ran the three workers concurrently, with
all workers returning 0 and no thread/collector errors. These were **20-second wiring
smokes**, not the 900-second collection or a 600-second acceptance sample.

### First smoke: positive short alignment

Root: `D:/Crypto_Algo_Resources/tmp/phase5_synchronized_smoke_20261110`.

- Binance primary: **1,167** unique observed aggregate trades; **8,833** overlapping-poll
  duplicates dropped; **0** missing aggregate IDs inside the observed retained range.
  Actual reference receipts: **2026-11-10 13:24:10.797 - 13:24:26.838 UTC**.
- Delta L2: **73** accepted rows (1 snapshot, 72 updates), zero sequence gaps, checksum
  errors, reconnects, liveness gaps, invalid books or updates-before-snapshot.
- Deribit BTC chain: **6,132** rows. No venue event timestamp supplied by this endpoint.
- Options/book receive-range intersection: **12,498 ms**. This was the two-channel number
  in the progress update, not a fully validated three-pillar interval.
- Exact **three-channel receipt-range intersection**:
  **2026-11-10 13:24:16.604 - 13:24:26.838 UTC**, **10,234 ms**.
  This is an intersection of genuine observation ranges, not continuous event-time proof.
- At three sampled decisions, all three channels were receive-fresh under unchanged
  5,000/2,000 ms budgets; DuckDB ASOF and Polars backward ASOF selected identical receipts.
  No future-time violations appeared in these checks. Chain event-time validation remains
  incomplete because the venue event field is null, even where the ASOF status is JOINED.
- Eligible reference-window CVD: **-4.783** BTC native quantity; independent decimal result
  **-4.783000000000**; absolute difference **1.509903313490213e-14**.

### Final-code smoke: a real continuity failure, correctly quarantined

Root: `D:/Crypto_Algo_Resources/tmp/phase5_synchronized_final_smoke_20261110`.

- Binance primary: **10,585** distinct observed aggregate trades; **7,429 missing aggregate
  IDs** between observed ranges during the busier market. REST polling of the latest 1,000
  prints did not cover every print. Zero conflicting duplicates, stale polls or HTTP-poll
  gaps above five seconds were recorded; transport success is not tape completeness.
- The collector marked this new normalized tape **INVALID** with
  `REFERENCE_TAPE_GAP_OR_CONFLICT`. Raw genuine observations are preserved unchanged.
  The adapter rejected the quarantined file and admitted **zero** reference events.
  No synthetic gap repair, Delta substitution or partial-data success was applied.
- Delta L2: **60** accepted rows, 1 snapshot + 59 updates; zero sequence/checksum/reconnect/
  invalid-book/liveness failures. Deribit BTC chain: **6,132** rows.
- Options/book receipt-range intersection: **13,686 ms**. No accepted three-pillar interval
  follows from this: the reference tape failed continuity and the chain event clock is absent.
- Result: **INSUFFICIENT_DATA**, Phase 5 **BLOCKED**. Binance live primary was exercised;
  Bybit live fallback was **NOT RUN**, since primary HTTP endpoints were reachable. Bybit
  historical mapping and explicit fallback selection were covered by real files/unit tests.

The first capture predates the added gap-quarantine telemetry; its retained ID-range check
found zero gaps. Both captures and their results are preserved. The final capture demonstrates
why endpoint reachability and successful polling cannot be promoted to complete tape evidence.

## Clock and freshness evidence

- Existing live collectors measured a multi-venue body-time consensus: first run offset
  **+191 ms**, MAD **15 ms**, six samples; final run **+192 ms**, MAD **49 ms**, six samples.
  These measurements and their uncertainty are retained; they are not fabricated zero offsets.
- Existing Phase 2 collectors apply their recorded clock calibration. The new reference
  collector preserves **unshifted local UTC receipt**, local monotonic receipt per envelope,
  and diagnostic HTTP Date offsets. Its local UTC offset remains **UNMEASURED**, not measured
  zero. `clock_offset_applied_ms=0` means no correction was applied, not proof the clock is exact.
- The alignment validator applies **no timestamp transformations**. It reports raw/retained
  event/receipt bounds and independently checks PIT availability. Its zero future-reference
  findings do not remove cross-clock uncertainty or the missing Deribit event-time contract.
- Verified complete institutional three-pillar coverage remains **0 ms**: the required
  event-clock, continuous tape, duration and OI/funding contracts have not all passed.
  Actual short receive-time overlap now exists; the earlier global ZERO-overlap statement
  must therefore be read as historical coverage, not as the current new-capture inventory.

## Tests, review and tools

Commands executed with the exact D: runtime (TEMP/TMP on D:, no bytecode/pytest cache):

```powershell
$py = 'D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe'
& $py -m pytest tests/test_reference_trade_integration.py tests/test_phase5_parity.py tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py -q -p no:cacheprovider
& $py -m pytest tests/ -q -p no:cacheprovider
& $py -m ruff check replay/reference_trades.py tools/phase5_capture.py tests/test_reference_trade_integration.py --select F --output-format concise
& $py tools/phase5_capture.py --root D:\Crypto_Algo_Resources\tmp\phase5_synchronized_final_smoke_20261110 --seconds 20
```

- Focused: **135 PASS**, 6 subtests, **18.33 s**.
- Final full regression: **557 PASS / 0 FAIL / 8 warnings**, 6 subtests, **40.70 s**.
- Ruff F checks: **PASS** on the three new code/test files.
- Warnings remain constant-input correlation, Nautilus timestamp deprecation and duplicate-
  cluster convergence. Unit fixtures/Hypothesis inputs are labelled UNIT_TEST_ONLY and kept
  separate from actual public captures/historical data. No test tolerance was increased.
- In-thread independent review compared existing files with the verified checkpoint, checked
  timestamp/proxy preservation, duplicate conflicts, invalid-quantity guards, selection of one
  venue, capture deadlines, and the real failed-continuity case. No separate agent or external
  source upload was used. Old institutional scorer/replay safety files are unchanged.

Tool Usage Matrix (status / execution evidence):

- **Graft USED**: ask/skeleton spans, source verification and deterministic `graft build`;
  238 files / 4,042 nodes / 10,331 edges, five files parsed and 233 cache replays.
- **Python + existing public exchange clients USED**: HttpClient/ClockState, existing live
  and Delta L2 collectors, source normalizers and lake writers actually captured the data.
- **Pandera USED**: strict non-null trade schema checks on mapped real files and adversarial
  unit fixtures. **PyArrow USED** through real canonical Parquet writing/Arrow PIT tables.
- **Polars USED** for real discovery/filter/sort/dedup and independent ASOF; **DuckDB USED**
  for ASOF and independent native-quantity decimal CVD, not imports alone.
- **pytest/Hypothesis/Ruff USED**: executed commands/results above. **SHA-256/Git/ECC patterns
  USED**: checkpoint, unchanged-input verification, status/source diff and focused review.
- **Unavailable**: codebase-memory/Context7 MCP not exposed; Graft plus source used. No
  missing runtime dependency or installation required. No private account access requested.
- **Skipped**: CodeRabbit (external upload not authorized); Tardis/bulk archives (not needed);
  NTP (venue-clock diagnostics used; no full clock acceptance claim); MLflow/DVC mutations,
  ML/training/regime tools and execution-engine reruns (unrelated to this bounded repair).

## Deliverables, Git and next task

Metadata/results: `data/reports/phase5_reference_integration_20261110/` with manifest/hashes.
Full captures stay in the two D: directories above. Verified pre-edit checkpoint:
`D:/Crypto_Algo_Resources/backups/phase5_reference_integration_20261110` (six files + manifest).

Exact authored source changes: `replay/reference_trades.py` (new), `tools/phase5_capture.py`
(new), `tools/phase4_run.py`, `tools/phase2_pipeline.py`,
`tests/test_reference_trade_integration.py` (new). Documentation: this report,
`docs/MASTER_PROGRESS_SUMMARY.md`, `docs/NEXT_SESSION.md`, and a bounded new integration
entry in `docs/TOOL_REGISTRY.md`. Graft regenerated its derived graph/index/cards.
No changes to `tools/phase5_run.py`, raw historical evidence or the score-parity fix.

Git remains master / HEAD `bb75dc2`; extensive pre-existing untracked Phase 2-6 code remains.
No staging, commit, push, clean/reset/checkout, deployment or lasting background process.

Remaining blockers: reference REST snapshot continuity (observed gap), insufficient duration,
unverified cross-clock alignment, missing Deribit vendor event timestamps, no concurrent
validated OI/funding in this workflow, and full Phase 5 replay/report consumption of the new
run. The legacy runner still targets its old five-channel market sources; this change adds
reference discovery, not automatic promotion/replacement of those sources. The standard
Phase 5 runner/checklist was NOT re-certified. Phase 6/7 blockers remain.

Next bounded task: replace the snapshot-only reference acquisition with a continuous public
stream or bounded gap-checked pagination, retaining this adapter and raw contract. Validate
Bybit fallback and source clock/Deribit event-time semantics, capture concurrent OI/funding,
then run the declared 900-second / 600-second assessment and independent Phase 5 acceptance.
Never reuse the quarantined final tape as a valid reference or loosen gates. STOP.
