# Phase 2 — Join Checklist and Data Inventory Reconciliation

**Date:** 2026-10-31
**Scope:** read-only reconciliation. No downloads, installations, code edits, bot, orders
or LIVE/PAPER change. Phase 2 remains **PARTIAL**.
**Roadmap:** `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx`
(SHA-256 `1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6`;
text extract `docs/roadmap_raw.txt`).
**Requirement:** P2-06 (mandatory joins) planning input and P2-01/P2-03/P2-04 coverage
reconciliation. Note: the task title "P2-09" refers to a session task ID, not roadmap
requirement P2-09 (manifest/checksums), which is already implemented.

---

## 1. Mandatory joins — nine, not eight

`docs/roadmap_raw.txt:341-350` lists exactly **nine** bullets under `Mandatory joins`:

| # | Join (verbatim) |
|---|---|
| J1 | Delta trades ↔ Delta quotes/L2 |
| J2 | Delta execution events ↔ Delta market state |
| J3 | Deribit option quotes ↔ Deribit underlying/forward |
| J4 | Option quotes ↔ OI ↔ expiry ↔ strike ↔ multiplier |
| J5 | Deribit reference timestamp ↔ Delta execution timestamp |
| J6 | Event time ↔ receive time ↔ decision time |
| J7 | Funding rate ↔ actual funding settlement time |
| J8 | OI observation time ↔ publication/update time |
| J9 | Liquidation event time ↔ receipt time |

**Reconciliation of 9 vs 8.** The roadmap source is unambiguous: nine bullets. No
surviving project file records an eight-item list; the only earlier count in the docs is
"three joins" (`docs/CHANGES_AND_UPDATES.md:343`), which is the number *wired in the
pipeline*, not the number required. The ninth item is therefore **J9 (liquidation event
time ↔ receipt time)** by elimination and by evidence: it is the terminal bullet and the
only join with no data source, no normalizer and no schema producer — the one an earlier
count could silently drop. This identification is **INFERRED**, not directly verified
(no eight-item artifact exists to diff against). The requirement count used from here on
is **nine**.

### 1.1 Implementation matrix

Mechanism: `storage/phase2/pit.py::asof_join()` is join-agnostic (arbitrary left/right
tables, equality keys, `max_age_ms`, `right_event_time`), with
`MISSING / FUTURE_EVENT_TIME / STALE / JOINED`, `join_summary()` and
`assert_no_leakage()`. Only three named pairs are wired in
`tools/phase2_pipeline.py::Pipeline._pit_evidence()` (lines 1330-1379).

| # | Status | Implementation | Evidence | Missing prerequisite |
|---|---|---|---|---|
| J1 | PARTIAL | `delta_trade_vs_delta_ticker` (5 s max age) | smoke2: 181/181 JOINED, leakage 0 | No Delta L2 dataset/normalizer; quotes proxied by ticker |
| J2 | PARTIAL | Same trade→ticker pair can represent execution events vs market state | smoke2: 181/181 JOINED | No order ack/fill/execution-event dataset |
| J3 | VERIFIED (smoke) | `deribit_option_vs_perp_reference` (120 s) | smoke2: 1,722/1,722 JOINED, leakage 0 | Production chain snapshots; forward curve, not a true forward price |
| J4 | PARTIAL | Schema carries `expiry`, `strike`, `open_interest`, `contract_multiplier`, `implied_volatility`; join can select right-side OI/IV | Unit schema tests only | No per-instrument OI/multiplier join wired; no venue multiplier ingestion |
| J5 | VERIFIED (smoke) | `delta_ticker_vs_deribit_reference` (2 s) | smoke2: 34 JOINED / 6 MISSING, leakage 0 | Production Delta execution-price truth (mark/last/index) |
| J6 | VERIFIED (smoke) | Built into every `asof_join` (decision=left time, receive=right time, event-time guard) | PIT class 10 tests; leakage 0 in smoke | Decision-timestamp ledger for production decisions |
| J7 | PARTIAL | Funding normalizers: Deribit 14 d, Binance monthly, Bybit 14 d (`sources.py:522,871,956`) | hist smoke: 672 / 366 / 84 rows | No funding-settlement timestamp field; no funding↔settlement join |
| J8 | PARTIAL | `publication_timestamp_utc` in schema; OI in Delta/Deribit ticker and Bybit OI proxy | hist smoke: Bybit OI 400 rows | No OI observation↔publication join; Delta/Deribit OI history not separated |
| J9 | MISSING / BLOCKED | None | — | No liquidation normalizer or dataset on either venue; Tardis unverified |

