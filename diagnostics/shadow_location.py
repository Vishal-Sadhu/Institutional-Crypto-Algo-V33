"""SHADOW location / structure observability.

Zero decision influence. Does not import scorer, risk, execution, or kill switch.
Does not invent session calendars, pivot windows, BOS rules, or reclaim rules.

Official daily OHLC, FX-style sessions, HH/HL/LH/LL, BOS, failed BOS, and
reclaim are UNRESOLVED. Persist only:

- UTC-day running extrema of REAL Delta mids (PARTIAL; not official bars)
- live DealerGEX distance / Spec §20 context (authoritative; store GEX is not)
- Wave1B sweep evidence PROXY (not sweep/cancel/spoof truth)
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

from diagnostics.types import now_ms, snapshot_base

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
DAY_CALENDAR = "UTC"
DAY_SOURCE = "OBSERVED_DELTA_MID_EXTREMA"
OFFICIAL_DAY_OHLC_STATUS = "OFFICIAL_DAILY_BAR_UNRESOLVED"
SESSION_STATUS = "SESSION_BOUNDARY_UNRESOLVED"
STRUCTURE_STATUS = "STRUCTURE_PIVOT_UNRESOLVED"
BOS_STATUS = "BOS_SEMANTIC_UNRESOLVED"
RECLAIM_STATUS = "RECLAIM_SEMANTIC_UNRESOLVED"
STORE_GEX_SCORE_READY = "NO"
SWEEP_FEATURE_KEY = "delta_sweep_evidence_proxy_1s"
SWEEP_PROVENANCE = "PROXY"
RANGE_BASIS = "UTC_DAY_OBSERVED_MID"
STATE_VERSION = "shadow_location.v1"
PERSIST_NAME = "V33_SHADOW_LOCATION_STATE.json"
PERSIST_EVERY_MS = 60_000.0

_UNDERLYING_SYMBOL = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}


@dataclass
class _DayState:
    utc_date: str = ""
    high: Optional[float] = None
    low: Optional[float] = None
    n_obs: int = 0
    first_obs_ms: float = 0.0
    prev_date: str = ""
    prev_high: Optional[float] = None
    prev_low: Optional[float] = None
    prev_n_obs: int = 0


def utc_date_from_ms(ts_ms: float) -> str:
    """UTC calendar date. Same metadata convention as ml.pattern / daily reset."""
    import datetime
    dt = datetime.datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=datetime.timezone.utc)
    return dt.date().isoformat()


def _status_of(snap: Optional[Mapping[str, Any]]) -> str:
    if snap is None:
        return "MISSING"
    return str(snap.get("status") or "MISSING")


def _value_if_real(snap: Optional[Mapping[str, Any]]) -> Any:
    if snap is None or _status_of(snap) != "REAL":
        return ""
    val = snap.get("value")
    return "" if val is None else val


def _f(mapping: Optional[Mapping[str, Any]], key: str) -> Optional[float]:
    if not mapping:
        return None
    raw = mapping.get(key)
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _gex_context(gex: Optional[Mapping[str, Any]]) -> str:
    """Reuse Spec §20 labels. No new distance band."""
    if not gex:
        return "GEX_MISSING"
    if not bool(gex.get("gex_valid")):
        return "GEX_INVALID"
    flip = _f(gex, "gamma_flip") or 0.0
    if flip <= 0:
        return "FLIP_UNAVAILABLE"
    spot = _f(gex, "spot_price") or 0.0
    net = _f(gex, "net_gex_usd") or 0.0
    above = spot > 0.0 and spot >= flip
    positive = net > 0.0
    if above and positive:
        return "SUPPORTIVE"
    if (not above) and (not positive):
        return "RESISTANCE_HEAVY"
    return "ABOVE_FLIP" if above else "BELOW_FLIP"


def _range_position(mid: Optional[float], high: Optional[float], low: Optional[float]) -> Any:
    if mid is None or high is None or low is None:
        return ""
    span = high - low
    if span <= 0:
        return ""
    return (mid - low) / span


class ShadowLocation:
    """Per-underlying UTC-day mid extrema + GEX/sweep journal. Fail-closed."""

    def __init__(
        self,
        datasets_dir: Optional[Path] = None,
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock
        self._states: Dict[str, _DayState] = {}
        self._persist_path: Optional[Path] = None
        self._last_persist_ms = 0.0
        if datasets_dir is not None:
            self._persist_path = Path(datasets_dir) / PERSIST_NAME
            self._load()

    def observe(
        self,
        *,
        underlying: str,
        symbol: str = "",
        mid: Optional[float] = None,
        mid_status: str = "MISSING",
        ts_ms: Optional[float] = None,
        gex: Optional[Mapping[str, Any]] = None,
        feature_snaps: Optional[Mapping[str, Mapping[str, Any]]] = None,
    ) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        und = str(underlying or "").upper()
        sym = symbol or _UNDERLYING_SYMBOL.get(und, und)
        row = snapshot_base(ts)
        snaps = feature_snaps or {}
        sweep_snap = snaps.get(SWEEP_FEATURE_KEY)
        sweep_status = _status_of(sweep_snap)
        sweep_value = _value_if_real(sweep_snap)

        try:
            state = self._roll(und, ts)
            if mid_status == "REAL" and mid is not None and mid > 0:
                if state.high is None or mid > state.high:
                    state.high = float(mid)
                if state.low is None or mid < state.low:
                    state.low = float(mid)
                state.n_obs += 1
                if state.first_obs_ms <= 0:
                    state.first_obs_ms = ts
            self._maybe_persist(ts)
        except Exception as exc:
            logger.warning("V3.3 shadow_location state failed und=%s: %s", und, exc)

        state = self._states.get(und) or _DayState()
        day_status = "PARTIAL" if state.high is not None and state.low is not None else "MISSING"
        prev_status = (
            "PARTIAL" if state.prev_high is not None and state.prev_low is not None else "MISSING"
        )
        mid_for_range = (
            float(mid) if mid_status == "REAL" and mid is not None and mid > 0 else None
        )
        range_pos = _range_position(mid_for_range, state.high, state.low)
        range_status = day_status if range_pos != "" else "MISSING"

        gex_map = dict(gex) if gex else {}
        gex_valid = bool(gex_map.get("gex_valid"))
        flip = _f(gex_map, "gamma_flip")
        dist = _f(gex_map, "distance_to_flip")
        dist_pct = _f(gex_map, "distance_to_flip_pct")
        if gex_valid and flip is not None and flip > 0 and dist is not None:
            dist_status = "REAL"
        elif not gex_map:
            dist_status = "MISSING"
        else:
            dist_status = "MISSING"

        above = ""
        if gex_valid and flip is not None and flip > 0:
            spot = _f(gex_map, "spot_price")
            if spot is not None and spot > 0:
                above = "TRUE" if spot >= flip else "FALSE"

        row.update({
            "module": "shadow_location",
            "underlying": und,
            "symbol": sym,
            "mid": mid if mid_status == "REAL" and mid is not None else "",
            "mid_status": mid_status,
            "utc_date": utc_date_from_ms(ts),
            "day_calendar": DAY_CALENDAR,
            "current_day_high": state.high if state.high is not None else "",
            "current_day_low": state.low if state.low is not None else "",
            "current_day_status": day_status,
            "current_day_source": DAY_SOURCE,
            "current_day_n_obs": state.n_obs,
            "official_day_ohlc_status": OFFICIAL_DAY_OHLC_STATUS,
            "previous_day_high": state.prev_high if state.prev_high is not None else "",
            "previous_day_low": state.prev_low if state.prev_low is not None else "",
            "previous_day_status": prev_status,
            "previous_day_date": state.prev_date,
            "session_high": "",
            "session_low": "",
            "session_status": SESSION_STATUS,
            "range_position": range_pos,
            "range_position_status": range_status,
            "range_basis": RANGE_BASIS,
            "structure_state": "",
            "structure_state_status": STRUCTURE_STATUS,
            "bos": "",
            "bos_status": BOS_STATUS,
            "failed_bos": "",
            "failed_bos_status": BOS_STATUS,
            "sweep_evidence_proxy": sweep_value,
            "sweep_evidence_status": sweep_status,
            "sweep_provenance": SWEEP_PROVENANCE,
            "reclaim": "",
            "reclaim_status": RECLAIM_STATUS,
            "gamma_flip": flip if flip is not None and flip > 0 else "",
            "distance_to_flip": dist if dist_status == "REAL" else "",
            "distance_to_flip_pct": dist_pct if dist_status == "REAL" else "",
            "distance_to_flip_status": dist_status,
            "distance_to_flip_source": "LIVE_DEALER_GEX",
            "gex_valid": "TRUE" if gex_valid else "FALSE",
            "flip_valid": "TRUE" if bool(gex_map.get("flip_valid")) else "FALSE",
            "flip_method": gex_map.get("flip_method") or "",
            "gex_regime": gex_map.get("regime_hint") or "",
            "net_gex_usd": _f(gex_map, "net_gex_usd") if gex_valid else "",
            "above_flip": above,
            "gex_context": _gex_context(gex_map),
            "store_gex_score_ready": STORE_GEX_SCORE_READY,
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row

    def _roll(self, und: str, ts_ms: float) -> _DayState:
        today = utc_date_from_ms(ts_ms)
        state = self._states.get(und)
        if state is None:
            state = _DayState(utc_date=today)
            self._states[und] = state
            return state
        if state.utc_date and state.utc_date != today:
            if state.high is not None and state.low is not None:
                state.prev_date = state.utc_date
                state.prev_high = state.high
                state.prev_low = state.low
                state.prev_n_obs = state.n_obs
            state.utc_date = today
            state.high = None
            state.low = None
            state.n_obs = 0
            state.first_obs_ms = 0.0
        elif not state.utc_date:
            state.utc_date = today
        return state

    def _load(self) -> None:
        path = self._persist_path
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("V3.3 shadow_location state load failed: %s", exc)
            return
        if not isinstance(raw, dict):
            return
        for und, payload in raw.items():
            if und == "state_version" or not isinstance(payload, dict):
                continue
            try:
                self._states[str(und).upper()] = _DayState(
                    utc_date=str(payload.get("utc_date") or ""),
                    high=_f(payload, "high"),
                    low=_f(payload, "low"),
                    n_obs=int(payload.get("n_obs") or 0),
                    first_obs_ms=float(payload.get("first_obs_ms") or 0.0),
                    prev_date=str(payload.get("prev_date") or ""),
                    prev_high=_f(payload, "prev_high"),
                    prev_low=_f(payload, "prev_low"),
                    prev_n_obs=int(payload.get("prev_n_obs") or 0),
                )
            except Exception as exc:
                logger.warning("V3.3 shadow_location state row skip und=%s: %s", und, exc)

    def _maybe_persist(self, ts_ms: float) -> None:
        path = self._persist_path
        if path is None:
            return
        if self._last_persist_ms and (ts_ms - self._last_persist_ms) < PERSIST_EVERY_MS:
            return
        self.persist()
        self._last_persist_ms = ts_ms

    def persist(self) -> None:
        path = self._persist_path
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload: Dict[str, Any] = {"state_version": STATE_VERSION}
            for und, state in self._states.items():
                payload[und] = asdict(state)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            os.replace(str(tmp), str(path))
        except Exception as exc:
            logger.warning("V3.3 shadow_location state persist failed: %s", exc)


def observe_location(
    engine: ShadowLocation,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Wrapper so a caller exception cannot escape if engine.observe is patched."""
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_location observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        row.update({
            "module": "shadow_location",
            "underlying": str(kwargs.get("underlying") or ""),
            "symbol": str(kwargs.get("symbol") or ""),
            "structure_state_status": STRUCTURE_STATUS,
            "bos_status": BOS_STATUS,
            "session_status": SESSION_STATUS,
            "reclaim_status": RECLAIM_STATUS,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "observe_error": type(exc).__name__,
        })
        return row
