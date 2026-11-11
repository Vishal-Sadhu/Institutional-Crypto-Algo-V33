TITLE: Newey–West HAC covariance (second pass)

AUTHOR / ORGANIZATION: Whitney K. Newey, Kenneth D. West

SOURCE_TYPE: PRIMARY_PAPER

OFFICIAL_URL / SOURCE_URL:
- Econometrica 55(3) May 1987, pp. 703–708, doi:10.2307/1913610, JSTOR 1913610
- NBER WP t0055 (1986): https://www.nber.org/papers/t0055
- Related: Newey & West, *Review of Economic Studies* 61(4) 1994, automatic lag selection, doi:10.2307/2297912
- Related: Andrews, Econometrica 59(3) 1991, other HAC estimators, doi:10.2307/2938229

PUBLICATION_DATE: 1987 (journal)

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY (identity + abstract); kernel algebra transcribed from **secondary** encyclopedia citing the paper (Wikipedia/HandWiki). NBER PDF timed out / previously 503 — **not** copied from PDF body.

RELEVANT_V3_2_PHASE: Phase 11 confirmatory inference — **HAC not implemented**

==================================================

WHY_RELEVANT_TO_V3_2:

Phase 7 labels at 1s anchors with 5–60s horizons **overlap**. IID t-stat / annualized Sharpe on overlapping 1s rows is invalid. HAC is one econometric response. V3.2 currently uses **non-overlapping stride = horizon** instead. That is a **different method**, not HAC.

==================================================

WHAT HAC ESTIMATES

HAC = heteroskedasticity-and-autocorrelation-**consistent** estimator of the **covariance matrix of regression parameters** (typically OLS), when errors are heteroskedastic and/or serially correlated. It is **not** a return forecast, not a trading edge, and not a purge/embargo.

Newey–West (1987) is **one** HAC (Bartlett kernel, PSD by construction). “HAC” ≠ uniquely Newey–West (Andrews 1991, etc.).

==================================================

RULES / FORMULAS:

**Primary PDF body: NOT_SOURCE_VERIFIED this session.**

Secondary transcription (Wikipedia citing Newey–West 1987; treat as PARTIAL):

\[
X^\top \Sigma X
= \frac{1}{T}\sum_{t=1}^{T} e_t^2 x_t x_t^\top
+ \frac{1}{T}\sum_{\ell=1}^{L}\sum_{t=\ell+1}^{T}
w_\ell e_t e_{t-\ell}(x_t x_{t-\ell}^\top + x_{t-\ell}x_t^\top)
\]

Bartlett weights: \(w_\ell = 1 - \ell/(L+1)\). \(L=0\) → White/Huber–White. Wikipedia notes a **common** choice \(L=T^{1/4}\). That is **not** a V3.2 constant.

1994 paper: **automatic** lag/bandwidth selection — do not invent L for crypto 1s labels.

==================================================

ASSUMPTIONS (from abstract + standard HAC use; full mixing conditions unread)

- Covariance target is for a **regression** (or moment conditions), not “Sharpe of a strategy” unless that Sharpe is framed as a mean with HAC SE.
- Serial correlation decays enough for truncated kernel.
- Large T relative to L.
- No lookahead correction: HAC does not purge overlapping labels from X.

==================================================

LAG / BANDWIDTH / KERNEL

| Choice | Source status | V3.2 action |
| --- | --- | --- |
| User-chosen L | 1987 | Do **not** pick 5, 60, or 238 |
| \(T^{1/4}\) heuristic | secondary “common choice” | NOT a production default |
| Newey–West 1994 automatic | PRIMARY identity | unread here |
| Bartlett vs Parzen vs QS | Andrews 1991 etc. | unread |

==================================================

OVERLAPPING RETURNS

Overlapping h-period returns sampled every 1s induce MA(h−1)-like dependence. HAC *can* be used on that series **if** a regression/mean is well-defined and L covers the overlap. That does **not** make overlapping 1s samples independent, and **does not** replace purge/embargo for ML CV.

V3.2 confirmatory rule remains: stride = horizon. HAC stays DEFERRED.

==================================================

WHEN HAC IS INAPPROPRIATE

- Small T, L ≈ T
- Using HAC SE to bless a **look-ahead** feature
- Treating HAC Sharpe as **economic** P&L (no fees/fills)
- Multiple testing across features (use DSR/PBO research — separate)
- Nonstationary breaks / regime mixture violating mixing assumptions (unread in full)
- Inventing L from horizon_ms

==================================================

CAUSALITY / LOOKAHEAD RISKS:

HAC is an **inference** tool on a given sample. It does not make X causal.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: `non_overlapping_samples`; metadata `NON_OVERLAPPING_CONFIRMATORY`.
MISSING: HAC in `validation/`.
BLOCKED: inventing lag/kernel.
RESEARCH_ONLY: until 1987/1994 PDFs transcribed and tests exist.

==================================================

IMPLEMENTATION IMPLICATIONS:

No HAC code this task.

==================================================

SOURCE_NOTES:

doi:10.2307/1913610 ; NBER t0055 ; Wikipedia Newey–West estimator (secondary algebra). keywords: HAC, Bartlett, bandwidth, overlapping returns
