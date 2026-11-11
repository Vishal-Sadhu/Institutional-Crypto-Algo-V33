"""
V3.3 diagnostic-only microstructure stack.

Runs in parallel with the frozen V3.2 PAPER scorer.
Does not score, route, size, or send orders.
"""
from __future__ import annotations

from diagnostics.coordinator import MicrostructureDiagnostics
from diagnostics.shadow_challenger import observe_snapshots
from diagnostics.shadow_exit import observe_exits
from diagnostics.shadow_location import ShadowLocation, observe_location
from diagnostics.shadow_session import ShadowSession, observe_session
from diagnostics.shadow_day_pattern import ShadowDayPattern, observe_day_pattern
from diagnostics.shadow_move import ShadowMove, observe_move
from diagnostics.shadow_sequence import ShadowSequence, observe_sequence
from diagnostics.shadow_regime import ShadowRegime, observe_regime
from diagnostics.shadow_pattern_memory import ShadowPatternMemory, observe_pattern_memory
from diagnostics.shadow_signal import ShadowSignal
from diagnostics.types import SourceStatus

__all__ = [
    "MicrostructureDiagnostics",
    "ShadowLocation",
    "ShadowSession",
    "ShadowDayPattern",
    "ShadowMove",
    "ShadowSequence",
    "ShadowRegime",
    "ShadowPatternMemory",
    "ShadowSignal",
    "SourceStatus",
    "observe_snapshots",
    "observe_exits",
    "observe_location",
    "observe_session",
    "observe_day_pattern",
    "observe_move",
    "observe_sequence",
    "observe_regime",
    "observe_pattern_memory",
]
