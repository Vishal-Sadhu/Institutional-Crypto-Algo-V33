"""
V3.2 Event Risk Gate (Spec §55).

Three-state evaluation contract
─────────────────────────────────
  CLEAR   — fresh trusted data confirms we are outside every event window.
            New entries allowed.

  BLOCK   — fresh trusted data confirms we are inside a known event window
            (e.g. within block_funding_window_min of next funding settlement).
            New entries BLOCKED. Position management / exits unaffected.

  UNKNOWN — required event-risk data is MISSING, STALE, or UNTRUSTED.
            We cannot confirm safety, so we fail closed: new entries BLOCKED.
            Position management / exits unaffected.

This gate is built ONLY from live data sources that genuinely exist here.
It deliberately does NOT invent a calendar or feed.

Enforced (live, data-driven):
  • Funding window — Deribit `next_funding` (real, trustworthy) within
    `EventRiskConfig.block_funding_window_min` minutes of settlement.
    MISSING/STALE funding data → UNKNOWN → new entries blocked.

Not enforced in live (no trusted calendar feed exists):
  • Major expiry — option rows carry per-strike `expiry_ts`, but NOT the
    settlement period (day/week/month/quarter), so "major" cannot be
    identified without inventing a calendar.
  • FOMC / CPI — the only FOMC/CPI schedule lives as a hardcoded backtest
    list in backtesting/backtest_engine.py; no importable live calendar.

Unsupported event types are surfaced in `EventRiskResult.unsupported`.
In strict mode (`EventRiskConfig.strict_event_risk = True`, mandatory for
LIVE), any UNSUPPORTED configured type also yields UNKNOWN → new entries
blocked. In non-strict mode (PAPER default) those types are logged at
construction and do not block.

Exits and position management are NEVER gated by this module.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import EventRiskConfig, get_settings
from adapters.deribit_adapter import DataStatus, DeribitAdapter, _now_ms

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
class EventRiskStatus(str, Enum):
    CLEAR   = "CLEAR"    # outside all windows, trusted data
    BLOCK   = "BLOCK"    # inside a confirmed event window
    UNKNOWN = "UNKNOWN"  # data missing / stale / untrusted → fail closed


@dataclass
class EventRiskResult:
    status     : EventRiskStatus = EventRiskStatus.CLEAR
    reason     : str             = ""
    enforced   : Tuple[str, ...] = ()
    unsupported: Tuple[str, ...] = ()

    @property
    def clear(self) -> bool:
        """True only when status is CLEAR. Convenience for callers."""
        return self.status == EventRiskStatus.CLEAR

    @property
    def blocks_new_entry(self) -> bool:
        """BLOCK and UNKNOWN both prevent new entries. Exits are unaffected."""
        return self.status in (EventRiskStatus.BLOCK, EventRiskStatus.UNKNOWN)


# ──────────────────────────────────────────────────────────────────────────────
class EventRiskGate:
    """
    §55 event-risk window gate. Three-state: CLEAR / BLOCK / UNKNOWN.
    Only evaluate() is used on the entry path. Exits bypass this entirely.
    """

    def __init__(
        self,
        deribit: DeribitAdapter,
        cfg: Optional[EventRiskConfig] = None,
    ) -> None:
        self._deribit = deribit
        self._cfg     = cfg or get_settings().event_risk
        self._unsupported = self._detect_unsupported()
        if self._unsupported:
            logger.warning(
                "EventRiskGate: %s -- no trusted live calendar source "
                "(strict_mode=%s -> %s for new entries when configured)",
                ", ".join(self._unsupported),
                self._cfg.strict_event_risk,
                "UNKNOWN/BLOCK" if self._cfg.strict_event_risk else "NOT enforced",
            )

    def _detect_unsupported(self) -> Tuple[str, ...]:
        unsupported: list = []
        if self._cfg.block_major_expiry_before_h > 0 or self._cfg.block_major_expiry_after_h > 0:
            unsupported.append("major-expiry")
        if self._cfg.block_fomc:
            unsupported.append("FOMC")
        if self._cfg.block_cpi:
            unsupported.append("CPI")
        return tuple(unsupported)

    def evaluate(
        self,
        perp_symbol: str,
        now_ms: Optional[float] = None,
    ) -> EventRiskResult:
        """
        Evaluate event risk for a NEW ENTRY only.

        Returns EventRiskResult.  Callers must check `.blocks_new_entry` (or
        `.status`) before placing a new order.  This method must NOT be called
        on the exit/close path — exits are unconditionally allowed.
        """
        now = now_ms if now_ms is not None else _now_ms()

        # ── Funding window (real data) ────────────────────────────────────────
        if self._cfg.block_funding_window_min > 0:
            snap, status = self._deribit.get_funding(perp_symbol)

            if status != DataStatus.VALID or snap is None:
                # Data missing, stale, or untrusted → fail closed
                logger.warning(
                    "EventRiskGate [%s]: funding data %s -- UNKNOWN, blocking new entry",
                    perp_symbol,
                    status.name if status else "NONE",
                )
                return EventRiskResult(
                    status=EventRiskStatus.UNKNOWN,
                    reason=f"EVENT_RISK:FUNDING_DATA_{status.name if status else 'NONE'} "
                           f"-- cannot confirm safety, new entries blocked",
                    enforced=("funding",),
                    unsupported=self._unsupported,
                )

            # Data is valid: check window
            if snap.next_funding > now:
                window_ms = self._cfg.block_funding_window_min * 60_000.0
                if (snap.next_funding - now) <= window_ms:
                    mins = (snap.next_funding - now) / 60_000.0
                    return EventRiskResult(
                        status=EventRiskStatus.BLOCK,
                        reason=f"EVENT_RISK:FUNDING_WINDOW (next funding in {mins:.1f}m)",
                        enforced=("funding",),
                        unsupported=self._unsupported,
                    )

        # ── Unsupported event types (strict mode) ────────────────────────────
        # In strict mode any configured-but-unsupported type → UNKNOWN.
        # In non-strict mode (PAPER default) they are logged at construction only.
        if self._cfg.strict_event_risk and self._unsupported:
            return EventRiskResult(
                status=EventRiskStatus.UNKNOWN,
                reason=(
                    f"EVENT_RISK:UNSUPPORTED_TYPES={','.join(self._unsupported)} "
                    f"-- strict mode requires trusted data for all configured event types"
                ),
                enforced=(),
                unsupported=self._unsupported,
            )

        return EventRiskResult(
            status=EventRiskStatus.CLEAR,
            reason="",
            enforced=(),
            unsupported=self._unsupported,
        )
