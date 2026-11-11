TITLE: functools — official stdlib
AUTHOR / ORGANIZATION: PSF
SOURCE_TYPE: OFFICIAL_DOC
OFFICIAL_URL / SOURCE_URL: https://docs.python.org/3/library/functools.html
ACCESS_DATE: 2026-09-01
STATUS: VERIFIED
AUTHORITY_LEVEL: OFFICIAL
RELEVANT_V3_2_PHASE: caching, adapters

WHY_RELEVANT_TO_V3_2: lru_cache on live market data is lookahead/staleness risk. Do not cache “latest” across T in historical replay.
FAILURE_MODES: cache as hidden global state (forbidden in Phase 11 design).
V3_2_MAPPING: RESEARCH_ONLY caution.
SOURCE_NOTES: https://docs.python.org/3/library/functools.html
