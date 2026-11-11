"""
V3.3 Delta vs Deribit L1 mid lead/lag — diagnostic only.

Venue leader, lag milliseconds, short-window return divergence.
Per-leg fail-closed: Delta fields follow Delta L1; Deribit fields follow Deribit L1.
Leader / lag / divergence require both legs REAL. Combined PARTIAL if only one is fresh.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Callable, Deque, Dict, Optional, Tuple

from diagnostics.types import (
    EXCURSION_PCT,
    L1_STALE_MS,
    LEAD_MATCH_MS,
    SourceStatus,
    combine_l1_status,
    fail_closed,
    now_ms,
    snapshot_base,
)


class LeadLag:
    def __init__(
        self,
        *,
        clock: Optional[Callable[[], float]] = None,
        excursion_pct: float = EXCURSION_PCT,
        match_ms: float = LEAD_MATCH_MS,
        lookback_ms: float = 5_000.0,
    ) -> None:
        self._clock = clock
        self.excursion_pct = float(excursion_pct)
        self.match_ms = float(match_ms)
        self.lookback_ms = float(lookback_ms)
        self._delta: Deque[Tuple[float, float]] = deque()
        self._deribit: Deque[Tuple[float, float]] = deque()
        self.last_delta_ms = 0.0
        self.last_deribit_ms = 0.0
        self._leader = ""
        self._lag_ms: Optional[float] = None
        self._leader_ts = 0.0
        self._leader_dir = 0

    def _now(self) -> float:
        return now_ms(self._clock)

    def ingest_delta_mid(self, mid: float, ts_ms: Optional[float] = None) -> None:
        if mid <= 0:
            return
        ts = float(ts_ms if ts_ms is not None else self._now())
        self._delta.append((ts, float(mid)))
        self.last_delta_ms = ts
        self._expire(ts)
        self._maybe_cross("delta", ts, float(mid))

    def ingest_deribit_mid(self, mid: float, ts_ms: Optional[float] = None) -> None:
        if mid <= 0:
            return
        ts = float(ts_ms if ts_ms is not None else self._now())
        self._deribit.append((ts, float(mid)))
        self.last_deribit_ms = ts
        self._expire(ts)
        self._maybe_cross("deribit", ts, float(mid))

    def _expire(self, ts_ms: float) -> None:
        cutoff = ts_ms - max(self.lookback_ms, self.match_ms) - 1_000.0
        while self._delta and self._delta[0][0] < cutoff:
            self._delta.popleft()
        while self._deribit and self._deribit[0][0] < cutoff:
            self._deribit.popleft()

    def _ref(self, series: Deque[Tuple[float, float]], ts_ms: float) -> Optional[float]:
        target = ts_ms - self.lookback_ms
        ref = None
        for t, px in series:
            if t <= target:
                ref = px
            else:
                break
        if ref is None and series:
            ref = series[0][1]
        return ref

    def _maybe_cross(self, venue: str, ts_ms: float, mid: float) -> None:
        series = self._delta if venue == "delta" else self._deribit
        ref = self._ref(series, ts_ms)
        if ref is None or ref <= 0:
            return
        chg = (mid / ref - 1.0) * 100.0
        if abs(chg) < self.excursion_pct:
            return
        direction = 1 if chg > 0 else -1
        if self._leader and ts_ms - self._leader_ts <= self.match_ms:
            if venue != self._leader and direction == self._leader_dir and self._lag_ms is None:
                self._lag_ms = ts_ms - self._leader_ts
            return
        self._leader = venue
        self._leader_dir = direction
        self._leader_ts = ts_ms
        self._lag_ms = None

    def _ret(self, series: Deque[Tuple[float, float]], ts_ms: float, window_ms: float) -> Optional[float]:
        if not series:
            return None
        now_px = None
        for t, px in reversed(series):
            if t <= ts_ms:
                now_px = px
                break
        then_px = None
        target = ts_ms - window_ms
        for t, px in series:
            if t <= target:
                then_px = px
            else:
                break
        if now_px is None or then_px is None or then_px <= 0:
            return None
        return (now_px / then_px - 1.0) * 100.0

    def _leg_status(self, last_ms: float, ts_ms: float) -> SourceStatus:
        if last_ms <= 0:
            return SourceStatus.MISSING
        if ts_ms - last_ms > L1_STALE_MS:
            return SourceStatus.STALE
        return SourceStatus.REAL

    def snapshot(self, ts_ms: Optional[float] = None) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else self._now())
        self._expire(ts)
        st_d = self._leg_status(self.last_delta_ms, ts)
        st_r = self._leg_status(self.last_deribit_ms, ts)
        combined = combine_l1_status(st_d, st_r)
        d1 = self._ret(self._delta, ts, 1_000.0)
        r1 = self._ret(self._deribit, ts, 1_000.0)
        d5 = self._ret(self._delta, ts, 5_000.0)
        r5 = self._ret(self._deribit, ts, 5_000.0)
        lag_live = self._lag_ms
        if self._leader and ts - self._leader_ts > self.match_ms and lag_live is None:
            # Leader fired with no follower in the match window — still report leader.
            pass
        row = snapshot_base(ts)
        fresh = combined is SourceStatus.REAL
        row.update({
            "module": "lead_lag",
            "status": combined.value,
            "status_delta_l1": st_d.value,
            "status_deribit_l1": st_r.value,
            "delta_mid": fail_closed(st_d, round(self._delta[-1][1], 4) if self._delta else 0.0),
            "deribit_mid": fail_closed(st_r, round(self._deribit[-1][1], 4) if self._deribit else 0.0),
            "delta_age_ms": "" if self.last_delta_ms <= 0 else round(ts - self.last_delta_ms, 1),
            "deribit_age_ms": "" if self.last_deribit_ms <= 0 else round(ts - self.last_deribit_ms, 1),
            "leader": fail_closed(combined, self._leader or "NONE", "NONE"),
            "leader_dir": fail_closed(combined, self._leader_dir, 0),
            "lag_ms": fail_closed(combined, "" if lag_live is None else round(lag_live, 1), ""),
            "delta_ret_1s_pct": fail_closed(st_d, round(d1, 5) if d1 is not None else "", ""),
            "deribit_ret_1s_pct": fail_closed(st_r, round(r1, 5) if r1 is not None else "", ""),
            "delta_ret_5s_pct": fail_closed(st_d, round(d5, 5) if d5 is not None else "", ""),
            "deribit_ret_5s_pct": fail_closed(st_r, round(r5, 5) if r5 is not None else "", ""),
            "divergence_1s_pct": fail_closed(
                combined,
                round(d1 - r1, 5) if (d1 is not None and r1 is not None) else "",
                "",
            ),
            "divergence_5s_pct": fail_closed(
                combined,
                round(d5 - r5, 5) if (d5 is not None and r5 is not None) else "",
                "",
            ),
            "excursion_pct": self.excursion_pct,
            "fail_closed": not fresh,
        })
        return row
