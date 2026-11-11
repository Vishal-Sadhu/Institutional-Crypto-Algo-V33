 Recommended final metadata schema
Use a versioned, additive metadata object attached to every validation result and report.

text


metadata_schema_version: "1"

validation_scope: "NARROW_FEATURE_LEVEL"
score_scope: "NOT_FULL_BATCH1"

execution_mode: "NOT_SIMULATED"
pnl_semantics: "SIGNAL_EDGE_DIAGNOSTIC"

sampling_mode: "NON_OVERLAPPING_CONFIRMATORY"
horizon_ms: integer
label_target: "RAW_RETURN_BPS"

purge_ms: integer
embargo_ms: integer

history_status: "READY" | "INSUFFICIENT_HISTORY"
sample_count: integer

data_window_start_ms: integer | null
data_window_end_ms: integer | null

feature_key: string
feature_classification: "EXACT" | "DERIVED" | "PROXY" | "BLOCKED"

store_versions: object
config_fingerprint: string
code_version: string | null

capabilities:
  full_batch1_validation_ready: false
  production_trading_ready: false
  live_enabled: false
Recommended terminology:

execution_mode = "NOT_SIMULATED" is clearer than only execution_simulated = false.
pnl_semantics = "SIGNAL_EDGE_DIAGNOSTIC" explicitly prevents signal_edge_curve from being interpreted as P&L.
capabilities makes readiness claims explicit and keeps them separate from statistical results.
For backward compatibility, retain:

text


execution_simulated: false
as a deprecated compatibility field if existing consumers depend on it. New reports should use execution_mode.

A representative report-level object could be:

json


{
  "metadata_schema_version": "1",
  "validation_scope": "NARROW_FEATURE_LEVEL",
  "score_scope": "NOT_FULL_BATCH1",
  "execution_mode": "NOT_SIMULATED",
  "pnl_semantics": "SIGNAL_EDGE_DIAGNOSTIC",
  "sampling_mode": "NON_OVERLAPPING_CONFIRMATORY",
  "horizon_ms": 5000,
  "label_target": "RAW_RETURN_BPS",
  "purge_ms": 62000,
  "embargo_ms": 0,
  "history_status": "READY",
  "sample_count": 123456,
  "data_window_start_ms": 1700000000000,
  "data_window_end_ms": 1701210000000,
  "feature_key": "example_feature",
  "feature_classification": "EXACT",
  "store_versions": {
    "phase5": "adapter-defined",
    "phase6": "adapter-defined",
    "phase7": "adapter-defined"
  },
  "config_fingerprint": "sha256:...",
  "code_version": "git:...",
  "capabilities": {
    "full_batch1_validation_ready": false,
    "production_trading_ready": false,
    "live_enabled": false
  }
}
2. Mandatory versus optional fields
Mandatory on every validation result
These fields are required to interpret the result correctly:

text


metadata_schema_version
validation_scope
score_scope
execution_mode
pnl_semantics
sampling_mode
horizon_ms
label_target
purge_ms
embargo_ms
history_status
sample_count
For feature-level results, also require:

text


feature_key
feature_classification
For a result based on a concrete dataset window, require:

text


data_window_start_ms
data_window_end_ms
These can be null only when the result is a fixture, unit-test result, or streaming/incomplete report. In that case, an explicit window_status or is_fixture field should be used.

Optional but strongly recommended
text


config_fingerprint
code_version
store_versions
excluded_sample_count
exclusion_counts
generated_at_ms
result_id
generated_at_ms is report-generation metadata, not replay logic. It must never affect the calculation.

Do not make every possible diagnostic mandatory
Fields such as IC, rank IC, confidence intervals, and curve summaries belong in the result payload, not necessarily in the common metadata contract. The metadata describes how the result was produced; the result payload contains the actual statistic.

3. Top-level versus per-result fields
A report may contain multiple horizons, features, sampling modes, or statistics. Therefore, distinguish report-level metadata from result-level metadata.

Top-level report fields
These apply to the entire report:

text


metadata_schema_version
validation_scope
score_scope
execution_mode
pnl_semantics
full_batch1_validation_ready
production_trading_ready
live_enabled
store_versions
config_fingerprint
code_version
report_window_start_ms
report_window_end_ms
Per-result fields
These may differ for each row or statistic:

text


feature_key
feature_classification
horizon_ms
label_target
sampling_mode
purge_ms
embargo_ms
history_status
sample_count
If all results in a report share a field, it may be duplicated at both levels for usability, but there must be one authoritative source. Prefer:

top-level field as a report-wide constraint
per-result field as the effective value used for that result
If they differ, the report must fail validation rather than silently choose one.

