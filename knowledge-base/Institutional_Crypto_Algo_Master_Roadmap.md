# Institutional Crypto Algo — Final Master Roadmap

## Audit status

**Status: ROADMAP READY — AUDIT NOT YET EXECUTED**

The supplied documents establish the correct direction:

- Preserve the existing deterministic algorithm initially.
- Freeze current behavior before changing anything.
- Treat every `NO_TRADE` as an explainable terminal outcome.
- Use **Deribit as reference/filter data** and **Delta as execution/trigger data**.
- Use Tardis or exchange-native data for historical reconstruction.
- Use Binance, OKX and Bybit only as explicitly labelled **backtest/audit proxies**, never as live-signal substitutes.
- Keep ML, deep learning, RL, GNN, LLMs and online learning behind strict promotion gates.
- Do not deploy a correction to the VPS merely because the code runs.

The supplied mathematical appendix adds mandatory controls for:

- timestamp and sequence correctness,
- unit and contract-multiplier correctness,
- CVD, OFI, OI, funding, liquidation and basis semantics,
- Greeks, IV, GEX, Vanna, Charm and Max Pain,
- implementation shortfall and execution cost,
- calibration, purged validation, embargo,
- PBO, Deflated Sharpe Ratio,
- tail risk, VaR, Expected Shortfall and Kelly constraints.

---

# Non-negotiable system architecture

```text
Exchange / Tardis raw data
        ↓
Immutable raw archive
        ↓
Canonical normalized Parquet
        ↓
Data contract and quality gates
        ↓
Point-in-time market-data joins
        ↓
Existing feature engine
        ↓
Existing InstitutionalScorer
        ↓
Deribit reference/filter state
        +
Delta execution-trigger state
        ↓
Risk gates
        ↓
Freshness / kill-switch gates
        ↓
Execution gates
        ↓
Decision ledger
        ↓
Deterministic custom replay
        ↓
Execution simulator
        ↓
PAPER-vs-replay parity
        ↓
Walk-forward and labels
        ↓
ML shadow validation
        ↓
Controlled PAPER deployment
```

## Confirmation rule to verify

```text
Deribit reference/filter condition = valid
AND
Delta execution-trigger condition = valid
AND
data is fresh
AND
features are valid
AND
risk gates pass
AND
execution gates pass
AND
kill switch is inactive
        ↓
Only then may a trade candidate exist
```

A positive Deribit signal alone must not place an order. A positive Delta signal alone must not bypass the Deribit reference condition.

---

# Data-source policy

## Real production and audit data

| Venue/source | Role |
|---|---|
| **Delta** | Primary execution venue: trades, L2, book ticker, OI, mark price, funding if available, liquidations if available |
| **Deribit** | Reference/filter venue: options chain, IV, OI, quotes, trades, Greeks/exposure inputs, funding or derivatives reference where applicable |
| **Tardis** | Historical tick, order-book and derivatives archive/replay source where coverage is available |
| **Exchange-native archives** | Required when Tardis does not contain an exact channel or contract |

## Proxy-only data

Proxy data may be used for:

- exploratory research,
- audit tooling,
- model pre-training,
- stress analysis,
- charting,
- historical coverage experiments.

Proxy data may **not** be used to generate live Delta execution signals.

Example:

```text
Binance BTCUSDT liquidation
→ proxy_for = Delta BTC perpetual liquidation
→ proxy_scope = backtest/audit only
→ live_signal_allowed = false
```

Every proxy record must contain:

```text
source_venue
source_instrument
target_venue
target_instrument
mapping_reason
mapping_quality
time_alignment_method
unit_conversion_method
proxy_only = true
live_signal_allowed = false
```

Do not treat Binance BTCUSDT as identical to a Delta contract. Contract specifications, liquidation semantics, mark prices, funding schedules, multipliers and liquidity differ.

## Important cost correction

“Tardis free data” must not be assumed. Availability, historical depth, channel coverage and API limits must be verified from the current account and official documentation. The roadmap must support:

```text
Tardis available
→ use Tardis

Tardis unavailable or incomplete
→ use exchange-native historical data

Neither sufficient
→ mark channel unavailable or proxy-only
→ do not silently substitute it
```

---

# PHASE 0: File Ingestion, Deduplication and Research Baseline

## Goal

Ingest the supplied roadmap, addendum, mathematical appendix and knowledge base into a controlled project reference without duplicating requirements or treating unverified sources as facts.

## Tools

- **Git** — version the roadmap and audit work.
- **SHA-256** — identify exact document versions.
- **Python `zipfile` / `python-docx` / Docling** — extract DOCX content reproducibly.
- **SQLite or DuckDB** — optional structured document registry.
- **YAML/JSON manifests** — store document hashes, dates and provenance.
- **Ruff / mypy / pytest** — validate any ingestion scripts.

## AI Thinking Addition

Create a requirement classifier:

```text
requirement_type:
  - mandatory
  - recommended
  - deferred
  - source-verification-required
  - proxy-only
  - forbidden-for-live
```

