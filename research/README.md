# V3.2 — Institutional Quant Research Source Map

## Purpose
Build a verified institutional-grade research library for the V3.2 crypto algo.

Use this research map as the reference structure for future work in:
- microstructure
- derivatives
- execution
- risk
- validation
- machine learning
- stop/exit logic
- production architecture

## Source Priority
For every topic, prefer sources in this order:

1. Original peer-reviewed / working research paper
2. Official exchange / API documentation
3. Recognized quantitative finance textbook
4. Production-grade open-source implementation
5. Secondary blogs/videos only for explanation, never as mathematical authority

## Mandatory Research Rules
For every future feature or model, record:

- Source title
- Author / organization
- Exact formula
- Variable definitions
- Assumptions
- Sign convention
- Sampling requirements
- Required raw data
- Edge cases
- Limitations
- V3.2 data mapping
- Whether implementation is exact or only a proxy
- Validation status

Do NOT treat a heuristic proxy as equivalent to the original metric.

All new research features must remain SHADOW / RESEARCH only until they pass out-of-sample validation.

---

# 1. Market Microstructure

Topics:
- Order Flow Imbalance (OFI)
- Queue Imbalance
- Order Book Imbalance
- Market Impact
- Adverse Selection
- Liquidity Depletion
- Liquidity Replenishment
- Order-book Resiliency
- Spoofing / Fleeting Liquidity detection concepts
- Microprice
- Spread dynamics
- Depth-weighted imbalance
- Queue-position effects

Preferred research examples:
- Cont / Kukanov / Stoikov
- Larry Harris
- exchange-specific order-book documentation

V3.2 relevance:
- Phase 1B L2 features
- early-move detection
- liquidity-wall analysis
- execution quality

---

# 2. Trade Flow / Toxic Flow

Topics:
- CVD / signed trade flow
- CVD slope
- CVD acceleration
- Trade intensity
- Tape velocity
- Aggressor imbalance
- Large-print detection
- Order-flow persistence
- Toxic flow
- VPIN
- Buy/sell pressure asymmetry

Preferred research examples:
- Easley / López de Prado / O'Hara
- original order-flow literature

V3.2 relevance:
- fast BTC/ETH move detection
- Phase 1B flow features
- false-breakout filtering
- adverse-flow exits

---

# 3. Futures / Perpetual Microstructure

Topics:
- Funding rate
- Funding velocity / change
- Open Interest
- OI velocity / acceleration
- Spot-perp basis
- Basis velocity
- Mark Price vs Index Price
- Liquidation mechanics
- Liquidation cascades
- Cross-exchange lead/lag
- Crowded-long / crowded-short interpretation
- Perpetual pricing / arbitrage mechanics

Preferred sources:
- original perpetual-futures research
- official Delta / Deribit / Binance documentation

V3.2 relevance:
- funding/OI scoring
- squeeze detection
- liquidation intelligence
- cross-exchange confirmation

---

# 4. Options / Dealer Positioning

Topics:
- Black-76
- Implied Volatility
- Delta
- Gamma
- Vega
- Theta
- Vanna
- Charm
- Gamma Exposure (GEX)
- Gamma Flip / Zero Gamma
- Dealer positioning
- IV smile / skew
- 25-delta risk reversal
- Term structure
- Call/put flow
- Open-interest concentration
- Strike clustering
- Expiry effects
- Volatility surface
- Options-flow interpretation

Preferred sources:
- official Deribit documentation
- original options pricing / Greeks literature
- institutional options research

V3.2 relevance:
- existing GEX/Vanna/Charm
- Phase 4 options surface
- options confirmation
- futures/options joint state

---

# 5. Execution & Market Impact

Topics:
- Implementation Shortfall
- Slippage
- Market Impact
- Almgren-Chriss
- Maker vs Taker execution
- Fill probability
- Queue position
- Spread crossing
- Partial fills
- Execution latency
- Order cancellation logic
- Adverse selection after fill
- Liquidity-aware order sizing
- Fee-aware execution

Preferred sources:
- Almgren-Chriss
- Larry Harris
- production engines such as NautilusTrader / QuantConnect LEAN

V3.2 relevance:
- execution quality
- net edge after costs
- order-type selection
- real expected-value gate

---

# 6. Risk & Position Sizing

Topics:
- Volatility targeting
- Fractional Kelly
- Conviction-based sizing
- Liquidity-aware sizing
- Exposure limits
- Net-delta limits
- Correlation risk
- Drawdown controls
- Daily-loss controls
- Tail risk
- Risk-of-ruin
- Portfolio concentration
- Cross-asset BTC/ETH correlation
- Leverage constraints

V3.2 relevance:
- risk manager
- sizing refinement
- pre-LIVE controls

---

# 7. Statistical Validation

Topics:
- Walk-forward validation
- Purging
- Embargo
- Combinatorial Purged Cross-Validation (CPCV)
- Newey-West / HAC
- Block bootstrap
- Serial-correlation-aware statistics
- Multiple-testing correction
- Deflated Sharpe Ratio
- Probability of Backtest Overfitting
- Information Coefficient (IC)
- Rank IC
- Calibration
- Confidence intervals
- Regime stability
- Time-of-day stability
- Out-of-sample degradation

Preferred sources:
- Marcos López de Prado
- Michael Isichenko
- original statistical papers

V3.2 relevance:
- Phase 11
- Phase 1B promotion gates
- ML validation

---

# 8. Financial Machine Learning

