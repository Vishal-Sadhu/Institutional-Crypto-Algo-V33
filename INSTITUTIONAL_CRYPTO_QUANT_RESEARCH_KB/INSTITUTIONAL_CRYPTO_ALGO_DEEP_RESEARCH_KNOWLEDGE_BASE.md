# INSTITUTIONAL CRYPTO ALGO — DEEP RESEARCH KNOWLEDGE BASE
## V3.3 Audit, Research & Production Reference

**Purpose:** Research and audit reference for an institutional-style, data-driven crypto algorithm.

> **Core principle:** No feature is promoted because it sounds institutional. It is promoted only when its information content, causal/market-mechanical justification, statistical robustness, economic value after costs, execution feasibility, and production reliability are demonstrated.

---

# 0. SYSTEM CONSTITUTION

## Architecture

```text
Raw exchange data
    ↓
Timestamp / sequence integrity
    ↓
Data quality + freshness gates
    ↓
Feature engines
    ↓
InstitutionalScorer
    ↓
Location / regime / conditional edge
    ↓
Risk gates
    ↓
Execution gates
    ↓
Paper / Live lifecycle
    ↓
Journal + attribution + audit
```

### Venue responsibilities

- **Delta Exchange:** primary market data, spot/perpetual order-flow/liquidity inputs and configured PAPER/LIVE execution.
- **Deribit:** options-chain information, GEX/Vanna/Charm and cross-check information; **no Deribit execution**.
- Critical stale/invalid inputs can force **NO_TRADE**.
- AI is a research/audit assistant, **not** the live trading brain.
- No LLM coin-picking or discretionary live trade instructions.
- **Hermes Agent is explicitly excluded from this architecture.**

---

# PART I — INSTITUTIONAL MARKET FOUNDATIONS

# 1. INSTITUTIONAL TRADING PHILOSOPHY

## Concept

Institutional trading is primarily a problem of information, liquidity, inventory, execution, risk and market impact—not a problem of stacking retail indicators.

The system should ask:

1. What information is arriving?
2. Who is demanding liquidity?
3. Who is supplying liquidity?
4. Where is liquidity concentrated?
5. How does positioning alter the response?
6. What is the expected move conditional on the state?
7. Can it be monetized after spread, fees, impact, latency and adverse selection?
8. Is the data reliable enough to act?

## 📚 Book

- Larry Harris — *Trading and Exchanges: Market Microstructure for Practitioners*
- Joel Hasbrouck — *Empirical Market Microstructure*
- Thierry Foucault, Marco Pagano, Ailsa Röell — *Market Liquidity: Theory, Evidence, and Policy*

## 📄 Academic research

- Madhavan — *Market Microstructure: A Survey*
- Hasbrouck — research on order flow, price discovery and trading costs

## 🧮 Mathematical concept

\[
E[R_{net}|X]
=
E[R_{gross}|X]
-C_{fees}
-C_{spread}
-C_{impact}
-C_{funding}
-C_{latency}
-C_{adverse\ selection}
\]

## 🤖 Hamare algo mein relevance

This is the governing principle behind `InstitutionalScorer`, risk gates and execution gates.

## ⚠️ Audit points

- Every feature needs measurable incremental information.
- Measure net performance, not raw directional accuracy.
- Separate prediction from execution.
- Separate data failure from market failure.

---

# 2. MARKET MICROSTRUCTURE

## Concept

Market microstructure studies how orders become trades and how trading rules, liquidity, information and inventory affect prices.

Important objects:

- Limit order book
- Market orders
- Limit orders
- Bid/ask spread
- Queue position
- Depth
- Trade aggressor
- Cancellation
- Replenishment
- Price impact
- Adverse selection

## 📚 Book

- Harris — *Trading and Exchanges*
- Hasbrouck — *Empirical Market Microstructure*

## 🧮 Mathematical concept

Mid-price:

\[
M_t=rac{P_t^{bid}+P_t^{ask}}{2}
\]

Spread:

\[
S_t=P_t^{ask}-P_t^{bid}
\]

Relative spread:

\[
S_t^{rel}=rac{P_t^{ask}-P_t^{bid}}{M_t}
\]

## 🤖 Hamare algo mein relevance

Order-book state, spread and depth feed liquidity and execution decisions.

## ⚠️ Audit points

- Never assume displayed depth is stable.
- Account for cancellations.
- Do not treat a bid/ask wall as guaranteed support/resistance.
- Check whether observed liquidity survives long enough to be executable.

---

# 3. ORDER BOOK IMBALANCE

## Concept

A basic L1 imbalance is:

\[
I_t=rac{Q_t^{bid}-Q_t^{ask}}
{Q_t^{bid}+Q_t^{ask}}
\]

Multi-level imbalance can weight levels by distance from mid.

## 📚 Book

Hasbrouck — *Empirical Market Microstructure*

## 📄 Academic paper

Kolm, Turiel & Westray — *Deep Order Flow Imbalance: Extracting Alpha at Multiple Horizons from the Limit Order Book*

## 🧮 Mathematical concept

\[
I_t^{(L)}
=
rac{\sum_i w_i Q_{i,t}^{bid}
-\sum_i w_i Q_{i,t}^{ask}}
{\sum_i w_i Q_{i,t}^{bid}
+\sum_i w_i Q_{i,t}^{ask}}
\]

## 🤖 Hamare algo mein relevance

Useful as a liquidity/order-flow feature when combined with executed flow and price response.

## ⚠️ Audit points

