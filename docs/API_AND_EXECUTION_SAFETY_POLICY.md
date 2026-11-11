# API AND EXECUTION SAFETY POLICY — RECORDED 2026-11-11

**Status:** policy in force. Verified statically against the repository the same day.
**Project:** `E:\V33_Complete_Download\V 3.3`
**Runtime:** `D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe`

---

## 1. Policy (authoritative, verbatim)

- Live market-data collection from Delta, Deribit and Binance/Bybit is permitted through public
  or read-only API access.
- Live L2, trades, options, OI, funding and other available market data must remain usable for
  analysis and PAPER validation.
- Real order placement, modification, cancellation and position changes are prohibited during
  development/testing.
- API permissions must be verified and execution functions disabled.
- Unit tests must mock authenticated trading operations.
- Read-only market-data collection must not be disabled merely because it is live.
- The approved three-pillar architecture (DEC-017) and all existing risk controls are preserved.
- Live execution must never be enabled without separate explicit authorization.

## 2. Static verification matrix

| Requirement | Mechanism found | Evidence | Status |
|---|---|---|---|
| Default is PAPER | `parse_mode("") → ExecutionMode.PAPER`; `configured_mode_raw()` falls back to `"PAPER"`; committed config `execution.mode: PAPER` | `config/execution_mode.py:81-101`; `config/config.yaml:88-90` | **PASS** |
| Committed config mode | `mode: PAPER`, `instrument_mode: BOTH` | `config/config.yaml:88-91` | **PASS** |
| PAPER blocks exchange orders | `exchange_orders_allowed(PAPER) is False`; `assert_exchange_order_allowed(PAPER, …)` raises `ExecutionModeError("PAPER mode blocked …")` | `config/execution_mode.py:208-256` | **PASS** |
| Order path is guarded, not just documented | `DeltaAdapter._install_order_guard()` wraps ccxt `create_order` (sync + async) so any accidental REST order path re-checks the gate | `adapters/delta_adapter.py:556-581` | **PASS** |
| Every order entry point re-checks | `_assert_order_path` → `assert_exchange_order_allowed`; called at `adapters/delta_adapter.py:525, 547, 1637` and by `execution/options_paper_engine.py`, `datasets/_phase8a_smoke.py`, `datasets/_phase10_validate.py` | as listed | **PASS** |
| Cancellation blocked in PAPER | `cancel_order` returns `False` before any REST call when `mode is PAPER or emergency_kill_active()` | `adapters/delta_adapter.py:1684-1692` | **PASS** |
| Deribit can never trade | `assert_deribit_order_blocked()` always raises (`intelligence venue only`) | `config/execution_mode.py:123-129`; used by `adapters/deribit_adapter.py`, `execution/options_paper_engine.py` | **PASS** |
| Options LIVE fails closed | router returns `OPTIONS_LIVE_NOT_IMPLEMENTED_FAIL_CLOSED` (or drops options evaluation) when mode is LIVE | `execution/instrument_router.py:44-54` | **PASS** |
| LIVE requires explicit token + credentials + non-testnet | `validate_mode_against_venues` raises without `V32_LIVE_CONFIRM`, with `DELTA_TESTNET=true`, without credentials, or bound to a testnet host | `config/execution_mode.py:159-205` | **PASS** |
| TESTNET cannot reach production hosts | production-host markers rejected | `config/execution_mode.py:29-45, 178-187` | **PASS** |
| Hard kill switch | `V32_EMERGENCY_KILL=1` or kill-file existence blocks **every** mode, checked on every attempt | `config/execution_mode.py:66-78, 216-233` | **PASS** |
| No fund-movement capability | no `withdraw`/`transfer` usage under `adapters/` | `grep -rln "withdraw" adapters` → none | **PASS** |
| Fail-safe resolver | `DeltaAdapter._execution_mode()` returns `PAPER` if settings fail to load | `adapters/delta_adapter.py:425-429` | **PASS** |
| Market data stays enabled in PAPER | `paper_safety_invariants` states "PAPER: market data allowed; paper broker only; create_order blocked"; the mode gate is scoped to orders only | `config/execution_mode.py:215-231` | **PASS** |
| PAPER orders are local | `execution/paper_broker.py`, `execution/options_paper_engine.py` (paper broker, no venue call) | as listed | **PASS** |
| Tests mock authenticated operations | existing convention uses hand-built fake exchanges (`DeltaAdapter.__new__` + stub class, `tests/test_dynamic_exit.py:151-164`); new `tests/test_execution_safety_policy.py` asserts the mocked `create_order` is never reached | `tests/test_dynamic_exit.py`, `tests/test_execution_safety_policy.py` | **PASS (convention)** — no `unittest.mock` was used before; `unittest.mock.patch.dict` is now used for env isolation |
| No test requires real credentials | `grep -rn "DeltaAdapter(" tests/` → no construction with credentials | as listed | **PASS** |
| Runtime environment | `V32_EXECUTION_MODE`, `V32_LIVE_CONFIRM`, `V32_EMERGENCY_KILL` may be set in the operator shell or a `.env` | not read (secrets) | **NOT_VERIFIED** |

