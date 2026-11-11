# Trading Knowledge Library (index)

Not a content dump. Each row: topic → local note → best source → status → phase.

| TOPIC | LOCAL_NOTE | BEST_SOURCE | STATUS | RELEVANT_PHASE |
| --- | --- | --- | --- | --- |
| OFI / Cont | `topics/OFI.md` | arXiv:1011.6402 | RESEARCHED | 1B L2 (not started) |
| Crypto L2 microstructure | `topics/CRYPTO_MICROSTRUCTURE.md` | Delta/Deribit books | PARTIAL | 5/6, 1B |
| VPIN | `topics/VPIN.md` | Easley et al. RFS 2012 | VERIFIED research; NOT_IMPLEMENTED | flow research |
| Funding / perps | `topics/FUNDING_PERPS.md` | Ackerer arXiv:2310.11771 + venue specs | RESEARCHED | 5, EventRisk |
| Deribit options / Black-76 / GEX class | `topics/DERIBIT_OPTIONS.md` | Deribit Inverse Options + ticker | RESEARCHED | options intel |
| Options native vs derived matrix | `topics/OPTIONS_SURFACE_CLASSIFICATION.md` | public/ticker + book_summary | PARTIAL | intel / 4 |
| Implied move conventions | `topics/IMPLIED_MOVE.md` | DVOL Insights + named heuristics | PARTIAL | intel |
| Walk-forward validation | `topics/WALK_FORWARD_VALIDATION.md` | methodology (no V3.2 windows) | PARTIAL | Phase 11 / 8 |
| Block bootstrap | `topics/BLOCK_BOOTSTRAP.md` | Künsch 1989; Politis–Romano 1994 | PARTIAL | Phase 11 |
| Options 25Δ / SVI / PCR | `topics/OPTIONS_25D_SVI_PCR.md` | Malz 677; Gatheral arXiv:1204.0646 | PARTIAL | OPTIONS_UPGRADE |
| Validation params vs source | `topics/VALIDATION_SOURCE_VS_EMPIRICAL.md` | project + Politis–White identity | PARTIAL | VALIDATION |
| Perps basis / L/S | `topics/FUTURES_BASIS_STRUCTURE.md` | Delta/Deribit | PARTIAL / L/S BLOCKED | SCORING_UPGRADE |
| Execution quality | `topics/EXECUTION_QUALITY.md` | AC/Perold + Delta | PARTIAL | EXECUTION_REFINEMENT |
| Macro join / risk-on-off | `topics/MACRO_JOIN_AND_RISK_ON_OFF.md` | ICE/FRED/CME | PARTIAL | MACRO_SHADOW |
| Future-use map | `library/MASTER_ALGO_FUTURE_USE_MAP.md` | this library | — | all phases |
| Market impact / IS | `topics/MARKET_IMPACT.md` + `papers/ALMGREN_CHRISS_EXECUTION.md` | J. Risk doi:10.21314/jor.2001.041 | PARTIAL | exec 5 |
| Execution slippage | `topics/EXECUTION_SLIPPAGE.md` | Delta order + book | PARTIAL | exec 5 |
| Stops | `topics/STOP_EXIT_MANAGEMENT.md` | Delta stop_trigger_method | PARTIAL | roadmap 6 |
| Sizing | `topics/RISK_POSITION_SIZING.md` | V3.2 risk code | PARTIAL | roadmap 7 |
| Purge / embargo | `topics/PURGE_EMBARGO.md` | AFML identity + V3.2 62s code | PARTIAL | Phase 11 |
| Newey–West HAC | `topics/NEWEY_WEST_HAC.md` | Econometrica 1987 | PARTIAL; HAC deferred | Phase 11 |
| Financial ML / CPCV / DSR / PBO | `topics/FINANCIAL_ML.md` + `topics/CPCV_DSR_PBO.md` | Wiley AFML + SSRN abstracts | PARTIAL; ML not started | 8, 11 |
| Liquidations | `topics/LIQUIDATION_INTELLIGENCE.md` | Delta/Deribit APIs | PARTIAL; score frozen | scoring 4–5 |
| Delta timestamp units | `exchange_docs/DELTA/DELTA_TIMESTAMP_UNIT_MATRIX.md` | docs.delta.exchange | PARTIAL; mixed units | ingest / EventRisk |
| Delta REST/WS/funding/book/orders | `exchange_docs/DELTA/*` | https://docs.delta.exchange/ | VERIFIED / PARTIAL | execution venue |
| Deribit API/greeks/IV/book/trades/funding | `exchange_docs/DERIBIT/*` | https://docs.deribit.com/ | VERIFIED | intel venue |
| IBKR / CME / VIX | `exchange_docs/IBKR|CME|CBOE` | official portals | SOURCE_ONLY or non-venue | not execution |
| AFML / Chan / Sinclair / Natenberg | `references/TRADING/BOOKS/*` | publishers | SOURCE_ONLY / PARTIAL | research |
| FRED macro | `references/MACRO/FRED.md` | fred.stlouisfed.org | VERIFIED portal | shadow only |
| Primary paper pointers | `papers/*` | arXiv/doi | mix VERIFIED/PARTIAL | — |

Venue policy: Delta = execution; Deribit = intelligence. LIVE disabled.
