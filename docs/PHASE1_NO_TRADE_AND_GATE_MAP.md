# PHASE 1 — NO_TRADE VOCABULARY AND GATE PRECEDENCE MAP

**Project:** `E:\V33_Complete_Download\V 3.3`
**Date:** 2026-10-20
**Scope:** every entry-blocking reason reachable from the live signal path, plus the order in which gates are evaluated.
**Source snapshot:** commit `bb75dc2`; no production behaviour changed.

> A NO_TRADE reason is the **first gate that fired**, not necessarily the **root cause**. Several reasons are downstream symptoms of the channel defects documented in `docs/PHASE1_CHANNEL_CONSUMER_MATRIX.md`.

---

## 1. Top-Level Precedence (Main Signal Loop)

`main_async.py:L563-L780` evaluates in this exact order. The first `continue` prevents every later gate from running.

| Order | Stage | Condition | Reason logged | Code |
|---:|---|---|---|---|
| 1 | Kill-switch update | Emergency kill, daily loss, drawdown, DQ floor for 120 s, Delta WS disconnect 30 s, Delta stale | (kill fires; positions closed) | `main_async.py:L588-L620`; `risk/kill_switch.py:L139-L227` |
| 2 | Latched kill | Any latched kill reason | `KILL_SWITCH_ACTIVE` | `main_async.py:L622-L627` |
| 3 | GEX validity | `gex_valid == False` (includes missing/stale Deribit chain, spot missing, no eligible rows) | GEX `block_reason` or `INVALID_GEX` — examples: `DERIBIT_OPTIONS_STALE: chain missing or age > 5s — §4.A / §41 NO TRADE`, `SPOT_MISSING: cannot compute GEX without a spot reference`, `INVALID_GEX: no eligible Deribit option rows after expiry/OI/IV/greeks filter` | `main_async.py:L676-L681`; `analytics/dealer_gex.py:L393-L407`, `L458-L465` |
| 4 | Scorer stale / DQ | `blocked_by_stale` or `blocked_by_data_quality` | `DERIBIT_OPTIONS_STALE — §4.A NO TRADE`, `DELTA_STALE — §4.A NO TRADE`, or `DATA_QUALITY=<n> < 80 — §9 NO TRADE` | `main_async.py:L683-L688`; `scoring/institutional_scorer.py:L372-L398` |
| 5 | Score decision | `decision != TRADE_CANDIDATE` | `DECISION_WATCH_SCORE=<n>` or `DECISION_NO_TRADE_SCORE=<n>` | `main_async.py:L690-L695` |
| 6 | Cross-exchange gate | `cross.trade_allowed == False` | `DERIBIT_STALE: Deribit data > 5s old — §4.A NO TRADE`, `DELTA_STALE: Delta data > 500ms old — §4.A NO TRADE`, `CONFIRMATION_LOW: <n> < 50 — §30 NO TRADE`, `CONFLICT_HIGH: <n> > 60 — §30 NO TRADE`, or `CROSS_EXCHANGE_BLOCKED` | `main_async.py:L697-L702`; `analytics/delta_vs_deribit_engine.py:L118-L142` |
| 7 | Instrument route | Kill, non-candidate, invalid GEX, neutral bias, LIVE options-only | `KILL_SWITCH_ACTIVE`, `NOT_TRADE_CANDIDATE`, `INVALID_GEX`, `NEUTRAL_BIAS`, `OPTIONS_LIVE_NOT_IMPLEMENTED_FAIL_CLOSED` | `main_async.py:L704-L713`; `execution/instrument_router.py:L24-L53` |
| 8 | Futures candidate | See Section 3 | `INVALID_GEX_OR_GREEKS`, `NEUTRAL_BIAS`, `DELTA_TICKER_STALE`, `DELTA_ORDER_BOOK_UNAVAILABLE`, `SPREAD=...`, `DELTA_PRICE_MISSING`, `ZERO_STOP_DISTANCE`, `SIZING:<reason>` | `main_async.py:L716-L728`; `execution/futures_candidate.py:L57-L145` |
| 9 | Options evaluation | See Section 4 | `NO_TRADE_NEUTRAL_BIAS`, `CHAIN_STALE_OR_MISSING`, `CHAIN_CURRENCY_MISMATCH`, `CHAIN_STALE`, `NO_ELIGIBLE_CONTRACT`, or risk-plan reason | `main_async.py:L730-L741`; `execution/options_selector.py:L166-L224`; `execution/options_paper_engine.py:L120-L169` |
| 10 | Dual plan | Capacity, drawdown, budget, exposure, no approved leg | `DRAWDOWN_LIMIT: ...`, `NO_CAPACITY ...`, `MAX_POSITIONS ...`, `MAX_DAILY_TRADES ...`, `DAILY_LOSS_LIMIT ...`, `COOLDOWN ...`, `RISK_BUDGET_EXCEEDED ...`, `EXPOSURE_CAP ...`, `NO_ELIGIBLE_CANDIDATE`, or `FUTURES_REJECT:<reason>; OPTIONS_REJECT:<why>` | `main_async.py:L743-L759`; `execution/dual_planner.py:L100-L238` |
| 11 | Option submit | Candidate/plan vanished or paper fill failed | `OPTIONS_REJECT:<why> (<route_reason>)`, `OPTIONS_PAPER_FILL_FAILED` | `main_async.py:L1015-L1026` |
| 12 | Futures submit pre-checks | Repeats ticker/orderbook/spread/price/GEX/stop checks | Same strings as stage 8 (`DELTA_TICKER_STALE`, `DELTA_ORDER_BOOK_UNAVAILABLE`, `SPREAD=...`, `DELTA_PRICE_MISSING`, `NEUTRAL_BIAS`, `INVALID_GEX_OR_GREEKS`, `ZERO_STOP_DISTANCE`) | `main_async.py:L1054-L1107` |
| 13 | Execution engine | See Section 5 | Gate/sizing/risk/freshness strings | `execution/execution_engine.py:L294-L475` |
| 14 | Final result | Execution outcome not TRADE | `result.block_reason` or `SUBMITTED_<OUTCOME>`; `ORDER_PLACEMENT_FAILED`; `RISK: ...` | `main_async.py:L1138-L1149` |

