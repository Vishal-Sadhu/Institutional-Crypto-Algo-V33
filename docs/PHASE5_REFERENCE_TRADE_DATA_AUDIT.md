# Phase 5 reference-trade data audit

Date: 2026-11-10. Executor: OpenAI Codex. Runtime: `D:/Crypto_Algo_Resources/venvs/v33/Scripts/python.exe`.

**Discovery and bounded checks completed; Phase 5 real-data acceptance remains BLOCKED.**
Genuine reference-trade observations already exist on D:, including complete Binance daily
archives. They are neither loaded by Phase 5 nor temporally compatible with its November 1
capture. No existing file was retimed, relabelled, moved or substituted. No production source
or test was changed. DEC-017, PAPER-only execution and D-14/D-16 remain intact.

## 1. Scope and evidence

Read AGENTS, PERCH, permanent rules, current progress/handoff, tool registry/capabilities,
DEC-017 (`docs/DECISIONS.md:136`) and original DOCX Phase 2/5 requirements. Roadmap SHA-256:
`1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6`.
DEC-017 supersedes the roadmap's older global proxy-only venue-role wording; it does not
retroactively promote historical proxy artifacts or grant reference venues execution authority.

Evidence directory: `data/reports/phase5_reference_trade_audit_20261110/`.
Full working evidence/scripts: `D:/Crypto_Algo_Resources/tmp/phase5_reference_trade_audit_20261110/`.
The latter includes the detailed 59.5 MB per-instrument profiles; the project evidence keeps
compact profiles, schemas, inventories, hashes and actual validation results instead.

The filename inventory covered both approved roots, with no traversal errors: **614 candidate
files / 4,720,815,502 bytes**, including 109 Parquet, 54 CSV, 91 JSONL, 2 NDJSON, 67 ZIP,
285 selected JSON, 3 SQLite3, 1 DB, 1 GZ and 1 NPZ. This is physical inventory, not unique
market history: duplicates, derived reports and archive/normalized copies are included.

Scope limits: known data/storage extensions and raw/manifest JSON; no credentials or `.env`
contents; no traversal of reparse points, `.git`, virtual environments, package/tool source
trees or interpreter/test caches. All 38 skipped directories are recorded. Runtime log text,
non-data extensions and package fixtures are not asserted exhaustively absent. Backup,
cache and MLflow containers were classified, not counted as new market observations.
Read-only SQLite schema inspection identified feature, label, lifecycle and MLflow databases;
none exposed a raw Binance/Bybit trade-tape table. Legacy `BTC_trades_30d.csv` /
`BTC_trades_180d.csv` contain simulated entry/exit/PnL records, not exchange prints.
`V33_TAPE_VELOCITY.csv` and `V33_L2_DEPTH.csv` are derived diagnostic aggregates, not raw
trade/L2 substitutes. Their headers are recorded without repeating the earlier journal audit.

PyArrow inspected all 109 Parquet footers, schemas and row counts; DuckDB profiled all 97
canonical source files. Stored files actually have **66 or 70 fields** (85 and 12 files),
not the latest schema width assumed in older notes. The other 12 files are derived frames.
Six physical schemas are preserved in `schemas.json`; no schema was silently upgraded.

## 2. Existing reference tape: exact BTC observations

All times below are UTC. Each physical normalized trade file contains both BTC and ETH.
Binance files have 100,000 rows each (50,000 per symbol); Bybit files have 2,000 each
(1,000 per symbol). Source symbol is `BTCUSDT`, instrument type `perpetual`.

- **Binance / October 23 tail**:
  `D:/Crypto_Algo_Resources/tmp/phase2_hist_smoke/lake/normalized/binance/futures_aggtrades/date=2026-10-23/part-d91cc885c864534e-100000rows.parquet`.
  BTC event interval **2026-10-23 23:00:41.557 - 23:59:59.628**;
  all 50,000 received at **2026-10-24 18:24:44.764**. Event-to-retrieval lag
  66,285,136 - 69,843,207 ms. Largest observed inter-print gap 3,273 ms.
  Zero missing aggregate IDs inside the retained sample.
