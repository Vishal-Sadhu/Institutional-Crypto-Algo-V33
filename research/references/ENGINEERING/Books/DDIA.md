TITLE: Designing Data-Intensive Applications (Kleppmann)
AUTHOR / ORGANIZATION: Martin Kleppmann
SOURCE_TYPE: BOOK_NOTE
OFFICIAL_URL / SOURCE_URL: https://martin.kleppmann.com/2017/03/27/designing-data-intensive-applications.html
ACCESS_DATE: 2026-09-01
STATUS: PARTIAL
AUTHORITY_LEVEL: PRIMARY (identity); internals not copied
RELEVANT_V3_2_PHASE: Phase 5/6/7 SQLite, replay

WHY_RELEVANT_TO_V3_2: WAL, single writer, event-time vs processing-time, idempotent append, schema versions.
KEY_CONCEPTS (public/author material): logs as source of truth; stream-table duality; not a vector DB.
RULES / FORMULAS: NOT_SOURCE_VERIFIED from book body (no piracy).
V3_2_MAPPING: ALREADY_IMPLEMENTED WAL stores, seq_global replay, user_version. PARTIAL: snapshot identifiers for validation reproducibility.
SOURCE_NOTES: Author page + O’Reilly book listing. Do not paste chapters.