### Threshold inconsistency at the cross/execution boundary

| Check | Cross-engine gate | Execution gate | Consequence |
|---|---|---|---|
| Confirmation | `< 50` blocks (`config/settings.py:L334`) | `< 60` blocks (`execution/execution_intelligence.py:L298-L303`) | a candidate can pass the main cross gate at 55 then fail at execution |
| Conflict | `> 60` blocks (`config/settings.py:L335`) | no direct conflict gate; scorer applies −20 when `> 60` | conflict may be absent from the execution-stage reason vocabulary |
| Delta freshness | 500 ms (`apply_gates` docstring / TTL) | ticker status + 500 ms (`execution_intelligence.py:L243-L254`) | main kill uses 750 ms (`main_async.py:L598-L601`) |
| Deribit options freshness | chain status VALID | chain status VALID | GEX gate in main fires first; execution gate repeats it |

---

## 2. Kill-Switch Reasons

`risk/kill_switch.py:L139-L227` evaluates in this order. Emergency kill is first; daily loss, drawdown, DQ, WS disconnect and Delta stale follow. Deribit staleness is explicitly **not** a global kill (`L210-L215`).

| Order | Condition | Internal reason/detail | Entry effect |
|---:|---|---|---|
| 0 | Emergency kill file or `V32_EMERGENCY_KILL` | `MANUAL` — `EMERGENCY_KILL file or V32_EMERGENCY_KILL env` | all entries closed-blocked until operator rearm |
| 1 | `daily_pnl_pct <= -kill_daily_loss_pct` | `DAILY_LOSS` | latched kill |
| 2 | `drawdown_pct >= max_drawdown_pct` | `DRAWDOWN_EXCEEDED` | latched kill |
| 3 | `DQ < 50` for `>= 120 s` | `DATA_QUALITY_LOW` | latched kill |
| 4 | Delta WS disconnected `>= 30 s` | `WS_DISCONNECT` | latched/auto-rearm on fresh Delta |
| 5 | Delta ticker stale `> 750 ms` (caller threshold) | `DELTA_STALE` — `Delta execution feed stale > 500ms — §4.A / §41 NO TRADE` | latched/auto-rearm on fresh Delta |
| — | Deribit chain stale | deliberately ignored as a global kill | entry gate only (`DERIBIT_OPTIONS_STALE` / GEX) |

