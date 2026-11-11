TITLE: requests (HTTP client) — knowledge ingestion / REST
AUTHOR / ORGANIZATION: PSF / requests project
SOURCE_TYPE: OFFICIAL_DOC
OFFICIAL_URL / SOURCE_URL: https://requests.readthedocs.io/
ACCESS_DATE: 2026-09-01
STATUS: PARTIAL
AUTHORITY_LEVEL: OFFICIAL
RELEVANT_V3_2_PHASE: adapters REST; research fetch — not LIVE orders

WHY_RELEVANT_TO_V3_2: Timeouts, 429 retry using Delta X-RATE-LIMIT-RESET. Never default timeout=None in production.
KEY_CONCEPTS: Session, timeout tuple, raise_for_status.
V3_2_MAPPING: adapters may use ccxt/aiohttp instead. RESEARCH: this lib for knowledge ingest only.
Do not use requests in the asyncio hot path without executor.
SOURCE_NOTES: https://requests.readthedocs.io/
