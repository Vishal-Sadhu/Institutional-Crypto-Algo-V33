"""Causal representations for levels that must not enter ML as raw prices/USD OI.

Windows are the declared feature grid or the previous event — not invented lookbacks.
"""
from __future__ import annotations

from typing import Optional


def grid_step_return_bps(prev_level: Optional[float], curr_level: Optional[float]) -> Optional[float]:
    """(curr-prev)/prev in bps. Same unit as Phase 7 return_bps. Both must be > 0."""
    if prev_level is None or curr_level is None:
        return None
    prev = float(prev_level)
    curr = float(curr_level)
    if prev <= 0.0 or curr <= 0.0:
        return None
    return (curr - prev) / prev * 10_000.0


def event_relative_change(prev_level: Optional[float], curr_level: Optional[float]) -> Optional[float]:
    """curr/prev - 1 for successive as-of events. No fill. prev must be > 0."""
    if prev_level is None or curr_level is None:
        return None
    prev = float(prev_level)
    curr = float(curr_level)
    if prev <= 0.0:
        return None
    return (curr / prev) - 1.0


def event_signed_delta(prev_level: Optional[float], curr_level: Optional[float]) -> Optional[float]:
    """curr-prev in native units. Still a level-delta; prefer relative_change for ML."""
    if prev_level is None or curr_level is None:
        return None
    return float(curr_level) - float(prev_level)
