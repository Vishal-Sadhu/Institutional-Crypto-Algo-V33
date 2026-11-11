# V4 — Data Engineering, Tardis, Point-in-Time Architecture & Replay

## 0. Role of V4

V4 is the **engineering backbone** for a full-system audit. The central question is:

> Can we reconstruct exactly what the strategy could have known at each historical timestamp?

This volume is the practical bridge from historical Tardis/exchange data to a deterministic replay of the existing institutional algo.

---

## 1. Canonical data lifecycle

```text
SOURCE
  ↓
RAW IMMUTABLE CAPTURE
  ↓
NORMALIZATION
  ↓
DATA QUALITY
  ↓
POINT-IN-TIME ALIGNMENT
  ↓
PARQUET DATASET
  ↓
DUCKDB/POLARS QUERIES
  ↓
FEATURE REPLAY
  ↓
STRATEGY DECISION
  ↓
AUDIT REPORT
```

Never edit raw data in-place.

---

## 2. Folder structure

Recommended:

```text
data/
├── raw/
│   ├── tardis/
│   ├── delta/
│   └── deribit/
├── normalized/
├── reference/
├── features/
├── labels/
├── replay/
├── reports/
├── manifests/
└── quarantine/
```

Quarantine is mandatory for data that failed validation but must be retained for forensic analysis.

---

## 3. Immutable raw-data rule

For each downloaded file record:

```text
source
vendor
exchange
symbol
channel
start_time
end_time
download_time
source_file
sha256
byte_size
schema_version
parser_version
```

A future run should be able to prove which raw file generated a result.

---

## 4. Tardis collection strategy

For the current 24-date diagnostic plan:

```text
24 months
→ one carefully selected day/month
→ complete available channels used by the algo
→ identical date/time convention
```

Selection criteria should cover diverse market states rather than only large moves.

Recommended metadata table:

```text
sample_id
calendar_month
selected_date
selection_reason
market_regime_label
expected_channels
actual_channels
coverage_start
coverage_end
```

### Important

A 24-date sample is a **diagnostic/full-pipeline stress sample**, not equivalent to a 24-month contiguous statistical sample.

---

## 5. Canonical event schema

Minimum common schema:

```text
source
venue
instrument_type
symbol
exchange_time
receive_time
sequence
channel
event_type
price
size
side
bid
ask
bid_size
ask_size
metadata_json
```

Not every event populates every field.

Use typed columns where possible and a controlled metadata structure for channel-specific fields.

---

## 6. Timestamp architecture

Track at least:

```text
exchange_event_time
provider_capture_time
local_receive_time
processing_time
```

Do not replace one with another.

Use:

```text
source_age = decision_time - source_event_time
processing_latency = processing_time - receive_time
feed_latency = receive_time - exchange_time
```

Clock assumptions must be documented.

---

## 7. Data quality gates

Automated checks:

```text
schema valid?
timestamp parseable?
timestamp monotonic where expected?
duplicates?
sequence gaps?
negative/zero size anomalies?
invalid price?
crossed book?
stale updates?
missing intervals?
contract metadata mismatch?
```

Each check returns:

```text
PASS
WARN
FAIL
UNKNOWN
```

Do not delete failed data without preserving the failure evidence.

---

## 8. Parquet design

Recommended partition keys:

```text
year
month
venue
symbol
channel
```

Keep timestamp columns physically sorted where practical.

Avoid too many tiny Parquet files. Compact partitions periodically.

Use PyArrow for schema interoperability when required.

---

## 9. Polars workflow

Use Polars for:

```text
scan_parquet
filter
select
join_asof
window calculations
grouping
rolling operations
streaming transformations
```

Prefer lazy plans for large datasets.

Never collect an entire multi-month tick dataset into RAM just because a notebook can technically do it.

---

## 10. DuckDB workflow

Use DuckDB for:

```text
SQL inspection
cross-file queries
aggregations
sampling
QA summaries
feature lineage checks
report generation
```

Typical pattern:

```sql
SELECT venue, symbol, channel,
       MIN(exchange_time) AS first_ts,
       MAX(exchange_time) AS last_ts,
       COUNT(*) AS rows
FROM read_parquet('data/normalized/**/*.parquet')
GROUP BY 1,2,3;
```

