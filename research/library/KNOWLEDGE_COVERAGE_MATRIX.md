# Master Algo knowledge coverage matrix

Roadmap: `MASTER_ALGO_ROADMAP.md`. Future-use tags: `library/MASTER_ALGO_FUTURE_USE_MAP.md`.

**Research status (strict):** VERIFIED | PARTIAL | BLOCKED | NOT_APPLICABLE  
**V3.2 status:** ALREADY_IMPLEMENTED | PARTIAL_IN_V3_2 | MISSING_IN_V3_2 | RESEARCH_ONLY | FUTURE_PHASE  
**Future use:** PHASE1B | SCORING_UPGRADE | OPTIONS_UPGRADE | MACRO_SHADOW | EXECUTION_REFINEMENT | RISK_SIZING | VALIDATION | ML | DEPLOYMENT_MONITORING | FUTURE_ONLY

LIVE disabled. Phase 1B Wave 1A PROXY OFI + Wave 1B sweep PROXY / robust-z shipped as shadow features. Residual still BLOCKED. Trading scorer frozen for this research pass.

---

## A. Validation

| CAPABILITY | LOCAL_NOTE | RESEARCH_STATUS | V3_2_STATUS | FUTURE_USE |
| --- | --- | --- | --- | --- |
| Narrow Phase 11 / IC | `validation/` | VERIFIED mechanics | ALREADY_IMPLEMENTED | VALIDATION |
| Full Batch-1 scorer validation | `classify.py` | BLOCKED (engines) | BLOCKED reconstruct | VALIDATION |
| HAC | `NEWEY_WEST_HAC.md` | PARTIAL (PDF unread; no L) | MISSING_IN_V3_2 | VALIDATION |
| CPCV / DSR / PBO | `CPCV_DSR_PBO.md` | PARTIAL (abstracts; book unread) | MISSING_IN_V3_2 | VALIDATION, ML |
| Purge 62s | `PURGE_EMBARGO.md` | VERIFIED in code; AFML PARTIAL | ALREADY_IMPLEMENTED | VALIDATION |
| Embargo length | same | PARTIAL (0 default; 300s empirical) | PARTIAL_IN_V3_2 | VALIDATION |
| Walk-forward designs | `WALK_FORWARD_VALIDATION.md`, `VALIDATION_SOURCE_VS_EMPIRICAL.md` | PARTIAL (no L/H/S) | MISSING_IN_V3_2 | VALIDATION, ML |
| Nested validation | same | PARTIAL | MISSING_IN_V3_2 | VALIDATION, ML |
| MBB / stationary bootstrap | `BLOCK_BOOTSTRAP.md` | PARTIAL (no ℓ/p; PW2004 unread) | MISSING_IN_V3_2 | VALIDATION |
| Regime-aware CV | WF note | PARTIAL | MISSING_IN_V3_2 | VALIDATION |

---

## B. Futures / perps

| ITEM | LOCAL_NOTE | RESEARCH_STATUS | V3_2_STATUS | FUTURE_USE |
| --- | --- | --- | --- | --- |
| Funding | `FUNDING_PERPS.md` | VERIFIED formulas; `nfr` PARTIAL | PARTIAL_IN_V3_2 | SCORING_UPGRADE, EXECUTION_REFINEMENT |
| OI | `DELTA_TICKER_OI.md` | VERIFIED fields | PARTIAL_IN_V3_2 | SCORING_UPGRADE |
| OI acceleration | `FUTURES_BASIS_STRUCTURE.md` | PARTIAL (MODEL_DEPENDENT clock) | MISSING_IN_V3_2 | SCORING_UPGRADE |
| Basis / premium (M−I)/I | same | VERIFIED | PARTIAL_IN_V3_2 | SCORING_UPGRADE |
| Perp–spot (M−S)/S | same | VERIFIED as derivation | PARTIAL_IN_V3_2 | SCORING_UPGRADE |
| Contango/backwardation (dated) | same | PARTIAL | MISSING_IN_V3_2 | FUTURE_ONLY |
| Expiry structure | `DELTA_PRODUCTS_PERPS.md` | VERIFIED contract_types | PARTIAL_IN_V3_2 (perp exec) | EXECUTION_REFINEMENT |
| Public long/short ratio | `FUTURES_BASIS_STRUCTURE.md` | BLOCKED (no Delta public field) | MISSING_IN_V3_2 | FUTURE_ONLY |
| Account vs position ratio | same | VERIFIED private size; not market | PARTIAL_IN_V3_2 | RISK_SIZING |
| Liquidation cascade | `LIQUIDATION_INTELLIGENCE.md` | BLOCKED as native cascade; PARTIAL private/public | PARTIAL_IN_V3_2 (score frozen) | SCORING_UPGRADE |
| Timestamp units | `DELTA_TIMESTAMP_UNIT_MATRIX.md` | PARTIAL | PARTIAL_IN_V3_2 | EXECUTION_REFINEMENT, VALIDATION |