Use duplicate detection based on normalized text and semantic IDs such as:

```text
DATA_TIMESTAMP_POINT_IN_TIME
REPLAY_DETERMINISM
PAPER_REPLAY_PARITY
TRIPLE_BARRIER_LABELS
ML_SHADOW_ONLY
```

The AI must not silently convert an idea into a requirement.

## Input → Output

```text
Four supplied files
→ document manifest
→ deduplicated requirement registry
→ source-verification registry
→ final roadmap requirements
```

## Validation checklist

- [ ] SHA-256 recorded for every input.
- [ ] Original documents preserved unchanged.
- [ ] Duplicate requirements consolidated.
- [ ] “Source verification required” references remain marked.
- [ ] No secret, API key or private credential copied.
- [ ] Addendum tools already present in the base roadmap are not duplicated.
- [ ] Deferred research remains deferred.

## Proxy Tag

**Hybrid** — documents are authoritative for project intent; external source claims require verification.

---

# PHASE 1: Complete Channel Audit and Existing-Algo Diagnosis

## Goal

Understand why the VPS algorithm remained in `NO_TRADE`, rejected orders or failed to produce trades.

Do not change strategy logic in this phase.

## Tools

- **Python AST / import analysis** — identify data consumers and feature dependencies.
- **Grep/ripgrep** — locate all signal, scorer, risk, freshness, kill-switch and execution modules.
- **pydeps or module graph tooling** — map dependencies.
- **pytest** — run existing tests unchanged.
- **Git** — freeze the current commit and create an audit tag.
- **DuckDB/Polars** — inspect existing logs and decision CSVs.
- **Prometheus/Grafana logs**, if already present — inspect live/PAPER health.
- **JupyterLab** — initial decision and rejection analysis.

## Mandatory channel inventory

The inventory must include more than candles or trades:

### Delta execution channels

- trades,
- trade IDs,
- aggressor side,
- quotes,
- book ticker,
- L2 snapshots,
- L2 incremental updates,
- sequence numbers,
- order acknowledgements,
- fills,
- rejects,
- cancels,
- mark price,
- index price,
- OI,
- funding,
- liquidations,
- latency and receive timestamps.

### Deribit reference channels

- options instruments,
- option chain,
- bid/ask quotes,
- trades,
- IV,
- OI,
- expiry,
- strike,
- contract multiplier,
- settlement currency,
- underlying/forward reference,
- Greeks,
- volatility-surface inputs,
- funding or derivatives reference where consumed.

### Derived channels

- CVD,
- OFI,
- order-book imbalance,
- microprice,
- spread,
- depth,
- realized volatility,
- basis,
- funding cash flow,
- OI change,
- liquidation imbalance,
- GEX,
- Vanna,
- Charm,
- Gamma Flip,
- Max Pain,
- regime state,
- liquidity state,
- freshness state.

## AI Thinking Addition

Build a **data-lineage and decision-explanation graph**:

```text
raw event
→ normalized field
→ feature
→ score component
→ gate
→ terminal reason
→ final decision
```

The AI may summarize and rank failure reasons, but it must not infer missing data or invent an explanation.

## Input → Output

```text
Existing repository + PAPER logs + VPS logs
→ module/data dependency graph
→ complete channel inventory
→ exact NO_TRADE vocabulary
→ baseline decision report
→ root-cause hypotheses
```

## Validation checklist

- [ ] Existing Git commit recorded.
- [ ] Existing test suite run before modifications.
- [ ] Python and package versions recorded.
- [ ] Current `NO_TRADE` reasons enumerated.
- [ ] All gates identified.
- [ ] Every external input mapped to the consuming module.
- [ ] Deribit and Delta conditions are separately logged.
- [ ] Current PAPER order lifecycle is understood.
- [ ] No threshold is loosened merely because the system has no trades.
- [ ] Evidence distinguishes:
  - data missing,
  - data stale,
  - feature invalid,
  - score failure,
  - risk block,
  - execution block,
  - kill switch,
  - infrastructure failure.

## Proxy Tag

**Real** for current system and PAPER logs.

---

# PHASE 2: Full Data Lake, Historical Acquisition and Market-Data Joins

## Goal

Collect all required data, preserve raw data immutably, normalize it into a canonical schema, and perform point-in-time joins without look-ahead.

## Tools

- **Tardis** — historical tick, L2 and derivatives data where available.
- **Delta native API/WebSocket/archive** — execution-venue data.
- **Deribit native API/archive** — options and reference data.
- **Binance, OKX, Bybit** — proxy-only channels.
- **Python `asyncio` + `websockets`** — live capture and reconnect handling.
- **Polars** — lazy transformations and memory-efficient processing.
- **PyArrow + Parquet + Zstandard** — compact canonical storage.
- **DuckDB** — joins, coverage queries and audit SQL.
- **DVC** — dataset versioning and reproducibility.
- **Pandera** — dataframe contracts.
- **BLAKE3 or SHA-256** — file checksums.
- **NTP/chrony/system clock diagnostics** — local clock quality.

