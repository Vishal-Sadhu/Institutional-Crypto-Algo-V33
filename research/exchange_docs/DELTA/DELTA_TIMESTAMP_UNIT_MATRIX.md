TITLE: Delta timestamp / unit matrix (field-by-field)

AUTHOR / ORGANIZATION: Delta Exchange official API docs

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (per-field; global unit is internally inconsistent)

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: Phase 5 ingest, EventRisk, Phase 11 historical replay

==================================================

WHY_RELEVANT_TO_V3_2:

V3.2 stores and replay clocks use **milliseconds** (`event_ts_ms`, `now_ms`). Delta official docs state **two global rules that conflict**, and individual fields use **seconds, microseconds, or ISO-8601**. Parsers must not assume one unit. This task does **not** change parsers.

==================================================

GLOBAL DOC CONFLICT (do not pick silently)

1. Types → Timestamps: “Unless otherwise specified, all timestamps from API are returned in **ISO 8601 with microseconds**.” Example: `2019-09-18T10:41:20Z`.
2. Response Formats: “All timestamps reported in the apis will be in **microseconds**.”
3. Auth `timestamp` header: Unix **seconds** (`time.time()`, sample `1542110948`), 5s replay window.

Therefore: **no single Delta timestamp unit**. Use the table. If a field is not in the table or example contradicts the caption → **UNRESOLVED / FAIL_CLOSED**.

Heuristic (not a proof): magnitude ~1e9–1e10 → seconds; ~1e12–1e13 → ms; ~1e15–1e16 → µs. If magnitude is ambiguous → FAIL_CLOSED.

V3.2 expected: milliseconds float (`*_ms`).

Safe default if UNRESOLVED: do not compare to `now_ms`; EventRisk-style UNKNOWN.

==================================================

MATRIX