---

## C. Options

| ITEM | LOCAL_NOTE | RESEARCH_STATUS | V3_2_STATUS | FUTURE_USE |
| --- | --- | --- | --- | --- |
| Native IV / greeks | `DERIBIT_IV.md`, `DERIBIT_GREEKS.md` | VERIFIED | PARTIAL_IN_V3_2 | OPTIONS_UPGRADE |
| Forward-based Greeks | same + `OPTIONS_SURFACE_CLASSIFICATION.md` | VERIFIED ticker; recompute MODEL_DEPENDENT | PARTIAL_IN_V3_2 | OPTIONS_UPGRADE |
| ATM IV | classification | PARTIAL (definition) | PARTIAL_IN_V3_2 (proxy) | OPTIONS_UPGRADE |
| 25Δ RR methodology | `OPTIONS_25D_SVI_PCR.md`, Malz 677 | PARTIAL (FX RR VERIFIED; crypto solve MODEL_DEPENDENT) | PARTIAL_IN_V3_2 (PROXY band) | OPTIONS_UPGRADE |
| Smile / SVI | same, arXiv:1204.0646 | PARTIAL (raw SVI VERIFIED; no-arb fit PARTIAL) | MISSING_IN_V3_2 | OPTIONS_UPGRADE |
| Term structure | classification | PARTIAL | PARTIAL_IN_V3_2 | OPTIONS_UPGRADE |
| Implied move | `IMPLIED_MOVE.md` | PARTIAL (conventions; no universal formula) | MISSING_IN_V3_2 | OPTIONS_UPGRADE |
| DVOL | `DERIBIT_DVOL.md` | PARTIAL (API path VERIFIED; unit/algebra PARTIAL) | MISSING_IN_V3_2 | OPTIONS_UPGRADE |
| PCR | `OPTIONS_25D_SVI_PCR.md` | PARTIAL (conventions; not native) | MISSING_IN_V3_2 | OPTIONS_UPGRADE |
| OI by strike/expiry | `DERIBIT_OI_AND_VOLUME.md` | VERIFIED field; aggregation DERIVED | PARTIAL_IN_V3_2 | OPTIONS_UPGRADE |
| OI concentration | PCR note | PARTIAL (N empirical) | PARTIAL_IN_V3_2 | OPTIONS_UPGRADE, SCORING_UPGRADE |
| Pinning | PCR note | PARTIAL / not native | RESEARCH_ONLY | OPTIONS_UPGRADE |
| GEX / gamma flip | `DERIBIT_OPTIONS.md` | PARTIAL; native BLOCKED | PARTIAL_IN_V3_2; history BLOCKED | SCORING_UPGRADE, OPTIONS_UPGRADE |
| Vanna / Charm | same | PARTIAL (Haug; native BLOCKED) | PARTIAL_IN_V3_2 | SCORING_UPGRADE |
| Dealer positioning | classification | BLOCKED native | RESEARCH_ONLY | FUTURE_ONLY |

Formula source remains `topics/DERIBIT_OPTIONS.md` (RESEARCHED — not downgraded).

---

## D. Macro / cross-asset (MACRO_SHADOW)

