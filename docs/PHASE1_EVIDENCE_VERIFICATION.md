# PHASE 1 — INDEPENDENT EVIDENCE VERIFICATION

**Project:** `E:\V33_Complete_Download\V 3.3`
**Verification date:** 2026-10-25
**Role:** Senior Crypto Quant Algo Developer / Institutional Trading Systems Reviewer
**Scope:** Verify the Phase 1 completion claim against the roadmap, the eight Phase 1 deliverables, source, tests and preserved runtime artifacts. Identify what must be resolved before Phase 2 analytics can be relied on.
**Constraints observed:** no code/config changes, no threshold changes, no bot start, no orders, no paid services, no Git reset/clean/commit/push, no new external code review, no bulk data acquisition. Delta remains trading/trigger; Deribit remains reference; Binance/Bybit/OKX remain offline audit/backtest proxies.

---

## 1. Verdict

**Phase 1 audit deliverables exist, are largely reproducible, and the core failure diagnosis holds. The previous status `PHASE 1 COMPLETE` is corrected to `PHASE 1 COMPLETE WITH DOCUMENTED LIMITATIONS (evidence-verified 2026-10-25)`.**

The correction is not a rejection of the audit. It separates three things the old status conflated:

1. **Audit work completed** — yes; all eight deliverables and the evidence artifacts exist.
2. **Audit claims verified** — mostly; the central runtime counts and source defects reproduce.
3. **Phase 2 entry conditions met** — no; the Phase 2 entry gate in `PHASE1_PHASE2_DATA_REQUIREMENTS.md` §4 remains largely unmet.

### 1.1 Verdict counts

| Scope | VERIFIED | PARTIAL | UNVERIFIED | BLOCKED |
|---|---:|---:|---:|---:|
| Phase 1 requirements (10 task-level + 10 validation + 1 lineage requirement = 21) | **15** | **6** | 0 | 0 |
| Mandatory channel bullets (18 Delta + 14 Deribit + 19 derived = 51) | **44** | **7** | 0 | 0 |

Two of the six PARTIAL requirements (A2, V6) are report-accuracy defects, not evidence gaps: A2 carries the Delta matrix summary error, and V6 carries two channel-mapping overstatements. Both are corrected in §6. The daily-row table error (§6.1) is an additional standalone claim correction, not a requirement verdict. After correcting A2/V6 the residual requirement position is **17 VERIFIED / 4 PARTIAL**: runtime direction-specific options confirmation (A4), runtime PAPER lifecycle (V8), failure-type separation for execution/infrastructure (V10), and end-to-end decision lineage (L1).

**Verdict semantics:** VERIFIED means the audit status is established from source plus at least one of a test, probe or preserved log artifact. A **BROKEN** or **ABSENT** channel can therefore be a VERIFIED audit finding. PARTIAL means the status is established only statically, is conditional, or has a material semantic/evidence limit. No requirement was marked BLOCKED solely because VPS logs are unavailable; the absence of VPS evidence is recorded as a limitation, not used to excuse claims about local evidence.

### 1.2 Phase 2 entry gate: not met

| # | Entry condition (`PHASE1_PHASE2_DATA_REQUIREMENTS.md` §4) | Status |
|---|---|---|
| 1 | Delta execution-price truth available and validated | **NOT MET** — mark/last/index are zero in the live collector; only BBO is independent |
| 2 | Synchronized Deribit + Delta chain snapshots for coverage window | **PARTIAL** — chain fetching exists; no coverage-window synchronization or manifest |
| 3 | Trade tapes carry IDs/sequence and aggressor side | **NOT MET** — IDs/sequence absent; aggressor side is inferred, not exchange-identified |
| 4 | Explicit event calendar coverage | **PARTIAL** — funding-window logic only; reference calendar incomplete |
| 5 | Decision ledger specified; one PAPER candidate traceable end-to-end | **NOT MET** — decision ledger absent; 0 candidates in 712,378 signals |
| 6 | Forward labels generated without look-ahead | **NOT MET** — no Phase 2 forward-label dataset yet |
| 7 | Datasets pass §3.2–§3.5 and have manifests | **PARTIAL** — PIT/quality scaffolding exists; no production datasets/manifests |

The roadmap explicitly allows Phase 2 to continue with unblocked analysis when an item is unavailable, provided it is documented and no field is fabricated and no gate is lowered. Local ingestion/PIT/quality work therefore remains valid; **Phase 2 strategy analytics and label construction must not proceed as if these conditions were satisfied.**

---

## 2. Evidence basis and version map

| Item | Verified value |
|---|---|
| Roadmap | `knowledge-base/Institutional_Crypto_Algo_Master_Roadmap.docx` |
| Roadmap SHA-256 | `1e891d3bc60e8b645c5178deb09e1eb25d6dbbf4e7a30da3b69618f56914dee6` |
| Baseline commit/tag | `30b7e68` — `BASELINE-AUDIT-PRE-P0` (2026-10-19 18:29 IST) |
| Current HEAD | `bb75dc2` — “Phase 0 complete — classifiers, manifests, baseline evidence captured” (2026-10-19 18:41 IST) |
| Tracked Python changes since baseline | none (`git diff --stat -- '*.py'` empty, working tree and index) |
| Phase 1 audited source vs current source | identical for tracked `.py`; Phase 2 additions are untracked (`storage/phase2/`, `tests/test_phase2_data_lake.py`, `tools/phase2_pipeline.py`, `config/phase2.yaml`) and outside the Phase 1 live path |
| Journal window | 2026-09-13 … 2026-09-27 UTC (712,378 signal rows) |
| Log window | 2026-09-22 … 2026-09-27 IST (1,132 process starts) |
| Runtime artifacts vs source commits | runtime artifacts predate the audit commits by roughly 3–5 weeks; **exact code/config version at runtime is unknown** |
| Python / packages | Python 3.12.10, pytest 9.1.1, DuckDB 1.5.6, PyArrow 26.0.0, ruff 0.17.1, mypy 2.4.0 (D-venv `D:\Crypto_Algo_Resources\venvs\v33`) |
| VPS / production logs | unavailable; no claim in this report about VPS behavior |

**Version limitation:** message strings in the preserved logs are compatible with current source, but no code commit hash, config hash or package lock is recorded in the journal. The logs are therefore historical evidence about a compatible build, not proof about the current byte-for-byte source/config.