4. Naming improvements
validation_scope
Good, but use a closed vocabulary:

text


NARROW_FEATURE_LEVEL
Do not use vague values such as:

text


VALIDATION
RESEARCH
PARTIAL
EXPERIMENTAL
Those are open to interpretation.

score_scope
NOT_FULL_BATCH1 is clear but slightly negative. A more extensible enum is:

text


FEATURE_LEVEL_ONLY
FULL_BATCH1
For the current framework:

text


score_scope = "FEATURE_LEVEL_ONLY"
If backward compatibility requires the existing value, retain NOT_FULL_BATCH1 as a serialized alias.

execution_simulated
A boolean is technically valid, but it collapses important states. Use:

text


execution_mode:
  NOT_SIMULATED
  SIMULATED
  PARTIAL
  UNKNOWN
For current Phase 11:

text


execution_mode = "NOT_SIMULATED"
Keep execution_simulated = false only as a compatibility field.

history_status
The current two-state definition is acceptable:

text


READY
INSUFFICIENT_HISTORY
But if reporting exclusions matter, an extensible version could include:

text


NO_VALID_OBSERVATIONS
INSUFFICIENT_HISTORY
READY
Do not add UNKNOWN unless the system can genuinely encounter an unknown history window.

signal_edge_curve
Keep this exact name. Do not rename it to:

text


equity_curve
pnl_curve
returns_curve
performance_curve
Those names imply execution semantics that do not exist.

5. Enum, boolean, or string?
Use typed enums internally and serialize them as strings.

Field	Recommended type	Reason
validation_scope	Enum	Closed semantic vocabulary
score_scope	Enum	Prevent ambiguous scope labels
execution_mode	Enum	More expressive than boolean
pnl_semantics	Enum	Prevent diagnostic/P&L confusion
sampling_mode	Enum	Sampling policy affects interpretation
history_status	Enum	Explicit gating status
label_target	Enum	Prevent accidental target substitution
feature_classification	Enum	EXACT/DERIVED/PROXY/BLOCKED are controlled meanings
execution_simulated	Boolean, deprecated	Backward compatibility only
purge_ms	Integer	Runtime effective value
embargo_ms	Integer	Runtime effective value
sample_count	Integer	Numeric result metadata
readiness flags	Boolean	Binary capability claims
Do not use free-form strings for controlled fields. JSON serialization can still produce ordinary strings such as "NARROW_FEATURE_LEVEL".

6. Runtime configuration versus fixed constants
purge_ms and embargo_ms must reflect the effective runtime configuration used to produce that result.

Do not merely report imported constants.

Recommended behavior:

text


purge_ms = effective_purge_ms
embargo_ms = effective_embargo_ms
For the current framework:

text


purge_ms = 62000
embargo_ms = 0
If a 300,000 ms sensitivity run is executed, its report must say:

text


embargo_ms = 300000
It must not label that value empirical or default.

Also include the source of the effective configuration when practical:

text


purge_policy = "PHASE7_FINALIZE"
embargo_policy = "CONFIGURED"
The metadata should not silently recompute or override configuration. V3.2 configuration remains authoritative.

7. History status representation
Represent it as a typed status plus quantitative evidence:

text


history_status
valid_observation_count
data_window_start_ms
data_window_end_ms
valid_span_ms
required_history_ms
For example:

json


{
  "history_status": "INSUFFICIENT_HISTORY",
  "valid_observation_count": 843,
  "valid_span_ms": 864000000,
  "required_history_ms": 1209600000
}
The result may still contain diagnostic IC or curve data when history is insufficient, but confirmatory claims must be blocked.

Recommended reporting rule:

text


history_status = INSUFFICIENT_HISTORY
confirmatory_statistics_status = BLOCKED
Do not return a fabricated confidence interval, annualized statistic, or “pass” result.

8. Fields that should be included
Yes, include the following.

horizon_ms
Mandatory per horizon. A 5-second result and a 60-second result are different statistical populations.

feature_key
Mandatory for feature-level validation. If multiple features are combined, use an explicit composite key such as:

text


feature_key = "composite:<versioned-name>"
Do not hide the feature identity in a free-form report title.

sample_count
Mandatory. Also distinguish:

text


candidate_count
valid_sample_count
excluded_sample_count
If space is limited, sample_count must mean valid samples and its definition must be documented.

sampling_mode
Mandatory:

text


ALL_OVERLAPPING_DIAGNOSTIC
NON_OVERLAPPING_CONFIRMATORY
The current confirmatory mode is:

text


NON_OVERLAPPING_CONFIRMATORY
label_target
Mandatory:

text


