# Phase 5 reference continuity repair

Date: 2026-11-10. Executor: OpenAI Codex. Runtime:
`D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe`.

**Bounded pagination repair verified on real data. Phase 5 remains BLOCKED / INSUFFICIENT_DATA.**
All 7,429 previously absent aggregate records were obtained from Binance for forensic
verification. Their historical live arrival times were not recovered. The original failed
capture remains immutable and quarantined. No data was invented, retimed or substituted.

## 1. Scope, rules and checkpoint

Read AGENTS, PERCH, permanent rules, original DOCX Phase 5 requirements, approved DEC-017,
tool registry/capabilities, current progress/handoff and the reference integration report.
This is one bounded reference-continuity task; no Phase 6/7 work, ML training or orders.
Original roadmap and DEC-017 were preserved. Deribit remains options reference, Binance
primary/Bybit explicit fallback remains reference-only, and Delta remains the local trigger.

Pre-edit checkpoint: `D:/Crypto_Algo_Resources/tmp/phase5_reference_continuity_20261110/checkpoint/`
(six source/handoff files and SHA-256 manifest). Earlier backups/reports were not replaced.
Bulk data and working diagnostics stay on D:; source and final report metadata stay on E:.

## 2. Root cause of the reported 7,429 IDs

Source: the existing failed run's immutable raw JSONL:
`D:/Crypto_Algo_Resources/tmp/phase5_synchronized_final_smoke_20261110/reference/raw_immutable/binance/futures_aggtrades/date=2026-11-10/run=20261110T133007Z-f2faeb70.jsonl`.
SHA-256: `02dbf8a908d114255389e7a06ba33362947d35c188f87108e8d940f9fac04350`.

Executed analysis found **11 REST polls, exactly 1,000 records per response**. Every response
was internally contiguous and had zero ID-order inversions. Their union contained **10,585**
unique aggregate IDs; overlapping polls contributed **415** duplicate observations, with
zero conflicting values. Independent union/set analysis found the same eight absent intervals
as the old incremental counter:

- 3514701295..3514701691: 397
- 3514702692..3514704518: 1,827
- 3514705519..3514706524: 1,006
- 3514707525..3514708125: 601
- 3514709901..3514710499: 599
- 3514712310..3514712725: 416
- 3514713726..3514714527: 802
- 3514715528..3514717308: 1,781

**Verified cause: latest-tail limit truncation between requests.** Every poll used
`/fapi/v1/aggTrades?symbol=BTCUSDT&limit=1000`, without a cursor or time bounds. At this
traffic rate, the next latest-1,000 window had moved beyond records not yet collected.
This was not a reference WebSocket: reference reconnect loss cannot explain that run.
The recomputed count is identical after numeric sorting and complete deduplication, so
the observed 7,429 is not a sorting/dedup artifact. These holes are internal to the observed
ID range, not unknown data before the first or after the last observation.

### Verified identifier and endpoint semantics

- `a` is the aggregate trade identifier; `f/l` identify first/last underlying individual
  executions. They are different namespaces. Aggregate records are not individual trade counts.
- `fromId` is inclusive; maximum `limit` is 1,000. Omitting `fromId` and time bounds selects
  recent data. The checked REST documentation lists weight 20 and a 48-hour query horizon.
- The public aggregate feed excludes insurance-fund/ADL executions. RPI volume is included
  in `q`; `nq` excludes RPI. This repair consistently retains the existing total `q` basis.
  Neither the documentation nor this implementation assumes every integer in every possible
  ID range must represent a trade. An unresolved server interval fails closed.
- The current public WS alternative is `btcusdt@aggTrade` on
  `wss://fstream.binance.com/market/ws/btcusdt@aggTrade`; it aggregates matching price/side
  fills at 100 ms. No reference WS was started here: verified bounded pagination was the
  smaller change to the installed collector. WS reconnection logic was not invented or claimed.

Primary references checked during this task:
[Binance REST aggregate-trade specification](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data)
and [Binance market-stream specification](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/ws-streams/market).
A two-record Binance connector probe using the actual `fromId` parameter also returned
3514701295 and 3514701296. Connector retrieval is semantic evidence, not a local live receipt clock.

## 3. Genuine recovery and CVD evidence

