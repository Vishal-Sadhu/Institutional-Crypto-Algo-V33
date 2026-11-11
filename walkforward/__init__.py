"""Phase 6 — Walk-forward backtesting, purged CV, embargo and accumulation validation.

Deterministic, leakage-free evaluation of the Phase 3/4/5 baseline over
chronological windows. Nothing here shuffles, nothing here fits on test data,
and nothing here drops an unfavourable period from a reported result.
"""
from __future__ import annotations

PHASE6_VERSION = "6.0.0"

__all__ = ["PHASE6_VERSION"]
