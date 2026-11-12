# Pending requirements — Phases 2, 4 and 5

2026-11-12 · `D:\V33_Algo_Final` · inventory only, against local recovery handoff
and current source. **Phase 2 PARTIAL; Phase 4 institutional acceptance PARTIAL;
Phase 5 BLOCKED / INSUFFICIENT_DATA.** No code changes, tests, collection or downloads.

## Authority and interpretation

Original roadmap: `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx`, SHA-256
`1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6`
(hash rechecked); extracted Phase 2/4/5 requirements at `docs/roadmap_raw.txt:280,559,687`.
`docs/DECISIONS.md:136` DEC-017 supersedes original Binance/Bybit proxy-only wording.
Current recovery handoff supersedes older blanket completion claims and stale Phase 2 rows
in `docs/ROADMAP_REQUIREMENTS.md:67`. Current-model/project exceptions are task-scoped;
permanent model rules are unchanged.

IDs P2/P4/P5 and J1–J9 below are existing project IDs. `VC-n` means the numbered
validation bullet within that phase's original roadmap, **a locator, not a new defect ID**.
I = implementation/contract gap; D = data availability/provenance gap; E = acceptance
evidence gap. BLOCKED does not imply that existing scaffolding is absent.

## Phase 2

| Requirement / status / gap kind | Existing code or recorded evidence | Missing acceptance evidence | Dependency |
|---|---|---|---|
| P2-01, P2-03, P2-04 / PARTIAL / D,E | `storage/phase2/lake.py`; native normalizers `sources.py:201,504,691`; bounded acquisition evidence in `NEXT_SESSION.md` P2-17 | Per-channel sustained, synchronized coverage and production manifests; bounded capture is not full native history | Clock/units contracts, then separately authorized acquisition; historical holes cannot be generated |
| P2-02 / BLOCKED / D,E | Registry documents public Tardis reachability only; native acquisition exists in `tools/phase2_pipeline.py` | Account, venue/product coverage, licence and cost acceptance; no verified paid access | Operator/provider authorization, only if native sources cannot meet requirements; no purchase required by this inventory |
| P2-05 + P2-06/J6 + VC-2/4/5 / PARTIAL / I,D,E | `schema.py`; `pit.py:140,173,196`; `clock.py:107,160,241`; Deribit summary sets `event_ts=None` at `sources.py:714` | Valid event/receipt/decision semantics for timestamp-less snapshots; no missing event time promoted to observed event time | Explicit timestamp contract; raw source fields and receipt evidence |
| P2-06/J8 / PARTIAL / D,E | `sources.py:184` records interval-end publication basis; `NEXT_SESSION.md` P2-17 reports 976/976 joins, PROXY_ONLY | Genuine vendor publication/update time, not interval-end inference | Source supplying publication evidence or continued explicit unavailable/proxy status |
| P2-06/J2 / BLOCKED (UNAVAILABLE_BY_VENUE) / D,E | `pit.py:276` unavailable status; recorded P2-17 has no usable Delta execution dataset; simulator exists | Actual execution-event ↔ market-state availability and latency evidence | Permitted existing read-only records/provider; never place orders to satisfy this item |
| P2-06/J9 + VC-13 / BLOCKED / D,E | Recorded P2-17 includes documented-shape liquidation normalizer/join checks, but no venue dataset | Genuine liquidation event/receipt pairs and source-specific side semantics | Usable permitted feed with actual events; zero events or fixtures cannot prove semantics |
| P2-05 + VC-11; D-13 input contract / OPEN / I,E | `sources.py:726` copies `mark_iv`; `options_exposure.py:97` consumes it as decimal sigma; exposure call at `replay/engine.py:525` | Explicit native IV unit conversion and source→consumer test; multiplier/expiry/spot-or-forward consistency through replay | Instrument specifications and canonical unit contract; do not infer units by magnitude |
| VC-16 (compression/partition benchmark) / OPEN / E | `lake.py:294,301` writes Zstd/partitioned Parquet | Reproducible size/read/write benchmark on a declared stored sample | Existing authorized sample and bounded benchmark, later task; no installation needed |
| P2-09 + roadmap DVC tooling / PARTIAL / I,E | `lake.py:323` versioned SHA-256 manifests; registry explicitly says custom manifests used, DVC not integrated | Production coverage manifests; documented DVC integration or explicit accepted alternative | Accepted dataset snapshot and tool-policy decision; do not reinstall DVC |
| ARCH-06 / PARTIAL / E | `sources.py:73` proxy mapping; `replay/reference_trades.py:79` preserves file/unit evidence; current progress still records ARCH-06 unasserted | End-to-end proof of all required proxy mapping fields on decision inputs | Canonical source→loader mapping; keep original historical proxy tags |