- Test predictive value after conditioning on spread and volatility.
- Measure persistence.
- Detect spoofing/cancellation effects.
- Avoid double counting correlated L1/L5/L10 features.

---

# 4. ORDER FLOW IMBALANCE — OFI

## Concept

OFI measures changes in supply/demand at the best quotes rather than only snapshot depth.

A robust implementation accounts for:

- limit additions,
- cancellations,
- executions.

## 📄 Academic research

- Cont, Kukanov & Stoikov — *The Price Impact of Order Book Events*
- Kolm, Turiel & Westray — deep order-flow imbalance research

## 🧮 Mathematical concept

Conceptually:

\[
OFI_t=\Delta BidPressure_t-\Delta AskPressure_t
\]

The exact event definition must be explicitly documented.

## 🤖 Hamare algo mein relevance

Potentially stronger than static imbalance because it measures changing liquidity pressure.

## ⚠️ Audit points

- Event-level OFI requires event-level data.
- Do not reconstruct exact OFI from coarse candles.
- Verify exchange-specific feed semantics.
- Distinguish snapshots from incremental events.

---

# 5. CVD — CUMULATIVE VOLUME DELTA

## Concept

Signed trade volume:

\[
DeltaV_t=V_t^{buy}-V_t^{sell}
\]

\[
CVD_t=CVD_{t-1}+DeltaV_t
\]

## 🧮 Mathematical concept

Trade classification:

\[
sign(trade_t)\in\{-1,+1\}
\]

\[
OFV_t=sign(trade_t)	imes volume_t
\]

## 🤖 Hamare algo mein relevance

CVD is a core Delta-side input.

Interpret it together with:

- price response,
- liquidity,
- OI,
- funding,
- basis,
- volatility,
- absorption.

## ⚠️ Audit points

- Verify aggressor-side classification.
- Handle equal-price trades consistently.
- Avoid reset discontinuities.
- Verify exchange trade-feed semantics.
- CVD alone must never equal BUY/SELL.

---

# 6. ABSORPTION, EXHAUSTION & REPLENISHMENT

## Concept

**Absorption:** aggressive orders consume liquidity but price fails to progress proportionally.

**Exhaustion:** aggressive flow decreases or fails near a meaningful liquidity region.

**Replenishment:** liquidity repeatedly reappears after being consumed.

## 🧮 Mathematical concept

A research ratio:

\[
ResponseRatio=
rac{\Delta Price}
{SignedAggressiveVolume}
\]

Low price response despite large aggressive volume can indicate absorption.

## 🤖 Hamare algo mein relevance

Useful for distinguishing aggressive flow that produces acceptance from aggressive flow that is being absorbed.

## ⚠️ Audit points

- Define absorption quantitatively.
- Test across volatility regimes.
- Avoid hindsight labels.
- Require sufficient trade/book resolution.

---

# 7. HAWKES PROCESSES

## Concept

Hawkes processes model self-exciting event arrivals.

\[
\lambda(t)=
\mu+\sum_{t_i<t}lpha e^{-eta(t-t_i)}
\]

## 📄 Academic research

Hawkes-process limit-order-book research models clustering of order arrivals and cancellations.

## 🤖 Hamare algo mein relevance

Research-level tool for:

- event clustering,
- liquidity stress,
- burst detection,
- regime changes.

## ⚠️ Audit points

- Check stationarity.
- Fit parameters out-of-sample.
- Test whether it adds information beyond simpler intensity features.

---

# 8. PRICE DISCOVERY

## Concept

When multiple venues/instruments represent the same economic asset, price discovery asks which market incorporates information first.

## 📚 Book

Hasbrouck — *Empirical Market Microstructure*

## 📄 Academic methods

- Hasbrouck Information Share
- Gonzalo–Granger Component Share
- Lead-lag analysis

## 🧮 Mathematical concept

For related prices:

\[
P_{A,t}-P_{B,t}pprox stationary
\]

The common stochastic trend represents the permanent/equilibrium component.

## 🤖 Hamare algo mein relevance

Delta vs Deribit and spot/perp leadership should be measured rather than assumed.

## ⚠️ Audit points

- Synchronize timestamps correctly.
- Account for asynchronous observations.
- Do not infer leadership from simple correlation.
- Re-estimate across regimes.

---

# 9. ASYNCHRONOUS DATA & HAYASHI-YOSHIDA

## Concept

Different venues do not print at identical timestamps. Naive synchronization can create artificial correlation and false lead-lag.

Hayashi-Yoshida methodology is designed for covariance under asynchronous sampling.

## 🤖 Hamare algo mein relevance

Important for:

- Delta vs Deribit,
- spot vs perpetual,
- options vs underlying.

## ⚠️ Audit points

Preserve:

- exchange timestamp,
- local receive timestamp,
- sequence number where available.

Do not silently forward-fill market data for causal inference.

---

# PART II — CRYPTO DERIVATIVES

# 10. PERPETUAL FUTURES

## Concept

Perpetual contracts have no conventional expiry. Funding and reference-price mechanisms connect contract economics to the underlying.

## 📄 Academic research

Recent perpetual-futures research covers funding, leverage, basis, liquidation, market quality and price discovery.

## 🧮 Mathematical concept

\[
Basis_t=P_t^{futures}-P_t^{spot}
\]

\[
Basis\%_t=
rac{P_t^{futures}-P_t^{spot}}
{P_t^{spot}}
\]

## 🤖 Hamare algo mein relevance

Perpetual pricing is central to the Delta execution side.

## ⚠️ Audit points

- Verify contract specification.
- Verify funding interval/methodology.
- Do not confuse mark/index price with last trade.

