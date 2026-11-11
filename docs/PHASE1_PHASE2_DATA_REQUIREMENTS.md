# Phase 1 — Phase 2 Required-Data Inventory

**Status:** FINALIZED for Phase 1 handoff
**Date:** 2026-10-20
**Purpose:** Define the minimum data needed to answer the questions Phase 1 could not
answer, without changing strategy, thresholds, risk limits, or execution behavior.

This document is a **data requirement**, not a strategy proposal. It is derived from
the findings in:
- `docs/PHASE1_ARCHITECTURE_MAP.md` (A-01 … A-15)
- `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md`
- `docs/PHASE1_NO_TRADE_AND_GATE_MAP.md`
- `docs/PHASE1_BASELINE_FAILURE_ROOT_CAUSE.md` (Clusters A–D)
- `docs/PHASE1_DECISION_LOG_EVIDENCE.md`

---

## 1. Why each data class is required

| # | Gap found in Phase 1 | Data required to close it |
|---|---|---|
| D1 | Delta official WS has no ticker channel; mark/last/index/funding/OI are zero (A-01…A-04; 2/626,201 rows had mark/last) | Delta execution-price truth: mark, last, index, and exchange timestamps from a documented channel/REST poll |
| D2 | Delta spot and perp use the same symbols; the spot branch is unreachable (A-05) | Independent spot tape per venue, or an explicit decision that spot CVD is out of scope |
| D3 | Cross-engine direction uses absolute levels; no change API (A-06, Cluster C) | Time series of price/OI/funding levels with aligned timestamps so deltas can be computed |
| D4 | Confirmation denominator includes neutral metrics (A-07, Cluster B) | Per-metric direction and validity flags, not just aggregate confirmation/conflict |
| D5 | GEX primary is Deribit, but `flip_valid` depends on Delta chain; Delta/Deribit flips disagree 14–21% | Full synchronized options-chain snapshots from both venues (strikes, IV, Greeks, OI, bid/ask, expiry) |
| D6 | Greeks may be local Black-Scholes fallback; call gamma sign is forced (A-11, A-12) | Venue-provided Greeks where available, plus raw IV/OI so local computation can be reproduced and compared |
| D7 | CVD is 70% Delta / 30% Deribit and tape freshness is conflated with execution freshness (A-09) | Trade tape with venue timestamps, aggressor side, trade IDs/sequence; separate BBO/ticker freshness |
| D8 | Four weighted components (28 points: options flow, structure, order flow, footprint) plus the liquidation source status were `DEWEIGHTED_0` on every row | Live microstructure inputs: order flow, footprint, liquidation, market structure, options flow |
| D9 | Event risk only supports the Deribit funding window (A-15) | Trusted event calendar for major expiry, FOMC, CPI (and configured events), with timezone and revision history |
| D10 | Signal journal has no gate-stage ID, event-risk state, weight mask, or order lifecycle | Decision-ledger schema extension and correlation IDs |
| D11 | No candidate ever reached execution; direction-specific BUY_CALL/BUY_PUT is unproven at runtime | At least one controlled PAPER candidate capture through selector → planner → paper fill, with all reject paths logged |
| D12 | No forward labels tied to decision timestamps | Forward-return/barrier labels at fixed horizons aligned to signal time |

---

## 2. Required datasets

### 2.1 Delta execution truth (highest priority)

| Field group | Required fields | Cadence | Acceptance |
|---|---|---|---|
| Ticker/execution price | `mark_price`, `last_price`, `index_price`, `spot_price`, exchange timestamp, receive timestamp | ≤ 1 s, or event-driven | ≥ 99.9% non-zero over a 24 h sample; gaps explicitly flagged |
| BBO / L1 | bid, ask, bid_size, ask_size, exchange ts, receive ts | event-driven | ≥ 99.9% of seconds with a two-sided quote |
| L2 depth | top-N levels with sizes, sequence/checksum | event-driven | sequence gaps detectable; no silent drops |
| Trades | price, size, aggressor side, trade ID, sequence, exchange ts | event-driven | ID/sequence present; no duplicate/missing windows |
| Funding | funding rate, next funding time, mark/index basis | REST poll ≤ 60 s | venue timestamp + poll timestamp; non-zero when applicable |
| Open interest | OI (contracts and USD), venue timestamp | REST poll ≤ 60 s | same |
| Liquidations | side, price, size, timestamp | event-driven or poll | venue + receive timestamps |
| Options chain | expiry, strike, right, bid/ask, IV, delta/gamma/vega/theta, OI, volume | snapshot ≤ 60 s | full strike coverage; per-row validity flags |

