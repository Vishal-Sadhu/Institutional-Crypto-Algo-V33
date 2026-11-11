"""
V3.3 shadow signal engine — diagnostic only.

Independent bull / bear pressure from Tape, L2, and Lead/Lag.
Never imports the V3.2 scorer, router, risk manager, or kill switch.
Never sizes or places orders.

The engine is stateful per direction. Each direction advances through a
staged ladder (NEUTRAL -> WATCH -> CANDIDATE -> CONFIRMED) driven by the
number of *independent, fresh* families voting that direction and the
strength of that evidence. Promotion is gated by sustained evidence
(debounce); demotion is gated by hysteresis (must lose the condition for
several ticks). A confirmed direction is emitted as a single event that is
not re-fired every snapshot: it is deduplicated until the direction degrades
to NEUTRAL/WATCH or the event expires and a cooldown elapses.

A quiet-market regime gate (rolling realized volatility of the BTC mid)
suppresses CANDIDATE/CONFIRMED when the tape is flat. This is diagnostic
gating only and does not alter any V3.2 threshold.
"""
from __future__ import annotations

import math
from collections import deque
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from diagnostics.types import (
    SourceStatus,
    now_ms,
    snapshot_base,
)

# Diagnostic thresholds only. Independent of frozen V3.2 score/gates.
TAPE_BUY_RATIO = 0.58
TAPE_SELL_RATIO = 0.58
IMBALANCE_WATCH = 0.12
DEPLETION_WATCH = 0.08
REPLENISH_WATCH = 0.05

FAMILY_POINTS = 30.0
LARGE_PRINT_POINTS = 10.0
ACCEL_POINTS = 10.0
IMBALANCE_POINTS = 10.0

# Single-family "strengthening pressure" that can promote WATCH -> CANDIDATE.
# CONFIRMED is reached by sustained multi-family evidence, NOT by pressure
# bands, so the old unreachable 45..65 pressure window no longer gates state.
CANDIDATE_PRESSURE = 45.0

L2_LIQ_FLOOR_USD = 25_000.0

# Staged state machine (snapshot cadence ~200ms).
WATCH_SUSTAIN_TICKS = 2      # one family must persist ~0.4s to reach WATCH
CANDIDATE_SUSTAIN_TICKS = 4  # second-family onset / strong single ~0.8s -> CANDIDATE
CONFIRM_SUSTAIN_TICKS = 6    # two families persist ~1.2s -> CONFIRMED
FALL_TICKS = 3               # hysteresis: condition lost ~0.6s before demotion

# Event lifecycle.
CONFIRM_EVENT_MAX_MS = 30_000.0   # a confirmed event expires after 30s
CONFIRM_COOLDOWN_MS = 10_000.0    # re-arm cooldown after an event closes

# Quiet-market regime gate (diagnostic only).
RV_WINDOW_S = 300.0              # rolling realized-vol lookback (5 min)
QUIET_RV_BPS = 1.5               # std of log returns (bps) below this -> QUIET

_STAGE_NAMES = {0: "NEUTRAL", 1: "WATCH", 2: "CANDIDATE", 3: "CONFIRMED"}


def _f(row: Dict[str, Any], key: str, default: float = 0.0) -> float:
    val = row.get(key, "")
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _status(row: Dict[str, Any], key: str) -> str:
    return str(row.get(key) or "MISSING")


def _is_real(*statuses: str) -> bool:
    return all(s == SourceStatus.REAL.value for s in statuses)