---

# 11. FUNDING RATE

## Concept

Funding transfers value between long and short perpetual positions according to the venue mechanism.

## 🧮 Mathematical concept

Simplified cash flow:

\[
FundingCashflow
pprox
PositionNotional	imes FundingRate
\]

Exact implementation is exchange-specific.

## 🤖 Hamare algo mein relevance

Funding is positioning/carry information, not a standalone directional signal.

## ⚠️ Audit points

Never hard-code:

```text
High positive funding = short
High negative funding = long
```

Combine funding with price, OI, basis, liquidation and flow.

---

# 12. OPEN INTEREST — OI

## Concept

Open interest represents outstanding derivatives contracts according to venue accounting.

\[
\Delta OI_t=OI_t-OI_{t-1}
\]

Useful interpretive matrix:

| Price | OI | Possible interpretation |
|---|---|---|
| ↑ | ↑ | New positioning / participation |
| ↑ | ↓ | Short covering / reduction |
| ↓ | ↑ | New short positioning / leverage build |
| ↓ | ↓ | Long liquidation / reduction |

These are hypotheses, not deterministic labels.

## 🤖 Hamare algo mein relevance

OI is a positioning feature.

## ⚠️ Audit points

- Confirm units.
- Confirm contract type.
- Confirm coin vs USD notional.
- Account for contract lifecycle.
- Do not infer trader intent directly.

---

# 13. BASIS

## Concept

Basis measures futures/perpetual price relative to spot/reference price.

## 🔗 Official source

CME Group cryptocurrency basis resources.

## 🧮 Mathematical concept

\[
Basis=F-S
\]

For dated futures:

\[
Basis_{ann}pprox
rac{F-S}{S}	imesrac{365}{T}
\]

For perpetuals, use the venue-specific funding/carry framework.

## 🤖 Hamare algo mein relevance

Basis helps identify leverage pressure, carry and cross-venue dislocation.

## ⚠️ Audit points

- Use a consistent reference price.
- Normalize by price.
- Distinguish theoretical from executable basis.

---

# 14. LIQUIDATION CASCADES

## Concept

Forced position closures can create feedback:

```text
Price move
→ margin stress
→ forced liquidation
→ market orders
→ liquidity consumption
→ further price move
```

## 📄 Academic research

Recent crypto-perpetual research studies liquidation-tail risk, funding effects and executable depth.

## 🤖 Hamare algo mein relevance

Liquidation data is a regime/context feature.

## ⚠️ Audit points

- Liquidation feeds can be incomplete.
- Liquidation does not imply reversal.
- Distinguish liquidation from ordinary aggressive volume.
- Model executable depth during stress.

---

# PART III — OPTIONS & DEALER POSITIONING

# 15. BLACK-SCHOLES / BLACK-76

## Concept

Options Greeks require a coherent pricing model and parameter convention.

Black-Scholes:

\[
C=S N(d_1)-Ke^{-rT}N(d_2)
\]

\[
d_1=
rac{\ln(S/K)+(r+\sigma^2/2)T}
{\sigma\sqrt{T}}
\]

Black-76 for options on forwards/futures:

\[
C=e^{-rT}[FN(d_1)-KN(d_2)]
\]

## 📚 Books

- John Hull — *Options, Futures, and Other Derivatives*
- Sheldon Natenberg — *Option Volatility & Pricing*

## 🤖 Hamare algo mein relevance

Deribit analytics require internally consistent:

- underlying,
- strike,
- expiry,
- IV,
- discount convention,
- multiplier.

## ⚠️ Audit points

- Reject invalid IV.
- Reject stale contracts.
- Detect duplicates.
- Validate expiry and multiplier.
- Never mix model conventions silently.

---

# 16. OPTIONS GREEKS

## Mathematical definitions

Delta:

\[
\Delta=rac{\partial V}{\partial S}
\]

Gamma:

\[
\Gamma=rac{\partial^2V}{\partial S^2}
\]

Vega:

\[
Vega=rac{\partial V}{\partial\sigma}
\]

Theta:

\[
\Theta=rac{\partial V}{\partial t}
\]

## 📚 Books

- Hull
- Natenberg

## 🤖 Hamare algo mein relevance

Greeks feed dealer-positioning analytics.

## ⚠️ Audit points

- Cross-check vendor Greeks.
- Record units.
- Verify gamma scaling.
- Verify vega convention.

---

# 17. GEX — GAMMA EXPOSURE

## Concept

A generic contract-level structure is:

\[
GEX_i
\propto
PositionSign_i
	imes OI_i
	imes Multiplier_i
	imes \Gamma_i
	imes S^2
\]

Exact normalization must be documented.

## 📄 Research

Recent reproducibility work emphasizes that gamma itself does **not** contain a universal dealer-position sign. Dealer GEX requires a position/sign assumption plus OI, multiplier and normalization.

## 🧮 Critical distinction

```text
Black-76 Gamma
≠
Dealer GEX
```

Gamma is a model sensitivity. GEX additionally requires an interpretation of positions.

## 🤖 Hamare algo mein relevance

GEX is a Deribit context/cross-check feature.

## ⚠️ Audit points

1. Duplicate contracts
2. Stale OI
3. Wrong multiplier
4. Wrong underlying
5. Wrong expiry
6. Wrong call/put sign
7. Wrong unit normalization
8. Wrong gamma calculation
9. Wrong aggregation
10. Gamma-flip root failure
11. Treating GEX as ground truth

Store the exact GEX convention in metadata.

---

# 18. GAMMA FLIP

## Concept