Auto-rearm is allowed only for `DELTA_STALE` / `WS_DISCONNECT` when a genuine fresh Delta BBO exists and official WS is connected (`risk/kill_switch.py:L152-L158`).

---

## 3. Futures-Candidate Vocabulary

`execution/futures_candidate.py:L57-L145` (same checks repeated in `main_async.py:L1054-L1107`):

| Order | Reason | Condition |
|---:|---|---|
| 1 | `INVALID_GEX_OR_GREEKS` | `gex_valid` or `greeks_valid` false |
| 2 | `NEUTRAL_BIAS` | bias not BULLISH/BEARISH |
| 3 | `DELTA_TICKER_STALE` | ticker status not VALID or missing |
| 4 | `DELTA_ORDER_BOOK_UNAVAILABLE` | orderbook status not VALID or empty |
| 5 | `SPREAD=<pct>><max>` | spread above asset max (`0.08%` default) |
| 6 | `DELTA_PRICE_MISSING` | `mark_price or last <= 0` — **the expected terminal block on the official WS path** |
| 7 | `ZERO_STOP_DISTANCE` | computed stop equals entry |
| 8 | `SIZING:<reason>` | `INVALID_PRICES: entry or stop is 0`, `STOP_EQUALS_ENTRY: zero-distance stop`, `STOP_TOO_WIDE: <pct>% > 10% max` |

**Static precedence prediction for the current baseline:** if the score and GEX gates pass, every futures candidate reaches reason 6 and returns `DELTA_PRICE_MISSING`, because `ob_l1`/`ob_l2` parsers set `mark=last=0.0` and no ticker channel is subscribed. This is a static inference from verified code plus the isolated parser probe, not a runtime log observation.

---

## 4. Options Vocabulary

### 4.1 Chain-level (`options_selector.py:L166-L224`)

| Order | Reason | Condition |
|---:|---|---|
| 1 | `NO_TRADE_NEUTRAL_BIAS` | bias not BULLISH/BEARISH |
| 2 | `CHAIN_STALE_OR_MISSING` | chain `None` or status not VALID |
| 3 | `CHAIN_CURRENCY_MISMATCH` | chain currency differs |
| 4 | `CHAIN_STALE` | `chain.freshness.is_fresh` false |
| 5 | `NO_ELIGIBLE_CONTRACT` | no strike passed contract filters |

### 4.2 Per-contract reject reasons (`options_selector.py:L111-L145`)

`WRONG_RIGHT`, `CURRENCY_MISMATCH`, `INVALID_RIGHT`, `EXPIRED`, `EXPIRY_TOO_NEAR`, `EXPIRY_TOO_FAR`, `MISSING_BID`, `MISSING_ASK`, `CROSSED_QUOTE`, `QUOTE_TOO_SMALL`, `SPREAD_TOO_WIDE`, `IV_UNAVAILABLE`, `DELTA_OUT_OF_RANGE`, `INSUFFICIENT_OI`, `INSUFFICIENT_VOLUME`, `DELTA_UNAVAILABLE`.