RAW_RETURN_BPS
This prevents accidental use of MFE, sign-adjusted returns, or another label.

data_window_start / data_window_end
Include them, preferably with _ms suffixes:

text


data_window_start_ms
data_window_end_ms
The suffix removes unit ambiguity.

Store/version identifiers
Include them for reproducibility:

text


store_versions
manifest_version
label_manifest_version
These should be adapter-provided, not invented by the reporting layer.

Exact/proxy classification
Include feature_classification for every validated feature. If a report contains mixed classifications, report them per result.

Never allow:

text


feature_classification = PROXY
to be rendered with wording such as “exact scorer validation.”

9. Reproducibility requirements
A result should be reproducible from:

The same Phase 5/6/7 read-only store snapshot.
The same manifest and label definitions.
The same effective V3.2 configuration.
The same feature key and horizon.
The same sampling policy.
The same purge and embargo values.
The same code version.
The same missing-data and status filters.
Recommended reproducibility metadata:

text


config_fingerprint
code_version
store_versions
manifest_version
label_manifest_version
feature_key
horizon_ms
sampling_mode
label_target
purge_ms
embargo_ms
history_threshold_ms
status_filter_version
If the database is mutable, a logical snapshot identifier or content hash is preferable. Do not introduce a new persistent schema solely for this. An adapter-provided store snapshot identifier is sufficient.

generated_at_ms may be included for audit purposes, but it must not be used as a replay input.

10. Unnecessary noise
Avoid putting these in the common metadata contract:

Full serialized feature values
Full raw funding payloads
Every SQL query
Environment hostname
Operating-system details
User name
Wall-clock timing metrics
Arbitrary prose descriptions
Duplicate copies of all config values
Unused legacy phase names
Undocumented statistical parameters
Model metrics that were not calculated
“Confidence” labels without a defined statistical method
Annualized Sharpe/t-statistics for overlapping samples
P&L terminology for signal_edge_curve
Keep detailed diagnostics in a separate optional audit/debug section.

11. Backward-compatible integration strategy
Use additive metadata enrichment.

Existing result object
Do not remove existing fields. Add:

text


metadata: ValidationMetadata | None
For old callers:

text


metadata is None
may remain temporarily valid at the API boundary, but new Phase 11 report generation should always populate it.

Compatibility rules
Existing IC values remain unchanged.
Existing join and sampling functions remain unchanged.
Existing serialized fields remain readable.
New fields have deterministic defaults only where the default is factual.
Do not default unknown scope to a permissive value.
Missing metadata should produce a warning or METADATA_INCOMPLETE status, not readiness.
Safe compatibility defaults:

text


execution_simulated = false
only if the existing execution model already guarantees no simulation.

Unsafe defaults:

text


validation_scope = "FULL"
score_scope = "BATCH1"
history_status = "READY"
production_trading_ready = true
For legacy reports with absent metadata, render:

text


scope_status = "UNKNOWN"
and block readiness interpretation.

12. Required metadata tests
Schema tests
All mandatory fields are present.
Controlled fields reject unknown enum values.
Integer fields reject negative purge_ms, embargo_ms, and counts.
horizon_ms must be positive.
sample_count cannot be negative.
Timestamp fields use millisecond naming and integer values.
metadata_schema_version is present.
Scope tests
validation_scope = NARROW_FEATURE_LEVEL requires score_scope != FULL_BATCH1.
NARROW_FEATURE_LEVEL cannot report full_batch1_validation_ready = true.
execution_mode = NOT_SIMULATED requires pnl_semantics = SIGNAL_EDGE_DIAGNOSTIC for signal_edge_curve.
feature_classification = PROXY cannot be rendered as EXACT.
BLOCKED classifications cannot produce an apparently valid exact-score result.
Configuration tests
Reported purge_ms equals effective runtime purge configuration.
Reported embargo_ms equals effective runtime embargo configuration.
A 300,000 ms embargo is labeled configuration/sensitivity, not empirical.
Metadata does not silently replace runtime config with constants.
History tests
Span below 14 days produces INSUFFICIENT_HISTORY.
No valid observations produces a non-ready status.
Short fixtures execute but cannot produce confirmatory-ready status.
Confirmatory statistics are blocked when history is insufficient.
Sampling and target tests
NON_OVERLAPPING_CONFIRMATORY is reported only when the actual stride policy was applied.
label_target is exactly RAW_RETURN_BPS.
The report does not claim MFE, sign-adjusted return, or final score.
sample_count matches the actual valid sample set.
Signal-edge tests
Output field is named signal_edge_curve.
Output does not contain pnl, equity, or tradable_return labels.
Report contains execution_mode = NOT_SIMULATED.
Fees, fills, spread, and slippage are not implied by the curve.
Readiness tests
Narrow IC success does not change full_batch1_validation_ready.
Narrow IC success does not change production_trading_ready.
live_enabled remains false.
Missing readiness metadata is treated as unknown/blocked, never true.
13. Preventing signal_edge_curve from being presented as P&L
Use multiple safeguards:

Store it under the exact field name:
text


signal_edge_curve
Require:
text


pnl_semantics = "SIGNAL_EDGE_DIAGNOSTIC"
execution_mode = "NOT_SIMULATED"
Do not expose aliases such as:
text


pnl_curve
equity_curve
strategy_returns
Put a machine-readable semantic marker in the result:
text


is_tradable_pnl = false
This boolean is redundant but useful at rendering boundaries.

Report a human-readable description:
text


description = "Cumulative signed-feature × raw-forward-return diagnostic; not executable P&L."
Add renderer tests that reject P&L labels when execution_mode != SIMULATED.
Actual P&L should require a separate result type with execution metadata such as fills, fees, spread, slippage, timing, sizing, and position state. Do not overload the narrow validation result.

14. Representing Batch-1 and production readiness
Readiness should be represented as capabilities, not inferred from IC.

Recommended top-level fields:

text


full_batch1_validation_ready: false
production_trading_ready: false
If the existing names are contractual, retain them:

text


FULL_BATCH1_VALIDATION_READY = false
PRODUCTION_TRADING_READY = false
But they should be exposed under a clearly named object:

json


{
  "capabilities": {
    "FULL_BATCH1_VALIDATION_READY": false,
    "PRODUCTION_TRADING_READY": false
  }
}
Use uppercase constant-style names only if they are already established system flags. For report metadata, lowercase serialized names are generally easier to consume:

json


{
  "capabilities": {
    "full_batch1_validation_ready": false,
    "production_trading_ready": false
  }
}
A narrow result must never derive readiness from:

positive IC
sufficient history
passing unit tests
a monotonic signal_edge_curve
a successful report generation
a low missing-data rate
These are separate gates.

15. LIVE_ENABLED: metadata or runtime status?
LIVE_ENABLED should primarily be an environment/runtime status field, not a statistical validation field.

However, include a read-only snapshot in the top-level report when reports may be viewed outside the runtime context:

text


runtime_status:
  live_enabled: false
Do not place it inside per-feature statistical metadata. It does not describe the statistical result.

Recommended separation:

text


validation_metadata:
  validation_scope: NARROW_FEATURE_LEVEL
  score_scope: FEATURE_LEVEL_ONLY
  execution_mode: NOT_SIMULATED

capabilities:
  full_batch1_validation_ready: false
  production_trading_ready: false

runtime_status:
  live_enabled: false
The report must not be able to enable LIVE. It can only record the runtime state observed when generated.

Final implementation checklist
Metadata contract
 Add metadata_schema_version
 Add explicit validation scope
 Add explicit score scope
 Replace primary use of execution_simulated with execution_mode
 Add pnl_semantics
 Add horizon and label target
 Add sampling mode
 Add effective purge and embargo
 Add history status and sample count
 Add feature key and classification
 Add data-window timestamps
 Add config/store/code identifiers where available
Scope protection
 Narrow reports explicitly state NARROW_FEATURE_LEVEL
 Reports explicitly state FEATURE_LEVEL_ONLY or NOT_FULL_BATCH1
 signal_edge_curve is never labeled P&L
 Full Batch-1 readiness is always false
 Production readiness is always false
 LIVE remains disabled
Reproducibility
 Effective runtime config is reported
 No duplicated config source is introduced
 Store/manifest versions are adapter-provided
 Code/config fingerprints are included where available
 Generated time is audit-only and never replay input
Backward compatibility
 Existing result fields remain intact
 Metadata is additive
 Legacy reports with missing metadata become UNKNOWN, not ready
 Existing IC and validation behavior is unchanged
 No new persistence schema is required
Tests
 Mandatory-field validation
 Enum validation
 Negative-value rejection
 Runtime purge/embargo reflection
 Insufficient-history gating
 Proxy/blocked classification protection
 Signal-edge semantic protection
 Readiness cannot be inferred from IC
 LIVE status remains false
 Legacy result compatibility
Overall, the proposed metadata is directionally correct but should be strengthened by adding execution_mode, pnl_semantics, feature_classification, sample_count, horizon_ms, label_target, data-window boundaries, and reproducibility identifiers. The most important architectural separation is:

text


statistical result
≠
validation scope
≠
Batch-1 capability
≠
production readiness
≠
LIVE runtime state