---

## 3. Requirement-to-evidence matrix (21 requirements)

Legend: **V** = VERIFIED, **P** = PARTIAL.

### 3.1 Task-level acceptance (10)

| ID | Requirement | Evidence and current anchor | Verdict | Phase 2 impact |
|---|---|---|---|---|
| A1 | Trace entry → config → adapters → normalization → features → scorer → Deribit reference / Delta trigger → risk/freshness/kill → execution/PAPER | `docs/PHASE1_ARCHITECTURE_MAP.md` §2–§7; AST import probe across 10 live-path modules; gate order `main_async.py:L563-L780`; execution call chain `main_async.py:1138` → `execution/execution_engine.py:355` → `execution/execution_intelligence.py:201` | **V** (static) | Static trace is sufficient for architecture; runtime continuity of Delta WS/Deribit chain is still unproven |
| A2 | Audit every Delta, Deribit and derived channel and classify it | `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md` (66 rows: 20/18/28); every row has a consumer or absence anchor; Delta summary arithmetic is wrong (§6.2) | **P** | Classification is usable; summary counts must not be quoted until corrected |
| A3 | Separate static call-path evidence from runtime proof | Architecture map §1/§10; decision-log evidence §1/§7; every limitation labeled | **V** | Phase 2 must keep the same separation |
| A4 | Verify direction-specific BUY_CALL / BUY_PUT confirmation | `execution/options_selector.py:L180-L220` (BULLISH→call, BEARISH→put, NEUTRAL→`NO_TRADE_NEUTRAL_BIAS`); `main_async.py:L730-L768`; 0 of 712,378 signals reached the options path | **P** (static only) | No runtime option-selection evidence exists; Phase 2 options analytics cannot claim observed selection behavior |
| A5 | Enumerate all NO_TRADE reasons and gate precedence | `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md`; 14 top-level stages verified at `main_async.py:L563-L780`; exact runtime reason counts in §7.1 | **V** | Vocabulary collisions remain a correction item (C-12/backlog), not a missing audit |
| A6 | Root-cause the four baseline failure clusters | `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md`; probe arithmetic bull 94.1 vs bear 38.9, neutral denominator 9.09 vs 100; six failing tests reproduce | **V** | These are Phase 3 strategy corrections, not Phase 2 data work |
| A7 | Finalize Phase 2 data requirements | `docs/PHASE1_PHASE2_DATA_REQUIREMENTS.md` D1–D12, coverage, validation, entry gate | **V** | Document is usable; entry gate status is §1.2 |
| A8 | Produce a prioritized correction backlog | `docs/PHASE1_CORRECTION_BACKLOG.md` C-01…C-22 with severity, action, acceptance, dependency | **V** | Items must stay in their assigned phases; no Phase 2 trading-logic fixes |
| A9 | No production strategy/scoring/risk/execution changes | `git diff` empty for tracked Python; config thresholds unchanged; only docs/data/untracked Phase 2 scaffolding added | **V** | Preserve |
| A10 | No live bot started / no orders submitted | No process started by the audit; lifecycle DB 0 events; trade/metrics/options trade CSVs header-only | **V** (session claim) | Local, not VPS proof |

### 3.2 Validation checklist (10)

| ID | Requirement | Evidence and current anchor | Verdict | Phase 2 impact |
|---|---|---|---|---|
| V1 | Existing Git commit recorded | tag `BASELINE-AUDIT-PRE-P0` at `30b7e68`; HEAD `bb75dc2` | **V** | Runtime artifacts still lack a version stamp |
| V2 | Existing test suite run before modifications | `data/reports/phase1_test_rerun.txt`: 6 failed / 24 passed in 1.57 s; same six failures reproduce now | **V** | Current suite has Phase 2 additions: 6 failed / 57 passed |
| V3 | Python and package versions recorded | `PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md` L6; `NEXT_SESSION.md` L395–L397; re-checked on D-venv | **V** | Versions of the historical runtime are still unknown |
| V4 | Current NO_TRADE reasons enumerated | `PHASE1_NO_TRADE_AND_GATE_MAP.md`; journal reason counts sum exactly to 712,378 | **V** | `DECISION_NO_TRADE_SCORE` hides component cause; journal lacks gate stage |
| V5 | All gates identified | 14-stage precedence; execution gate 14 reasons; kill-switch ordering; thresholds reconciled | **V** | Split thresholds are verified defects (confirmation 50 vs 60; Delta 750 vs 500 ms) |
| V6 | Every external input mapped to a consuming module | Matrix maps all channels, including absent ones; two mapping overstatements (R-07 multiplier/settlement, R-15 surface) corrected in §6.6–§6.7 | **P** | Corrections do not change the consumer map materially |
| V7 | Deribit and Delta conditions separately logged | Separate `source_*` fields, `deribit_chain_age_ms`, reference-price venue fields; separate runtime reasons (`DELTA_STALE` 218,379 vs `DERIBIT_OPTIONS_STALE` 1,098) | **V** | No single gate-stage field ties them to a terminal decision |
| V8 | Current PAPER order lifecycle understood | `execution/paper_journal.py` lifecycle schema; `main_async.py:1021` options direct `enter`; `main_async.py:1138` futures `execute`; lifecycle DB 0 events; 0 trade rows | **P** | Understanding is static; no runtime order lifecycle exists to validate |
| V9 | No threshold loosened merely because no trades | Git diff empty; `config/config.yaml` and `config/settings.py` unchanged | **V** | Keep as a guardrail |
| V10 | Evidence distinguishes missing / stale / invalid / score failure / risk block / execution block / kill switch / infrastructure failure | §7.2; journal reasons distinguish most; execution block and infrastructure failure have no first-class field/instance | **P** | C-12 journal instrumentation is required for a clean distinction |

### 3.3 Data-lineage / decision-explanation addition (1)

| ID | Requirement | Evidence and current anchor | Verdict | Phase 2 impact |
|---|---|---|---|---|
| L1 | Raw event → normalized field → feature → score component → gate → terminal reason → final decision; no invented explanation | Architecture map, gate map and journal cover raw→component→reason; `paper_journal.py:SIGNAL_FIELDS` lacks `gate_stage`, `block_code`, event-risk state, weight mask, data ages, order intent and lifecycle link; `X-28` decision ledger absent | **P** | Static lineage exists; runtime lineage cannot be reconstructed end-to-end |

