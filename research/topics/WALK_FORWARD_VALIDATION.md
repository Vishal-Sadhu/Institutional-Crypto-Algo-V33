TITLE: Walk-forward and expanding-window validation

AUTHOR / ORGANIZATION: Practitioner methodology (Pardo / Chan books = SOURCE_ONLY identity); leakage rules = project + AFML identity

SOURCE_TYPE: PROJECT_RESEARCH + BOOK_NOTE

OFFICIAL_URL / SOURCE_URL:
- AFML (Wiley) listing: https://www.wiley.com/en-us/Advances+in+Financial+Machine+Learning-p-9781119482086
- Related: `topics/CPCV_DSR_PBO.md`, `topics/PURGE_EMBARGO.md`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: SECONDARY for named WF schemes; PRIMARY only for “do not leak” (already in V3.2 notes)

RELEVANT_V3_2_PHASE: Phase 11 actual validation / ML later — **no V3.2 windows chosen**

==================================================

WHY_RELEVANT_TO_V3_2:

Narrow Phase 11 is feature-level IC with stride=horizon, 14d history gate. Walk-forward is a **different** protocol (re-fit / re-select over time). Nested WF is how selection bias re-enters.

==================================================

METHODS (no production lengths)

| Method | Problem it solves | Assumptions | Dependence preserved | Required parameters | Parameter selection | Leakage risks | Inappropriate when | Overlapping crypto labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Rolling (sliding) WF** | Detect decay as the market changes; train size constant | Local stationarity inside each train window | Within-window serial structure if you do not shuffle | Train length L, test length H, step S | **Do not pick for V3.2 here.** Cross-WF of L,H is nested testing | Test overlapping previous test; features using future bars; embargo missing | Structural break longer than L; too few trades per H | Must **purge** labels whose horizon intersects the train/test cut; 1s overlap ⇒ H and purge ≥ label span |
| **Anchored / expanding WF** | Use all history from a fixed start; more power later | Early data still relevant | Same | Start t0, expanding train, H, S | Same: no V3.2 default | Early-regime dominance; look-ahead if expanding uses revised macro vintages | Nonstationary level shifts; crypto 24x7 vs cash-session calendars | Same purge/embargo as rolling; expanding does **not** fix overlap |
| **Expanding window** | Same family as anchored (train = [t0, T_i]) | Same | Same | t0, H, S | Same | Same | Same | Same |
| **Nested research / WF** | Honest OOS after **selection** (features, thresholds, L) | Inner WF is the only place parameters are chosen | Inner dependence only | Inner grid + outer holdout | Inner optimization **must not** see outer test | Optimizing S, L, purge on the same IC you report | If you report the best inner Sharpe as OOS | Multiple features × horizons = DSR/PBO territory (`CPCV_DSR_PBO.md`) |
| **Regime-aware splits** | Avoid mixing crash and quiet in one fold | You can **define** regimes with information **≤ T** | Regime labels themselves can leak | Regime rule | If the rule is fit on full sample → invalid | Using future vol to tag past “high-vol” | Unsupervised clusters fit on all T | Crypto regimes switch faster than equity WF folklore |

==================================================

WHAT WF DOES NOT SOLVE

Not HAC. Not DSR. Not a substitute for BLOCKED GEX reconstruction. Not a reason to shuffle 1s rows.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: chronological joins, purge 62s, optional embargo, non-overlapping confirmatory stride.
MISSING: rolling/anchored WF engine; nested selection protocol.
BLOCKED: converting book “70/30” splits into production.
RESEARCH_ONLY: this note. **No Phase 11 code change.**

==================================================

SOURCE_NOTES:

Book-length WF recipes (Pardo; Chan) not copied. keywords: walk-forward, expanding window, nested validation, selection bias
