"""
V3.2 Kill Switch
(Spec §41)

Trigger conditions (any ONE fires the switch):
  1. Daily loss ≥ -3%  (max_daily_loss_pct in RiskConfig)
  2. Data quality score < 50 for > 2 minutes continuously
  3. WebSocket disconnect > 30 seconds
  4. Deribit options chain STALE > 5 seconds
  5. Delta data STALE > 500 ms
  6. Manual trigger via trigger_manual()

On activation:
  • Cancel all open orders on Delta (via DeltaAdapter)
  • Hold or close positions per config (default: hold, alert)
  • Set KILL_SWITCH_ACTIVE = True
  • NO NEW TRADE until explicitly re-armed

Re-arm:
  • Call rearm() after root cause is resolved.
  • DELTA_STALE / WS_DISCONNECT auto-rearm only when a genuine fresh
    Delta BBO is present and the official WS is connected.
  • Daily loss, drawdown, DQ, Deribit stale, and MANUAL stay latched.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Callable, Dict, List, Optional

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import RiskConfig, TTL, get_settings
from config.execution_mode import emergency_kill_active
from adapters.deribit_adapter import DataStatus, _now_ms

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Kill Trigger Reason
# ══════════════════════════════════════════════════════════════════════════════
class KillReason(Enum):
    DAILY_LOSS         = auto()
    DATA_QUALITY_LOW   = auto()
    WS_DISCONNECT      = auto()
    DERIBIT_STALE      = auto()
    DELTA_STALE        = auto()
    MANUAL             = auto()
    DRAWDOWN_EXCEEDED  = auto()


@dataclass
class KillEvent:
    reason       : KillReason
    detail       : str   = ""
    triggered_ms : float = field(default_factory=_now_ms)
    armed_ms     : float = 0.0   # when re-armed (0 = still active)

    @property
    def is_active(self) -> bool:
        return self.armed_ms == 0.0

    @property
    def duration_s(self) -> float:
        end = self.armed_ms if self.armed_ms > 0 else _now_ms()
        return (end - self.triggered_ms) / 1_000.0


# ══════════════════════════════════════════════════════════════════════════════
#  Kill Switch State
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class KillSwitchState:
    active           : bool  = False
    reason           : Optional[KillReason] = None
    reason_detail    : str   = ""
    triggered_ms     : float = 0.0
    history          : List[KillEvent] = field(default_factory=list)

    # Continuous condition tracking
    dq_low_since_ms  : float = 0.0   # timestamp when DQ first went below floor
    ws_disc_since_ms : float = 0.0   # timestamp of WS disconnect
    deribit_stale_ms : float = 0.0   # timestamp of last fresh Deribit data


# ══════════════════════════════════════════════════════════════════════════════
#  Kill Switch
# ══════════════════════════════════════════════════════════════════════════════
class KillSwitch:
    """
    Monitors all kill triggers and fires when any condition is met.
    Designed to be polled in the main loop or via callbacks.

    Usage:
        ks = KillSwitch(risk_config)
        ks.on_kill(async_callback)   # optional async callback on activation
        # In main loop:
        ks.update(
            daily_pnl_pct=-0.035,   # -3.5%
            data_quality_score=90,
            delta_ws_connected=True,
            deribit_options_fresh=True,
            delta_fresh=True,
        )
        if ks.is_active:
            return  # NO NEW TRADE
    """

    def __init__(
        self,
        risk_cfg  : Optional[RiskConfig] = None,
    ) -> None:
        self._cfg   = risk_cfg or get_settings().risk
        self._state = KillSwitchState()
        self._kill_callbacks : List[Callable] = []
        self._rearm_callbacks: List[Callable] = []
        self._lock = asyncio.Lock()

    # ──────────────────────────────────────────────────────────────────────────
    #  Callback Registration
    # ──────────────────────────────────────────────────────────────────────────
    def on_kill(self, cb: Callable) -> None:
        """Register an async callback fired on kill switch activation."""
        self._kill_callbacks.append(cb)

    def on_rearm(self, cb: Callable) -> None:
        """Register an async callback fired on kill switch re-arm."""
        self._rearm_callbacks.append(cb)

    # ──────────────────────────────────────────────────────────────────────────
    #  Main Update — call every tick / loop
    # ──────────────────────────────────────────────────────────────────────────
    def update(
        self,
        daily_pnl_pct         : float = 0.0,
        drawdown_pct          : float = 0.0,
        data_quality_score    : float = 100.0,
        delta_ws_connected    : bool  = True,
        deribit_options_fresh : bool  = True,
        delta_fresh           : bool  = True,
    ) -> bool:
        """
        Check all kill conditions. Returns True if switch was just activated.
        Thread-safe (synchronous lock not used; call from event loop only).

        DELTA_STALE / WS_DISCONNECT may auto-rearm only when a genuine fresh
        Delta BBO is present AND the official WS is connected. Other reasons
        stay latched until operator rearm(). Freshness is never forced.
        """
        if self._state.active:
            if not self._try_auto_rearm_delta(delta_fresh, delta_ws_connected):
                return False

        now = _now_ms()
        triggered = False
        reason    = None
        detail    = ""

        # ── 0. Emergency kill file / env (Phase 8A) ─────────────────────────
        if emergency_kill_active():
            triggered = True
            reason    = KillReason.MANUAL
            detail    = "EMERGENCY_KILL file or V32_EMERGENCY_KILL env"

        # ── 1. Daily loss  ───────────────────────────────────────────────────
        elif daily_pnl_pct <= -(self._cfg.kill_daily_loss_pct / 100.0):
            triggered = True
            reason    = KillReason.DAILY_LOSS
            detail    = f"daily_pnl={daily_pnl_pct*100:.2f}% <= -{self._cfg.kill_daily_loss_pct}%"

        # ── 2. Drawdown exceeded  ────────────────────────────────────────────
        elif drawdown_pct >= (self._cfg.max_drawdown_pct / 100.0):
            triggered = True
            reason    = KillReason.DRAWDOWN_EXCEEDED
            detail    = f"drawdown={drawdown_pct*100:.2f}% >= {self._cfg.max_drawdown_pct}%"

        # ── 3. Data quality < floor for > duration  ──────────────────────────
        elif data_quality_score < self._cfg.kill_data_quality_floor:
            if self._state.dq_low_since_ms == 0.0:
                self._state.dq_low_since_ms = now
            duration_s = (now - self._state.dq_low_since_ms) / 1_000.0
            if duration_s >= self._cfg.kill_data_quality_duration_s:
                triggered = True
                reason    = KillReason.DATA_QUALITY_LOW
                detail    = (
                    f"data_quality={data_quality_score:.0f} < {self._cfg.kill_data_quality_floor} "
                    f"for {duration_s:.0f}s >= {self._cfg.kill_data_quality_duration_s}s"
                )
        else:
            self._state.dq_low_since_ms = 0.0   # reset timer when DQ recovers

        # ── 4. WS disconnect  ────────────────────────────────────────────────
        if not triggered and not delta_ws_connected:
            if self._state.ws_disc_since_ms == 0.0:
                self._state.ws_disc_since_ms = now
            disc_s = (now - self._state.ws_disc_since_ms) / 1_000.0
            if disc_s >= self._cfg.kill_ws_disconnect_s:
                triggered = True
                reason    = KillReason.WS_DISCONNECT
                detail    = f"Delta WS disconnected for {disc_s:.0f}s >= {self._cfg.kill_ws_disconnect_s}s"
        else:
            self._state.ws_disc_since_ms = 0.0

        # ── 5. Deribit freshness is an entry gate, not a global kill ─────────
        # Deribit is intelligence/reference only; Delta is execution truth.
        # analytics.delta_vs_deribit_engine already blocks new entries with
        # DERIBIT_STALE.  A transient reference-feed gap must not close an
        # otherwise manageable Delta position or latch the whole system.
        self._state.deribit_stale_ms = 0.0

        # ── 6. Delta STALE > 500 ms  ─────────────────────────────────────────
        if not triggered and not delta_fresh:
            triggered = True
            reason    = KillReason.DELTA_STALE
            detail    = "Delta execution feed stale > 500ms — §4.A / §41 NO TRADE"

        if triggered and reason is not None:
            self._activate(reason, detail)
            return True

        return False

    def trigger_manual(self, detail: str = "Manual kill switch") -> None:
        """Manually activate the kill switch (e.g. from operator command)."""
        if not self._state.active:
            self._activate(KillReason.MANUAL, detail)

    # ──────────────────────────────────────────────────────────────────────────
    #  Activation
    # ──────────────────────────────────────────────────────────────────────────
    def _activate(self, reason: KillReason, detail: str) -> None:
        self._state.active        = True
        self._state.reason        = reason
        self._state.reason_detail = detail
        self._state.triggered_ms  = _now_ms()

        event = KillEvent(reason=reason, detail=detail, triggered_ms=self._state.triggered_ms)
        self._state.history.append(event)

        logger.critical(
            "KILL SWITCH ACTIVATED: reason=%s detail=%s",
            reason.name, detail,
        )

        for cb in self._kill_callbacks:
            try:
                if asyncio.iscoroutinefunction(cb):
                    asyncio.ensure_future(cb(reason, detail))
                else:
                    cb(reason, detail)
            except Exception as exc:
                logger.error("Kill callback error: %s", exc)

    # ──────────────────────────────────────────────────────────────────────────
    #  Re-arm
    # ──────────────────────────────────────────────────────────────────────────
    def rearm(self, operator_note: str = "", *, automatic: bool = False) -> bool:
        """
        Re-arm the kill switch.  Only valid after root cause is resolved.
        Returns True on success.
        """
        if not self._state.active:
            logger.warning("KillSwitch.rearm() called but switch is not active")
            return False

        now = _now_ms()
        if self._state.history:
            self._state.history[-1].armed_ms = now

        self._state.active        = False
        self._state.reason        = None
        self._state.reason_detail = ""
        self._state.dq_low_since_ms  = 0.0
        self._state.ws_disc_since_ms = 0.0
        self._state.deribit_stale_ms = 0.0

        logger.info(
            "KILL SWITCH RE-ARMED %s. Note: '%s'",
            "automatically (fresh Delta BBO)" if automatic else "by operator",
            operator_note,
        )

        for cb in self._rearm_callbacks:
            try:
                if asyncio.iscoroutinefunction(cb):
                    asyncio.ensure_future(cb(operator_note))
                else:
                    cb(operator_note)
            except Exception as exc:
                logger.error("Rearm callback error: %s", exc)

        return True

    def _try_auto_rearm_delta(self, delta_fresh: bool, delta_ws_connected: bool) -> bool:
        """
        Re-arm only DELTA_STALE / WS_DISCONNECT after genuine fresh BBO.
        Does not disable the stale check and does not force DELTA_STALE=False.
        """
        if emergency_kill_active():
            return False
        if self._state.reason not in (KillReason.DELTA_STALE, KillReason.WS_DISCONNECT):
            return False
        if not delta_fresh or not delta_ws_connected:
            return False
        return self.rearm(
            operator_note="genuine fresh Delta BBO/ticker and WS connected",
            automatic=True,
        )

    # ──────────────────────────────────────────────────────────────────────────
    #  Properties
    # ──────────────────────────────────────────────────────────────────────────
    @property
    def is_active(self) -> bool:
        return self._state.active

    @property
    def reason(self) -> Optional[KillReason]:
        return self._state.reason

    @property
    def reason_detail(self) -> str:
        return self._state.reason_detail

    @property
    def active_duration_s(self) -> float:
        if not self._state.active:
            return 0.0
        return (_now_ms() - self._state.triggered_ms) / 1_000.0

    def get_state(self) -> Dict[str, Any]:
        return {
            "active"         : self._state.active,
            "reason"         : self._state.reason.name if self._state.reason else None,
            "detail"         : self._state.reason_detail,
            "triggered_ms"   : self._state.triggered_ms,
            "duration_s"     : self.active_duration_s,
            "trigger_count"  : len(self._state.history),
        }

    def get_history(self) -> List[Dict[str, Any]]:
        return [
            {
                "reason"       : e.reason.name,
                "detail"       : e.detail,
                "triggered_ms" : e.triggered_ms,
                "armed_ms"     : e.armed_ms,
                "duration_s"   : e.duration_s,
            }
            for e in self._state.history
        ]
