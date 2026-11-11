"""SHADOW day-pattern fingerprint — TIME IS NOT THE PATTERN.

Zero decision influence. Does not import scorer, risk, execution, or kill switch.
Does not infer direction from clock or session order. Does not invent
ASIA_BREAKOUT / LONDON_REJECTION / US_REVERSAL labels.

Builds an evolving UTC-day research fingerprint by composing already-computed
Location and Session SHADOW rows. Does not re-resolve sessions or recompute
official OHLC.

pattern_status stays DAY_PATTERN_SEMANTIC_UNRESOLVED until a measurable
named-pattern contract exists. The fingerprint itself is PARTIAL observed path
data for later Pattern ML — not a trade signal.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from diagnostics.shadow_location import utc_date_from_ms
from diagnostics.types import now_ms, snapshot_base

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
STATE_VERSION = "shadow_day_pattern.v1"
PERSIST_NAME = "V33_SHADOW_DAY_PATTERN_STATE.json"
PERSIST_EVERY_MS = 60_000.0

PATTERN_SEMANTIC = "DAY_PATTERN_SEMANTIC_UNRESOLVED"
TIME_SIGNAL_UNRESOLVED = "TIME_AS_SIGNAL_UNRESOLVED"
VOL_UNRESOLVED = "VOLATILITY_RESPONSE_UNRESOLVED"
IMPULSE_UNRESOLVED = "IMPULSE_SEMANTIC_UNRESOLVED"
RECLAIM_UNRESOLVED = "RECLAIM_SEMANTIC_UNRESOLVED"
SWEEP_PROVENANCE = "PROXY"
DAY_CALENDAR = "UTC"
DAY_SOURCE = "LOCATION_OBSERVED_DELTA_MID_EXTREMA"
OFFICIAL_OHLC = "OFFICIAL_DAILY_BAR_UNRESOLVED"

_NAMED = frozenset({"ASIA", "INDIA_CONTEXT", "LONDON", "US"})


@dataclass
class _DayFinger:
    utc_date: str = ""
    sequence: List[str] = field(default_factory=list)
    last_active: str = ""
    transition_count: int = 0
    opening_location_json: str = ""
    sweep_path: Dict[str, Any] = field(default_factory=dict)
    cvd_path: Dict[str, Any] = field(default_factory=dict)
    oi_path: Dict[str, Any] = field(default_factory=dict)
    gex_path: List[str] = field(default_factory=list)
    location_path: List[Dict[str, Any]] = field(default_factory=list)
    prior_ix: Dict[str, Any] = field(default_factory=dict)


def _cell(row: Optional[Mapping[str, Any]], key: str, default: Any = "") -> Any:
    if not row:
        return default
    val = row.get(key, default)
    return default if val is None else val


def _current_session(session_rows: Sequence[Mapping[str, Any]]) -> str:
    names = [str(_cell(r, "session_name")) for r in session_rows if _cell(r, "session_name")]
    named = [n for n in names if n in _NAMED]
    if not named:
        return "OTHER" if names else ""
    if len(named) > 1 or any(_cell(r, "overlap_status") == "TRANSITION" for r in session_rows):
        return "TRANSITION"
    return named[0]


def _active_key(session_rows: Sequence[Mapping[str, Any]]) -> str:
    names = sorted({str(_cell(r, "session_name")) for r in session_rows if _cell(r, "session_name") in _NAMED})
    return ",".join(names)


def _append_unique(path: List[str], value: str, cap: int = 8) -> None:
    if not value or (path and path[-1] == value):
        return
    path.append(value)
    if len(path) > cap:
        del path[:-cap]


class ShadowDayPattern:
    """UTC-day fingerprint composer. Fail-closed. No named pattern labels."""

    def __init__(
        self,
        datasets_dir: Optional[Path] = None,
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock
        self._days: Dict[str, _DayFinger] = {}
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
        ts_ms: Optional[float] = None,
        location_row: Optional[Mapping[str, Any]] = None,
        session_rows: Optional[Sequence[Mapping[str, Any]]] = None,
    ) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        und = str(underlying or "").upper()
        loc = location_row or {}
        sessions: Sequence[Mapping[str, Any]] = list(session_rows or [])
        utc_date = str(_cell(loc, "utc_date") or utc_date_from_ms(ts))
        day_id = f"{und}|{utc_date}"
        row = snapshot_base(ts)
        try:
            finger = self._roll(und, utc_date)
            self._update(finger, loc, sessions)
            self._maybe_persist(ts)
        except Exception as exc:
            logger.warning("V3.3 shadow_day_pattern state failed und=%s: %s", und, exc)
            finger = self._days.get(und) or _DayFinger(utc_date=utc_date)

        have_day = _cell(loc, "current_day_high") != "" and _cell(loc, "current_day_low") != ""
        fp_status = "PARTIAL" if have_day or finger.sequence else "MISSING"
        current = _current_session(sessions)
        evidence = {
            "location_day_status": _cell(loc, "current_day_status") or "MISSING",
            "official_day_ohlc": _cell(loc, "official_day_ohlc_status") or OFFICIAL_OHLC,
            "day_source": _cell(loc, "current_day_source") or DAY_SOURCE,
            "sweep_provenance": SWEEP_PROVENANCE,
            "impulse": IMPULSE_UNRESOLVED,
            "reclaim": RECLAIM_UNRESOLVED,
            "volatility": VOL_UNRESOLVED,
            "clock_bias": TIME_SIGNAL_UNRESOLVED,
            "pattern_label": PATTERN_SEMANTIC,
            "session_calendar": _cell(sessions[0], "calendar_status") if sessions else "",
            "cvd_keys": sorted(finger.cvd_path.keys()),
            "oi_keys": sorted(finger.oi_path.keys()),
            "n_sessions_seen": len(finger.sequence),
            "fingerprint_status": fp_status,
        }
        row.update({
            "module": "shadow_day_pattern",
            "underlying": und,
            "symbol": symbol or _cell(loc, "symbol") or und,
            "day_id": day_id,
            "utc_date": utc_date,
            "day_calendar": DAY_CALENDAR,
            "current_session": current,
            "session_sequence_so_far": ",".join(finger.sequence),
            "opening_location_context": finger.opening_location_json,
            "observed_day_high": _cell(loc, "current_day_high"),
            "observed_day_low": _cell(loc, "current_day_low"),
            "observed_day_status": _cell(loc, "current_day_status") or "MISSING",
            "observed_day_source": _cell(loc, "current_day_source") or DAY_SOURCE,
            "official_day_ohlc_status": _cell(loc, "official_day_ohlc_status") or OFFICIAL_OHLC,
            "normalized_day_range_position": _cell(loc, "range_position"),
            "range_position_status": _cell(loc, "range_position_status") or "MISSING",
            "prior_session_interaction": json.dumps(finger.prior_ix, sort_keys=True),
            "prior_interaction_semantic": "SESSION_PATTERN_SEMANTIC_UNRESOLVED",
            "sweep_proxy_path": json.dumps(finger.sweep_path, sort_keys=True),
            "sweep_provenance": SWEEP_PROVENANCE,
            "cvd_path": json.dumps(finger.cvd_path, sort_keys=True),
            "oi_path": json.dumps(finger.oi_path, sort_keys=True),
            "gex_path": json.dumps(finger.gex_path, sort_keys=True),
            "gex_context": _cell(loc, "gex_context"),
            "volatility_path": "",
            "volatility_path_status": VOL_UNRESOLVED,
            "location_state_path": json.dumps(finger.location_path, sort_keys=True),
            "transition_count": finger.transition_count,
            "evidence_breakdown": json.dumps(evidence, sort_keys=True),
            "pattern_label": "",
            "pattern_status": PATTERN_SEMANTIC,
            "fingerprint_status": fp_status,
            "clock_bias": "",
            "clock_bias_status": TIME_SIGNAL_UNRESOLVED,
            "impulse_status": IMPULSE_UNRESOLVED,
            "reclaim_status": RECLAIM_UNRESOLVED,
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row

    def _roll(self, und: str, utc_date: str) -> _DayFinger:
        cur = self._days.get(und)
        if cur is None or cur.utc_date != utc_date:
            cur = _DayFinger(utc_date=utc_date)
            self._days[und] = cur
        return cur

    def _update(
        self,
        finger: _DayFinger,
        loc: Mapping[str, Any],
        sessions: Sequence[Mapping[str, Any]],
    ) -> None:
        if not finger.opening_location_json and loc:
            finger.opening_location_json = json.dumps(
                {
                    "gex_context": _cell(loc, "gex_context"),
                    "gex_regime": _cell(loc, "gex_regime"),
                    "range_position": _cell(loc, "range_position"),
                    "current_day_high": _cell(loc, "current_day_high"),
                    "current_day_low": _cell(loc, "current_day_low"),
                    "structure_state_status": _cell(loc, "structure_state_status"),
                },
                sort_keys=True,
            )
        gex_ctx = str(_cell(loc, "gex_context") or "")
        _append_unique(finger.gex_path, gex_ctx)

        active = _active_key(sessions)
        if active and active != finger.last_active:
            if finger.last_active:
                finger.transition_count += 1
            finger.last_active = active

        for srow in sessions:
            name = str(_cell(srow, "session_name") or "")
            if name not in _NAMED:
                continue
            if name not in finger.sequence:
                finger.sequence.append(name)
                loc_snap = {
                    "session": name,
                    "gex_context": _cell(loc, "gex_context"),
                    "range_position": _cell(loc, "range_position"),
                    "day_high": _cell(loc, "current_day_high"),
                    "day_low": _cell(loc, "current_day_low"),
                }
                if not finger.location_path or finger.location_path[-1] != loc_snap:
                    finger.location_path.append(loc_snap)
                    if len(finger.location_path) > 8:
                        del finger.location_path[:-8]
            sweep = _cell(srow, "first_sweep_proxy")
            if sweep != "" and name not in finger.sweep_path:
                finger.sweep_path[name] = sweep
            cvd = _cell(srow, "cvd_session_sum")
            if cvd != "":
                finger.cvd_path[name] = cvd
            oi = _cell(srow, "oi_change")
            if oi != "":
                finger.oi_path[name] = oi
            hi_d = _cell(srow, "prior_high_diff")
            lo_d = _cell(srow, "prior_low_diff")
            if hi_d != "" or lo_d != "":
                finger.prior_ix[name] = {
                    "prior_high_diff": hi_d,
                    "prior_low_diff": lo_d,
                    "status": _cell(srow, "prior_interaction_status"),
                    "label": "",
                }

    def _load(self) -> None:
        path = self._persist_path
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("V3.3 shadow_day_pattern state load failed: %s", exc)
            return
        days = raw.get("days") if isinstance(raw, dict) else None
        if not isinstance(days, dict):
            return
        for und, payload in days.items():
            if not isinstance(payload, dict):
                continue
            try:
                self._days[str(und).upper()] = _DayFinger(
                    utc_date=str(payload.get("utc_date") or ""),
                    sequence=list(payload.get("sequence") or []),
                    last_active=str(payload.get("last_active") or ""),
                    transition_count=int(payload.get("transition_count") or 0),
                    opening_location_json=str(payload.get("opening_location_json") or ""),
                    sweep_path=dict(payload.get("sweep_path") or {}),
                    cvd_path=dict(payload.get("cvd_path") or {}),
                    oi_path=dict(payload.get("oi_path") or {}),
                    gex_path=list(payload.get("gex_path") or []),
                    location_path=list(payload.get("location_path") or []),
                    prior_ix=dict(payload.get("prior_ix") or {}),
                )
            except Exception as exc:
                logger.warning("V3.3 shadow_day_pattern skip und=%s: %s", und, exc)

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
            days = {}
            for und, finger in self._days.items():
                days[und] = {
                    "utc_date": finger.utc_date,
                    "sequence": finger.sequence,
                    "last_active": finger.last_active,
                    "transition_count": finger.transition_count,
                    "opening_location_json": finger.opening_location_json,
                    "sweep_path": finger.sweep_path,
                    "cvd_path": finger.cvd_path,
                    "oi_path": finger.oi_path,
                    "gex_path": finger.gex_path,
                    "location_path": finger.location_path,
                    "prior_ix": finger.prior_ix,
                }
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(
                json.dumps({"state_version": STATE_VERSION, "days": days}, sort_keys=True),
                encoding="utf-8",
            )
            os.replace(str(tmp), str(path))
        except Exception as exc:
            logger.warning("V3.3 shadow_day_pattern persist failed: %s", exc)


def observe_day_pattern(engine: ShadowDayPattern, **kwargs: Any) -> Dict[str, Any]:
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_day_pattern observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        row.update({
            "module": "shadow_day_pattern",
            "underlying": str(kwargs.get("underlying") or ""),
            "pattern_status": PATTERN_SEMANTIC,
            "clock_bias_status": TIME_SIGNAL_UNRESOLVED,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "observe_error": type(exc).__name__,
        })
        return row