- **Binance / October 30 tail**:
  `D:/Crypto_Algo_Resources/tmp/phase2_p2_10_smoke/lake/normalized/binance/futures_aggtrades/date=2026-10-30/part-019a893beac09079-100000rows.parquet`.
  BTC event interval **2026-10-30 22:18:57.909 - 23:59:59.885**;
  all 50,000 received at **2026-10-31 09:43:59.413**. Lag 35,039,528 - 41,101,504 ms.
  Largest observed gap 4,668 ms; zero missing aggregate IDs inside the retained sample.
- **Bybit / October 24 REST snapshot**:
  `D:/Crypto_Algo_Resources/tmp/phase2_hist_smoke/lake/normalized/bybit/trades/date=2026-10-24/part-db705e5b9acb65c0-2000rows.parquet`.
  BTC event interval **2026-10-24 18:23:35.667 - 18:25:29.936**;
  all 1,000 received at **18:25:32.175**. Lag 2,239 - 116,508 ms.
  Largest observed gap 5,104 ms; one gap over five seconds.
- **Bybit / October 31 REST snapshot**:
  `D:/Crypto_Algo_Resources/tmp/phase2_p2_10_smoke/lake/normalized/bybit/trades/date=2026-10-31/part-58e25ff54f16d0d4-2000rows.parquet`.
  BTC event interval **2026-10-31 09:39:31.661 - 09:45:50.306**;
  all 1,000 received at **09:45:53.275**. Lag 2,969 - 381,614 ms.
  Largest observed gap 13,522 ms; 20 gaps over five seconds.

Observed trade silence is not automatically missing trades. Bybit cross-sequence numbers
are not unique trade IDs and their gaps cannot establish missing prints. Each BTC sample has
unique non-empty trade IDs and no missing timestamps, invalid sides or invalid price/size
under the checks used. All 102,000 BTC rows retain `data_status=REAL`, `proxy_only=True`,
`live_signal_allowed=False`. These axes are compatible: the observations are from the real
venue, but their original usage contract is historical proxy research.

Both normalized Binance and Bybit trade schemas have null contract multipliers, quote/
settlement metadata and per-row `source_file` / `source_payload_sha256`. Native reported
quantity was used for arithmetic checks only, with no conversion into Delta contracts.
This is not a validated execution-unit or contract-specification mapping.

### Full immutable Binance archives were also found

These are full stored daily archives, not newly downloaded data:

- `BTCUSDT-aggTrades-2026-10-23.zip`: **933,742** prints,
  **00:00:00.003 - 23:59:59.628** on October 23.
- `BTCUSDT-aggTrades-2026-10-30.zip`: **2,113,570** prints,
  **00:00:00.050 - 23:59:59.885** on October 30.
- ETH counterparts: **894,276** and **1,803,032** prints, respectively.

They are under the corresponding smoke case's `lake/raw_immutable/binance/futures_aggtrades/`
run/blob directories; exact paths, schemas, member sizes, UTC bounds and SHA-256 are in
`reference_raw_archives.json`. Binance's original `_binance_proxy` intentionally selected
`tail_zip_csv(..., 50_000)` (`tools/phase2_pipeline.py:1264-1276`). Therefore normalized
row counts substantially understate the genuine data stored in raw ZIPs. Full daily archive
availability still provides no historical live receive timestamps or November 1 overlap.

The two Bybit raw JSONL files contain one REST response per symbol, with original endpoint,
retrieval timestamp, HTTP metadata and payload. **102,000/102,000 normalized BTC rows** were
matched exactly to immutable raw data by ID, event time, price, size and aggressor side;
zero mismatches. Local file lineage/checksums are verified. Vendor-published archive checksum
files were not fetched, so independent vendor checksum authentication is NOT VERIFIED.

## 3. Deribit / Delta inventory and overlap

`market_dataset_profiles.json` records row counts, per-file SHA-256, schema ID, source venue,
source symbol/underlying, event/receive bounds, null/event-clock counts and per-instrument gaps
for 447 groups across 71 relevant canonical files. Option-chain counts are by underlying,
not by pretending all individual option instruments are one symbol. Complete physical file
metadata for all 109 Parquet files is in `parquet_file_metadata.json`.