These are stored on candidates; the caller only sees the aggregate `NO_ELIGIBLE_CONTRACT` unless the risk plan returns a specific reason.

### 4.3 Options risk-plan block reasons (`options_risk.py`)

`MAX_POSITIONS`, `NO_FILL_QUOTE`, `NO_EQUITY`, `FORCE_QTY_ZERO`, `PREMIUM_ALLOC_CAP`, `OPEN_PREMIUM_CAP`, `DELTA_NOTIONAL_CAP`, `SIZE_EXCEEDS_RISK_BUDGET`.

### 4.4 Options submit reasons (`main_async.py:L1015-L1026`)

`OPTIONS_REJECT:<why> (<route_reason>)`; `OPTIONS_PAPER_FILL_FAILED`.

### 4.5 Critical options-path scope fact

The options leg calls `OptionsPaperEngine.enter()` directly (`main_async.py:L1021-L1023`) and **does not run `ExecutionIntelligence.run_full_gate`**. It is protected by the main-loop gates (kill, GEX, score, DQ, cross, router) and by options risk planning, but it does not receive the execution gate's event-risk, separate Delta freshness, orderbook, spread, liquidity, or net-EV checks. This is a design gap to resolve before any non-PAPER options work.

---

## 5. Execution-Engine Gate Vocabulary

`execution/execution_intelligence.py:L201-L376`, evaluated in order (first failure returns):

| Order | Reason string | Condition |
|---:|---|---|
| 1 | `KILL_SWITCH_ACTIVE — §41 NO TRADE` | kill active |
| 2 | `DERIBIT_OPTIONS_STALE: status=<STATUS> — §4.A NO TRADE` | chain status not VALID |
| 3 | `DELTA_TICKER_STALE: status=<STATUS> — §4.A NO TRADE` | ticker status not VALID |
| 4 | `DELTA_AGE=<n>ms > 500ms` | ticker age over TTL |
| 5 | `ORDERBOOK_STALE: <STATUS>` | orderbook not VALID |
| 6 | `SPREAD=<pct>% > MAX=<pct>%` | spread too wide |
| 7 | `LIQUIDITY_MISSING` | liquidity object absent |
| 8 | `LIQUIDITY_SCORE=<n> < MIN=<n>` | liquidity score below asset minimum |
| 9 | `CONFIRMATION_LOW=<n> < 60` | confirmation below execution threshold |
| 10 | `INST_SCORE=<n> < 80` | institutional score below threshold |
| 11 | `DATA_QUALITY=<n> < 80` | DQ below threshold |
| 12 | `PORTFOLIO_RISK: position/daily-loss limit reached` | portfolio risk false |
| 13 | `EVENT_RISK:FUNDING_DATA_<STATUS> -- cannot confirm safety, new entries blocked`; `EVENT_RISK:FUNDING_WINDOW (next funding in <n>m)`; `EVENT_RISK:UNSUPPORTED_TYPES=...`; or `EVENT_RISK: trading blocked during event window` | event risk not CLEAR |
| 14 | `NET_EV=<n> ≤ <min> — §37 NO TRADE` | expected profit minus fees/slippage not positive |

WS lag does **not** block at this stage; it reduces size through `degraded_mode` (`execution_intelligence.py:L286-L296`).

### 5.1 Execution-engine pre-gate reasons

| Order | Reason | Condition |
|---:|---|---|
| 1 | `EMERGENCY_KILL_ACTIVE` | emergency kill file/env |
| 2 | `KILL_SWITCH_ACTIVE` | latched kill |
| 3 | `RISK: <can_open_position reason>` | portfolio risk pre-check |
| 4 | `DELTA_TICKER_STALE: cannot size position` | ticker invalid before sizing |
| 5 | `SIZING: <risk_manager reason>` | sizing refused |
| 6 | gate reason (Section 5) | full gate refused |
| 7 | `SIZING: <amount_reason>` | normalized amount is zero |
| 8 | `FINAL_FRESHNESS_FAIL: {feed: status...}` | any final feed not VALID |
| 9 | `RISK: <reservation reason>` | reservation refused |
| 10 | `ORDER_PLACEMENT_FAILED` | order placement returned None |
| 11 | `RISK: position registration rejected` | risk manager rejected registration |

