TITLE: Python asyncio (official)

AUTHOR / ORGANIZATION: Python Software Foundation

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.python.org/3/library/asyncio.html ; tasks: https://docs.python.org/3/library/asyncio-task.html

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: adapters, main_async, PAPER loops

==================================================

WHY_RELEVANT_TO_V3_2:

All WS ingest is asyncio. Cancellation, Task groups, timeouts bind reconnect safety.

==================================================

KEY_CONCEPTS:

From official task docs: `create_task`, `gather`/`TaskGroup`, `wait_for` timeouts, `CancelledError` must not swallow cancellation incorrectly, `shield` is easy to misuse.

V3.2: deribit/delta adapters spawn named tasks; reconnect on error.

==================================================

RULES / FORMULAS:

NOT_SOURCE_VERIFIED as trading math.

==================================================

FAILURE_MODES / LIMITATIONS:

Fire-and-forget tasks; shared mutable state across await (library rule ASYNC AUDIT).

==================================================

CAUSALITY / LOOKAHEAD RISKS:

Processing time ≠ event time. Store ingest_ts vs event_ts.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: asyncio adapters.
PARTIAL: structured concurrency everywhere.
MISSING: n/a
BLOCKED: LIVE.
RESEARCH_ONLY: ingestion tooling.

==================================================

IMPLEMENTATION IMPLICATIONS:

Knowledge only. No runtime change.

==================================================

SOURCE_NOTES:

https://docs.python.org/3/library/asyncio-task.html