---

## 4. Mandatory channel matrix (51 roadmap bullets)

Implementation classes: **C** = CONSUMED, **M** = mixed/partial, **A** = absent, **B** = broken, **P/O** = proposed-only. Verdict uses the semantics in §1.1.

### 4.1 Delta execution channels (18 bullets)

| # | Roadmap bullet | Impl. | Producer → consumer / gate path | Evidence | Verdict | Phase 2 note |
|---|---|---|---|---|---|---|
| D1 | trades | C | WS `trades` → perp CVD → composite CVD / footprint → scorer | `adapters/delta_ws_marketdata.py:L615-L642`; `analytics/cvd_engine.py:L325-L331` | **V** | Trade prints are usable, but no IDs/sequence |
| D2 | trade IDs | A | none → no dedupe/ordered reconstruction | `_parse_trade` returns no `id`; `delta_ws_marketdata.py:L615-L642` | **V** (absence) | Blocks Phase 2 entry #3; schema declares `trade_id`/`sequence_id` at `storage/phase2/schema.py:L31-L32` |
| D3 | aggressor side | C | `buyer_role` (`r`) → `side`; raw `side` fallback | `delta_ws_marketdata.py:L621-L625` | **P** | Side is inferred, not exchange trade-ID-linked; semantics unverified |
| D4 | quotes | C | `ob_l1` BBO → spread, mid, cross-engine price, OFI, liquidity | `delta_ws_marketdata.py:L261-L275`, `L455-L493`; `delta_adapter.py:L943-L1023` | **V** | Only independent execution price; gaps remain |
| D5 | book ticker | A | no separate ticker stream; official WS subscribes `ob_l1`/`ob_l2`/`trades` | `delta_ws_marketdata.py:L271-L275`; `_parse_ticker` (`L533+`) is reachable only for a `ticker`/`v2/ticker` message (`L329-L335`), which the live collector never subscribes | **V** (absence; functional quote coverage via D4) | Mark/last/index cannot be recovered from this stream |
| D6 | L2 snapshots | C | `ob_l2` → orderbook, depth, spread, OBI, execution checks | `delta_ws_marketdata.py:L495-L531`; `delta_adapter.py:L1802-L1812` | **V** | No sequence continuity |
| D7 | L2 incremental updates | A | channel treated as snapshot; no delta application | `_parse_l2` returns no sequence/prev-seq | **V** (absence) | Blocks exact book reconstruction |
| D8 | sequence numbers | A | none parsed or checked | same as D7; `_parse_trade` also lacks sequence | **V** (absence) | Blocks Phase 2 entry #3 |
| D9 | order acknowledgements | A | PAPER only; LIVE options fail-closed; no private order WS | `delta_adapter.py:L640-L690`; `config/execution_mode.py`; execution gate | **V** (absence) | No exchange ack evidence exists |
| D10 | fills | A | PAPER model only; no exchange fill feed | same; lifecycle DB 0 events | **V** (absence) | Do not claim fills occurred |
| D11 | rejects | A | no exchange reject feed; `OPTIONS_REJECT` is a local pre-submit reason | `main_async.py:L995-L1036` | **V** (absence) | Local rejection ≠ exchange rejection |
| D12 | cancels | A | none | same as D9 | **V** (absence) | — |
| D13 | mark price | B | forced `0.0` in L1/L2; REST ticker not mapped; futures entry uses `mark or last` | `delta_ws_marketdata.py:L475-L492`, `L513-L530`; `main_async.py:L1071-L1074`; probe mark>0 in 2/626,201 reference rows | **V** (defect proven) | **Primary Phase 2 blocker** (D1) |
| D14 | index price | B | forced `0.0`; Delta basis becomes zero | `delta_ws_marketdata.py:L476-L477`, `L514-L515`; `delta_adapter.py:L990-L992` | **V** (defect proven) | Blocks basis/execution-price truth |
| D15 | OI | C | REST `_poll_funding_oi` → cross-engine OI, CVD context | `delta_adapter.py:L1098-L1118`; `cvd_engine.py:L516-L523` | **V** | Snapshot only; no sequence |
| D16 | funding | M | REST snapshot → cross-engine/execution freshness (C); WS ticker funding stays 0 → scorer constant 60 (B) | `delta_adapter.py:L1079-L1097`; `main_async.py:L364-L375`; constant `oi_funding_score=60.0` set at `main_async.py:L370-L371` | **V** (split proven) | Phase 2 must use REST funding, not the scorer path |
| D17 | liquidations | C | REST/stream liquidation events → cross-engine and microstructure score | `delta_adapter.py:L1366-L1412`; `delta_vs_deribit_engine.py:L412-L446` | **P** | No runtime liquidation events observed; consumer wiring is static |
| D18 | latency and receive timestamps | C | `apply_timestamp_contract` for L1/L2/trades; local ingest ms → freshness/latency | `delta_ws_marketdata.py:L465-L492`, `L503-L530`, `L626-L642` | **V** | Receive timestamps exist; true RTT/latency is not measured |

**Delta count:** 16 V / 2 P. Implementation: 7 C, 1 M, 8 A, 2 B.

### 4.2 Deribit reference channels (14 bullets)

