"""Phase 7 — Label builder (pure reducer over the Phase 5 raw store).

A deterministic, side-effect-free reducer that consumes raw rows in `seq_global`
order and materializes forward price-path labels anchored at feature
availability times. It never opens or writes the raw store; it receives
already-decoded row dicts from LabelCapture.

Correctness contract (from the approved change-control review):
  * `seq_global` is lineage only; `event_ts_ms` is the alignment axis.
  * No future event contributes: anchor `t`'s forward window is `(t, t+h]`,
    and `t` is finalized only when the data watermark reaches
    `t + max_horizon + settle`.
  * No lookahead: grid anchors are the bucket RIGHT edge (a grid feature is
    only known at its right edge). Event-driven anchors are the event_ts.
  * Direction-free price-path facts (return/high/low) are stored first;
    directional MFE/MAE and BULL/BEAR are pure derived functions in
    label_manifest, never persisted here.
  * Gap / missing fail closed: silence is never flattened into a 0 return.
  * Deterministic: anchors are deduplicated by (underlying, label_ts_ms) and
    emitted in ascending (underlying, label_ts_ms, horizon_ms) order.
"""
from __future__ import annotations

import bisect
import json
from typing import Any, Dict, List, Optional, Tuple

from labels.label_manifest import (
    DELTA_PERP,
    DERIBIT_PERP,
    FINALIZE_DELAY_MS,
    GRID_FAST_MS,
    HORIZONS_MS,
    LABEL_VERSION,
    UNDERLYINGS,
)


