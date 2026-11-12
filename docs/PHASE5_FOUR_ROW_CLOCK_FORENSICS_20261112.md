# Phase 5 — four rejected reference rows, offline forensics

2026-11-12 · source checkpoint `98faf08` · **Phase 5 BLOCKED / INSUFFICIENT_DATA**.
Scope: only the four event-ahead-of-receipt rows in the recovered network-retry capture.
No capture, code change, tests, installation, download or timestamp repair performed.
Current folder/runtime/model exceptions remain bounded; permanent policy is unchanged.

## Provenance

Recovered read-only root **R**:
`D:\V33_Phase5_Evidence_Recovery\phase5_continuity_network_retry_20261110`.
Original recorded root **O**:
`D:\Crypto_Algo_Resources\tmp\phase5_continuity_network_retry_20261110`.
Relative paths below identify the files under R; embedded source paths still point to O.
Recovery relocation was not rewritten into any input record.

| File | SHA-256 independently computed this task |
|---|---|
| `reference/raw_immutable/binance/futures_aggtrades/date=2026-11-10/run=20261110T141131Z-9f8e93f3.jsonl` | `8a4e53509fd0c1dc18b4ade35e40bf562020dfcd617d7268f053239cdb764345` |
| `reference/normalized/binance/futures_aggtrades/date=2026-11-10/part-63e6197d53d271a2-1310rows.parquet` | `d2bf6b6b6063a34d543bcece6d73b7055dc93896f06eb7778fa5cb1c7f00384d` |
| `reference/worker_result.json` | `ea3135d223a6029edc9c958c612dffdd1412a37b0144489253c99b8d07bb2fa5` |
| `live/worker_result.json` | `0379278d6bd6f3fa4cbe2a4e841c24da7bb05c7cf6be593442adf5a37915dd1a` |
| `alignment_result.json` | `b3cccff0c395585cd5c2c5399e783f56f243930cea8e15cc3fa1b39872608ded` |

Raw and normalized file hashes match those recorded in the reference worker result.
The 1,310-row normalized file contains exactly four `event_timestamp_utc >
receive_timestamp_utc` rows and zero non-finite price/quantity rows. Each offending
event, receipt, trade identity and payload hash matches the raw response.

## Exact row evidence

All times are UTC, Unix milliseconds. Raw JSONL **line 3** is a 42-trade public
Binance BTCUSDT linear perpetual response, aggregate IDs 3514883764–3514883805:
`https://fapi.binance.com/fapi/v1/aggTrades?symbol=BTCUSDT&limit=1000&fromId=3514883764`.
Payload canonical SHA-256, recomputed and equal to all four normalized provenance fields:
`16774483b1124d62b26672b2289fd3950fd075ed9411c524bb0c0963f053d54c`.
This hashes the stored canonical JSON payload, not unavailable original HTTP wire bytes.

| Aggregate ID (= source_row_id) | Raw payload position / Parquet row (both 1-based) | Raw event T (ms) | Raw local receipt (ms) | Event − receipt | Disposition |
|---|---|---:|---:|---:|---|
| 3514883802 | 39 / 1039 | 1794319892943 | 1794319892917 | +26 ms | REJECT |
| 3514883803 | 40 / 1040 | 1794319892943 | 1794319892917 | +26 ms | REJECT |
| 3514883804 | 41 / 1041 | 1794319892943 | 1794319892917 | +26 ms | REJECT |
| 3514883805 | 42 / 1042 | 1794319892943 | 1794319892917 | +26 ms | REJECT |

For every row, event = **2026-11-10T14:11:32.943Z**; receipt =
**2026-11-10T14:11:32.917Z**. Normalized `local_timestamp_utc` equals receipt;
`raw_event_time` is the unchanged T string. Raw envelope `fetched_at_utc`,
`meta.actual_local_receive_ms` and `meta.local_receive_utc` agree with that receipt.
All aligned-event/aligned-receipt/guard columns are null. `data_status=REAL` and empty
quality flags identify captured source records, not permission to pass the adapter guard.

## Offsets and causal assessment