class _Direction:
    """Stateful staged state machine for one direction (bull or bear)."""

    NEUTRAL, WATCH, CANDIDATE, CONFIRMED = 0, 1, 2, 3

    def __init__(
        self,
        *,
        watch_ticks: int,
        cand_ticks: int,
        confirm_ticks: int,
        fall_ticks: int,
        event_max_ms: float,
        cooldown_ms: float,
    ) -> None:
        self.stage = 0
        self.rise = 0
        self.fall = 0
        self.event_open = False
        self.event_id = 0
        self.event_start_ms = 0.0
        self.event_last_ms = 0.0
        self.event_entry_price = 0.0
        self.emit_event_new = False
        self.watch_ticks = watch_ticks
        self.cand_ticks = cand_ticks
        self.confirm_ticks = confirm_ticks
        self.fall_ticks = fall_ticks
        self.event_max_ms = event_max_ms
        self.cooldown_ms = cooldown_ms
        self.cooldown_until_ms = 0.0

    @staticmethod
    def _hold(stage: int, n: int, p: float) -> bool:
        """Instantaneous hold condition for a stage (monotonic in stage)."""
        if stage == 0:  # NEUTRAL: trivially held (resting state)
            return True
        if stage == 1:  # WATCH
            return n >= 1
        if stage == 2:  # CANDIDATE: second-family onset OR strong single family
            return n >= 2 or (n == 1 and p >= CANDIDATE_PRESSURE)
        if stage == 3:  # CONFIRMED: two independent families
            return n >= 2
        return False

    @property
    def stage_name(self) -> str:
        return _STAGE_NAMES[self.stage]

    @property
    def is_confirmed(self) -> bool:
        return self.stage == 3

    def freeze(self) -> None:
        """During an opposite-side conflict, hold this direction's stage."""
        self.rise = 0

    def note_tick(self, n: int, p: float, ts_ms: float, mid: float, quiet: bool) -> None:
        self.emit_event_new = False
        max_stage = 1 if quiet else 3

        # Quiet-market regime cap: demote anything above WATCH and close events.
        if self.stage > max_stage:
            self.stage = max_stage
            self.rise = 0
            self.fall = 0
            if max_stage <= 1:
                self.event_open = False

        allow_confirm = ts_ms >= self.cooldown_until_ms

        cur_hold = self._hold(self.stage, n, p)
        nxt = self.stage + 1
        next_hold = nxt <= max_stage and nxt <= 3 and self._hold(nxt, n, p)
        if nxt == 3 and not allow_confirm:
            next_hold = False

        if cur_hold:
            self.fall = 0
        else:
            self.fall += 1

        if next_hold:
            self.rise += 1
        else:
            self.rise = 0

        # Demotion (hysteresis): drop to the highest stage still held.
        if self.fall >= self.fall_ticks and not cur_hold:
            new_stage = 0
            for s in range(self.stage - 1, 0, -1):
                if self._hold(s, n, p):
                    new_stage = s
                    break
            self.stage = new_stage
            self.rise = 0
            self.fall = 0
            if new_stage <= 1:
                self.event_open = False

        # Promotion (one stage at a time).
        rise_need = {1: self.watch_ticks, 2: self.cand_ticks, 3: self.confirm_ticks}
        if cur_hold and next_hold and self.rise >= rise_need.get(nxt, self.confirm_ticks):
            self.stage = nxt
            self.rise = 0
            self.fall = 0

        # Confirmed event lifecycle.
        if self.stage == 3:
            if not self.event_open:
                self.event_id += 1
                self.event_open = True
                self.event_start_ms = ts_ms
                self.event_entry_price = mid
                self.emit_event_new = True
            self.event_last_ms = ts_ms
            # Confirmation expiry: bound how long a single event can persist.
            if (ts_ms - self.event_start_ms) >= self.event_max_ms:
                self.event_open = False
                self.cooldown_until_ms = ts_ms + self.cooldown_ms
                self.stage = 2
                self.rise = 0
        elif self.stage <= 1:
            # Re-arm: degradation to NEUTRAL/WATCH closes the event.
            self.event_open = False


