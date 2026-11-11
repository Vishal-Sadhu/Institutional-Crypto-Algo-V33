TITLE: Block bootstrap (moving / stationary) for dependent returns

AUTHOR / ORGANIZATION:
- Künsch, *Annals of Statistics* 17(3) 1989, doi:10.1214/aos/1176347265
- Politis & Romano, *JASA* 89(428) 1994, 1303–1313, doi:10.1080/01621459.1994.10476870
- Related identity: Carlstein 1986 non-overlapping blocks; Liu & Singh 1992 moving blocks (often cited with Künsch)

SOURCE_TYPE: PRIMARY_PAPER (abstracts)

OFFICIAL_URL / SOURCE_URL:
- https://doi.org/10.1214/aos/1176347265
- https://doi.org/10.1080/01621459.1994.10476870

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (PDF bodies unread)

AUTHORITY_LEVEL: PRIMARY abstracts; block-length **automatic** selectors (e.g. Politis–White 2004) unread

RELEVANT_V3_2_PHASE: Phase 11 inference — **not implemented**; **no block length chosen**

==================================================

IID bootstrap fails when observations are serially dependent: resampling points **destroys** autocorrelation and typically **understates** SE.

==================================================

METHODS

| Method | Problem it solves | Assumptions (abstract-level) | Dependence preserved | Required parameters | Parameter-selection methods | Leakage risks | Inappropriate when | Overlapping crypto labels |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Non-overlapping block (Carlstein family)** | SE under dependence | Weak dependence / stationarity (paper unread) | Within each disjoint block of length ℓ | ℓ | ℓ→∞ slower than n (Künsch abstract: ℓ=ℓ(n)→∞, ℓ/n→0 for related jackknife) | Using future-labeled y inside blocks that cross a feature time T | Strong seasonality; ℓ ≈ n | Block of 1s rows still contains overlapping *labels* unless you first stride or purge |
| **Moving-block bootstrap (MBB)** | Same; more overlapping starts | Stationary sequence (Künsch 1989 abstract: general stationary observations) | Autocorrelation **inside** blocks of fixed ℓ; **breaks** at block joints | ℓ, number of replicates B | **Do not invent ℓ for V3.2.** Literature: ℓ growing with n; automatic rules unread here | Same; plus optimizing ℓ on the test statistic you report | Nonstationary trends; long memory; regime switches | Overlap horizon h: need ℓ covering the MA(h−1)-like dependence **or** bootstrap the **strided** series |
| **Stationary bootstrap** | Pseudo-series stationary (conditional on data); SE / CIs for weakly dependent stationary obs | Weak dependence, stationarity (Politis–Romano 1994 abstract) | Random **geometric** block lengths; mean block length related to p | Success probability p (or mean block length 1/p), B | Unread 1994 body / later automatic papers — **no V3.2 p** | Same nested-testing issue | Same as MBB; geometric tails can draw very long blocks | Same as MBB; random ℓ does not remove label overlap |

==================================================

WHAT IT PRESERVES / DOES NOT

Preserves **short-range** serial dependence up to block length. Does **not** create causal features. Does **not** replace purge/embargo. Does **not** correct multiple testing (DSR/PBO).

HAC estimates a covariance; bootstrap estimates a **sampling distribution**. Complementary, not substitutes. V3.2 currently uses **non-overlapping stride**, not bootstrap.

==================================================

WHEN INAPPROPRIATE

Small n; choosing ℓ to make IC “significant”; bootstrapping overlapping 1s IC as if i.i.d.; mixing BTC and ETH as one series without a model.

==================================================

V3_2_MAPPING:

MISSING. RESEARCH_ONLY. No validation/ code in this task.

==================================================

SOURCE_NOTES:

Abstracts only. Operational twin: `topics/NEWEY_WEST_HAC.md`. keywords: MBB, stationary bootstrap, block length, serial dependence