All eight absent intervals were queried with explicit inclusive cursors, at most three pages
per interval and a 90-second diagnostic deadline. **11 requests returned exactly 7,429
distinct records**, all belonging to the requested intervals. No arithmetic placeholder was
used for an ID the server did not return. The recovered records plus the original union
form **18,014** aggregate records, ID range **3514700295..3514718308**.

Recovery receipts are **2026-11-10 13:56:59.491..13:57:07.342 UTC**, stored in a NEW raw
run. They do not inherit the old 13:30 capture's availability. Recovery establishes that
these aggregate records existed at the source, not that the old PAPER process saw them.
The old normalized tape retains INVALID status and its original timestamps/hash.

Independent DuckDB DECIMAL(38,12) CVD checks, native BTC quantity and original buyer-maker
semantics, compared against existing `cvd_from_trades`:

- Original observed union: 10,585 records, **-381.653 BTC**.
- Recovered records alone: 7,429 records, **-143.178 BTC**.
- Combined forensic range: 18,014 records, **-524.831 BTC**.
- Largest numerical difference: **2.9672264645341784e-11 BTC**.

These are retrospective arithmetic/coverage checks, not historical live replay, fills,
profitability or restored PIT availability. The independent score tolerance remains `1e-6`.

## 4. Minimal code repair

- NEW `storage/phase2/reference_pagination.py`: `checked_page` validates shape, aggregate
  IDs, duplicates/conflicts, inclusive cursor, page bounds and internal range continuity.
  It sorts numerically by aggregate ID, independently of event-time or `f/l` ordering.
  Empty pages retain the cursor. Missing intervals/ignored cursors raise ContinuityError.
  `recover_interval` has explicit range/page limits and never fabricates unavailable records.
- `tools/phase5_capture.py::reference_capture`: after the one bootstrap snapshot, Binance
  requests `fromId=last_checked_aggregate_id+1`. Full pages catch up immediately subject to
  the existing HTTP rate limiter; partial/empty pages back off. Transport retries keep the
  same cursor. There is no jump to the latest head after a timeout or recovery failure.
- Actual receipt now comes from existing HttpClient's `local_receive_ms`, including the
  prefetched bootstrap response. Raw event time, response receipt, monotonic metadata,
  request cursor, source payload hashes and contract specification are retained.
- A 0.75-second per-client request interval caps aggTrade traffic at 80 requests/minute
  (1,600 request weight/minute). Existing request timeouts/retry limits and the existing
  capture duration/outer process deadline remain. This is not a guarantee about unrelated
  consumers of the same IP budget. No HTTP 429 was observed in these runs.
- Unknown/unresolved intervals or conflicts quarantine derived rows, preserving raw data.
  Initial unknown prefix and the tail after the last returned record are explicitly outside
  any coverage claim. Bybit remains an explicitly labelled recent-trade snapshot fallback;
  its cross-sequences are not treated as contiguous Binance aggregate IDs.
- NEW `tests/test_reference_continuity.py`: 13 UNIT_TEST_ONLY checks, including Hypothesis,
  inclusive/off-by-one behavior, bounds, missing server intervals, empty pages, duplicates,
  conflicts, ID versus event-time ordering and separate execution-ID namespaces.

No changes to the reference adapter's clock refusal, D-14/D-16 guards, scorer, independent
reconstruction, risk/freshness thresholds, execution gates or Phase 6 code.

## 5. Bounded real-data capture and remaining validation gates

Three 30-second diagnostic attempts, each using existing concurrent Deribit/Delta collectors,
not a long validation or persistent service:

### A. Repaired cursor: positive real integration

Root: `D:/Crypto_Algo_Resources/tmp/phase5_continuity_capture_20261110`.

- **2,360** reference records across **20** checked pages; zero unresolved ID intervals,
  duplicate conflicts, stale polls or transport errors. All raw page cursors were independently
  rechecked against the preceding page's next ID. Initial prefix/tail remain unclaimed.
- Delta: **113** accepted L2 rows. Deribit: **8,760** BTC option-chain rows.
- **1,248** reference events were eligible in the bounded options/book window.
- Three-channel receipt-range intersection: **2026-11-10 13:58:35.494..13:58:56.424 UTC**,
  **20,930 ms**. Five sampled decisions were
  receive-fresh across reference/Delta/options; DuckDB and Polars ASOF receipts matched,
  with no future-event findings in those checks. This does not establish continuous full
  institutional availability: the chain has **8,760 missing venue event timestamps**.