## Required storage layers

```text
data/
├── raw_immutable/
├── normalized/
├── reference/
├── features/
├── labels/
├── reports/
├── manifests/
├── proxy/
├── paper/
└── backups/
```

Raw data must never be overwritten.

## Canonical event fields

```text
source_venue
source_dataset
symbol
instrument_id
instrument_type
event_type
event_timestamp_utc
receive_timestamp_utc
local_timestamp_utc
sequence_id
trade_id
side
price
size
contract_multiplier
bid_price
ask_price
bid_size
ask_size
mark_price
index_price
open_interest
funding_rate
expiry
strike
implied_volatility
is_snapshot
source_file
source_row_id
proxy_only
data_quality_flags
```

## Mandatory joins

- Delta trades ↔ Delta quotes/L2.
- Delta execution events ↔ Delta market state.
- Deribit option quotes ↔ Deribit underlying/forward.
- Option quotes ↔ OI ↔ expiry ↔ strike ↔ multiplier.
- Deribit reference timestamp ↔ Delta execution timestamp.
- Event time ↔ receive time ↔ decision time.
- Funding rate ↔ actual funding settlement time.
- OI observation time ↔ publication/update time.
- Liquidation event time ↔ receipt time.

Joins must use the latest record available **at or before the decision timestamp**, subject to a declared maximum age.

## AI Thinking Addition

Add an automated **data-completeness and anomaly triage layer**:

- channel coverage heatmap,
- timestamp-lag distribution,
- missingness clusters,
- sequence-gap detection,
- sudden unit changes,
- impossible price/size changes,
- stale-feed detection,
- venue schema drift detection.

Anomaly detection may flag and quarantine data. It may not repair data silently.

## Input → Output

```text
Raw venue/Tardis/proxy files
→ checksummed immutable archive
→ normalized Parquet
→ coverage manifest
→ point-in-time joined datasets
→ data-gap and quality report
```

## Validation checklist

- [ ] Every required channel has a coverage status.
- [ ] Every row has source and timestamp provenance.
- [ ] UTC conversion is explicit.
- [ ] Event, receive and decision time are separate.
- [ ] No future record enters an earlier decision.
- [ ] L2 replay starts only after a valid snapshot.
- [ ] L2 snapshot resets are handled.
- [ ] Duplicate trade/event IDs are detected.
- [ ] Sequence gaps are recorded.
- [ ] Crossed books are checked according to venue semantics.
- [ ] Contract multipliers are verified from official specifications.
- [ ] Funding sign and settlement convention are verified.
- [ ] Liquidation side semantics are verified.
- [ ] Proxy data is permanently marked `proxy_only=true`.
- [ ] Missing data causes an explicit quality failure, not an artificial zero.
- [ ] Compression and partitioning are benchmarked.
- [ ] Dataset manifest and checksums are versioned.

## Proxy Tag

**Hybrid** — real Delta/Deribit/Tardis where available; explicit proxy datasets otherwise.

---

# PHASE 3: Feature, Mathematical and Label Validation

## Goal

Prove that every feature is correctly defined, correctly timestamped, correctly scaled and point-in-time valid before it reaches the scorer.

## Tools

- **Polars** — deterministic feature construction.
- **DuckDB** — independent feature queries.
- **NumPy/SciPy** — numerical checks and statistical tests.
- **Statsmodels** — time-series diagnostics.
- **Hypothesis** — property-based edge-case tests.
- **Pandera** — feature contracts.
- **JupyterLab/Matplotlib/Plotly** — chart annotations.
- **Independent implementation** — second calculation path for sensitive features.
- **Triple-Barrier implementation** — point-in-time labels.
- **arch** — optional volatility-model benchmarking.

## Mandatory feature-contract fields

```text
feature_name
definition_version
source_venue
instrument_id
raw_fields
unit
sign_convention
normalization
event_timestamp
receive_timestamp
maximum_age
lookback
missing_value_policy
duplicate_policy
contract_multiplier_version
calculation_hash
validation_status
```

## Mandatory mathematical checks

### Order-book imbalance

Check:

```text
(q_bid - q_ask) / (q_bid + q_ask)
```

- Same quantity units.
- Zero denominator becomes invalid.
- Confirm snapshot/sequence state.
- Store raw sizes alongside normalized value.

### CVD

Check:

- aggressor-side meaning,
- buyer-maker versus buyer-taker semantics,
- trade deduplication,
- reset policy,
- base/contract/quote units,
- inverse-contract conversion,
- no future-revised trades.

### OFI

Check:

- event-level formula,
- ordered best-quote events,
- sequence continuity,
- independent rebuild from raw messages,
- declared aggregation window,
- no post-decision quote events.

### Realized volatility

Check:

- trade price versus mid price,
- sampling frequency,
- stale-price handling,
- missing intervals,
- annualization convention,
- microstructure-noise sensitivity.

### Basis and funding

Check:

- matched underlying,
- linear versus inverse contract,
- funding settlement timestamp,
- funding cash-flow sign,
- position notional,
- no inference from chart values alone.

### OI and liquidations

Check:

- OI units,
- multiplier,
- percentage change when previous OI is zero,
- expiry/roll changes,
- liquidation order-side semantics,
- event and receipt delay,
- duplicates and aggregation.

### Options and Greeks

Check:

- spot versus forward model,
- Black-Scholes versus Black-76 convention,
- decimal IV versus percentage IV,
- contract multiplier,
- settlement asset,
- expiry timestamp,
- finite-difference validation of Greeks,
- Vanna and Charm time convention,
- GEX sign assumptions,
- unsigned OI-weighted gamma versus assumed-sign exposure,
- zero-gamma root sensitivity,
- Max Pain as a descriptive heuristic only.

Use labels such as:

```text
UNSIGNED_OI_GAMMA
ASSUMED_SIGN_GEX
DEALER_GEX_UNOBSERVED
```

Do not label public-OI estimates as measured dealer positioning.

## Triple-Barrier labels

Define before looking at outcomes:

```text
decision_timestamp
entry_reference_price
upper_barrier
lower_barrier
time_barrier
first_barrier
barrier_timestamp
MAE
MFE
after_cost_return
label_version
```

Labels must:

- use only data after the decision time,
- preserve event-time ordering,
- account for spread, fees and slippage where applicable,
- record unresolved or censored labels,
- avoid crossing train/test boundaries unnoticed.

## Chart annotations

Required views:

- price and liquidity,
- Delta trades and order flow,
- CVD and OFI,
- OI and funding,
- Deribit options positioning,
- IV surface,
- GEX/Vanna/Charm assumptions,
- Deribit filter state,
- Delta trigger state,
- institutional score,
- all gate states,
- every `NO_TRADE` reason,
- simulated entries/exits,
- MAE/MFE,
- freshness and latency.

## AI Thinking Addition

Create a **feature auditor** that asks:

```text
What exactly does this feature mean?
What unit is it in?
What timestamp made it knowable?
What happens if it is missing?
What independent information does it add?
Can an adversarial timestamp or unit error make it appear predictive?
```

The auditor can reject or quarantine a feature but cannot replace invalid values with guesses.

## Input → Output

```text
Normalized market data
→ validated feature contracts
→ feature-quality report
→ Triple-Barrier labels
→ annotated audit charts
```

## Validation checklist

- [ ] No look-ahead.
- [ ] No future quote or book snapshot.
- [ ] No stale value silently substituted.
- [ ] Units and signs documented.
- [ ] Contract multipliers verified.
- [ ] Independent calculation agrees within declared tolerance.
- [ ] Feature missingness produces invalid state or `NO_TRADE`.
- [ ] Labels are point-in-time and versioned.
- [ ] MAE/MFE and after-cost outcomes are recorded.
- [ ] Feature distributions are reviewed by regime.
- [ ] Feature additions demonstrate incremental information before promotion.

## Proxy Tag

**Hybrid** — real features preferred; proxy-derived features remain labelled and excluded from live authority.

---

---

# PHASE 4: Custom Deterministic Replay and Complete Execution Simulator

## Goal

Run the existing algorithm over historical events exactly as the live/PAPER pipeline would have seen them.

This is the core audit phase.

## Tools

- **Custom Python replay engine** — system under test.
- **Polars/Parquet** — event source and feature snapshots.
- **DuckDB** — output analysis.
- **pytest** — unit and integration tests.
- **Hypothesis** — replay edge cases.
- **HftBacktest** — independent order-book, latency, queue and fill validation.
- **NautilusTrader** — selected system/execution cross-check.
- **Numba** — only after correctness is established and profiling proves need.

## Replay invariants

1. Same raw input produces the same feature vector.
2. Same raw input produces the same score.
3. Same raw input produces the same gate decisions.
4. Same raw input produces the same simulated execution result.
5. No future event is visible to an earlier decision.
6. Event ordering is deterministic.
7. State resets between sessions are explicit.
8. Every feature has source timestamp and age.
9. Every `NO_TRADE` has one primary terminal reason.
10. Deribit reference and Delta trigger states are separately recorded.
11. Confirmation logic is evaluated independently in code and replay.
12. Missing data cannot create a false confirmation.

## Complete decision ledger

```text
decision_id
timestamp_utc
symbol
deribit_reference_state
delta_trigger_state
confirmation_state
last_price
best_bid
best_ask
spread_bps
cvd
cvd_age_ms
ofi
ofi_age_ms
oi
oi_age_ms
funding
funding_age_ms
liquidity_state
regime_state
option_state_id
gex
vanna
charm
gamma_flip
institutional_score
location_state
freshness_gate
feature_validity_gate
risk_gate
execution_gate
kill_switch_state
final_decision
primary_reason
secondary_reasons
sim_entry
sim_exit
sim_fee
sim_slippage
sim_latency
sim_fill_status
```

## Execution simulator requirements

Model and document:

