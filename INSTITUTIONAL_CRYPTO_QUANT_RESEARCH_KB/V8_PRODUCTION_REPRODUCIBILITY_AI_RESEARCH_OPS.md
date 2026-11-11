# V8 — Production Research Operations, Reproducibility & AI Development

## 0. Role of V8

V8 closes the loop from research to an auditable engineering system. The objective is:

```text
research result
→ reproducible artifact
→ tested change
→ controlled deployment
→ monitored live state
→ incident review
→ next research iteration
```

---

## 1. Repository architecture

Recommended conceptual layout:

```text
project/
├── adapters/
├── analytics/
├── scoring/
├── risk/
├── execution/
├── data/
│   ├── raw/
│   ├── normalized/
│   ├── features/
│   └── labels/
├── replay/
├── research/
├── tests/
├── reports/
├── configs/
├── manifests/
├── notebooks/
└── docs/
```

Keep research utilities separate from production execution paths unless a shared library is deliberately versioned and tested.

---

## 2. Reproducibility contract

Every research run records:

```text
run_id
code_commit
working tree state
Python version
package lock hash
config version
data manifest
raw checksums
feature version
label version
seed
start/end time
results path
```

If any of these are unknown, the run is not fully reproducible.

---

## 3. Data lineage

Lineage graph:

```text
Tardis/exchange source
    ↓
raw checksum
    ↓
parser version
    ↓
normalized dataset
    ↓
feature version
    ↓
label version
    ↓
replay run
    ↓
report
```

Use DVC or an equivalent versioning mechanism for large immutable datasets.

---

## 4. Git discipline

Recommended commit classes:

```text
DATA:
FEATURE:
REPLAY:
SCORER:
RISK:
EXECUTION:
TEST:
RESEARCH:
DOCS:
```

For any behaviour-changing commit, attach:

```text
before metrics
after metrics
changed files
reason
regression status
```

---

## 5. Qoder / Antigravity operating protocol

Use AI assistants as engineering/research agents, not as uncontrolled trading authorities.

### Prompt structure

```text
CONTEXT
  read V1 + relevant volume

SCOPE
  exact files allowed to change

INVARIANTS
  verified behaviour that must remain

TASK
  precise implementation

TESTS
  required tests

EVIDENCE
  commands and outputs required

STOP CONDITION
  do not deploy / modify unrelated files
```

### Required AI behaviour

```text
inspect first
→ propose plan
→ make smallest change
→ run focused tests
→ run regression tests
→ report diff
→ stop
```

Do not ask an AI agent to “improve the strategy” without a defined research hypothesis and evaluation protocol.

---

## 6. Qoder project bootstrap commands

From the project root in PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

Install research stack as required:

```powershell
pip install polars pyarrow duckdb jupyter pytest hypothesis scipy statsmodels arch
```

Later ML:

```powershell
pip install scikit-learn lightgbm optuna mlflow
```

Do not install every package on day one if a phase does not require it.

---

## 7. Regression-testing standard

Every important existing behaviour gets a test fixture.

Categories:

```text
DATA
FEATURE
SCORING
RISK
EXECUTION
REPLAY
PARITY
CONFIG
```

Run focused tests first, then full suite.

Example:

```powershell
pytest -q tests/replay
pytest -q tests/scoring
pytest -q
```

Use project-specific paths rather than inventing test locations.

---

## 8. Golden replay tests

Maintain a small immutable historical fixture:

```text
known_input_events
known_feature_snapshot
known_score
known_gate_result
known_decision
known_fill
```

Any code change that changes the golden result must be explained and approved.

This is the strongest protection against accidental behavioural drift.

---

## 9. Paper-vs-replay regression

For every fixed historical fixture compare:

```text
live paper log
replayed decision
```

The diff engine should identify the first divergence:

```text
DATA
→ FEATURE
→ SCORER
→ RISK
→ EXECUTION
```

This is much more informative than comparing only trade counts.

---

## 10. Monitoring architecture

### Data

```text
message rate
feed latency
staleness
sequence gaps
missing channels
```

### Strategy

```text
score distribution
NO_TRADE reasons
entry rate
position
PnL
drawdown
```

### Execution

```text
order latency
ack latency
fill rate
partial fills
rejections
slippage
```

### Model

```text
prediction distribution
calibration
drift
feature availability
```

Prometheus/Grafana can be introduced later for live operational visibility.

---

## 11. Kill-switch architecture

Kill conditions should cover:

```text
stale market data
missing required channel
sequence gap
position mismatch
excessive spread
extreme volatility
excessive slippage
venue disconnect
risk-limit breach
unknown order state
model anomaly
```

A kill switch should fail safe and produce a durable audit event.

---

## 12. Incident response

Every incident gets:

```text
incident_id
timestamp
system state
symptom
first failing component
impact
containment
root cause
corrective action
regression test
```

Do not merely patch symptoms.

---

## 13. Deployment gate

Before VPS deployment:

```text
[ ] data manifest complete
[ ] replay regression pass
[ ] scoring regression pass
[ ] risk regression pass
[ ] execution regression pass
[ ] paper/replay parity pass
[ ] configuration diff reviewed
[ ] secrets excluded from artifacts
[ ] rollback package created
[ ] monitoring enabled
[ ] deployment journal written
```

Deployment is a consequence of passing evidence gates, not the next step after coding.

---

## 14. Rollback

Every deployment should have:

```text
previous package
previous config
previous dependency set
rollback command
health check
```

Do not overwrite the only known-good deployment artifact.

---

## 15. Research notebook standard

Each notebook must start with:

```text
Research question
Dataset version
Feature version
Label version
Sample period
Selection rules
Cost model
Validation design
```

Final cells should write results to files rather than relying on screen output.

---

## 16. Research report standard

Every report includes:

```text
Abstract
Hypothesis
Economic mechanism
Data
Quality
Feature definitions
Label definitions
Methodology
Costs
Validation
Results
Risk
Failure modes
Limitations
Reproduction instructions
```

---

## 17. AI-specific research safety

AI should not:

```text
invent missing data
silently change config
modify live credentials
promote itself to live execution authority
hide failing tests
replace a failed data channel with fabricated values
```

AI may:

```text
inspect
summarize
generate tests
implement scoped changes
run research jobs
compare outputs
prepare reports
```

Human approval remains required for material production changes.

---

## 18. Final end-state architecture

```text
                RAW DATA
                   ↓
             DATA QUALITY
                   ↓
         POINT-IN-TIME NORMALIZED
                   ↓
              FEATURE STORE
                   ↓
            CUSTOM REPLAY
                   ↓
          INSTITUTIONAL SCORER
                   ↓
            RISK / GATES
                   ↓
        EXECUTION SIMULATION
                   ↓
          PAPER / LIVE STATE
                   ↓
              MONITORING
                   ↓
              AUDIT LOGS
                   ↓
          RESEARCH FEEDBACK
                   ↺
```

ML remains an optional shadow layer until it demonstrates incremental, reproducible and risk-compatible information.

---

## 19. V8 deliverables

```text
[ ] repository standard
[ ] dataset lineage
[ ] run manifest
[ ] golden fixtures
[ ] regression suite
[ ] paper/replay parity suite
[ ] monitoring specification
[ ] kill-switch specification
[ ] incident template
[ ] deployment gate
[ ] rollback package standard
[ ] AI-agent operating protocol
```

---

## 20. Final rule

The institutional system is not “robotous” because it has many models.

It is robust when:

```text
same data
+ same code
+ same config
+ same timestamps
= same decision
```

and when every failure has a visible reason, every important change has a regression test, and every research result can be reproduced.
