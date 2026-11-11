TITLE: FRED (Federal Reserve Economic Data)
AUTHOR / ORGANIZATION: Federal Reserve Bank of St. Louis
SOURCE_TYPE: OFFICIAL_DOC
OFFICIAL_URL / SOURCE_URL: https://fred.stlouisfed.org/
ACCESS_DATE: 2026-09-01
STATUS: VERIFIED
AUTHORITY_LEVEL: OFFICIAL
RELEVANT_V3_2_PHASE: macro shadow research (not scoring)

WHY_RELEVANT_TO_V3_2: DXY, yields, SPX-related series as **research/shadow** cross-asset. No causal edge claimed.

Shadow series map: `topics/MACRO_CROSS_ASSET.md`. DXY is ICE, not `DTWEXBGS`.
KEY_CONCEPTS: vintage/realtime vs revised series — lookahead if using revised prints as if known at T.
FAILURE_MODES: mixing units; timezone vs UTC crypto.
V3_2_MAPPING: MISSING in trading runtime. RESEARCH_ONLY. BLOCKED as Batch-1 input.
SOURCE_NOTES: https://fred.stlouisfed.org/ ; ALFRED for vintages