| ITEM | LOCAL_NOTE | RESEARCH_STATUS | V3_2_STATUS | FUTURE_USE |
| --- | --- | --- | --- | --- |
| DXY | `DXY_ICE.md` | PARTIAL (weights VERIFIED) | RESEARCH_ONLY | MACRO_SHADOW |
| EURUSD / USDJPY | `FX_EURUSD_USDJPY.md` | VERIFIED daily Fed IDs | RESEARCH_ONLY | MACRO_SHADOW |
| DAX / EURO STOXX 50 | `EQUITY_INDEX_EUROPE.md` | PARTIAL | RESEARCH_ONLY | MACRO_SHADOW |
| ES / NQ | `CME_EQUITY_FUTURES.md` | PARTIAL (hours PARTIAL) | RESEARCH_ONLY | MACRO_SHADOW |
| VIX | `CBOE_VIX.md` | PARTIAL (white paper unread) | RESEARCH_ONLY | MACRO_SHADOW |
| 2Y / 10Y / T10Y2Y | `US_TREASURY_YIELDS.md` | VERIFIED FRED IDs | RESEARCH_ONLY | MACRO_SHADOW |
| Crude WTI | `COMMODITIES_OIL_GOLD.md` | PARTIAL (EIA identity VERIFIED) | RESEARCH_ONLY | MACRO_SHADOW |
| Gold | same | PARTIAL | RESEARCH_ONLY | MACRO_SHADOW |
| Session/holiday/stale join | `MACRO_JOIN_AND_RISK_ON_OFF.md` | PARTIAL | RESEARCH_ONLY | MACRO_SHADOW |
| BTC/ETH corr instability | same | PARTIAL (qualitative) | RESEARCH_ONLY | MACRO_SHADOW |
| Risk-on/off composite | same | PARTIAL (not a ticker) | RESEARCH_ONLY | MACRO_SHADOW |
| Copper / NG / Nikkei / HSI | — | NOT_APPLICABLE (optional skip) | — | FUTURE_ONLY |

---

## E. Execution / risk / other

| CAPABILITY | LOCAL_NOTE | RESEARCH_STATUS | V3_2_STATUS | FUTURE_USE |
| --- | --- | --- | --- | --- |
| Almgren–Chriss | `ALMGREN_CHRISS_EXECUTION.md` | PARTIAL (abstract; PDF unread) | MISSING_IN_V3_2 | EXECUTION_REFINEMENT |
| Implementation shortfall | `PEROLD_1988_*`, `EXECUTION_QUALITY.md` | PARTIAL | MISSING_IN_V3_2 | EXECUTION_REFINEMENT |
| Adverse selection / impact / fills / latency | `EXECUTION_QUALITY.md` | PARTIAL | PARTIAL_IN_V3_2 (PAPER path) | EXECUTION_REFINEMENT, DEPLOYMENT_MONITORING |
| OFI / L2 | `OFI.md` | VERIFIED | PARTIAL_IN_V3_2 (Wave 1A snapshot OFI **PROXY** only; exact CKS BLOCKED) | PHASE1B |
| Sweep evidence | `SWEEP_EVIDENCE.md` | PARTIAL (no L3) | PARTIAL_IN_V3_2 (Wave 1B **PROXY** coincidence; not sweep truth) | PHASE1B |
| Robust z / MAD | `ROBUST_Z.md` | VERIFIED formula | PARTIAL_IN_V3_2 (Wave 1B past-only OFI + microprice z; QP not z-scored) | PHASE1B, ML |
| Liquidity residual | — | BLOCKED units | BLOCKED (book size vs tape amount vs notional) | PHASE1B |
| VPIN | `VPIN.md` | VERIFIED | MISSING_IN_V3_2 | PHASE1B |
| Stops | `STOP_EXIT_MANAGEMENT.md` | PARTIAL | PARTIAL_IN_V3_2 | RISK_SIZING |
| Sizing | `RISK_POSITION_SIZING.md` | PARTIAL | PARTIAL_IN_V3_2 | RISK_SIZING |
| ML | `FINANCIAL_ML.md` | PARTIAL | MISSING_IN_V3_2 | ML |
| LIVE | `execution_mode.py` | NOT_APPLICABLE until gates | BLOCKED | FUTURE_ONLY |
| Vector DB runtime | Chroma/Qdrant | BLOCKED policy | BLOCKED | FUTURE_ONLY |

Venue: Delta execution; Deribit intelligence. No 100% completion claimed.
