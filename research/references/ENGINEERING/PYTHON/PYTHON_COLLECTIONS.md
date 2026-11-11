TITLE: collections — official stdlib
AUTHOR / ORGANIZATION: PSF
SOURCE_TYPE: OFFICIAL_DOC
OFFICIAL_URL / SOURCE_URL: https://docs.python.org/3/library/collections.html
ACCESS_DATE: 2026-09-01
STATUS: VERIFIED
AUTHORITY_LEVEL: OFFICIAL
RELEVANT_V3_2_PHASE: ingest buffers, order books

WHY_RELEVANT_TO_V3_2: deque bounded buffers; Counter for tape; OrderedDict rarely needed on 3.7+.
FAILURE_MODES: unbounded queues → memory leak on WS burst.
V3_2_MAPPING: PARTIAL — confirm bounded queues in adapters.
SOURCE_NOTES: https://docs.python.org/3/library/collections.html