Gamma flip is a price where modeled aggregate GEX changes sign:

\[
GEX(S^*)=0
\]

## 🤖 Hamare algo mein relevance

Potential regime/location context.

## ⚠️ Audit points

- Multiple roots may exist.
- No root may exist in the search interval.
- Root depends on IV and positioning assumptions.
- Recompute from a consistent chain.
- Do not automatically call it support/resistance.

---

# 19. VANNA

## Concept

\[
Vanna=
rac{\partial\Delta}{\partial\sigma}
=
rac{\partial Vega}{\partial S}
\]

## 📚 Books

Hull and Natenberg for Greek foundations.

## 🧮 Mathematical concept

Mixed partial derivative:

\[
rac{\partial^2V}{\partial S\partial\sigma}
\]

## 🤖 Hamare algo mein relevance

Useful for understanding how volatility changes can alter delta-hedging pressure.

## ⚠️ Audit points

- Verify definition and units.
- Check whether value is per volatility point or unit volatility.
- Independently test sample contracts.

---

# 20. CHARM

## Concept

Charm measures time decay of delta:

\[
Charmpproxrac{\partial\Delta}{\partial t}
\]

Conventions differ.

## 🤖 Hamare algo mein relevance

Useful for expiry/time-decay positioning context.

## ⚠️ Audit points

- Sign convention.
- Time convention.
- Annualization.
- Near-expiry numerical behavior.

---

# 21. VOLATILITY SURFACE

## Concept

\[
\sigma_{IV}=\sigma(K,T)
\]

Important dimensions:

- strike/moneyness,
- expiry,
- skew,
- smile,
- term structure,
- surface dynamics.

## 📚 Books

- Jim Gatheral — *The Volatility Surface*
- Sheldon Natenberg — *Option Volatility & Pricing*

## 🤖 Hamare algo mein relevance

IV should be treated as a structured surface, not one scalar.

## ⚠️ Audit points

- Sparse strikes
- Bad quotes
- Expired contracts
- Cross-expiry discontinuities
- Synthetic IV must be explicitly tagged

---

# 22. MAX PAIN

## Concept

A generic formulation is:

\[
MP=
rg\min_S
\sum_i OI_i\cdot Payoff_i(S)
\]

## 🤖 Hamare algo mein relevance

At most a contextual expiry feature.

## ⚠️ Audit points

- Not a guaranteed expiry target.
- OI does not reveal dealer direction.
- OI can be stale.
- Multiplier matters.
- Treat as weak context, not a directional trigger.

---

# PART IV — LIQUIDITY, IMPACT & EXECUTION

# 23. KYLE'S LAMBDA / PRICE IMPACT

## Concept

\[
\Delta P_t=\lambda Q_t+\epsilon_t
\]

## 🧮 Mathematical concept

Simple estimator:

\[
\hat{\lambda}=
rac{Cov(\Delta P,Q)}
{Var(Q)}
\]

## 🤖 Hamare algo mein relevance

Useful for estimating whether expected price impact is compatible with order size.

## ⚠️ Audit points

- Estimate by regime.
- Impact is nonlinear.
- Separate temporary and permanent impact.
- Do not use one global lambda blindly.

---

# 24. SQUARE-ROOT MARKET IMPACT

## Concept

A broad empirical form is:

\[
Impact(Q)\propto
\sigma
\left(rac{Q}{V}ight)^lpha
\]

with \(lpha\) often near \(1/2\) in broad formulations.

## 🤖 Hamare algo mein relevance

Sanity check against unrealistically low slippage assumptions.

## ⚠️ Audit points

- Exponent is not universal.
- Crypto venues differ.
- Calibrate using actual fills.

---

# 25. IMPLEMENTATION SHORTFALL

## Concept

Measures economic execution cost between a decision benchmark and realized execution.

Components can include:

- delay,
- spread,
- market impact,
- opportunity cost,
- fees.

## 🤖 Hamare algo mein relevance

Execution quality should be evaluated by economic shortfall, not simply whether an order filled.

## ⚠️ Audit points

- Benchmark must be timestamped.
- Include partial fills.
- Include cancellations/rejections.
- Include latency.

---

# 26. ALMGREN–CHRISS EXECUTION

## Concept

Optimal execution balances market impact and price risk.

\[
\min E[Cost]+\lambda Var(Cost)
\]

## 📄 Academic research

Almgren–Chriss optimal execution framework and later extensions.

## 🤖 Hamare algo mein relevance

Useful for future execution optimization.

## ⚠️ Audit points

- Calibrate parameters.
- Account for time-varying volume and volatility.
- Do not assume continuous liquidity.
- Include venue constraints.

---

# 27. EXECUTION METHODS

## Market

High fill probability, but potentially higher impact/adverse selection.

## Limit

Lower immediate execution cost but uncertain fill.

## IOC / FOK

Useful for controlled execution; venue semantics must be verified.

## Post-only

Protects maker intent but may increase opportunity cost.

## TWAP

\[
Q_tpproxrac{Q_{total}}{N}
\]

## VWAP

Tracks a volume profile.

## POV

\[
Participation=
rac{OurVolume}{MarketVolume}
\]

## 🤖 Hamare algo mein relevance

Execution gate should consider:

- spread,
- depth,
- volatility,
- urgency,
- alpha decay,
- queue position.

## ⚠️ Audit points

An order submission is not a fill.

---

# PART V — RISK MANAGEMENT

# 28. POSITION SIZING

## Mathematical concept

\[
Size=
rac{RiskBudget}
{StopDistance	imes ValuePerUnit}
\]

