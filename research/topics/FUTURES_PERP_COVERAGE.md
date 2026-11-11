TITLE: Futures / perps knowledge coverage (Master Algo §3)

AUTHOR / ORGANIZATION: Delta + Deribit official docs (existing notes)

SOURCE_TYPE: PROJECT_RESEARCH

OFFICIAL_URL / SOURCE_URL: `exchange_docs/DELTA/*`, `exchange_docs/DERIBIT/*`, `topics/FUNDING_PERPS.md`

ACCESS_DATE: 2026-09-02

STATUS: PARTIAL (index only; does not redo P1–P5)

AUTHORITY_LEVEL: mix — see matrix

RELEVANT_V3_2_PHASE: execution intel / EventRisk

==================================================

| Item | Research | Native? | V3.2 |
| --- | --- | --- | --- |
| Funding | VERIFIED venue formulas in `FUNDING_PERPS.md`; Delta `nfr` unit PARTIAL (P1 matrix) | EXCHANGE_NATIVE rates; next-time UNRESOLVED on Delta | PARTIAL_IN_V3_2 (EventRisk / Phase 5; Deribit often used live) |
| OI | VERIFIED fields `DELTA_TICKER_OI.md`, Deribit ticker | EXCHANGE_NATIVE | PARTIAL_IN_V3_2 (ingest; velocity RESEARCH) |
| Basis / premium | VERIFIED Deribit (M−I)/I; Delta mark vs index | EXCHANGE_NATIVE components | PARTIAL_IN_V3_2 |
| Mark vs index | VERIFIED | EXCHANGE_NATIVE | PARTIAL_IN_V3_2 |
| Liquidation | PARTIAL `LIQUIDATION_INTELLIGENCE.md` | mix native private / PROXY ccxt | FROZEN score; PARTIAL_IN_V3_2 |
| Long/short ratio | BLOCKED public (`FUTURES_BASIS_STRUCTURE.md`) | not in documented ticker schema | MISSING_IN_V3_2 |
| Expiry structure (dated futures) | PARTIAL (instruments lists) | EXCHANGE_NATIVE listings | PARTIAL_IN_V3_2 (perp-focused) |
| Perp–spot spread | same as premium/basis | DERIVED from native M,I,spot | PARTIAL_IN_V3_2 |

==================================================

SOURCE_NOTES:

Closure: `topics/FUTURES_BASIS_STRUCTURE.md`. Priorities 1 and 5 cover timestamp and liquidation.
