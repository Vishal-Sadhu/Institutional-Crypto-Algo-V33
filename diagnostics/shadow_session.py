"""SHADOW session intelligence — clock is CONTEXT, never a trade signal.

Zero decision influence. Does not import scorer, risk, execution, or kill switch.
Does not infer bullish/bearish from time-of-day. Does not invent session patterns.

V3.3 has no production crypto-session calendar. This module declares reviewable
cash-equity CONTEXT windows using IANA zoneinfo (DST from the tz database).

Declared windows are REFERENCE_CONTEXT_ONLY / SHADOW_ONLY cash-equity metadata.
They are NOT crypto-session truth, NOT liquidity partitions, and NOT a signal.
India is INDIA_CONTEXT_ONLY.

Unresolved (not guessed):
- first impulse, reclaim, session pattern labels, vol response, holiday/halt calendars
- official session high/low
Sweep: reuse Wave1B PROXY only. CVD/OI: observed feature-store deltas only.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from diagnostics.types import now_ms, snapshot_base

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
STATE_VERSION = "shadow_session.v1"
PERSIST_NAME = "V33_SHADOW_SESSION_STATE.json"
PERSIST_EVERY_MS = 60_000.0

CALENDAR_STATUS = "SESSION_CALENDAR_DECLARED_SHADOW_REFERENCE_CONTEXT_ONLY"
REFERENCE_CONTEXT_ONLY = "REFERENCE_CONTEXT_ONLY"
BOUNDARY_OK = "DECLARED_TZ_AWARE"
DST_UNRESOLVED = "SESSION_DST_UNRESOLVED"
BOUNDARY_UNRESOLVED = "SESSION_BOUNDARY_UNRESOLVED"
HOLIDAY_UNRESOLVED = "CASH_HOLIDAY_AND_HALT_CALENDAR_UNRESOLVED"
PATTERN_UNRESOLVED = "SESSION_PATTERN_SEMANTIC_UNRESOLVED"
TIME_SIGNAL_UNRESOLVED = "TIME_AS_SIGNAL_UNRESOLVED"
SWEEP_SEMANTIC_UNRESOLVED = "SWEEP_SEMANTIC_UNRESOLVED"
IMPULSE_UNRESOLVED = "IMPULSE_SEMANTIC_UNRESOLVED"
RECLAIM_UNRESOLVED = "RECLAIM_SEMANTIC_UNRESOLVED"
VOL_RESPONSE_UNRESOLVED = "VOLATILITY_RESPONSE_UNRESOLVED"
INDIA_ROLE = "INDIA_CONTEXT_ONLY"
EXTREMA_PROVENANCE = "SESSION_HIGH_LOW_PROXY_ONLY"
OPENING_SOURCE = "FIRST_OBSERVED_REAL_MID"
CVD_KEY = "composite_cvd_1s"
OI_KEY = "delta_oi_usd"
SWEEP_KEY = "delta_sweep_evidence_proxy_1s"
SWEEP_PROVENANCE = "PROXY"

_UNDERLYING_SYMBOL = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}


@dataclass(frozen=True)
class SessionWindowSpec:
    """Reviewable SHADOW context window. Hours are local to tz_name."""

    name: str
    tz_name: str
    start_local: time
    end_local: time
    role: str
    cash_calendar: str
    note: str


# Conventional cash-equity hours. REFERENCE_CONTEXT_ONLY. Not crypto-session truth.
# DST: Europe/London and America/New_York via zoneinfo — never fixed IST.
SESSION_WINDOW_SPECS: Tuple[SessionWindowSpec, ...] = (
    SessionWindowSpec(
        name="ASIA",
        tz_name="Asia/Tokyo",
        start_local=time(9, 0),
        end_local=time(15, 0),
        role=REFERENCE_CONTEXT_ONLY,
        cash_calendar="TSE_CASH",
        note="TSE cash 09:00-15:00 JST. Lunch/halt calendar unresolved. Not FX-Asia.",
    ),
    SessionWindowSpec(
        name="INDIA_CONTEXT",
        tz_name="Asia/Kolkata",
        start_local=time(9, 15),
        end_local=time(15, 30),
        role=INDIA_ROLE,
        cash_calendar="NSE_CASH",
        note="NSE cash 09:15-15:30 IST. Contextual regional window only. Not a crypto signal.",
    ),
    SessionWindowSpec(
        name="LONDON",
        tz_name="Europe/London",
        start_local=time(8, 0),
        end_local=time(16, 30),
        role=REFERENCE_CONTEXT_ONLY,
        cash_calendar="LSE_CASH",
        note="LSE cash 08:00-16:30 Europe/London. DST from tz database. Not FX 08:00-17:00.",
    ),
    SessionWindowSpec(
        name="US",
        tz_name="America/New_York",
        start_local=time(9, 30),
        end_local=time(16, 0),
        role=REFERENCE_CONTEXT_ONLY,
        cash_calendar="NYSE_CASH",
        note="NYSE cash 09:30-16:00 America/New_York. DST from tz database. Not CME crypto hours.",
    ),
)


@dataclass
class ResolvedWindow:
    spec: SessionWindowSpec
    start_ms: float
    end_ms: float
    tz_ok: bool
    reason: str = ""


@dataclass
class _WinState:
    name: str = ""
    start_ms: float = 0.0
    end_ms: float = 0.0
    opening_mid: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    n_obs: int = 0
    first_obs_ms: float = 0.0
    first_sweep_proxy: Any = ""
    first_sweep_ts_ms: float = 0.0
    last_cvd_bucket_ts: Any = ""
    cvd_sum: float = 0.0
    cvd_n: int = 0
    oi_open: Optional[float] = None
    oi_last: Optional[float] = None
    location_open_json: str = ""
    gex_open_context: str = ""
    prior_start_ms: float = 0.0
    prior_high: Optional[float] = None
    prior_low: Optional[float] = None
    prior_opening_mid: Optional[float] = None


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


def _range_position(mid: Optional[float], high: Optional[float], low: Optional[float]) -> Any:
    if mid is None or high is None or low is None:
        return ""
    span = high - low
    if span <= 0:
        return ""
    return (mid - low) / span


def _zone(tz_name: str) -> Tuple[Any, str]:
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(tz_name), BOUNDARY_OK
    except Exception:
        return None, DST_UNRESOLVED


def window_bounds_ms(spec: SessionWindowSpec, ts_ms: float) -> ResolvedWindow:
    """Local date of ts in spec.tz; start/end converted to UTC epoch ms."""
    zone, reason = _zone(spec.tz_name)
    if zone is None:
        return ResolvedWindow(spec, 0.0, 0.0, False, reason)
    dt_utc = datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc)
    local = dt_utc.astimezone(zone)
    start = datetime.combine(local.date(), spec.start_local, tzinfo=zone)
    end = datetime.combine(local.date(), spec.end_local, tzinfo=zone)
    return ResolvedWindow(
        spec=spec,
        start_ms=start.timestamp() * 1000.0,
        end_ms=end.timestamp() * 1000.0,
        tz_ok=True,
        reason=BOUNDARY_OK,
    )


def is_cash_weekday_open(spec: SessionWindowSpec, ts_ms: float) -> Tuple[bool, ResolvedWindow]:
    """Mon–Fri local, [start, end). Weekend is closed. Holidays unresolved."""
    resolved = window_bounds_ms(spec, ts_ms)
    if not resolved.tz_ok:
        return False, resolved
    zone, _reason = _zone(spec.tz_name)
    dt_utc = datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc)
    local = dt_utc.astimezone(zone)
    if local.weekday() >= 5:
        return False, resolved
    return resolved.start_ms <= float(ts_ms) < resolved.end_ms, resolved


def resolve_open_windows(ts_ms: float) -> Tuple[List[ResolvedWindow], Dict[str, str]]:
    """Return currently open declared windows. Failures stay per-window."""
    open_w: List[ResolvedWindow] = []
    tz_status: Dict[str, str] = {}
    for spec in SESSION_WINDOW_SPECS:
        opened, resolved = is_cash_weekday_open(spec, ts_ms)
        tz_status[spec.name] = resolved.reason
        if opened:
            open_w.append(resolved)
    return open_w, tz_status


def _location_open_payload(location_row: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if not location_row:
        return {}
    keys = (
        "current_day_high", "current_day_low", "current_day_status",
        "range_position", "gex_context", "gex_regime", "gamma_flip",
        "distance_to_flip", "structure_state_status",
    )
    return {k: location_row.get(k, "") for k in keys}


class ShadowSession:
    """Per-underlying declared-window extrema. Fail-closed. No directional clock."""

    def __init__(
        self,
        datasets_dir: Optional[Path] = None,
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock
        self._states: Dict[Tuple[str, str], _WinState] = {}
        self._was_open: Dict[str, set] = {}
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
        location_row: Optional[Mapping[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        und = str(underlying or "").upper()
        sym = symbol or _UNDERLYING_SYMBOL.get(und, und)
        snaps = feature_snaps or {}
        try:
            open_w, tz_status = resolve_open_windows(ts)
            self._close_and_roll(und, {w.spec.name for w in open_w})
            rows: List[Dict[str, Any]] = []
            if not open_w:
                rows.append(self._row_other(
                    und, sym, ts, mid, mid_status, gex, snaps, location_row, tz_status,
                ))
            else:
                overlap = "TRANSITION" if len(open_w) > 1 else "SINGLE"
                active = ",".join(w.spec.name for w in open_w)
                for resolved in open_w:
                    state = self._touch_window(
                        und, resolved, ts, mid, mid_status, snaps, location_row, gex,
                    )
                    rows.append(self._row_window(
                        und, sym, ts, mid, mid_status, gex, snaps, location_row,
                        resolved, state, overlap, active, tz_status,
                    ))
            self._maybe_persist(ts)
            return rows
        except Exception as exc:
            logger.warning("V3.3 shadow_session state failed und=%s: %s", und, exc)
            row = snapshot_base(ts)
            row.update({
                "module": "shadow_session",
                "underlying": und,
                "symbol": sym,
                "session_name": "OTHER",
                "session_status": BOUNDARY_UNRESOLVED,
                "decision_influence": DECISION_INFLUENCE,
                "fail_closed": True,
                "observe_error": type(exc).__name__,
            })
            return [row]

    def _close_and_roll(self, und: str, open_names: set) -> None:
        prev = self._was_open.get(und, set())
        for name in prev - open_names:
            key = (und, name)
            st = self._states.get(key)
            if st is not None and st.high is not None and st.low is not None:
                st.prior_start_ms = st.start_ms
                st.prior_high = st.high
                st.prior_low = st.low
                st.prior_opening_mid = st.opening_mid
        self._was_open[und] = set(open_names)

    def _touch_window(
        self,
        und: str,
        resolved: ResolvedWindow,
        ts: float,
        mid: Optional[float],
        mid_status: str,
        snaps: Mapping[str, Mapping[str, Any]],
        location_row: Optional[Mapping[str, Any]],
        gex: Optional[Mapping[str, Any]],
    ) -> _WinState:
        key = (und, resolved.spec.name)
        st = self._states.get(key)
        if st is None or (st.start_ms and st.start_ms != resolved.start_ms):
            prior_high = st.prior_high if st is not None else None
            prior_low = st.prior_low if st is not None else None
            prior_open = st.prior_opening_mid if st is not None else None
            prior_start = st.prior_start_ms if st is not None else 0.0
            if st is not None and st.high is not None and st.start_ms != resolved.start_ms:
                prior_high, prior_low = st.high, st.low
                prior_open = st.opening_mid
                prior_start = st.start_ms
            st = _WinState(
                name=resolved.spec.name,
                start_ms=resolved.start_ms,
                end_ms=resolved.end_ms,
                prior_high=prior_high,
                prior_low=prior_low,
                prior_opening_mid=prior_open,
                prior_start_ms=prior_start,
            )
            self._states[key] = st
        else:
            st.end_ms = resolved.end_ms

        if mid_status == "REAL" and mid is not None and mid > 0:
            if st.opening_mid is None:
                st.opening_mid = float(mid)
            if st.high is None or mid > st.high:
                st.high = float(mid)
            if st.low is None or mid < st.low:
                st.low = float(mid)
            st.n_obs += 1
            if st.first_obs_ms <= 0:
                st.first_obs_ms = ts
            if not st.location_open_json:
                st.location_open_json = json.dumps(
                    _location_open_payload(location_row), sort_keys=True,
                )
            if not st.gex_open_context and location_row:
                st.gex_open_context = str(location_row.get("gex_context") or "")
            elif not st.gex_open_context and gex:
                st.gex_open_context = str(gex.get("regime_hint") or "")

        sweep = snaps.get(SWEEP_KEY)
        sweep_val = _value_if_real(sweep)
        if st.first_sweep_proxy == "" and sweep_val != "" and sweep_val != 0:
            try:
                if float(sweep_val) != 0.0:
                    st.first_sweep_proxy = sweep_val
                    st.first_sweep_ts_ms = ts
            except (TypeError, ValueError):
                pass

        cvd = snaps.get(CVD_KEY)
        if _status_of(cvd) == "REAL":
            bucket = cvd.get("bucket_ts_ms", "")
            val = _f(cvd, "value")
            if val is not None and bucket != "" and bucket != st.last_cvd_bucket_ts:
                st.cvd_sum += val
                st.cvd_n += 1
                st.last_cvd_bucket_ts = bucket

        oi = snaps.get(OI_KEY)
        oi_val = _f(oi, "value") if _status_of(oi) == "REAL" else None
        if oi_val is not None:
            if st.oi_open is None:
                st.oi_open = oi_val
            st.oi_last = oi_val
        return st

    def _base(
        self,
        und: str,
        sym: str,
        ts: float,
        mid: Optional[float],
        mid_status: str,
        gex: Optional[Mapping[str, Any]],
        snaps: Mapping[str, Mapping[str, Any]],
        location_row: Optional[Mapping[str, Any]],
        tz_status: Mapping[str, str],
    ) -> Dict[str, Any]:
        row = snapshot_base(ts)
        gex_map = dict(gex) if gex else {}
        loc = location_row or {}
        sweep = snaps.get(SWEEP_KEY)
        row.update({
            "module": "shadow_session",
            "underlying": und,
            "symbol": sym,
            "mid": mid if mid_status == "REAL" and mid is not None else "",
            "mid_status": mid_status,
            "calendar_status": CALENDAR_STATUS,
            "holiday_calendar_status": HOLIDAY_UNRESOLVED,
            "tz_status_json": json.dumps(dict(tz_status), sort_keys=True),
            "clock_bias": "",
            "clock_bias_status": TIME_SIGNAL_UNRESOLVED,
            "session_pattern": "",
            "session_pattern_status": PATTERN_UNRESOLVED,
            "impulse": "",
            "impulse_status": IMPULSE_UNRESOLVED,
            "reclaim": "",
            "reclaim_status": RECLAIM_UNRESOLVED,
            "volatility_response": "",
            "volatility_response_status": VOL_RESPONSE_UNRESOLVED,
            "sweep_evidence_proxy": _value_if_real(sweep),
            "sweep_evidence_status": _status_of(sweep),
            "sweep_provenance": SWEEP_PROVENANCE,
            "first_sweep_semantic": SWEEP_SEMANTIC_UNRESOLVED,
            "gex_context": loc.get("gex_context") or "",
            "gex_regime": loc.get("gex_regime") or gex_map.get("regime_hint") or "",
            "gex_valid": loc.get("gex_valid") or ("TRUE" if gex_map.get("gex_valid") else "FALSE"),
            "location_range_position": loc.get("range_position", ""),
            "location_day_high": loc.get("current_day_high", ""),
            "location_day_low": loc.get("current_day_low", ""),
            "location_structure_status": loc.get("structure_state_status", ""),
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row

    def _row_other(
        self,
        und: str,
        sym: str,
        ts: float,
        mid: Optional[float],
        mid_status: str,
        gex: Optional[Mapping[str, Any]],
        snaps: Mapping[str, Mapping[str, Any]],
        location_row: Optional[Mapping[str, Any]],
        tz_status: Mapping[str, str],
    ) -> Dict[str, Any]:
        row = self._base(und, sym, ts, mid, mid_status, gex, snaps, location_row, tz_status)
        dst_fail = any(v == DST_UNRESOLVED for v in tz_status.values())
        row.update({
            "session_name": "OTHER",
            "session_role": "CONTEXT_ONLY",
            "overlap_status": "NONE",
            "active_windows": "",
            "session_start_ts": "",
            "session_end_ts": "",
            "session_state": "OTHER",
            "session_status": DST_UNRESOLVED if dst_fail else "OTHER_NO_DECLARED_CASH_WINDOW",
            "boundary_status": DST_UNRESOLVED if dst_fail else BOUNDARY_OK,
            "india_role": "",
            "opening_mid": "",
            "opening_mid_status": "MISSING",
            "opening_mid_source": OPENING_SOURCE,
            "session_high": "",
            "session_low": "",
            "session_high_status": "MISSING",
            "session_low_status": "MISSING",
            "extrema_source_high": "",
            "extrema_source_low": "",
            "extrema_provenance": EXTREMA_PROVENANCE,
            "session_n_obs": 0,
            "coverage_status": "MISSING",
            "current_range_position": "",
            "range_position_status": "MISSING",
            "prior_session_high": "",
            "prior_session_low": "",
            "prior_high_diff": "",
            "prior_low_diff": "",
            "prior_interaction_label": "",
            "prior_interaction_status": "MISSING",
            "prior_interaction_semantic": PATTERN_UNRESOLVED,
            "first_sweep_proxy": "",
            "first_sweep_status": "MISSING",
            "cvd_session_sum": "",
            "cvd_status": "MISSING",
            "cvd_key": CVD_KEY,
            "oi_change": "",
            "oi_status": "MISSING",
            "oi_key": OI_KEY,
            "location_state_at_open_json": "",
            "gex_context_at_open": "",
        })
        return row

    def _row_window(
        self,
        und: str,
        sym: str,
        ts: float,
        mid: Optional[float],
        mid_status: str,
        gex: Optional[Mapping[str, Any]],
        snaps: Mapping[str, Mapping[str, Any]],
        location_row: Optional[Mapping[str, Any]],
        resolved: ResolvedWindow,
        state: _WinState,
        overlap: str,
        active: str,
        tz_status: Mapping[str, str],
    ) -> Dict[str, Any]:
        row = self._base(und, sym, ts, mid, mid_status, gex, snaps, location_row, tz_status)
        have_ext = state.high is not None and state.low is not None
        cov = "PARTIAL" if have_ext else "MISSING"
        mid_r = float(mid) if mid_status == "REAL" and mid is not None and mid > 0 else None
        range_pos = _range_position(mid_r, state.high, state.low)
        prior_hi_d = ""
        prior_lo_d = ""
        prior_st = "MISSING"
        if mid_r is not None and state.prior_high is not None:
            prior_hi_d = mid_r - float(state.prior_high)
            prior_st = "OBSERVED_DIFF"
        if mid_r is not None and state.prior_low is not None:
            prior_lo_d = mid_r - float(state.prior_low)
            prior_st = "OBSERVED_DIFF"
        oi_chg = ""
        oi_st = "MISSING"
        if state.oi_open is not None and state.oi_last is not None:
            oi_chg = float(state.oi_last) - float(state.oi_open)
            oi_st = "PARTIAL"
        cvd_st = "PARTIAL" if state.cvd_n > 0 else "MISSING"
        sweep_first_st = "PROXY" if state.first_sweep_proxy != "" else "MISSING"
        row.update({
            "session_name": resolved.spec.name,
            "session_role": resolved.spec.role,
            "overlap_status": overlap,
            "active_windows": active,
            "session_start_ts": round(resolved.start_ms, 3),
            "session_end_ts": round(resolved.end_ms, 3),
            "session_state": "OPEN",
            "session_status": cov,
            "boundary_status": resolved.reason,
            "india_role": INDIA_ROLE if resolved.spec.name == "INDIA_CONTEXT" else "",
            "opening_mid": state.opening_mid if state.opening_mid is not None else "",
            "opening_mid_status": "PARTIAL" if state.opening_mid is not None else "MISSING",
            "opening_mid_source": OPENING_SOURCE,
            "session_high": state.high if state.high is not None else "",
            "session_low": state.low if state.low is not None else "",
            "session_high_status": "PARTIAL" if state.high is not None else "MISSING",
            "session_low_status": "PARTIAL" if state.low is not None else "MISSING",
            "extrema_source_high": "OBSERVED_SESSION_HIGH" if state.high is not None else "",
            "extrema_source_low": "OBSERVED_SESSION_LOW" if state.low is not None else "",
            "extrema_provenance": EXTREMA_PROVENANCE,
            "session_n_obs": state.n_obs,
            "coverage_status": cov,
            "current_range_position": range_pos,
            "range_position_status": "PARTIAL" if range_pos != "" else "MISSING",
            "prior_session_high": state.prior_high if state.prior_high is not None else "",
            "prior_session_low": state.prior_low if state.prior_low is not None else "",
            "prior_high_diff": prior_hi_d,
            "prior_low_diff": prior_lo_d,
            "prior_interaction_label": "",
            "prior_interaction_status": prior_st,
            "prior_interaction_semantic": PATTERN_UNRESOLVED,
            "first_sweep_proxy": state.first_sweep_proxy,
            "first_sweep_status": sweep_first_st,
            "cvd_session_sum": state.cvd_sum if state.cvd_n > 0 else "",
            "cvd_status": cvd_st,
            "cvd_key": CVD_KEY,
            "oi_change": oi_chg,
            "oi_status": oi_st,
            "oi_key": OI_KEY,
            "location_state_at_open_json": state.location_open_json,
            "gex_context_at_open": state.gex_open_context,
        })
        return row

    def _load(self) -> None:
        path = self._persist_path
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("V3.3 shadow_session state load failed: %s", exc)
            return
        windows = raw.get("windows") if isinstance(raw, dict) else None
        if not isinstance(windows, dict):
            return
        for key, payload in windows.items():
            if not isinstance(payload, dict):
                continue
            try:
                und, name = str(key).split("|", 1)
                self._states[(und.upper(), name)] = _WinState(
                    name=name,
                    start_ms=float(payload.get("start_ms") or 0.0),
                    end_ms=float(payload.get("end_ms") or 0.0),
                    opening_mid=_f(payload, "opening_mid"),
                    high=_f(payload, "high"),
                    low=_f(payload, "low"),
                    n_obs=int(payload.get("n_obs") or 0),
                    first_obs_ms=float(payload.get("first_obs_ms") or 0.0),
                    first_sweep_proxy=payload.get("first_sweep_proxy", ""),
                    first_sweep_ts_ms=float(payload.get("first_sweep_ts_ms") or 0.0),
                    last_cvd_bucket_ts=payload.get("last_cvd_bucket_ts", ""),
                    cvd_sum=float(payload.get("cvd_sum") or 0.0),
                    cvd_n=int(payload.get("cvd_n") or 0),
                    oi_open=_f(payload, "oi_open"),
                    oi_last=_f(payload, "oi_last"),
                    location_open_json=str(payload.get("location_open_json") or ""),
                    gex_open_context=str(payload.get("gex_open_context") or ""),
                    prior_start_ms=float(payload.get("prior_start_ms") or 0.0),
                    prior_high=_f(payload, "prior_high"),
                    prior_low=_f(payload, "prior_low"),
                    prior_opening_mid=_f(payload, "prior_opening_mid"),
                )
            except Exception as exc:
                logger.warning("V3.3 shadow_session state row skip key=%s: %s", key, exc)
        open_map = raw.get("was_open") if isinstance(raw, dict) else None
        if isinstance(open_map, dict):
            self._was_open = {str(k).upper(): set(v) for k, v in open_map.items() if isinstance(v, list)}

    def _maybe_persist(self, ts_ms: float) -> None:
        if self._persist_path is None:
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
            windows = {}
            for (und, name), st in self._states.items():
                windows[f"{und}|{name}"] = asdict(st)
            payload = {
                "state_version": STATE_VERSION,
                "windows": windows,
                "was_open": {k: sorted(v) for k, v in self._was_open.items()},
            }
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            os.replace(str(tmp), str(path))
        except Exception as exc:
            logger.warning("V3.3 shadow_session state persist failed: %s", exc)


def observe_session(engine: ShadowSession, **kwargs: Any) -> List[Dict[str, Any]]:
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_session observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        row.update({
            "module": "shadow_session",
            "underlying": str(kwargs.get("underlying") or ""),
            "symbol": str(kwargs.get("symbol") or ""),
            "session_name": "OTHER",
            "session_status": BOUNDARY_UNRESOLVED,
            "impulse_status": IMPULSE_UNRESOLVED,
            "clock_bias_status": TIME_SIGNAL_UNRESOLVED,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "observe_error": type(exc).__name__,
        })
        return [row]