Tally: **3 VERIFIED (smoke), 5 PARTIAL, 1 MISSING** of nine. All three verified joins
are smoke-level, not production acceptance.

---

## 2. Dataset inventory

### 2.1 E: project root (existing, real PAPER runtime data — not Phase 2 acquisition)

| Path | Rows / size | Class | Notes |
|---|---:|---|---|
| `datasets/PHASE10_GEX_PAPER_SIGNALS.csv` | 712,378 rows / 405 MB | REAL (PAPER journal) | 2026-09-13…27 UTC; all NO_TRADE |
| `datasets/V33_EXECUTION_REFERENCE_PRICES.csv` | 626,201 / 59 MB | REAL (PAPER reference) | mark/last non-zero on 2 rows |
| `datasets/V33_BENCHMARK_LABELS.csv` | — / 282 MB | REAL (labels) | Phase 1 forward labels already exist locally |
| `datasets/V33_L2_DEPTH.csv` | — / 50 MB | REAL (derived) | Derived L2 depth from live tape; not a Phase 2 L2 capture |
| `datasets/V33_LEAD_LAG.csv` | — / 23 MB | REAL (derived) | Phase 1 lead/lag |
| `datasets/V33_TAPE_VELOCITY.csv` | — / 25 MB | REAL (derived) | Phase 1 tape velocity |
| `datasets/V33_SHADOW_*.csv` | — / ~2.9 GB total | REAL (derived) | Regime/session/location/move/exit/sequence/pattern |
| `data/raw_immutable`, `normalized`, `reference`, `features`, `labels`, `manifests`, `proxy`, `paper`, `backups` | 0 files | declared layout | Phase 2 layout only; production data is on D: |
| `data/reports/*` | 10 files | evidence | See §2.4 |

### 2.2 D: production lake (target — still empty)