### 5.2 Risk-manager reasons

`risk/risk_manager.py`:

- sizing: `INVALID_PRICES: entry or stop is 0` (`L360`), `STOP_EQUALS_ENTRY: zero-distance stop` (`L362`), `STOP_TOO_WIDE: <pct>% > 10% max` (`L369`)
- portfolio: `MAX_POSITIONS: <n>/<n> open` (`L480`), `MAX_DAILY_TRADES: <n>/<n> ...` (`L485`), `DAILY_LOSS_LIMIT: ...` (`L491`), `COOLDOWN: ...` (`L503`)
- reservation: `DUPLICATE_ENTRY: <symbol> already open or pending` (`L534`), `MAX_POSITIONS: ...` (`L539`)

---

## 6. Dual-Planner Reasons

`execution/dual_planner.py:L100-L238`:

| Order | Reason | Condition |
|---:|---|---|
| 1 | `MAX_POSITIONS` / `MAX_DAILY_TRADES` / `DAILY_LOSS_LIMIT` / `COOLDOWN` (from `can_open_position`) | early portfolio refusal (MAX_POSITIONS is deferred to the capacity check) |
| 2 | `DRAWDOWN_LIMIT: <pct>% >= <limit>%` | drawdown limit |
| 3 | `NO_CAPACITY slots=<n> daily_left=<n>` | no slot or daily trade left |
| 4 | `NO_ELIGIBLE_CANDIDATE` or joined notes | no approved futures/options leg |
| 5 | `NO_CAPACITY` | capacity after leg count |
| 6 | `RISK_BUDGET_EXCEEDED combined_new=<x>><y>` | combined 1R exceeds remaining risk |
| 7 | `EXPOSURE_CAP |signed|=<x>><cap>` | signed delta notional cap |
| 8 | `FUTURES_REJECT:<reason>` / `OPTIONS_REJECT:<why>` | one leg rejected; message may still accompany an approved other leg |
| 9 | `SLOT_OR_DAILY_CAP: prefer futures/options` | one leg dropped due capacity |

Note: `FUTURES_REJECT:DELTA_PRICE_MISSING` can appear even when the options leg is approved. A single "NO_TRADE" string does not mean both legs failed.

---

## 7. Full Reason Vocabulary (Deduplicated)

### Data / freshness / quality
`DERIBIT_OPTIONS_STALE`, `DERIBIT_STALE`, `DELTA_STALE`, `DELTA_TICKER_STALE`, `DELTA_AGE`, `ORDERBOOK_STALE`, `FINAL_FRESHNESS_FAIL`, `DATA_QUALITY`, `LIQUIDITY_MISSING`, `LIQUIDITY_SCORE`, `SPREAD`, `CHAIN_STALE_OR_MISSING`, `CHAIN_STALE`, `CHAIN_CURRENCY_MISMATCH`, `SPOT_MISSING`.

### Score / confirmation / conflict
`DECISION_WATCH_SCORE`, `DECISION_NO_TRADE_SCORE`, `CONFIRMATION_LOW`, `CONFLICT_HIGH`, `INST_SCORE`, `NET_EV`.

