# Production Coding Library (index)

| TOPIC | LOCAL_NOTE | BEST_SOURCE | STATUS | RELEVANT_PHASE |
| --- | --- | --- | --- | --- |
| asyncio / cancellation | `ENGINEERING/PYTHON/PYTHON_ASYNCIO.md` | docs.python.org | VERIFIED | adapters |
| dataclasses / frozen invariants | `PYTHON_DATACLASSES.md` | docs.python.org | VERIFIED | validation metadata |
| typing | `PYTHON_TYPING.md` | docs.python.org | VERIFIED | all |
| pathlib / logging / collections / itertools / functools / contextlib / futures | `ENGINEERING/PYTHON/*` | docs.python.org | VERIFIED | storage/adapters |
| pytest | `PYTEST.md` | docs.pytest.org | VERIFIED | tests |
| Hypothesis | `HYPOTHESIS.md` | hypothesis.readthedocs.io | SOURCE_ONLY | future tests |
| SQLite WAL / versions | Phase 5/6/7 stores (code) + DDIA note | Kleppmann author page | PARTIAL book / IMPLEMENTED stores | 5–7 |
| Cosmic Python boundaries | `ENGINEERING/Books/COSMIC_PYTHON.md` | cosmicpython.com | PARTIAL | isolation tests |
| Effective Python | `EFFECTIVE_PYTHON.md` | publisher | SOURCE_ONLY | style |
| DDIA | `ENGINEERING/Books/DDIA.md` | kleppmann.com | PARTIAL | replay |
| requests / Playwright / BS4 / trafilatura / pdfplumber / splitters | `ENGINEERING/INGESTION/*` | respective docs | SOURCE_ONLY / PARTIAL | **knowledge ingest only** |
| Chroma / Qdrant | `CHROMADB.md` `QDRANT.md` | vendor docs | SOURCE_ONLY | **BLOCKED in trading runtime** |
| PAPER/LIVE isolation | `config/execution_mode.py` | code | IMPLEMENTED | all |
| Fail-closed EventRisk / joins | `execution/event_risk.py` `validation/` | code | IMPLEMENTED | 11, risk |
| Future-use map (research only) | `library/MASTER_ALGO_FUTURE_USE_MAP.md` | this library | PARTIAL | phased reuse |
| Delta timestamp units (no parser change) | `exchange_docs/DELTA/DELTA_TIMESTAMP_UNIT_MATRIX.md` | official docs | PARTIAL | ingest / EventRisk |

Do not add vector databases to the algo runtime. Markdown indexes are the retrieval layer.