| Path | Content |
|---|---|
| `D:\Crypto_Algo_Resources\data\phase2\` | 10 initialized layers, **0 files** |

### 2.3 D: smoke/probe roots (SMOKE ONLY — not acceptance evidence)

`D:\Crypto_Algo_Resources\tmp\phase2_smoke2` — 20 s live, 8 datasets, manifest v8:

| Dataset | Rows | Event-time span (UTC, 2026-10-24) | Status |
|---|---:|---|---|
| delta_products_live | 858 | — | valid |
| delta_ticker_live | 40 | 18:22:36–18:23:00 (24 s) | 26 duplicates/INVALID before dedupe patch |
| delta_trades_live | 181 | 18:22:01–18:22:56 (55 s) | 22 stale |
| delta_options_chain_live | 814 | — | valid |
| deribit_instruments_options_live | 1,722 | — | valid |
| deribit_instruments_perp_live | 2 | — | valid |
| deribit_options_chain_live | 1,722 | — | 103 missing BBO |
| deribit_perp_ticker_live | 20 | 18:22:42–18:23:00 (18 s) | valid |

PIT: 3 joins OK, leakage 0.

`D:\Crypto_Algo_Resources\tmp\phase2_hist_smoke` — 14-day historical, 16 datasets,
manifest v16:

| Dataset | Rows | Event-time span (UTC) | Class |
|---|---:|---|---|
| delta_candles_14d | 8,000 | 2026-10-21 23:45 → 10-24 18:24 (66.6 h) | REAL, short |
| delta_perp_products | 241 | snapshot 10-24 | REAL |
| delta_option_products | 858 | snapshot 10-24 | REAL |
| delta_trades_snapshot | 100 | 10-24 18:23:39–18:24:18 (39 s) | REAL snapshot, 6 INVALID/dup |
| deribit_instruments_perp | 2 | snapshot 10-24 | REAL |
| deribit_instruments_options | 1,722 | snapshot 10-24 | REAL |
| deribit_option_ticker | 8 | 10-24 18:24:26–18:24:31 | REAL snapshot |
| deribit_candles_14d | 10,002 | 10-21 07:04 → 10-24 18:24 (83.3 h) | REAL, short |
| deribit_funding_14d | 672 | 10-10 19:00 → 10-24 18:00 (335 h) | REAL |
| deribit_trades_1000 | 2,000 | 10-24 18:03:53 → 18:24:28 (20.6 min) | REAL, 507 seq-gap flags |
| binance_klines_14d | 40,320 | 10-10 00:00 → 10-23 23:59 (336 h) | PROXY |
| binance_aggtrades_1d | 100,000 | 10-23 22:59 → 23:59 (1.0 h) | PROXY |
| binance_funding_monthly | 366 | 2026-08-01 → 09-30 (1,456 h) | PROXY |
| bybit_funding_14d | 84 | 10-11 00:00 → 10-24 16:00 (328 h) | PROXY |
| bybit_open_interest | 400 | 10-24 01:50 → 18:25 (16.6 h) | PROXY |
| bybit_trades | 2,000 | 10-24 18:23:29 → 18:25:33 (2 min) | PROXY |

`phase2_smoke`, `phase2_probe`, `phase2_probe2` — earlier 20 s probes kept for
comparison; not acceptance evidence.

Integrity: every normalized file is content-addressed (`part-<sha256prefix>-<rows>rows.parquet`),
Zstd-compressed, with per-dataset manifest version, `content_sha256`, `normalized_sha256`,
`proxy_only`, `live_signal_allowed`, `local_path` and limitations. Verified by loading both
`phase2_manifest.json` files and querying each Parquet file through DuckDB.

---

## 3. Required vs actual coverage

Requirement: 14 consecutive days, BTC+ETH, ≥5 weekdays + 2 weekends, one funding
settlement, one major expiry, per `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` §3.1.

| Venue | Class | Required | Actual | Verdict |
|---|---|---|---|---|
| Delta | Execution price (mark/last/index) | ≥1 s / event, 14 d, ≥99.9% non-zero | 24 s ticker smoke only | MISSING (production) |
| Delta | BBO/L1 | 14 d, ≥99.9% two-sided | 24 s only; 26 dup rows pre-fix | MISSING |
| Delta | L2 snapshots/incremental | 14 d, sequence/checksum | none | MISSING |
| Delta | Trades with ID/sequence | 14 d | 39 s snapshot, no IDs | MISSING/BLOCKED (venue) |
| Delta | Liquidations | 14 d | none | MISSING |
| Delta | Funding / OI history | ≤60 s polls | only current ticker fields | MISSING |
| Delta | Options chain history | ≤60 s snapshots | one 814-row snapshot | PARTIAL |
| Deribit | Options chain (IV/Greeks/OI) | 14 d, ≤60 s | 1,722-row snapshot; 103 no BBO | PARTIAL |
| Deribit | Ticker / forward | 14 d | 18 s perp ticker | MISSING (duration) |
| Deribit | Order book + sequence | 14 d | normalizer exists, not wired | MISSING |
| Deribit | Trades with IDs | 14 d | 20.6 min | PARTIAL/MISSING |
| Deribit | Funding history | 14 d | 13.96 d / 672 rows | VERIFIED (dataset) |
| Deribit | Liquidations | 14 d | none | MISSING |
| Binance (proxy) | Klines | 14 d | 14 d / 40,320 rows | VERIFIED (proxy) |
| Binance (proxy) | aggTrades | 14 d | 1.0 h | PARTIAL (proxy) |
| Binance (proxy) | Funding | 14 d+ | 61 d monthly | VERIFIED (proxy) |
| Binance (proxy) | OI history / depth | 14 d | none | MISSING (proxy) |
| Bybit (proxy) | Funding | 14 d | 13.7 d / 84 rows | VERIFIED (proxy) |
| Bybit (proxy) | OI | 14 d | 16.6 h / 400 rows | PARTIAL (proxy) |
| Bybit (proxy) | Trades | 14 d | 2 min | PARTIAL (proxy) |
| OKX (proxy) | Any | 14 d | none — DNS fails | BLOCKED |
| Tardis | Tick/L2/derivatives history | account + coverage + cost | reachability only | BLOCKED |
| Both | Event calendar | window coverage | Fed SSL / BLS 404 | PARTIAL |
| Both | Forward labels | 99% of signals | Phase 1 label CSV exists; not PIT-generated in Phase 2 | PARTIAL |

Feature gaps implied: IV surface/Greeks (only snapshot rows; 103 chain rows lack BBO),
options flow (no options trades), liquidation notional, L2/OFI/OBI microprice inputs,
funding/OI changes, synchronized 1 s derived grid.

---

## 4. Roadmap tool coverage (Phases 0-9)

`Installed` = importable/available in the documented runtime
`D:\Crypto_Algo_Resources\venvs\v33` (system Python noted separately).
`Used` = imported by main project code (storage/tools/tests/analytics/scoring/features/
labels/execution/risk/validation/core/backtesting/ml/adapters/diagnostics/config/
main_async.py/data_collector.py) or documented in reports.

| Tool | Phase | Installed in venv v33? | Actually used? | Where used |
|---|---|---|---|---|
| Git | 0,1,8 | Yes (system git) | Yes | repo history, commits, checkpoints |
| SHA-256 (hashlib) | 0,2 | Yes (stdlib) | Yes | manifests, lake hashing, roadmap hash |
| Python zipfile | 0 | Yes (stdlib) | Yes | roadmap DOCX extraction |
| python-docx | 0 | No | No (zipfile used) | — |
| Docling | 0 | No | No | — |
| SQLite | 0,8 | Yes (stdlib) | No | — |
| DuckDB | 0,1,2,3,4,5,6,9 | Yes (1.5.6) | Yes | `storage/phase2/pit.py` ASOF join; smoke/report queries |
| YAML/JSON manifests | 0,2 | Yes (PyYAML 6.0.3) | Yes | `config/phase2.yaml`, `run_manifest.json`, dataset manifests |
| Ruff | 0,1,9 | Yes (0.17.1) | Yes | lint evidence |
| mypy | 0,9 | Yes (2.4.0) | Yes | type evidence |
| pytest | 0,1,4,5,9 | Yes (9.1.1) | Yes | 65-test suite (59 pass) |
| Python AST/import analysis | 1 | Yes (stdlib) | Yes | Phase 1 dependency map |
| ripgrep | 1 | Yes (rg) | Yes | audits, inventory |
| pydeps | 1 | No | No (AST graph used) | — |
| Polars | 1,2,3,4,6 | **No in venv** (system Python 1.44.2) | No | — |
| Prometheus/Grafana | 1,5,8,9 | No | No | not present |
| JupyterLab | 1,3,9 | No | No | — |
| Tardis | 2 | No (service) | Reachability only | — |
| Delta native API | 2 | n/a (HTTP) | Yes | smoke capture |
| Deribit native API | 2 | n/a (HTTP) | Yes | smoke capture |
| Binance API | 2 | n/a (HTTP) | Yes (proxy) | hist smoke |
| Bybit API | 2 | n/a (HTTP) | Yes (proxy) | hist smoke |
| OKX API | 2 | n/a (HTTP) | No — DNS fails | BLOCKED |
| asyncio | 2,4 | Yes (stdlib) | Yes | pipeline |
| websockets | 2 | **No in venv** (system 15.0.1) | No (REST polling used) | — |
| PyArrow + Parquet + Zstd | 2,3,4,5,6,8 | Yes (26.0.0; zstd codec built-in) | Yes | lake normalizer, PIT joins |
| DVC | 2,6,7,8,9 | No | No | manifests are custom |
| Pandera | 2,3 | Yes (0.34.1) | **No** | quality contracts are hand-written |
| BLAKE3 | 2 | No | No (SHA-256 used) | — |
| NTP/chrony | 2,5 | No (Windows) | No (HTTP Date calibration) | pipeline clock |
| NumPy/SciPy | 3,6 | **No in venv** (system 2.5.3 / 1.18.1) | No | — |
| Statsmodels | 3,6 | No | No | — |
| Hypothesis | 3,4 | No | No | unittest used |
| Matplotlib/Plotly | 3 | No | No | — |
| Independent implementation | 3 | n/a | Partial | tests duplicate arithmetic |
| Triple-Barrier | 3 | n/a | Phase 1 labels only | `datasets/V33_BENCHMARK_LABELS.csv` |
| arch | 3 | No | No | — |
| Custom replay engine | 4 | n/a | No | — |
| HftBacktest | 4 | No | No | — |
| NautilusTrader | 4 | No | No | — |
| Numba | 4 | No | No | — |
| Feature/decision hashes | 5 | n/a | No | — |
| Structured JSON/Parquet logs | 5 | Yes (stdlib/pyarrow) | Yes | raw JSONL + Parquet lake |
| WS reconnect instrumentation | 5 | n/a | No | — |
| Walk-forward/purged CV/embargo | 6 | n/a | No | — |
| MLflow | 6,7,8,9 | No | No | — |
| PBO/Deflated Sharpe, bootstrap | 6 | No | No | — |
| LightGBM | 7 | No | No | — |
| Optuna | 7 | No | No | — |
| PyTorch/TFT | 7A | No | No | deferred |
| Transformers/FinBERT | 7B | No | No | deferred |
| Gymnasium/SB3 | 7C | No | No | deferred |
| PyTorch Geometric | 7D | No | No | deferred |
| Docker | 8 | Yes (Docker CLI present) | No | — |
| pip-tools/uv | 8 | No | No | `requirements.txt` only |
| systemd/supervisor | 8 | No (Windows) | No | — |
| Loki/Promtail | 8 | No | No | — |
| Restic/Borg | 8 | No | No | — |
| Object storage | 8 | No | No | — |
| Git tags/release manifests | 8 | Yes | Partial | tag `BASELINE-AUDIT-PRE-P0` only |
| Coverage tooling | 9 | No | No | — |
| Jupyter/HTML report | 9 | No | No | — |
| Independent reviewer | 9 | n/a | Partial | CodeRabbit one scoped review; Caveman local review |

Only Phase 0-2 tools are in scope now. Phase 3+ absences are expected and are not
defects; they are listed so the next phase's install list is explicit.

---

## 5. Phase 2 validation checklist status (17 roadmap items)

| Item | Status | Evidence / gap |
|---|---|---|
| Every required channel has a coverage status | PARTIAL | Smoke coverage reports exist; production channels absent |
| Every row has source and timestamp provenance | VERIFIED | schema + normalizers; unit tests |
| UTC conversion explicit | VERIFIED | `_ms_from`/`auto_ms`; unit tests |
| Event, receive, decision time separate | VERIFIED | schema fields; PIT tests |
| No future record enters an earlier decision | VERIFIED | PIT class 10 tests; leakage 0 |
| L2 replay starts only after a valid snapshot | VERIFIED (unit) | `test_l2_delta_requires_snapshot_first`; no L2 capture yet |
| L2 snapshot resets handled | PARTIAL | Flag logic only; no live L2 fixtures |
| Duplicate trade/event IDs detected | VERIFIED (unit) | quality test; Delta lacks IDs, documented |
| Sequence gaps recorded | VERIFIED (unit + smoke) | 507 Deribit flags; venue semantics unverified |
| Crossed books checked per venue semantics | VERIFIED (unit) | quality test; venue semantics not confirmed |
| Contract multipliers verified from official specs | PARTIAL | Field extracted; official spec check pending |
| Funding sign/settlement convention verified | PARTIAL | Rates captured; settlement field absent |
| Liquidation side semantics verified | MISSING | No liquidation data |
| Proxy data permanently marked proxy_only=true | VERIFIED | normalizer + quality tests; smoke manifests |
| Missing data causes explicit quality failure, not zero | VERIFIED | P2-08 fix + 2 tests; quarantine evidence |
| Compression and partitioning benchmarked | MISSING | Zstd used, no benchmark |
| Dataset manifest and checksums versioned | VERIFIED (smoke) | manifest v8/v16, SHA-256 per dataset; production pending |

---

## 6. Deduplicated missing-data acquisition manifest

All items are free/official unless marked. No purchase is authorized.

| ID | Missing data | Venue | Official/free source | Feasibility | Depends on |
|---|---|---|---|---|---|
| A1 | 14-day Delta ticker (mark/last/index, BBO, OI, funding) | Delta | REST `GET /v2/tickers` (smoke-verified) | High — rate-limited poll ≤1 s | — |
| A2 | 14-day Delta trades with IDs/sequence | Delta | Public REST has no IDs; WS `trades` (verify ID field) | Low → Tardis alternative | A5 or Tardis |
| A3 | Delta L2 snapshots + incremental | Delta | WS `ob_l2` (public) | Medium — needs WS client + sequence checks | websockets client |
| A4 | Delta liquidations | Delta | Endpoint not verified; possibly Tardis | Low | source verification |
| A5 | Tardis account/coverage/cost | Tardis | Paid subscription | Blocked — user authorization | — |
| A6 | Delta/Deribit options-chain history (IV/Greeks/OI) | both | Deribit `get_book_summary_by_currency` + ticker (free); Delta chain REST (free) | High — ≤60 s snapshots, 14 d | — |
| D1 | Deribit order book top-N + sequence | Deribit | `get_order_book` / WS `book` (free) | High | — |
| D2 | Deribit 14-day trades with IDs | Deribit | `get_last_trades_by_instrument` (free) | High — paginate | — |
| D3 | Deribit liquidations | Deribit | Trades with liquidation flag / Tardis | Medium — verify flag | source verification |
| D4 | Deribit forward/underlying curve | Deribit | `get_book_summary` + perp ticker (free) | High | A6 |
| B1 | Binance 14-day aggTrades (extend from 1 h) | Binance | `/fapi/v1/aggTrades` (free) | High — paginate | — |
| B2 | Binance OI history / L2 depth | Binance | `/futures/data/openInterestHist`, `/fapi/v1/depth` (free); liquidation forceOrders requires auth | Medium | — |
| Y1 | Bybit 14-day trades / OI (extend) | Bybit | `/v5/market/recent-trade`, `/v5/market/open-interest` (free) | High | — |
| Y2 | Bybit L2 orderbook | Bybit | `/v5/market/orderbook` (free) | High | — |
| O1 | OKX proxy data | OKX | Public API (free) | Blocked — DNS failure | network/DNS |
| E1 | Event calendar (FOMC/CPI/expiry) | official | Fed/BLS pages, versioned local calendar | Medium — clock fix + official URL | clock |
| L1 | PIT forward labels | local | Derive from captured prices | High — code only | A1/A6 |
| M1 | Decision ledger fields + one traceable PAPER candidate | local | Journal schema extension | Medium — Phase 2/4 boundary | — |

Deduplication: A1/A6/D4 collapse into the "14-day synchronized price + options chain"
capture; B1/B2/Y1/Y2 are proxy-only and must never feed live signals; A5 replaces
A2/A4/D1/D3 only if purchased.

---

## 7. Phase 1 NO_TRADE carry-forward blockers (not fixed here)

| ID | Blocker | Phase 2 impact |
|---|---|---|
| C-01 | Delta mark/last/index absent from official WS; 2/626,201 reference rows non-zero | J5/J1 cannot be production-validated; A1 required |
| C-02/C-03/C-04 | Scorer asymmetry (94.1 vs 38.9), neutral denominator (9.09), absolute-value direction, missing `_change_direction` | Phase 3, not Phase 2 |
| C-05 | Freshness conflation; unconditional `get_options_chain` | Phase 2 freshness fields exist; consumer fix is Phase 3/4 |
| C-06 | Options PAPER bypasses execution intelligence/event risk/EV | Later phase; LIVE options remains fail-closed |
| C-07 | 28 weight points deweighted (four components + liquidation) | Needs the data in §6 before scoring can be honest |
| C-09 | Event risk only Deribit funding window | Needs E1 |
| C-12/C-14 | Journals lack gate stage, event-risk, weight mask, lifecycle; metrics/trades never written; 1 corrupt row | M1 required for PIT decision timestamps |
| Entry gate | 0/7 fully met (3 partial, 4 not met) | Strategy analytics and labels remain gated |

---

## 8. Documentation inconsistencies observed (not changed)

- `docs/ROADMAP_REQUIREMENTS.md:69-80` still marks P2-01…P2-09 as `❌ Not started`
  although the code exists and is tested. Per the existing handoff rule, that file is
  updated only when acceptance evidence is complete; it was left unchanged.
- `docs/PROGRESS.md` and `docs/NEXT_SESSION.md` previously said "three joins"
  (pipeline-wired) while the roadmap requires nine; both now reference this report.
- The session task ID "P2-09" collides with roadmap requirement P2-09
  (manifest/checksums). This report concerns P2-06 join coverage, not P2-09.

## 9. What this task did not do

- No download, acquisition, installation, account creation or purchase.
- No code, threshold, scoring, risk, execution or exchange-routing change.
- No pytest run (no code changed); last suite result remains
  **6 failed / 59 passed** (2026-10-29).
- No commit, push, deploy, bot, orders or LIVE enablement.
- `docs/PHASE2_REQUIREMENTS_CHECKLIST.md` is still not written; this document covers the
  join/dataset half of that checklist.

---

## 8. P2-15 evidence update — 2026-11-01 (superseded by §10)

This section supersedes §1.1 only. It is measured on the P2-15 captures
(30-minute Delta L2, 27.5-minute concurrent live capture, 14-day Binance/Bybit OI,
6-hour Deribit trades). Full detail: `data/reports/phase2_p2_15_acquisition_20261101.txt`.

| # | Status 2026-11-01 | New evidence | Remaining blocker |
|---|---|---|---|
| J1 | PARTIAL | 4,367/4,367 trades joined to real Delta L2 at ≤753 ms within the 25-min overlap (leakage 0); venue-event guard flags 4,358 because `ob_updates ts` leads local receive by ~2.5 s (p50 +2,595 ms) | per-feed clock-skew estimation; 14-day L2 |
| J2 | PARTIAL | Same trade↔L2 pair; 4,597 real Delta trade events | no Delta execution-event dataset |
| J3 | VERIFIED (bounded live) | 49,616/49,616 option rows joined (36 ms–24.2 s, leakage 0) | 14-day options-chain history |
| J4 | PARTIAL | `expiry/strike/open_interest/contract_multiplier/implied_volatility/underlying` populated on 100 % of 23,380 Delta and 49,616 Deribit option rows | no per-instrument OI/multiplier join wired |
| J5 | VERIFIED (bounded live) | 729 tickers → 593 JOINED / 129 STALE / 3 MISSING / 4 FUTURE | 2 s tolerance vs REST polling gaps; residual clock skew |
| J6 | VERIFIED (bounded live) | distinct event/receive/local on every live row; event→receive p50 3,173 ms trades, 1,525 ms Delta ticker, −54 ms Deribit perp | production decision-timestamp ledger (Phase 3/4) |
| J7 | PARTIAL | funding timestamps on 8 h grid: Binance 366/366, Bybit 84/84; Deribit 672 hourly rows (84 on 8 h grid) | no explicit settlement field; no join wired |
| J8 | PARTIAL | 8,064 Bybit + 8,064 Binance OI rows / 14 d; `publication == event` 100 % | no separate publication timestamp; no join wired; proxy only |
| J9 | MISSING / BLOCKED | scan of all roots: no liquidation dataset | no free venue endpoint verified; Tardis unlicensed |

Tally remains **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING**. The count is
unchanged, but the evidence moved from a 20-second smoke to a 27.5-minute concurrent
live capture and a 30-minute clean L2 capture. No join is production-verified.

---

## 10. P2-16 clock and data-gap update — 2026-11-01

Supersedes §8. Measured on the P2-16 captures (600 s concurrent live, 600 s Delta L2,
6 h Deribit option trades) after fixing the receive clock. Full detail:
`data/reports/phase2_p2_16_clock_20261101.txt`.

**Clock correction first:** P2-15 received its timestamps from a clock calibrated on Delta's
HTTP `Date` header (re-measured −2,908.5 ms, MAD 1,005). A millisecond body-time consensus
across Binance, Bybit and Deribit gives **+86 ms** (MAD 29). Under that clock the Delta L2
feed measures **−177 ms** (MAD 2) instead of −2,595 ms, and trade-vs-book price consistency
peaks at +300 ms (BTC) / +900 ms (ETH). The "~2.5 s venue skew" no longer exists as a defect.

| # | Status 2026-11-01 | New evidence | Remaining blocker |
|---|---|---|---|
| J1 | **VERIFIED (bounded live)** ↑ | Overlap 2,163/2,163 JOINED, availability 0–624 ms, 0 FUTURE; full window 2,231 JOINED / 142 STALE; event-time raw 5 s 2,233 JOINED | 14-day L2; strict aligned guard still excludes 288/2,163 as uncertain |
| J2 | PARTIAL | trade→L2 pair stands in for execution events; 100 % availability join | no Delta execution-event dataset |
| J3 | VERIFIED (bounded live) | 17,380/17,380 JOINED under the raw guard (1.08–3.11 s); aligned guard excludes 2,868 (16.5 %) as uncertain | option chains carry no event time; no forward curve |
| J4 | PARTIAL | Delta 8,350 rows / 835 instruments, Deribit 17,380 / 1,738; 0.0 null ratio on expiry/strike/OI/multiplier/IV/underlying; OI > 0 on 94.5 % / 77.6 % | no per-instrument join; no official multiplier spec |
| J5 | VERIFIED (bounded live) | 248/261 (95.0 %) JOINED at 2 s, 257/261 (98.5 %) at 5 s, 3 future rows guard-excluded | no 24 h+ concurrent window |
| J6 | **PARTIAL** ↓ | trades/tickers/perp/L2 carry distinct event/receive/local/ingest; option chains carry **no event time** (8,350/8,350 Delta, 17,380/17,380 Deribit) | snapshot-only venues; no decision ledger |
| J7 | PARTIAL | Binance 366/366, Bybit 84/84 on the 8 h grid; Deribit 84/672 hourly | no settlement field; no join wired |
| J8 | PARTIAL | 8,064 + 8,064 OI rows; `publication == event` 100 % | no separate publication timestamp; proxy only |
| J9 | MISSING | Delta 404 on all liquidation paths; Binance WS silent (REST 200); Bybit `liquidation.*` retired; Bybit `allLiquidation.*` reachable but 0 events in 360 s; OKX blocked | no free venue dataset |

Tally: **3 VERIFIED (bounded live) / 5 PARTIAL / 1 MISSING**. Compared with §8, J1 moved up
on evidence and J6 moved down on evidence; the count is unchanged but two labels changed.

**Corrections to §8 carried out here:**
- §8's J1 "4,367/4,367 joined, leakage 0" is withdrawn. The P2-15 evidence file holds
  20 JOINED / 4,358 FUTURE; 4,367 came from an availability join run without the event guard,
  where "leakage 0" cannot be evaluated.
- §8's J5 "593 JOINED of 729 → VERIFIED" was 81.3 % coverage, below the 95 % rubric. It stays
  VERIFIED only because of the P2-16 re-measurement (95.0 % / 98.5 %).
- §8's J6 "distinct event/receive/local on every live row" was generalised from the trade
  feed; option-chain snapshots have no event time at all.
