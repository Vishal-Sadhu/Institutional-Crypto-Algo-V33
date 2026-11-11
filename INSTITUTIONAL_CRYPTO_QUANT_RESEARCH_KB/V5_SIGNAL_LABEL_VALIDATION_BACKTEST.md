# V5 — Signal, Feature, Label & Validation Science

## 0. Role of V5

V5 converts raw and replayed market state into a disciplined research process. The goal is to answer:

> Does the existing institutional signal pipeline contain reproducible conditional information after realistic costs and validation controls?

V5 does not assume the answer is yes.

---

## 1. Feature contract

Every feature definition must include:

```text
name
formula
inputs
source channels
source timestamps
point-in-time rule
lookback
normalization
units
missing-data policy
freshness rule
version
```

Example:

```text
feature: oi_change_5m
formula: OI_t - OI_{t-5m}
source: venue OI stream
lookback: 5 minutes
point_in_time: latest observation <= t
missing policy: INVALID
```

---

## 2. Feature families for the current institutional architecture

### Market state

- log return
- realized volatility
- range
- volatility shock
- price displacement

### Order flow

- signed volume
- CVD
- OFI
- trade intensity
- sweep intensity

### Liquidity

- spread
- depth
- imbalance
- replenishment
- cancellation
- impact proxy

### Derivatives

- OI level/change
- funding level/change
- basis
- liquidation intensity

### Options

- IV
- skew
- term structure
- GEX convention output
- Vanna
- Charm
- gamma-flip distance

### Cross-venue

- price dispersion
- basis dispersion
- funding dispersion
- liquidity dispersion

Do not assume all features are additive. Many measure the same latent state.

---

## 3. Feature redundancy

Measure:

```text
correlation
rank correlation
mutual information
conditional redundancy
PCA/factor structure
incremental predictive contribution
```

A 100-feature model can really contain only a few independent dimensions.

---

## 4. Signal construction

Build signal layers:

```text
raw feature
→ standardized feature
→ conditional feature
→ signal component
→ composite score
→ gate
```

Keep each layer observable in logs.

For the current InstitutionalScorer, retain component contributions so the final score is auditable.

---

## 5. Score diagnostics

For every score:

```text
score distribution
score by regime
score by market state
score by side
score at entry
score decay
score vs forward outcome
```

Do not optimize a threshold before understanding the score distribution.

---

## 6. Triple-Barrier labels

For each decision timestamp t:

```text
upper barrier = entry + profit threshold
lower barrier = entry - loss threshold
time barrier  = t + horizon
```

Record:

```text
first barrier hit
hit timestamp
return at horizon
MFE
MAE
time-to-event
volatility at entry
liquidity at entry
```

Barrier distances must be defined point-in-time, often volatility-scaled.

---

## 7. Label hygiene

Labels must never be fed into features directly or indirectly.

Keep:

```text
FEATURE TABLE
LABEL TABLE
```

separate.

If labels overlap, account for dependence during validation.

---

## 8. Baselines

Before advanced models, establish:

```text
no-skill baseline
historical conditional mean
simple linear model
logistic baseline
score-only baseline
```

For classification also report the class balance.

For probability models evaluate calibration rather than accuracy alone.

---

## 9. Full-system backtest protocol

The current complete strategy should run as an event-driven system:

```text
market event
→ state update
→ features
→ scorer
→ risk gates
→ execution gate
→ order simulation
→ fill
→ position
→ P&L
```

Do not backtest an extracted signal in isolation and call that the system result.

---

## 10. Cost-aware evaluation

Gross return is not enough.

Use:

```text
net P&L
fees
spread cost
slippage
funding
market impact
latency
partial fills
missed fills
```

For every trade retain a cost decomposition.

---

## 11. Out-of-sample architecture

Chronological:

```text
TRAIN
→ VALIDATION
→ TEST
```

For rolling research:

```text
Train [1..k] → Test k+1
Train [2..k+1] → Test k+2
...
```

No random shuffle for ordinary sequential strategy research unless justified by a specific statistical design.

---

## 12. Purged validation

If a label spans t→t+h, remove training observations whose label windows overlap the validation period.

Then apply embargo when observations immediately adjacent to the validation block may still share information through temporal dependence.

---

## 13. Combinatorial Purged CV

Use only when the research problem justifies it and the dataset supports enough independent temporal blocks.

Record:

```text
number of groups
purge width
embargo width
split definitions
performance distribution
```

Do not treat CPCV as a magic anti-overfitting button.

---

## 14. Backtest-overfitting control

Track:

```text
number of variants tested
number of features tested
number of horizons
number of thresholds
number of universes
number of selection decisions
```

Use appropriate diagnostics from V1:

- PBO
- DSR
- White's Reality Check
- Hansen SPA

The purpose is to estimate how much confidence should be discounted because of research selection.

---

## 15. Parameter sensitivity

For every important parameter:

```text
base value
lower
upper
nearby values
```

Plot performance surfaces, not only a single optimum.

A robust region is more informative than a sharp point optimum.

---

## 16. Signal decay

Measure performance as a function of holding horizon or decision age:

```text
0-1s
1-5s
5-30s
30s-1m
1-5m
5-15m
...
```

The correct bins depend on the strategy.

Signal decay must be evaluated after realistic execution costs.

---

## 17. Regime-conditioned validation

Evaluate by:

```text
volatility regime
liquidity regime
funding regime
OI regime
trend/range state
options state
exchange condition
```

The purpose is to discover where the strategy is structurally dependent.

---

## 18. Capacity

Test position size relative to:

```text
local traded volume
near-touch depth
daily volume
estimated impact
```

A strategy with positive expectancy at tiny size can have negative expectancy at larger size.

---

## 19. Attribution

Decompose P&L by:

```text
signal component
market regime
side
venue
execution type
holding period
volatility bucket
liquidity bucket
```

For derivatives include:

```text
spot move
IV move
basis/funding
fees
slippage
hedging
```

---

## 20. 24-date current audit report

For the user's current dataset plan, produce:

```text
summary by sample day
summary by month
NO_TRADE reasons
trades
win/loss
MFE/MAE
score distribution
feature validity
risk blocks
execution blocks
costs
```

Do not infer 24-month profitability from 24 isolated dates. Use the dataset for **system behaviour diagnostics first**.

---

## 21. V5 deliverables

```text
[ ] feature registry
[ ] label registry
[ ] triple-barrier labels
[ ] baseline metrics
[ ] event-driven backtest
[ ] cost decomposition
[ ] walk-forward
[ ] purged/embargo validation
[ ] multiple-testing report
[ ] sensitivity analysis
[ ] signal-decay report
[ ] regime report
[ ] capacity report
[ ] P&L attribution
```
