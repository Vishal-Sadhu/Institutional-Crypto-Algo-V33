"""SHADOW move-sequence tape — order is preserved; boundaries stay unresolved.

Zero decision influence. Does not import scorer, risk, execution, or kill switch.
Does not rebuild ShadowMove kinematics. Encodes the current Move SHADOW row only.

Neutral tokens are sign/existence/context copies of already-measured fields.
No magnitude bins, no FAST/SLOW, no MOVE_1 / BREAKOUT / RECLAIM / REVERSAL.

A new tape event is emitted only when the token signature changes (or first
observation). Raw kinematics remain on V33_SHADOW_MOVE.csv.

Causal rule: ts_ms < last_encoded_ts_ms is dropped. No reorder, no look-ahead.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from diagnostics.shadow_move import (
    BOUNDARY_UNRESOLVED,
    CONTINUATION_UNRESOLVED,
    DISPLACEMENT_UNRESOLVED,
    MOVE_EVENT_THRESHOLD,
    RETRACEMENT_UNRESOLVED,
    SEQUENCE_UNRESOLVED,
)
from diagnostics.types import now_ms, snapshot_base

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
STATE_VERSION = "shadow_sequence.v1"
PERSIST_NAME = "V33_SHADOW_SEQUENCE_STATE.json"
PERSIST_EVERY_MS = 60_000.0

TAPE_STATUS = "OBSERVATION_TAPE_NOT_RESOLVED_SEQUENCE"
FORBIDDEN_LABELS = (
    "MOVE_1", "MOVE_2", "RESPONSE_1", "BREAKOUT", "RECLAIM",
    "CONTINUATION", "FAILURE", "REVERSAL",
)


@dataclass
class _Tape:
    last_ts_ms: float = 0.0
    last_sig: str = ""
    next_index: int = 1
    last_tokens: List[str] = field(default_factory=list)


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


def _sign_token(prefix: str, raw: Any) -> Optional[str]:
    """Mathematical sign only. Zero is identity, not a bin."""
    val = _as_float(raw)
    if val is None:
        return None
    if val > 0:
        return f"{prefix}_POSITIVE"
    if val < 0:
        return f"{prefix}_NEGATIVE"
    return f"{prefix}_ZERO"


def encode_tokens(move_row: Mapping[str, Any]) -> Tuple[List[str], Dict[str, str]]:
    """Build ordered tokens + provenance from one Move row. No future fields."""
    tokens: List[str] = []
    prov: Dict[str, str] = {}

    direction = str(_cell(move_row, "candidate_direction") or "")
    if direction == "UP":
        tokens.append("DIR_UP_OBSERVED")
        prov["DIR_UP_OBSERVED"] = "move.candidate_direction:OBSERVED_SIGN_NOT_TRADE_BIAS"
    elif direction == "DOWN":
        tokens.append("DIR_DOWN_OBSERVED")
        prov["DIR_DOWN_OBSERVED"] = "move.candidate_direction:OBSERVED_SIGN_NOT_TRADE_BIAS"

    sweep = _as_float(_cell(move_row, "sweep_evidence_proxy"))
    if sweep is None:
        sweep = _as_float(_cell(move_row, "first_sweep_proxy"))
    if sweep is not None:
        tok = "SWEEP_PROXY_PRESENT" if sweep != 0.0 else "SWEEP_PROXY_ABSENT"
        tokens.append(tok)
        prov[tok] = "move.sweep_evidence_proxy:PROXY"

    ofi = _as_float(_cell(move_row, "ofi_accel_proxy"))
    if ofi is not None:
        tok = _sign_token("OFI_ACCEL_PROXY", ofi)
        if tok:
            tokens.append(tok)
            prov[tok] = "move.ofi_accel_proxy:PROXY"

    cvd = _sign_token("CVD_DELTA", _cell(move_row, "cvd_delta"))
    if cvd:
        tokens.append(cvd)
        prov[cvd] = "move.cvd_delta:OBSERVED_SIGN"

    oi = _sign_token("OI_DELTA", _cell(move_row, "oi_delta"))
    if oi:
        tokens.append(oi)
        prov[oi] = "move.oi_delta:OBSERVED_SIGN"

    session = str(_cell(move_row, "session_context") or "")
    if session:
        tok = f"SESSION_CONTEXT={session}"
        tokens.append(tok)
        prov[tok] = "move.session_context:SESSION_SHADOW"

    loc = str(_cell(move_row, "location_gex_context") or "")
    if loc:
        tok = f"LOCATION_CONTEXT={loc}"
        tokens.append(tok)
        prov[tok] = "move.location_gex_context:LOCATION_SHADOW"

    gex = str(_cell(move_row, "gex_context") or "")
    if gex:
        tok = f"GEX_CONTEXT={gex}"
        tokens.append(tok)
        prov[tok] = "move.gex_context:LIVE_DEALER_GEX"

    if _cell(move_row, "candidate_extreme_high") != "":
        tokens.append("PATH_EXTREME_HIGH_OBSERVED")
        prov["PATH_EXTREME_HIGH_OBSERVED"] = "move.candidate_extreme_high:PATH_EXTREMA"
    if _cell(move_row, "candidate_extreme_low") != "":
        tokens.append("PATH_EXTREME_LOW_OBSERVED")
        prov["PATH_EXTREME_LOW_OBSERVED"] = "move.candidate_extreme_low:PATH_EXTREMA"

    return tokens, prov


def _signature(tokens: Sequence[str]) -> str:
    return json.dumps(list(tokens), separators=(",", ":"))


class ShadowSequence:
    """Causal observation tape. Does not resolve move boundaries."""

    def __init__(
        self,
        datasets_dir: Optional[Path] = None,
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock
        self._tapes: Dict[str, _Tape] = {}
        self._persist_path: Optional[Path] = None
        self._last_persist_ms = 0.0
        if datasets_dir is not None:
            self._persist_path = Path(datasets_dir) / PERSIST_NAME
            self._load()

    def observe(
        self,
        *,
        move_row: Optional[Mapping[str, Any]] = None,
        ts_ms: Optional[float] = None,
        underlying: str = "",
    ) -> Dict[str, Any]:
        move = dict(move_row or {})
        ts = float(ts_ms if ts_ms is not None else _cell(move, "ts_ms") or now_ms(self._clock))
        und = str(underlying or _cell(move, "underlying") or "").upper()
        row = snapshot_base(ts)
        reasons = [
            BOUNDARY_UNRESOLVED,
            DISPLACEMENT_UNRESOLVED,
            RETRACEMENT_UNRESOLVED,
            CONTINUATION_UNRESOLVED,
            SEQUENCE_UNRESOLVED,
            MOVE_EVENT_THRESHOLD,
        ]
        try:
            tokens, prov = encode_tokens(move)
            if any(label in tokens for label in FORBIDDEN_LABELS):
                tokens = [t for t in tokens if t not in FORBIDDEN_LABELS]
            tape = self._tapes.setdefault(und, _Tape())
            causal = "OK"
            emit = False
            idx = max(0, tape.next_index - 1)
            if tape.last_ts_ms and ts < tape.last_ts_ms:
                causal = "OUT_OF_ORDER_DROPPED"
            else:
                sig = _signature(tokens)
                if not tape.last_sig or sig != tape.last_sig:
                    emit = True
                    idx = tape.next_index
                    tape.next_index += 1
                    tape.last_sig = sig
                    tape.last_tokens = list(tokens)
                    tape.last_ts_ms = ts
                else:
                    tape.last_ts_ms = ts
                    idx = tape.next_index - 1
            self._maybe_persist(ts)
        except Exception as exc:
            logger.warning("V3.3 shadow_sequence state failed und=%s: %s", und, exc)
            tokens, prov, emit, idx, causal = [], {}, False, 0, "ENCODE_ERROR"

        row.update({
            "module": "shadow_sequence",
            "underlying": und,
            "symbol": _cell(move, "symbol"),
            "day_id": _cell(move, "day_id"),
            "session_context": _cell(move, "session_context"),
            "location_context": _cell(move, "location_gex_context"),
            "obs_index": idx,
            "emit": emit,
            "causal_status": causal,
            "tokens_json": json.dumps(tokens, sort_keys=False),
            "token_provenance_json": json.dumps(prov, sort_keys=True),
            "candidate_direction": _cell(move, "candidate_direction"),
            "displacement_bps": _cell(move, "displacement_bps"),
            "velocity": _cell(move, "velocity"),
            "acceleration": _cell(move, "acceleration"),
            "path_extreme_high": _cell(move, "candidate_extreme_high"),
            "path_extreme_low": _cell(move, "candidate_extreme_low"),
            "retracement_from_candidate_extreme": _cell(move, "retracement_from_candidate_extreme"),
            "cvd_delta": _cell(move, "cvd_delta"),
            "oi_delta": _cell(move, "oi_delta"),
            "sweep_evidence_proxy": _cell(move, "sweep_evidence_proxy"),
            "sweep_provenance": _cell(move, "sweep_provenance") or "PROXY",
            "ofi_accel_proxy": _cell(move, "ofi_accel_proxy"),
            "tape_velocity_1s": _cell(move, "tape_velocity_1s"),
            "gex_context": _cell(move, "gex_context"),
            "day_pattern_context": _cell(move, "session_sequence"),
            "sequence_label": "",
            "sequence_status": SEQUENCE_UNRESOLVED,
            "tape_status": TAPE_STATUS,
            "boundary_status": _cell(move, "boundary_status") or BOUNDARY_UNRESOLVED,
            "candidate_status": _cell(move, "candidate_status"),
            "reason_codes": json.dumps(reasons, sort_keys=True),
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row

    def _load(self) -> None:
        path = self._persist_path
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("V3.3 shadow_sequence state load failed: %s", exc)
            return
        tapes = raw.get("tapes") if isinstance(raw, dict) else None
        if not isinstance(tapes, dict):
            return
        for und, payload in tapes.items():
            if not isinstance(payload, dict):
                continue
            try:
                self._tapes[str(und).upper()] = _Tape(
                    last_ts_ms=float(payload.get("last_ts_ms") or 0.0),
                    last_sig=str(payload.get("last_sig") or ""),
                    next_index=int(payload.get("next_index") or 1),
                    last_tokens=list(payload.get("last_tokens") or []),
                )
            except Exception as exc:
                logger.warning("V3.3 shadow_sequence skip und=%s: %s", und, exc)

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
                "tapes": {
                    und: {
                        "last_ts_ms": t.last_ts_ms,
                        "last_sig": t.last_sig,
                        "next_index": t.next_index,
                        "last_tokens": t.last_tokens,
                    }
                    for und, t in self._tapes.items()
                },
            }
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            os.replace(str(tmp), str(path))
        except Exception as exc:
            logger.warning("V3.3 shadow_sequence persist failed: %s", exc)


def observe_sequence(engine: ShadowSequence, **kwargs: Any) -> Dict[str, Any]:
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_sequence observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        row.update({
            "module": "shadow_sequence",
            "underlying": str(kwargs.get("underlying") or ""),
            "emit": False,
            "sequence_label": "",
            "sequence_status": SEQUENCE_UNRESOLVED,
            "boundary_status": BOUNDARY_UNRESOLVED,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "observe_error": type(exc).__name__,
        })
        return row