Do **not** reopen implemented schema, layout, P2-07 tagging, P2-08 quarantine or manifest
machinery as missing code. Later P2-17 evidence supersedes the 2026-10-31 matrix:
J1/J3/J4/J5/J7 are VERIFIED **on bounded captures**, J6/J8 PARTIAL, J2/J9 unavailable.
Funding settlement logic exists (`sources.py:127,145`); its remaining new-run acceptance
belongs to concurrent OI/funding below. L2 bootstrap/reset, candle pagination and dedupe
also have later evidence; old checklist gaps are not automatically current defects.
Tardis/OKX access and the legacy event-calendar limitations remain documented availability
constraints, not reasons to duplicate working collectors. Calendar capture/parser exists
at `tools/phase2_pipeline.py:1419`; complete calendar coverage is not proven by that parser.

## Phase 4

| Requirement / status / gap kind | Existing code evidence | Missing acceptance evidence | Dependency |
|---|---|---|---|
| P4-01/P4-02 + source chronology / PARTIAL / I,D,E | Replay determinism/PIT machinery exists; **legacy** `tools/phase4_run.py:70` clamps event time to receipt; chain mapping at `:161` uses receipt for both clocks; OI/funding at `:195,215` use event + declared 1,000 ms lag | A real-data path retaining raw time and actual availability, with assumptions kept diagnostic; deterministic output cannot validate assumed timestamps | P2-J6 clock contract; actual receipt evidence; do not silently apply legacy transformations to acceptance inputs |
| P4-03 + D-13 / PARTIAL / I,E | `options_exposure.py:77`, `replay/engine.py:525,555`; audit payload and `parity/score_reconstruct.py:97` consume reconstructed exposure | Validated units and end-to-end real-source exposure→ledger→score results; reconstruction is not original-source identity | IV/specification contract, source availability and usable options observations |
| P4 confirmation VC-6/12 + ARCH-01 / PARTIAL / E | `replay/engine.py:372` preserves D-14; `:495,597` preserve D-16; production scorer mapping at `:1072`; PAPER calls same engine via `parity/paper_adapter.py:164` | Independent production-path/confirmation acceptance with positive, negative and missing genuine channels; shared-kernel parity proves orchestration, not independent model truth | Same valid all-pillar input window and documented production mapping; preserve existing fixture safety evidence |
| P4-04/P4-05 / implementation complete; real calibration PARTIAL / D,E | `execution/phase4_simulator.py:155,265,427,437`; shortfall fields `:105`; bounded cross-checks `execution/crosscheck.py` | Actual execution/ack/fill/queue evidence to calibrate modeled latency, fills and costs; no claim simulator fills are observed fills | J2 venue-record limitation; existing read-only execution records if available |

No finding here withdraws the earlier deterministic replay, simulator or cross-check tests.
D-14/D-16 are fixed CODE/UNIT, **not open implementation defects**. Their real-data
acceptance still depends on genuine reference flow and fresh complete channels.

## Phase 5

