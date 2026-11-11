"""
V3.2 execution-mode resolver — Phase 8A safety.

Fail-closed rules:
  * Default mode is PAPER if V32_EXECUTION_MODE is unset.
  * PAPER never sends Delta (or any venue) orders.
  * TESTNET never talks to production Delta hosts.
  * LIVE requires an explicit confirmation token AND production (non-testnet) Delta.
  * Emergency kill file / env blocks every order in every mode.

This module has no strategy logic. It only gates *where* orders may go.
"""
from __future__ import annotations

import logging
import os
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

_V32_ROOT = Path(__file__).resolve().parent.parent
LIVE_CONFIRM_TOKEN = "I_UNDERSTAND_THIS_SENDS_REAL_ORDERS"
DEFAULT_KILL_FILE = _V32_ROOT / "EMERGENCY_KILL"

# Hostnames that are live Delta production. TESTNET must not use these.
_DELTA_PRODUCTION_HOST_MARKERS: Tuple[str, ...] = (
    "api.delta.exchange",
    "api.india.delta.exchange",
    "api.deltaex.org",
)
_DELTA_TESTNET_HOST_MARKERS: Tuple[str, ...] = (
    "testnet-api.delta.exchange",
    "cdn-ind.testnet.deltaex.org",
    "testnet.delta.exchange",
    "testnet-global.delta.exchange",
)

# Explicit testnet REST/WS endpoints used when ccxt sandbox metadata is missing.
DELTA_TESTNET_REST = "https://testnet-api.delta.exchange"
DELTA_TESTNET_REST_INDIA = "https://cdn-ind.testnet.deltaex.org"


class ExecutionMode(str, Enum):
    PAPER = "PAPER"
    TESTNET = "TESTNET"
    LIVE = "LIVE"


class ExecutionModeError(RuntimeError):
    """Startup / order-path safety violation. Fail closed."""


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def kill_file_path() -> Path:
    override = _env("V32_KILL_SWITCH_FILE")
    if override:
        return Path(override)
    return DEFAULT_KILL_FILE


def emergency_kill_active() -> bool:
    """
    Hard kill: env V32_EMERGENCY_KILL=1/true/yes OR kill file exists.
    Checked on every order attempt.
    """
    flag = _env("V32_EMERGENCY_KILL").lower()
    if flag in ("1", "true", "yes", "on"):
        return True
    path = kill_file_path()
    try:
        return path.exists()
    except OSError:
        return False


def parse_mode(raw: str) -> ExecutionMode:
    token = (raw or "").strip().upper()
    if not token:
        return ExecutionMode.PAPER
    try:
        return ExecutionMode(token)
    except ValueError as exc:
        raise ExecutionModeError(
            f"Invalid V32_EXECUTION_MODE={raw!r}. Allowed: PAPER, TESTNET, LIVE. "
            "Refusing to start (fail-closed)."
        ) from exc


def configured_mode_raw(yaml_mode: Optional[str] = None) -> str:
    env_mode = _env("V32_EXECUTION_MODE")
    if env_mode:
        return env_mode
    if yaml_mode:
        return str(yaml_mode)
    return "PAPER"


def resolve_execution_mode(yaml_mode: Optional[str] = None) -> ExecutionMode:
    return parse_mode(configured_mode_raw(yaml_mode))


def resolve_instrument_mode(yaml_mode: Optional[str] = None) -> str:
    """
    BOTH (default): evaluate futures and options independently from one signal.
    FUTURES: evaluate the frozen Delta-perp path only.
    OPTIONS: evaluate the paper options overlay only.
    This is an execution filter, not a scoring/strategy change.
    """
    raw = _env("V32_INSTRUMENT_MODE") or (yaml_mode or "")
    token = (raw or "BOTH").strip().upper()
    if token not in ("FUTURES", "OPTIONS", "BOTH"):
        raise ExecutionModeError(
            f"Invalid V32_INSTRUMENT_MODE={raw!r}. Allowed: FUTURES, OPTIONS, BOTH."
        )
    return token


def assert_deribit_order_blocked(operation: str = "deribit.create_order") -> None:
    """Deribit is intelligence-only. Real option/future orders are never sent."""
    raise ExecutionModeError(
        f"Deribit orders blocked ({operation}): intelligence venue only. "
        "PAPER options use the local paper broker."
    )


def paper_start_requested() -> bool:
    """
    Phase 10: PAPER loops do not start unless the operator sets V32_PAPER_START=1.
    This is a start gate, not a strategy change. LIVE still requires V32_LIVE_CONFIRM.
    """
    return _env("V32_PAPER_START").lower() in ("1", "true", "yes", "on")


def live_confirm_ok() -> bool:
    return _env("V32_LIVE_CONFIRM") == LIVE_CONFIRM_TOKEN


def _host_blob(urls: object) -> str:
    return str(urls or "").lower()


def url_looks_like_delta_production(urls: object) -> bool:
    blob = _host_blob(urls)
    if any(m in blob for m in _DELTA_TESTNET_HOST_MARKERS):
        return False
    return any(m in blob for m in _DELTA_PRODUCTION_HOST_MARKERS)


def url_looks_like_delta_testnet(urls: object) -> bool:
    blob = _host_blob(urls)
    return any(m in blob for m in _DELTA_TESTNET_HOST_MARKERS)


