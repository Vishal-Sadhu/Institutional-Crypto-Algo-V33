# FUNDING PERPS

- **Topic:** Perpetual-futures funding (pricing, mark/index, venue mechanics)
- **Status:** RESEARCHED
- **Primary Source:**
  1. Academic — Damien Ackerer, Julien Hugonnier, Urban Jermann, "Perpetual Futures Pricing," *Mathematical Finance* (2025) / arXiv:2310.11771 (https://arxiv.org/abs/2310.11771). Discrete-time cash-flow and no-arbitrage price: eqs. (6)–(10). Ancestry: Shiller (1993); BitMEX inverse perps (Hayes 2016).
  2. Deribit (intelligence) — "Funding Specifications," Deribit Support (https://support.deribit.com/hc/en-us/articles/31424939178397-Funding-Specifications); Inverse Perpetual product page (https://deribit1692970334.zendesk.com/hc/en-us/articles/33675313506973-Inverse-Perpetual). BTC-PERPETUAL / ETH-PERPETUAL are inverse.
  3. Delta (execution) — "Perpetual Contracts Guide" (https://guides.delta.exchange/delta-exchange-user-guide/derivatives-guide/docs); "Fair Price Marking" (https://guides.delta.exchange/delta-exchange-user-guide/trading-guide/fair-price-marking.md). Current exchange schedule in that guide (effective 12:00 UTC 8-Sep-2025): discrete 8h snapshot, not minute-by-minute. IST times 05:30 / 13:30 / 21:30 = 00:00 / 08:00 / 16:00 UTC.
- **Secondary Source:** Delta support article 80001014551 (May 2024) describes an *older* regime (rate reset 8h but **exchange every minute**). Do not use it as current Delta settlement logic. He et al. (2024) is a special case of Ackerer et al.; not needed for venue formulas.

- **Exact Formula:**

  **A. No-arbitrage (Ackerer et al., linear perp).** Spot \(x_t\), futures \(f_t\). Long cash-flow over \([t,t+1]\):

  \[
  (f_{t+1}-f_t) - \kappa_t(f_t-x_t) - \iota_t x_t
  \]

  \(\kappa_t>0\): premium/anchoring intensity. \(\iota_t\): interest-rate differential. Costless entry \(\Rightarrow\)

  \[
  f_t = \frac{1}{1+\kappa_t}E^{Q_a}_t[f_{t+1}] + \frac{\kappa_t-\iota_t}{1+\kappa_t}\,x_t
  \]

  Under a no-bubble condition, \(f_t\) is the \(Q_a\)-expectation of spot sampled at a random time whose intensity is \(\kappa\). If \(\kappa_t=\iota_t\), then \(f_t=x_t\) (zero basis). **Venue clamp/damper** makes \(\kappa\) nonlinear in premium, so basis need not be zero.

  **B. Deribit inverse perp (BTC-PERPETUAL, ETH-PERPETUAL) — quoted as 8h rate, paid continuously.**

  \[
  \mathrm{Premium} = \frac{M-I}{I}
  \]

  \[
  F_{\mathrm{uncap}} = \max(0.00025,\,P) + \min(-0.00025,\,P)
  \]

  (same as: \(F=0\) if \(|P|\le 0.025\%\); else \(P-0.025\%\) if \(P>0.025\%\); else \(P+0.025\%\)).

  \[
  F = \mathrm{clip}(F_{\mathrm{uncap}},\, F_{\min},\, F_{\max})
  \]

  Caps (8h): BTC \(\pm 0.5\%\), ETH \(\pm 1\%\). Linear USDC perps: \(\pm 5\%\) (not V3.2 execution).

  \[
  \Delta t_{\mathrm{frac}} = \Delta t / 8\mathrm{h},\qquad
  \mathrm{Payment} = F \cdot Q \cdot \Delta t_{\mathrm{frac}}
  \]

  Accrual: every ms into session RSPL; cash at 08:00 UTC daily. Zero-sum, no venue fee.

  Mark:

  \[
  M = I + \mathrm{EMA}_{30s}(\tilde{m}-I)
  \]

  \(\tilde{m}\): mid bounded by best bid/ask.

  **C. Delta perpetual (BTCUSDT / ETHUSDT execution) — current official guide.**

  Instant premium (every minute):

  \[
  P_t = \frac{M_t - I_t}{I_t}
  \]

  \[
  \overline{P} = \mathrm{TWAP}_{8h}(P_t),\qquad
  \mathrm{IR} = 0.01\%\ \text{per 8h (stated; borrow-rate differential in principle)}
  \]

  \[
  F = \overline{P} + \mathrm{clamp}(\mathrm{IR}-\overline{P},\, +0.05\%,\, -0.05\%)
  \]

  i.e. \(F=\mathrm{IR}\) when \(\overline{P}\in[\mathrm{IR}-0.05\%,\ \mathrm{IR}+0.05\%]=[-0.04\%,\ 0.06\%]\);
  \(F=\overline{P}-0.05\%\) if \(\mathrm{IR}-\overline{P}<-0.05\%\);
  \(F=\overline{P}+0.05\%\) if \(\mathrm{IR}-\overline{P}>0.05\%\). Then apply contract cap (guide: typically \(1\%/8h\); older article cited \(0.1\%\) — **use live contract spec**).

  \(F\) is computed at 00:00 / 08:00 / 16:00 UTC from the *preceding* 8h TWAP and **locks for the next 8h**. Payment at the *next* snapshot:

  \[
  \mathrm{Payment} = Q \cdot I_{\mathrm{now}} \cdot F
  \]

  Matching engine snapshots open positions at the exchange time. Hold duration between snapshots does **not** pro-rate. Peer-to-peer, no venue fee. Some contracts use 1h/2h/4h intervals.

  Mark (fair-price marking; perp treated as an 8h roll):

  \[
  M = I + \mathrm{FairBasis},\qquad
  \mathrm{FairBasis} = I \cdot \%\mathrm{FairBasis} \cdot \frac{\tau}{365\cdot 86400}
  \]

  \(\%\mathrm{FairBasis}\): MA of 12 samples of annualized impact-mid basis, sampled every 5s; frozen if impact spread \(>\) maintenance margin. Impact mid = average of impact bid/ask at contract impact size.

- **Variables:**
  - \(M,I\): mark, index. \(f,x\): theoretical futures, spot.
  - \(P\): premium \((M-I)/I\). \(F\): funding rate (8h units unless noted).
  - \(Q\): position size (Deribit inverse: coin; Delta linear: contracts \(\times\) contract size).
  - \(\kappa,\iota\): academic premium intensity and interest term.
  - \(\tau\): time-to-expiry used in Delta fair basis (\(\approx 8h\) for a perp).

- **Assumptions:**
  - Funding is a **transfer** between longs and shorts, not a fee to the exchange (both venues).
  - Positive premium \(\Rightarrow\) incentive for shorts / disincentive for longs \(\Rightarrow\) perp pulled toward index (Ackerer \(\kappa\) mechanism; both venue docs).
  - Deribit \(F\) is an **instantaneous** 8h-equivalent of live \(M-I\). Delta \(F\) is a **locked TWAP** of past premium plus interest clamp — different objects.
  - Inverse vs linear: same sign of \(F\); payment currency differs (coin vs USDT).

- **Sign Convention:**
  - \(F>0\): **longs pay shorts**. Interpretation: perp rich vs index \(\Rightarrow\) **crowded long / long-carry expensive**.
  - \(F<0\): **shorts pay longs**. **Crowded short**.
  - \(P>0\) (\(M>I\)): perp at a **premium** (positive basis). \(P<0\): **discount**.
  - V3.2 (Batch 1 M2): positive \(F\) is **bearish/contrarian** for *new* longs; negative \(F\) is **bullish/contrarian** for *new* shorts. Matches venue cash-flow, not "positive funding = bullish momentum."

- **Basis relationship:**
  - Quoted basis: \(B = M-I\) or \(P=(M-I)/I\). V3.2 ticker `basis` = \((M-I)/I\cdot 100\).
  - Deribit: \(F\) is a damped, capped function of **live** \(P\); \(|P|\le 0.025\%\Rightarrow F=0\).
  - Delta: \(F\) tracks 8h \(\overline{P}\) toward \(\mathrm{IR}=0.01\%/8h\); live \(P\) can disagree with locked \(F\) intra-interval.
  - Academic: without clamp, \(\iota=\kappa\) \(\Rightarrow\) \(B=0\); clamps create a no-arbitrage band (Dai et al. 2025).

- **OI / funding interaction (interpretation, not a venue identity):**
  - Exchange OI is two-sided (long OI = short OI). Level of OI does not identify which side is "crowded"; **\(F\) (and \(P\)) is the crowding price**.
  - Rising OI + \(F>0\): new risk is being added while longs pay \(\Rightarrow\) long crowding can persist.
  - Rising OI + \(F<0\): short crowding.
  - Falling OI + extreme \(|F|\): unwind / squeeze more likely than fresh crowding.
  - V3.2 stores `delta_oi_usd` / `deribit_oi_usd` separately from rates; no joint OI\(\times F\) feature exists.

- **Funding velocity:**
  - Define \(\dot F \approx (F_t-F_{t-\Delta})/\Delta\) on a causal window (past-only).
  - Deribit: \(\dot F\) tracks \(\dot P\) (instantaneous). Rising \(\dot F>0\): premium expanding (longs more crowded).
  - Delta: \(F\) is **flat for ~8h**, so intra-interval \(\dot F=0\); velocity lives in **predicted next** \(\overline{P}\) / live ticker premium, not in locked \(F\).
  - Not an official field. Finite-difference of 25s polls is a **proxy**.

- **Squeeze / crowding edge cases:**
  - Long squeeze: dump + \(F\gg 0\) (longs still paying) + OI dropping.
  - Short squeeze: rally + \(F\ll 0\) flipping toward \(0/+\).
  - Damper/clamp: Deribit \(F=0\) in a 5 bp band — "zero funding" is not "no premium." Delta \(F=\mathrm{IR}\) over a wide \(\overline{P}\) band — "0.01%" is not "flat book."
  - Cap binding: \(F\) stops rising while \(P\) can still blow out (liquidation/mark still uses \(M\)).
  - Deribit continuous vs Delta snapshot: closing 1s before Delta snapshot avoids that payment; Deribit still accrues every ms.
  - Cross-venue: same-sign \(F\) is confirmation; opposite signs = dislocation, not a single "true" crowding state.
  - Illiquid Delta book: fair-basis freeze (impact spread \(>\) MM) \(\Rightarrow\) stale \(M\) \(\Rightarrow\) distorted \(P\).

- **Sampling / Timestamp Requirements:**
  - Record venue \(F\), \(M\), \(I\), \(P\), OI, and **next exchange time** with venue time when available.
  - Delta: sample at least every minute for premium reconstruction; **must** know the 00:00/08:00/16:00 UTC (or product-specific) snapshot. `next_funding` is meaningful.
  - Deribit: \(F(t)\) is a path; true payment is \(\int F(s)\,ds/8h\). A 25s poll is a subsample of a ms process.
  - Do not mix 8h-locked Delta \(F\) with instantaneous Deribit \(F\) without labeling.
  - Do not difference \(F\) across reconnects/gaps.
  - V3.2 `rate_annual = rate * 3 * 365 * 100` assumes three 8h periods/day — valid as an APR convention for both 8h-quoted rates, **not** a Deribit settlement count.

- **Limitations:**
  - Venues differ in damper vs interest-clamp, continuous vs snapshot, inverse vs linear. \(\beta\)/carry is not portable.
  - Caps, IR, impact size, and interval can change by contract without a code change.
  - Hidden: insurance-fund socialized loss, ADL — not in \(F\).
  - Reconstructing Delta \(F\) needs the full 8h minute TWAP; V3.2 does not store it.
  - ccxt `nextFundingDatetime` on Deribit is **not** a cash-settlement instant (funding is continuous).

- **V3.2 Data Mapping:**
  - **Delta (execution):** `_poll_funding_oi` REST `fetch_funding_rate` ~25s \(\to\) `FundingSnapshot.{rate, rate_annual, next_funding}`; ticker WS `funding_rate`, `mark`, `index`, `basis=(mark-index)/index*100`. Raw: `channel=funding` payload `{rate, rate_annual, next_funding}`. Feature: `delta_funding_rate` (event-driven, TTL 30s). OI: `delta_oi_usd` (TTL 10s).
  - **Deribit (confirmation only):** same poll \(\to\) `FundingSnapshot` on `BTC-PERPETUAL`/`ETH-PERPETUAL`. Feature: `deribit_funding_rate`. Event-risk gate uses **Deribit** `next_funding` vs `block_funding_window_min` (default 2 min).
  - Scoring heuristic (`main_async.build_score_inputs`): Delta ticker `funding_rate` only — \(|fr|<10^{-4}\to 60\), \(fr>10^{-3}\to 35\) (crowded long), \(fr<-5\cdot 10^{-4}\to 65\) (crowded short). Cross-ex M2: negate rate so \(F>0\) is bearish.
  - **Not stored:** minute premium path, damper/clamp internals, Deribit ms accrual, Delta impact book, predicted-next \(\overline{P}\).

- **Exact vs Proxy:**
  | Quantity | Verdict |
  |---|---|
  | Venue-published \(F\) as stored | **Exact** (quoted 8h rate from API) |
  | Deribit payment path \(\int F\,ds\) | **Proxy** (25s samples, not ms) |
  | Delta payment at snapshot | **Exact in principle** if position is open at `next_funding`; V3.2 does not simulate the snapshot cash-flow |
  | Reconstruct \(F\) from \(M,I\) | Deribit: **exact** if live \(M,I\) + damper + cap; Delta: **proxy** without 8h minute TWAP + IR + cap |
  | `rate_annual` | **Convention** (\(3\times 365\)), not a venue field |
  | Crowding / squeeze / \(\dot F\) | **Proxy / interpretation** |
  | Deribit `next_funding` as a hard settlement window | **Proxy** (continuous funding). Delta `next_funding` is the real snapshot time |
  | Static book imbalance / CVD as funding | **Not funding** |

- **Implementation Status:** NOT_IMPLEMENTED (research note only; existing scoring/event-risk unchanged)
- **Validation Status:** NOT_VALIDATED
- **Notes:** Execution policy unchanged: Delta = execution; Deribit = intelligence/confirmation. No trading-code change from this note. For LIVE event-risk, prefer Delta snapshot times for execution-venue funding; Deribit `next_funding` remains a confirmation/proxy clock.