def _bucket_anchor(ts: float, grid: int) -> float:
    """Right edge of the grid bucket containing `ts` (the availability time)."""
    return float((int(ts) // grid + 1) * grid)


def _ticker_metrics(p: Dict[str, Any]) -> Optional[float]:
    """Canonical mark = mid (bid+ask)/2, else mark/last/index. Same as Phase 6."""
    bid = float(p.get("bid") or 0.0)
    ask = float(p.get("ask") or 0.0)
    last = float(p.get("last") or 0.0)
    mark = float(p.get("mark_price") or 0.0)
    index = float(p.get("index_price") or 0.0)
    mid = (bid + ask) / 2.0 if bid > 0 and ask > 0 else (mark or last or index or 0.0)
    return mid if mid > 0 else None


class LabelBuilder:
    def __init__(self) -> None:
        self._watermark = 0.0
        self._last_seq = 0
        self._finalized_upto = 0.0
        self._states: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _new_state() -> Dict[str, Any]:
        return {
            "marks": [],       # list of dicts {ts, mid, seq, lag}, sorted by ts
            "gaps": [],        # list of (start_ts, end_ts) intervals
            "next_grid": None,  # next fast-grid right-edge anchor (float or None)
            "pending_ev": set(),  # pending event-driven anchor timestamps (floats)
        }

    # ── Row application ───────────────────────────────────────────────────────
    def _apply_row(self, row: Dict[str, Any], late: List[Dict[str, Any]]) -> None:
        underlying = row.get("underlying")
        if underlying not in UNDERLYINGS:
            return
        event_ts = float(row["event_ts_ms"] or 0.0)
        seq = int(row["seq_global"])
        self._watermark = max(self._watermark, event_ts, float(row.get("ingest_ts_ms") or 0.0))
        self._last_seq = max(self._last_seq, seq)

        st = self._states.setdefault(underlying, self._new_state())
        exchange = row["exchange"]
        channel = row["channel"]
        kind = row["kind"]
        symbol = row["symbol"]

        # 1) Mark series: Delta canonical ticker only.
        if exchange == "delta" and channel == "ticker" and symbol == DELTA_PERP.get(underlying):
            if kind == "gap":
                dur = self._gap_duration(row)
                st["gaps"].append((event_ts - dur, event_ts))
                return
            payload = json.loads(row["payload"]) if isinstance(row["payload"], str) else (row["payload"] or {})
            mid = _ticker_metrics(payload)
            if mid is None:
                return
            if event_ts <= self._finalized_upto:
                late.append(self._late_mark(underlying, event_ts, seq, row))
                return
            st["marks"].append({"ts": event_ts, "mid": mid, "seq": seq, "lag": row.get("src_lag_ms")})
            if st["next_grid"] is None:
                st["next_grid"] = _bucket_anchor(event_ts, GRID_FAST_MS)
            return

        # 2) Event-driven anchors: funding / OI on canonical perp symbols.
        is_delta_ev = (exchange == "delta" and channel in ("funding", "oi")
                       and symbol == DELTA_PERP.get(underlying))
        is_deribit_ev = (exchange == "deribit" and channel in ("funding", "oi")
                         and symbol == DERIBIT_PERP.get(underlying))
        if (is_delta_ev or is_deribit_ev) and event_ts > self._finalized_upto:
            st["pending_ev"].add(event_ts)

    @staticmethod
    def _gap_duration(row: Dict[str, Any]) -> float:
        payload = row.get("payload") or {}
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except Exception:
                payload = {}
        dur = float(payload.get("duration_ms") or 0.0)
        return dur if dur > 0 else 10_000.0  # conservative default (ticker TTL)

    @staticmethod
    def _late_mark(underlying: str, event_ts: float, seq: int, row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "seq_global": int(seq),
            "underlying": underlying,
            "label_ts_ms": float(event_ts),
            "event_ts_ms": float(event_ts),
            "payload": json.dumps(
                {"exchange": row["exchange"], "channel": row["channel"], "raw": row["payload"]},
                sort_keys=True,
            ),
        }

    # ── Emission ──────────────────────────────────────────────────────────────
    def _emit_anchors_upto(
        self,
        st: Dict[str, Any],
        underlying: str,
        finalize_upto: float,
        out_anchor: List[Dict[str, Any]],
        out_horizon: List[Dict[str, Any]],
    ) -> None:
        # Grid anchors: every fast-grid right edge from next_grid up to the boundary.
        grid: List[float] = []
        if st["next_grid"] is not None:
            g = st["next_grid"]
            while g <= finalize_upto:
                grid.append(g)
                g += GRID_FAST_MS
            st["next_grid"] = g

        # Event-driven anchors: dedupe by (underlying, label_ts_ms) via set union.
        ev = sorted(e for e in st["pending_ev"] if e <= finalize_upto)
        for e in ev:
            st["pending_ev"].discard(e)

        anchors = sorted(set(grid) | set(ev))
        for t in anchors:
            self._emit_anchor(st, underlying, t, out_anchor, out_horizon)

        self._prune(st, finalize_upto)

    def _emit_anchor(
        self,
        st: Dict[str, Any],
        underlying: str,
        t: float,
        out_anchor: List[Dict[str, Any]],
        out_horizon: List[Dict[str, Any]],
    ) -> None:
        marks = st["marks"]
        ts = [m["ts"] for m in marks]
        i = bisect.bisect_right(ts, t)  # first index with ts > t
        entry = marks[i - 1] if i > 0 else None

        anchor_gap = self._gap_covers(st["gaps"], t)

        if entry is None:
            anchor_status = "MISSING"
        elif anchor_gap:
            anchor_status = "GAP"
        else:
            anchor_status = "OK"

        out_anchor.append({
            "label_version": LABEL_VERSION,
            "underlying": underlying,
            "label_ts_ms": float(t),
            "entry_price": entry["mid"] if entry else None,
            "entry_seq_global": entry["seq"] if entry else None,
            "entry_src_lag_ms": entry["lag"] if entry else None,
            "anchor_status": anchor_status,
        })

        for h in HORIZONS_MS:
            self._emit_horizon(st, underlying, t, h, i, entry, out_horizon)

    def _emit_horizon(
        self,
        st: Dict[str, Any],
        underlying: str,
        t: float,
        h: int,
        i: int,
        entry: Optional[Dict[str, Any]],
        out_horizon: List[Dict[str, Any]],
    ) -> None:
        marks = st["marks"]
        ts = [m["ts"] for m in marks]
        t_end = t + h
        j = bisect.bisect_right(ts, t_end)  # first index with ts > t+h
        window = marks[i:j]                 # marks with t < ts <= t+h

        base = {
            "label_version": LABEL_VERSION,
            "underlying": underlying,
            "label_ts_ms": float(t),
            "horizon_ms": int(h),
            "n_samples": len(window),
            "last_price_ts_ms": window[-1]["ts"] if window else None,
        }

        if entry is None:
            out_horizon.append({**base, "return_bps": None, "high_bps": None, "low_bps": None,
                                "status": "MISSING", "reason": "NO_ENTRY"})
            return
        if not window:
            out_horizon.append({**base, "return_bps": None, "high_bps": None, "low_bps": None,
                                "status": "MISSING", "reason": "EMPTY_WINDOW"})
            return
        if self._gap_overlaps(st["gaps"], t, t_end):
            out_horizon.append({**base, "return_bps": None, "high_bps": None, "low_bps": None,
                                "status": "GAP", "reason": "GAP"})
            return

        e = entry["mid"]
        last = window[-1]["mid"]
        high = max(m["mid"] for m in window)
        low = min(m["mid"] for m in window)
        out_horizon.append({
            **base,
            "return_bps": (last - e) / e * 1e4,
            "high_bps": (high - e) / e * 1e4,
            "low_bps": (low - e) / e * 1e4,
            "status": "OK",
            "reason": "",
        })

    @staticmethod
    def _gap_covers(gaps: List[Tuple[float, float]], t: float) -> bool:
        return any(gs <= t <= ge for gs, ge in gaps)

    @staticmethod
    def _gap_overlaps(gaps: List[Tuple[float, float]], t0: float, t1: float) -> bool:
        # Window is (t0, t1]; overlap iff some gap touches (t0, t1].
        return any(gs <= t1 and ge > t0 for gs, ge in gaps)

    @staticmethod
    def _prune(st: Dict[str, Any], finalize_upto: float) -> None:
        marks = st["marks"]
        ts = [m["ts"] for m in marks]
        i = bisect.bisect_right(ts, finalize_upto)
        keep_from = max(0, i - 1)  # retain last mark <= boundary as entry candidate
        st["marks"] = marks[keep_from:]
        st["gaps"] = [g for g in st["gaps"] if g[1] > finalize_upto]

    # ── Public API ────────────────────────────────────────────────────────────
    def consume(
        self,
        rows: List[Dict[str, Any]],
        flush_ts: Optional[float] = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Consume raw rows (sorted by seq_global) -> (anchors, horizons, late).

        Anchors are finalized only up to the DATA watermark minus the frozen
        `max_horizon + settle` delay, so a label is never available before its
        full forward window has elapsed and settled.
        """
        late: List[Dict[str, Any]] = []
        for r in rows:
            self._apply_row(r, late)
        if flush_ts is not None:
            self._watermark = max(self._watermark, flush_ts)

        out_anchor: List[Dict[str, Any]] = []
        out_horizon: List[Dict[str, Any]] = []
        finalize_upto = self._watermark - FINALIZE_DELAY_MS
        if finalize_upto > self._finalized_upto:
            for underlying, st in self._states.items():
                self._emit_anchors_upto(st, underlying, finalize_upto, out_anchor, out_horizon)
            self._finalized_upto = finalize_upto
        return out_anchor, out_horizon, late

    def watermark(self) -> float:
        """Max event_ts_ms consumed so far (data watermark, NOT wall clock)."""
        return self._watermark

    def last_seq(self) -> int:
        return self._last_seq