**Rationale:** A-01…A-04 and the reference-price evidence show the current official WS
cannot supply the execution price used by the futures path. A documented
ticker/execution-price source is mandatory before any execution work.

### 2.2 Deribit intelligence

| Field group | Required fields | Cadence | Acceptance |
|---|---|---|---|
| Options chain | expiry, strike, right, bid/ask, mark, IV, Greeks, OI, volume, underlying | snapshot ≤ 60 s | per-expiry coverage; chain age recorded |
| Ticker | index/spot, mark, last, funding, OI, timestamp | ≤ 1 s | freshness metadata |
| Order book | top-N levels, sequence | event-driven | gap detection |
| Trades | price, size, direction, trade ID, timestamp | event-driven | ID present |
| Liquidations | side, price, size, timestamp | event-driven | venue + receive timestamps |
| Funding history | rate, timestamp, interval | poll ≤ 60 s | complete window |

**Rationale:** Deribit is the primary GEX/vanna/charm reference. Flip agreement and
the 0.4% tolerance require synchronized, complete chains on both venues.

### 2.3 Derived / synchronized features

One row per venue per fixed interval (recommended 1 s), plus event-driven rows where
appropriate:

| Feature family | Required inputs | Notes |
|---|---|---|
| Dealer GEX | Deribit chain + Delta chain | net/call/put GEX, gamma flip, distance, regime, validity, method |
| Vanna / Charm | chain Greeks/IV | venue-provided vs local fallback flagged separately |
| CVD | trade tape | per-venue and composite; delta and cumulative; freshness |
| OFI / OBI / microprice | L1/L2 + trades | event-driven or 1 s |
| Basis | perp mark/index vs spot/index | both venues |
| Funding / OI | funding and OI snapshots | levels **and** changes |
| Liquidations | liquidation events | notional, side, rolling windows |
| Market structure | swing highs/lows or a documented structure definition | must be reproducible from raw data |
| Options flow | options trades with aggressor/IV context | currently absent |

Every derived row must carry: venue, exchange timestamp, receive timestamp, feature
timestamp, input window, validity/status, and code/config version.

### 2.4 Forward labels

For each signal timestamp (and a sampled grid for calibration):

- Forward mid return at 1 m, 5 m, 15 m, 1 h, 4 h.
- MFE/MAE over the same horizons.
- Barrier outcomes (stop/target) using the **current** production stop/target
  definitions — recorded, not re-defined in Phase 2.
- Realized volatility / regime label.
- Venue used for the label price and its quality flag.
- Label availability timestamp (no look-ahead in training).

### 2.5 Event calendar

- Major expiry (quarterly/monthly), FOMC, CPI, and any configured event.
- Event time in UTC, timezone source, revision/update timestamp.
- Coverage status `CLEAR / BLOCK / UNKNOWN` and the reason.
- Must be a trusted feed or a versioned local calendar; no scraping into production
  without a documented source.

### 2.6 Decision and order lifecycle ledger

Extend the existing journals (additive fields; no strategy change):

| Field | Purpose |
|---|---|
| `signal_id` (UUID) | Correlate signal → candidate → order → fill → close |
| `gate_stage` + `block_code` (enum) | Structured first-failing gate; free-text reason remains |
| `event_risk_state` + `event_id` | Prove event-risk behavior |
| `data_ages_ms` (ticker/BBO/L2/funding/OI/chain) | Separate feed freshness dimensions |
| `weight_mask` + `active_family_count` | Prove deweighting/family penalties |
| `threshold_snapshot` + `config_hash` + `code_version` | Reproduce the decision |
| `raw_intent` (side, qty, type, TIF, limit) | Audit pre-sizing intent |
| `order_id` / `client_order_id` / exchange ack | Order lifecycle |
| `fill_price`, `fees`, `slippage`, `exit_price_source` | Execution truth |
| `row_seq` + checksum (or SQLite storage) | Journal integrity |