Important BTC captures:

- Deribit chain: October 24 smoke and smoke2, **926 BTC rows each**; October 31 P2-12,
  **966**; November 1 P2-15, **27,104**; P2-16, **9,560**; production P2-17, **1,912**.
  Venue event time is absent in all these BTC chain observations. Retained receive clocks
  establish when snapshots were fetched, not a separately observed option event timestamp.
- Delta L2: P2-13, **73 BTC rows**; P2-14 and its second deterministic replay, **73 each**
  (copies, not extra coverage); P2-15, **5,864**; replay copy, **5,864**; P2-16,
  **1,913**; production P2-17, **268**. Raw and reconstructed copies are not additive.
- Delta BTC trades: P2-15 **2,761**; P2-16 **1,365**; production P2-17 **149**;
  earlier bounded snapshots/smokes are individually profiled. Their venue is Delta;
  they can never fill the reference-tape role.
- Legacy minute candles: identified by `ts_ms/open/high/low/close/volume`; no receive time,
  aggressor prints or L2 sequence. Delta has **43,500** rows and Deribit **43,204**;
  both have a maximum observed 60,000 ms bar gap. Deribit funding/OI/IV files have
  **720 / 721 / 384** rows; Delta funding is empty. Simulated 180-day/30-day trade
  result CSVs contain **47 / 113** rows. Exact time bounds and schemas are in
  `historical_csv_profiles.json`. None can supply the missing trade-tape contract.

**Actual stored reference / options / Delta L2 overlap: 0 milliseconds.** Every combination
of the four BTC reference-tape ranges, six BTC option-chain captures and seven L2 files was
checked. The latest reference retrieval is **2026-10-31 09:45:53.275**; the earliest Delta
L2 retrieval is **2026-11-01 02:49:55.269**: **61,441,994 ms (17h 4m 1.994s) apart**.
The separation also exceeds all configured fast-feature tolerances. Daily archive event
ranges end still earlier. No stitching or date shifting was attempted.

P2-15 Deribit + Delta L2 *range intersection* is
**2026-11-01 07:17:58.386 - 07:42:04.266**, **1,445,880 ms (24m 5.880s)**.
This is only a two-channel range intersection, not continuous freshness, complete reference
coverage or institutional acceptance. The prior 120-decision grid is
**07:18:00.151 - 07:27:55.151**, 5-second spacing.

Independent raw PIT checks on that grid, with original timestamps untouched:

- Each of four BTC reference tapes: **120 STALE / 0 JOINED / 0 future-event rows**.
  DuckDB-backed existing `asof_join()` and independent Polars backward ASOF selected identical
  receive times. `assert_no_leakage()` passes for these reference checks only.
- P2-15 Delta L2, 2,000 ms budget: **120 FUTURE_EVENT_TIME**; receipt ages 0-730 ms.
  The raw BTC source has **5,821/5,864** rows with event time ahead of receipt. This is a
  recorded clock-alignment defect/limitation, not proof that future market data was observed.
  Under the raw timestamp contract these matches fail the event guard; they are not PASS.
- P2-15 Deribit chain, 5,000 ms budget: **10 receive-time JOINED / 110 STALE**.
  All **27,104** BTC rows lack venue event time. A JOINED result does not prove the missing
  event-time contract; the longest per-instrument snapshot gap is **79,945 ms**.

The older runner clamps ahead-of-receipt timestamps in `_canonical()`
(`tools/phase4_run.py:74-87`), uses receipt as option event time (`:162-166`), and models
OI/funding receipt at event+1,000 ms (`:192-221`). No such transformations were introduced
or applied to this raw PIT audit. Earlier exact PAPER/replay parity proves agreement under
that loader's assumptions; it does not validate raw clocks, continuous three-pillar data
or profitability. Production P2-17 separately has better Delta clock evidence, but its
reference trade tape is also absent and the option event-time limitation remains.

## 4. Exact missing CVD data contract

Verified call path:

