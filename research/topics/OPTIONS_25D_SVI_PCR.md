TITLE: 25-delta risk reversal, smile/SVI, PCR, concentration, pinning (closure)

AUTHOR / ORGANIZATION: Malz FRBNY SR677; Gatheral–Jacquier QF 2014 / arXiv:1204.0646; Deribit API (no RR field)

SOURCE_TYPE: PRIMARY_PAPER + OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL:
- Malz (2014) FRBNY Staff Report 677 PDF: https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr677.pdf
- Gatheral & Jacquier arXiv:1204.0646 ; QF 14(1) 2014
- Deribit: no `risk_reversal` in public/ticker (verified)

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (FX RR **VERIFIED** from Malz; crypto strike-solve **MODEL_DEPENDENT**; SVI raw form **VERIFIED** from arXiv; butterfly-free calibration details PARTIAL)

AUTHORITY_LEVEL: PRIMARY

FUTURE_USE: OPTIONS_UPGRADE

==================================================

25-DELTA RISK REVERSAL (source-defined vs V3.2)

Malz SR677 (FX OTC, delta-space smile). Risk reversal as **vol spread of the wings**:

\[
\mathrm{RR}_{25}=\sigma(t,0.25,\tau)-\sigma(t,0.75,\tau)
\]

with tenor example 1 month (`1/12` year in the paper). 0.25 = 25-delta **call**; 0.75 = 25-delta **put** in that FX convention. Strangle + RR + ATMF recover wing vols (paper cookbook). **RR is not a Deribit field.**

**Exact crypto/Deribit procedure (MODEL_DEPENDENT, not native):**

1. One expiry, one snapshot (`mark_iv`, `underlying_price`/`greeks.delta` or Black-76 Δ on F).
2. Find strikes \(K_c,K_p\) with call Δ ≈ +0.25 and put Δ ≈ −0.25 (spot-Δ vs forward-Δ **must be stated**; venue ticker is BS Δ).
3. Interpolate IV in strike or delta (linear in K ≠ linear in Δ).
4. \(RR=\sigma_c-\sigma_p\). Sign: crypto often \(RR<0\) (put vol > call vol) — empirical, not a theorem.
5. Do **not** mix expiries. Do **not** use a 20–30Δ bucket as “exact 25Δ” (that is PROXY; current V3.2 `iv_skew_25d` class).

Missing for VERIFIED crypto engine: which Δ (spot vs fwd vs NTD), interpolation kernel, bid vs mark IV. **No V3.2 Δ-solve chosen here.**

==================================================

SVI BASICS AND LIMITATIONS (arXiv:1204.0646)

Raw SVI total variance (paper eq. 3.1), \(k=\ln(K/F)\):

\[
w(k)=a+b\bigl(\rho(k-m)+\sqrt{(k-m)^2+\sigma^2}\bigr)
\]

with \(b\ge 0\), \(|\rho|<1\), \(\sigma>0\), and \(a+b\sigma\sqrt{1-\rho^2}\ge 0\) so \(w\ge 0\).

Limitations (paper, not blogs): raw SVI **can be butterfly/calendar arbitrageable**; SSVI / constrained calibration needed for static no-arbitrage (\(\partial_t w\ge 0\); density \(g(k)\ge 0\)). Inverse BTC options: \(k\) must use **forward** \(F=\) `underlying_price`, coin premium ≠ USD smile. Sparse crypto wings → unstable \(\rho,\sigma\). Fitting SPX ≠ fitting Deribit 0DTE.

**Do not implement SVI in this task.** FUTURE: OPTIONS_UPGRADE only after no-arb tests.

==================================================

PUT/CALL RATIO CONVENTIONS

Not Deribit-native. **State numerator/denominator.**

| ID | Definition | Valid when | Invalid when |
| --- | --- | --- | --- |
| PCR_VOL | put 24h volume / call 24h volume (or inverse) | same currency, same window | mixing coin vs USD volume; mixing expiries silently |
| PCR_OI | put OI / call OI | same unit (coin) | treating two-sided OI as “bearish” |
| Cboe PCR | equity options volume PCR | US listed equity | **NOT_APPLICABLE** as BTC PCR |

V3.2: MISSING named PCR. RESEARCH parameter = which PCR, not a source constant.

==================================================

OI CONCENTRATION

Derived: \(c_N=\sum_{i\in\mathrm{top}\,N} \mathrm{OI}_i / \sum \mathrm{OI}\) (or |GEX|). **N is empirical** (topic note used N=5 in GEX engine — **code constant, not Deribit**). Must fix: coin vs USD; one expiry vs all; calls+puts vs net.

==================================================

EXPIRY PINNING LIMITATIONS

Hypothesis: spot gravitates to max-OI / max-GEX strike near expiry. **Not** an exchange metric. Confounds: 08:00 UTC TWAP settlement (Deribit), dealer vs customer unknown, weekend, other venues. Cannot validate as EXACT from OI alone. RESEARCH_ONLY / MODEL_DEPENDENT.

==================================================

GEX / FLIP / VANNA / CHARM / DEALER (limitations only; formulas in `DERIBIT_OPTIONS.md`)

- GEX/flip: MODEL_DEPENDENT; dealer-short **assumption**; OI two-sided; BLOCKED as native; historical EXACT reconstruct BLOCKED.
- Vanna/charm: Haug; not in `greeks`; smile-ignorant if BS.
- Forward Greeks: ticker native; V3.2 spot r=0 recompute = PROXY.
- Dealer book: **BLOCKED**.

==================================================

IMPLIED MOVE

See `IMPLIED_MOVE.md`. Validity: A/B only if DVOL ingested; C needs ATM+year basis; D is market; E/F not crypto-native.

==================================================

DVOL

Insights methodology + API `public/get_volatility_index_data` (candles ts,o,h,l,c; resolution 1/60/3600/43200/1D; timestamps **ms**). Example values ~0.21 look **decimal vol** not 21% — unit must be confirmed live before joining to `mark_iv` percent. Strike-contribution algebra still PARTIAL vs Insights page truncation.

==================================================

SOURCE_NOTES:

Malz 677; Gatheral–Jacquier arXiv:1204.0646. Do not pirate textbooks.