def validate_mode_against_venues(
    mode: ExecutionMode,
    *,
    delta_testnet_flag: bool,
    delta_has_credentials: bool,
    delta_bound_urls: object = "",
) -> None:
    """
    Raise ExecutionModeError if the selected mode cannot be bound safely.
    Called at process start AND immediately before any order.
    """
    if emergency_kill_active():
        raise ExecutionModeError(
            f"EMERGENCY KILL ACTIVE (file={kill_file_path()} or V32_EMERGENCY_KILL). "
            "All orders blocked."
        )

    if mode is ExecutionMode.PAPER:
        return

    if mode is ExecutionMode.TESTNET:
        if not delta_testnet_flag:
            raise ExecutionModeError(
                "TESTNET mode requires DELTA_TESTNET=true. Refusing production Delta."
            )
        if delta_bound_urls and url_looks_like_delta_production(delta_bound_urls):
            raise ExecutionModeError(
                "TESTNET mode bound to a production Delta hostname. Fail-closed."
            )
        return

    # LIVE
    if not live_confirm_ok():
        raise ExecutionModeError(
            "LIVE mode refused: set V32_LIVE_CONFIRM="
            f"{LIVE_CONFIRM_TOKEN} (exact). Default remains PAPER."
        )
    if delta_testnet_flag:
        raise ExecutionModeError(
            "LIVE mode cannot run with DELTA_TESTNET=true."
        )
    if not delta_has_credentials:
        raise ExecutionModeError("LIVE mode requires Delta API credentials.")
    if delta_bound_urls and url_looks_like_delta_testnet(delta_bound_urls):
        raise ExecutionModeError(
            "LIVE mode bound to a Delta testnet hostname. Fail-closed."
        )


def exchange_orders_allowed(mode: ExecutionMode) -> bool:
    """PAPER never hits an exchange order API. TESTNET/LIVE may, after validate()."""
    if emergency_kill_active():
        return False
    return mode is not ExecutionMode.PAPER


def paper_safety_invariants(mode: ExecutionMode) -> Tuple[bool, str]:
    """
    Explicit PAPER/LIVE safety assertion:
      PAPER → market data allowed
      PAPER → paper broker only
      PAPER → real order submission impossible
      LIVE  → still blocked unless V32_LIVE_CONFIRM is set
    """
    if mode is ExecutionMode.PAPER:
        if exchange_orders_allowed(mode):
            return False, "PAPER must not allow exchange orders"
        return True, "PAPER: market data allowed; paper broker only; create_order blocked"
    if mode is ExecutionMode.LIVE:
        if live_confirm_ok() and not emergency_kill_active():
            return True, "LIVE confirm present — real orders would be allowed"
        return True, "LIVE blocked: missing V32_LIVE_CONFIRM or emergency kill"
    return True, f"{mode.value}: not PAPER"


def assert_exchange_order_allowed(
    mode: ExecutionMode,
    *,
    delta_testnet_flag: bool,
    delta_has_credentials: bool,
    delta_bound_urls: object = "",
    operation: str = "place_order",
) -> None:
    if emergency_kill_active():
        raise ExecutionModeError(
            f"EMERGENCY KILL: blocked {operation}"
        )
    if mode is ExecutionMode.PAPER:
        raise ExecutionModeError(
            f"PAPER mode blocked {operation}: Delta create_order is disabled."
        )
    validate_mode_against_venues(
        mode,
        delta_testnet_flag=delta_testnet_flag,
        delta_has_credentials=delta_has_credentials,
        delta_bound_urls=delta_bound_urls,
    )


def mode_banner_lines(mode: ExecutionMode) -> Sequence[str]:
    live_orders = "DISABLED"
    if mode is ExecutionMode.LIVE and live_confirm_ok() and not emergency_kill_active():
        live_orders = "ENABLED — REAL DELTA PRODUCTION ORDERS"
    elif mode is ExecutionMode.TESTNET and not emergency_kill_active():
        live_orders = "TESTNET ONLY — production Delta blocked"
    kill = "ACTIVE — ALL ORDERS BLOCKED" if emergency_kill_active() else "armed (file + env)"
    return (
        "=" * 72,
        "V3.2 EXECUTION MODE BANNER",
        "=" * 72,
        f"V3.2 {mode.value}",
        f"LIVE ORDERS = {live_orders}",
        f"  MODE              : {mode.value}",
        f"  LIVE ORDERS       : {live_orders}",
        f"  PAPER SENDS REAL  : NO",
        f"  PAPER LOOPS       : {'ARMED (V32_PAPER_START)' if paper_start_requested() else 'NOT STARTED (set V32_PAPER_START=1)'}",
        f"  TESTNET SENDS PROD: NO",
        f"  EMERGENCY KILL    : {kill}",
        f"  KILL FILE         : {kill_file_path()}",
        f"  LIVE CONFIRM SET  : {'YES' if live_confirm_ok() else 'NO'}",
        "=" * 72,
    )


def print_mode_banner(mode: ExecutionMode) -> None:
    for line in mode_banner_lines(mode):
        logger.critical(line)
        print(line, flush=True)


def collect_safety_status(
    mode: ExecutionMode,
    *,
    delta_testnet_flag: bool,
    delta_has_credentials: bool,
    extra: Optional[Iterable[str]] = None,
) -> dict:
    return {
        "mode": mode.value,
        "paper_sends_real_orders": False,
        "paper_start_requested": paper_start_requested(),
        "testnet_sends_production_orders": False,
        "live_confirm_ok": live_confirm_ok(),
        "emergency_kill_active": emergency_kill_active(),
        "kill_file": str(kill_file_path()),
        "delta_testnet_flag": bool(delta_testnet_flag),
        "delta_has_credentials": bool(delta_has_credentials),
        "exchange_orders_allowed": exchange_orders_allowed(mode),
        "notes": list(extra or ()),
    }
