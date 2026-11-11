"""SHADOW move-observation contract — a MOVE is not defined by the clock.

Zero decision influence. Does not import scorer, risk, execution, or kill switch.
Does not segment MOVE_1 / MOVE_2. Does not invent displacement, retracement,
continuation, or failure thresholds.

V3.3 already marks move events unresolved (ml.contracts.MOVE_EVENT_THRESHOLD).
Backtest SWING_WINDOW and live ATR 1.5% are stop-geometry constants — not
promoted here.

This module records an OBSERVING candidate path from the first REAL mid:
displacement, bps (Phase 7 unit), kinematic velocity/accel, path extrema,
and reused CVD/OI/sweep/GEX/location/session context.

Origin is an observation reference, not a validated move start.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence

from diagnostics.types import now_ms, snapshot_base
from ml.representations import grid_step_return_bps

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
STATE_VERSION = "shadow_move.v1"
PERSIST_NAME = "V33_SHADOW_MOVE_STATE.json"
PERSIST_EVERY_MS = 60_000.0

BOUNDARY_UNRESOLVED = "MOVE_BOUNDARY_SEMANTIC_UNRESOLVED"
DISPLACEMENT_UNRESOLVED = "DISPLACEMENT_THRESHOLD_UNRESOLVED"
MOVE_EVENT_THRESHOLD = "MOVE_EVENT_THRESHOLD_UNRESOLVED"
RETRACEMENT_UNRESOLVED = "RETRACEMENT_THRESHOLD_UNRESOLVED"
CONTINUATION_UNRESOLVED = "CONTINUATION_FAILURE_SEMANTIC_UNRESOLVED"
NORMALIZER_UNRESOLVED = "MOVE_NORMALIZER_UNRESOLVED"
SEQUENCE_UNRESOLVED = "MOVE_SEQUENCE_LABEL_UNRESOLVED"
SWEEP_KEY = "delta_sweep_evidence_proxy_1s"
SWEEP_PROVENANCE = "PROXY"
OFI_ACCEL_KEY = "delta_ofi_proxy_accel_1s"
CVD_KEY = "composite_cvd_1s"
OI_KEY = "delta_oi_usd"
TAPE_VEL_KEY = "delta_tape_velocity_1s"

_UNDERLYING_SYMBOL = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}


@dataclass
class _Path:
    origin_mid: Optional[float] = None
    origin_ts_ms: float = 0.0
    last_mid: Optional[float] = None
    last_ts_ms: float = 0.0
    last_vel: Optional[float] = None
    path_high: Optional[float] = None
    path_low: Optional[float] = None
    last_cvd_bucket: Any = ""
    cvd_sum: float = 0.0
    cvd_n: int = 0
    oi_open: Optional[float] = None
    oi_last: Optional[float] = None
    first_sweep_proxy: Any = ""


def _cell(row: Optional[Mapping[str, Any]], key: str, default: Any = "") -> Any:
    if not row:
        return default
    val = row.get(key, default)
    return default if val is None else val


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


class ShadowMove:
    """Observing candidate path. Never closes a move. Fail-closed."""

    def __init__(
        self,
        datasets_dir: Optional[Path] = None,
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock
        self._paths: Dict[str, _Path] = {}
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
        location_row: Optional[Mapping[str, Any]] = None,
        session_rows: Optional[Sequence[Mapping[str, Any]]] = None,
        day_pattern_row: Optional[Mapping[str, Any]] = None,
        feature_snaps: Optional[Mapping[str, Mapping[str, Any]]] = None,
        gex: Optional[Mapping[str, Any]] = None,
    ) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        und = str(underlying or "").upper()
        loc = location_row or {}
        day = day_pattern_row or {}
        sessions = list(session_rows or [])
        snaps = feature_snaps or {}
        row = snapshot_base(ts)
        vel: Any = ""
        accel: Any = ""
        try:
            path = self._paths.setdefault(und, _Path())
            if mid_status == "REAL" and mid is not None and mid > 0:
                if path.origin_mid is None:
                    path.origin_mid = float(mid)
                    path.origin_ts_ms = ts
                if path.last_mid is not None and path.last_ts_ms and ts > path.last_ts_ms:
                    dt_s = (ts - path.last_ts_ms) / 1000.0
                    if dt_s > 0:
                        vel = (float(mid) - float(path.last_mid)) / dt_s
                        if path.last_vel is not None:
                            accel = (vel - path.last_vel) / dt_s
                        path.last_vel = vel
                if path.path_high is None or mid > path.path_high:
                    path.path_high = float(mid)
                if path.path_low is None or mid < path.path_low:
                    path.path_low = float(mid)
                path.last_mid = float(mid)
                path.last_ts_ms = ts
            self._ingest_features(path, snaps)
            self._maybe_persist(ts)
        except Exception as exc:
            logger.warning("V3.3 shadow_move state failed und=%s: %s", und, exc)
            path = self._paths.get(und) or _Path()

        origin = path.origin_mid
        disp = ""
        disp_bps = ""
        direction = ""
        retrace = ""
        if mid_status == "REAL" and mid is not None and origin is not None:
            disp = float(mid) - float(origin)
            bps = grid_step_return_bps(origin, float(mid))
            disp_bps = "" if bps is None else bps
            if disp > 0:
                direction = "UP"
            elif disp < 0:
                direction = "DOWN"
            if direction == "UP" and path.path_high is not None:
                retrace = float(path.path_high) - float(mid)
            elif direction == "DOWN" and path.path_low is not None:
                retrace = float(mid) - float(path.path_low)

        elapsed = ""
        if path.origin_ts_ms > 0:
            elapsed = max(0.0, ts - path.origin_ts_ms)

        oi_chg = ""
        if path.oi_open is not None and path.oi_last is not None:
            oi_chg = float(path.oi_last) - float(path.oi_open)

        session_ctx = _cell(day, "current_session") or (
            _cell(sessions[0], "session_name") if sessions else ""
        )
        reasons = [
            BOUNDARY_UNRESOLVED,
            DISPLACEMENT_UNRESOLVED,
            MOVE_EVENT_THRESHOLD,
            RETRACEMENT_UNRESOLVED,
            CONTINUATION_UNRESOLVED,
            NORMALIZER_UNRESOLVED,
            SEQUENCE_UNRESOLVED,
        ]
        row.update({
            "module": "shadow_move",
            "underlying": und,
            "symbol": symbol or _cell(loc, "symbol") or _UNDERLYING_SYMBOL.get(und, und),
            "mid": mid if mid_status == "REAL" and mid is not None else "",
            "mid_status": mid_status,
            "session_context": session_ctx,
            "session_sequence": _cell(day, "session_sequence_so_far"),
            "location_gex_context": _cell(loc, "gex_context") or _cell(gex or {}, "regime_hint"),
            "location_range_position": _cell(loc, "range_position"),
            "location_day_high": _cell(loc, "current_day_high"),
            "location_day_low": _cell(loc, "current_day_low"),
            "day_id": _cell(day, "day_id"),
            "candidate_origin": origin if origin is not None else "",
            "candidate_extreme_high": path.path_high if path.path_high is not None else "",
            "candidate_extreme_low": path.path_low if path.path_low is not None else "",
            "candidate_direction": direction,
            "candidate_direction_status": "OBSERVED_SIGN_NOT_TRADE_BIAS" if direction else "MISSING",
            "displacement_from_origin": disp,
            "displacement_bps": disp_bps,
            "displacement_bps_unit": "PHASE7_RAW_RETURN_BPS",
            "normalized_displacement": "",
            "normalized_displacement_status": NORMALIZER_UNRESOLVED,
            "velocity": vel,
            "acceleration": accel,
            "elapsed_from_origin_ms": elapsed,
            "elapsed_status": "OBSERVATION_ELAPSED_NOT_MOVE_DURATION",
            "retracement_from_candidate_extreme": retrace,
            "retracement_status": RETRACEMENT_UNRESOLVED,
            "continuation_status": CONTINUATION_UNRESOLVED,
            "cvd_delta": path.cvd_sum if path.cvd_n > 0 else "",
            "cvd_status": "PARTIAL" if path.cvd_n > 0 else "MISSING",
            "cvd_key": CVD_KEY,
            "oi_delta": oi_chg,
            "oi_status": "PARTIAL" if oi_chg != "" else "MISSING",
            "oi_key": OI_KEY,
            "sweep_evidence_proxy": _value_if_real(snaps.get(SWEEP_KEY)),
            "sweep_evidence_status": _status_of(snaps.get(SWEEP_KEY)),
            "sweep_provenance": SWEEP_PROVENANCE,
            "first_sweep_proxy": path.first_sweep_proxy,
            "ofi_accel_proxy": _value_if_real(snaps.get(OFI_ACCEL_KEY)),
            "ofi_accel_status": _status_of(snaps.get(OFI_ACCEL_KEY)),
            "tape_velocity_1s": _value_if_real(snaps.get(TAPE_VEL_KEY)),
            "tape_velocity_status": _status_of(snaps.get(TAPE_VEL_KEY)),
            "gex_context": _cell(loc, "gex_context"),
            "gex_regime": _cell(loc, "gex_regime") or _cell(gex or {}, "regime_hint"),
            "sequence_label": "",
            "sequence_status": SEQUENCE_UNRESOLVED,
            "candidate_status": "OBSERVING" if origin is not None else "PARTIAL",
            "boundary_status": BOUNDARY_UNRESOLVED,
            "reason_codes": json.dumps(reasons, sort_keys=True),
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row

    def _ingest_features(self, path: _Path, snaps: Mapping[str, Mapping[str, Any]]) -> None:
        sweep = _value_if_real(snaps.get(SWEEP_KEY))
        if path.first_sweep_proxy == "" and sweep != "" and sweep != 0:
            try:
                if float(sweep) != 0.0:
                    path.first_sweep_proxy = sweep
            except (TypeError, ValueError):
                pass
        cvd = snaps.get(CVD_KEY)
        if _status_of(cvd) == "REAL":
            bucket = cvd.get("bucket_ts_ms", "")
            val = _f(cvd, "value")
            if val is not None and bucket != "" and bucket != path.last_cvd_bucket:
                path.cvd_sum += val
                path.cvd_n += 1
                path.last_cvd_bucket = bucket
        oi = snaps.get(OI_KEY)
        oi_val = _f(oi, "value") if _status_of(oi) == "REAL" else None
        if oi_val is not None:
            if path.oi_open is None:
                path.oi_open = oi_val
            path.oi_last = oi_val

    def _load(self) -> None:
        path = self._persist_path
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("V3.3 shadow_move state load failed: %s", exc)
            return
        paths = raw.get("paths") if isinstance(raw, dict) else None
        if not isinstance(paths, dict):
            return
        for und, payload in paths.items():
            if not isinstance(payload, dict):
                continue
            try:
                self._paths[str(und).upper()] = _Path(
                    origin_mid=_f(payload, "origin_mid"),
                    origin_ts_ms=float(payload.get("origin_ts_ms") or 0.0),
                    last_mid=_f(payload, "last_mid"),
                    last_ts_ms=float(payload.get("last_ts_ms") or 0.0),
                    last_vel=_f(payload, "last_vel"),
                    path_high=_f(payload, "path_high"),
                    path_low=_f(payload, "path_low"),
                    last_cvd_bucket=payload.get("last_cvd_bucket", ""),
                    cvd_sum=float(payload.get("cvd_sum") or 0.0),
                    cvd_n=int(payload.get("cvd_n") or 0),
                    oi_open=_f(payload, "oi_open"),
                    oi_last=_f(payload, "oi_last"),
                    first_sweep_proxy=payload.get("first_sweep_proxy", ""),
                )
            except Exception as exc:
                logger.warning("V3.3 shadow_move skip und=%s: %s", und, exc)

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
            payload = {
                "state_version": STATE_VERSION,
                "paths": {
                    und: {
                        "origin_mid": p.origin_mid,
                        "origin_ts_ms": p.origin_ts_ms,
                        "last_mid": p.last_mid,
                        "last_ts_ms": p.last_ts_ms,
                        "last_vel": p.last_vel,
                        "path_high": p.path_high,
                        "path_low": p.path_low,
                        "last_cvd_bucket": p.last_cvd_bucket,
                        "cvd_sum": p.cvd_sum,
                        "cvd_n": p.cvd_n,
                        "oi_open": p.oi_open,
                        "oi_last": p.oi_last,
                        "first_sweep_proxy": p.first_sweep_proxy,
                    }
                    for und, p in self._paths.items()
                },
            }
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            os.replace(str(tmp), str(path))
        except Exception as exc:
            logger.warning("V3.3 shadow_move persist failed: %s", exc)


def observe_move(engine: ShadowMove, **kwargs: Any) -> Dict[str, Any]:
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_move observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        row.update({
            "module": "shadow_move",
            "underlying": str(kwargs.get("underlying") or ""),
            "candidate_status": "PARTIAL",
            "boundary_status": BOUNDARY_UNRESOLVED,
            "sequence_status": SEQUENCE_UNRESOLVED,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "observe_error": type(exc).__name__,
        })
        return row
