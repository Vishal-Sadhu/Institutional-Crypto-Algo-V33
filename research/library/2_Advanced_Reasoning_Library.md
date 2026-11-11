# Advanced Reasoning Library (index)

Operational rules. Not motivational prose.

| TOPIC | LOCAL_NOTE | BEST_SOURCE | STATUS | RELEVANT_PHASE |
| --- | --- | --- | --- | --- |
| Current-state / evidence / causality first | this file (rules below) | project practice | VERIFIED as process | all |
| Scout vs soldier | `references/REASONING/BOOKS/SCOUT_MINDSET.md` | Galef publisher page | PARTIAL | research |
| Process vs outcome | `references/REASONING/BOOKS/THINKING_IN_BETS.md` | Duke | PARTIAL | PAPER review |
| Base rates / calibration | `references/REASONING/BOOKS/SUPERFORECASTING.md` | Tetlock | PARTIAL | Phase 11 history gate |
| Phase 11 metadata (not repo truth) | `references/PHASE11_METADATA_LUNA_REVIEW.md` | GPT-5.6 review | REFERENCE_ONLY | Phase 11 |

## Standing rules (project)

| RULE | WHY IT MATTERS | FAILURE MODE | V3.2 EXAMPLE |
| --- | --- | --- | --- |
| CURRENT STATE FIRST | Code/schema/tests beat roadmap and Luna | Invented availability_ts | No Phase 7 availability field |
| EVIDENCE FIRST | No bug without reproduction | Ghost regressions | datasets/_phase* runners |
| CAUSALITY FIRST | Event vs ingest vs available | Join bucket==T | validation/joins.py |
| NO INVENTION | Missing stays UNKNOWN | 50-fill | EventRisk / joins |
| MATH AUDIT | Sign/units | µs vs ms funding | `DELTA_TIMESTAMP_UNIT_MATRIX.md`; nfr vs Deribit ms |
| ASYNC AUDIT | State across await | races | adapters |
| FAIL CLOSED | Stale blocks new risk | silent CLEAR | EventRisk UNKNOWN |
| FALSIFICATION | Disprove before promote | IC shopping | FEATURE_LEVEL_ONLY |
| NESTED RESEARCH | Inner WF / bootstrap ℓ ≠ reported OOS | Selection bias | `WALK_FORWARD_VALIDATION.md` |
| SHADOW FIRST | New ≠ production score | proxy as exact | classify.py |
| REGRESSION CONTROL | Don’t rewrite verified stores | drive-by Phase 6 | code freeze this task |
| MINIMAL CHANGE | Scope discipline | Phase 1B sneak | this research-only task |