| Evidence | Recorded value | Meaning / limitation |
|---|---|---|
| Reference response metadata | `clock_offset_applied_ms=0`; `UNMEASURED_LOCAL_UTC` | Receipt is unshifted local wall-clock time; reference worker has no millisecond consensus estimate |
| Same response HTTP Date diagnostic | `Tue, 10 Nov 2026 14:11:32 GMT`; offset **−759 ms**; request duration **315 ms** | Second-resolution Date minus local request midpoint; not a calibrated millisecond correction, and not applied |
| Separate live worker, same capture | server-minus-local midpoint consensus **+190 ms**, MAD **4 ms**, six samples; guard margin **50 ms** | Positive here means local clock behind server consensus; summary lacks individual sample timing/RTT bounds binding it to this response |
| Consensus venue detail | Binance median +206.0 ms / MAD 18.0; Bybit +190.2 / 2.2; Deribit +191.0 / 7.5; two samples each | Supports clock-domain mismatch; dispersion/MAD is not a worst-case UTC error bound |
| Adjacent reference responses | wall receipts differ **563 ms**; recorded monotonic stamps differ **563 ms** | No observed inter-response wall-clock jump; monotonic stamp is taken during capture after fetch, not an independent UTC authority |

**Most consistent explanation (inference, not proven root cause):** the reference worker
uses the host's uncorrected receipt clock while Binance event T uses a server clock;
the independently recorded positive consensus offset is more than the 26 ms discrepancy.
All four share one response and event millisecond, consistent with a batch crossing this
clock boundary. A diagnostic-only addition of 190 ms gives receipt
`1794319893107` (**14:11:33.107Z**) and receipt−event **164 ms**. No such timestamp was
written or used for admission; this arithmetic does not prove valid freshness or PIT.

Alternative causes remain possible: exchange time-service versus matching-engine clock
differences, request-midpoint/network asymmetry, or local clock movement within the request.
No per-request monotonic start/end, OS synchronization history or original calibration
sample intervals establish a unique cause. Network delay alone on synchronized clocks
would ordinarily make receipt later; it does not explain a negative age by itself.
Millisecond rounding alone is insufficient to explain 26 ms. A normalizer time/unit
conversion error is not supported: exact integer T and receipt values match raw evidence.

Source semantics verified read-only: `tools/phase2_pipeline.py:198` stamps local receipt
after `resp.read`; `tools/phase5_capture.py:93` explicitly chooses `fetch.local_receive_ms`,
and records zero applied offset. Thus the HTTP Date diagnostic was not accidentally
substituted for receipt in this page. `storage/phase2/clock.py:160` estimates
**server−local**, while `align_table` at `:241` **subtracts** supplied offsets. Passing
the +190 ms summary directly as a receive offset would move receipt the wrong direction;
clock-domain/sign conversion must be specified before any proposed derived alignment.
The 50 ms margin is `max(50, 3×MAD)` (`clock.py:90`), not a demonstrated error bound.

## Fail-closed disposition and remaining blocker

`replay/reference_trades.py:108` rejects the **whole file** if any event exceeds receipt;
`select_reference_trades` records REJECTED before interval eligibility is evaluated.
The saved `alignment_result.json` independently records the same rejection and **zero
admitted reference events**. This task rechecked the predicate and saved result, without
executing the adapter against relocated recovery paths or bypassing its root guard.

The offending receipt is 6,381 ms before the options/book receipt intersection begins
at `1794319899298`; this explains how an earlier bad page blocks file-wide admission
even for a later requested interval. It does not authorize filtering away the anomaly
or treating the remaining file as accepted. Retain raw evidence unchanged and quarantine
the file for acceptance; no clamping, guessed receive times, tolerance relaxation or
retroactive promotion. Repeated retrieval could not recreate original availability.

**Resolved:** exact four identities/timestamps, raw→normalized linkage, hashes, applied
offset (zero), diagnostic offsets, and the mechanism for whole-file refusal.
**Unresolved:** a time-bounded clock-domain/uncertainty contract permitting derived
alignment. Phase 5 remains BLOCKED, regardless of the plausible clock explanation.
Next bounded task, only if requested: specify offset sign/domain, calibration validity
interval and conservative uncertainty requirements using this evidence; if not provable,
retain rejection. Do not repeat this four-row extraction or start capture automatically.

## Execution record

Used PowerShell source/JSON reads and Git status; installed approved Python
`D:\V33_Runtime\venv\Scripts\python.exe -B -` with inline read-only Polars filters,
stdlib JSON/SHA-256 and UTC conversion. Predicate: `event_timestamp_utc >
receive_timestamp_utc`; cross-check raw line 3 by aggregate ID and exact integers.
Graft INDEX consulted; CLI unavailable as already documented, source anchors used.
Provenance: genuine stored public responses, inspected offline; no synthetic inputs.
No imports of network collectors, no network calls, tests, code/data changes or Git
mutations. Report and short progress/handoff additions only; earlier uncommitted work
and backups preserved. This report is forensics, not real-market acceptance or a test PASS.