| field_name | endpoint/channel | example value | documented unit | observed/example unit | V3.2 expected unit | safe normalization rule | confidence | source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `timestamp` (auth header) | REST signed requests | `1542110948` | Unix **seconds** | seconds | n/a (request, not stored as event time) | Use seconds as documented. Do not mix with market `ts`. | HIGH | docs Authentication / SignatureExpired |
| `X-RATE-LIMIT-RESET` | REST 429 header | (none in dump) | **milliseconds** remaining | n/a | ms wait | sleep that many ms | HIGH | Rate Limits |
| `created_at` | REST `GET /v2/products` | `"2023-12-18T13:10:39Z"` | ISO 8601 (global rule 1) | ISO seconds-precision Z | ms | parse ISO → epoch ms | HIGH | Products example |
| `created_at` | REST orders | `"1725865012000000"` | schema: “unix timestamp of the order in **micro seconds**” | µs as decimal string | ms | `int(s)/1000` **only if** 13–16 digit integer string; else FAIL_CLOSED | HIGH (schema text) | Order schema `created_at` |
| `timestamp` | REST `GET /v2/tickers` | `1609459200` | “timestamp of the last trade or update” — **unit not stated** | magnitude = Unix **seconds** (2021-01-01) | ms | **UNRESOLVED**. Example looks like seconds; global rule says µs. FAIL_CLOSED until live capture. | LOW | Ticker properties + example |
| `last_updated_at` | REST `GET /v2/l2orderbook/{symbol}` | `1654589595784000` | schema description empty | magnitude = **microseconds** (~2022-06) | ms | `/ 1000` if 16-digit int in 1e15–1e16; else FAIL_CLOSED | MEDIUM | L2 example |
| `timestamp` | REST `GET /v2/trades/{symbol}` | `0` (placeholder) | **not documented** | none | ms | **UNRESOLVED / FAIL_CLOSED** | LOW | Get public trades example |
| `start` / `end` | REST `GET /history/candles` (incl. `FUNDING:` `MARK:` `OI:`) | `1685618835` | Unix timestamp in **seconds** | seconds | ms | `* 1000` for comparisons | HIGH | history/candles parameters |
| `start_time` / `end_time` | REST fills/orders history | (params) | “micro-seconds in epoc” | n/a | ms | treat query as µs; do not send ms by mistake | MEDIUM (typo “epoc”) | query param tables |
| `nfr` | WS `funding_rate` | `1775836800000000` | comment: `next_funding_realization` — **unit not named** | magnitude = **microseconds** | ms | **UNRESOLVED for production compare**. Do not treat as ms. FAIL_CLOSED vs `now_ms` unless live-verified. | MEDIUM | funding_rate sample |
| `ts` | WS `funding_rate` | `1775817617666383` | none | magnitude µs | ms | same as `nfr` | MEDIUM | funding_rate sample |
| `fi` | WS `funding_rate` | `28800` | none | **seconds** (8h) | not a timestamp | interval seconds, not epoch | HIGH | sample + 8h schedule |
| `ts` | WS `ticker` | `1775801092453559` | comment: “timestamp … **(in microseconds)**” | µs | ms | `/ 1000` if 16-digit | HIGH | ticker compact sample |
| `ts` | WS `ob_l2` | `1775038313632092` | “publish timestamp” — unit not named | magnitude µs | ms | FAIL_CLOSED unless same family as ticker `ts` | MEDIUM | ob_l2 sample |
| `lts` | WS `ob_l2` / `ob_l1` | `1775038313132415` | “last orderbook updated timestamp” | magnitude µs | ms | same as `ob_l2.ts` | MEDIUM | ob_l2 / ob_l1 |
| `ts` | WS `ob_updates` | `1671140718980723` | “update timestamps” | magnitude µs | ms | same | MEDIUM | ob_updates snapshot |
| `t` | WS `trades` | `1775800366578410` | “time of the trade” — unit not named | magnitude µs | ms | FAIL_CLOSED until live-verified | MEDIUM | trades sample |
| `ts` | WS `trades` | `1775800367003029` | “publish from server timestamps” | magnitude µs | ms | publish ≠ trade time; keep separate | MEDIUM | trades sample |
| `ts` | WS `mark_price` | `1775814170680883` | “timestamp” | magnitude µs | ms | same WS compact family | MEDIUM | mark_price sample |
| `timestamp` | WS `system_status` | `1765239292000000` | comment: maintenance times **in microseconds** | µs | ms | `/ 1000` | HIGH | system_status comments |
| `timestamp` | WS `orders` | `1594105083998848` | “Unix timestamp in **microseconds**” | µs | ms | `/ 1000` | HIGH | orders sample comment |
| `t` | WS `v2/user_trades` | `1685794274866438` | “timestamp of fill creation” — unit not named | magnitude µs | ms | FAIL_CLOSED until verified | MEDIUM | user_trades sample |
| `timestamp` | WS `margins` | `1719397302569921` | “Unix timestamp in **microseconds**” | µs | ms | `/ 1000` | HIGH | margins sample |
| `timestamp` (ccxt liquidation) | ccxt `fetch_liquidations` (not official public REST schema) | often `_now_ms()` fallback in adapter | **not in official public trades example** | UNRESOLVED | ms | **UNRESOLVED / FAIL_CLOSED**. Do not treat as venue-native unit proof. | LOW | `adapters/delta_adapter.py` `_parse_liquidation` |

==================================================

V3.2 CODE (implementation truth, not a unit proof)

- Phase 5: `event_ts_ms` float ms; funding payload may store `next_funding` **without unit**.
- `validation` historical EventRisk: `next_funding_unit="unresolved"` → no window compare.
- `adapters/delta_adapter.py` `FundingSnapshot.next_funding` from ccxt `nextFundingDatetime` (unit **not documented in adapter**). `ts_ms=_now_ms()` is **processing time**, not exchange `nfr`.
- Deribit ticker `timestamp` is **milliseconds** (official). Do not copy Deribit onto Delta `nfr`.

==================================================

FAIL_CLOSED RULES

- Never convert `nfr` with a guessed factor.
- Never compare ISO `created_at` to integer `nfr` without parsing.
- REST ticker `timestamp` example seconds vs WS ticker `ts` microseconds: **two different fields/channels**.
- REST public trades `timestamp` example is `0` — unusable.

==================================================

OPEN QUESTIONS

- Live REST ticker `timestamp` seconds vs ms (needs one captured payload).
- Live REST `/v2/trades` timestamp magnitude.
- ccxt `nextFundingDatetime` vs raw Delta `nfr`.

==================================================

IMPLEMENTATION IMPLICATIONS

Research only. Do not change parsers in this task.