- Eligible-window CVD: **-20.329 BTC**, independent difference **3.197442310920451e-13**.
- Verdict: checked reference range and short wiring PASS; Phase 5 INSUFFICIENT_DATA.

### B. DNS interruption: retained cursor, incomplete concurrent channels

Root: `D:/Crypto_Algo_Resources/tmp/phase5_continuity_final_capture_20261110`.

- Reference retained **1,429** records over **9** successful pages. Six recorded poll errors
  repeatedly targeted `fromId=3514877688`; later requests resumed without skipping it.
  Independent raw replay of page cursors found zero unresolved ID intervals.
- The live snapshot worker failed during Delta product discovery with `getaddrinfo failed`;
  no Deribit chain was produced. Delta L2 retained three rows, with three reconnects and
  four transport errors. These are failures, not accepted complete market coverage.
- A concurrent bounded OI/funding probe using existing HttpClient/RawWriter obtained three
  real OI snapshots and three repeated observations of the last funding settlement, plus
  four DNS failures. These are not three distinct funding settlements.
- Across six sampled reference decisions, each slow channel had a known/fresh ASOF
  observation with no future-time leakage; only one decision had two OI observations already
  available. The last funding settlement was `2026-11-10 08:00 UTC`, rate **0.00010000**.
  These slow observations are diagnostic only, not yet wired into the new-run replay path.
  Missing concurrent Deribit/Delta availability prevents acceptance regardless.

### C. Bounded network retry: ID continuity holds; clock contract refuses admission

After the DNS failure, one bounded retry was executed through the required network escalation.
Root: `D:/Crypto_Algo_Resources/tmp/phase5_continuity_network_retry_20261110`.

- All workers exited normally. Reference: **1,310** records / **22** checked pages,
  zero unresolved ID intervals, stale polls or transport errors.
- Delta: **114** accepted L2 rows, zero sequence/checksum/reconnect/invalid-book failures.
  Deribit: **8,760** BTC option rows, still lacking venue event times.
- Independent raw-clock inspection found **four** reference rows with event time ahead
  of unshifted local receipt, maximum **26 ms**, and zero non-finite quantity/price rows.
  The unchanged adapter rejected the file. **Zero** reference events were admitted.
- The existing live collector measured local UTC offset **+190 ms**, MAD **4 ms**, six
  samples. This supports a clock-alignment investigation; it does not authorize silent
  timestamp changes. This task did not apply that offset to raw reference receipts or
  weaken the future-time guard. Options/book receipt range alone was **23,253 ms**.
- Verdict: ID pagination PASS; reference clock/PIT contract FAIL; Phase 5 INSUFFICIENT_DATA.

**Verified complete institutional three-pillar overlap remains 0 ms.** Short receipt-only
overlap exists in A, while B/C fail other required gates. No 600-second/900-second validation
was attempted. No raw time was shifted, no missing channel defaulted valid, and no old
quarantined tape was promoted after forensic recovery.

## 6. Data Provenance Matrix

- **Old failed capture**: Binance USD-M BTCUSDT; original REST responses and original
  receipt/event timestamps; immutable raw SHA-256 above; used only for root-cause analysis.
  Existing INVALID normalized tape is unchanged.
- **Recovered source records**: same venue/product, public explicit-ID REST requests;
  NEW actual receipt at recovery, raw JSONL SHA-256
  `8a4e8cc48b098890ace06e7dbaaa7030e04f91e398384e9f308dfa82994e8331`;
  retrospective forensic use only, never historical live authority.
- **Three new captures**: genuine public Binance reference, Deribit BTC chain and Delta
  BTCUSD market/L2 observations on D:, each with run-specific raw/normalized metadata.
  Native BTC reference quantities are not converted into Delta contracts. Receipt-clock,
  continuity and missing-event-time failures remain visible in results.
- **Slow-reference diagnostic**: public Binance current OI and funding settlement history,
  actual response receipt, event time taken from source fields, no backdating. Partial
  concurrent evidence; no automatic wiring or promotion to a fully valid decision path.
- **Unit/Hypothesis fixtures**: UNIT_TEST_ONLY; isolated cursor/error contracts. No fixture
  data entered a real capture, replay acceptance report or market-performance result.

Raw data, recovery rows, captures and diagnostic scripts stay on D:. Final metadata,
hashes, gap ranges and outcomes: `data/reports/phase5_reference_continuity_20261110/`.

## 7. Tests and Tool Usage Matrix