1. `tools/phase5_run.py:718-733` calls `tools/phase4_run.py:96-236::load_events()`.
   The latter selects exactly five files: Delta L2, Delta trades, Deribit chain,
   Binance OI and funding. It has **no reference-trade file discovery/mapping branch**.
   Executed loader census: **36,117 events; 0 Binance/Bybit TRADE events**.
2. `replay/engine.py:355-369` selects `event_type == TRADE`, venue `binance` or `bybit`,
   and asset-matching instrument. D-14 correctly keeps Delta trades out of this list.
3. `:391-404` passes those rows to `perp_reference_features()`; `:435-436` independently
   calls `cvd_from_trades()` for ledger CVD. Empty input produces INVALID / null CVD.
4. `features/three_pillar.py:119-123,239-328` requires known, receive-fresh rows;
   `features/math_checks.py:182-231` requires event timestamps, size and a usable aggressor,
   deduplicates by trade ID, then sums buy minus sell native quantities.
5. `replay/engine.py` records null CVD; `parity/builders.py:102` carries it into parity.
   `tools/phase5_run.py:302` asks `_probe_target(:222-227)` for a non-null CVD to perturb
   and raises. A discovery-only loader change cannot fix absent temporal overlap.

The existing normalized fields need an explicit, source-specific mapping:

- `event_timestamp_utc` -> real exchange `event_timestamp`; `receive_timestamp_utc` ->
  actual observed availability, never exchange time plus invented latency.
- Lowercase normalized `event_type=trade` -> canonical `TRADE`; `source_venue` retained;
  `instrument` remains the actual BTCUSDT linear perpetual, not a renamed Delta contract.
- `side=buy/sell` -> `aggressor=BUY/SELL`. Binance buyer-maker true means SELL;
  Bybit trade side is taker side. Unknown sides fail closed.
- `trade_id`, raw record identity, deterministic capture order, price, finite non-negative
  size, native quantity unit, validated multiplier/contract type, venue and source hashes
  must survive. Do not use Bybit `seq` alone for deduplication or mix venues in one CVD.
- `CanonicalEvent` requires receive >= event (`replay/events.py:28-33`). Clock corrections,
  if later justified, need raw timestamps plus measured per-feed offsets/provenance;
  silent clamping is not new real-data evidence.
- Missing/stale reference is INVALID. Preserve old proxy tags. DEC-017 allows a *new,
  explicitly contracted* reference observation; it does not mutate old proxy permissions.

Additional mapping hazard: current archive/REST normalizers take CSV arrays (Binance) or
`time/price/size/execId` objects (Bybit), not raw WebSocket field layouts. A future collector
must map WS payloads explicitly rather than passing them into the old normalizers unchanged.

Freshness caveat: `_age_ok` checks receive age only; `cvd_from_trades` checks future event
time, but not maximum event age. Old archive rows fetched together must not be accepted as
fresh live flow merely because their download receipt is recent. This audit checked both
event and receive freshness and made no production change to that path.

## 5. Bounded real-data CVD validation

All eight BTC/ETH samples were checked, **204,000 normalized rows**, separately by file,
symbol and venue. The current `cvd_from_trades()` agreed with an independent DuckDB
DECIMAL(38,12) signed-volume/dedup calculation. Maximum difference **1.394255377817899e-9**;
audit numerical bound **1e-8**. This separate arithmetic cross-check does not change the
Phase 5 score tolerance of `1e-6`.

BTC file-window CVD (native reported quantity, not Delta positions): October 23 Binance
**-284.892**; October 24 Bybit **+8.918**; October 30 Binance **+1380.698**; October 31
Bybit **-8.375**. No BTC duplicate IDs were discarded. At retrieval, both archive samples
have **zero** rows fresh on both event and receive time; the two Bybit samples have only
**5 each** within five seconds. File-window CVD is not a validated rolling live feature.

Verdicts: raw lineage **PASS**; native-quantity CVD arithmetic **PASS**; negative ASOF/
no-reference-overlap diagnosis **PASS**; continuous three-pillar integration **BLOCKED**;
unit/multiplier completeness **PARTIAL**; historical live receive-time reconstruction
**NOT AVAILABLE**; raw P2-15 clock acceptance **FAIL / NEEDS CLOCK EVIDENCE**.

