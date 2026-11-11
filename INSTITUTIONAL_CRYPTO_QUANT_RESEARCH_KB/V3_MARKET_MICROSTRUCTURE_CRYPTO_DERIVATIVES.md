# V3 — Market Microstructure & Crypto Derivatives Deep Dive

## 0. Role of V3

V3 turns the V1 microstructure and derivatives chapters into an institutional market-state model. The emphasis is:

```text
orders → liquidity → trades → price formation
+
spot → perpetual/futures → options → cross-venue state
```

This volume is explicitly **not** a retail-indicator framework.

---

## 1. Canonical market-state hierarchy

```text
VENUE STATE
├─ timestamp / sequence
├─ best bid / ask
├─ depth by level
├─ trades
├─ cancellations / updates
└─ venue health

DERIVATIVE STATE
├─ mark/index
├─ funding
├─ OI
├─ liquidations
├─ basis
└─ contract metadata

OPTIONS STATE
├─ chain
├─ bid/ask
├─ IV
├─ Greeks
├─ OI/volume
├─ skew
├─ term structure
├─ GEX assumptions
├─ Vanna
└─ Charm

CROSS-VENUE STATE
├─ price dispersion
├─ spread dispersion
├─ liquidity dispersion
├─ funding dispersion
└─ lead/lag diagnostics
```

Never silently combine values from incompatible timestamps.

---

## 2. Order-book reconstruction

### Required state machine

```text
snapshot
→ sequence baseline
→ incremental updates
→ sequence validation
→ book mutation
→ crossed/locked validation
→ resync on gap
```

Required fields:

```text
exchange
symbol
sequence
exchange_timestamp
receive_timestamp
side
price
size
update_type
```

### Gap policy

If a required sequence is missing:

```text
mark book invalid
→ stop dependent features
→ resynchronize
→ log incident
```

Do not fill an unknown book with invented levels.

---

## 3. Top-of-book and microprice

Minimum derived state:

```text
best_bid
best_ask
mid
spread_abs
spread_bps
bid_size_1
ask_size_1
```

Then derive microprice with a documented convention. Store the raw inputs used to calculate it.

---

## 4. Depth features

Compute at multiple depths, for example:

```text
1 level
5 levels
10 levels
20 levels
```

But make depth thresholds data-driven where possible.

Useful families:

- depth imbalance
- cumulative depth
- depth slope
- depth concentration
- near-touch liquidity
- far-book liquidity
- replenishment
- cancellation intensity

Every depth feature must record the depth definition.

---

## 5. Trade classification and CVD

Trade direction must be derived from observable information using a documented classifier.

Preferred hierarchy:

```text
explicit aggressor side if reliable
else quote-based classification
else documented inference rule
```

Store:

```text
classifier_version
confidence/quality flag
trade_price
trade_size
side
bid_at_trade
ask_at_trade
```

CVD is then a derived aggregation of signed volume. CVD should not be treated as an opaque indicator.

---

## 6. Order-flow imbalance

Research separately:

```text
trade-flow imbalance
book-event imbalance
queue imbalance
sweep intensity
trade intensity
```

Do not collapse all of these into one score until their incremental information has been tested.

---

## 7. Liquidity state

A robust liquidity model includes:

```text
spread
available depth
depth elasticity
trade intensity
cancellation rate
replenishment rate
price impact
execution speed
```

A market can show high displayed depth and still exhibit poor executable liquidity during a shock.

---

## 8. Price-impact research

Estimate impact conditionally on:

```text
trade size / local volume
book depth
spread
volatility
order-flow direction
venue
```

Track an empirical impact coefficient rather than hard-coding a universal constant.

---

## 9. Perpetual/futures state

Record independently:

```text
spot price
perp/futures price
index
mark
basis
funding
OI
liquidations
```

Then create interaction variables such as:

```text
price × OI change
funding × OI change
basis × liquidity
liquidation intensity × depth
```

Never interpret OI alone as directional proof.

---

## 10. Liquidation-state model

Recommended event fields:

```text
timestamp
venue
symbol
side
liquidation_notional
price
local_depth
rolling liquidation intensity
```

Useful derived measures:

```text
liquidation burst score
liquidation imbalance
liquidation/OI
liquidation/volume
post-liquidation price response
```

Treat liquidation cascades as a mechanism to investigate, not a guaranteed continuation pattern.

---

## 11. Options surface

Canonical option record:

```text
timestamp
underlying
expiry
strike
call_put
bid
ask
mid
last
volume
OI
mark
IV
delta
gamma
vega
theta
vanna
charm
contract_multiplier
quote_currency
settlement_currency
```

Options analysis must preserve contract metadata.

---

## 12. IV surface

Represent:

```text
IV(K,T,t)
```

Research dimensions:

```text
smile
skew
term structure
surface slope
surface curvature
ATM IV
IV percentile
IV-RV spread
```

Interpolation must be point-in-time. Do not reconstruct a historical surface using later quotes.

---

## 13. Gamma / Vanna / Charm

Use a strict assumption registry.

For every derived exposure store:

```text
contract set
OI source
Greek source/model
position-sign assumption
contract multiplier
units
aggregation rule
normalization
```

For GEX especially:

```text
public OI ≠ dealer inventory
```

Therefore GEX is a model-dependent market-convention quantity. Record the sign convention explicitly.

---

## 14. Cross-venue price discovery

Construct event-aligned datasets:

```text
venue A
venue B
venue C
```

Measure:

- price lead/lag
- cross-venue spread
- convergence time
- liquidity-weighted divergence
- response conditional on volatility
- response conditional on venue liquidity

Do not assume the same venue leads in all regimes.

---

## 15. FII/DII-style institutional flow mindset for crypto

Use the analogy only as a **flow-analysis mindset**.

Potential crypto proxies:

```text
spot net aggressive flow
perpetual OI changes
funding
basis
liquidations
options OI
cross-venue flow
stablecoin flows where reliable
```

Do not claim that crypto has literal FII/DII datasets.

---

## 16. Microstructure feature quality flags

Every feature should carry:

```text
source
source_timestamp
feature_timestamp
age_ms
sequence_valid
book_valid
input_completeness
model_version
```

Then the strategy can distinguish:

```text
value = 0
```

from:

```text
value unavailable
```

Never silently convert unavailable data to neutral data unless that policy is explicitly designed and tested.

---

## 17. V3 audit deliverables

```text
[ ] order-book reconstruction report
[ ] sequence-gap report
[ ] trade-classification report
[ ] CVD audit
[ ] OFI audit
[ ] liquidity-state distributions
[ ] impact curves
[ ] OI/funding/basis interaction report
[ ] liquidation-event report
[ ] options surface integrity report
[ ] GEX/Vanna/Charm assumption registry
[ ] cross-venue lead/lag report
```

---

## 18. Research anti-patterns

Avoid:

```text
order-book imbalance → fixed buy threshold
CVD rising → automatic long
OI rising → automatic bullish
funding positive → automatic bearish
GEX positive → automatic mean reversion
max pain → guaranteed expiry target
```

These may be hypotheses, not universal rules.