Topics:
- Leakage-safe feature engineering
- Feature/label alignment
- Train/validation/test chronology
- Normalization leakage
- Class imbalance
- Calibration
- Regime shift
- Concept drift
- Feature importance stability
- Challenger vs baseline
- Model drift
- Walk-forward retraining
- Probability thresholds
- Cost-sensitive classification
- Explainability for trading models

V3.2 relevance:
- ML challenger
- ML shadow
- PAPER A/B
- eventual institutional ML layer

---

# 9. Production Trading Architecture

Topics:
- Event time vs ingest time
- Source timestamp vs local timestamp
- Deterministic replay
- Idempotent execution
- Atomic position reservation
- Duplicate-order prevention
- Stale/MISSING/PARTIAL fail-closed behavior
- Reconnect/liveness
- Circuit breakers
- Kill switches
- WAL / durable event storage
- Async race conditions
- Backtest/PAPER/LIVE parity
- Feature versioning
- Label versioning
- Auditability
- Rollback safety

Preferred references:
- NautilusTrader
- QuantConnect LEAN
- official exchange websocket/API specifications

V3.2 relevance:
- entire production backbone

---

# 10. Stop, Exit & Trade Management

Topics:
- Hidden / synthetic stop-loss architecture
- Client-side stop vs exchange-native stop
- Emergency catastrophic stop
- Stop trigger source:
  - mark price
  - last price
  - index price
  - mid price
- Stop-market vs stop-limit
- Structure-based stops
- Liquidity-wall stops
- Volatility / ATR buffers
- Swing high / swing low logic
- Order-book invalidation
- Adverse-flow exits
- CVD reversal exits
- Liquidity depletion exits
- Gamma / options-state exits
- Break-even transition
- Trailing stops
- Ratchet stops
- Partial profit-taking
- Scale-out logic
- Time stop
- Regime-change exit
- Gap / slippage handling
- Disconnect / restart recovery
- Local-stop process failure risk
- Kill-switch interaction with stops

Important institutional safety note:
A hidden/local stop can reduce visible stop exposure, but it creates operational risk if the strategy process, network, or exchange connection fails.

Research should therefore compare:
- local synthetic stop
- exchange-native protective stop
- hybrid local + catastrophic exchange-side protection

V3.2 relevance:
- future dynamic-stop phase
- trailing/ratchet phase
- exit architecture
- pre-LIVE resilience

---

# 11. Crypto-Specific Market Structure

Topics:
- Fragmented liquidity across venues
- Stablecoin quote effects
- Spot/perp divergence
- Liquidation cascades
- Funding squeezes
- Weekend liquidity
- Cross-venue latency
- Exchange-specific microstructure
- Perp/options interaction
- Basis dislocations
- Large liquidation clusters
- Market-maker inventory effects

V3.2 relevance:
- Delta execution truth
- Deribit intelligence
- fast BTC/ETH move detection

---

# Research Status Values

Use only these statuses:

- NOT_RESEARCHED
- SOURCE_FOUND
- VERIFIED
- IMPLEMENTED_SHADOW
- VALIDATED
- PRODUCTION_APPROVED

---

# Topic Tracking Template

| Topic | Primary Source | Formula Verified | V3.2 Data Available | Implementation Mode | Validation Status |
|---|---|---:|---:|---|---|
| OFI | TBD | No | Yes/Partial | Research | NOT_RESEARCHED |
| VPIN | TBD | No | TBD | Research | NOT_RESEARCHED |
| Funding Dynamics | TBD | No | Yes | Existing/Research | NOT_RESEARCHED |
| GEX | Deribit + research | Partial | Yes | Existing | SOURCE_FOUND |
| Newey-West HAC | TBD | No | Yes | Phase 11 | NOT_RESEARCHED |
| Hidden Stop | TBD | No | Yes | Future | NOT_RESEARCHED |

---

# Standard AI Research Instruction

Use this instruction when researching any topic:

> Use the strongest available PRIMARY source for this concept.
>
> Prefer:
> 1. original research paper,
> 2. official exchange documentation,
> 3. recognized quant textbook,
> 4. production-grade open-source implementation.
>
> Explain:
> - exact mathematical formula,
> - variable definitions,
> - assumptions,
> - sign convention,
> - data requirements,
> - sampling requirements,
> - edge cases,
> - known limitations.
>
> Then compare the source requirements with the exact data currently available in V3.2.
>
> Do not invent missing data.
> Do not silently replace the original method with a heuristic proxy.
> If a proxy is necessary, label it explicitly as a PROXY.
>
> Any new trading feature must remain SHADOW / RESEARCH until validated out-of-sample.
>
> Do not modify trading code unless implementation is explicitly requested.

---

# Institutional Review Rule

For serious design / implementation tasks, prepend:

> Act as a Senior Crypto Quant Algo Developer and Institutional Trading Systems Reviewer, with expertise in hedge-fund/prop trading, derivatives microstructure, order flow, risk, execution, and quantitative validation.
>
> Use institutional/quant reasoning rather than retail heuristics.
> Challenge mathematically weak assumptions.
> Preserve previously verified behavior unless the current task explicitly requires a change or there is concrete reproducible evidence of a regression.

---

# Final Principle

A published formula is NOT automatically a profitable signal.

Every V3.2 feature must eventually prove:

- causal availability
- no lookahead
- correct sign
- correct normalization
- exchange-specific applicability
- acceptable latency
- acceptable data quality
- stability across regimes
- stability across BTC/ETH
- edge after fees/slippage
- out-of-sample predictive value

Only then may it move:

RESEARCH → SHADOW → VALIDATED → PRODUCTION_APPROVED