## 6. Minimal collection specification (not executed)

Goal: one **900-second concurrent BTC capture**, not a historical bulk download. Reserve
the initial 300 seconds to accumulate two real OI observations and warm the existing
30-second fast history; evaluate the following 600 seconds at the unchanged 5-second grid.
If two OI observations, fresh chains or source clocks are unavailable, report shortfall and
NO_TRADE rather than extending the window or loosening a threshold automatically.

1. **Primary Binance USD-M BTCUSDT perpetual**: public aggregate-trade stream
   `btcusdt@aggTrade`. Retain exchange trade time `T`, message/event time `E`, aggregate ID
   `a`, first/last trade IDs `f/l`, price `p`, quantity `q`, buyer-maker flag `m`, and raw
   envelope. Map `m=true` to SELL. Aggregated trades remain labelled aggregated, not raw
   individual executions. The official connector documents the stream and the legacy
   `wss://fstream.binance.com/ws` base; confirm the current deployment URL before capture
   because the documentation route redirected during this audit. Connectivity is NOT TESTED.
2. **Explicit Bybit fallback**: public linear endpoint
   `wss://stream.bybit.com/v5/public/linear`, topic `publicTrade.BTCUSDT`; retain `T,s,S,v,p,i`,
   message `ts`, `seq`, block/RPI flags and raw envelope. `S` is taker side, `i` trade ID.
   Multiple messages can share `seq`. Select one reference venue per declared segment;
   record fallback reason/time and reset/warm-up state, never silently interleave tapes.
3. **Concurrent Deribit BTC option reference**: instruments/expiry/strike/units, chain IV,
   gamma/delta, OI, underlying reference and quote provenance. Observe chain availability
   often enough to satisfy the unchanged 5,000 ms budget. Record real vendor event time
   where supplied; otherwise explicitly retain the limitation and RTT/request/response bounds.
   If rate limits prevent the freshness contract, stop with a measured data shortfall.
4. **Concurrent Delta BTCUSD execution-market reference**: read-only native L2 snapshot +
   incremental `ob_updates`, sequences/checksum, book ticker/spread/depth and trades. Keep
   book observations within 2,000 ms and verify a snapshot before updates. No order endpoints.
5. **Reference OI/funding**: observe at least two real OI values with original receipt clocks
   inside the configured 600,000 ms OI window; retain funding rate, publication/availability
   time and actual settlement convention within its 28,800,000 ms budget. Use a consistent
   declared reference venue. Do not borrow future historical samples or backdate availability.
6. **Storage and clocks**: new run-specific D: raw immutable + normalized + manifests,
   SHA-256, venue/product contract specification, actual UTC receive time, local monotonic
   receipt, connection/session/message order, duplicates, reconnects, gaps, clock source,
   measured offsets/uncertainty and raw event time. Quarantine future/stale/unknown rows.
   Preserve original observations; do not apply a default zero offset or fill missing channels.
7. **Acceptance**: independently reconcile raw/normalized IDs and sides; prove no future
   visibility with DuckDB ASOF and a second path; compute venue-specific causal CVD without
   Delta substitution; report per-decision channel coverage/gaps and warm-up. Then rerun
   independent score reconstruction at `1e-6`, PAPER/replay parity and divergence probes.
   Empty/fail-closed outcomes are valid; no forced trades or profitability claim.

Official source checks used only for the specification; no market data requested:

