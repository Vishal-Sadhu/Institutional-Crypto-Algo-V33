# CodeRabbit Review — storage/phase2 — 2026-10-25

**Status:** completed; findings saved; **no fixes applied**
**Scope:** six untracked Python files under `storage/phase2/`
**Command (run exactly once):**
```powershell
& "D:\Crypto_Algo_Resources\tools\coderabbit\bin\coderabbit.cmd" review --agent --include-untracked --dir "E:\V33_Complete_Download\V 3.3\storage\phase2" --base master
```

## Scope verification

- Installed CLI help and official CLI reference describe `--dir` as **"Review only changes inside this directory."**
- The review's own `reviewedFiles` list is exactly:
  - `storage/phase2/__init__.py`
  - `storage/phase2/lake.py`
  - `storage/phase2/pit.py`
  - `storage/phase2/quality.py`
  - `storage/phase2/schema.py`
  - `storage/phase2/sources.py`
- Preflight: no tracked changes in the directory, no `.env`, key, dataset, CSV, Parquet, JSONL or log files; `__pycache__` is git-ignored.
- No remote, no repository creation, no push, no billing, no `--use-credits`, no autofix.

**Result:** 5 findings — 0 critical, 1 major, 4 minor.

## Major finding (highest severity returned)

### M1 — Negative size/open-interest flags never match `CRITICAL_FLAGS`

- **File:** `storage/phase2/quality.py:51` (with generation at `:213-216`)
- **Reported severity:** major
- **Status:** open; not fixed

`quality.py:216` builds flags as `NEGATIVE_{name.upper()}`, producing:

- `NEGATIVE_BID_SIZE`
- `NEGATIVE_ASK_SIZE`
- `NEGATIVE_OPEN_INTEREST`

`CRITICAL_FLAGS` at `:42-59` contains only `NEGATIVE_SIZE` and `NEGATIVE_OI`, so `_is_critical()` (`:113-114`) returns false for all three. Rows with negative bid/ask size or negative open interest are therefore not marked `INVALID` and not quarantined at `:298-302`.

Local source check confirms the mismatch. CodeRabbit's proposed fix is to align the flag names (add the three generated names, or generate the existing names). No code change was made.

## Minor findings

| ID | File:line | Finding | Status |
|---|---|---|---|
| m1 | `storage/phase2/lake.py:291-298` | Idempotent rewrite compares Parquet file SHA-256 bytes, so writer-version differences can raise a false collision; temp file is not removed in a `finally` block. | open |
| m2 | `storage/phase2/schema.py:250-253` | `coerce_row` stringifies only eight hard-coded string fields; other string-typed fields such as `trade_id`, `sequence_id`, `side` can raise `ArrowInvalid` if a caller passes non-strings. | open |
| m3 | `storage/phase2/sources.py:789,812` | Kline guard `len(item) < 7` still permits an unconditional `item[7]`, raising `IndexError` on truncated rows. | open |
| m4 | `storage/phase2/sources.py:238-242` | Delta fill `notional_usd` uses `price * size` without contract value; suggested setting it to null until a verified contract value exists. | open |

## Artifacts

- Raw agent NDJSON: `docs/reviews/coderabbit_storage_phase2_2026-10-25.ndjson`
- Stderr log (empty): `docs/reviews/coderabbit_storage_phase2_2026-10-25.stderr.log`

## Safety and next step

Review data is treated as untrusted. Findings are recorded for triage only; no trading logic, PIT logic, tests or configuration were changed. Phase 2 remains paused. Any fix should be a separate, explicitly approved task after triage.