class ShadowSignal:
    def __init__(
        self,
        *,
        clock: Optional[Callable[[], float]] = None,
        watch_ticks: int = WATCH_SUSTAIN_TICKS,
        cand_ticks: int = CANDIDATE_SUSTAIN_TICKS,
        confirm_ticks: int = CONFIRM_SUSTAIN_TICKS,
        fall_ticks: int = FALL_TICKS,
        event_max_ms: float = CONFIRM_EVENT_MAX_MS,
        cooldown_ms: float = CONFIRM_COOLDOWN_MS,
        rv_window_s: float = RV_WINDOW_S,
        quiet_rv_bps: float = QUIET_RV_BPS,
    ) -> None:
        self._clock = clock
        self._prev_signed_1s: Optional[float] = None
        self._prev_ts_ms: Optional[float] = None
        self._bull = _Direction(
            watch_ticks=watch_ticks,
            cand_ticks=cand_ticks,
            confirm_ticks=confirm_ticks,
            fall_ticks=fall_ticks,
            event_max_ms=event_max_ms,
            cooldown_ms=cooldown_ms,
        )
        self._bear = _Direction(
            watch_ticks=watch_ticks,
            cand_ticks=cand_ticks,
            confirm_ticks=confirm_ticks,
            fall_ticks=fall_ticks,
            event_max_ms=event_max_ms,
            cooldown_ms=cooldown_ms,
        )
        self.rv_window_s = rv_window_s
        self.quiet_rv_bps = quiet_rv_bps
        self._price_history: deque = deque()
        self.regime_quiet = False
        self.regime_rv_bps = 0.0

    # ------------------------------------------------------------------ regime
    def seed_prices(self, prices: Sequence[float], ts_start_ms: float = 0.0, step_ms: float = 200.0) -> None:
        """Pre-seed the rolling price history (used by tests to set a regime)."""
        self._price_history.clear()
        t = ts_start_ms
        for p in prices:
            if p > 0:
                self._price_history.append((t, float(p)))
            t += step_ms
        self._recompute_regime(ts_start_ms + (len(prices) - 1) * step_ms)

    def _recompute_regime(self, ts_ms: float) -> None:
        window_ms = self.rv_window_s * 1000.0
        while self._price_history and (ts_ms - self._price_history[0][0]) > window_ms:
            self._price_history.popleft()
        mids = [m for _, m in self._price_history]
        if len(mids) < 8:
            self.regime_quiet = False
            self.regime_rv_bps = 0.0
            return
        rets = [math.log(mids[i] / mids[i - 1]) for i in range(1, len(mids))]
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        self.regime_rv_bps = math.sqrt(var) * 10_000.0
        self.regime_quiet = self.regime_rv_bps < self.quiet_rv_bps

    def _update_regime(self, ts_ms: float, mid: float) -> None:
        if mid is None or mid <= 0:
            return
        self._price_history.append((ts_ms, mid))
        self._recompute_regime(ts_ms)

    # ------------------------------------------------------------------ votes
    @staticmethod
    def _family_votes(
        tape: Dict[str, Any],
        l2: Dict[str, Any],
        lead: Dict[str, Any],
        tape_fresh: bool,
        l2_fresh: bool,
        lead_fresh: bool,
        signed_1s: float,
        signed_5s: float,
        buy_1s: float,
        sell_1s: float,
        accel: float,
        imb: float,
        bid_dep: float,
        ask_dep: float,
        bid_rep: float,
        ask_rep: float,
        l2_liquid: bool,
        leader: str,
        leader_dir: int,
    ) -> Tuple[int, int, List[str], List[str]]:
        tape_vote = 0
        tape_reasons: List[str] = []
        if tape_fresh:
            if signed_1s > 0 and signed_5s > 0 and buy_1s >= TAPE_BUY_RATIO and accel >= 0:
                tape_vote = 1
                tape_reasons.append("tape_buy")
            elif signed_1s < 0 and signed_5s < 0 and sell_1s >= TAPE_SELL_RATIO and accel <= 0:
                tape_vote = -1
                tape_reasons.append("tape_sell")

        l2_vote = 0
        l2_reasons: List[str] = []
        if l2_liquid:
            if imb >= IMBALANCE_WATCH and (ask_dep >= DEPLETION_WATCH or bid_rep >= REPLENISH_WATCH):
                l2_vote = 1
                l2_reasons.append("l2_bid_support")
            elif imb <= -IMBALANCE_WATCH and (bid_dep >= DEPLETION_WATCH or ask_rep >= REPLENISH_WATCH):
                l2_vote = -1
                l2_reasons.append("l2_ask_pressure")

        lead_vote = 0
        lead_reasons: List[str] = []
        if lead_fresh and leader in ("delta", "deribit") and leader_dir != 0:
            lead_vote = 1 if leader_dir > 0 else -1
            lead_reasons.append(f"lead_{leader}_{'up' if leader_dir > 0 else 'down'}")

        return tape_vote, l2_vote, lead_vote, tape_reasons, l2_reasons, lead_reasons

    # ------------------------------------------------------------------ main
    def evaluate(
        self,
        tape: Dict[str, Any],
        l2: Dict[str, Any],
        lead: Dict[str, Any],
        ts_ms: Optional[float] = None,
    ) -> Dict[str, Any]:
        ts = float(ts_ms if ts_ms is not None else now_ms(self._clock))
        tape_1s = _status(tape, "status_1s")
        tape_5s = _status(tape, "status_5s")
        l2_st = _status(l2, "status")
        lead_st = _status(lead, "status")

        tape_fresh = _is_real(tape_1s) and _is_real(tape_5s)
        l2_fresh = _is_real(l2_st)
        lead_fresh = _is_real(lead_st)
        critical_fresh = tape_fresh or l2_fresh

        signed_1s = _f(tape, "signed_notional_1s") if tape_fresh else 0.0
        signed_5s = _f(tape, "signed_notional_5s") if tape_fresh else 0.0
        buy_1s = _f(tape, "aggressor_buy_ratio_1s") if tape_fresh else 0.0
        sell_1s = _f(tape, "aggressor_sell_ratio_1s") if tape_fresh else 0.0
        large_1s = _f(tape, "large_print_count_1s") if tape_fresh else 0.0
        large_5s = _f(tape, "large_print_count_5s") if tape_fresh else 0.0
        pace_5s = signed_5s / 5.0
        accel = signed_1s - pace_5s if tape_fresh else 0.0
        if tape_fresh and self._prev_signed_1s is not None and self._prev_ts_ms is not None:
            dt = max(0.0, ts - self._prev_ts_ms)
            if 50.0 <= dt <= 2_000.0:
                accel = 0.5 * accel + 0.5 * (signed_1s - self._prev_signed_1s)
        if tape_fresh:
            self._prev_signed_1s = signed_1s
            self._prev_ts_ms = ts

        imb = _f(l2, "imbalance_0p3pct") if l2_fresh else 0.0
        bid_dep = _f(l2, "bid_depletion_0p3pct") if l2_fresh else 0.0
        ask_dep = _f(l2, "ask_depletion_0p3pct") if l2_fresh else 0.0
        bid_rep = max(0.0, -bid_dep)
        ask_rep = max(0.0, -ask_dep)
        bid_liq = _f(l2, "bid_notional_0p3pct") if l2_fresh else 0.0
        ask_liq = _f(l2, "ask_notional_0p3pct") if l2_fresh else 0.0
        l2_liquid = l2_fresh and (bid_liq + ask_liq) >= L2_LIQ_FLOOR_USD

        leader = str(lead.get("leader") or "NONE") if lead_fresh else "NONE"
        leader_dir = int(_f(lead, "leader_dir")) if lead_fresh else 0

        mid = _f(l2, "mid") if l2_fresh else 0.0
        if mid <= 0:
            mid = _f(lead, "delta_mid") if _status(lead, "status_delta_l1") == "REAL" else 0.0

        # ------------------------------------------------------------------ fail closed
        if not critical_fresh:
            # Immediate fail-closed: hard reset both directions and close events.
            self._bull.stage = 0
            self._bear.stage = 0
            self._bull.rise = 0
            self._bear.rise = 0
            self._bull.fall = 0
            self._bear.fall = 0
            self._bull.event_open = False
            self._bear.event_open = False
            return self._compose(
                ts=ts, mid=mid, tape=tape, l2=l2, lead=lead,
                tape_fresh=tape_fresh, l2_fresh=l2_fresh, lead_fresh=lead_fresh,
                signed_1s=signed_1s, signed_5s=signed_5s, buy_1s=buy_1s, sell_1s=sell_1s,
                accel=accel, large_1s=large_1s, large_5s=large_5s,
                imb=imb, bid_dep=bid_dep, ask_dep=ask_dep, bid_rep=bid_rep, ask_rep=ask_rep,
                leader=leader, leader_dir=leader_dir, lag_ms=lead.get("lag_ms", "") if lead_fresh else "",
                bull_fams=[], bear_fams=[], bull_p=0.0, bear_p=0.0,
                state="STALE", reasons=["critical_tape_and_l2_not_real"],
                l2_liquid=l2_liquid, event_id="", event_new=False,
            )

        # ------------------------------------------------------------------ regime
        self._update_regime(ts, mid)
        quiet = self.regime_quiet

        # ------------------------------------------------------------------ votes
        (tape_vote, l2_vote, lead_vote,
         tape_reasons, l2_reasons, lead_reasons) = self._family_votes(
            tape, l2, lead, tape_fresh, l2_fresh, lead_fresh,
            signed_1s, signed_5s, buy_1s, sell_1s, accel,
            imb, bid_dep, ask_dep, bid_rep, ask_rep, l2_liquid,
            leader, leader_dir,
        )

        votes = (("tape", tape_vote), ("l2", l2_vote), ("lead", lead_vote))
        bull_fams = [n for n, v in votes if v > 0]
        bear_fams = [n for n, v in votes if v < 0]

        bull_p = 0.0
        bear_p = 0.0
        if bull_fams:
            bull_p += FAMILY_POINTS * len(bull_fams)
            if large_1s > 0 or large_5s > 0:
                bull_p += LARGE_PRINT_POINTS
            if accel > 0:
                bull_p += ACCEL_POINTS
            if imb >= IMBALANCE_WATCH:
                bull_p += IMBALANCE_POINTS
        if bear_fams:
            bear_p += FAMILY_POINTS * len(bear_fams)
            if large_1s > 0 or large_5s > 0:
                bear_p += LARGE_PRINT_POINTS
            if accel < 0:
                bear_p += ACCEL_POINTS
            if imb <= -IMBALANCE_WATCH:
                bear_p += IMBALANCE_POINTS
        bull_p = min(100.0, bull_p)
        bear_p = min(100.0, bear_p)

        conflict = bool(bull_fams) and bool(bear_fams)

        # ------------------------------------------------------------------ state machine
        if conflict:
            # Opposite-side conflict: hold both directions (no escalation).
            self._bull.freeze()
            self._bear.freeze()
        else:
            self._bull.note_tick(len(bull_fams), bull_p, ts, mid, quiet)
            self._bear.note_tick(len(bear_fams), bear_p, ts, mid, quiet)

        # ------------------------------------------------------------------ derive state
        if conflict:
            state = "CONFLICT"
        elif self._bull.is_confirmed and not self._bear.is_confirmed:
            state = "BULL_CONFIRMED"
        elif self._bear.is_confirmed and not self._bull.is_confirmed:
            state = "BEAR_CONFIRMED"
        elif self._bull.stage == 2:
            state = "BULL_CANDIDATE"
        elif self._bear.stage == 2:
            state = "BEAR_CANDIDATE"
        elif self._bull.stage == 1:
            state = "WATCH_BULL"
        elif self._bear.stage == 1:
            state = "WATCH_BEAR"
        else:
            state = "NEUTRAL"

        reasons = list(tape_reasons) + list(l2_reasons) + list(lead_reasons)
        if conflict:
            reasons.append("opposing_families")
        if not reasons:
            reasons.append("no_directional_family")

        # Event identity for the active confirmed direction (if any).
        event_id = ""
        event_new = False
        event_age_ms = 0.0
        event_entry_price = ""
        active = None
        if state == "BULL_CONFIRMED":
            active = self._bull
        elif state == "BEAR_CONFIRMED":
            active = self._bear
        if active is not None and active.event_open:
            event_id = f"{'BULL' if active is self._bull else 'BEAR'}-{active.event_id}"
            event_new = active.emit_event_new
            event_age_ms = max(0.0, ts - active.event_start_ms)
            event_entry_price = "" if active.event_entry_price <= 0 else round(active.event_entry_price, 4)
        if quiet:
            reasons.append("quiet_regime")
        if event_new:
            reasons.append("new_confirm_event")

        return self._compose(
            ts=ts, mid=mid, tape=tape, l2=l2, lead=lead,
            tape_fresh=tape_fresh, l2_fresh=l2_fresh, lead_fresh=lead_fresh,
            signed_1s=signed_1s, signed_5s=signed_5s, buy_1s=buy_1s, sell_1s=sell_1s,
            accel=accel, large_1s=large_1s, large_5s=large_5s,
            imb=imb, bid_dep=bid_dep, ask_dep=ask_dep, bid_rep=bid_rep, ask_rep=ask_rep,
            leader=leader, leader_dir=leader_dir, lag_ms=lead.get("lag_ms", "") if lead_fresh else "",
            bull_fams=bull_fams, bear_fams=bear_fams, bull_p=bull_p, bear_p=bear_p,
            state=state, reasons=reasons, l2_liquid=l2_liquid,
            event_id=event_id, event_new=event_new, event_age_ms=event_age_ms,
            event_entry_price=event_entry_price,
        )

    # ------------------------------------------------------------------ compose
    def _compose(
        self,
        *,
        ts: float,
        mid: float,
        tape: Dict[str, Any],
        l2: Dict[str, Any],
        lead: Dict[str, Any],
        tape_fresh: bool,
        l2_fresh: bool,
        lead_fresh: bool,
        signed_1s: float,
        signed_5s: float,
        buy_1s: float,
        sell_1s: float,
        accel: float,
        large_1s: float,
        large_5s: float,
        imb: float,
        bid_dep: float,
        ask_dep: float,
        bid_rep: float,
        ask_rep: float,
        leader: str,
        leader_dir: int,
        lag_ms: Any,
        bull_fams: List[str],
        bear_fams: List[str],
        bull_p: float,
        bear_p: float,
        state: str,
        reasons: List[str],
        l2_liquid: bool,
        event_id: str,
        event_new: bool,
        event_age_ms: float = 0.0,
        event_entry_price: Any = "",
    ) -> Dict[str, Any]:
        freshness = "REAL" if (tape_fresh or l2_fresh) else (
            "STALE" if (tape.get("status_1s") == "STALE" or l2.get("status") == "STALE") else "MISSING"
        )
        row = snapshot_base(ts)
        row.update({
            "module": "shadow_signal",
            "btc_price": "" if mid <= 0 else round(mid, 4),
            "signed_notional_1s": round(signed_1s, 2),
            "signed_notional_5s": round(signed_5s, 2),
            "aggressor_buy_ratio_1s": round(buy_1s, 4),
            "aggressor_sell_ratio_1s": round(sell_1s, 4),
            "tape_accel_1s": round(accel, 2),
            "large_print_count_1s": int(large_1s),
            "large_print_count_5s": int(large_5s),
            "imbalance_0p3pct": round(imb, 4),
            "bid_depletion_0p3pct": round(bid_dep, 4),
            "ask_depletion_0p3pct": round(ask_dep, 4),
            "bid_replenish_0p3pct": round(bid_rep, 4),
            "ask_replenish_0p3pct": round(ask_rep, 4),
            "leader": leader,
            "leader_dir": leader_dir,
            "lag_ms": lag_ms,
            "bull_pressure": round(bull_p, 1),
            "bear_pressure": round(bear_p, 1),
            "state": state,
            "freshness": freshness,
            "tape_status_1s": tape.get("status_1s", "MISSING"),
            "tape_status_5s": tape.get("status_5s", "MISSING"),
            "l2_status": l2.get("status", "MISSING"),
            "lead_status": lead.get("status", "MISSING"),
            "families_bull": ",".join(bull_fams),
            "families_bear": ",".join(bear_fams),
            "reason": "|".join(reasons),
            "fail_closed": not (tape_fresh or l2_fresh) or state == "STALE",
            "l2_liquidity_ok": l2_liquid,
            "bull_stage": self._bull.stage_name,
            "bear_stage": self._bear.stage_name,
            "regime": "QUIET" if self.regime_quiet else "NORMAL",
            "regime_rv_bps": round(self.regime_rv_bps, 4),
            "event_id": event_id,
            "event_new": event_new,
            "event_age_ms": round(event_age_ms, 0),
            "event_entry_price": event_entry_price,
            "places_orders": False,
            "diagnostic_only": True,
        })
        return row
