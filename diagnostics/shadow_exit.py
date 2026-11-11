"""SHADOW stop / trailing / runner / large-move observability.

Does not close positions, place orders, or change incumbent stop/target.
Does not invent trail distance, runner split, time-exit, confidence-exit,
or regime-exit thresholds. Does not import InstitutionalScorer, execution,
or Wave keys.

Candidate stop (SHADOW only): recompute the *incumbent* structure-stop
geometry on a live verified gamma_flip. Does not use current price as a
fake swing. Does not apply a new ATR/vol multiplier.

Trail distance, runner allocation, dynamic TP, and true ATR mapping remain
explicitly unresolved until a validated contract exists.

Post-exit continuation is SHADOW RAM only: after production closes at the
incumbent 1.5R (or stop), keep observing live price so MFE left on the
table can be measured. Never a second Position / never sent to RiskManager.

Incumbent production exits remain:
  RiskManager.check_stops / Position.stop_triggered
  ExecutionEngine._monitor_loop STOP / TARGET
  KillSwitch → close_all_positions
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from diagnostics.types import now_ms, snapshot_base
from risk.risk_manager import LIVE_ATR_PROXY_FRACTION, compute_structure_stop_price

PROPOSED_STOP_STATUS = "UNRESOLVED"
PROPOSED_TP_STATUS = "TP_RULE_UNRESOLVED"
PROPOSED_TRAIL_STATUS = "TRAIL_DISTANCE_UNRESOLVED"
TIME_EXIT_STATUS = "TIME_EXIT_THRESHOLD_UNRESOLVED"
CONFIDENCE_EXIT_STATUS = "CONFIDENCE_EXIT_UNRESOLVED"
REGIME_EXIT_STATUS = "REGIME_EXIT_UNRESOLVED"
PERSISTENCE_STATUS = "PERSISTENCE_BLOCKER"
VOLATILITY_STATUS = "VOLATILITY_INPUT_UNRESOLVED"
STRUCTURE_MISSING = "STRUCTURE_INPUT_MISSING"
CANDIDATE_STOP_OK = "INCUMBENT_GEOMETRY_LIVE_STRUCTURE"
MAE_MFE_SAMPLE_STATUS = "MAE_MFE_CALIBRATION_BLOCKED_BY_SAMPLE"
RUNNER_STATUS = "RUNNER_ALLOCATION_UNRESOLVED"
STRUCTURE_EXIT_STATUS = "STRUCTURE_EXIT_RULE_UNRESOLVED"
INITIAL_STOP_STATUS = "INITIAL_DYNAMIC_STOP_UNRESOLVED"
PREMATURE_EXIT_STATUS = "PREMATURE_EXIT_LABEL_UNRESOLVED"
CALIBRATION_STATUS = "CALIBRATION_SAMPLE_GATE_UNRESOLVED"
PULLBACK_SAMPLE_STATUS = "PULLBACK_CALIBRATION_BLOCKED_BY_SAMPLE"
COUNTERFACTUAL_TRAIL_STATUS = "COUNTERFACTUAL_TRAIL_BLOCKED_UNTIL_DISTANCE"
STATE_VERSION = "shadow_exit.v2"
MICROSTRUCTURE_STATUS = "OBSERVED_NOT_IN_FORMULA"

# In-process path / ratchet / post-exit continuation. Same lifetime as PAPER (RAM).
# Not durable; must not be used for production trailing or runner sizing.
_PATH: Dict[str, Dict[str, Any]] = {}
_RATCHET: Dict[str, float] = {}
_CONTINUATION: Dict[str, Dict[str, Any]] = {}
_SURVIVED_PULLBACKS: List[float] = []


def reset_water_marks() -> None:
    _PATH.clear()
    _RATCHET.clear()
    _CONTINUATION.clear()
    _SURVIVED_PULLBACKS.clear()


def _water_key(symbol: str, opened_ms: float) -> str:
    return f"{symbol}|{opened_ms}"


def _structure_side(side: str) -> str:
    s = (side or "").upper()
    if s in ("LONG", "BUY"):
        return "buy"
    return "sell"


def _is_long(side: str) -> bool:
    return (side or "").upper() in ("LONG", "BUY")


def _is_short(side: str) -> bool:
    return (side or "").upper() in ("SHORT", "SELL")


def _blank_path(*, side: str, price: float, entry: Any, stop: Any, target: Any, size: Any) -> Dict[str, Any]:
    return {
        "high_water": price,
        "low_water": price,
        "max_pullback_lifetime": 0.0,
        "max_pullback_from_peak": 0.0,
        "last_survived_pullback": "",
        "incumbent_target_hit": False,
        "first_target_hit_ts_ms": "",
        "first_target_hit_price": "",
        "extreme_at_target": "",
        "post_target_extreme": "",
        "max_pullback_after_target": 0.0,
        "side": side,
        "entry": entry,
        "stop": stop,
        "target": target,
        "size": size,
        "last_exit_reason": "",
    }


def _advance_path(st: Dict[str, Any], *, price: float, ts_ms: float, side: str) -> Dict[str, Any]:
    """Causal HWM/LWM + pullback/target-hit marks. Requires a valid current price."""
    old_hw = float(st["high_water"])
    old_lw = float(st["low_water"])
    st["high_water"] = max(old_hw, price)
    st["low_water"] = min(old_lw, price)
    long = _is_long(side)
    if long:
        if st["high_water"] > old_hw + 1e-12 and float(st["max_pullback_from_peak"]) > 1e-12:
            survived = float(st["max_pullback_from_peak"])
            st["last_survived_pullback"] = survived
            _SURVIVED_PULLBACKS.append(survived)
            st["max_pullback_from_peak"] = 0.0
        pb = max(0.0, float(st["high_water"]) - price)
    elif _is_short(side):
        if st["low_water"] < old_lw - 1e-12 and float(st["max_pullback_from_peak"]) > 1e-12:
            survived = float(st["max_pullback_from_peak"])
            st["last_survived_pullback"] = survived
            _SURVIVED_PULLBACKS.append(survived)
            st["max_pullback_from_peak"] = 0.0
        pb = max(0.0, price - float(st["low_water"]))
    else:
        pb = 0.0
    st["max_pullback_from_peak"] = max(float(st["max_pullback_from_peak"]), pb)
    st["max_pullback_lifetime"] = max(float(st["max_pullback_lifetime"]), pb)

    tgt = st.get("target")
    try:
        tgt_f = float(tgt) if tgt not in ("", None) else 0.0
    except (TypeError, ValueError):
        tgt_f = 0.0
    if (not st["incumbent_target_hit"]) and tgt_f > 0 and incumbent_target_would_fire(side, tgt_f, price):
        st["incumbent_target_hit"] = True
        st["first_target_hit_ts_ms"] = ts_ms
        st["first_target_hit_price"] = price
        st["extreme_at_target"] = st["high_water"] if long else st["low_water"]
        st["post_target_extreme"] = price
        st["max_pullback_after_target"] = 0.0
    if st["incumbent_target_hit"]:
        if long:
            ext = max(float(st["post_target_extreme"] or price), float(st["high_water"]))
            st["post_target_extreme"] = ext
            st["max_pullback_after_target"] = max(
                float(st["max_pullback_after_target"] or 0.0),
                max(0.0, ext - price),
            )
        elif _is_short(side):
            ext = min(float(st["post_target_extreme"] or price), float(st["low_water"]))
            st["post_target_extreme"] = ext
            st["max_pullback_after_target"] = max(
                float(st["max_pullback_after_target"] or 0.0),
                max(0.0, price - ext),
            )
    return st


def _update_open_path(
    *,
    symbol: str,
    opened_ms: float,
    price: float,
    side: str,
    ts_ms: float,
    entry: Any,
    stop: Any,
    target: Any,
    size: Any,
) -> Dict[str, Any]:
    key = _water_key(symbol, opened_ms)
    prev = _PATH.get(key)
    if prev is None:
        st = _blank_path(side=side, price=price, entry=entry, stop=stop, target=target, size=size)
    else:
        st = dict(prev)
        st["side"] = side
        if entry not in ("", None):
            st["entry"] = entry
        if stop not in ("", None):
            st["stop"] = stop
        if target not in ("", None):
            st["target"] = target
        if size not in ("", None):
            st["size"] = size
    _advance_path(st, price=price, ts_ms=ts_ms, side=side)
    _PATH[key] = st
    return st


def _park_closed_paths(live_keys: set) -> None:
    stale = [k for k in list(_PATH) if k not in live_keys]
    for k in stale:
        parked = _PATH.pop(k, None)
        if parked is not None:
            _CONTINUATION[k.split("|", 1)[0]] = parked


def ratchet_trail_level(
    *,
    side: str,
    raw: float,
    prev: Optional[float],
    incumbent_stop: Optional[float] = None,
) -> float:
    """Favorable-direction-only trail ratchet. Does not invent a distance.

    Callers must supply a defensible `raw` trail *level*. This helper only
    enforces monotonicity. Not used for production Position.stop_price.
    """
    s = (side or "").upper()
    val = raw
    if s in ("LONG", "BUY"):
        if prev is not None:
            val = max(val, prev)
        if incumbent_stop is not None and incumbent_stop > 0:
            val = max(val, incumbent_stop)
    elif s in ("SHORT", "SELL"):
        if prev is not None:
            val = min(val, prev)
        if incumbent_stop is not None and incumbent_stop > 0:
            val = min(val, incumbent_stop)
    return val


def descriptive_pullback_stats(values: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """Descriptive only. No percentile-as-trail, no sample-count gate, no optimum."""
    xs = [float(v) for v in (values if values is not None else _SURVIVED_PULLBACKS)]
    if not xs:
        return {
            "n": 0,
            "min": "",
            "max": "",
            "mean": "",
            "median": "",
            "status": PULLBACK_SAMPLE_STATUS,
            "calibration_status": CALIBRATION_STATUS,
        }
    s = sorted(xs)
    n = len(s)
    mean = sum(s) / n
    if n % 2:
        med = s[n // 2]
    else:
        med = 0.5 * (s[n // 2 - 1] + s[n // 2])
    return {
        "n": n,
        "min": s[0],
        "max": s[-1],
        "mean": mean,
        "median": med,
        "status": "DESCRIPTIVE_ONLY_NO_OPTIMUM",
        "calibration_status": CALIBRATION_STATUS,
    }


def incumbent_stop_would_fire(side: str, stop_price: float, current_price: float) -> bool:
    """Same inequality as Position.stop_triggered. SHADOW observation only."""
    if stop_price <= 0 or current_price <= 0:
        return False
    s = side.upper()
    if s in ("LONG", "BUY"):
        return current_price <= stop_price
    if s in ("SHORT", "SELL"):
        return current_price >= stop_price
    return False


def incumbent_target_would_fire(side: str, target_price: float, current_price: float) -> bool:
    """Same inequality as ExecutionEngine._monitor_loop target check."""
    if target_price <= 0 or current_price <= 0:
        return False
    s = side.upper()
    if s in ("LONG", "BUY"):
        return current_price >= target_price
    if s in ("SHORT", "SELL"):
        return current_price <= target_price
    return False


def _parse_pos_float(pos: Mapping[str, Any], key: str) -> Optional[float]:
    raw = pos.get(key)
    if raw is None or raw == "":
        return None
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    return v


def live_structure_candidate_stop(
    side: str,
    current_price: float,
    gamma_flip: float,
) -> Tuple[Optional[float], str]:
    """SHADOW candidate: incumbent buffer around a verified gamma_flip only.

    Does not treat current_price as swing structure.
    Uses LIVE_ATR_PROXY_FRACTION already locked in production (not a new multiplier).
    """
    if current_price <= 0:
        return None, "INVALID_INPUT"
    if gamma_flip is None or gamma_flip <= 0:
        return None, STRUCTURE_MISSING
    atr_proxy = current_price * LIVE_ATR_PROXY_FRACTION
    stop = compute_structure_stop_price(
        side=_structure_side(side),
        swing_level=gamma_flip,
        current_price=current_price,
        atr_value=atr_proxy,
        gamma_flip=gamma_flip,
    )
    if stop <= 0:
        return None, "INVALID_INPUT"
    s = side.upper()
    if s in ("LONG", "BUY") and stop >= current_price:
        return None, "INVALID_INPUT"
    if s in ("SHORT", "SELL") and stop <= current_price:
        return None, "INVALID_INPUT"
    return stop, CANDIDATE_STOP_OK


def _ratchet_stop(
    *,
    side: str,
    key: str,
    raw: float,
    incumbent_stop: Optional[float],
    live_keys: set,
) -> float:
    """Favorable-direction only. Never mutates Position.stop_price."""
    stale = [k for k in list(_RATCHET) if k not in live_keys]
    for k in stale:
        _RATCHET.pop(k, None)
    prev = _RATCHET.get(key)
    s = side.upper()
    floor = incumbent_stop if incumbent_stop is not None and incumbent_stop > 0 else None
    if s in ("LONG", "BUY"):
        val = raw
        if floor is not None:
            val = max(val, floor)
        if prev is not None:
            val = max(val, prev)
    elif s in ("SHORT", "SELL"):
        val = raw
        if floor is not None:
            val = min(val, floor)
        if prev is not None:
            val = min(val, prev)
    else:
        val = raw
    _RATCHET[key] = val
    return val


def observe_exits(
    positions: Iterable[Mapping[str, Any]],
    *,
    ts_ms: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """Build diagnostic rows. Never a production close."""
    ts = float(ts_ms if ts_ms is not None else now_ms())
    pos_list = list(positions)
    live_keys = {
        _water_key(str(p.get("symbol") or ""), float(p.get("opened_ms") or 0.0))
        for p in pos_list
        if str(p.get("side") or "").upper() not in ("", "FLAT")
        and float(p.get("opened_ms") or 0.0) > 0
    }
    open_symbols = {
        str(p.get("symbol") or "")
        for p in pos_list
        if str(p.get("side") or "").upper() not in ("", "FLAT")
    }
    for sym in list(_CONTINUATION):
        if sym in open_symbols:
            _CONTINUATION.pop(sym, None)
    # Park paths whose position is no longer open *before* FLAT rows so the
    # first post-exit snapshot can observe continuation MFE.
    _park_closed_paths(live_keys)
    rows: List[Dict[str, Any]] = []
    for pos in pos_list:
        rows.append(_observe_one(pos, ts, live_keys))
    rstale = [k for k in list(_RATCHET) if k not in live_keys]
    for k in rstale:
        _RATCHET.pop(k, None)
    return rows


def _path_metrics(st: Mapping[str, Any], *, side: str, current_price: Any) -> Dict[str, Any]:
    long = _is_long(side)
    hw = st.get("high_water")
    lw = st.get("low_water")
    entry = _coerce_float(st.get("entry"))
    stop = _coerce_float(st.get("stop"))
    target = _coerce_float(st.get("target"))
    favorable = ""
    pullback = ""
    if long and isinstance(hw, (int, float)) and entry is not None:
        favorable = max(0.0, float(hw) - entry)
        if isinstance(current_price, float):
            pullback = max(0.0, float(hw) - current_price)
        else:
            pullback = float(st.get("max_pullback_from_peak") or 0.0)
    elif _is_short(side) and isinstance(lw, (int, float)) and entry is not None:
        favorable = max(0.0, entry - float(lw))
        if isinstance(current_price, float):
            pullback = max(0.0, current_price - float(lw))
        else:
            pullback = float(st.get("max_pullback_from_peak") or 0.0)

    risk_d = ""
    current_r: Any = ""
    mfe_r: Any = ""
    reached_2r: Any = ""
    reached_3r: Any = ""
    if entry is not None and stop is not None:
        rd = abs(entry - stop)
        if rd > 1e-12:
            risk_d = rd
            if isinstance(current_price, float):
                signed = (current_price - entry) if long else (entry - current_price)
                current_r = signed / rd
            if favorable != "":
                mfe_r = float(favorable) / rd
                reached_2r = "TRUE" if mfe_r >= 2.0 else "FALSE"
                reached_3r = "TRUE" if mfe_r >= 3.0 else "FALSE"

    post_mfe: Any = ""
    profit_left: Any = ""
    hit = bool(st.get("incumbent_target_hit"))
    if hit:
        ext = _coerce_float(st.get("post_target_extreme"))
        hit_px = _coerce_float(st.get("first_target_hit_price"))
        if ext is not None and hit_px is not None:
            post_mfe = max(0.0, (ext - hit_px) if long else (hit_px - ext))
        if ext is not None and target is not None:
            profit_left = max(0.0, (ext - target) if long else (target - ext))

    return {
        "high_water": hw if hw not in ("", None) else "",
        "low_water": lw if lw not in ("", None) else "",
        "favorable_move": favorable if favorable != "" else "",
        "pullback_from_hwm_or_lwm": pullback if pullback != "" else "",
        "max_pullback_since_peak": st.get("max_pullback_from_peak") if st.get("max_pullback_from_peak") not in ("", None) else "",
        "max_pullback_lifetime": st.get("max_pullback_lifetime") if st.get("max_pullback_lifetime") not in ("", None) else "",
        "last_survived_pullback": st.get("last_survived_pullback") if st.get("last_survived_pullback") not in ("", None) else "",
        "incumbent_target_hit": "TRUE" if hit else "FALSE",
        "post_incumbent_target_mfe": post_mfe if post_mfe != "" else "",
        "profit_left_after_incumbent_target": profit_left if profit_left != "" else "",
        "max_pullback_after_target": (
            st.get("max_pullback_after_target") if hit else ""
        ),
        "first_target_hit_ts_ms": st.get("first_target_hit_ts_ms") or "",
        "first_target_hit_price": st.get("first_target_hit_price") if st.get("first_target_hit_price") not in ("", None) else "",
        "risk_distance": risk_d if risk_d != "" else "",
        "current_r": current_r if current_r != "" else "",
        "mfe_r": mfe_r if mfe_r != "" else "",
        "mfe_reached_2r": reached_2r,
        "mfe_reached_3r": reached_3r,
    }


def _coerce_float(raw: Any) -> Optional[float]:
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _structure_geometry_status(side: str, flip: Optional[float], price: Any, gex_valid: bool) -> str:
    if not gex_valid or flip is None or flip <= 0:
        return STRUCTURE_MISSING
    if not isinstance(price, float):
        return "STRUCTURE_ANCHOR_OBSERVED"
    if _is_long(side) and flip > price:
        return "FLIP_ABOVE_PRICE_DIAGNOSTIC"
    if _is_short(side) and flip < price:
        return "FLIP_BELOW_PRICE_DIAGNOSTIC"
    return "STRUCTURE_ANCHOR_OBSERVED"


def _empty_research_fields() -> Dict[str, Any]:
    return {
        "favorable_move": "",
        "pullback_from_hwm_or_lwm": "",
        "max_pullback_since_peak": "",
        "max_pullback_lifetime": "",
        "last_survived_pullback": "",
        "incumbent_target_hit": "",
        "post_incumbent_target_mfe": "",
        "profit_left_after_incumbent_target": "",
        "max_pullback_after_target": "",
        "first_target_hit_ts_ms": "",
        "first_target_hit_price": "",
        "raw_candidate_trail": "",
        "ratcheted_candidate_trail": "",
        "trail_distance": "",
        "trail_status": PROPOSED_TRAIL_STATUS,
        "structure_status": "",
        "structure_exit_status": STRUCTURE_EXIT_STATUS,
        "microstructure_status": MICROSTRUCTURE_STATUS,
        "runner_status": RUNNER_STATUS,
        "initial_stop_status": INITIAL_STOP_STATUS,
        "premature_exit_status": PREMATURE_EXIT_STATUS,
        "calibration_status": CALIBRATION_STATUS,
        "counterfactual_trail_status": COUNTERFACTUAL_TRAIL_STATUS,
        "continuation_status": "",
        "path_side": "",
        "risk_distance": "",
        "current_r": "",
        "mfe_r": "",
        "mfe_reached_2r": "",
        "mfe_reached_3r": "",
        "unrealised_pnl": "",
        "risk_usd": "",
        "state_version": STATE_VERSION,
        "pullback_sample_status": (
            PULLBACK_SAMPLE_STATUS if not _SURVIVED_PULLBACKS else "DESCRIPTIVE_ONLY_NO_OPTIMUM"
        ),
    }


def _observe_one(pos: Mapping[str, Any], ts_ms: float, live_keys: set) -> Dict[str, Any]:
    row = snapshot_base(ts_ms)
    symbol = str(pos.get("symbol") or "")
    side = str(pos.get("side") or "FLAT").upper()
    price_status = str(pos.get("price_status") or "MISSING")
    raw_px = pos.get("current_price")
    current_price: Any = ""
    if price_status == "REAL" and raw_px is not None:
        try:
            px = float(raw_px)
        except (TypeError, ValueError):
            px = 0.0
        if px > 0:
            current_price = px
        else:
            price_status = "MISSING"
    elif price_status != "STALE":
        price_status = price_status or "MISSING"

    opened_ms = float(pos.get("opened_ms") or 0.0)
    age_ms: Any = ""
    if opened_ms > 0 and side not in ("", "FLAT"):
        age_ms = round(ts_ms - opened_ms, 3)

    incumbent_stop = pos.get("stop_price") if pos.get("stop_price") else ""
    incumbent_tp = pos.get("target_price") if pos.get("target_price") else ""
    entry = pos.get("entry_price") if pos.get("entry_price") else ""
    inc_stop_f = _parse_pos_float(pos, "stop_price")
    size = pos.get("size") if pos.get("size") not in (None, "") else ""

    high_water: Any = ""
    low_water: Any = ""
    path_st: Optional[Dict[str, Any]] = None
    continuation_status = ""
    path_side = ""

    if side not in ("", "FLAT") and opened_ms > 0:
        continuation_status = "OPEN"
        path_side = side
        if price_status == "REAL" and isinstance(current_price, float):
            path_st = _update_open_path(
                symbol=symbol,
                opened_ms=opened_ms,
                price=current_price,
                side=side,
                ts_ms=ts_ms,
                entry=entry,
                stop=incumbent_stop,
                target=incumbent_tp,
                size=size,
            )
        else:
            path_st = _PATH.get(_water_key(symbol, opened_ms))
        if path_st:
            high_water, low_water = path_st["high_water"], path_st["low_water"]
    elif side in ("", "FLAT"):
        cont = _CONTINUATION.get(symbol)
        if cont is not None:
            continuation_status = "POST_EXIT_OBSERVING"
            path_side = str(cont.get("side") or "")
            if price_status == "REAL" and isinstance(current_price, float) and path_side:
                cont = _advance_path(dict(cont), price=current_price, ts_ms=ts_ms, side=path_side)
                _CONTINUATION[symbol] = cont
            path_st = _CONTINUATION.get(symbol)
            if path_st:
                high_water, low_water = path_st["high_water"], path_st["low_water"]
        else:
            continuation_status = "FLAT"

    gex_valid = bool(pos.get("gex_valid"))
    flip = _parse_pos_float(pos, "gamma_flip")
    structure_anchor: Any = ""
    if gex_valid and flip is not None and flip > 0:
        structure_anchor = flip

    raw_candidate: Any = ""
    ratcheted: Any = ""
    proposed_stop: Any = ""
    stop_status = PROPOSED_STOP_STATUS
    vol_metric: Any = ""
    vol_status = VOLATILITY_STATUS
    inputs_used = ""
    inputs_missing = ""
    structure_status = ""

    if side in ("", "FLAT"):
        if path_st is not None:
            structure_status = _structure_geometry_status(
                str(path_st.get("side") or ""), flip, current_price, gex_valid
            )
        else:
            structure_status = ""
    elif price_status == "MISSING":
        stop_status = "MISSING_INPUT"
        inputs_missing = "current_price"
        structure_status = "MISSING_INPUT"
    elif price_status == "STALE":
        stop_status = "STALE_INPUT"
        inputs_missing = "current_price"
        structure_status = "STALE_INPUT"
    elif isinstance(current_price, float):
        structure_status = _structure_geometry_status(side, flip, current_price, gex_valid)
        if not gex_valid or flip is None or flip <= 0:
            stop_status = STRUCTURE_MISSING
            inputs_missing = "gamma_flip"
        else:
            cand, st = live_structure_candidate_stop(side, current_price, flip)
            vol_metric = current_price * LIVE_ATR_PROXY_FRACTION
            vol_status = "ATR_PROXY_NOT_TRUE_ATR"
            if cand is None:
                stop_status = st
                inputs_used = "gamma_flip,atr_proxy_buffer"
                inputs_missing = "valid_structure_stop"
            else:
                raw_candidate = cand
                key = _water_key(symbol, opened_ms)
                ratcheted = _ratchet_stop(
                    side=side,
                    key=key,
                    raw=cand,
                    incumbent_stop=inc_stop_f,
                    live_keys=live_keys,
                )
                proposed_stop = ratcheted
                stop_status = CANDIDATE_STOP_OK
                inputs_used = "gamma_flip,atr_proxy_buffer,incumbent_stop_floor,side,current_price"

    exit_candidate = ""
    exit_reason = ""
    which_stop = ""
    research_side = side if side not in ("", "FLAT") else path_side
    if side in ("", "FLAT") and continuation_status != "POST_EXIT_OBSERVING":
        pass
    elif price_status == "MISSING":
        exit_reason = "MISSING_INPUT"
    elif price_status == "STALE":
        exit_reason = "STALE_INPUT"
    elif isinstance(current_price, float) and research_side:
        stop = float(incumbent_stop) if incumbent_stop not in ("", None) else 0.0
        target = float(incumbent_tp) if incumbent_tp not in ("", None) else 0.0
        if path_st is not None:
            if stop <= 0:
                stop = float(_coerce_float(path_st.get("stop")) or 0.0)
            if target <= 0:
                target = float(_coerce_float(path_st.get("target")) or 0.0)
        inc_fire = incumbent_stop_would_fire(research_side, stop, current_price)
        cand_fire = False
        if isinstance(ratcheted, float):
            cand_fire = incumbent_stop_would_fire(research_side, ratcheted, current_price)
        if inc_fire and cand_fire:
            which_stop = "BOTH"
        elif inc_fire:
            which_stop = "INCUMBENT"
        elif cand_fire:
            which_stop = "CANDIDATE"
        if side not in ("", "FLAT") and inc_fire:
            exit_candidate = "STOP_LOSS"
            exit_reason = "INCUMBENT_STOP_OBSERVED"
        elif side not in ("", "FLAT") and incumbent_target_would_fire(research_side, target, current_price):
            exit_candidate = "TAKE_PROFIT"
            exit_reason = "INCUMBENT_TARGET_OBSERVED"
        elif continuation_status == "POST_EXIT_OBSERVING":
            exit_reason = "POST_EXIT_COUNTERFACTUAL"
        if path_st is not None and exit_reason:
            path_st["last_exit_reason"] = exit_reason

    mae = pos.get("mae_usd") if pos.get("mae_usd") not in (None, "") else ""
    mfe = pos.get("mfe_usd") if pos.get("mfe_usd") not in (None, "") else ""
    liq = pos.get("liquidity_score") if pos.get("liquidity_score") not in (None, "") else ""
    liq_status = str(pos.get("liquidity_status") or "")
    mae_status = ""
    if side not in ("", "FLAT") or continuation_status == "POST_EXIT_OBSERVING":
        mae_status = MAE_MFE_SAMPLE_STATUS

    research = _empty_research_fields()
    research["continuation_status"] = continuation_status
    research["path_side"] = path_side
    research["structure_status"] = structure_status
    if path_st is not None and research_side:
        research.update(_path_metrics(path_st, side=research_side, current_price=current_price))
        research["continuation_status"] = continuation_status
        research["path_side"] = path_side
        research["structure_status"] = structure_status
    research["unrealised_pnl"] = pos.get("unrealised_pnl") if pos.get("unrealised_pnl") not in (None, "") else ""
    research["risk_usd"] = pos.get("risk_usd") if pos.get("risk_usd") not in (None, "") else ""

    row.update({
        "module": "shadow_exit",
        "symbol": symbol,
        "side": side or "FLAT",
        "entry_price": entry,
        "current_price": current_price if current_price != "" else "",
        "position_age_ms": age_ms,
        "incumbent_stop": incumbent_stop if incumbent_stop != "" else "",
        "proposed_stop": proposed_stop if proposed_stop != "" else "",
        "proposed_stop_status": stop_status,
        "raw_candidate_stop": raw_candidate if raw_candidate != "" else "",
        "ratcheted_candidate_stop": ratcheted if ratcheted != "" else "",
        "incumbent_tp": incumbent_tp if incumbent_tp != "" else "",
        "proposed_tp": "",
        "proposed_tp_status": PROPOSED_TP_STATUS,
        "high_water": high_water if high_water != "" else "",
        "low_water": low_water if low_water != "" else "",
        "proposed_trail": "",
        "proposed_trail_status": PROPOSED_TRAIL_STATUS,
        "exit_candidate": exit_candidate,
        "exit_reason": exit_reason,
        "which_stop_would_fire": which_stop,
        "price_status": price_status,
        "data_quality_status": str(pos.get("data_quality_status") or ""),
        "stale_status": "STALE" if price_status == "STALE" else ("MISSING" if price_status == "MISSING" else "FRESH"),
        "regime_status": REGIME_EXIT_STATUS,
        "confidence_status": CONFIDENCE_EXIT_STATUS,
        "time_exit_status": TIME_EXIT_STATUS,
        "persistence_status": PERSISTENCE_STATUS,
        "volatility_metric": vol_metric if vol_metric != "" else "",
        "volatility_status": vol_status,
        "structure_anchor": structure_anchor if structure_anchor != "" else "",
        "liquidity_metric": liq,
        "liquidity_status": liq_status or ("OBSERVED_NOT_IN_FORMULA" if liq != "" else ""),
        "mae_usd": mae,
        "mfe_usd": mfe,
        "mae_mfe_status": mae_status,
        "inputs_used": inputs_used,
        "inputs_missing": inputs_missing,
        "decision_influence": "NONE",
        "places_orders": False,
        "diagnostic_only": True,
        "fail_closed": True,
    })
    row.update(research)
    if continuation_status == "FLAT" and not entry:
        row["entry_price"] = ""
    elif continuation_status == "POST_EXIT_OBSERVING" and path_st is not None:
        if not row["entry_price"]:
            row["entry_price"] = path_st.get("entry") or ""
        if not row["incumbent_stop"]:
            row["incumbent_stop"] = path_st.get("stop") or ""
        if not row["incumbent_tp"]:
            row["incumbent_tp"] = path_st.get("target") or ""
    return row
