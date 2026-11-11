# Causal robust z (Wave 1B)

- **Topic:** Past-only median / MAD / robust z for shadow series
- **Status:** RESEARCHED — implemented as DERIVED/PROXY of closed REAL values
- **V3.2 status:** `PHASE1B_WAVE1B_IMPLEMENTED_PAST_ONLY`

## Formula

For a closed REAL observation \(x_t\) and past window \(W\) of previously closed REAL values only:

\[
\mathrm{median}_{past}=\mathrm{median}(x_{t-W},\ldots,x_{t-1})
\]

\[
\mathrm{MAD}_{past}=\mathrm{median}_i |x_i-\mathrm{median}_{past}|
\]

\[
z_t = 0.67448975\cdot\frac{x_t-\mathrm{median}_{past}}{\mathrm{MAD}_{past}}
\]

\(0.67448975=\Phi^{-1}(3/4)\) is a Gaussian *scale* constant, not an alert threshold. **No z clipping. No z>k flag.**

Even-n median = mean of the two central order statistics.

## Window

- `window_n=30`: **VERIFIED_EXISTING_CONVENTION** (`diagnostics.types.EWMA_TAU_S` = 30s at 1s grid). Hashed into z-feature specs.
- `min_obs=2`: **MATHEMATICALLY_JUSTIFIED** floor. MAD of a singleton is identically 0, so n=1 cannot express dispersion. Not an alert. Hashed; FeatureBuilder does not invent a silent fallback.

Wave 1A keys do not include window fields (hashes unchanged).

## Causal rules

- Current \(x_t\) is **excluded** from its own baseline, then appended if REAL.
- MISSING/STALE/INVALID never become 0 in the window.
- NaN/inf rejected (`INVALID_X`).
- \(n<\mathrm{min\_obs}\) → MISSING `INSUFFICIENT_HISTORY`.
- MAD=0 and \(x_t=\mathrm{median}\) → REAL z=0 (**observed zero deviation**, not a numerical fallback).
- MAD=0 and \(x_t\neq\mathrm{median}\) → MISSING `MAD_ZERO` (no inf).
- Event-transition continuity (prev L1 / OFI acc / accel / sweep acc): reset on invalid L1, gap, reconnect.
- Robust distribution deque: reset on **gap/reconnect only** (count window must not span a time hole). A single invalid L1 does **not** delete the rolling REAL baseline.
- Quiet MISSING buckets (no L1 transition): **keep** history, do not append.

State: `deque(maxlen=window_n)` per underlying.

## Targets

| series | robust-z? | reason |
| --- | --- | --- |
| snapshot OFI proxy | yes | unbounded signed size, heavy tails |
| microprice relative_fraction | yes | small but not box-bounded |
| OFI accel | no | redundant with OFI z (already a difference) |
| queue pressure | no | already in \([-1,1]\); z is ML-hostile near bounds |
| sweep counts | no | sparse integers; MAD=0 common |

Keys: `delta_ofi_l1_snapshot_proxy_robust_z_1s`, `delta_l1_microprice_dev_robust_z_1s`.

Payload includes `median_past`, `mad_past`, `n_hist`, `window_n`, `min_obs`, `scale`.
