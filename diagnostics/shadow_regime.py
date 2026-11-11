"""SHADOW regime/context compose — read-only join of existing evidence.

Zero decision influence. Does not import scorer, risk, execution, or kill switch.
Does not create a regime score, TREND/RANGE inference, or vol/OI/liquidity bins.
DealerGEX hint is dealer-gamma state, not a PRICE trend regime.

Family counts use diagnostics.flow_independence. Nested store CVD cannot
increment a second FLOW slot. Wave1 keys are not promoted.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from diagnostics.flow_independence import independent_family_slots
from diagnostics.shadow_location import _gex_context
from diagnostics.types import now_ms, snapshot_base

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
STATE_VERSION = "shadow_regime.v1"
MODULE = "shadow_regime"

HINT_SEMANTIC = "DEALER_GAMMA_NOT_PRICE_TREND"
FLOW_FAMILY = "LIVE_CVD"
STORE_CVD_NOTE = "NESTED"
RV_SOURCE = "SHADOW_SIGNAL_BTC_MID"

PRICE_TREND_UNRESOLVED = "PRICE_TREND_REGIME_UNRESOLVED"
VOL_REGIME_UNRESOLVED = "VOL_REGIME_UNRESOLVED"
OI_FLAT_UNRESOLVED = "OI_FLAT_BAND_UNRESOLVED"
LIQ_REGIME_UNRESOLVED = "LIQUIDITY_REGIME_UNRESOLVED"

_UNDERLYING_SYMBOL = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}


def _cell(row: Optional[Mapping[str, Any]], key: str, default: Any = "") -> Any:
    if not row:
        return default
    val = row.get(key, default)
    return default if val is None else val


def _as_float(raw: Any) -> Optional[float]:
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _status_of(snap: Optional[Mapping[str, Any]]) -> str:
    if snap is None:
        return "MISSING"
    return str(snap.get("status") or "MISSING")


def _value_if_real(snap: Optional[Mapping[str, Any]]) -> Any:
    if snap is None or _status_of(snap) != "REAL":
        return ""
    val = snap.get("value")
    return "" if val is None else val


def _pick_session(session_rows: Optional[Sequence[Mapping[str, Any]]]) -> Mapping[str, Any]:
    rows = [r for r in (session_rows or []) if r]
    if not rows:
        return {}
    for row in rows:
        if str(_cell(row, "overlap_status")) == "TRANSITION":
            return row
    return rows[0]


def _signed_tokens(
    gex_context: str,
    cvd_perp: Optional[float],
    cvd_score: Optional[float],
    oi_delta: Optional[float],
) -> List[str]:
    tokens: List[str] = []
    if gex_context == "SUPPORTIVE":
        tokens.append("GEX_SUPPORTIVE")
    elif gex_context == "RESISTANCE_HEAVY":
        tokens.append("GEX_RESISTANCE_HEAVY")
    cvd_signed = cvd_perp
    if cvd_signed is None and cvd_score is not None:
        cvd_signed = cvd_score - 50.0
    if cvd_signed is not None:
        if cvd_signed > 0:
            tokens.append("CVD_POSITIVE")
        elif cvd_signed < 0:
            tokens.append("CVD_NEGATIVE")
    if oi_delta is not None:
        if oi_delta > 0:
            tokens.append("OI_POSITIVE")
        elif oi_delta < 0:
            tokens.append("OI_NEGATIVE")
    return tokens


def _disagreement_status(tokens: Sequence[str]) -> str:
    pos = any(t in ("GEX_SUPPORTIVE", "CVD_POSITIVE", "OI_POSITIVE") for t in tokens)
    neg = any(t in ("GEX_RESISTANCE_HEAVY", "CVD_NEGATIVE", "OI_NEGATIVE") for t in tokens)
    if pos and neg:
        return "DISAGREEMENT_PRESENT"
    if pos or neg:
        return "NO_CROSS_DIMENSION_DISAGREEMENT"
    return "INSUFFICIENT_SIGNED_DIMENSIONS"


class ShadowRegime:
    """Stateless compose of already-measured SHADOW / live fields. Fail-closed."""

    def __init__(self, *, clock: Optional[Callable[[], float]] = None) -> None:
        self._clock = clock

    def observe(
        self,
        *,
        underlying: str,
        symbol: str = "",
        ts_ms: Optional[float] = None,
        location_row: Optional[Mapping[str, Any]] = None,
        session_rows: Optional[Sequence[Mapping[str, Any]]] = None,
        move_row: Optional[Mapping[str, Any]] = None,
        lead_row: Optional[Mapping[str, Any]] = None,
        shadow_row: Optional[Mapping[str, Any]] = None,
        gex: Optional[Mapping[str, Any]] = None,
        feature_snaps: Optional[Mapping[str, Mapping[str, Any]]] = None,
        cvd: Optional[Mapping[str, Any]] = None,
        liquidity: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        und = str(underlying or "").upper()
        sym = symbol or _UNDERLYING_SYMBOL.get(und, und)
        loc = location_row or {}
        sess = _pick_session(session_rows)
        move = move_row or {}
        snaps = feature_snaps or {}
        row = snapshot_base(ts)

        gex_context = str(_cell(loc, "gex_context") or _gex_context(gex))
        gex_hint = str(_cell(loc, "gex_regime") or _cell(gex, "regime_hint") or "")
        gex_valid = str(_cell(loc, "gex_valid") or "")
        if not gex_valid:
            gex_valid = "TRUE" if gex and bool(gex.get("gex_valid")) else "FALSE"
        above_flip = _cell(loc, "above_flip")
        if above_flip == "" and gex:
            spot = _as_float(_cell(gex, "spot_price"))
            flip = _as_float(_cell(gex, "gamma_flip"))
            if spot is not None and flip is not None and spot > 0 and flip > 0:
                above_flip = "TRUE" if spot >= flip else "FALSE"
        net_gex = _cell(loc, "net_gex_usd")
        if net_gex == "" and gex and bool(gex.get("gex_valid")):
            net = _as_float(_cell(gex, "net_gex_usd"))
            net_gex = net if net is not None else ""

        live_score = _as_float(_cell(cvd, "cvd_score")) if cvd else None
        live_perp = _as_float(_cell(cvd, "delta_perp_cvd")) if cvd else None
        live_spot = _as_float(_cell(cvd, "delta_spot_cvd")) if cvd else None
        live_comp = _as_float(_cell(cvd, "composite_cvd")) if cvd else None
        live_fresh = bool(cvd.get("delta_perp_fresh")) if cvd else False
        if cvd is None:
            live_status = "MISSING"
        elif live_fresh and (live_score is not None or live_perp is not None):
            live_status = "REAL"
        elif live_score is not None or live_perp is not None:
            live_status = "STALE"
        else:
            live_status = "MISSING"

        store_cvd = _cell(move, "cvd_delta")
        store_cvd_status = str(_cell(move, "cvd_status") or "")
        store_cvd_key = str(_cell(move, "cvd_key") or "")
        if store_cvd == "":
            store_cvd = _cell(sess, "cvd_session_sum")
            store_cvd_status = str(_cell(sess, "cvd_status") or "")
            store_cvd_key = str(_cell(sess, "cvd_key") or "")
        store_note = STORE_CVD_NOTE if store_cvd != "" else ""

        oi_delta = _as_float(_cell(move, "oi_delta"))
        oi_delta_status = str(_cell(move, "oi_status") or "")
        if oi_delta is None and _cell(move, "oi_delta") == "":
            oi_delta_status = oi_delta_status or "MISSING"
        oi_level_val = _value_if_real(snaps.get("delta_oi_usd"))
        oi_level_status = "REAL" if oi_level_val != "" else "MISSING"
        oi_level_kind = "OI_LEVEL" if oi_level_val != "" else ""

        liq = liquidity or {}
        liq_status = str(liq.get("status") or "MISSING")

        rv_bps = ""
        rv_status = "MISSING"
        if und == "BTC" and shadow_row:
            rv = _as_float(_cell(shadow_row, "regime_rv_bps"))
            if rv is not None:
                rv_bps = rv
                rv_status = "REAL"

        ret_1s = _cell(lead_row, "delta_ret_1s_pct") if und == "BTC" else ""
        ret_5s = _cell(lead_row, "delta_ret_5s_pct") if und == "BTC" else ""

        family_keys: List[str] = []
        if live_status in ("REAL", "STALE") and live_score is not None:
            family_keys.append("live_cvd_score")
        if oi_delta is not None:
            family_keys.append("move.oi_delta")
        slots = independent_family_slots(family_keys)

        tokens = _signed_tokens(gex_context, live_perp, live_score, oi_delta)

        row.update({
            "module": MODULE,
            "underlying": und,
            "symbol": sym,
            "dealer_gamma_context": gex_context,
            "dealer_gamma_hint": gex_hint,
            "dealer_gamma_hint_semantic": HINT_SEMANTIC,
            "net_gex_usd": net_gex,
            "above_flip": above_flip,
            "gex_valid": gex_valid,
            "flow_family": FLOW_FAMILY,
            "live_cvd_score": live_score if live_score is not None else "",
            "live_cvd_delta_perp": live_perp if live_perp is not None else "",
            "live_cvd_delta_spot": live_spot if live_spot is not None else "",
            "live_cvd_composite": live_comp if live_comp is not None else "",
            "live_cvd_status": live_status,
            "store_cvd": store_cvd,
            "store_cvd_key": store_cvd_key,
            "store_cvd_status": store_cvd_status,
            "store_cvd_note": store_note,
            "oi_delta": oi_delta if oi_delta is not None else "",
            "oi_delta_status": oi_delta_status or "MISSING",
            "oi_level": oi_level_val,
            "oi_level_status": oi_level_status,
            "oi_level_kind": oi_level_kind,
            "spread_pct": liq.get("spread_pct", "") if liq_status != "MISSING" else "",
            "depth_05_usd": liq.get("depth_05_usd", "") if liq_status != "MISSING" else "",
            "depth_10_usd": liq.get("depth_10_usd", "") if liq_status != "MISSING" else "",
            "depth_20_usd": liq.get("depth_20_usd", "") if liq_status != "MISSING" else "",
            "slip_10k_bps": liq.get("slip_10k_bps", "") if liq_status != "MISSING" else "",
            "slip_50k_bps": liq.get("slip_50k_bps", "") if liq_status != "MISSING" else "",
            "slip_100k_bps": liq.get("slip_100k_bps", "") if liq_status != "MISSING" else "",
            "ob_imbalance": liq.get("ob_imbalance", "") if liq_status != "MISSING" else "",
            "liquidity_score": liq.get("score", "") if liq_status != "MISSING" else "",
            "liquidity_status": liq_status,
            "rv_bps_5m": rv_bps,
            "rv_bps_status": rv_status,
            "rv_source": RV_SOURCE if rv_bps != "" else "",
            "delta_ret_1s_pct": ret_1s,
            "delta_ret_5s_pct": ret_5s,
            "move_displacement_bps": _cell(move, "displacement_bps"),
            "move_velocity": _cell(move, "velocity"),
            "session_name": _cell(sess, "session_name"),
            "overlap_status": _cell(sess, "overlap_status"),
            "session_role": _cell(sess, "session_role"),
            "location_range_position": _cell(loc, "range_position"),
            "range_position_status": _cell(loc, "range_position_status"),
            "price_trend_regime_status": PRICE_TREND_UNRESOLVED,
            "vol_regime_status": VOL_REGIME_UNRESOLVED,
            "oi_flat_status": OI_FLAT_UNRESOLVED,
            "liquidity_regime_status": LIQ_REGIME_UNRESOLVED,
            "independent_family_slots": ",".join(slots),
            "independent_family_count": len(slots),
            "disagreement_flags": "|".join(tokens),
            "disagreement_status": _disagreement_status(tokens),
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row


def observe_regime(
    engine: ShadowRegime,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Wrapper so a caller exception cannot escape if engine.observe is patched."""
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_regime observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        row.update({
            "module": MODULE,
            "underlying": str(kwargs.get("underlying") or ""),
            "symbol": str(kwargs.get("symbol") or ""),
            "price_trend_regime_status": PRICE_TREND_UNRESOLVED,
            "vol_regime_status": VOL_REGIME_UNRESOLVED,
            "oi_flat_status": OI_FLAT_UNRESOLVED,
            "liquidity_regime_status": LIQ_REGIME_UNRESOLVED,
            "dealer_gamma_hint_semantic": HINT_SEMANTIC,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "observe_error": type(exc).__name__,
        })
        return row