| # | Roadmap bullet | Impl. | Producer → consumer / gate path | Evidence | Verdict | Phase 2 note |
|---|---|---|---|---|---|---|
| R1 | options instruments | C | REST `book_summary` → `OptionStrike` identity/strike/expiry/right → GEX / selector | `deribit_adapter.py:L835-L1045` | **V** | Instrument currency parsed and discarded; see R9/R10 |
| R2 | option chain | C | 2 s REST poll → GEX primary, selector, options paper | `deribit_adapter.py:L948-L963`; `dealer_gex.py:L380-L432` | **V** | Primary GEX source is Deribit, as required |
| R3 | bid/ask quotes | C | chain bid/ask/mark + perp book → GEX eligibility, selector, paper fills | `deribit_adapter.py:L1009-L1011`; `options_selector.py:L132-L133` | **V** | Paper fills use these quotes |
| R4 | trades | C | perp trades WS → Deribit CVD (30% composite) | `deribit_adapter.py:L1229-L1249`; `cvd_engine.py:L333-L336` | **V** (perp only) | No option-trade tape consumer found |
| R5 | IV | C | chain mark/bid/ask IV → GEX filters/scoring, IV-rank, selector | `dealer_gex.py:L561-L735`, `L843-L853` | **V** | Percent/ratio normalization exists |
| R6 | OI | C | chain OI → GEX eligibility, cross-engine reference | `dealer_gex.py:L561-L735`; `deribit_adapter.py:L1250-L1255` | **V** | — |
| R7 | expiry | C | instrument name → expiry timestamp → filters/risk | `deribit_adapter.py:L974-L980`, `L1061+` | **V** | — |
| R8 | strike | C | instrument name → strike → GEX/selector | `deribit_adapter.py:L977-L979` | **V** | — |
| R9 | contract multiplier | M | **config assumption** `contract_multiplier=1.0` → GEX; not ingested from exchange metadata | `config/settings.py:L112`; `dealer_gex.py:L592`, `L632-L643`; `deribit_adapter.py:OptionStrike` has no multiplier field | **P** | Options P&L/backtest economics must record this assumption |
| R10 | settlement currency | M | instrument currency parsed as `_ccy` but **discarded**; no settlement field; paper engine uses asset label | `deribit_adapter.py:L977`; `execution/options_paper_engine.py` currency fields only | **P** | Verify USDC settlement convention before options analytics |
| R11 | underlying / forward reference | M | `underlying_price` per row and `spot_ref`; no forward curve | `deribit_adapter.py:L1012-L1016`; `dealer_gex.py:L402` | **P** | Underlying is covered; forward reference is not |
| R12 | Greeks | M | chain `greeks` consumed; local Black-Scholes fallback when near zero; call gamma sign forced negative | `dealer_gex.py:L620-L636`, `L697-L698` | **V** (defect proven) | Do not present local Greeks as exchange data |
| R13 | volatility-surface inputs | A | no IV-surface builder/consumer; per-strike IV only; `_attach_matched_surface` is a design-only GEX-overlap diagnostic | `dealer_gex.py:L792-L831`; no surface module | **V** (absence) | Phase 2 may acquire surface inputs; live path does not consume them |
| R14 | funding / derivatives reference where consumed | C | Deribit funding REST → cross-engine funding, event-risk funding window | `deribit_adapter.py:L1177-L1205`; `execution/event_risk.py:L130-L147` | **V** | Event risk is funding-window only |

**Deribit count:** 11 V / 3 P. Implementation: 9 C, 4 M, 1 A, 0 B.

### 4.3 Derived channels (19 bullets)

| # | Roadmap bullet | Impl. | Producer → consumer / gate path | Evidence | Verdict | Phase 2 note |
|---|---|---|---|---|---|---|
| X1 | CVD | M | Delta perp + Deribit perp CVD → composite → scorer `spot_perp_cvd` (C); spot CVD is self-referential (B) | `cvd_engine.py:L325-L375`, `L480-L531`; `config/config.yaml` same spot/perp symbols | **V** (split proven) | True spot CVD is unavailable |
| X2 | OFI | C | L1 book changes → `order_flow` component | `live_microstructure.py:L24-L37`, `L94-L102` | **V** | L1-only; no L2 OFI |
| X3 | order-book imbalance | C | both venues' L1/L2 → cross-engine confirmation, microstructure | `delta_vs_deribit_engine.py:L386-L410` | **V** | Denominator semantics audited |
| X4 | microprice | P/O | `features/feature_builder.py` only; not imported by live path | `feature_builder.py:L50`, `L69`, `L784-L798` | **V** (absence) | Do not attribute live decisions to microprice |
| X5 | spread | C | Delta book → futures pre-check, execution gate, options selector | `main_async.py:L1063-L1069`; `execution_intelligence.py:L261-L268` | **V** | — |
| X6 | depth | C | Delta book liquidity → scorer, sizing, execution gate | `main_async.py:L378-L382`; `execution_intelligence.py:L270-L279` | **V** | — |
| X7 | realized volatility | M | `_structure` computes RV only as a normalizing scale; exported feature is price-impact/market structure | `live_microstructure.py:L39-L51` | **P** | A standalone RV feature is not available |
| X8 | basis | B | Delta ticker basis is zero because mark/index are zero | `delta_vs_deribit_engine.py:L311-L341`; `delta_adapter.py:L990-L992`; probe basis 0 | **V** (defect proven) | Must not be used in Phase 2 labels |
| X9 | funding cash flow | M | cross-engine funding consumed (C); scorer funding path constant 60 (B) | `delta_vs_deribit_engine.py:L343-L365`; `main_async.py:L364-L375` | **V** (split proven) | Use cross-engine value or external funding data |
| X10 | OI change | M | CVD `oi_change_pct` consumed (C); cross-engine OI direction uses absolute OI (B) | `cvd_engine.py:L516-L523`; `delta_vs_deribit_engine.py:L367-L384` | **V** (split proven) | Direction must come from signed change, not OI level |
| X11 | liquidation imbalance | C | Delta + Deribit liquidation records → net imbalance → microstructure/confirmation | `live_microstructure.py:L64-L75`; `delta_vs_deribit_engine.py:L412-L446` | **P** | No runtime liquidation events observed |
| X12 | GEX | C | Deribit primary chain → dealer GEX → score/gate/exits | `dealer_gex.py:L376-L543`; `main_async.py:L676-L681` | **V** | `gex_valid` is row presence, not data-quality proof |
| X13 | Vanna | C | chain/local Greeks → vanna/charm component | `dealer_gex.py:L642-L643`; `institutional_scorer.py:L240-L252` | **V** | Provenance caveat from R12 |
| X14 | Charm | C | same as Vanna | same | **V** | Same caveat |
| X15 | Gamma Flip | C | zero-cross of cumulative GEX; requires both venues for `flip_valid` | `dealer_gex.py:L435-L502`; `main_async.py:L725` | **V** (conditional) | Valid only 1.46% of rows |
| X16 | Max Pain | A | no live computation/consumer | `X-18` matrix; no source | **V** (absence) | Phase 2 may add offline; not live |
| X17 | regime state | C | `regime_hint` → journal/request metadata | `main_async.py:L336` | **V** (descriptive) | No gate depends on it |
| X18 | liquidity state | C | `get_liquidity` → scorer/sizing/execution gate | `main_async.py:L378-L382`; `execution_intelligence.py:L270-L279` | **V** | — |
| X19 | freshness state | M | adapter `FreshnessMeta`/DQ → scorer, kill, execution (C); conflated semantics (B) | `main_async.py:L342-L352`; `delta_vs_deribit_engine.py:L118-L142`; probe `delta_fresh=False` while ticker valid | **V** (defect proven) | **Phase 2 PIT semantics must not reuse this conflation** |