This closes the one corrupt CSV row and the missing decision-stage evidence documented
in `docs/PHASE1_DECISION_LOG_EVIDENCE.md` §3.1/§3.2.

---

## 3. Coverage and quality acceptance criteria

### 3.1 Coverage

- Minimum **14 consecutive days** per venue, including at least:
  - 5 weekdays and 2 weekends,
  - one low-volatility and one high-volatility session,
  - one funding settlement,
  - one major expiry (if the window includes it).
- Both BTC and ETH.
- No synthetic backfill presented as observed data; gaps must be explicit.

### 3.2 Completeness

| Dataset | Target |
|---|---|
| Delta ticker/mark/last/index | ≥ 99.9% non-zero over 24 h |
| Delta BBO | ≥ 99.9% of seconds with two-sided quote |
| Delta trades with ID/sequence | ≥ 99.9% of messages |
| Deribit chain snapshot | ≥ 99% of expected snapshots per day |
| Funding/OI polls | ≥ 99% of scheduled polls |
| Feature rows | ≥ 99% of expected 1 s rows, with gap flags |
| Labels | ≥ 99% of eligible signals with a label and availability timestamp |

### 3.3 Timestamp and alignment

- Store UTC milliseconds for both exchange and receive time.
- Record clock offset/skew between host and venues.
- Never align by arrival order alone; document the join rule (e.g. last-known value
  with maximum age).
- All joins must be reproducible with a documented tolerance.

### 3.4 Storage

- Project artifacts: `datasets/` (existing location).
- Acquired datasets and caches: `D:\Crypto_Algo_Resources\data` / `cache`.
- No new dependencies or datasets on `C:`.
- Prefer SQLite/Parquet for large stores; CSV only for human-readable evidence.
- Retention: raw data ≥ 90 days; derived features/labels ≥ 1 year (subject to disk).

### 3.5 Validation

Each dataset must ship with:

- schema/version,
- row counts and time range,
- null/zero/distribution summary,
- duplicate/gap report,
- sample rows,
- a checksum/manifest,
- a read-only validation script under `tools/` or `D:\Crypto_Algo_Resources\tools`.

---

## 4. Phase 2 entry gate

Phase 2 analytics may start only when:

1. Delta execution-price truth is available and validated (D1).
2. Synchronized Deribit + Delta chain snapshots exist for the coverage window (D5).
3. Trade tapes carry IDs/sequence and aggressor side (D7).
4. Event calendar coverage is explicit for the window (D9).
5. Decision-ledger fields are specified and at least one PAPER candidate can be
   traced end-to-end in a controlled run (D10/D11).
6. Forward labels are generated without look-ahead (D12).
7. All datasets pass §3.2–§3.5 and have manifests.

If any item is unavailable, document it and continue with unblocked analysis; do not
fabricate fields, backfill silently, or lower production gates to create candidates.

---

## 5. Explicit non-requirements (do not do in Phase 2)

- Do not change scoring weights or thresholds to force trades.
- Do not enable live options or live orders.
- Do not treat local Black-Scholes Greeks as exchange-provided data.
- Do not use the Delta options chain as a substitute for Deribit primary GEX without
  an explicit, documented decision.
- Do not remove the options fail-closed guard.
- Do not acquire paid/hosted data or create accounts without explicit authorization.

---

## 6. Requirement-to-finding traceability

| Finding | Requirement |
|---|---|
| A-01, A-02, A-03, A-04 | §2.1 ticker/execution price; §2.6 lifecycle |
| A-05 | §2.1 independent spot tape or explicit scope decision |
| A-06, Cluster C | §2.3 levels **and** changes; §2.4 labels |
| A-07, Cluster B | §2.3 per-metric direction/validity flags |
| A-08, A-09, Cluster D | §2.6 data-age fields; §2.1 separate ticker vs tape |
| A-10 | §2.1 funding/OI snapshots with timestamps |
| A-11, A-12, A-13 | §2.2/§2.1 chain snapshots; venue Greeks vs local fallback flags |
| A-14 | §5 fail-closed retained |
| A-15 | §2.5 event calendar |
| D8 deweighting | §2.3 missing microstructure families |
| D10/D11 | §2.6 decision ledger |
| D12 | §2.4 labels |