Sizing should depend on:

- equity,
- risk budget,
- stop distance,
- volatility,
- liquidity,
- correlation,
- expected edge.

## 🤖 Hamare algo mein relevance

V3.3 risk gates enforce configured risk limits and data-driven stop/target logic.

## ⚠️ Audit points

- No arbitrary fixed stop risk.
- Respect liquidity.
- Enforce daily loss limit independently.
- Enforce max position count.

---

# 29. EXPECTED VALUE

\[
EV=
P(win)\cdot AvgWin
-
P(loss)\cdot AvgLoss
-
Costs
\]

## 🤖 Hamare algo mein relevance

Conditional expected value is more meaningful than signal count.

## ⚠️ Audit points

- Estimate probabilities out-of-sample.
- Include costs and tail losses.
- Avoid selection bias.

---

# 30. KELLY / FRACTIONAL KELLY

For a simplified binary gamble:

\[
f^*=rac{bp-q}{b}
\]

where \(b\) is net odds and \(q=1-p\).

## 🤖 Hamare algo mein relevance

Theoretical sizing framework only.

## ⚠️ Audit points

Full Kelly is highly sensitive to estimation error; it should not automatically control production size.

---

# 31. STOP / TARGET DESIGN

## Mathematical concept

Volatility stop:

\[
StopDistance=k\sigma
\]

or:

\[
StopDistance=k\cdot ATR
\]

## 🤖 Hamare algo mein relevance

V3.3 supports price-action or ATR-based stop logic.

## ⚠️ Audit points

- Do not choose stop merely to create desired RR.
- Measure MAE/MFE.
- Include slippage.
- Test stop-out behavior by regime.

---

# PART VI — BACKTESTING & STATISTICAL VALIDATION

# 32. EVENT-DRIVEN BACKTESTING

A realistic backtest reconstructs what was knowable at each event:

```text
timestamp
data arrival
feature state
signal state
order decision
order submission
exchange response
fill
fee
position
exit
```

## ⚠️ Audit points

- No future information.
- No future candle high/low at entry.
- No hindsight option chain.
- No future funding/OI.
- No hidden survivorship bias.

---

# 33. WALK-FORWARD VALIDATION

```text
Train → Test
Train → Test
Train → Test
```

## 🤖 Hamare algo mein relevance

Required before promotion of a research feature.

## ⚠️ Audit points

- Chronological ordering.
- Realistic refit schedule.
- No random split for temporal labels.

---

# 34. PURGED CROSS-VALIDATION + EMBARGO

## Concept

When labels overlap in time, ordinary K-fold can leak information.

Purging removes training samples whose label windows overlap the test interval. Embargo adds a gap after the test interval.

## 🧮 Mathematical concept

For label interval:

\[
[t_i,t_i^{end}]
\]

remove training sample \(i\) if its information/label interval overlaps the test interval.

## 🤖 Hamare algo mein relevance

Mandatory for ML experiments with overlapping forward horizons.

## ⚠️ Audit points

- Unit-test no-overlap.
- Verify purge.
- Verify embargo.
- Audit feature construction separately.

---

# 35. PROBABILITY OF BACKTEST OVERFITTING — PBO

## Concept

PBO estimates how likely it is that a selected historical backtest is overfit.

## 📄 Research

Bailey, Borwein, López de Prado & Zhu — *The Probability of Backtest Overfitting*.

## 🤖 Hamare algo mein relevance

Especially important when many thresholds, features, horizons and variants have been tested.

## ⚠️ Audit points

More research variants means more multiple-testing risk.

---

# 36. DEFLATED SHARPE RATIO

## Concept

Sharpe can be inflated by multiple testing, non-normality and selection.

The Deflated Sharpe Ratio adjusts interpretation for these effects.

## 📄 Research

Bailey & López de Prado — Deflated Sharpe Ratio.

## 🤖 Hamare algo mein relevance

Useful when comparing many candidate strategies.

## ⚠️ Audit points

Never present the maximum historical Sharpe as proof of edge.

---

# 37. TRIPLE-BARRIER LABELING

## Concept

A sample terminates at:

- upper profit barrier,
- lower loss barrier,
- time barrier.

\[
	au=
\min(	au_{upper},	au_{lower},	au_{time})
\]

## 🤖 Hamare algo mein relevance

Useful for supervised learning and meta-labeling research.

## ⚠️ Audit points

- Barrier inputs must be known at event time.
- No future volatility estimate.
- Horizon must be explicit.

---

# PART VII — MACHINE LEARNING

# 38. ML PHILOSOPHY

ML should learn conditional relationships that are difficult to encode manually. It should not replace market mechanics.

Research roles:

```text
Model 1 — Regime classifier
Model 2 — Conditional edge / return model
Model 3 — Meta-label / trade-quality model
Model 4 — Execution model
Model 5 — Data-quality / anomaly model
```

These are research roles, not a requirement that all five must be deployed.

## 📚 Books

- Marcos López de Prado — *Advances in Financial Machine Learning*
- Hastie, Tibshirani & Friedman — *The Elements of Statistical Learning*

## 🤖 Hamare algo mein relevance

ML comes after data quality, feature definitions and causal validation.

## ⚠️ Audit points

- ML cannot bypass kill switches.
- ML cannot bypass risk limits.
- ML cannot create hidden execution logic.
- Compare against simple baselines.

---

# 39. LOGISTIC REGRESSION

\[
P(Y=1|X)=
rac{1}{1+e^{-(eta_0+eta^TX)}}
\]

## 🤖 Hamare algo mein relevance

