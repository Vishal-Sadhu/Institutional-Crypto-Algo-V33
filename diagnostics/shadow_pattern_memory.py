"""SHADOW pattern memory — persist exact sequence-tape signatures.

Does not invent similarity cutoffs, PATTERN_MATCH, or MOVE labels.
Consumes already-emitted ShadowSequence rows only.
Does not import scorer, risk, or execution.
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

from diagnostics.shadow_location import utc_date_from_ms
from diagnostics.types import now_ms, snapshot_base
from ml.pattern import same_day_recurrence_status

logger = logging.getLogger(__name__)

DECISION_INFLUENCE = "NONE"
STATE_VERSION = "shadow_pattern_memory.v1"
PERSIST_NAME = "V33_SHADOW_PATTERN_MEMORY_STATE.json"
PERSIST_EVERY_MS = 60_000.0
SIMILARITY_STATUS = "SIMILARITY_THRESHOLD_UNRESOLVED"
PATTERN_LABEL_STATUS = "PATTERN_LABEL_UNRESOLVED"
TAPE_SOURCE = "V33_SHADOW_SEQUENCE"


@dataclass
class _Mem:
    sig_counts: Dict[str, int] = field(default_factory=dict)
    day_counts: Dict[str, int] = field(default_factory=dict)


class ShadowPatternMemory:
    """Exact-signature recurrence index. Fail-closed. Not a matcher."""

    def __init__(
        self,
        datasets_dir: Optional[Path] = None,
        *,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self._clock = clock
        self._mem: Dict[str, _Mem] = {}
        self._persist_path: Optional[Path] = None
        self._last_persist_ms = 0.0
        if datasets_dir is not None:
            self._persist_path = Path(datasets_dir) / PERSIST_NAME
            self._load()

    def observe(
        self,
        *,
        sequence_row: Mapping[str, Any],
        ts_ms: Optional[float] = None,
        underlying: str = "",
    ) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        row = snapshot_base(ts)
        und = str(underlying or sequence_row.get("underlying") or "").upper()
        emit = bool(sequence_row.get("emit"))
        tokens_json = str(sequence_row.get("tokens_json") or "[]")
        day_id = str(sequence_row.get("day_id") or "")
        utc_date = ""
        if "|" in day_id:
            utc_date = day_id.split("|", 1)[-1]
        if not utc_date:
            utc_date = utc_date_from_ms(ts)

        prior_exact = 0
        day_n = 0
        same_day = "SAME_DAY_SINGLE_OR_EMPTY"
        if emit:
            try:
                mem = self._mem.setdefault(und, _Mem())
                prior_exact = int(mem.sig_counts.get(tokens_json, 0))
                mem.sig_counts[tokens_json] = prior_exact + 1
                day_n = int(mem.day_counts.get(utc_date, 0)) + 1
                mem.day_counts[utc_date] = day_n
                # same_day_recurrence_status needs a sequence length, not labels.
                same_day = same_day_recurrence_status(range(day_n))
                self._maybe_persist(ts)
            except Exception as exc:
                logger.warning("V3.3 shadow_pattern_memory state failed und=%s: %s", und, exc)

        row.update({
            "module": "shadow_pattern_memory",
            "underlying": und,
            "symbol": sequence_row.get("symbol") or "",
            "day_id": day_id,
            "utc_date": utc_date,
            "emit": emit,
            "tokens_json": tokens_json,
            "obs_index": sequence_row.get("obs_index") or "",
            "prior_exact_count": prior_exact if emit else "",
            "same_day_n": day_n if emit else "",
            "same_day_recurrence_status": same_day if emit else "",
            "pattern_label": "",
            "pattern_label_status": PATTERN_LABEL_STATUS,
            "pattern_state": "",
            "similarity_status": SIMILARITY_STATUS,
            "tape_source": TAPE_SOURCE,
            "state_version": STATE_VERSION,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
        })
        return row

    def persist(self) -> None:
        path = self._persist_path
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "state_version": STATE_VERSION,
                "by_und": {
                    und: {"sig_counts": m.sig_counts, "day_counts": m.day_counts}
                    for und, m in self._mem.items()
                },
            }
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
            os.replace(str(tmp), str(path))
        except Exception as exc:
            logger.warning("V3.3 shadow_pattern_memory persist failed: %s", exc)

    def _maybe_persist(self, ts_ms: float) -> None:
        if self._persist_path is None:
            return
        if self._last_persist_ms and (ts_ms - self._last_persist_ms) < PERSIST_EVERY_MS:
            return
        self.persist()
        self._last_persist_ms = ts_ms

    def _load(self) -> None:
        path = self._persist_path
        if path is None or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.warning("V3.3 shadow_pattern_memory load failed: %s", exc)
            return
        by_und = raw.get("by_und") if isinstance(raw, dict) else None
        if not isinstance(by_und, dict):
            return
        for und, payload in by_und.items():
            if not isinstance(payload, dict):
                continue
            sigs = payload.get("sig_counts") or {}
            days = payload.get("day_counts") or {}
            if not isinstance(sigs, dict) or not isinstance(days, dict):
                continue
            self._mem[str(und).upper()] = _Mem(
                sig_counts={str(k): int(v) for k, v in sigs.items()},
                day_counts={str(k): int(v) for k, v in days.items()},
            )


def observe_pattern_memory(
    engine: ShadowPatternMemory,
    **kwargs: Any,
) -> Dict[str, Any]:
    try:
        return engine.observe(**kwargs)
    except Exception as exc:
        logger.warning("V3.3 shadow_pattern_memory observe failed: %s", exc)
        ts = float(kwargs.get("ts_ms") or now_ms())
        row = snapshot_base(ts)
        seq = kwargs.get("sequence_row") or {}
        row.update({
            "module": "shadow_pattern_memory",
            "underlying": str(kwargs.get("underlying") or seq.get("underlying") or ""),
            "pattern_label": "",
            "pattern_label_status": PATTERN_LABEL_STATUS,
            "similarity_status": SIMILARITY_STATUS,
            "decision_influence": DECISION_INFLUENCE,
            "fail_closed": True,
            "emit": False,
            "observe_error": type(exc).__name__,
        })
        return row