- [Binance public-data schema and archive policy](https://github.com/binance/binance-public-data/blob/master/README.md).
- [Binance official USD-M connector stream implementation](https://github.com/binance/binance-futures-connector-python/blob/main/binance/websocket/um_futures/websocket_client.py).
- [Bybit public trade fields](https://bybit-exchange.github.io/docs/v5/websocket/public/trade) and
  [public linear endpoint](https://bybit-exchange.github.io/docs/v5/ws/connect).

## 7. Actual tools, commands and verification

Tools USED with evidence:

- Graft `ask --source` and `skeleton`: exact producer/consumer/loader spans above, verified
  against source. No installation, wholesale graph rebuild or repeat phase audit.
- D: Python 3.12.10, pathlib/JSON/CSV/zipfile/XML/SHA-256: filesystem census, original DOCX,
  archive streaming, raw/normalized lineage and source hashes. SQLite opened with `mode=ro`.
- PyArrow **25.0.1**: actual Parquet metadata/schema/table reads, Arrow interchange.
- DuckDB **1.5.6**: real stored-data profiling, independent DECIMAL CVD, existing ASOF joins.
- Polars **2.1.0**: real file filters, timestamp/ID gaps, groups and independent backward ASOF.
- Existing `cvd_from_trades`, `asof_join`, `assert_no_leakage`, loader and `_parity_feed`:
  actually executed, without integration changes. Results are saved as JSON.
- pytest/Hypothesis: focused and full regressions below. In-thread review checked native
  symbol separation, no retiming, arithmetic-vs-market claims and source-code hashes.
- Git status: preserve tracked/untracked state; no staging, commit, reset or cleanup.
- Web tool: bounded official documentation/source checks for endpoint/field specification;
  Binance documentation redirect is disclosed, not treated as a working endpoint probe.

Audit commands, all using the exact D: Python executable:

```powershell
$audit = 'D:\Crypto_Algo_Resources\tmp\phase5_reference_trade_audit_20261110'
$py = 'D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe'
& $py "$audit\profile_data.py"
& $py "$audit\validate_reference.py"
& $py "$audit\raw_crosscheck.py"
& $py "$audit\overlap_audit.py"
& $py -m pytest tests/test_phase5_parity.py tests/test_phase4_venue_role.py tests/test_phase3_math_checks.py tests/test_phase2_data_lake.py -q -p no:cacheprovider
& $py -m pytest tests/ -q -p no:cacheprovider
```

Audit scripts executed successfully against stored real data. Focused tests: **208 PASS**,
6 subtests, **18.81 s**. Full suite: **539 PASS / 0 FAIL / 8 warnings**, 6 subtests,
**40.85 s**. Warnings remain constant-input correlation, Nautilus timestamp deprecation
and duplicate-cluster convergence. Test fixtures are UNIT_TEST_ONLY; the audit computations
above use genuine stored observations. No new test or production file was authored.

Relevant limitations/unavailable tools:

- No historical live-arrival tape for the target interval; vendor-checksum authentication and
  live endpoint reachability NOT VERIFIED. This audit did not make exchange market-data calls.
- Codebase-memory/Context7 MCP not exposed among discovered tools; Graft/source and official
  primary docs provide the required bounded traces. No alternative tool was installed.
- CodeRabbit deliberately skipped: external code upload not authorized. Separate-model review
  was not requested. No claim of independent-agent review.
- Tardis/paid acquisition, live WS capture/NTP, DVC/MLflow mutation, statistical regime models,
  SHAP/MAPIE/ML training, HftBacktest/Nautilus execution reruns and monitoring deployment
  deliberately skipped: no new data, strategy or execution changes in this discovery task.
  Existing full tests may exercise their established fixture paths; this is not new integration.

The full Phase 5 runner was NOT rerun: the executed loader census and real ASOF checks prove
the unchanged blocker without repeating the already completed 120-decision parity run.
No claim that the Phase 5 standard deliverable set or checklist now passes.

## 8. Handoff

Exact requested edits: this new report, `docs/MASTER_PROGRESS_SUMMARY.md` and
`docs/NEXT_SESSION.md`. New supporting JSON evidence is in the directory named above;
audit scripts and verified backups of the two handoff documents are on D:.
No production code, test, threshold, venue role or safety gate was modified.

Corrected blocker wording: **reference trades exist; compatible contemporaneous reference
trades with verified availability and clocks do not exist in the selected Phase 5 feed**.
Do not repeat the earlier broad absence claim or count diagnostic overlap as valid coverage.

Next bounded task, only on request: implement/review an explicit reference-trade input
contract and the bounded concurrent collection specification; validate clocks and freshness
before running Phase 5 acceptance. Do not begin Phase 6 rewiring or Phase 7 training.
No orders, downloads, installations, commit or destructive Git operations occurred. STOP.
