# OFI

- **Topic:** Order Flow Imbalance (OFI)
- **Status:** RESEARCHED
- **Primary Source:** Rama Cont, Arseniy Kukanov, Sasha Stoikov, "The Price Impact of Order Book Events," *Journal of Financial Econometrics* 12(1):47–88 (2014). Working paper / identical math: arXiv:1011.6402 (https://arxiv.org/abs/1011.6402), SSRN 1712822. Formula taken from arXiv §2.1 (eq. for \(e_n\), \(OFI_k\), \(\Delta P_k\)) and §2.2–2.3 (eqs. 1–2).
- **Secondary Source:** None used as mathematical authority. (Journal page: https://ideas.repec.org/a/oup/jfinec/v12y2014i1p47-88.html)

- **Exact Formula:**

  Level-I quote observation \(n\) is \((P^B_n, q^B_n, P^A_n, q^A_n)\). Contribution of the transition \(n-1 \to n\):

  \[
  e_n
  = I_{\{P^B_n \ge P^B_{n-1}\}} q^B_n
  - I_{\{P^B_n \le P^B_{n-1}\}} q^B_{n-1}
  - I_{\{P^A_n \le P^A_{n-1}\}} q^A_n
  + I_{\{P^A_n \ge P^A_{n-1}\}} q^A_{n-1}
  \]

  Equivalently, bid/ask event contributions (same algebra, expanded by price-move cases):

  \[
  \begin{aligned}
  e^B_n &=
    I_{\{P^B_n > P^B_{n-1}\}} q^B_n
    - I_{\{P^B_n < P^B_{n-1}\}} q^B_{n-1}
    + I_{\{P^B_n = P^B_{n-1}\}} (q^B_n - q^B_{n-1}) \\
  e^S_n &=
    I_{\{P^A_n < P^A_{n-1}\}} q^A_n
    - I_{\{P^A_n > P^A_{n-1}\}} q^A_{n-1}
    + I_{\{P^A_n = P^A_{n-1}\}} (q^A_n - q^A_{n-1}) \\
  e_n &= e^B_n - e^S_n
  \end{aligned}
  \]

  Events occur at times \(\tau_n\). \(N(t)=\max\{n:\tau_n\le t\}\). Over a clock interval \([t_{k-1},t_k]\):

  \[
  OFI_k = \sum_{n=N(t_{k-1})+1}^{N(t_k)} e_n
  \]

  Mid-price change in ticks over the same grid:

  \[
  \Delta P_k = (P_k - P_{k-1})/\delta,\qquad P_k=(P^B+P^A)/2\text{ at }t_k
  \]

  Stylized impact (paper eq. 1) and empirical specification (eq. 2):

  \[
  \Delta P = \frac{OFI}{2D}+\epsilon,\qquad
  \Delta P_k = \beta\, OFI_k + \epsilon_k
  \]

  Grouped identity (same paper): \(OFI = L^b - C^b - M^s - L^s + C^s + M^b\).

- **Variables:**
  - \(P^B,q^B\): best bid price and queue size (shares / contracts).
  - \(P^A,q^A\): best ask price and queue size.
  - \(I_{\{\cdot\}}\): indicator (1 if true, else 0).
  - \(e_n\): signed size contributed by one best-quote event (same units as \(q\)).
  - \(\tau_n, N(t)\): event clock.
  - \(OFI_k\): net signed size over \([t_{k-1},t_k]\).
  - \(\delta\): tick size; \(\Delta P_k\): mid change in ticks.
  - \(D\): stylized depth per tick beyond BBO (model, not a data field).
  - \(\beta\): price-impact coefficient (empirically \(\propto 1/\text{depth}\)).
  - \(L^{b/s}, C^{b/s}, M^{b/s}\): limit add / cancel / market volume on bid or ask.

- **Assumptions:**
  1. Original construct is **Level I only**: every change to best bid/ask price or size is observed (TAQ quote stream). L2/L3 not used in the original estimator.
  2. Between two consecutive *observed* quotes, the contribution \(e_n\) treats the net BBO change as one event. Exact reconstruction of \(L,C,M\) separately is not required.
  3. Stylized model: constant depth \(D\) off-touch; limit/cancel activity only at BBO. Real books violate this; eq. 2 is statistical.
  4. Hidden liquidity is invisible; OFI is displayed-book only.
  5. Aggregation on a uniform clock (paper: \(\Delta t=10\) s; robustness from ~0.5 s to 10 min). Contemporaneous regression \(\Delta P_k \sim OFI_k\) (not a lagged predictor unless re-specified).
  6. One liquid continuous LOB (equities in the paper). Crypto perps: same algebra if a complete BBO event stream exists.

- **Sign Convention:**
  - \(e_n>0\): net **buy pressure** (size added at bid and/or removed at ask).
  - \(e_n<0\): net **sell pressure** (size added at ask and/or removed at bid).
  - \(\beta>0\): positive \(OFI_k\) associated with positive mid-tick change.
  - Not the same as static queue imbalance \((q^B-q^A)/(q^B+q^A)\).

- **Required Data:**
  - **Original (exact):** event-complete **L1** BBO stream: every update of \((P^B,q^B,P^A,q^A)\) with event time \(\tau_n\). Trades are already embedded (they shrink the opposite queue). **L2 not required. L3 (order IDs / add-cancel-trade flags) not required.**
  - **L2:** sufficient only if the book always exposes the current best level; deeper levels are unused by original OFI.
  - **L3:** would allow classifying \(L,C,M\) but is not part of the CKS estimator.

- **Sampling / Timestamp Requirements:**
  - Event clock first, then sum \(e_n\) inside each \([t_{k-1},t_k]\). Do not skip intermediate BBO updates.
  - Paper timestamps rounded to 1 s; they still used **all quote updates**, then aggregated to 10 s.
  - Need monotonic event order. Venue `source_ts` preferred over ingest wall clock.
  - If snapshots are coalesced (e.g. 500 ms publish), multiple events collapse into one \(e_n\) → **proxy**, not original OFI.

- **Edge Cases:**
  - Unchanged BBO: \(e_n=0\) (both indicators fire on each side: \(q_n-q_{n-1}\)).
  - Bid up: \(e^B_n=q^B_n\) (full new bid size). Bid down: \(e^B_n=-q^B_{n-1}\) (full old bid size removed). Ask down: \(e^S_n=q^A_n\). Ask up: \(e^S_n=-q^A_{n-1}\).
  - Locked/crossed book: formula still defined; treat as data error / exclude for crypto perps.
  - Missing size (0) or missing one side: undefined; drop the transition.
  - First snapshot of a stream: no \(e_1\).
  - Reconnect / gap: do not difference across a gap; reset previous quote.
  - Tick size \(\delta\): perps may be sub-tick; \(\Delta P_k\) can stay in price units if \(\delta\) is not a contract tick.

- **Limitations:**
  - Completeness of the quote stream dominates accuracy. Coalesced L2 snapshots bias \(OFI_k\) (missed intra-interval adds/cancels).
  - Hidden / iceberg size omitted.
  - Contemporaneous \(\Delta P\sim OFI\) is partly mechanical when price-changing events are included (paper footnote: \(R^2\) falls but stays 35–60% if those events are dropped).
  - Equities TAQ vs crypto WS: different matching, batching, and tick rules. \(\beta\) is not transferable across venues without re-estimation.
  - Original OFI is **not** trade CVD and **not** static book imbalance.

- **V3.2 Data Mapping:**
  - **Execution venue (Delta):** official WS `ob_l2` = top 15 depth, **publish interval 500 ms** (`adapters/delta_ws_marketdata.py`). Parsed to `OrderBookSnapshot.bids[0]/asks[0]` = \((P^B,q^B,P^A,q^A)\). Also BBO channel with `bid_size`/`ask_size`. Raw store: `channel=orderbook`, payload `{bids:[[px,sz],...], asks:[...], ts_ms}` via `normalize_orderbook`. Snapshot `ts_ms` is **ingest** (`_now_ms()`); L2 parse has venue `ts_us` on the WS message but it is not the CKS event clock of every quote.
  - **Intelligence / confirmation (Deribit):** `watch_order_book(symbol, limit=50)` snapshots, not a guaranteed event-complete BBO stream. Same L1 extraction from `bids[0]/asks[0]`. Deribit OFI, if ever computed, is confirmation-only; **no Deribit execution**.
  - **Existing Phase 6 feature `delta_book_imbalance` / `deribit_book_imbalance`:** \((\sum q^B-\sum q^A)/(\sum q^B+\sum q^A)\) over captured depth at a **1 s grid**. That is **static multi-level queue imbalance**, not CKS OFI.
  - **L3:** not captured (no order-id add/cancel/trade feed).
  - **Trades:** captured separately (CVD); CKS OFI does not add tape on top of BBO events (double-count).

- **Exact vs Proxy:**
  **Proxy only. V3.2 cannot implement original CKS OFI exactly.**

  Reason: original \(OFI_k\) sums \(e_n\) over **every** best-quote event. V3.2 stores **time-coalesced L2 snapshots** (Delta ~500 ms; Deribit ccxt book snapshots) plus ingest timestamps. Applying \(e_n\) between consecutive stored snapshots is a **snapshot-to-snapshot OFI proxy**.

  Snapshot-to-snapshot CKS \(e_n\) on Delta L1 is **Wave 1A** (below). Deribit OFI remains unimplemented (confirmation-only if ever added). Do not substitute `*_book_imbalance` for OFI.

- **Implementation Status:** PHASE1B_WAVE1A_IMPLEMENTED_PROXY_ONLY (shadow Phase 6 features; not event-complete CKS).
- **Validation Status:** HARNESS_VALIDATED (Wave 1A + Phase 6F); not Batch-1 / not production-scored.
- **V3.2 Wave 1A (code):**
  - **Feature:** `delta_ofi_l1_snapshot_proxy_1s` — **IMPLEMENTED**. Snapshot-to-snapshot CKS \(e_n\) summed on the Phase 6 **1 s** grid (`features/microstructure.py` `cks_l1_e`, `features/feature_builder.py`).
  - **Companion:** `delta_ofi_proxy_accel_1s` = \(\widehat{OFI}_k-\widehat{OFI}_{k-1}\) when both buckets REAL and continuity holds; else MISSING (never 0-fill).
  - **Also shipped (not OFI):** `delta_l1_microprice_dev` (DERIVED, unit **relative_fraction** \((m^\mu-m)/m\)), `delta_l1_queue_pressure` (DERIVED, L1-only; not `delta_book_imbalance`).
  - **Ordering:** `INGEST_ORDERED_PROXY` (`seq_global` / ingest `event_ts_ms`). Do **not** sort by unresolved Delta book/trade venue timestamps.
  - **Provenance:** **PROXY**. Exact / event-complete CKS OFI = **BLOCKED** (coalesced public L2/L1, no public venue sequence id).
  - **Clocks:** Delta book/trade venue timestamp **units UNRESOLVED**. Ingest time is **not** venue event time.
  - **Continuity:** gap / reconnect / `transition_break` / **invalid L1** clear previous accepted L1, in-bucket OFI accumulator, and previous closed OFI used for acceleration. First valid snapshot after a break is **baseline-only**. Valid A → Invalid B → Valid C does **not** emit A→C \(e_n\).
  - **True zero vs MISSING:** a valid observed unchanged-BBO transition may yield numeric `0.0` REAL. No previous snapshot, no valid transition, gap/break, or invalid book → value NULL / MISSING (or STALE/GAP), **not** fake zero.
  - **Tape:** **not** included in CKS OFI math (CVD/velocity remain separate Phase 6 flow features).
  - **Not inferred:** exact cancellations, spoofing, hidden/iceberg liquidity (no L3).
- **Notes:** Execution policy unchanged: Delta = execution; Deribit = intelligence/confirmation. Wave 1A is **not** wired into ScoreInputs / LIVE.
- **Wave 1B (shadow, not OFI):** sweep PROXY components + past-only robust z of snapshot OFI and microprice deviation. See `SWEEP_EVIDENCE.md`, `ROBUST_Z.md`. Liquidity residual remains **RESIDUAL_BLOCKED_BY_UNIT_CONTRACT**. Robust-z history resets on the same L1 continuity break as OFI.