Strong baseline for:

- probability of favorable move,
- trade quality,
- regime classification.

## ⚠️ Audit points

- Check calibration.
- Check coefficient stability.
- Compare against naive baseline.

---

# 40. GRADIENT BOOSTING

\[
F_M(x)=F_0(x)+\sum_{m=1}^M\eta h_m(x)
\]

## 🤖 Hamare algo mein relevance

Useful for nonlinear feature interactions.

## ⚠️ Audit points

- Hyperparameter search can overfit.
- Feature importance can be unstable.
- Use chronological/purged validation.

---

# 41. DEEPLOB / DEEP ORDER-FLOW MODELS

## 📄 Academic research

DeepLOB and Deep Order Flow Imbalance demonstrate deep-learning approaches for limit-order-book and order-flow forecasting.

## 🤖 Hamare algo mein relevance

Research candidate only if sufficiently granular order-book/event data is available.

## ⚠️ Audit points

- Large data requirement.
- Exchange-specific behavior.
- Inference latency.
- Out-of-sample degradation.

---

# 42. PROBABILITY CALIBRATION

A model can rank outcomes well while producing poor probabilities.

Brier score:

\[
BS=rac{1}{N}\sum_i(p_i-y_i)^2
\]

Important tools:

- Brier score
- Log loss
- Reliability curve
- Calibration error

## 🤖 Hamare algo mein relevance

Critical if probability affects trade admission or risk sizing.

## ⚠️ Audit points

- Calibrate without touching final test data.
- Monitor calibration drift.

---

# 43. CONCEPT DRIFT

Relationships can change:

\[
P(X)
\]

and/or

\[
P(Y|X)
\]

## 🤖 Hamare algo mein relevance

Crypto structure changes with:

- venue competition,
- fee schedules,
- leverage,
- participant mix,
- liquidity,
- products,
- macro environment.

## ⚠️ Audit points

Monitor:

- feature distributions,
- residuals,
- calibration,
- realized edge,
- tail losses.

Do not silently retrain.

---

# PART VIII — DATA ENGINEERING & DATA QUALITY

# 44. EVENT TIME VS RECEIVE TIME

Maintain:

```text
exchange_timestamp
local_receive_timestamp
```

## 🤖 Hamare algo mein relevance

Critical for lead-lag, latency and execution.

## ⚠️ Audit points

Never overwrite exchange time with local time.

---

# 45. SEQUENCE NUMBERS

Incremental feeds may provide sequence information.

## 🤖 Hamare algo mein relevance

Sequence gaps can indicate missing market data.

## ⚠️ Audit points

A gap should trigger recovery/resync/degradation—not silent continuation.

---

# 46. DATA FRESHNESS KILL SWITCH

\[
Age_t=Now_t-LastUpdate_t
\]

If:

\[
Age_t>TTL
\]

the input is stale.

## 🤖 Hamare algo mein relevance

A stale Delta primary input can force:

```text
NO_TRADE
```

## ⚠️ Audit points

- Explicit TTL.
- Clock synchronization.
- Stale options cannot influence live scoring.
- Recovery must be observable.

---

# 47. OPTIONS CHAIN INTEGRITY

For each contract validate:

- instrument ID
- underlying
- strike
- expiry
- call/put
- multiplier
- IV
- Greeks
- OI
- volume
- timestamp

Reject/deweight:

- duplicate contracts,
- invalid IV,
- missing Greeks,
- stale quotes,
- expired contracts,
- impossible strikes,
- inconsistent multipliers.

---

# 48. DATA QUALITY AS A FIRST-CLASS STATE

Possible state:

```text
DATA_OK
DATA_DEGRADED
DATA_STALE
DATA_INVALID
NO_TRADE
```

## 🤖 Hamare algo mein relevance

Data quality belongs above signal generation.

## ⚠️ Audit points

A high-confidence signal with invalid data must still become:

```text
NO_TRADE
```

---

# PART IX — EXCHANGE INTEGRATION

# 49. DELTA EXCHANGE

## 🔗 Official source

Delta Exchange API documentation.

## 🤖 Hamare algo mein relevance

Primary:

- market data,
- configured spot/perpetual inputs,
- CVD/order flow,
- liquidity,
- execution.

## ⚠️ Audit points

- Endpoint/version.
- Symbol naming.
- Contract multiplier.
- Order semantics.
- Timestamp semantics.
- Rate limits.
- Error handling.

---

# 50. DERIBIT

## 🔗 Official source

Deribit API documentation.

## 🤖 Hamare algo mein relevance

Options analytics:

- option chain,
- IV,
- Greeks,
- OI,
- GEX,
- Vanna,
- Charm,
- gamma flip,
- max pain.

No Deribit execution in this architecture.

## ⚠️ Audit points

- Instrument lifecycle.
- Expiry.
- Duplicate instruments.
- Stale Greeks/OI.
- Multiplier.
- Index/reference price.
- Discount assumptions.

---

# PART X — LOCATION & DECISION ENGINE

# 51. LOCATION ENGINE

## Concept

Core states:

```text
DISCOUNT
EQUILIBRIUM
PREMIUM
NO_TRADE
```

Location should be based on market structure/liquidity/order flow—not an arbitrary oscillator.

## 🤖 Hamare algo mein relevance

Core V3.3 objective.

Potential inputs:

- liquidity zones,
- order-flow imbalance,
- absorption,
- CVD,
- basis,
- OI,
- volatility,
- options context,
- regime.

## ⚠️ Audit points