**Derived count:** 17 V / 2 P. Implementation: 11 C, 5 M, 2 A/P, 1 B.

### 4.4 Count reconciliation with the expanded audit matrix

The roadmap names **18 Delta + 14 Deribit + 19 derived = 51 bullets**. The audit matrix expanded these to **66 rows** (20 Delta, 18 Deribit, 28 derived). The expansion is not one-to-one: some roadmap bullets are merged into one row (e.g. four order-lifecycle bullets → D-17; quotes + book ticker → D-01), while others are split or supplemented with audit-added rows (e.g. Delta last price D-08, Delta options chain D-14, Delta options IV D-15, Delta spot CVD D-16, heartbeat D-18, volume stats D-20; Deribit perp ticker R-01, spot metric R-03, liquidations R-06, max pain R-16, gamma flip R-17, flip agreement R-18). Therefore **66 rows ≠ 51 bullets**; only the 51-bullet matrix in §4 is the roadmap coverage count. The expanded matrix also contains two COLLECTED-BUT-UNUSED rows (D-15, R-14).

The statement “20 Delta channels” in `PHASE1_ACCEPTANCE_CHECKLIST.md` is therefore a **matrix-row count**, not the roadmap channel count. Both numbers are valid if labeled correctly.

---

## 5. Important claims confirmed

All counts below were recomputed from the preserved artifacts with a tolerant Python `csv` reader; DuckDB `read_csv_auto` failed on the known corrupt row (see §9).

| # | Claim | Verified value and anchor |
|---|---|---|
| C1 | Signal journal census | 712,378 rows; all decisions `NO_TRADE`; `signal_action` is `NO_TRADE` on 712,377 rows and one corrupt numeric token; daily 2026-09-16 = **85,631** (not 86,231) |
| C2 | Score distribution | max final **74.54279639907693**; max raw 69.5428; 0 rows ≥75; 0 rows ≥80; p50/p90/p99/p99.9 recorded in `phase1_log_probe_scores.json` |
| C3 | Binding reason census | `DECISION_NO_TRADE_SCORE` 426,680; `DELTA_STALE` 218,379; `KILL_SWITCH_ACTIVE` 65,915; `DERIBIT_OPTIONS_STALE` 1,098; `DATA_QUALITY` 305; corrupt 1 — sums exactly to 712,378 |
| C4 | Reference-price integrity | 626,201 rows: VALID 623,923 / STALE 2,152 / MISSING 126; both bid/ask >0 in 626,075; `delta_execution_price` zero in 126; mark>0 in 2; last>0 in 2; Deribit reference zero in 3,498 |
| C5 | Deweighting | `source_options_flow`, `source_structure`, `source_order_flow`, `source_footprint`, `source_liquidation` are `DEWEIGHTED_0` on 712,377/712,378 rows (one corrupt row); 28 configured weight points excluded |
| C6 | Component-field semantics | `component_options_flow/structure/order_flow/footprint` are all-zero on 219,783 rows, parseable-nonzero on 426,680 rows, and blank on 65,915 rows (the `KILL_SWITCH_ACTIVE` cohort). They are raw component scores where present, **not** weighted contributions. The journal has no weight mask or availability status per component beyond `source_*` |
| C7 | Gamma-flip agreement | `flip_valid` true 10,400 / 712,378 = **1.46%**; 143,200 flip-disagreement warnings; observed warning range **0.4% to 33.535%**, not 14–21% |
| C8 | Kill switch / restart churn | 130 kill activations, all `DELTA_STALE`; 52 auto re-arms; 1,132 process starts in ~5 days; 130/1,132 ≈ 11.5%, roughly one restart every 6 minutes |
| C9 | Execution-stage silence | zero execution-stage log messages; `PHASE10_GEX_PAPER_TRADES.csv`, `PHASE11_OPTIONS_PAPER_TRADES.csv`, `PHASE10_GEX_PAPER_METRICS.csv` are header-only; lifecycle SQLite DB has 0 events |
| C10 | Delta feed composition | official WS subscribes `ob_l1`, `ob_l2`, `trades` only (`delta_ws_marketdata.py:L271-L275`); `_parse_l1`/`_parse_l2` force last/mark/index/funding/OI to 0; `_parse_ticker` (`L533+`) is reachable only for a `ticker`/`v2/ticker` message (`L329-L335`), which the live collector never subscribes |
| C11 | Scorer failure arithmetic | probe bull 94.1 vs bear 38.9 (difference 55.2); neutral-inclusive confirmation 9.0909 vs 100 if neutrals excluded; absolute OI and price directions both BULLISH |
| C12 | Gate precedence | 14-stage order verified at `main_async.py:L563-L780`; kill switch updated before scoring; GEX validity, stale/DQ, score, cross-gate, router, futures/options, execution |
| C13 | Options path bypass | options branch calls `self._options.enter(...)` directly at `main_async.py:1021`; futures branch calls `self._exec.execute(req)` at `main_async.py:1138`, which calls `run_full_gate` at `execution/execution_engine.py:355` |
| C14 | Threshold split | cross-engine confirmation floor 0.50 (`config/settings.py:L334`) vs execution floor 60 (`EntryThresholds.min_confirmation_score`); Delta kill threshold 750 ms vs execution gate 500 ms; kill detail string still says “>500ms” |
| C15 | Deribit is reference-only | GEX primary chain is Deribit (`dealer_gex.py:L380-L432`); no Deribit order path found; options execution uses Deribit chain quotes for PAPER |
| C16 | Test baseline | six failures reproduce exactly (two freshness `get_options_chain`, two directional asymmetry, neutral denominator, missing `_change_direction`); Phase 1 run 6 failed/24 passed; current full suite 6 failed/57 passed; PIT class 10 passed |
| C17 | PIT fix status | stale+future row now returns `FUTURE_EVENT_TIME`, raises on `assert_no_leakage`; Phase 2 test file 33 passed; residual `assert_no_leakage()` fail-open on a table without `join_status` remains unreachable from the public path |
| C18 | Git/source state | baseline `30b7e68`, HEAD `bb75dc2`; no tracked `.py` diff; Phase 2 code untracked and outside the Phase 1 path |

