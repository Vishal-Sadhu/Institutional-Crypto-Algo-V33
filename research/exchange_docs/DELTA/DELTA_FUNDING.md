TITLE: Delta Perpetual Funding (API + WS)

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-01

STATUS: PARTIAL

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: EventRisk, Phase 5 funding channel, Phase 11 historical replay

==================================================

WHY_RELEVANT_TO_V3_2:

Execution-venue funding is Delta. Deribit funding is confirmation. EventRisk and Phase 5 persist funding snapshots.

==================================================

KEY_CONCEPTS:

WS `funding_rate` (public endpoint), compact payload example:

```
fi: 28800          # interval seconds (8h)
fr: 0.01           # funding_rate (docs comment; scale not fully specified in WS section)
nfr: 1775836800000000  # next_funding_realization — magnitude is microseconds
sy: BTCUSD
ts: 1775817617666383   # timestamp — microseconds
type: funding_rate
```

Product fields: `funding_method` (`mark_price` in examples), `funding_clamp_value`, `annualized_funding`, `rate_exchange_interval` (seconds).

History: OHLC/history APIs accept `FUNDING:${symbol}`, `MARK:${symbol}`, `OI:${symbol}`.

**Settlement formula / sign (who pays whom)** is not fully derived from this REST/WS page. User-guide schedule in `topics/FUNDING_PERPS.md` (8h snapshots effective Sep 2025) **disagrees** with older Delta support “exchange every minute”. Official API `fi=28800` supports 8h interval; does not by itself prove payment cadence.

==================================================

RULES / FORMULAS:

Sign of `fr` vs long/short: **NOT_SOURCE_VERIFIED** from this WS sample alone.

`nfr` vs V3.2 `now_ms`: sample is **microseconds**, not milliseconds. Comparing µs to ms without conversion is wrong.

==================================================

ASSUMPTIONS:

WS sample field comments are from official docs.

==================================================

FAILURE_MODES / LIMITATIONS:

- Treating Deribit `next_funding` as Delta execution funding.
- Guessing seconds vs ms vs µs (V3.2 historical replay correctly **unresolved** unless Delta-native field verified).

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Use `event_ts_ms <= T` for historical replay. Never wall clock. Future `nfr` is a scheduled time, not a look-ahead return.

==================================================

DATA REQUIREMENTS:

WS `funding_rate` or REST history `FUNDING:symbol`. Product `rate_exchange_interval`.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Phase 5 `channel=funding`; EventRisk live uses Deribit funding window vs `now_ms`; historical replay funding-only, units unresolved → UNKNOWN.
PARTIAL: Delta-native funding as execution EventRisk input.
MISSING: persisted next_funding unit metadata.
BLOCKED: inventing unit conversion.
RESEARCH_ONLY: premium/fair-price decomposition beyond stored rate.

==================================================

EXACTNESS / PROVENANCE:

EXACT: field names `fr`,`nfr`,`fi` on WS.
PROXY: Deribit funding for EventRisk vs Delta execution.

==================================================

IMPLEMENTATION IMPLICATIONS:

Do not copy Deribit ms assumption onto Delta `nfr`. No code change here.

==================================================

OPEN QUESTIONS:

Numeric scale of `fr` (0.01 = 1% per interval?). Payment vs quote interval vs `fi`.

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — funding_rate WS; product schema funding_*; history symbol prefixes FUNDING:/MARK:/OI:
Related: https://guides.delta.exchange/ (see topics/FUNDING_PERPS.md).
Field-by-field units: `research/exchange_docs/DELTA/DELTA_TIMESTAMP_UNIT_MATRIX.md` (`nfr`/`ts` UNRESOLVED vs `now_ms`).