| Requirement / status / gap kind | Existing code or recorded evidence | Missing acceptance evidence | Dependency |
|---|---|---|---|
| P5-01 + VC-4/6 clock alignment / BLOCKED / I,D,E | Strict event≤receipt refusal `reference_trades.py:79`; offset/guard infrastructure `clock.py:241`, `pit.py:196`; continuity report §5C records 4 future-event rows, max 26 ms | Same-run measured clock uncertainty/freshness contract explaining admission or refusal; never clamp raw times to pass | Smallest task below; existing measurements are diagnostic, not permission to backdate |
| P5-01 + VC-1/6 options semantics / BLOCKED / I,D,E | `sources.py:691` preserves absent venue time; `phase5_capture.py:189` reports missing timestamps | Independent Deribit event-vs-response semantics and valid freshness assessment; receipt overlap alone insufficient | P2-J6 and D-13 units; timestamp-capable source or explicit continued limitation |
| P5-01 + ARCH-04 concurrent OI/funding / BLOCKED / I,D,E | Legacy `phase4_run.py:195,215` modeled receipts; `reference_trades.py:186` removes other-venue slow context; continuity report §5B has 3 OI observations and repeated funding settlement observations, not 3 settlements | Actual availability-preserving concurrent same-venue OI/funding loaded into new-run decisions; correct settlement identity, warm-up and freshness | Clock contract, preserved receipts and venue-consistent loader wiring; Bybit fallback cannot borrow Binance OI/funding |
| P5-01 + VC-1/3/5 sustained continuity / PARTIAL / D,E | `reference_pagination.py:24,58` checked cursors; `phase5_capture.py:42`; `parity/reconnect.py:167` | Sustained fresh throughput/backlog, reconnect/reset and continuity evidence across accepted channels; Bybit continuity not inferred from Binance | Above clock/semantic/channel gates; historical gap recovery cannot recover original receipt times |
| P5-01 real L1–L7 acceptance / BLOCKED / I,D,E | Seven comparators/checklist `tools/phase5_run.py:558`; capture validator `phase5_capture.py:205,252` deliberately retains BLOCKED/zero complete overlap | Independently supported all-pillar PIT overlap and L1–L7 evidence under identical window/config/model/order; report describes 900 s capture / 600 s assessment, not a completed run | Previous four rows; acceptance evaluator must prove criteria, not simply change BLOCKED to PASS |
| P5-03 historical incident replay / PARTIAL / D,E | `parity/historical.py:668` detects no matching-window replay overlap; journal diagnosis and first divergence already implemented | Contemporaneous raw events/receipt clocks for the old PAPER journal; counterfactual diagnosis cannot establish historical event parity | Historical records, if recoverable; otherwise retain explicit non-replayable limitation |

P5-02 taxonomy is implemented (17 classes); P5-03 injected first-divergence diagnosis and
P5-01 orchestration parity retain their existing bounded evidence. None is a new coding
backlog. Reconstructed D-13's unknown 21st historical test and the incomplete optional full
rerun are recovery-evidence limitations, not proof that a market acceptance gate passed.

## Next smallest executable task and order

1. **Offline clock-contract decision table for the rejected capture only.** Inspect the
   existing continuity §5C raw/receipt metadata and measured offset/uncertainty evidence;
   trace `reference_trades.map_file`, `clock.align_table` and `pit.pit_join`. Produce a
   row-level explanation of the four rejected events (or explicitly report inaccessible
   evidence), preserving both raw clocks. Specify which derived guard could be justified
   and what remains unknown. No collection, gate change or timestamp rewrite. Exit:
   reproducible evidence table and explicit acceptance/refusal contract; still BLOCKED
   if the uncertainty evidence is insufficient. This is smaller than a fresh capture.
2. Resolve timestamp-less Deribit semantics and explicit IV/specification units; then
   separately implement/verify an availability-preserving concurrent slow-reference loader.
3. Only with those contracts accepted, assess bounded synchronized continuity, throughput,
   freshness and all-pillar overlap, then real L1–L7 PAPER parity. No automatic capture is
   authorized by this inventory. J2/J9 or irrecoverable old receipts stay unavailable.

## Evidence boundary and tool use

Reused completed audits; source reads verify only pending contracts and current anchors.
Tools actually used: PowerShell reads, `rg`, Git status, `Get-FileHash`; Graft INDEX read,
CLI unavailable per current environment/handoff, so source fallback. No tests or data tools
executed; no installations, network access, historical downloads, orders, staging, commits,
merge or push. No real-market measurements were repeated. All quoted capture results are
historical report evidence, not fresh validation. Source code and backups unchanged.

Docs changed: this inventory, short progress pointer, and NEXT_SESSION refinement. Existing
untracked `backtesting/data/` preserved. Permanent rules request progress updates; the user's
documentation-only scope is respected with no code or policy edits.
