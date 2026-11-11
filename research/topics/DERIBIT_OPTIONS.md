# DERIBIT OPTIONS

- **Topic:** Deribit inverse BTC/ETH options — Black-76 pricing, Greeks, IV, GEX
- **Status:** RESEARCHED
- **Primary Source:**
  1. Deribit, "Inverse Options" (https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options) — European, cash-settled, coin-quoted; published inverse formula; displayed IV uses **forward** not index; vol orders use **Black's model** with the forward.
  2. Deribit API `public/ticker` (https://docs.deribit.com/api-reference/market-data/public-ticker) — `mark_iv`, `bid_iv`, `ask_iv`, `underlying_price`, `interest_rate`, `greeks.{delta,gamma,vega,theta,rho}`; BS delta vs NTD; θ = min(1-day, lifetime); Γ/ν/ρ = standard BS, unadjusted. No vanna/charm.
  3. Deribit API `public/get_book_summary_by_currency` (https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency) — chain snapshot: `mark_price`, `mark_iv`, `underlying_price`, `open_interest`, bid/ask. **No greeks, no bid_iv/ask_iv.**
  4. Deribit, "Settlement" (https://support.deribit.com/hc/en-us/articles/29734325712413-Settlement) — 08:00 UTC expiry; delivery = 30 min TWAP of index, 07:30–08:00 UTC, snapshot every 4 s.
  5. Deribit, "Delta decay during settlement" (https://support.deribit.com/hc/en-us/articles/25944751433757-Delta-decay-during-settlement) — last 30 min: book delta decays linearly to 0 (API too).
  6. Fischer Black, "The Pricing of Commodity Contracts," *Journal of Financial Economics* 3 (1976) 167–179, doi:10.1016/0304-405X(76)90024-6 — Black-76.
  7. Fischer Black and Myron Scholes, "The Pricing of Options and Corporate Liabilities," *Journal of Political Economy* 81(3) (1973) 637–654 — first-order Greeks Deribit calls "standard Black Scholes."
  8. Espen Gaarder Haug, *The Complete Guide to Option Pricing Formulas*, 2nd ed., McGraw-Hill (2007), §§2.1.5–2.1.7 — Vanna = DdeltaDvol; Charm = DdeltaDtime. Not a Deribit field.
  9. Allan M. Malz, "Estimating the Probability Distribution of the Future Exchange Rate from Option Prices," *Journal of Derivatives* 5(2) (1997) 18–36, doi:10.3905/jod.1997.407988. Explicit RR algebra: Malz, FRBNY Staff Report 677 (2014) (https://www.newyorkfed.org/research/staff_reports/sr677.html).
- **Secondary Source:** Alexander, Chen, Imeraj, "Valuation and hedging of cryptocurrency inverse options," *Quantitative Finance* 24(7) (2024) — inverse = vanilla under the forward-numéraire; coin premium maps to USD by \(V^{\mathrm{USD}}=F\,V^{\mathrm{coin}}\). Not the venue formula. Deribit DVOL (https://insights.deribit.com/exchange-updates/dvol-deribit-implied-volatility-index/) is a 30-day model-free IV index; V3.2 does not consume it.

- **Exact Formula:**

  **Contract (Deribit Inverse Options).** European, cash-settled, multiplier = 1 coin. Premium in coin. Settlement example: ITM call with \(S=125000\), \(K=100000\) pays \((S-K)/S=0.2\) BTC. Put with \(S=2500\), \(K=5000\) pays \((K-S)/S=1\) ETH. Payoff in coin:

  \[
  C_T=\frac{\max(S_T-K,0)}{S_T},\qquad P_T=\frac{\max(K-S_T,0)}{S_T}
  \]

  Delivery \(S_T\): 30 min TWAP of the Deribit index, 07:30–08:00 UTC.

  **Deribit published inverse formula** (verbatim variables). \(X\)=index, \(K\)=strike, \(F\)=expiry forward, \(\sigma\)=IV, \(T\)=years, \(N=\Phi\):

  \[
  C = X\,N(d_1)-K\,N(d_2)\,e^{-RT},\qquad
  P = K\,N(-d_2)\,e^{-RT}-X\,N(-d_1)
  \]
  \[
  d_1=\frac{\ln(X/K)+(R+\sigma^2/2)T}{\sigma\sqrt{T}},\qquad
  d_2=d_1-\sigma\sqrt{T},\qquad
  R=\ln(F/X)/T
  \]

  \(T\) includes hours: expiry in 1 day 17 hours \(\Rightarrow T=(1+17/24)/365=0.00468\). Displayed IV and vol orders: **Black's model with \(F\)**, not \(X\). Because \(e^{-RT}=X/F\), this is **undiscounted Black-76 scaled by \(X/F\)** (coin premium \(\approx C_{\mathrm{USD}}/F\)).

  **Black-76 (Black 1976), USD/futures numéraire.** Same \(F,K,\sigma,T\); \(r\) = discount (often 0 in crypto):

  \[
  d_1=\frac{\ln(F/K)+\tfrac12\sigma^2 T}{\sigma\sqrt{T}},\qquad d_2=d_1-\sigma\sqrt{T}
  \]
  \[
  C_{\mathrm{USD}}=e^{-rT}[F N(d_1)-K N(d_2)],\qquad
  P_{\mathrm{USD}}=e^{-rT}[K N(-d_2)-F N(-d_1)]
  \]

  **Delta, Gamma, Vega, Theta (Deribit ticker = venue BS).** Individual-expiry `greeks.delta` is **Black-Scholes delta**, not NTD. Γ, ν, ρ: "standard Black Scholes without adjustments" (no smile). With \(S\) spot (or \(F\)), \(q=0\), \(r=0\) (crypto default):

  \[
  \Delta_{\mathrm{call}}=N(d_1),\quad
  \Delta_{\mathrm{put}}=N(d_1)-1
  \]
  \[
  \Gamma=\frac{n(d_1)}{S\sigma\sqrt{T}},\quad
  \nu=\frac{S\,n(d_1)\sqrt{T}}{100}\ \text{(per 1 vol-point)}
  \]
  \[
  \Theta_{\mathrm{day}}=\frac{1}{365}\left(-\frac{S\,n(d_1)\sigma}{2\sqrt{T}}\mp r K e^{-rT}N(\pm d_2)\right)
  \]

  Deribit **displays** \(\Theta=\min(\Theta_{\mathrm{1d}},\Theta_{\mathrm{lifetime}})\). Sub-1-day, venue θ ≠ textbook 1-day BS θ.

  **NTD (account, not ticker):**
  \[
  \mathrm{NTD}=\Delta_{\mathrm{BS}}-\text{option mark (coin)},\quad
  \Delta_{\mathrm{Total}}=\mathrm{NTD}_{\mathrm{options}}+\text{futures coin position}
  \]
  Last 30 min of expiry: API delta decays linearly to 0; NTD uses decayed mark.

  **Vanna, Charm (Haug; not on Deribit ticker).** \(n=\phi\). Vanna \(=\partial\Delta/\partial\sigma=\partial\nu_{\mathrm{raw}}/\partial S\):

  \[
  \mathrm{Vanna}=-\frac{n(d_1)\,d_2}{\sigma}
  \]

  Charm \(=\partial\Delta/\partial t\) (calendar; Haug DdeltaDtime). V3.2 / \(r=q=0\):

  \[
  \mathrm{Charm}=\frac{n(d_1)\,d_2}{2T}
  \]

  General \(r\neq 0\): \(\mathrm{Charm}=-n(d_1)\,(2rT-d_2\sigma\sqrt{T})/(2T\sigma\sqrt{T})\).

  **Implied volatility.** \(\sigma_{\mathrm{mark}}\) solves the inverse/Black formula to `mark_price`. `bid_iv`/`ask_iv` from bid/ask (ticker only). Smile: \(\sigma(K,T)\) at one snapshot. Skew: OTM-put IV vs OTM-call IV. Term structure: \(\sigma_{\mathrm{ATM}}(T)\). Deribit DVOL is a separate 30-day variance-swap-style index, not per-strike IV.

  **25Δ risk reversal (Malz).** FX/OTC quote in call-delta space (\(\delta=0.25\) = 25Δ call, \(\delta=0.75\) = 25Δ put):

  \[
  RR_{25}=\sigma(t,0.25,T)-\sigma(t,0.75,T)=\sigma_{25\Delta\mathrm{call}}-\sigma_{25\Delta\mathrm{put}}
  \]

  \(RR_{25}<0\): put vol > call vol (crash/put skew). Exact 25Δ needs a **per-expiry** strike solve for \(|\Delta|=0.25\). Butterfly: \(BF_{25}=\tfrac12(\sigma_{25c}+\sigma_{25p})-\sigma_{\mathrm{ATM}}\). Deribit does **not** publish RR.

  **GEX (not a Deribit field; dealer-short heuristic).** Per strike, \(\mu\)=multiplier (1 coin), \(S\)=spot:

  \[
  \mathrm{GEX}_{\mathrm{call}}=-\gamma\cdot\mathrm{OI}\cdot\mu\cdot S^2,\qquad
  \mathrm{GEX}_{\mathrm{put}}=+\gamma\cdot\mathrm{OI}\cdot\mu\cdot S^2
  \]

  Net \(=\sum\mathrm{GEX}\). Assumption: dealers short retail. Net \(>0\): dealer long gamma → buy dips / sell rips (pin). Net \(<0\): dealer short gamma → chase (trend). V3.2: above flip + positive GEX = supportive; below flip + negative GEX = resistance/trending.

  **Gamma flip / zero-gamma.** Sort listed strikes \(K_1<\cdots<K_n\), \(g_i=\) net GEX at \(K_i\). Cumulative \(C_i=\sum_{j\le i}g_j\). Genuine flip only on a sign change \(C_{i-1}C_i<0\):

  \[
  K_{\mathrm{flip}}=K_{i-1}+\frac{|C_{i-1}|}{|C_{i-1}|+|C_i|}(K_i-K_{i-1})
  \]

  Exact if a listed \(C_i=0\) (`EXACT_ZERO`); else `INTERPOLATED_ZERO_CROSS`. **No cross ⇒ no flip** (`NO_ZERO_CROSS`, flip = 0). Do not use nearest-\(|\mathrm{GEX}|\) as flip.

  **OI concentration / strike–expiry.** Concentration = share of \(\sum|g_i|\) in the top \(N\) strikes (\(N=5\)). Walls = max-\(|\mathrm{GEX}|\) or max-OI strikes. Expiry buckets: 0–7d / 7–30d / 30–90d. Eligible chain: \(24\mathrm{h}\le\tau\le 90\mathrm{d}\), OI \(\ge 10\) contracts.

- **Variables:** \(X\) index, \(F\) forward (`underlying_price`), \(K\), \(T\) years, \(\sigma\), \(R=\ln(F/X)/T\), \(r\) (V3.2 \(=0\)), \(S\) spot used in GEX \(S^2\), OI in **coin** for options.

- **Assumptions:**
  - European, lognormal forward, constant \(\sigma\) **per strike** (smile is a family of BS IVs).
  - Inverse coin PnL \(\neq\) USD PnL ⇒ NTD \(\neq\) BS delta.
  - Dealer-short GEX is an **assumption**, not observed dealer books. OI is two-sided.
  - V3.2 analytic Greeks use **spot** and \(r=0\), not Deribit's \(F\) — mismatch when basis \(\neq 0\).

- **Sign Convention:**
  - Call \(\Delta\in(0,1)\), put \(\Delta\in(-1,0)\). Long option: \(\Gamma,\nu>0\), \(\Theta<0\) (usual).
  - Vanna: OTM put often \(d_2<0\Rightarrow\mathrm{Vanna}>0\) on the long option; portfolio sign comes from OI aggregation (no dealer-short flip on vanna/charm USD, unlike GEX).
  - GEX: **negative call, positive put**. Net \(>0\) supportive above flip; net \(<0\) resistance below flip.
  - \(RR_{25}=\sigma_c-\sigma_p\); crypto usually **negative**. V3.2 `iv_skew_25d` uses the same difference on a 20–30Δ band.

- **Required Data:** Per instrument: mark, bid/ask, `mark_iv`, (ticker) greeks, OI, volume, `underlying_price`, expiry, strike, call/put, `timestamp`, `state`. Chain-wide: all listed strikes/expiries. Forward \(F\) for exact Black-76. Deribit does **not** publish vanna, charm, GEX, RR, or a smile fit.

- **Sampling / Timestamp Requirements:**
  - Intelligence TTL **5 s** (`TTL.OPTIONS_CHAIN` = `TTL.DERIBIT_FRESHNESS` = 5000). REST book-summary poll **2 s**.
  - Ticker `timestamp` is ms since epoch. V3.2 option rows stamp ingest `_now_ms()`.
  - Stale Deribit chain \(>5\) s ⇒ fail-closed (**NO TRADE**). `state≠open`: do not use as a live book.
  - Last 30 min: venue delta is decayed; skip or treat as settlement.
  - \(T\): keep intra-day hours; do not round to calendar days.
  - Smile / RR: same snapshot, **same expiry**; do not mix timestamps or expiries.

- **Edge Cases:**
  - \(T\to 0\): \(\Gamma,\nu\) explode; venue θ switches to lifetime; delta → 0 over the 30 min TWAP window.
  - \(iv\le 0.001\) or \(T\le 1/365\): V3.2 GEX skips the strike.
  - Wide bid–ask: `mark_iv` is a model mid, not tradable.
  - No cumulative GEX sign change: flip undefined (0).
  - USDC linear options: different quoting; V3.2 uses inverse BTC/ETH.
  - OI units: options = coin; inverse perps = USD (`open_interest` docs).

- **Limitations:**
  - BS Greeks ignore smile (sticky-strike vs sticky-delta). True vanna/volga need a surface.
  - GEX is a positioning heuristic; no customer vs dealer split.
  - Spot-not-forward \(d_1\) biases near-dated deltas when \(F\neq X\).
  - 20–30Δ bucket, mixed expiries ≠ solved 25Δ RR.
  - IV rank from \(\le 252\) in-process ATM samples is not DVOL / 1y rank.
  - Book-summary chain **omits greeks**; live Δ/Γ used in GEX are usually **recomputed**, not venue ticker Greeks.
  - Deribit is **intelligence / confirmation only**. Execution venue remains Delta.

- **V3.2 Data Mapping:**
  - Capture: `DeribitAdapter._stream_options_chain` → `public/get_book_summary_by_currency` (`kind=option`), fallback `fetch_tickers`. Parse → `OptionStrike`: `iv` from `mark_iv` (if \(>1.5\), treat as percent); `underlying`; OI; bid/ask/mark; `greeks.*` if present (usually absent). `oi_usd = oi * underlying`. `spot_ref` = mean of row `underlying_price`. Raw: `normalize_options`.
  - Features (5 s grid): `deribit_atm_iv` = mean IV of 3 **calls nearest spot**; `deribit_net_oi_usd` = call_oi_usd − put_oi_usd; `deribit_call_volume_ratio`; `deribit_gamma_flip`; `deribit_net_gex_usd`. Feature GEX uses stored `gamma` (often 0 on book-summary).
  - GEX engine (`analytics/dealer_gex.py`): eligible 24 h–90 d, min OI 10, skip \(T\le 1/365\). Recompute BS Greeks on **spot**, `risk_free_rate=0`. Prefer venue greek if \(|\mathrm{greek}|>10^{-18}\); else analytic. Vanna/charm almost always analytic. GEX dealer-short \(S^2\). Flip: interpolated cumulative zero-cross. Live `flip_valid` **only** if Deribit and Delta both have a genuine cross and \(|K_{\mathrm{DRB}}-K_{\Delta}|/S\le 0.40\%\). Never treat Delta GEX as the primary flip. Deribit-only GEX may score; flip is not "real" until confirmed.
  - Scoring: `dealer_gex_score` from net GEX + flip distance + top-5 concentration; `vanna_charm` separate bucket. Options-flow weight 0.
  - Policy: **Delta = execution venue; Deribit = intelligence/confirmation.** No Deribit option orders.

- **Exact vs Proxy:**
  | Quantity | Verdict |
  |---|---|
  | Inverse contract, coin payoff, \(R=\ln(F/X)/T\), Black vol-orders on \(F\) | **Exact** (Inverse Options page) |
  | `mark_iv`, `mark_price`, `underlying_price`, OI, bid/ask from book-summary | **Exact** venue fields |
  | Ticker `greeks.{delta,gamma,vega,theta,rho}`, `bid_iv`, `ask_iv` | **Exact** venue fields; **not** on the V3.2 book-summary poll |
  | NTD / \(\Delta_{\mathrm{Total}}\) / 30 min delta decay | **Exact** Deribit account convention; **not** stored in V3.2 |
  | Algebra: published inverse price \(\equiv\) Black-76 scaled by \(X/F\) | **Exact** (derived identity, same page) |
  | V3.2 BS \(\Delta,\Gamma,\nu,\Theta\) (spot, \(r=0\)) | **Derived** (proxy for venue Greeks) |
  | Vanna, Charm | **Derived** (Haug; Deribit does not publish) |
  | GEX, gamma flip, concentration, dealer-short sign | **Derived** (not exchange) |
  | Dual-venue flip agreement \(\pm 0.40\%\) | **Derived** gate |
  | 25Δ RR (`iv_skew_25d`: mean IV of \(\lvert\Delta\rvert\in[0.20,0.30]\), mixed expiries) | **Proxy** |
  | Feature `deribit_atm_iv` (3 nearest-spot calls) | **Proxy** |
  | GEX `iv_atm` (\(\lvert\Delta\rvert\in[0.45,0.55]\)) | **Proxy** (different ATM than the feature) |
  | IV rank (rolling \(\le 252\) ATM samples) | **Proxy** |
  | Term structure (`gex_by_expiry` / 0–7d / 7–30d / 30–90d) | **Partial** (not DVOL / forward vol) |
  | Smile surface (SVI etc.) | **Not implemented** |

- **Implementation Status:** RESEARCHED (GEX/IV already run as intelligence; this note does not change trading code)
- **Validation Status:** NOT_VALIDATED (as a research spec; GEX integrity tests exist separately)
- **Notes:** Execution policy unchanged: Delta = execution; Deribit = intelligence/confirmation. Classification index (native vs GEX/vanna/charm): `research/topics/OPTIONS_SURFACE_CLASSIFICATION.md`. Implied-move conventions: `research/topics/IMPLIED_MOVE.md`. This topic remains the formula source.
