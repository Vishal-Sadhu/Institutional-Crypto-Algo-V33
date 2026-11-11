TITLE: Delta Exchange WebSocket Feed

AUTHOR / ORGANIZATION: Delta Exchange

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.delta.exchange/

PUBLICATION_DATE: live docs; channel migration dated 17.04.26

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: Phase 5 raw ingest, execution market data

==================================================

WHY_RELEVANT_TO_V3_2:

Primary real-time Delta market data. Channel names and deprecation dates bind adapter subscriptions.

==================================================

KEY_CONCEPTS:

Production endpoints (official):
- Private: `wss://socket.india.delta.exchange`
- Public: `wss://public-socket.india.delta.exchange`
Testnet (Demo): `wss://socket-ind.testnet.deltaex.org` and `wss://socket-ind-pub.testnet.deltaex.org`

Limits:
- 150 connections / 5 minutes / IP; excess → HTTP 429; wait 5–10 minutes.
- Disconnect if no activity within 60 seconds after connect.

Subscribe JSON: `{"type":"subscribe","payload":{"channels":[{"name": "...","symbols":[...]}]}}`. `"all"` means all contracts; **snapshots only for specified symbols**, not for `"all"`.

**New public channels** (compact payloads) vs **legacy names** (deprecated removal **31 July 2026**):

| Removed (legacy private endpoint) | New (public endpoint) |
| --- | --- |
| `l1_orderbook` | `ob_l1` |
| `l2_orderbook` | `ob_l2` |
| `l2_updates` | `ob_updates` |
| `v2/ticker` | `ticker` |
| `all_trades` | `trades` |
| `v2/spot_price` | `spot_price` |

Also on public endpoint: `mark_price`, `candlesticks`, `funding_rate`, `system_status`.

`ob_l2`: top **15** levels; max **100 symbols** per connection; publish ~**500 ms**; max interval if unchanged **10 s**; full book → `ob_updates`. Not L3.

`ob_l1` compact fields: `ap`/`as`/`bp`/`bs`, `lts`, `sy`, `ts` (sample `ts` 1775037882748105 → microseconds).

Auth: `key-auth` is current; `{"type":"auth"}` marked deprecated (changelog 08.10.25 said stop after 31 Dec 2025 — re-verify if still accepted).

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED for converting `ts`/`nfr` without treating samples as microseconds.

==================================================

ASSUMPTIONS:

India-site hosts in official dump. Global site has a separate docs site (changelog 20.02.25).

==================================================

FAILURE_MODES / LIMITATIONS:

- Subscribing to removed channel names after 31 Jul 2026.
- Claiming L3/order IDs from `ob_l2` (aggregated size at price).
- Idle 60s timeout.

==================================================

CAUSALITY / LOOKAHEAD RISKS:

WS timestamps are exchange publish times, not V3.2 ingest. Phase 5 stores `event_ts_ms` vs `ingest_ts_ms` separately.

==================================================

DATA REQUIREMENTS:

Channel name + symbol list. Heartbeats to stay connected.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: Delta adapter WS/REST market data (verify live channel names against this migration table).
PARTIAL: if adapter still uses `l2_orderbook` / `v2/ticker`.
MISSING: `system_status` consumption not assumed.
BLOCKED: LIVE order WS until LIVE enabled.
RESEARCH_ONLY: options chain via mark_price `BTC-310524` style symbols.

==================================================

EXACTNESS / PROVENANCE:

EXACT: documented channel names and endpoints.
DERIVED: any local compact-field decoding.

==================================================

IMPLEMENTATION IMPLICATIONS:

Research only. Adapter should target public `ob_*` / `ticker` / `funding_rate` before 31 Jul 2026. No code change in this task.

==================================================

OPEN QUESTIONS:

Whether V3.2 `delta_adapter` currently uses legacy or new channel names (inspect before any future adapter work).

==================================================

SOURCE_NOTES:

https://docs.delta.exchange/ — Websocket Feed, Subscribing, ob_l1/ob_l2, funding_rate, changelog 17.04.26, 01.06.25, 08.10.25.