---

## 6. Claims corrected or not substantiated

| # | Original claim / implication | Verified position | Action |
|---|---|---|---|
| 6.1 | `PHASE1_DECISION_LOG_EVIDENCE.md` §2.1 daily table: 2026-09-16 = **86,231**; table total 712,978 | Artifact and recomputation: **85,631**; total **712,378** | Correct the table; do not quote 712,978 |
| 6.2 | Delta summary: “20 rows — 8 CONSUMED, 1 COLLECTED-BUT-UNUSED, 1 ABSENT-with-data-gap, 1 ABSENT, 4 BROKEN, 2 ABSENT” (=17) | Reconciled: **9 CONSUMED** (D-01,02,04,09,11,13,14,18,19), **1 COLLECTED-BUT-UNUSED** (D-15), **4 ABSENT** (D-03,05,17,20), **6 BROKEN** (D-06,07,08,10,12,16) = 20 | Correct the summary line |
| 6.3 | “20 Delta channels” as the roadmap requirement | Roadmap has **18 Delta bullets**; matrix has 20 rows after splits/additions | Label the number as matrix rows |
| 6.4 | Score threshold “never mathematically reachable” in 13 days | Only **not reached in the observed sample**; a 74.54 maximum does not prove a mathematical ceiling | Replace “mathematically unreachable” with “not reached in 712,378 observed decisions” |
| 6.5 | “14–21%” flip disagreement | Daily subset may show 14–21%; full 143,200-warning range is **0.4%–33.535%** | Correct the range and cite both if needed |
| 6.6 | R-07: multiplier and settlement currency “CONSUMED” from Deribit instruments | `_ccy` is parsed and discarded; `OptionStrike` has no multiplier/settlement fields; GEX multiplier comes from config `1.0` | Reclassify those fields as PARTIAL/assumption; add to Phase 2 options-economics checks |
| 6.7 | R-15: “no surface builder or surface consumer” | No IV-surface builder/consumer, but `_attach_matched_surface` (`dealer_gex.py:L792-L831`) is a design-only matched-pair GEX diagnostic | Reword to “no IV-surface builder; matched-GEX diagnostic exists, not used for scoring” |
| 6.8 | “28 weight points deweighted on every row” | True via `source_* = DEWEIGHTED_0` on 712,377/712,378 rows; **component values are all-zero on 219,783 rows, nonzero on 426,680 and blank on 65,915**, so component fields must not be read as weighted contributions | Clarify journal semantics; add weight mask in C-12 |
| 6.9 | “All 712,378 signals were NO_TRADE” | All **decisions** are NO_TRADE; the action field has 712,377 NO_TRADE plus one corrupt numeric token | Use “all decisions” |
| 6.10 | Runtime logs describe the current source/config | Logs (2026-09-22…27) and journal (2026-09-13…27) predate the commits (2026-10-19); exact version unknown | Add version stamping (C-12) before reusing logs as ground truth |
| 6.11 | “Deribit and Delta conditions separately logged” at decision level | Separate source fields and reasons exist; no single `gate_stage`/`block_code` field ties venue condition to terminal decision | Partial; C-12 |
| 6.12 | Current PAPER lifecycle is “understood” | Static lifecycle is mapped; lifecycle DB has 0 events, 0 trade rows, and no runtime candidate | Label static-only; do not claim observed lifecycle |
| 6.13 | “Zero execution-stage log messages” proves execution blocks never happened | It proves no execution-stage message was emitted; without gate-stage IDs it does not prove the loop reached execution and passed | Keep as an evidence limitation |
| 6.14 | 1,132 process starts imply a crash loop | Restart frequency is proven; root cause is not. Could be supervisor policy, deploys, or crashes | Record as unresolved infrastructure observation |
| 6.15 | Absence of fields proves exchange-wide API absence | Only the collector path is proven to omit them; no claim is made about Delta's public API | Keep scope to collector/source |

**Not substantiated at all (correctly not claimed in the deliverables):** VPS behavior, live option selection, fills/rejects, exchange-wide API limitations, exact historical runtime version, and any mathematical score ceiling.

---

## 7. Behavioral verification

### 7.1 NO_TRADE vocabulary and gate precedence

The 14-stage precedence at `main_async.py:L563-L780` is verified. Runtime reason counts sum exactly to the journal census (§5 C3). The following semantic defects are confirmed and remain backlog items, not Phase 1 evidence gaps:

- `DELTA_STALE` is also produced from the CVD tape (`main_async.py:L352` sets `inp.delta_fresh = cvd_result.delta_perp_fresh`), so a quiet tape can present as an execution-feed failure.
- `DERIBIT_OPTIONS_STALE` appears at more than one layer (GEX block, kill update, execution gate); the kill switch deliberately does not treat Deribit chain staleness as a global kill (`risk/kill_switch.py:L210-L215`).
- `DECISION_NO_TRADE_SCORE` is a terminal reason that hides which component caused the score failure.
- `DELTA_PRICE_MISSING` is a futures terminal block caused by the missing ticker fields.
- Confirmation is `<50` in the cross-engine gate and `<60` in the execution gate; Delta freshness is 750 ms in the main kill path and 500 ms in the execution gate.
- The options leg bypasses `ExecutionIntelligence.run_full_gate` entirely.

### 7.2 Failure-type discrimination

