TITLE: pytest (official)

AUTHOR / ORGANIZATION: pytest-dev

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL: https://docs.pytest.org/en/stable/contents.html

ACCESS_DATE: 2026-09-01

STATUS: VERIFIED

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: datasets/_phase*.py harnesses (V3.2 often uses custom runners, not only pytest)

==================================================

KEY_CONCEPTS:

assert rewriting; fixtures + teardown; parametrize; tmp_path; monkeypatch env (PAPER/LIVE); approx for floats.

V3.2 Phase tests are script-style `check()` — still valid. pytest is the library reference for future tests.

==================================================

FAILURE_MODES / LIMITATIONS:

Flaky tests from wall-clock; network in unit tests.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: targeted datasets tests.
PARTIAL: pytest unification.
RESEARCH_ONLY: Hypothesis property tests (see HYPOTHESIS.md).

==================================================

SOURCE_NOTES:

https://docs.pytest.org/en/stable/