### GEX / options
`INVALID_GEX`, `INVALID_GEX_OR_GREEKS`, `NO_ELIGIBLE_CONTRACT`, `NO_TRADE_NEUTRAL_BIAS`, `WRONG_RIGHT`, `CURRENCY_MISMATCH`, `INVALID_RIGHT`, `EXPIRED`, `EXPIRY_TOO_NEAR`, `EXPIRY_TOO_FAR`, `MISSING_BID`, `MISSING_ASK`, `CROSSED_QUOTE`, `QUOTE_TOO_SMALL`, `SPREAD_TOO_WIDE`, `IV_UNAVAILABLE`, `DELTA_OUT_OF_RANGE`, `INSUFFICIENT_OI`, `INSUFFICIENT_VOLUME`, `DELTA_UNAVAILABLE`, `MAX_POSITIONS`, `NO_FILL_QUOTE`, `NO_EQUITY`, `FORCE_QTY_ZERO`, `PREMIUM_ALLOC_CAP`, `OPEN_PREMIUM_CAP`, `DELTA_NOTIONAL_CAP`, `SIZE_EXCEEDS_RISK_BUDGET`.

### Futures / execution
`NEUTRAL_BIAS`, `DELTA_ORDER_BOOK_UNAVAILABLE`, `DELTA_PRICE_MISSING`, `ZERO_STOP_DISTANCE`, `INVALID_PRICES`, `STOP_EQUALS_ENTRY`, `STOP_TOO_WIDE`, `EMERGENCY_KILL_ACTIVE`, `KILL_SWITCH_ACTIVE`, `PORTFOLIO_RISK`, `RISK`, `SIZING`, `ORDER_PLACEMENT_FAILED`, `FUTURES_REJECT`, `OPTIONS_REJECT`, `OPTIONS_PAPER_FILL_FAILED`, `OPTIONS_LIVE_NOT_IMPLEMENTED_FAIL_CLOSED`, `OPTIONS_LIVE_NOT_IMPLEMENTED`, `NOT_TRADE_CANDIDATE`, `CROSS_EXCHANGE_BLOCKED`, `NO_ELIGIBLE_CANDIDATE`, `NO_CAPACITY`, `DRAWDOWN_LIMIT`, `RISK_BUDGET_EXCEEDED`, `EXPOSURE_CAP`, `SLOT_OR_DAILY_CAP`, `DUPLICATE_ENTRY`, `MAX_DAILY_TRADES`, `DAILY_LOSS_LIMIT`, `COOLDOWN`.

### Event risk
`EVENT_RISK:FUNDING_DATA_<STATUS>`, `EVENT_RISK:FUNDING_WINDOW`, `EVENT_RISK:UNSUPPORTED_TYPES`, `EVENT_RISK: trading blocked during event window`.

### Kill-switch internal reasons
`MANUAL`, `DAILY_LOSS`, `DRAWDOWN_EXCEEDED`, `DATA_QUALITY_LOW`, `WS_DISCONNECT`, `DELTA_STALE`.

---

## 8. Reason Semantics That Must Change in Later Phases

These are **audit findings only**. No production change is authorized in Phase 1.

1. `DELTA_STALE` produced by the scorer is derived from CVD trade activity (`main_async.py:L352`), so "stale" conflates a quiet tape with a stale execution ticker. A quiet market can block entries while the BBO is fresh; a stale ticker can pass if trades are still arriving (subject to execution gate).
2. `DERIBIT_OPTIONS_STALE` can fail at three layers with different meanings: DataQuality penalty, GEX gate, scorer block, and execution gate. Logs do not distinguish which layer produced it; `_log_signal` records the reason string only.
3. `DECISION_NO_TRADE_SCORE` hides the component-level cause. The same final score can arise from absent components, neutral 50 fallbacks, correlation penalties, or the directional weighting defect.
4. `DELTA_PRICE_MISSING` is the terminal futures reason under the current official WS design; it is not a market condition.
5. `NET_EV` is computed from an expected-profit constant based on current equity (`main_async.py:L1109-L1113`) and estimated fees/slippage; it is not a realised edge measure.
6. Options entries bypass the execution engine's event-risk/final-freshness/EV gate; in PAPER this is contained, but it must be closed before any live options consideration.
