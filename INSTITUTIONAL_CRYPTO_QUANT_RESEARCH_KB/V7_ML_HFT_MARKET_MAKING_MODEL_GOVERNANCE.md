# V7 — Machine Learning, HFT, Market Making & Model Governance

## 0. Role of V7

V7 is intentionally **late** in the dependency chain. The goal is not to replace the deterministic institutional algo with AI. The goal is to test whether a carefully controlled model adds incremental information.

---

## 1. ML promotion ladder

```text
Baseline
→ Classical statistical model
→ Gradient boosting baseline
→ Calibration
→ Shadow ML
→ Incremental-value test
→ Governance review
→ Limited production authority (only if justified)
```

Do not skip directly to deep learning.

---

## 2. First model class

For the current project a reasonable first supervised baseline is:

```text
LightGBM / gradient boosting
```

Potential target:

```text
P(TP before SL | information available at t)
```

or a well-defined multi-class Triple-Barrier outcome.

Avoid a target that simply predicts an uncosted next candle direction if the actual system decision horizon is different.

---

## 3. Feature set for ML

Use the existing institutional feature store, for example:

```text
order flow
CVD
OFI
spread/depth
OI/funding/basis
liquidations
option state
GEX/Vanna/Charm convention outputs
volatility
regime
cross-venue state
```

Every feature must be point-in-time and versioned.

---

## 4. ML dataset construction

Keep:

```text
features.parquet
labels.parquet
metadata.yaml
split_manifest.yaml
```

Each training row should have:

```text
timestamp
feature_version
label_version
sample_id
split
```

Do not create training datasets by casually joining future labels into the feature table without an explicit pipeline.

---

## 5. Model 1 / Model 2 / Model 3 meaning

These are **model experiments/versions**, not versions of the existing trading algorithm.

Example:

```text
Model 1 = LightGBM baseline
Model 2 = LightGBM with an additional validated feature family
Model 3 = calibrated LightGBM with revised training window
```

MLflow can record the experiment metadata, parameters, metrics and artifacts.

---

## 6. Shadow-mode architecture

The deterministic system remains authoritative:

```text
market state
    ↓
InstitutionalScorer ──→ existing decision
    │
    └──→ ML model ──→ probability only
                         ↓
                    shadow log
```

The ML model should not change live execution merely because its probability is high.

---

## 7. Calibration

A probability model should be evaluated for:

```text
calibration curve
Brier score
reliability by regime
probability drift
class balance stability
```

A model that ranks observations well but is poorly calibrated is not automatically suitable as a probability input.

---

## 8. SHAP / feature attribution

Use explainability to investigate:

```text
which variables contribute
whether signs are stable
whether one feature dominates
whether a proxy/leakage variable exists
```

Do not treat SHAP values as causal proof.

---

## 9. Concept drift

Monitor:

```text
feature distribution drift
prediction drift
residual/outcome drift
calibration drift
regime frequency
exchange/channel changes
```

Potential tools/metrics:

```text
PSI
KS-style distribution checks
rolling calibration
rolling conditional performance
```

A drift alert is not automatically evidence that the model should be retrained.

---

## 10. Model governance

Every model card should record:

```text
model_id
training dataset
feature version
label version
training period
validation period
test period
code version
hyperparameters
seed
performance
cost assumptions
known failure modes
approved use
expiry/review date
```

---

## 11. HFT research layer

Only after microstructure/replay is correct.

Core variables:

```text
event time
queue state
arrival intensity
cancellation intensity
latency
spread
depth
short-horizon impact
fill probability
```

HFT is an engineering + microstructure problem, not a faster-indicator problem.

---

## 12. Market making research

Required concepts:

```text
inventory
spread capture
adverse selection
fill probability
queue position
volatility
inventory skew
hedging
latency
```

A market-making research model should evaluate:

```text
expected spread capture
− adverse selection
− fees
− inventory risk
− hedge costs
− latency risk
```

---

## 13. Avellaneda-Stoikov as a research baseline

Use the framework as a theoretical baseline for inventory/spread reasoning, not as a drop-in production strategy.

Test its assumptions against actual crypto microstructure before relying on it.

---

## 14. Reinforcement learning

RL comes last among advanced methods.

Minimum prerequisites:

```text
clean event stream
realistic execution
stable simulator
well-defined reward
cost model
risk limits
out-of-sample evaluation
```

An RL agent trained in an unrealistic simulator can learn simulator artefacts.

---

## 15. Offline RL

If explored, keep:

```text
data policy
behaviour policy assumptions
coverage
off-policy evaluation
reward definition
```

separate from ordinary supervised learning.

---

## 16. ML experiment matrix

Example:

| Experiment | Model | Feature version | Label | Validation | Role |
|---|---|---|---|---|---|
| M1 | LightGBM | F1 | TB1 | walk-forward | baseline |
| M2 | LightGBM | F2 | TB1 | walk-forward | incremental feature test |
| M3 | LightGBM | F2 | TB1 | CPCV | robustness |
| M4 | Calibrated M3 | F2 | TB1 | OOS | shadow candidate |

Do not select by one metric only.

---

## 17. Model promotion rule

Promotion requires evidence across:

```text
data quality
OOS performance
cost-adjusted performance
calibration
regime stability
feature stability
drift sensitivity
execution compatibility
risk compatibility
reproducibility
```

If the model adds no incremental value to the deterministic scorer, keep it out of execution.

---

## 18. V7 deliverables

```text
[ ] ML dataset builder
[ ] baseline models
[ ] model experiment registry
[ ] calibrated probability model
[ ] SHAP diagnostics
[ ] drift monitor
[ ] shadow mode
[ ] model card
[ ] HFT research harness
[ ] market-making research harness
[ ] advanced-model gate
```