- Define each state mathematically.
- Avoid circular definitions.
- Signal direction must not define location.
- NO_TRADE must be a legitimate output.

---

# 52. INSTITUTIONAL SCORING

Conceptual architecture:

```text
FLOW
POSITIONING
LIQUIDITY
VOLATILITY
OPTIONS
REGIME
CROSS-MARKET
DATA QUALITY
        ↓
Conditional score
        ↓
Location
        ↓
Risk gate
        ↓
Execution gate
```

Generic score:

\[
Score_t=\sum_iw_if_i(X_t)
\]

Weights must be empirically validated.

## 🤖 Hamare algo mein relevance

`InstitutionalScorer` is the central aggregation layer.

## ⚠️ Audit points

- Feature double-counting.
- Correlated features.
- Weight stability.
- Score monotonicity.
- Threshold optimization leakage.
- Explain every NO_TRADE.

---

# 53. NO-TRADE AS A FIRST-CLASS STATE

Valid outputs include:

```text
TRADE
NO_TRADE
```

Reasons:

- stale data,
- invalid options,
- insufficient edge,
- excessive spread,
- excessive volatility,
- poor liquidity,
- conflicting evidence,
- insufficient expected value,
- execution risk.

## 🤖 Hamare algo mein relevance

One of the most important V3.3 safety concepts.

Audit both:

```text
Why did we trade?
Why did we NOT trade?
```

---

# PART XI — COMMON BAD ASSUMPTIONS

# 54. HIGH FUNDING = SHORT

Not universally valid.

Funding is positioning/carry information.

# 55. HIGH OI = BULLISH

False. OI measures outstanding contracts, not direction.

# 56. POSITIVE CVD = PRICE MUST RISE

False. Aggressive flow can be absorbed.

# 57. BID WALL = SUPPORT

False. Displayed liquidity can cancel.

# 58. LIQUIDATION = REVERSAL

False. Liquidations can accelerate a move.

# 59. GAMMA FLIP = SUPPORT/RESISTANCE

False. It is model-dependent positioning context.

# 60. MAX PAIN = EXPIRY TARGET

False. It is an OI/payoff calculation under assumptions.

# 61. FUTURES ALWAYS LEAD SPOT

False. Leadership is regime/venue dependent.

# 62. HIGH BACKTEST SHARPE = EDGE

False. Multiple testing and overfitting can produce high historical Sharpe.

# 63. MORE FEATURES = BETTER

False. Correlated features can add complexity without information.

# 64. DEEP LEARNING = INSTITUTIONAL

False. A simple robust model can be more valuable than an overfit deep model.

---

# PART XII — HERMES AGENT EXCLUSION

# 65. HERMES AGENT — NOT USED

This architecture **does not use Hermes Agent**.

It is not:

- the live trading brain,
- a signal generator,
- an execution controller,
- a replacement for `InstitutionalScorer`,
- a replacement for risk gates,
- a replacement for execution gates.

AI may assist with:

- code auditing,
- research,
- log analysis,
- anomaly investigation,
- paper-trade review,
- documentation.

The live system remains deterministic, observable and governed by explicit rules/models.

---

# PART XIII — MASTER AUDIT FRAMEWORK

# 66. FEATURE PROMOTION GATE

A feature moves from research toward production only if:

```text
1. Definition is unambiguous
2. Data source is authoritative
3. Timestamp semantics are known
4. Units are known
5. Missing-data behavior is defined
6. Leakage audit passes
7. Out-of-sample relationship survives
8. Incremental information is demonstrated
9. Costs are included
10. Execution feasibility is demonstrated
11. Regime robustness is tested
12. Production failure behavior is defined
13. Monitoring is implemented
14. Rollback/deweighting is possible
```

---

# 67. MATHEMATICAL AUDIT CHECKLIST

```text
[ ] Formula
[ ] Variable definitions
[ ] Units
[ ] Scaling
[ ] Sign convention
[ ] Time convention
[ ] Sampling frequency
[ ] Missing-data behavior
[ ] Numerical stability
[ ] Edge cases
[ ] Reference implementation
[ ] Test vectors
```

---

# 68. OPTIONS AUDIT CHECKLIST

```text
[ ] Underlying
[ ] Strike
[ ] Expiry
[ ] Call/put
[ ] Multiplier
[ ] IV
[ ] Delta
[ ] Gamma
[ ] Vega
[ ] Theta
[ ] Vanna
[ ] Charm
[ ] OI
[ ] Volume
[ ] Timestamp
[ ] Duplicate detection
[ ] Stale detection
[ ] GEX sign convention
[ ] GEX normalization
[ ] Gamma-flip method
[ ] Max-pain definition
```

---

# 69. BACKTEST AUDIT CHECKLIST

```text
[ ] Event-time causality
[ ] No look-ahead
[ ] No survivorship bias
[ ] Fees
[ ] Spread
[ ] Slippage
[ ] Market impact
[ ] Latency
[ ] Partial fills
[ ] Rejections
[ ] Funding
[ ] Liquidation
[ ] Downtime
[ ] Contract lifecycle
[ ] Walk-forward
[ ] Purging
[ ] Embargo
[ ] Multiple-testing adjustment
[ ] PBO / DSR where appropriate
```

---

# 70. PRODUCTION AUDIT CHECKLIST

```text
[ ] API health
[ ] WebSocket health
[ ] Timestamp health
[ ] Sequence health
[ ] Data freshness
[ ] Symbol validation
[ ] Position reconciliation
[ ] Order reconciliation
[ ] Fill reconciliation
[ ] Fee reconciliation
[ ] PnL reconciliation
[ ] Risk limit enforcement
[ ] Daily loss limit
[ ] Kill switch
[ ] NO_TRADE reason
[ ] Structured logs
[ ] Lifecycle journal
[ ] Recovery behavior
```

