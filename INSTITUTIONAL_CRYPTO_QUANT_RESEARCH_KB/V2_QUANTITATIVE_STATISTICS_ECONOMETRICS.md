# V2 — Quantitative Statistics & Econometrics Deep Dive

## 0. Role of V2

V2 expands the V1 mathematics/time-series foundation into a practical statistical research protocol. Its purpose is not to make the trading algorithm more complicated. Its purpose is to prevent the system from confusing:

```text
noise → apparent pattern → optimized rule → false confidence
```

with:

```text
hypothesis → measurable variable → conditional distribution → uncertainty → economic relevance
```

V2 is especially useful after the full replay system has identified a recurring phenomenon that deserves formal testing.

---

## 1. Research object definition

Before any statistical test define:

```text
Unit of observation:
  event / trade / quote / second / minute / bar / session

Timestamp:
  event_time / exchange_time / processing_time

Target:
  forward return / barrier outcome / volatility / fill probability

Conditioning set:
  features known at t

Evaluation horizon:
  h

Cost model:
  fees + spread + slippage + funding + impact + latency
```

Never mix event-time observations with bar-time assumptions without documenting the transformation.

---

## 2. Distribution diagnostics

For every important variable produce:

- count
- missing rate
- unique count
- mean
- median
- standard deviation
- robust dispersion
- quantiles
- skewness
- kurtosis
- min/max after documented data-quality filtering
- time-by-time distribution drift

Use empirical CDFs and quantile plots for heavy-tailed variables.

### Heavy-tail protocol

Do not default to Gaussianity. Compare at least:

```text
empirical distribution
Normal benchmark
Student-t benchmark
robust quantile statistics
tail exceedance behaviour
```

The objective is not to force a distribution. It is to understand which assumptions are defensible.

---

## 3. Dependence structure

### Autocorrelation

Calculate ACF for:

- returns
- absolute returns
- squared returns
- CVD increments
- order-flow imbalance
- spread
- depth
- funding
- OI changes
- realized volatility

Do not interpret a statistically non-zero autocorrelation as automatically tradeable. The relationship can disappear after latency/costs.

### Partial autocorrelation

Use PACF for diagnostic structure, especially before proposing low-order autoregressive models.

---

## 4. Stationarity protocol

The default principle is:

```text
price level ≠ automatically suitable stationary variable
```

For each relationship document whether the analysis uses:

- raw level
- log level
- return
- difference
- spread
- normalized spread
- rank
- rolling z-score

Use ADF, KPSS and other tests as diagnostics, not as a single truth oracle.

### Point-in-time normalization

For a z-score:

```text
z_t = (x_t - μ_{past}) / σ_{past}
```

where `μ_past` and `σ_past` must be computable using information available at t.

Never use the full sample mean/std for a live-simulation feature.

---

## 5. Cointegration and spread research

Use when economically related instruments may share a long-run relationship.

Workflow:

```text
candidate universe
→ economic relationship
→ stationarity diagnostics
→ hedge-ratio estimation
→ residual/spread analysis
→ half-life
→ stability by regime
→ cost-aware backtest
→ OOS validation
```

Required diagnostics:

- hedge-ratio drift
- structural breaks
- spread volatility
- mean-reversion half-life stability
- transaction costs
- funding/basis
- venue liquidity

A high historical correlation is not sufficient evidence of a tradable relationship.

---

## 6. State-space / Kalman research

Use when the relationship itself may evolve through time.

Examples:

```text
BTC ↔ ETH dynamic beta
spot ↔ perp basis
exchange A ↔ exchange B price relationship
latent fair value
```

Required controls:

- process-noise sensitivity
- initialization sensitivity
- parameter stability
- filtering vs smoothing distinction
- point-in-time filtering only in live simulation

Do not use a smoother that incorporates future observations for a live-decision backtest.

---

## 7. Volatility research

Research layers:

```text
realized volatility
→ realized variance
→ EWMA
→ GARCH-family baseline
→ HAR-RV baseline
→ jump diagnostics
→ microstructure-noise adjustment
```

For each estimator record:

```text
sampling frequency
microstructure assumptions
jump sensitivity
missing-data treatment
lookback
forecast horizon
```

### Volatility use cases

- data-quality regime flag
- stop/target scaling
- liquidity-normalized signal strength
- capacity estimation
- execution risk
- expected shortfall

Volatility is a conditioning variable, not inherently an entry signal.

---

## 8. Hypothesis testing

Every test must state:

```text
H0
H1
sample definition
observation unit
dependence assumptions
test statistic
multiple-testing family
confidence interval
effect size
economic translation
```

### Example

Instead of:

```text
OFI predicts returns
```

define:

```text
H0: conditional mean forward return is unchanged
    after controlling for spread and volatility.

H1: conditional mean differs across OFI quantiles.
```

Then estimate the effect with uncertainty and cost-adjusted translation.

---

## 9. Conditional analysis

Use conditioning variables that matter economically:

```text
volatility regime
liquidity regime
funding regime
OI regime
trend/range state
option positioning state
venue state
```

Compare:

```text
unconditional relationship
vs
conditional relationship
```

A relationship that exists only in one regime is not necessarily bad. It simply requires explicit regime conditioning and OOS confirmation.

---

## 10. Resampling

### Ordinary bootstrap

Use for approximately independent observations only.

### Block bootstrap

Prefer when serial dependence matters.

### Event cluster bootstrap

For market microstructure, consider clusters such as:

```text
liquidation episode
order-flow burst
volatility episode
market shock
```

The resampling unit should match the dependence structure.

---

## 11. Multiple-testing discipline

Create a trial ledger:

```text
trial_id
hypothesis
feature version
label version
universe
horizon
parameter set
sample period
metric
selection decision
```

Never only save the winning run.

When thousands of hypotheses have been explored, use appropriate multiple-testing and backtest-overfitting diagnostics from V1/V5.

---

## 12. Economic significance

A statistically detectable effect can still be untradeable.

Always convert:

```text
raw effect
→ expected gross PnL
→ fees
→ spread
→ slippage
→ impact
→ funding
→ latency
→ expected adverse selection
→ net effect
```

A useful research report should state both statistical uncertainty and economic magnitude.

---

## 13. Quantitative diagnostics for the current institutional algo

For each current feature/signal compute:

```text
feature distribution
feature freshness
feature autocorrelation
feature regime stability
feature-to-target conditional relationship
feature redundancy
feature decay
feature cost sensitivity
```

This should be done **after** the full replay identifies the actual feature state at each decision timestamp.

---

## 14. Required Python toolchain

```text
numpy
scipy
pandas (optional compatibility)
polars
statsmodels
arch
jupyter
matplotlib
```

Recommended separation:

```text
stats/       estimators + tests
research/    experiment definitions
notebooks/   visual analysis only
reports/     frozen outputs
```

Do not let notebook state become the only source of truth.

---

## 15. V2 deliverables

```text
[ ] distribution report
[ ] dependence report
[ ] stationarity diagnostics
[ ] volatility benchmark report
[ ] hypothesis-test registry
[ ] multiple-testing registry
[ ] bootstrap confidence intervals
[ ] economic-significance table
[ ] regime-conditioned effect report
[ ] reproducible notebooks/scripts
```

---

## 16. Stop conditions

Stop expanding a statistical hypothesis when:

- the data definition is ambiguous
- point-in-time availability cannot be reconstructed
- the effect disappears after realistic costs
- the effect exists only in one unvalidated slice
- the relationship is entirely explained by a known confounder
- the test result cannot be reproduced

The correct output may be **insufficient evidence**.