- market and limit orders,
- spread,
- fees,
- slippage,
- latency,
- partial fills,
- queue position,
- cancellations,
- rejects,
- stale data,
- inventory,
- mark-to-market,
- funding,
- liquidation,
- impact,
- opportunity cost of unfilled quantity.

Implementation shortfall must preserve:

```text
decision time
send time
acknowledgement time
fill time
cancel-request time
cancel-confirmation time
benchmark price
fees
slippage
unfilled quantity
```

## AI Thinking Addition

Use an AI-assisted **root-cause ranking layer** over the decision ledger:

```text
rank terminal reasons
→ cluster similar failures
→ link each cluster to code/data lineage
→ propose evidence to inspect
```

It must not automatically loosen risk thresholds or alter execution rules.

## Input → Output

```text
Canonical events + existing algorithm
→ deterministic replay
→ decision ledger
→ gate summaries
→ execution summary
→ NO_TRADE root-cause report
→ replay audit HTML
```

## Validation checklist

- [ ] Replay is deterministic across two runs.
- [ ] State initialization is tested.
- [ ] Snapshot bootstrap/reset is tested.
- [ ] Duplicate events are handled.
- [ ] Event ordering is stable.
- [ ] Confirmation rule is tested with positive, negative and missing combinations.
- [ ] Risk gates remain authoritative.
- [ ] Execution gates remain authoritative.
- [ ] Every rejection is explainable.
- [ ] HftBacktest assumptions are documented.
- [ ] NautilusTrader cross-check is limited to selected slices.
- [ ] No validation engine silently replaces production semantics.

## Proxy Tag

**Hybrid** — real venue data for final audit; proxy replay is allowed only for explicitly marked research runs.

---

# PHASE 5: Live PAPER vs Replay Parity

## Goal

Determine why PAPER behavior differs from historical replay or why the VPS produced no trades.

## Tools

- **Feature hashes** — compare live and replay feature state.
- **Decision hashes** — compare decisions.
- **DuckDB** — parity joins and difference reports.
- **Prometheus/Grafana** — live freshness, event rate and latency.
- **Structured JSON/Parquet logs** — exact event lifecycle.
- **pytest** — parity regression tests.
- **NTP/chrony diagnostics** — clock drift.
- **WebSocket reconnect instrumentation** — event loss and sequence gaps.

## Parity levels

```text
Level 1: raw event parity
Level 2: market-state parity
Level 3: feature parity
Level 4: score parity
Level 5: gate parity
Level 6: decision parity
Level 7: simulated execution parity
```

## Required difference classes

```text
DIFF_TIMESTAMP_ALIGNMENT
DIFF_EVENT_ORDER
DIFF_DUPLICATE_HANDLING
DIFF_FEATURE_STATE
DIFF_FEATURE_AGE
DIFF_FRESHNESS
DIFF_DERIBIT_REFERENCE
DIFF_DELTA_TRIGGER
DIFF_CONFIRMATION_RULE
DIFF_SCORER
DIFF_RISK_GATE
DIFF_EXECUTION_GATE
DIFF_KILL_SWITCH
DIFF_STATE_INITIALIZATION
DIFF_CONFIGURATION
DIFF_MODEL_VERSION
```

## AI Thinking Addition

Create a **parity investigator** that compares the first divergence, not merely the final decision.

```text
first raw divergence
→ first state divergence
→ first feature divergence
→ first gate divergence
→ final decision difference
```

This prevents blaming the scorer when the actual problem was a missing L2 snapshot or stale Deribit input.

## Input → Output

```text
PAPER ledger + captured market events + replay ledger
→ feature/score/gate parity report
→ first-divergence diagnosis
→ reproducible regression case
```

## Validation checklist

- [ ] Same input window used.
- [ ] Same configuration and model versions used.
- [ ] Same event ordering checked.
- [ ] Clock drift measured.
- [ ] Reconnect and state reset behavior checked.
- [ ] Deribit and Delta timestamps compared independently.
- [ ] First divergence identified.
- [ ] Every parity failure has a classification.
- [ ] No production behavior changed before evidence is captured.

## Proxy Tag

**Real** for final parity.

---

# PHASE 6: Walk-Forward Backtesting and 30/90-Day Accumulation Validation

## Goal

Measure out-of-sample behavior after the baseline algorithm and replay are proven.

The initial 24 selected days are a diagnostic sample, not sufficient statistical proof.

## Tools

- **Chronological walk-forward framework** — train/validation/test sequencing.
- **Purged cross-validation** — remove overlapping information and label windows.
- **Embargo** — prevent post-test leakage.
- **Polars/DuckDB** — scalable historical analysis.
- **SciPy/statsmodels** — confidence intervals and diagnostics.
- **DVC** — dataset versioning.
- **MLflow** — experiment metadata.
- **PBO and Deflated Sharpe calculations** — multiple-testing controls.
- **Bootstrap/block bootstrap** — dependence-aware uncertainty.

## Required validation windows

### Diagnostic sample