---

# PART XIV — RESEARCH PRIORITY

## Tier 1 — Must be correct first

1. Data integrity
2. Timestamp/sequence integrity
3. CVD correctness
4. Order-book correctness
5. OI correctness
6. Funding/basis correctness
7. Options chain integrity
8. GEX/Vanna/Charm unit/sign correctness
9. Risk sizing
10. Execution/fill accounting
11. Backtest causality

## Tier 2 — Edge research

1. OFI
2. Absorption
3. Replenishment
4. Cross-venue lead-lag
5. Liquidity regimes
6. Market impact
7. Conditional expected return

## Tier 3 — ML research

1. Logistic baseline
2. Gradient boosting
3. Calibration
4. Purged CV
5. Meta-labeling
6. Concept drift
7. DeepLOB/deep order-flow models

## Tier 4 — Advanced research

1. Hawkes processes
2. Advanced execution optimization
3. Dynamic volatility surface models
4. Advanced dealer-positioning inference
5. Multi-venue price discovery

---

# PART XV — V3.3 AUDIT MAP

| Component | Primary evidence | Priority |
|---|---|---|
| Delta market data | Exchange feed/API | Critical |
| Delta execution | Exchange order API | Critical |
| CVD | Trade feed + aggressor classification | Critical |
| Order book | L2/L3 feed semantics | Critical |
| OI | Exchange derivatives data | High |
| Funding | Exchange methodology | High |
| Basis | Synchronized spot/perp prices | High |
| Deribit option chain | Deribit API | Critical |
| IV | Quote/model | Critical |
| Greeks | Vendor/model cross-check | Critical |
| GEX | Greeks + OI + sign convention | Critical |
| Vanna | Greek convention | High |
| Charm | Greek convention | High |
| Gamma flip | GEX root method | High |
| Max pain | OI/payoff model | Medium |
| Location engine | Liquidity + flow + regime | Critical |
| InstitutionalScorer | Feature aggregation | Critical |
| Risk engine | Risk budget / stop | Critical |
| Execution gate | Spread/depth/impact | Critical |
| NO_TRADE | Data + EV + execution state | Critical |
| Paper journal | Lifecycle evidence | Critical |
| ML | Research until validated | High |

---

# PART XVI — FINAL RESEARCH CONSTITUTION

## Rule 1
**No feature gets promoted because it sounds institutional.**

## Rule 2
**No calculation is trusted until its units, sign convention and data semantics are verified.**

## Rule 3
**No backtest is trusted until causality and execution realism are verified.**

## Rule 4
**No ML model is trusted until it beats a simple baseline out-of-sample.**

## Rule 5
**No probability is used for sizing until calibration is verified.**

## Rule 6
**No options positioning metric is treated as ground truth when its position sign is inferred.**

## Rule 7
**No single input can override data-quality gates.**

## Rule 8
**NO_TRADE is a valid and often correct decision.**

## Rule 9
**AI assists research and auditing; explicit production controls govern trading.**

## Rule 10
**The objective is robust positive expected net economic value under realistic execution and risk constraints.**

---

# VERIFIED / PRIORITY SOURCE LIBRARY

## Market microstructure

- Larry Harris — Trading and Exchanges  
  https://academic.oup.com/book/52292

- Joel Hasbrouck — Empirical Market Microstructure  
  https://academic.oup.com/book/52241

- Deep Order Flow Imbalance  
  https://onlinelibrary.wiley.com/doi/full/10.1111/mafi.12413

- DeepLOB  
  https://arxiv.org/abs/1808.03668

- Multi-Level Order Flow Imbalance  
  https://arxiv.org/abs/1907.06230

- Hawkes-driven limit-order-book research  
  https://arxiv.org/abs/1709.01292

## Backtesting / ML

- Probability of Backtest Overfitting  
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2326253

- Deflated Sharpe Ratio  
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2460551

## Crypto derivatives

- CME Cryptocurrency Basis Watch  
  https://www.cmegroup.com/markets/cryptocurrencies/cryptocurrency-basis-watch-and-implied-rate-tool

- Deribit API  
  https://docs.deribit.com/

- Delta Exchange API  
  https://docs.delta.exchange/

- CCXT Manual  
  https://github.com/ccxt/ccxt/wiki/Manual

## Recent GEX research

- Reproducible/auditable GEX sign framework  
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7131778

- GEX methodology including Black-76, zero-gamma and Vanna/Charm overlays  
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7098358

- Participation-calibrated GEX research  
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7295618

## Recent perpetual-futures research

- Systematic review of cryptocurrency perpetual futures  
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6639558

- Perpetual-futures pricing / no-arbitrage research  
  https://onlinelibrary.wiley.com/doi/10.1111/mafi.70018

- Liquidation-tail-risk research  
  https://www.mdpi.com/2571-9394/8/5/76

---

# DOCUMENT STATUS

**Architecture:** InstitutionalScorer + Risk Gates + Execution Gates  
**Primary execution venue:** Delta Exchange  
**Options analytics:** Deribit  
**Live LLM trading:** No  
**Hermes Agent:** Explicitly excluded  
**Primary principle:** Data → Evidence → Conditional Edge → Risk → Execution → Audit

> **Final implementation rule:** A feature is valuable only when its information content, causality, robustness, economic value, execution feasibility and production reliability are demonstrated.
