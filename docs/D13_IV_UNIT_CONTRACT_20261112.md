# D-13 IV unit contract — 2026-11-12

**Verdict:** Deribit native-percent → D-13 decimal mismatch verified and corrected at
the Phase 4 replay input boundary. Delta REST `quotes.mark_iv` scale remains formally
unresolved from the consulted documentation and is unchanged. **Phase 5 BLOCKED**.
Scope is IV scaling only; no revision to dealer-sign, GEX, Vanna, Charm, spot/forward,
year-fraction, multiplier or risk/execution assumptions.

## Official contracts checked

- [Deribit ticker](https://docs.deribit.com/api-reference/market-data/public-ticker)
  identifies `mark_iv` as mark-price IV; the [book-summary contract](https://docs.deribit.com/api-reference/market-data/public-get_book_summary_by_currency)
  identifies the corresponding field. These field descriptions do not independently
  spell out the scale. Deribit's [IV API convention](https://docs.deribit.com/api-reference/trading/private-buy)
  explicitly uses percentage units (100 represents 100%); consulted as documentation
  only, with no authenticated call/order. Its [inverse-options specification](https://support.deribit.com/hc/en-us/articles/31424939096093-Inverse-Options)
  defines the pricing formula, index/forward relationship and yearly time basis.
  Those official contracts, existing Phase 3 percent conversion and the stored-price
  cross-check below together establish the missing /100. This is not an inference from
  IV magnitude or an assertion that the market-data field prose alone states percent.
- [Delta India API](https://docs.delta.exchange/#get-tickers-for-products) describes
  ticker IV fields and shows fractional bid/ask examples; the current REST schema does
  not explicitly establish the unit of `quotes.mark_iv`. The websocket qiv example is
  a different field/channel and is not proof for the stored REST field. No blanket
  percent conversion of Delta is justified from examples or numeric size alone.

## Source → normalized → exposure

| Stage | Deribit | Delta |
|---|---|---|
| Stored raw field | `mark_iv` from `/public/get_book_summary_by_currency`; ticker also supplies `mark_iv` | `quotes.mark_iv` from `/v2/tickers?contract_types=call_options,put_options` |
| Normalization | `storage/phase2/sources.py::normalize_deribit_book_summary` and `normalize_deribit_option_ticker` preserve numeric native IV | `normalize_delta_option_chain` preserves native numeric IV |
| Stored canonical field | `implied_volatility`, float, native scale retained; not universally decimal | Same field, venue-native scale; do not assume cross-venue unit equality |
| D-13 real path | `tools/phase4_run.py::load_events` maps Deribit chain rows into OPTION_CHAIN; previously copied native IV unchanged | No Delta chain in this loader's D-13 reference path; Delta remains execution/local trigger |
| Consumer | `features/options_exposure.py::dealer_options_exposure` feeds sigma to analytic gamma fallback and finite-difference Vanna/Charm; requires decimal IV | Any future Delta exposure path needs an explicit proven input-unit mapping first |

Existing `features/math_checks.py::implied_vol_normalize` already implements declared
`percent` / `decimal` conversion; Phase 3 uses it with `percent` for Deribit. Reused it
in the replay loader instead of changing archive semantics or implementing another rule.
The loader adds `implied_volatility_unit=decimal`, `raw_implied_volatility` and
`raw_implied_volatility_unit=percent` in the event payload. D-13's direct API continues
to require decimal IV; fixtures/direct callers are not automatically reinterpreted.

## Real stored evidence (read-only)

Root R: `D:\V33_Phase5_Evidence_Recovery\phase5_continuity_network_retry_20261110\live`.
All files below remain unchanged; hashes computed from file bytes.

| File relative to R | SHA-256 |
|---|---|
| `raw_immutable/deribit/options_chain/date=2026-11-10/run=20261110T141130Z-11876.jsonl` | `1583481cec813e26bbee78348d0309cdd65591f34e2b7b06baa08ae51233f8de` |
| `normalized/deribit/options_chain/date=2026-11-10/part-adc16730cc477ebe-8760rows.parquet` | `a1d79860ba9763bc459a8676038cca8416c1ba3acfa16232dd398e752e5f9eb5` |
| `raw_immutable/delta/options_chain/date=2026-11-10/run=20261110T141130Z-11876.jsonl` | `ee851d80d00d53e0495200f950b5d22765ff1edc188bb71d77f117a606d57830` |
| `normalized/delta/options_chain/date=2026-11-10/part-4d9c6e1ce5568d0f-494rows.parquet` | `8bd05b82ce28dfd15d885a7aa4a373181b3860bc88fa62ea6f796d73379d4a68` |

- Deribit raw line 1: `BTC-20NOV26-74000-C`, native `mark_iv=36.74`, normalized
  `implied_volatility=36.74`; source fetch and normalized receipt both
  `1794319899298` (2026-11-10T14:11:39.298Z). Expiry `1795161600000`, strike 74000,
  underlying/forward 73896.02, estimated delivery/index 73795.5, mark price 0.02321537 BTC.
  Raw payload canonical hash independently matches
  `ebaff8b4cbeee81c2b4ce81eafca26543cc442577bada58f6d49adcee2d1c805`.
  Another raw→normalized observation is 40.22→40.22 for `BTC-25JUN27-108000-C`.
- Delta raw line 1: `C-BTC-75200-131126`, native string `quotes.mark_iv="0.36403368"`
  equals `mark_vol`; normalized IV 0.36403368; fetch/receipt `1794319891658`.
  Raw payload canonical hash independently matches
  `f247739180abe1e0a8922b213e40df22ae96948d271434bf493b052d9910c421`.
  Equality proves preservation, not the field's formal unit.
- These normalized rows have null `source_file`/`source_payload_sha256`; linkage here is
  explicit file inspection plus symbol, value and exact receipt match. Do not claim a
  populated per-row hash chain that these files do not carry.

Independent scalar pricing diagnostic used the official Deribit formula with raw
`creation_timestamp=1794319899010`, expiry above, T in 365-day years and
R=ln(forward/index)/T. With sigma **0.3674**, reconstructed coin price is
**0.0232618173**, versus stored **0.02321537** (absolute error 0.0000464473).
Using unchanged native **36.74** as sigma gives **0.9973083090** (error 0.9740929390).
This compares competing declared unit mappings to observed price; it does not choose a
unit by value threshold. Residual pricing differences and current D-13 model assumptions
are not recalibrated by this task.

Offline one-row D-13 diagnostic (existing r=0, 365.25-year assumptions retained) changed
gamma-fallback GEX from −71.2016 to −640668.4379 when the IV boundary was corrected.
That row has no venue gamma, so scaling affects analytic gamma, not just Vanna/Charm.
One strike still has no valid flip/dealer block. No trade or profitability claim follows.

## Minimal fix and focused validation

Changes: `tools/phase4_run.py` boundary conversion/provenance labels;
`features/options_exposure.py` docstring clarifies input contract;
`tests/test_d13_iv_contract.py` adds six UNIT_TEST_ONLY cases. Tests exercise actual
normalization → real loader logic (fixture file I/O isolated) → D-13 against independent
closed-form gamma/Vanna/Charm, declared percent inputs 0.55/40.22/150 without thresholds,
null IV remaining unavailable, native archive values unchanged, and Delta not rescaled.

Runtime `D:\V33_Runtime\venv\Scripts\python.exe`; TEMP/TMP/Hypothesis storage on project D:.

```text
python -B -m pytest tests/test_d13_iv_contract.py tests/test_d13_options_exposure.py tests/test_phase5_parity.py tests/test_phase4_venue_role.py tests/test_execution_safety_policy.py -q -p no:cacheprovider
143 passed, 6 subtests passed in 27.48s
python -B -m ruff check tools/phase4_run.py tests/test_d13_iv_contract.py --select F --output-format concise
All checks passed
git diff --check: PASS
```

Tools actually used: existing Python/Polars for real Parquet reads, JSON/SHA-256 and
independent scalar pricing; official web documentation; existing normalization and IV
helper; pytest and Ruff. Graft INDEX read, CLI unavailable per current environment;
source/tests used. No installed dependencies changed, full suite, data capture, raw file
rewrite, live orders, staging, commit or push. Starting HEAD `48fe4c9`, pre-existing
untracked `backtesting/data/` preserved. Current-model exception remains bounded.

**Remaining:** Delta REST mark-IV unit needs an explicit official contract; direct D-13
callers must supply decimal input, and any other native-data loader needs its own explicit
mapping. Spot/forward/rate/time/multiplier assumptions, missing Deribit event times,
reference clock uncertainty and concurrent OI/funding acceptance are unchanged.
Next bounded task: resolve Deribit timestamp semantics or the saved clock-domain contract
under explicit authorization; no capture starts automatically. Phase 5 remains BLOCKED.
