TITLE: Validation — source-defined vs empirically selected parameters

AUTHOR / ORGANIZATION: project synthesis of existing notes + Politis–White identity

SOURCE_TYPE: PROJECT_RESEARCH + PRIMARY identity

OFFICIAL_URL / SOURCE_URL:
- Politis & White, *Econometric Reviews* 23(1) 2004, automatic block-length (doi commonly 10.1081/ETC-120028836 / related); correction Patton, Politis, White 2009
- Existing: `WALK_FORWARD_VALIDATION.md`, `BLOCK_BOOTSTRAP.md`, `CPCV_DSR_PBO.md`, `NEWEY_WEST_HAC.md`, `PURGE_EMBARGO.md`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (catalog VERIFIED as a map; automatic ℓ PDF unread)

AUTHORITY_LEVEL: mixed

FUTURE_USE: VALIDATION / ML

==================================================

DO NOT CHOOSE V3.2 PRODUCTION LENGTHS HERE.

==================================================

SOURCE-DEFINED (already in repo)

| Item | Status | What is defined | What is still empirical |
| --- | --- | --- | --- |
| Phase 7 purge 62s | VERIFIED in code | `FINALIZE_DELAY_MS` | not AFML |
| Embargo 0 default / 300s sensitivity | PARTIAL | helper exists | 300s is **not** source law |
| IC + stride=horizon | VERIFIED mechanics | non-overlap confirmatory | not HAC |
| 14d history gate | VERIFIED code | span check | not DSR |
| CPCV combinatorics | PARTIAL | name + leakage idea | recipes unread (book) |
| DSR / PBO | PARTIAL | abstracts | N, formulas unread |
| HAC Bartlett | PARTIAL | secondary algebra | **L unread / not chosen** |
| MBB / stationary bootstrap | PARTIAL | abstracts: fixed ℓ vs geometric p | **ℓ, p not chosen** |
| Politis–White automatic ℓ | PARTIAL | paper identity | algorithm **NOT_SOURCE_VERIFIED** (PDF unread). Do not code from blogs. |
| Rolling vs anchored WF | PARTIAL | definitions | L, H, S empirical |
| Nested WF | PARTIAL | selection-bias rule | inner grid empirical |

==================================================

WALK-FORWARD DESIGN CHOICES (hardened)

Use **rolling** when you believe older data is stale (crypto regime). Use **anchored/expanding** when you want power and believe early sample is still relevant. **Nested**: all feature lists, Δ-buckets, ℓ, L, H chosen **only** on inner WF; outer never seen until lock. Inappropriate: one 70/30 split after shopping 21 features.

Overlapping 1s labels: every cut needs purge ≥ label horizon (+ settle). Expanding does not remove that.

==================================================

BOOTSTRAP PARAMETER SELECTION

- IID bootstrap: **inappropriate** (destroys dependence).
- MBB: preserve lags < ℓ; joints break dependence. ℓ must grow with n (Künsch); **no V3.2 ℓ**.
- Stationary: geometric mean block 1/p; resample can be stationary given data (1994 abstract). **no V3.2 p**.
- Automatic: Politis–White 2004 + 2009 correction — **PARTIAL / unread**. Until PDF: FAIL_CLOSED (do not pick ℓ from Sharpe).
- Apply to **strided** confirmatory series, not overlapping 1s IC rows, unless ℓ covers MA(h−1).

==================================================

DEPENDENCE-PRESERVING RESAMPLING vs HAC

HAC = analytic SE. Bootstrap = sampling distribution. Neither fixes lookahead. Neither is CPCV.

==================================================

SOURCE_NOTES:

Do not treat unread AFML chapter numbers as production. FUTURE_USE: VALIDATION then ML.
