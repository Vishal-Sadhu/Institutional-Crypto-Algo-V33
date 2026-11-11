TITLE: concurrent.futures — official stdlib
AUTHOR / ORGANIZATION: PSF
SOURCE_TYPE: OFFICIAL_DOC
OFFICIAL_URL / SOURCE_URL: https://docs.python.org/3/library/concurrent.futures.html
ACCESS_DATE: 2026-09-01
STATUS: VERIFIED
AUTHORITY_LEVEL: OFFICIAL
RELEVANT_V3_2_PHASE: optional thread offload; primary path is asyncio

WHY_RELEVANT_TO_V3_2: Do not mix thread mutation of SQLite writer without lock. V3.2 stores are thread-guarded.
FAILURE_MODES: races; blocking event loop.
V3_2_MAPPING: PREFER asyncio; ThreadPoolExecutor only with explicit locks.
SOURCE_NOTES: https://docs.python.org/3/library/concurrent.futures.html
