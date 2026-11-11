TITLE: Cosmic Python / Architecture Patterns with Python
AUTHOR / ORGANIZATION: Harry Percival, Bob Gregory
SOURCE_TYPE: BOOK_NOTE
OFFICIAL_URL / SOURCE_URL: https://www.cosmicpython.com/ (author site; legal online book)
ACCESS_DATE: 2026-09-01
STATUS: PARTIAL
AUTHORITY_LEVEL: PRIMARY
RELEVANT_V3_2_PHASE: package boundaries (storage vs scoring vs execution)

WHY_RELEVANT_TO_V3_2: Dependency rule: storage/features/labels must not import scoring/risk/execution (already tested in Phase 5/6/7 isolation).
KEY_CONCEPTS: ports/adapters; domain vs infrastructure. V3.2 adapters already wrap Delta/Deribit.
Full patterns: read cosmicpython.com rather than copy.
V3_2_MAPPING: ALREADY_IMPLEMENTED isolation tests. RESEARCH_ONLY further refactor.
SOURCE_NOTES: https://www.cosmicpython.com/
