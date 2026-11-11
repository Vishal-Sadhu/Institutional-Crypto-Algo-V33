"""Phase 7 — Delayed Label Store manifest (declarative registry + frozen helpers).

A label is a forward price-path outcome anchored at a decision timestamp
`label_ts_ms`. This module fixes every semantic constant of the label store so
that any redefinition is distinguished as a NEW `label_version` (via
`definition_hash`) rather than an in-place edit.

MFE/MAE sign convention (FROZEN, explicit):
  * MFE (Maximum Favorable Excursion) is ALWAYS >= 0.
  * MAE (Maximum Adverse Excursion)    is ALWAYS <= 0.
  * The Phase 0 legacy CSV convention is UNCHANGED. That harness stores
    ``mae = -low_bps`` for BULLISH (POSITIVE on an adverse move) and
    ``mfe = high_bps`` (which can be NEGATIVE when the favorable side never
    exceeded entry). Phase 7 does NOT rewrite the CSV; the mapping is
    documented and reproducible, not redefined.

This module imports nothing from scoring/risk/execution/adapters.
"""
from __future__ import annotations

import hashlib
import json
from typing import Optional, Tuple

# ── Frozen label semantics ───────────────────────────────────────────────────
LABEL_VERSION = 1
HORIZONS_MS: Tuple[int, ...] = (5_000, 15_000, 30_000, 60_000)
SETTLE_MS = 2_000                       # ingest + settle buffer for the mark path
MARK_SOURCE = "delta_perp_ticker_mid"   # canonical mark series (v1: no tape prints)
ANCHOR_RULE = "grid_right_edge_or_event_ts"
MFE_MAE_CONVENTION = "MFE>=0; MAE<=0; Phase0 CSV legacy unchanged"

# Canonical feature grids (mirror features.feature_manifest; NOT imported).
GRID_FAST_MS = 1000
GRID_OPTIONS_MS = 5000

# Canonical venue symbols per underlying (frozen config.assets).
DELTA_PERP = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
DERIBIT_PERP = {"BTC": "BTC-PERPETUAL", "ETH": "ETH-PERPETUAL"}

UNDERLYINGS: Tuple[str, ...] = ("BTC", "ETH")

BULL_BEAR_THRESHOLD_BPS = 5.0

_MAX_HORIZON_MS = max(HORIZONS_MS)
FINALIZE_DELAY_MS = _MAX_HORIZON_MS + SETTLE_MS  # 62_000 ms


def definition_hash() -> str:
    """Stable SHA-256 prefix over every semantic knob of the label store.

    Any change to horizons, settle, mark source, anchor rule, or the MFE/MAE
    convention produces a different hash => a NEW label_version.
    """
    canon = json.dumps(
        {
            "horizons": list(HORIZONS_MS),
            "settle_ms": SETTLE_MS,
            "mark_source": MARK_SOURCE,
            "anchor_rule": ANCHOR_RULE,
            "mfe_mae_convention": MFE_MAE_CONVENTION,
            "grid_fast_ms": GRID_FAST_MS,
            "bull_bear_threshold_bps": BULL_BEAR_THRESHOLD_BPS,
        },
        sort_keys=True,
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def mfe_mae(bias: Optional[str], high_bps: Optional[float], low_bps: Optional[float]):
    """Directional excursion from entry, in bps (pure, frozen, sign-corrected).

    FROZEN sign convention:
      * MFE (favorable) is ALWAYS >= 0.
      * MAE (adverse)   is ALWAYS <= 0.
      * NEUTRAL/unknown bias returns (None, None).

      BULLISH: favorable = up  -> MFE = max(0, high_bps); MAE = min(0, low_bps).
      BEARISH: favorable = down -> MFE = max(0, -low_bps); MAE = -max(0, high_bps).

    This intentionally DIFFERS from the Phase 0 CSV convention described in the
    module docstring; that legacy convention is preserved unchanged and this
    helper is applied only at join/analysis time.
    """
    if high_bps is None or low_bps is None:
        return None, None
    b = (bias or "").strip().upper()
    if b in ("BULLISH", "BULL", "LONG"):
        return max(0.0, high_bps), min(0.0, low_bps)
    if b in ("BEARISH", "BEAR", "SHORT"):
        return max(0.0, -low_bps), -max(0.0, high_bps)
    return None, None


def bull_bear(return_bps: Optional[float], threshold_bps: float = BULL_BEAR_THRESHOLD_BPS) -> str:
    """Directional label from a horizon return, thresholded (frozen)."""
    if return_bps is None:
        return "NEUTRAL"
    if return_bps >= threshold_bps:
        return "BULL"
    if return_bps <= -threshold_bps:
        return "BEAR"
    return "NEUTRAL"
