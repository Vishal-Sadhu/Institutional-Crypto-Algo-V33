TITLE: Deribit OI and 24h volume (chain aggregation)

AUTHOR / ORGANIZATION: Deribit

SOURCE_TYPE: OFFICIAL_DOC

OFFICIAL_URL / SOURCE_URL:
- https://docs.deribit.com/api-reference/market-data/public-ticker
- https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency

ACCESS_DATE: 2026-09-02

STATUS: VERIFIED (field units)

AUTHORITY_LEVEL: OFFICIAL

RELEVANT_V3_2_PHASE: options OI walls; PCR research

==================================================

NATIVE FIELDS

- `open_interest`: options = **base coin**; inverse perps/futures = **USD**.
- `stats.volume` (ticker): 24h volume in **base currency**.
- Book summary: `volume`, `volume_usd`, `open_interest`, `creation_timestamp` (ms).

No native fields: PCR, OI-by-strike table, OI-by-expiry table, concentration, pinning.

==================================================

DERIVED AGGREGATIONS

Group instruments by parsed strike / expiry / call-put. PCR_vol = sum call volume / sum put volume (or put/call — **state the ratio**). PCR_OI similarly. Concentration = top-N share. Pinning = research hypothesis that spot gravitates to max-OI strike near expiry — **not** documented by Deribit.

==================================================

V3_2_MAPPING:

ALREADY_IMPLEMENTED: OI on option rows; some net call−put OI USD.
MISSING: official PCR; pinning metric.
RESEARCH_ONLY: concentration / expiry buckets (GEX engine has related buckets — MODEL_DEPENDENT).

==================================================

SOURCE_NOTES:

Cross-ref `topics/OPTIONS_SURFACE_CLASSIFICATION.md`.