| Failure type | Runtime evidence | Limit |
|---|---|---|
| Data missing | reference `MISSING` 126; `DATA_QUALITY` 305; chain-missing paths | Missing vs stale is distinguishable in reference rows; not all channels have a missing counter |
| Data stale | `DELTA_STALE` 218,379; `DERIBIT_OPTIONS_STALE` 1,098; reference `STALE` 2,152 | Staleness source is conflated (tape vs ticker) |
| Feature invalid | `source_* = DEWEIGHTED_0` 712,377; `greeks_valid` false 5,085; `flip_valid` false 701,978 | No weight mask; component fields are raw scores |
| Score failure | `DECISION_NO_TRADE_SCORE` 426,680; max 74.5428 | Component cause is hidden |
| Risk block | 0 runtime instances | Never reached in the sample |
| Execution block | 0 execution-stage messages | Cannot distinguish “not reached” from “passed” without gate-stage IDs |
| Kill switch | 65,915 active decisions; 130 activations, all Delta stale | Deribit stale deliberately excluded |
| Infrastructure failure | 1,132 process starts in ~5 days | Cause unknown; no first-class journal reason |

### 7.3 PAPER order lifecycle

- Options: `main_async.py:1021` calls `self._options.enter(...)` directly; the selector maps BULLISH→call, BEARISH→put, NEUTRAL→no trade. There is no re-check that the candidate right matches bias inside `enter`, and no execution-intelligence gate.
- Futures: `main_async.py:1138` calls `self._exec.execute(req)`; `execution_engine.py:355` calls `run_full_gate` with confirmation, institutional score, DQ, kill, portfolio risk, event risk and net EV.
- `paper_journal.SIGNAL_FIELDS` records decisions, scores, statuses and paper position; it lacks gate stage, block code, event-risk state, data ages, weight mask, raw order intent and lifecycle link.
- Runtime: 0 trade rows, 0 metrics rows, 0 lifecycle events, 0 options/futures fills. **No runtime order lifecycle was observed.**

### 7.4 Data-lineage graph completeness

Static lineage is strong from raw event to score component and from reason to decision. It is incomplete at:

- raw event → normalized field for sequence/trade-ID-dependent features (absent);
- component → gate for the options leg (bypassed);
- gate → terminal reason (no `gate_stage`/`block_code` in the journal);
- decision → order/fill (no intent/lifecycle link);
- decision explanation (no persisted P4 decision ledger, X-28).

This is a **PARTIAL** lineage requirement (L1), not a missing architecture map.

---

## 8. Phase 2 handoff

### A. Phase 1 evidence gaps that must be resolved (or explicitly waived) before Phase 2 analytics/labels are trusted