- One complete UTC day per selected month.
- Warm-up based on the longest actual rolling/stateful dependency.

### 30-day accumulation

- Continuous 30-day period.
- No arbitrary cherry-picking.
- Include ordinary, volatile, low-liquidity and event conditions.

### 90-day accumulation

- Continuous 90-day period.
- Used for stability, drift, gate behavior and execution-cost validation.

### Walk-forward

```text
train → validation → untouched test
then roll forward chronologically
```

Do not random-shuffle.

## Metrics

- decision count,
- valid signal rate,
- Deribit-filter pass rate,
- Delta-trigger pass rate,
- confirmation pass rate,
- trade count,
- fill rate,
- rejection rate,
- expectancy after costs,
- MAE/MFE,
- drawdown,
- volatility,
- tail loss,
- VaR,
- Expected Shortfall,
- Sharpe and Sortino with conventions documented,
- stale-data block rate,
- gate rejection distribution,
- performance by regime,
- execution latency,
- implementation shortfall,
- funding and liquidation costs,
- capacity and participation.

## AI Thinking Addition

Add regime and drift analysis:

- volatility regime,
- spread/depth regime,
- funding/OI regime,
- options regime,
- liquidation regime,
- data-quality regime,
- exchange-structure regime.

The AI may recommend research slices. It may not select only favorable periods for the final result.

## Input → Output

```text
Validated replay and labels
→ chronological walk-forward results
→ 30-day report
→ 90-day report
→ robustness and multiple-testing report
→ baseline promotion decision
```

## Validation checklist

- [ ] Purge overlap between feature and label windows.
- [ ] Apply documented embargo.
- [ ] Fit scalers and preprocessing on training only.
- [ ] Keep final test untouched.
- [ ] Record all trials and parameter searches.
- [ ] Apply PBO/DSR where sample and trial count justify it.
- [ ] Include realistic costs and fills.
- [ ] Report negative results.
- [ ] Do not promote on one metric alone.
- [ ] Do not promote based only on 24 selected audit days.
- [ ] Baseline remains acceptable if the proposed enhancement fails.

## Proxy Tag

**Hybrid** — real data preferred; proxy runs must be separately reported and cannot justify live promotion alone.

---

# PHASE 7: ML Baseline, ML Shadow Validation and Controlled Retraining

## Goal

Add ML only after deterministic replay, labels, walk-forward validation and execution assumptions are validated.

ML must initially estimate an outcome; it must not control orders.

## Tools

- **LightGBM** — first ML baseline.
- **MLflow** — model, dataset and run tracking.
- **Optuna** — bounded hyperparameter search after baseline.
- **Calibration tools** — reliability, Brier score and log loss.
- **DVC** — exact data lineage.
- **PyTorch + PyTorch Forecasting/TFT** — optional Phase 17A experiment after LightGBM.
- **Hugging Face Transformers + FinBERT** — optional Phase 17B only with valid timestamped news.
- **Gymnasium + Stable-Baselines3** — deferred Phase 17C execution research.
- **PyTorch Geometric** — deferred Phase 17D L2 graph research.

## ML target

Prefer a measurable target such as:

```text
P(upper barrier before lower barrier)
```

or:

```text
forward realized volatility
```

Do not use a volatility forecast as a directional buy/sell instruction without a separately defined decision policy.

## Mandatory shadow flow

```text
validated point-in-time features
→ LightGBM prediction
→ shadow ledger
→ future outcome arrives
→ calibration/error analysis
→ regime analysis
→ comparison with deterministic baseline
```

## Promotion hierarchy

```text
shadow
→ paper observation
→ controlled paper integration
→ separate review
→ only then consider execution authority
```

## TFT experiment

Only after LightGBM has an out-of-sample baseline:

- define target and horizon,
- define sequence length,
- prevent sequence boundary leakage,
- fit preprocessing on training only,
- compare against LightGBM and a simple baseline,
- record inference latency,
- retain baseline fallback.

## FinBERT experiment

Only if:

- news is a defined requirement,
- historical news is available,
- actual availability time is known,
- revisions and syndicated duplicates are handled,
- language coverage is suitable,
- market-only versus market-plus-sentiment ablation is possible.

## RL and GNN

Remain deferred unless prerequisites pass.

### RL

- bounded execution actions only,
- hard risk limits outside policy,
- realistic fills, latency, queue and inventory,
- offline and shadow first,
- no unrestricted live strategy authority.

### GNN

- adequate continuous L2 history,
- explicit graph schema,
- simple L2 baseline first,
- measure compute, memory and latency,
- keep deferred if complexity is not justified.

## AI Thinking Addition

AI architecture should be deliberately separated:

### Allowed AI roles

- anomaly detection,
- data-quality triage,
- regime classification,
- research summarization,
- experiment comparison,
- feature documentation,
- drift detection,
- failure clustering,
- audit-question generation.

### Not allowed initially

- unrestricted LLM order reasoning,
- direct live order authority,
- autonomous threshold changes,
- autonomous risk-limit changes,
- unreviewed online learning,
- self-modifying production code.

