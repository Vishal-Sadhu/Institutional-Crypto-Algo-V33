TITLE: Execution quality — IS, adverse selection, latency, crypto limits (closure)

AUTHOR / ORGANIZATION: Perold 1988 identity; Almgren–Chriss 2000/01 abstract; Delta L2 docs; Glosten–Milgrom (adverse selection identity)

SOURCE_TYPE: PRIMARY identity + OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL:
- `papers/ALMGREN_CHRISS_EXECUTION.md`, `papers/PEROLD_1988_IMPLEMENTATION_SHORTFALL.md`
- Delta book/orders: `DELTA_ORDERBOOK.md`, `DELTA_ORDER_EXECUTION.md`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL

AUTHORITY_LEVEL: PRIMARY abstracts + OFFICIAL venue microstructure; AC closed form unread

FUTURE_USE: EXECUTION_REFINEMENT / DEPLOYMENT_MONITORING

==================================================

IMPLEMENTATION SHORTFALL

Perold: paper vs executed. Arrival-price IS = signed (fill − decision mid) plus missed-trade opportunity — **PDF unread**, so decomposition **PARTIAL**. `signal_edge_curve` ≠ IS. PAPER ≠ LIVE.

==================================================

ALMGREN–CHRISS ASSUMPTIONS (hardened)

Abstract-backed: linear temporary + permanent impact; mean-variance / L-VaR frontier. PDF-unread (do not use sinh as VERIFIED): ABM mid, deterministic schedule. Crypto: funding during horizon, 15-level L2, mark vs mid, discrete matching, no LIVE calib. **PARTIAL**.

==================================================

ADVERSE SELECTION

Glosten–Milgrom / Kyle: fills occur when informed flow is present → post-fill mid often moves against you. **Not** a Delta field. Metrics (MODEL_DEPENDENT): signed mid change over +100ms/+1s after fill; mark vs last. Confound: mean reversion vs toxic flow. VPIN is a **different** toxic-flow proxy (`topics/VPIN.md`).

==================================================

MARKET IMPACT / FILL QUALITY

Impact: see `MARKET_IMPACT.md`. Fill quality (venue, not AC):

- Maker vs taker / `post_only` / TIF (Delta official order fields — VERIFIED as **names**, not a score).
- Spread captured; depth consumed vs 15-level book (book may be incomplete).
- Partial fills; cancel/replace; self-match.
- **PAPER** fill model vs matching engine: PARTIAL / not LIVE.

==================================================

LATENCY METRICS (DEPLOYMENT_MONITORING)

Not in AC. Measure separately, all clocks **ms** and stated:

| Metric | Definition | Pitfall |
| --- | --- | --- |
| Signal-to-send | T_signal → order submit | mixing ingest ts vs event ts |
| RTT | submit → ack | WS vs REST |
| Ack-to-fill | ack → first fill | unfilled ≠ zero latency |
| Book age | now − `lts`/`ts` | Delta unit matrix UNRESOLVED fields |

Do not invent SLA numbers. LIVE disabled ⇒ no LIVE latency sample.

==================================================

CRYPTO-SPECIFIC LIMITATIONS

24x7; insurance/ADL; funding on inventory; fragmented BTC books; Deribit book ≠ Delta execution book; testnet ≠ prod.

==================================================

SOURCE_NOTES:

No AC/Perold PDFs in repo. No trading-code change.
