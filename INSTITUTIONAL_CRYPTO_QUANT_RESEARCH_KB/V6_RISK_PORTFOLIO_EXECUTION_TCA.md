# V6 — Risk, Portfolio, Execution & Transaction-Cost Analysis

## 0. Role of V6

V6 answers:

> If the research signal is valid, can we size it, execute it and survive its failure modes?

This volume treats execution and risk as part of the strategy, not an afterthought.

---

## 1. Risk hierarchy

```text
DATA RISK
→ MODEL RISK
→ SIGNAL RISK
→ LIQUIDITY RISK
→ EXECUTION RISK
→ MARKET RISK
→ COUNTERPARTY / VENUE RISK
→ OPERATIONAL RISK
```

Each risk should have:

```text
measurement
limit
warning
kill condition
recovery process
```

---

## 2. Position sizing

Possible approaches:

```text
fixed fraction
volatility scaled
risk-budgeted
drawdown adaptive
liquidity constrained
```

For the current algo preserve its verified position-sizing rules unless explicitly changed.

Use research to measure whether the sizing remains safe across volatility/liquidity regimes.

---

## 3. Risk budget

Example hierarchy:

```text
Total risk budget
├── strategy risk
├── per-position risk
├── venue risk
├── liquidity risk
└── operational reserve
```

For each position track:

```text
notional
margin
leverage
expected loss
stress loss
liquidity-adjusted loss
```

---

## 4. Drawdown and tail risk

Track:

- maximum drawdown
- duration of drawdown
- tail loss
- losing streak
- gap loss
- liquidation distance

Expected Shortfall is especially useful for tail-loss analysis but depends on the loss distribution and estimation method.

---

## 5. Liquidity-aware sizing

A simple conceptual constraint:

```text
order_size <= participation_limit × recent_market_volume
```

More realistically incorporate:

```text
near-touch depth
spread
impact estimate
volatility
queue position
venue health
```

Displayed depth should not be assumed fully executable under stress.

---

## 6. Stress scenarios

### Historical

Replay:

```text
liquidation cascades
large volatility spikes
liquidity collapses
exchange outages
stablecoin stress
major gap events
```

### Hypothetical

Stress dimensions independently and jointly:

```text
volatility ↑
spread ↑
depth ↓
latency ↑
fill probability ↓
funding shock
venue unavailable
```

All multipliers must be explicit assumptions.

---

## 7. Execution state machine

Canonical:

```text
NEW
→ SENT
→ ACKNOWLEDGED
→ PARTIALLY_FILLED
→ FILLED
```

Failure branches:

```text
REJECTED
CANCELED
EXPIRED
UNKNOWN
```

Every transition must be journalled with timestamp/source.

---

## 8. Execution simulator levels

### Level 1 — simple

```text
mid/bid/ask
fee
slippage
```

### Level 2 — book-aware

```text
depth
spread
partial fills
```

### Level 3 — microstructure

```text
latency
queue
cancellation
market impact
```

### Level 4 — production-like

```text
order state
acks
reconnects
rejections
unknown states
reconciliation
```

Use HftBacktest as an independent microstructure reference where appropriate. Use the current algo's own lifecycle implementation as the production truth.

---

## 9. Transaction Cost Analysis

Decompose:

```text
Fees
+ SpreadCost
+ Slippage
+ MarketImpact
+ LatencyCost
+ Funding
+ Other venue costs
= Total Implementation Cost
```

For every execution, retain:

```text
decision_price
arrival_price
execution_price
mid_at_decision
mid_at_arrival
fill_qty
fees
funding
estimated impact
```

---

## 10. Implementation shortfall

A useful framework compares the decision benchmark with actual executable outcome.

Store benchmark definition explicitly:

```text
decision mid
arrival mid
VWAP over execution window
TWAP
```

Do not mix benchmarks across reports.

---

## 11. Queue and passive execution

For limit orders estimate:

```text
queue ahead
arrival intensity
cancellation intensity
trade-through rate
fill probability
adverse selection after fill
```

The best displayed price is not necessarily the best executable price.

---

## 12. Smart order routing

For multi-venue systems compare:

```text
expected fill value
fee
spread
depth
impact
latency
counterparty/venue risk
transfer constraints
```

Optimize net executable value, not displayed price alone.

---

## 13. Portfolio construction

If the system eventually becomes multi-strategy or multi-asset, consider:

```text
minimum variance
risk parity
shrinkage covariance
factor constraints
liquidity constraints
turnover constraints
```

For the current single-position architecture, do not add unnecessary portfolio complexity just because the framework supports it.

---

## 14. Derivatives P&L attribution

For options/derivatives research separate:

```text
spot/delta contribution
Gamma contribution
Vega/IV contribution
Theta/time contribution
basis/funding
fees
execution/slippage
```

The exact decomposition depends on the contract and accounting convention.

---

## 15. Risk limit framework

Recommended hierarchy:

```text
hard limit
soft warning
automatic reduction
kill switch
manual recovery
```

Examples:

```text
max position
max daily loss
max drawdown
max leverage
max spread
max stale-data age
max execution slippage
max venue exposure
```

Keep limits deterministic and auditable.

---

## 16. Current algo-specific audit

The full replay should answer:

```text
Why did the algo avoid a trade?
Why did it accept a trade?
Would the order have filled?
At what price?
What cost would have been paid?
Would the intended stop have been executable?
Did the lifecycle close the position correctly?
```

This is where the prior isolated audits become one end-to-end test.

---

## 17. HftBacktest integration boundary

Use it for:

```text
book replay
latency
queue/fill model
partial fills
microstructure sensitivity
```

Do not rewrite the entire strategy into HftBacktest merely for convenience.

---

## 18. NautilusTrader integration boundary

Use it as an independent event-driven simulation/reference framework for:

```text
portfolio
risk
venue simulation
orders
fills
funding
multi-instrument studies
```

The current production algorithm remains the subject being audited.

---

## 19. V6 deliverables

```text
[ ] position-sizing audit
[ ] risk-budget table
[ ] stress suite
[ ] execution state-machine test
[ ] TCA report
[ ] fill simulation report
[ ] queue/latency sensitivity
[ ] liquidity-adjusted sizing
[ ] venue-risk scenarios
[ ] P&L attribution
[ ] kill-switch specification
```