### Kill-switch state at inspection

`EMERGENCY_KILL` file: **absent** (`ls EMERGENCY_KILL` → no such file) ⇒ kill **armed, not active**.
The kill switch is therefore not the thing preventing orders — the PAPER default is.

## 3. What is prohibited and how it is prevented

| Prohibited action | Prevention |
|---|---|
| `create_order` | mode gate + ccxt method wrap (`delta_adapter.py:556-581`) |
| `cancel_order` | early return in PAPER/kill (`:1684-1688`) |
| order modification | no `edit_order` implementation exists in `adapters/` |
| leverage / position changes | no `set_leverage` implementation exists in `adapters/` |
| Deribit execution | unconditional `ExecutionModeError` |
| options LIVE | router fails closed |
| fund movement | no `withdraw`/`transfer` code path |
| LIVE start | requires `V32_LIVE_CONFIRM=I_UNDERSTAND_THIS_SENDS_REAL_ORDERS` **and** credentials **and** non-testnet, plus operator authorization |

## 4. Not verified (honest gaps)

1. **Runtime environment values** — `V32_EXECUTION_MODE` / `V32_LIVE_CONFIRM` / `V32_EMERGENCY_KILL`
   were not read (they may live in `.env`, which must not be opened). A shell/PowerShell check is
   provided below.
2. **No live API permission probe was performed.** Reading key permissions would require an
   authenticated call. The policy is satisfied by disabling the execution functions instead, which
   is stronger and needs no credential use. If key-level verification is required later, use a
   read-only key and a dedicated task.
3. **The new test file has NOT been executed** — the command reviewer refused every `python`/`pytest`
   invocation in this session (see `NEXT_SESSION.md`).

## 5. Manual verification commands (PowerShell, no secrets printed)

```powershell
cd "E:\V33_Complete_Download\V 3.3"

# 1. Environment gate (prints names only, never values of the confirm token)
Get-ChildItem Env:V32_EXECUTION_MODE,Env:V32_LIVE_CONFIRM,Env:V32_EMERGENCY_KILL -ErrorAction SilentlyContinue |
  Select-Object Name, @{n='Set';e={ if ($_.Value) {'YES'} else {'NO'} }}

# 2. Print the execution-mode banner (PAPER expected; LIVE ORDERS = DISABLED expected)
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -c "from config.execution_mode import resolve_execution_mode, print_mode_banner; print_mode_banner(resolve_execution_mode())"

# 3. Enforcement tests (mocked authenticated ops, no network)
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/test_execution_safety_policy.py -q

# 4. Regression
D:\Crypto_Algo_Resources\venvs\v33\Scripts\python.exe -m pytest tests/ -q
```

Expected banner lines under the approved development posture:
`V3.2 PAPER`, `LIVE ORDERS = DISABLED`, `PAPER SENDS REAL : NO`,
`PAPER LOOPS : NOT STARTED (set V32_PAPER_START=1)`, `EMERGENCY KILL : armed`.

## 6. Standing constraints carried forward

- No live order path may be enabled by any future task without separate explicit authorization.
- Market-data collection (public/read-only) must not be disabled for convenience.
- Any new test that touches an authenticated operation must mock it and must assert the real call
  was not reached.
- DEC-017 venue roles and all existing risk controls remain unchanged.
