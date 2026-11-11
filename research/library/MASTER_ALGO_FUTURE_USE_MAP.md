# Master Algo future-use map

Reuse these notes in later phases. Do not start Phase 1B from this file.

**Future-use tags:** PHASE1B | SCORING_UPGRADE | OPTIONS_UPGRADE | MACRO_SHADOW | EXECUTION_REFINEMENT | RISK_SIZING | VALIDATION | ML | DEPLOYMENT_MONITORING | FUTURE_ONLY

**Research status (strict):** VERIFIED | PARTIAL | BLOCKED | NOT_APPLICABLE

Implementation truth remains repo code. LIVE disabled.

| CAPABILITY | NOTE | RESEARCH_STATUS | FUTURE_USE |
| --- | --- | --- | --- |
| L2 / OFI | `topics/OFI.md` | VERIFIED (paper+topic) | PHASE1B |
| Crypto L2 / book | `CRYPTO_MICROSTRUCTURE.md`, Delta/Deribit books | PARTIAL | PHASE1B, EXECUTION_REFINEMENT |
| VPIN | `VPIN.md` | VERIFIED research | PHASE1B / SCORING_UPGRADE (shadow) |
| Funding / premium | `FUNDING_PERPS.md`, `FUTURES_BASIS_STRUCTURE.md` | VERIFIED venue premium; nfr unit PARTIAL | SCORING_UPGRADE, EXECUTION_REFINEMENT |
| OI / OI acceleration | `DELTA_TICKER_OI.md`, basis note | VERIFIED OI field; accel MODEL_DEPENDENT | SCORING_UPGRADE |
| Basis / perp–spot | `FUTURES_BASIS_STRUCTURE.md` | VERIFIED as (M−I)/I | SCORING_UPGRADE |
| Contango (dated) | same | PARTIAL | FUTURE_ONLY (perp execution now) |
| Long/short ratio public | same | BLOCKED (not in Delta public docs) | FUTURE_ONLY if venue adds field |
| Account long/short | private positions | VERIFIED as private | RISK_SIZING, DEPLOYMENT_MONITORING |
| Liquidation / cascade | `LIQUIDATION_INTELLIGENCE.md` | PARTIAL; cascade BLOCKED native | SCORING_UPGRADE (unfreeze later) |
| Timestamp units | `DELTA_TIMESTAMP_UNIT_MATRIX.md` | PARTIAL (some FAIL_CLOSED) | EXECUTION_REFINEMENT, VALIDATION |
| ATM IV / smile / 25Δ | `OPTIONS_SURFACE_CLASSIFICATION.md`, `OPTIONS_25D_SVI_PCR.md` | PARTIAL | OPTIONS_UPGRADE |
| SVI | same | PARTIAL | OPTIONS_UPGRADE |
| Implied move | `IMPLIED_MOVE.md` | PARTIAL | OPTIONS_UPGRADE |
| DVOL | `DERIBIT_DVOL.md` + vol-index API | PARTIAL | OPTIONS_UPGRADE |
| PCR / OI concentration / pinning | `OPTIONS_25D_SVI_PCR.md` | PARTIAL; pinning not native | OPTIONS_UPGRADE / SCORING_UPGRADE |
| Forward Greeks | `DERIBIT_GREEKS.md` | VERIFIED ticker | OPTIONS_UPGRADE |
| GEX / flip / vanna / charm | `DERIBIT_OPTIONS.md` | PARTIAL; native BLOCKED | SCORING_UPGRADE, OPTIONS_UPGRADE |
| Dealer positioning | classification | BLOCKED native | FUTURE_ONLY |
| Walk-forward / nested | `WALK_FORWARD_VALIDATION.md`, `VALIDATION_SOURCE_VS_EMPIRICAL.md` | PARTIAL | VALIDATION, ML |
| Block / stationary bootstrap | `BLOCK_BOOTSTRAP.md` | PARTIAL | VALIDATION |
| HAC | `NEWEY_WEST_HAC.md` | PARTIAL | VALIDATION |
| CPCV / DSR / PBO | `CPCV_DSR_PBO.md` | PARTIAL | VALIDATION, ML |
| Purge 62s | `PURGE_EMBARGO.md` | VERIFIED code vs AFML PARTIAL | VALIDATION |
| DXY / FX / yields / WTI | `MACRO_*` | mix VERIFIED/PARTIAL | MACRO_SHADOW |
| ES/NQ/VIX/DAX/SX5E | same | PARTIAL | MACRO_SHADOW |
| Risk-on/off composite | `MACRO_JOIN_AND_RISK_ON_OFF.md` | PARTIAL (not a ticker) | MACRO_SHADOW |
| Almgren–Chriss / IS | `ALMGREN_CHRISS_EXECUTION.md`, `EXECUTION_QUALITY.md` | PARTIAL | EXECUTION_REFINEMENT |
| Adverse selection / latency / fill quality | `EXECUTION_QUALITY.md` | PARTIAL | EXECUTION_REFINEMENT, DEPLOYMENT_MONITORING |
| Stops / sizing | existing topic notes | PARTIAL | RISK_SIZING |
| ML challenger | `FINANCIAL_ML.md` | PARTIAL | ML |
| LIVE pilot | `execution_mode.py` | NOT_APPLICABLE until gates | FUTURE_ONLY |
| Vector DB in runtime | Chroma/Qdrant notes | BLOCKED | FUTURE_ONLY (never in algo runtime this policy) |

Phase 1B is **not** started by this map.
