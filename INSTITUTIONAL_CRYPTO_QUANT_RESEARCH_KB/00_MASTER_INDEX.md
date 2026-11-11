# Institutional Crypto Quant Research Knowledge Base — V2–V8 Master Index

## Purpose

This package extends the existing **V1 Institutional Crypto Quant Research Knowledge Base** into implementation-grade research volumes. V1 remains the broad reference/encyclopedia. V2–V8 deepen the subjects that must be translated into reproducible research, replay, validation, execution, ML and production systems.

The V1 source emphasizes the chain:

```text
Economic / Market Hypothesis
→ Data Definition
→ Point-in-Time Acquisition
→ Data Quality & Lineage
→ Feature Construction
→ Statistical Description
→ Hypothesis Test
→ Signal Construction
→ Cost-Aware Backtest
→ OOS Validation
→ Robustness / Multiple Testing
→ Risk & Portfolio
→ Execution Simulation
→ Stress
→ Paper Trading
→ Production Readiness
→ Monitoring
```

Do **not** treat all volumes as one linear coding task. They are dependency-aware knowledge modules.

## Volume map

| Volume | Name | Primary question | Main output |
|---|---|---|---|
| V1 | Existing Knowledge Base | What should an institutional quant researcher know? | Reference encyclopedia |
| V2 | Quantitative Statistics & Econometrics Deep Dive | Is the measured relationship statistically defensible? | Statistical research layer |
| V3 | Market Microstructure & Crypto Derivatives Deep Dive | How do flow, liquidity and derivatives positioning actually form prices? | Microstructure research layer |
| V4 | Data Engineering, Point-in-Time, Tardis & Replay | Can the historical market state be reconstructed exactly? | Canonical data + replay layer |
| V5 | Signal, Feature, Label & Validation Science | Does a signal contain conditional information after costs and selection effects? | Research/backtest layer |
| V6 | Risk, Portfolio, Execution & TCA | Can an apparent edge survive sizing, liquidity and real execution? | Risk/execution layer |
| V7 | Machine Learning, HFT, Market Making & Model Governance | Can advanced models improve the system without hidden leakage or unstable complexity? | ML/advanced research layer |
| V8 | Production Research Operations, Reproducibility & AI Development | Can the whole research system be operated, reproduced and audited safely? | Production/research-ops layer |

## Recommended dependency order

```text
V1
 ↓
V2 ──→ V3
 │      │
 └──→ V4 ──→ V5 ──→ V6 ──→ V7 ──→ V8
```

For the current crypto algo audit, the practical order is slightly different:

```text
V1 reference
→ V4 data/replay
→ V3 microstructure/derivatives interpretation
→ V5 full-system validation
→ V6 execution/risk audit
→ V2 deeper statistical tests where a relationship is investigated
→ V7 ML only after the deterministic system is stable
→ V8 production governance
```

## Rules for using these volumes with Qoder / Antigravity

1. **Read the relevant volume before editing code.**
2. Preserve verified behaviour unless the task explicitly changes it.
3. Never hide a missing-data problem by imputing it silently.
4. Every feature must have an explicit timestamp, source, freshness and look-ahead rule.
5. Every label must declare its observation timestamp, horizon and barrier logic.
6. Every backtest must declare costs and execution assumptions.
7. Never promote an ML model to execution authority merely because it improves a backtest metric.
8. Every production change must have a before/after regression test.
9. Every dataset version must be reproducible from a known source/checksum/schema.
10. When evidence is insufficient, the correct result is **Unknown**, not an invented conclusion.

## Shared artifact vocabulary

```text
RAW            = source-native immutable capture
NORMALIZED     = canonical schema, units and timestamps
FEATURES       = point-in-time derived variables
LABELS         = future outcome definitions kept separate from features
REPLAY         = event-ordered historical market-state reconstruction
DECISION LOG   = exact strategy/gate outputs
EXECUTION LOG  = order/fill lifecycle and cost accounting
AUDIT REPORT   = evidence, failures, distributions and conclusions
MODEL CARD     = ML model/data/version/governance record
RESEARCH RUN   = immutable experiment metadata + outputs
```

## Completion definition for the entire V2–V8 set

The knowledge base is operationally useful when a new researcher can answer all of these without guesswork:

```text
What data existed at timestamp t?
What did the strategy know at timestamp t?
Which features were computed?
Which features were stale/invalid?
What score/gate/decision resulted?
What execution assumptions were applied?
What happened after the decision?
Was the observation in-sample or out-of-sample?
How many research trials were performed?
Which risks and costs were included?
Can the exact run be reproduced?
```