### Vector database

Optional for:

- storing audit reports,
- experiment evidence,
- source documents,
- failure cases,
- decision-ledger summaries.

It must not become the source of truth for numeric signals. Numeric truth remains in versioned Parquet/DuckDB/MLflow artifacts.

### Online learning

Defer until:

- drift is measured,
- rollback is tested,
- model versioning is complete,
- shadow evaluation is stable,
- retraining data is point-in-time correct,
- human approval exists for promotion.

## Input → Output

```text
Validated features + labels
→ LightGBM baseline
→ MLflow/DVC lineage
→ shadow predictions
→ calibration and regime report
→ retain baseline / continue research / controlled paper proposal
```

## Validation checklist

- [ ] No random split.
- [ ] No label leakage.
- [ ] Calibration assessed on temporal holdout.
- [ ] Brier/log loss reported.
- [ ] Baseline compared against simple target-specific benchmark.
- [ ] Inference timeout has safe fallback.
- [ ] Missing model output cannot weaken risk gates.
- [ ] Model version and dependency versions recorded.
- [ ] Retraining uses versioned data.
- [ ] No ML order authority before separate approval.
- [ ] Failed models remain documented, not deleted.

## Proxy Tag

**Hybrid** for training research; **Real** required for any production or live-paper evaluation.

---

# PHASE 8: VPS Re-deployment, Recording, Backup, Restore and State Management

## Goal

Deploy only a verified correction to the VPS, first in controlled PAPER mode, with complete recovery and evidence capture.

## Tools

- **Docker or pinned virtual environment** — reproducible runtime.
- **requirements lockfile / uv / pip-tools** — dependency pinning.
- **systemd or supervisor** — process lifecycle, if appropriate.
- **Prometheus + Grafana** — monitoring.
- **Loki/Promtail or structured JSON logs** — searchable logs.
- **Restic or BorgBackup** — encrypted deduplicated backups.
- **Object storage** — off-site backup destination.
- **DVC** — dataset/model lineage.
- **Git tags and release manifests** — deployment identity.
- **SQLite/Parquet** — restart state and decision ledger.
- **Checksums** — backup verification.

## Mandatory records

Back up:

- raw market data,
- normalized data,
- data manifests,
- coverage reports,
- rejected decisions,
- accepted decisions,
- Deribit filter states,
- Delta trigger states,
- confirmation outcomes,
- orders,
- acknowledgements,
- fills,
- cancels,
- rejects,
- model versions,
- feature versions,
- configuration,
- dependency lockfile,
- restart state,
- kill-switch state,
- clock diagnostics,
- monitoring snapshots.

## AI Thinking Addition

Add a **self-correction loop with human approval**:

```text
detect anomaly
→ classify
→ quarantine affected input
→ preserve evidence
→ recommend action
→ require approval
→ apply smallest correction
→ rerun regression/parity checks
```

No automatic self-correction may change live trading behavior without an explicit approval gate.

## Input → Output

```text
Verified release artifact
→ VPS controlled PAPER deployment
→ live decision/order ledger
→ monitoring dashboards
→ tested backup and restore
→ post-deployment comparison report
```

## Validation checklist

- [ ] VPS backup completed before deployment.
- [ ] Backup restore tested, not merely created.
- [ ] Secrets excluded from code and archives.
- [ ] Exact Git commit recorded.
- [ ] Exact data/model/config versions recorded.
- [ ] First deployment is PAPER only.
- [ ] Data freshness alerts active.
- [ ] WebSocket health monitored.
- [ ] Restart state tested.
- [ ] Kill switch tested.
- [ ] Missing data fails closed.
- [ ] Model timeout fails to deterministic baseline.
- [ ] No execution-authority change is implicit.

## Proxy Tag

**Real**.

---

# PHASE 9: Final Activation Audit and AI Self-Improvement Loop

## Goal

Determine whether the system is ready for continued PAPER operation or a separately approved production activation.

## Tools

- **Final audit checklist** — release gate.
- **pytest / coverage / Ruff / mypy** — code validation.
- **Replay determinism tests** — reproducibility.
- **PAPER parity reports** — operational correctness.
- **Prometheus/Grafana** — live health.
- **MLflow/DVC** — artifact lineage.
- **DuckDB** — final evidence queries.
- **Jupyter/HTML report** — human review package.
- **Independent reviewer** — second-person approval.

## Final activation gates

All must pass:

- [ ] Complete channel audit.
- [ ] Real/proxy mapping documented.
- [ ] Raw data immutable.
- [ ] Dataset checksums recorded.
- [ ] Required channels have coverage evidence.
- [ ] Data quality fails fast.
- [ ] Point-in-time joins verified.
- [ ] Feature contracts complete.
- [ ] Labels validated.
- [ ] Replay deterministic.
- [ ] Every `NO_TRADE` has a primary reason.
- [ ] Deribit reference/Delta trigger confirmation verified.
- [ ] Paper-vs-replay parity reviewed.
- [ ] Execution simulator validated.
- [ ] Fees, spread, slippage, latency and partial fills included.
- [ ] 30-day accumulation reviewed.
- [ ] 90-day accumulation reviewed.
- [ ] Walk-forward untouched tests reviewed.
- [ ] ML remains shadow or has a separately approved paper role.
- [ ] Backups restored successfully.
- [ ] Monitoring and kill switch tested.
- [ ] Rollback owner named.
- [ ] No unresolved critical or high-risk issue remains.