| ID | Gap → requirement | Root cause / uncertainty | Impacted files/data | Small correction or verification | Acceptance test | Dependency |
|---|---|---|---|---|---|---|
| A-1 | Delta execution-price truth (C-01; Phase 2 D1; entry gate #1) | Official WS has no ticker; L1/L2 parsers zero mark/index/last; only BBO is independent | `adapters/delta_ws_marketdata.py`, `adapters/delta_adapter.py`, `main_async.py:L1071-L1074`, `datasets/V33_EXECUTION_REFERENCE_PRICES.csv` | Acquire or derive timestamped execution price from an independent source and record provenance; do not treat BBO mid as mark | ≥99.9% nonzero execution price over 24 h, timestamped, manifest + checksum | Historical data source; no live trading change |
| A-2 | Trade IDs / sequence (matrix D-05/D-03; roadmap D2/D8; Phase 2 D7; entry gate #3) | `_parse_trade` emits no id/sequence; L2 has no sequence; schema already declares `trade_id`/`sequence_id` | `delta_ws_marketdata.py:L615-L642`; `storage/phase2/schema.py:L31-L32` | Acquire exchange trade IDs/sequence or document a dedupe rule that does not depend on them; validate monotonic sequence | Reconstructed trade count matches raw tape; duplicate rate 0; sequence gap report | A-1 source selection |
| A-3 | Spot vs perp identity (C-17; Phase 2 D7/D8) | Config uses the same Delta symbol for spot and perp; adapter aliases perp onto both store keys | `config/config.yaml`; `delta_adapter.py:L623-L638`; `analytics/cvd_engine.py:L297-L331` | Acquire true spot trades/quotes or explicitly scope Phase 2 to perp-only features | Spot/perp symbol provenance distinct in manifest; no self-referential CVD | Historical spot data |
| A-4 | Freshness/PIT semantics (C-05; P2-06) | Live `delta_fresh` comes from CVD tape; Deribit chain fetched unconditionally; stale vs future vs missing conflated | `main_async.py:L342-L352`; `analytics/delta_vs_deribit_engine.py:L118-L142`; `storage/phase2/pit.py` | Keep P2-06 join semantics; define label-time staleness independently of live freshness flags | PIT tests (10) pass; stale+future quarantined; exact boundaries pass | None (local) |
| A-5 | Decision ledger + one traceable PAPER candidate (C-12; D10/D11; entry gate #5) | Journal lacks gate stage/block code/event-risk/weight mask/data ages/order intent; 0 candidates | `execution/paper_journal.py`; `main_async.py` decision loop; X-28 | Add fields and a controlled replay that produces one candidate without lowering gates; link intent → lifecycle | One candidate traceable end-to-end; journal explains each gate; no threshold changes | A-1/A-2 for realistic inputs; deterministic fixture allowed for the ledger test |
| A-6 | Event calendar coverage (C-09; D9; entry gate #4) | Only funding-window logic exists; expiry/event calendar partial | `execution/event_risk.py:L20-L36`, `L116-L180`; reference calendar | Build explicit calendar for coverage window; record event state | Calendar covers every day in window; event windows join 100%; no inferred events | External calendar source |
| A-7 | Runtime version mapping (C-12; entry gate #7) | No code/config hash in journal; logs predate commits | `paper_journal.py`; run manifest | Stamp commit hash, config hash and package versions in every future run | Every new journal row carries version fields; historical rows labeled unknown | None |

### B. Verified defects appropriately corrected within Phase 2

| Item | Status | Evidence |
|---|---|---|
| P2-06 PIT stale+future leakage (F1) | **FIXED + verified** | Before: 1 failed/9 passed, `STALE` with 9,000 ms age and 0 leakage; after: 10 passed; Phase 2 file 33 passed; full suite 6 failed/57 passed |
| P2-08 `quality.py:51` `CRITICAL_FLAGS` mismatch | **OPEN** — next bounded task | CodeRabbit major M1; negative bid/ask size and OI never critical/quarantined |
| `assert_no_leakage()` fail-open on missing `join_status` | **OPEN** — API hardening, unreachable from public path | Residual reviewer note; not fixed in P2-06 |

### C. Verified defects for later roadmap phases (do not fix inside Phase 2 analytics)

- C-01 Delta execution price (Phase 3 feed correction; Phase 2 acquisition may work around it).
- C-02 scorer directional asymmetry (bull 94.1 vs bear 38.9).
- C-03 neutral-inclusive confirmation denominator (9.09 vs 100).
- C-04 absolute-value direction / missing `_change_direction`; OI level treated as direction.
- C-05 freshness conflation and unconditional chain fetch.
- C-06 options PAPER bypasses execution intelligence.
- C-07 28 points deweighted; C-08 GEX validity/flip dependency; C-09 event risk funding-only; C-10 funding/OI scorer not updating; C-11 kill flapping/restarts; C-12 journal instrumentation (Phase 2 gap A-5 overlaps); C-13 threshold splits; C-14 metrics/trades never written.
- Later P2 backlog: C-15 baseline tests, C-16 dead paths, C-17 spot/perp identity, C-18 GEX provenance, C-19 observability, C-20 timezone/retention, C-21 optional stores, C-22 no P4 ledger.

### D. External blockers

- VPS/production logs unavailable; local PAPER logs do not prove VPS behavior.
- Historical L2 and complete liquidation feeds unavailable.
- Delta REST history lacks trade IDs/sequence (per earlier connection audit).
- OKX DNS blocked; Tardis account unavailable; reference calendar partial; sandbox clock issues.

---

## 9. Tools actually used and evidence limitations

| Tool | Status | Use / limit |
|---|---|---|
| Graft | **ACTUALLY USED** | `graft ask`, `graft callers`, `graft check`; graph in sync; `run_full_gate` ambiguous-name caller was verified with ripgrep. Saved ~28,349 tokens this turn (9,044 + 19,305) |
| codebase-memory MCP | **ACTUALLY USED** | V33-analytics/V33-execution index status checked; best-effort coverage, indexed 2026-10-03; not proof of completeness |
| Python AST/import analysis | **ACTUALLY USED** | Import graph for 10 live-path modules; confirmed intra-repo edges |
| ripgrep / Grep | **ACTUALLY USED** | Every decisive source claim anchored |
| pytest | **ACTUALLY USED** | Six baseline failures reproduced; PIT and Phase 2 suites rerun |
| Git | **ACTUALLY USED** | Tag, HEAD, tracked diff, untracked inventory |
| DuckDB | **ATTEMPTED / UNUSABLE for the corrupt journal** | `read_csv_auto` failed on the corrupt row; tolerant Python `csv` used instead |
| Polars | **NOT NEEDED** | Bounded CSV scans sufficed |
| pydeps | **NOT NEEDED** | AST import graph gave the needed module edges |
| Prometheus/Grafana | **NOT PRESENT** | No code or directories; only roadmap/knowledge-base mentions |
| JupyterLab | **NOT USED / NOT PRESENT** | No notebooks; Python probes used |
| Context7 | **NOT NEEDED** | No unresolved library-semantics question |
| Hyperresearch | **NOT NEEDED** | No unresolved public-source question requiring official-doc confirmation |
| Architecture Visualization | **NOT NEEDED** | Static lineage exists; missing edge is runtime journal data, not a diagram |
| CodeRabbit | **NOT RERUN** | Saved 5 findings (1 major, 4 minor) reused; no upload authorized |
| Caveman / local reviewer | **USED** | Bounded review of this report/matrix after drafting |
| Agency/Karpathy skills | Guidance only, not evidence | — |

**Limitations:** runtime artifacts predate source; no VPS logs; no fills/orders; one corrupt journal row; no options runtime candidate; static code inspection cannot prove live WS continuity, Deribit chain quality, paper fill realism or market impact; observed maxima are sample properties, not mathematical limits; absence in a collector is not an exchange-wide API claim.

---

## 10. Single smallest next task

**Task P2-08 — make negative size/OI flags critical in `storage/phase2/quality.py`.**

- **Requirement:** P2-08 (missing/invalid data must cause a quality failure, not be silently accepted); CodeRabbit major M1.
- **Root cause:** `quality.py:216` generates `NEGATIVE_BID_SIZE`, `NEGATIVE_ASK_SIZE`, `NEGATIVE_OPEN_INTEREST`, but `CRITICAL_FLAGS` at `quality.py:42-59` contains only `NEGATIVE_SIZE` and `NEGATIVE_OI`; `_is_critical()` returns false and rows are not quarantined.
- **First step:** add a deterministic failing test with three rows: negative bid size, negative ask size, negative open interest. Assert each is critical/INVALID/quarantined.
- **Minimal fix:** align the generated flag names with `CRITICAL_FLAGS` (or align `CRITICAL_FLAGS` to the generated names); no other flags, thresholds or ingestion behavior changed.
- **Acceptance criteria:**
  1. New test fails before the fix and passes after.
  2. All three negative-value rows are quarantined with the correct flag.
  3. Existing Phase 2 tests pass (33), including the 10 PIT tests.
  4. Full suite remains 6 failed / 57 passed with the same six Phase 1 baseline failures; no new failures.
  5. Ruff/mypy clean on the changed Phase 2 files under the project’s documented invocation.
  6. No trading logic, scoring, thresholds, risk limits or exchange routing touched.
- **Dependency:** none; local-only. This does not unblock Phase 2 analytics — A-1…A-7 still govern that — but it is the smallest verified Phase 2 correction that can be completed now.

**Stop after this verification. Do not begin A-1…A-7 or P2-08 automatically.**

---

## 11. Checkpoint impact

This report corrects the Phase 1 status language and the documented count errors. The following files must reflect it:

- `docs/NEXT_SESSION.md` — Phase 1 = evidence-verified with 15/6/0/0 requirements and 44/7/0/0 channels; Phase 2 entry gate not met; P2-08 next.
- `docs/PROGRESS.md` — add verification date and corrected counts.
- `docs/CHANGES_AND_UPDATES.md` — record the corrected claims (85,631; 9/1/4/6; 18 vs 20; 0.4–33.535%; R-07/R-15; version limitation).
- `data/reports/run_manifest.json` — keep `phase_2_partial`; add the evidence-verification pointer and the unresolved entry-gate status.
