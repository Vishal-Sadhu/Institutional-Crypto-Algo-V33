TITLE: Python dataclasses (official)

AUTHOR / ORGANIZATION: Python Software Foundation

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.python.org/3/library/dataclasses.html

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: validation metadata, snapshots, settings

==================================================

WHY_RELEVANT_TO_V3_2:

Frozen snapshots and ValidationMetadata use dataclasses. `frozen=True` + `__post_init__` for fail-closed invariants.

==================================================

KEY_CONCEPTS:

Official: `@dataclass`, `frozen`, `field(default_factory=...)` (never mutable default), `asdict`.

V3.2: do not use dataclass defaults to invent READY/LIVE.

==================================================

FAILURE_MODES / LIMITATIONS:

Mutable default list in metadata; hashing frozen objects with nested dicts.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: validation/metadata.py, adapter snapshots.
RESEARCH_ONLY: n/a

==================================================

SOURCE_NOTES:

https://docs.python.org/3/library/dataclasses.html