## AI self-improvement loop

```text
observe
→ measure
→ diagnose
→ propose
→ review
→ implement smallest change
→ replay
→ parity test
→ PAPER test
→ monitor
```

The system should improve its **evidence and diagnostics** before it improves its trading logic.

## Input → Output

```text
Full audit evidence package
→ retain baseline
or
→ continue research
or
→ approve controlled PAPER integration
or
→ separate production activation review
```

## Proxy Tag

**Real**.

---

# Required deliverables

```text
data/reports/
├── decision_ledger.parquet
├── no_trade_summary.csv
├── gate_summary.csv
├── trade_summary.csv
├── execution_summary.csv
├── feature_quality_summary.csv
├── data_gap_summary.csv
├── parity_summary.csv
├── regime_summary.csv
├── 30_day_validation.csv
├── 90_day_validation.csv
├── walk_forward_summary.csv
├── ml_shadow_summary.csv
├── run_manifest.json
├── source_manifest.json
├── proxy_mapping.yaml
├── backup_restore_report.md
└── audit_report.html
```

`run_manifest.json` should contain:

```text
Git commit
Python version
Package versions
Data manifest version
Dataset checksums
Audit dates
Warm-up policy
Replay configuration hash
Feature version
Label version
Scorer version
Execution-model version
Model version
Start/end timestamps
Event counts
Row counts
Proxy/real coverage
```

---

# Tools vs Phase Summary

| Phase | Primary tools | Purpose |
|---|---|---|
| 0 | Git, SHA-256, Python, Docling/python-docx, YAML | Ingest and deduplicate supplied material |
| 1 | AST tools, grep, pytest, DuckDB, JupyterLab | Understand why the existing algo does not trade |
| 2 | Tardis, Delta API, Deribit API, Polars, Parquet/Zstd, DuckDB, DVC, Pandera | Acquire, normalize, version and join complete market data |
| 3 | Polars, NumPy, SciPy, Hypothesis, Pandera, Jupyter, Triple-Barrier | Validate mathematical features, labels and charts |
| 4 | Custom replay, pytest, HftBacktest, NautilusTrader | Reproduce decisions and validate execution assumptions |
| 5 | Hashing, DuckDB, Prometheus, structured logs, NTP diagnostics | Diagnose PAPER/replay divergence |
| 6 | Walk-forward engine, purging, embargo, SciPy, bootstrap, PBO, DSR | Validate out-of-sample behavior and robustness |
| 7 | LightGBM, MLflow, Optuna, calibration, DVC | Build and validate ML in shadow mode |
| 7A | PyTorch, PyTorch Forecasting, TFT | Optional sequence-model experiment after LightGBM |
| 7B | Transformers, FinBERT | Conditional timestamped-news experiment |
| 7C | Gymnasium, SB3 | Deferred bounded execution research |
| 7D | PyTorch Geometric | Deferred L2 graph research |
| 8 | Docker/lockfiles, Prometheus, Grafana, Restic/Borg, object storage | Safe VPS deployment, recording and recovery |
| 9 | pytest, Ruff, mypy, DuckDB, MLflow, DVC, independent review | Final activation and evidence gate |

---

# Final strategic decisions

1. **Do not redesign the existing algorithm before the complete audit.**
2. **Do not loosen thresholds to force trades.**
3. **Do not interpret `NO_TRADE` without a terminal reason.**
4. **Do not treat proxy data as live-equivalent data.**
5. **Do not call assumed-sign GEX “dealer GEX”.**
6. **Do not treat OI as directional positioning.**
7. **Do not treat liquidations as automatically bullish or bearish.**
8. **Do not train ML before labels and walk-forward infrastructure are valid.**
9. **Do not give an LLM, RL agent or online learner unrestricted order authority.**
10. **Do not deploy to the VPS until replay, parity, execution, backup and rollback gates pass.**

The correct implementation order is:

```text
Freeze existing algo
→ audit every channel
→ acquire complete real/proxy-labelled data
→ validate timestamps, units and formulas
→ build deterministic replay
→ validate execution
→ compare PAPER vs replay
→ create labels
→ run walk-forward and 30/90-day accumulation
→ LightGBM baseline
→ ML shadow validation
→ optional TFT/sentiment research
→ controlled PAPER deployment
→ final activation review
```

This roadmap makes the system more “AI-like” through better observation, diagnosis, anomaly detection, regime analysis and evidence-based improvement—without allowing an AI component to bypass deterministic risk, freshness, execution or kill-switch controls.