Commands used the exact D: Python; TEMP/TMP, Hypothesis storage and working data were on D:,
with bytecode/pytest cache disabled for test runs.

```powershell
$py = 'D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe'
& $py -m pytest tests/test_reference_continuity.py tests/test_reference_trade_integration.py tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py tests/test_phase4_replay.py tests/test_phase4_ledger.py tests/test_phase4_execution.py tests/test_phase5_parity.py -q -p no:cacheprovider
& $py -m pytest tests/ -q -p no:cacheprovider
& $py -m ruff check tools/phase5_capture.py storage/phase2/reference_pagination.py tests/test_reference_continuity.py --select F --output-format concise
& $py tools/phase5_capture.py --root D:\Crypto_Algo_Resources\tmp\phase5_continuity_capture_20261110 --seconds 30
```

- Focused continuity/adapter/D-14/D-16/related Phase 4/5: **230 PASS**, six subtests,
  **19.28 s**. Initial continuity+adapter subset: 31 PASS before adding the timestamp-order
  regression; final broad suite includes all 13 new continuity cases.
- Full regression: **571 PASS / 0 FAIL / 8 warnings**, six subtests, **40.48 s**.
  Existing constant-input, timestamp-deprecation and duplicate-cluster warnings remain.
- Ruff F checks: **PASS**. Score reconstruction tolerance and all behavioral gates unchanged.

Actual tool use / evidence:

- **Graft USED**: ask/skeleton, exact source spans, incremental refresh for new helper/tests.
  Verified critical claims against source and executed raw-data checks.
- **Python + existing HttpClient/ClockState/RawWriter/NormalizedWriter USED**: 11 bounded
  forensic requests, real cursor captures and slow-reference probe, preserving actual clocks.
- **Binance connector USED**: two small public probes, including verified inclusive `fromId`.
  Local production clients were retained for exact local response receipt and raw-body provenance.
- **DuckDB USED**: independent decimal CVD and existing PIT ASOF. **Polars USED**: real-file
  filters, gap/order/clock checks and independent ASOF. **PyArrow USED**: real Parquet schema/
  metadata reads, canonical writes and Arrow PIT interchange. **Pandera USED** through the
  unchanged adapter on real new capture files; it is not an import-only claim.
- **pytest/Hypothesis/Ruff USED**: results above. **SHA-256/Git/ECC patterns USED**: checkpoint,
  immutable-input checks and in-thread independent local review. No separate agent was invoked.
- **Official web docs USED**: current ID, request, rate, stream and quantity semantics.
- **Unavailable**: codebase-memory/Context7 MCP not exposed. No missing runtime dependency.
- **Skipped**: new WS collector (checked pagination is the bounded minimal repair); CodeRabbit
  (external upload restriction); bulk historical downloads, ML/Phase 7, DVC/MLflow mutations,
  deployment and live orders (outside this task). NTP was not run; no complete clock acceptance
  claim is made. Bybit live continuity remains NOT RUN and is not inferred from Binance.

## 8. Review, files and handoff

Independent local review rechecked all raw page cursors, union missing-ID ranges, recovered
source records, numeric sorting, duplicate conflicts, bootstrap/tail boundaries and clock
refusal. Original raw/normalized failed-capture hashes were rechecked unchanged. The old
quarantine and D-14/D-16 protections remain. No credentials or order endpoints were used.

Source files: NEW `storage/phase2/reference_pagination.py`, NEW
`tests/test_reference_continuity.py`, modified `tools/phase5_capture.py`.
Documentation: this new report, `docs/MASTER_PROGRESS_SUMMARY.md`, `docs/NEXT_SESSION.md`
and one new integration-evidence entry in `docs/TOOL_REGISTRY.md`. Supporting metadata is
under the E: evidence directory above; Graft refreshed its derived local graph.
No change to existing `replay/reference_trades.py`, scorer or replay/execution gates.

Git: master / HEAD `bb75dc2`; pre-existing untracked Phase 2-6 work preserved. No staging,
commit, push, destructive Git, deployment or persistent capture process.

Next bounded task: resolve the reference receive/event clock contract using measured offsets
and explicit derived guards while preserving raw timestamps, validate Deribit venue-event
semantics, and wire/validate concurrent OI/funding before a longer Phase 5 assessment.
Recheck reference throughput/backlog under busier traffic; cursor correctness alone is not
proof of low latency or lossless whole-market delivery. Phase 6/7 remain outside scope. STOP.