For the exact schema, adapt column names to the normalized dataset.

---

## 11. Point-in-time joins

Every join must answer:

> What was the latest valid observation that the strategy could have known at time t?

For example:

```text
trade at t
join OI observation with OI_timestamp <= t
join funding that was published by t
join option state whose quote timestamp <= t
```

Never use nearest-neighbour without a maximum age rule.

---

## 12. Feature freshness contract

Every feature output should include:

```text
feature_value
source_timestamp
age_ms
max_allowed_age_ms
freshness_pass
```

Example:

```text
CVD value       = 12500
source_ts       = 12:00:01.200
current_ts      = 12:00:01.350
age_ms          = 150
max_age_ms      = 500
freshness_pass  = true
```

---

## 13. Custom Replay Engine

Core interfaces:

```text
MarketEvent
MarketState
FeatureEngine
DecisionContext
StrategyDecision
RiskDecision
ExecutionSimulator
ReplayJournal
```

Flow:

```text
for event in chronological_events:
    market_state.apply(event)
    feature_state.update(event)
    context = build_point_in_time_context()
    score = institutional_scorer(context)
    risk = risk_gate(context, score)
    execution = execution_gate(context, risk)
    journal.write(...)
```

Replay must be deterministic.

---

## 14. Determinism requirements

Same:

```text
raw dataset version
code version
config version
seed
```

must produce the same:

```text
features
scores
gates
decisions
fills
P&L
```

If not, classify the source of non-determinism.

---

## 15. Live PAPER vs Replay parity

Define a canonical decision record:

```text
timestamp
symbol
market_state_hash
feature_vector_hash
score
bias
location
risk_gate
execution_gate
final_decision
reason_code
```

Parity comparison:

```text
LIVE PAPER
vs
REPLAY
```

Diff categories:

```text
data difference
feature difference
freshness difference
scorer difference
configuration difference
clock difference
randomness difference
```

The goal is not merely the same trade count. It is **same causal decision state**.

---

## 16. Decision-reason taxonomy

Never log only `NO_TRADE`.

Use explicit reason codes such as:

```text
DATA_STALE
DATA_GAP
FEATURE_INVALID
FEATURE_MISSING
SCORE_BELOW_THRESHOLD
LOCATION_EQUILIBRIUM
LOCATION_DISCOUNT_INVALID
RISK_LIMIT
SPREAD_TOO_WIDE
EXECUTION_UNAVAILABLE
KILL_SWITCH
POSITION_LIMIT
DUPLICATE_SIGNAL
```

The exact codes should match the current algo's verified vocabulary before adding new ones.

---

## 17. 24-date audit protocol

For each selected date:

```text
1. verify source coverage
2. normalize data
3. validate sequence/timestamps
4. build market state
5. replay entire day
6. record every decision
7. record every block reason
8. generate summary
9. compare against current/live PAPER logs where overlapping
```

Master report:

```text
sample days
processed events
feature failures
stale events
NO_TRADE counts
entry counts
exit counts
risk rejections
execution rejections
kill-switch events
parity differences
```

---

## 18. Commands — Windows reference setup

Use a project virtual environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Core research packages:

```powershell
pip install polars pyarrow duckdb jupyter pytest hypothesis scipy statsmodels arch
```

Use a requirements lockfile after the environment is verified.

Example inspection:

```powershell
python -c "import polars, pyarrow, duckdb; print(polars.__version__); print(pyarrow.__version__); print(duckdb.__version__)"
```

Never run a historical audit against an unknown Python environment. Record Python/package versions in the run manifest.

---

## 19. Data manifest

Recommended JSON/YAML fields:

```yaml
run_id:
source_version:
raw_checksum:
normalized_schema_version:
feature_version:
config_version:
code_commit:
python_version:
packages:
start_time:
end_time:
venues:
symbols:
channels:
```

---

## 20. V4 deliverables

```text
[ ] immutable raw store
[ ] normalized Parquet store
[ ] schema registry
[ ] data-quality reports
[ ] timestamp contract
[ ] point-in-time join layer
[ ] replay engine
[ ] replay journal
[ ] decision reason taxonomy
[ ] 24-date audit runner
[ ] LIVE vs REPLAY parity report
[ ] reproducible run manifest
```

V4 is the **first implementation-critical volume** for the current algo problem.
