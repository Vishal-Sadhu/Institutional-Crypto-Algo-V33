"""
V3.2 Risk Manager
(Spec §35, §38, §39, §40)

§35 STOP LOSS ENGINE
  Stop = Structure-based: below recent swing low/high + ATR buffer.
  Gamma Flip level as stop reference.
  Never fixed %.
  Calculate stop distance for position sizing.

§38 POSITION SIZING
  Risk % per trade: 0.5% to 1.0% of capital.
  Size = (Capital × Risk%) / (Entry − Stop)
  Adjust for volatility (ATR), liquidity, conviction (score).

§39 PORTFOLIO RISK
  Max 2 concurrent positions.
  Max correlation between open positions.
  Max daily loss -3%.
  Max drawdown -10% triggers kill switch.

§40 RISK ENGINE
  Real-time P&L, exposure, margin, liquidation price distance.
  Blocks new trades if risk breached.
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import CostConfig, LatencyConfig, RiskConfig, get_settings
from adapters.deribit_adapter import _now_ms

logger = logging.getLogger(__name__)

# Frozen live stop geometry (main_async._build_and_submit_trade). Not Fix #2.
LIVE_ATR_PROXY_FRACTION = 0.015
# Backward-compatible default used by the separate options risk planner.
# Futures exits are dynamic and do not consume this constant.
LIVE_TARGET_R = 1.5
STRUCTURE_MIN_BUFFER_FRAC = 0.002  # floor inside compute_structure_stop_price


def select_delta_liquidity_level(
    side: str,
    orderbook: Any,
    current_price: float,
    depth_pct: float = 1.0,
) -> float:
    """Choose the strongest nearby Delta L2 wall as invalidation anchor.

    Longs use bid liquidity below price; shorts use ask liquidity above price.
    No Deribit level is used for execution geometry.  Returns 0 when no valid
    nearby level exists so the caller can fail closed or use its safety fallback.
    """
    if orderbook is None or current_price <= 0:
        return 0.0
    is_long = side.lower() in ("buy", "long")
    levels = getattr(orderbook, "bids" if is_long else "asks", None) or []
    candidates = []
    for level in levels:
        price = float(getattr(level, "price", 0.0) or 0.0)
        size = float(getattr(level, "size", 0.0) or 0.0)
        if price <= 0 or size <= 0:
            continue
        distance_pct = abs(price - current_price) / current_price * 100.0
        correct_side = price < current_price if is_long else price > current_price
        if correct_side and distance_pct <= depth_pct:
            candidates.append((price * size, price))
    return max(candidates, default=(0.0, 0.0))[1]


def compute_structure_stop_price(
    side: str,
    swing_level: float,
    current_price: float,
    atr_value: float = 0.0,
    gamma_flip: float = 0.0,
) -> float:
    """Pure incumbent structure-stop geometry (RiskManager.compute_structure_stop).

    Production entry still uses compute_live_stop_and_target, which may set
    swing_level = gamma_flip OR current_price. This helper does not choose the
    swing; the caller does.
    """
    if side.lower() == "buy":
        atr_buf = max(atr_value * 0.5, current_price * STRUCTURE_MIN_BUFFER_FRAC)
        structure_stop = swing_level - atr_buf
        if gamma_flip > 0 and structure_stop < gamma_flip < current_price:
            structure_stop = max(structure_stop, gamma_flip - atr_buf * 0.5)
    else:
        atr_buf = max(atr_value * 0.5, current_price * STRUCTURE_MIN_BUFFER_FRAC)
        structure_stop = swing_level + atr_buf
        if gamma_flip > 0 and current_price < gamma_flip < structure_stop:
            structure_stop = min(structure_stop, gamma_flip + atr_buf * 0.5)

    return max(0.0, structure_stop)


def _underlying_key(symbol: str) -> str:
    token = (symbol or "").upper().replace("USDT", "").replace("USDC", "").replace("-PERPETUAL", "")
    return token.split("-")[0] if token else ""


def _underlying_of(pos: "Position") -> str:
    if pos.underlying:
        return _underlying_key(pos.underlying)
    return _underlying_key(pos.symbol)


def _signed_exposure_usd(pos: "Position") -> float:
    if pos.instrument_type == "OPTIONS":
        return pos.delta_notional_usd
    sign = 1.0 if pos.side == PositionSide.LONG else -1.0
    return sign * pos.notional_usd


# ══════════════════════════════════════════════════════════════════════════════
#  Position Record
# ══════════════════════════════════════════════════════════════════════════════
class PositionSide(Enum):
    LONG  = auto()
    SHORT = auto()


@dataclass
class Position:
    symbol          : str
    side            : PositionSide
    size            : float   = 0.0          # base currency
    avg_entry       : float   = 0.0          # USD
    stop_price      : float   = 0.0          # hidden local stop
    target_price    : float   = 0.0
    notional_usd    : float   = 0.0
    unrealised_pnl  : float   = 0.0
    realised_pnl    : float   = 0.0
    fee_paid        : float   = 0.0
    opened_ms       : float   = field(default_factory=_now_ms)
    updated_ms      : float   = field(default_factory=_now_ms)
    risk_usd        : float   = 0.0          # (entry - stop) * size
    conviction_score: float   = 50.0
    mae_usd         : float   = 0.0
    mfe_usd         : float   = 0.0
    instrument_type : str     = "FUTURES"   # FUTURES | OPTIONS
    underlying      : str     = ""
    delta_notional_usd: float = 0.0        # signed delta * S * qty (options); unused for futures
    slippage_usd    : float   = 0.0
    trade_id        : str     = ""
    entry_fee_usd   : float   = 0.0

    @property
    def is_open(self) -> bool:
        return self.size > 1e-10

    def update_unrealised(self, current_price: float) -> float:
        if not self.is_open or current_price <= 0 or self.avg_entry <= 0:
            return 0.0
        if self.side == PositionSide.LONG:
            self.unrealised_pnl = (current_price - self.avg_entry) * self.size
        else:
            self.unrealised_pnl = (self.avg_entry - current_price) * self.size
        return self.unrealised_pnl

    def update_excursion(self, current_price: float) -> None:
        if not self.is_open or current_price <= 0 or self.avg_entry <= 0:
            return
        if self.side == PositionSide.LONG:
            fav = (current_price - self.avg_entry) * self.size
            adv = (self.avg_entry - current_price) * self.size
        else:
            fav = (self.avg_entry - current_price) * self.size
            adv = (current_price - self.avg_entry) * self.size
        if fav > self.mfe_usd:
            self.mfe_usd = fav
        if adv > self.mae_usd:
            self.mae_usd = adv

    def stop_triggered(self, current_price: float) -> bool:
        """Check if the hidden local stop has been hit."""
        if not self.is_open or self.stop_price <= 0:
            return False
        if self.side == PositionSide.LONG:
            return current_price <= self.stop_price
        else:
            return current_price >= self.stop_price

    def r_multiple(self, current_price: float) -> float:
        """Current P&L expressed as multiples of initial risk."""
        if self.risk_usd <= 1e-8:
            return 0.0
        return self.unrealised_pnl / self.risk_usd


# ══════════════════════════════════════════════════════════════════════════════
#  Position Sizing Result
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class SizingResult:
    allowed          : bool  = False
    size             : float = 0.0          # contract/base currency units
    notional_usd     : float = 0.0
    risk_usd         : float = 0.0
    risk_pct         : float = 0.0
    stop_price       : float = 0.0
    stop_distance_pct: float = 0.0
    leverage         : float = 0.0
    block_reason     : str   = ""

    def fail(self, reason: str) -> "SizingResult":
        self.allowed = False
        self.block_reason = reason
        return self


# ══════════════════════════════════════════════════════════════════════════════
#  Daily P&L Tracker
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class DailyPnLTracker:
    capital_usd     : float = 294.117647  # INR 25,000 at Delta India's fixed 85 INR/USD display rate.
    start_equity    : float = 0.0        # start-of-day equity for daily loss %
    realised_pnl    : float = 0.0        # LIFETIME realized PAPER PnL (net of fees)
    unrealised_pnl  : float = 0.0        # mark-to-market of open PAPER positions
    fee_total       : float = 0.0
    trade_count     : int   = 0
    last_trade_ms   : float = 0.0
    loss_streak     : int   = 0
    last_reset_ms   : float = field(default_factory=_now_ms)
    realised_at_day_start: float = 0.0   # lifetime realised at last UTC daily reset

    def __post_init__(self) -> None:
        if self.start_equity == 0.0:
            self.start_equity = self.capital_usd

    @property
    def total_pnl(self) -> float:
        # realised_pnl is already net of fees in close_position(). Do not
        # subtract fee_total again (Phase 8A double-count bug / paper metrics).
        return self.realised_pnl + self.unrealised_pnl

    @property
    def daily_pnl_usd(self) -> float:
        return (self.realised_pnl - self.realised_at_day_start) + self.unrealised_pnl

    @property
    def daily_pnl_pct(self) -> float:
        if self.start_equity <= 0:
            return 0.0
        return self.daily_pnl_usd / self.start_equity

    @property
    def current_equity(self) -> float:
        """MARK_TO_MARKET_EQUITY = initial + lifetime realised + open unrealised."""
        return self.capital_usd + self.total_pnl

    def record_trade(self, pnl: float, fee: float) -> None:
        self.realised_pnl += pnl
        self.fee_total    += fee
        self.trade_count  += 1
        self.last_trade_ms = _now_ms()
        if pnl < 0:
            self.loss_streak += 1
        else:
            self.loss_streak  = 0

    def reset_daily(self) -> None:
        """UTC midnight: roll the daily-loss baseline. Do NOT wipe lifetime realised."""
        self.start_equity = self.current_equity
        self.realised_at_day_start = self.realised_pnl
        self.fee_total    = 0.0
        self.trade_count    = 0
        self.loss_streak    = 0
        self.last_reset_ms  = _now_ms()
        logger.info(
            "DailyPnL reset. start_equity=%.2f lifetime_realised=%.2f (not wiped)",
            self.start_equity, self.realised_pnl,
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Risk Manager
# ══════════════════════════════════════════════════════════════════════════════
class RiskManager:
    """
    Central risk controller. Manages:
      • Position sizing (Spec §38)
      • Hidden local stop-loss (Spec §35)
      • Portfolio risk limits (Spec §39)
      • Real-time P&L and exposure tracking (Spec §40)
      • Anti-overtrading (Spec §54)
    """

    def __init__(
        self,
        risk_cfg : Optional[RiskConfig] = None,
        cost_cfg : Optional[CostConfig] = None,
    ) -> None:
        cfg = get_settings()
        self._risk = risk_cfg or cfg.risk
        self._cost = cost_cfg or cfg.cost

        self._positions : Dict[str, Position] = {}
        self._reserved  : Dict[str, str]      = {}      # symbol → underlying (pending entry)
        self._daily_pnl = DailyPnLTracker(capital_usd=self._risk.capital_usd)
        self._drawdown_peak_equity = self._risk.capital_usd
        self._asset_trade_count: Dict[str, int] = {}   # asset → today's count
        self._last_loss_time: Dict[str, float]  = {}   # asset → ms of last loss

    def get_current_equity(self) -> float:
        """PAPER sizing base: mark-to-market paper equity.

        LIVE must not call this as a wallet-balance proxy. A future LIVE adapter
        must read verified exchange equity / available risk capital fields.
        """
        return self._daily_pnl.current_equity

    def load_lifetime_realized(self, realised_pnl: float) -> None:
        """Restore lifetime realized PAPER PnL after process start (journal replay)."""
        pnl = float(realised_pnl or 0.0)
        self._daily_pnl.realised_pnl = pnl
        self._daily_pnl.realised_at_day_start = pnl
        self._daily_pnl.start_equity = self._daily_pnl.capital_usd + pnl
        eq = self._daily_pnl.current_equity
        if eq > self._drawdown_peak_equity:
            self._drawdown_peak_equity = eq
        logger.info(
            "PAPER equity restored: initial=%.2f lifetime_realised=%.2f current=%.2f",
            self._daily_pnl.capital_usd, pnl, eq,
        )

    # ──────────────────────────────────────────────────────────────────────────
    #  §38 Position Sizing
    # ──────────────────────────────────────────────────────────────────────────
    def compute_position_size(
        self,
        symbol         : str,
        side           : str,
        entry_price    : float,
        stop_price     : float,
        conviction_score: float = 75.0,
        atr_pct        : float = 1.0,       # ATR as % of price
        liquidity_score: float = 80.0,
    ) -> SizingResult:
        """
        Spec §38: size = (Capital × Risk%) / |entry - stop|
        Risk% = 0.5% to 1.0% of capital.
        Adjust for: volatility (ATR), liquidity, conviction.
        """
        result = SizingResult(stop_price=stop_price)

        if entry_price <= 0 or stop_price <= 0:
            return result.fail("INVALID_PRICES: entry or stop is 0")
        if entry_price == stop_price:
            return result.fail("STOP_EQUALS_ENTRY: zero-distance stop")

        stop_dist = abs(entry_price - stop_price)
        result.stop_distance_pct = stop_dist / entry_price * 100.0

        if result.stop_distance_pct > 10.0:
            return result.fail(
                f"STOP_TOO_WIDE: {result.stop_distance_pct:.2f}% > 10% max"
            )

        capital = self._daily_pnl.current_equity

        # Base risk %: 0.5–1.0%
        base_risk_pct = self._risk.risk_per_trade_pct / 100.0
        base_risk_pct = max(0.005, min(0.010, base_risk_pct))

        # Conviction adjustment: linear ramp 0.5x @ score 60 → 1.0x @ score 80.
        # (M1 fix: the old (score−60)/40 only reached 1.0x at score 100,
        # contradicting the documented "score 80+ → 1.0x" scaling.)
        conviction_factor = max(0.5, min(1.0, 0.5 + (conviction_score - 60.0) / 40.0))

        # Volatility adjustment: higher ATR → smaller size
        vol_factor = max(0.5, min(1.0, 1.0 - max(0.0, atr_pct - 0.5) / 3.0))

        # Liquidity adjustment
        liq_factor = max(0.6, min(1.0, liquidity_score / 100.0))

        adjusted_risk_pct = base_risk_pct * conviction_factor * vol_factor * liq_factor
        risk_usd = capital * adjusted_risk_pct

        size = risk_usd / stop_dist
        notional = size * entry_price

        # Portfolio checks
        max_notional = capital * 0.20   # max 20% notional per trade (safety cap)
        if notional > max_notional:
            size     = max_notional / entry_price
            notional = max_notional

        result.size        = size
        result.notional_usd = notional
        result.risk_usd    = size * stop_dist
        result.risk_pct    = result.risk_usd / capital * 100.0
        result.leverage    = notional / capital
        result.allowed     = True

        logger.debug(
            "Sizing [%s] %s: entry=%.2f stop=%.2f dist=%.2f%% "
            "size=%.4f notional=%.0f risk_usd=%.0f (%.2f%%)",
            symbol, side, entry_price, stop_price,
            result.stop_distance_pct, size, notional,
            result.risk_usd, result.risk_pct,
        )
        return result

    # ──────────────────────────────────────────────────────────────────────────
    #  §35 Stop-Loss Management
    # ──────────────────────────────────────────────────────────────────────────
    def compute_structure_stop(
        self,
        side           : str,
        swing_level    : float,
        current_price  : float,
        atr_value      : float = 0.0,
        gamma_flip     : float = 0.0,
    ) -> float:
        """
        Spec §35: Structure-based stop = swing_level ± ATR buffer.
        Also use gamma flip as reference if it gives a tighter level.
        Returns stop price.
        """
        return compute_structure_stop_price(
            side, swing_level, current_price, atr_value, gamma_flip,
        )

    def compute_live_stop_and_target(
        self,
        side          : str,
        current_price : float,
        entry_price   : float,
        gamma_flip    : float = 0.0,
        liquidity_level: float = 0.0,
    ) -> Tuple[float, float, float]:
        """
        Live hidden invalidation geometry used by main_async.
        Delta L2 liquidity is primary.  Gamma flip remains intelligence only and
        cannot directly set an execution stop.  Futures have no fixed target;
        the execution engine applies confirmed, data-driven exit management.
        Returns (stop, target, atr_proxy).
        """
        atr_proxy = current_price * LIVE_ATR_PROXY_FRACTION
        del gamma_flip  # explicitly not an execution-price input
        swing_level = liquidity_level or current_price
        stop = self.compute_structure_stop(
            side=side,
            swing_level=swing_level,
            current_price=current_price,
            atr_value=atr_proxy,
            gamma_flip=0.0,
        )
        target = 0.0
        return stop, target, atr_proxy

    # ──────────────────────────────────────────────────────────────────────────
    #  §39 Portfolio Risk Checks
    # ──────────────────────────────────────────────────────────────────────────
    def can_open_position(
        self,
        asset       : str,
        notional_usd: float = 0.0,
    ) -> Tuple[bool, str]:
        """
        Check all portfolio limits before allowing a new position.
        Returns (allowed: bool, reason: str).
        """
        asset = _underlying_key(asset)
        open_count = sum(1 for p in self._positions.values() if p.is_open)
        if open_count >= self._risk.max_concurrent_positions:
            return False, f"MAX_POSITIONS: {open_count}/{self._risk.max_concurrent_positions} open"

        trade_today = self._asset_trade_count.get(asset, 0)
        if trade_today >= self._risk.max_trades_per_day_per_asset:
            return False, (
                f"MAX_DAILY_TRADES: {trade_today}/{self._risk.max_trades_per_day_per_asset} "
                f"for {asset}"
            )

        if self._daily_pnl.daily_pnl_pct <= -(self._risk.max_daily_loss_pct / 100.0):
            return False, (
                f"DAILY_LOSS_LIMIT: {self._daily_pnl.daily_pnl_pct*100:.2f}% "
                f"<= -{self._risk.max_daily_loss_pct}%"
            )

        # Cooldown after loss (Spec §54)
        last_loss = self._last_loss_time.get(asset, 0.0)
        if self._risk.no_revenge_trading and last_loss > 0:
            cooldown_ms = self._risk.cooldown_after_loss_min * 60 * 1_000
            elapsed = _now_ms() - last_loss
            if elapsed < cooldown_ms:
                remaining_min = (cooldown_ms - elapsed) / 60_000
                return False, (
                    f"COOLDOWN: {remaining_min:.1f}min remaining after last loss on {asset}"
                )

        return True, ""

    # ──────────────────────────────────────────────────────────────────────────
    #  §39 Duplicate-entry prevention + atomic reservation (H2)
    # ──────────────────────────────────────────────────────────────────────────
    def has_open_or_pending(self, symbol: str) -> bool:
        """True if `symbol` already has an open position or a pending reservation."""
        if symbol in self._reserved:
            return True
        pos = self._positions.get(symbol)
        return bool(pos is not None and pos.is_open)

    def try_reserve_position(
        self,
        symbol       : str,
        underlying   : str  = "",
        notional_usd : float = 0.0,
    ) -> Tuple[bool, str]:
        """
        Atomically reserve an entry slot for `symbol`.

        Runs synchronously (no await inside), so in the single-threaded asyncio
        loop the duplicate-check + portfolio-check + reservation insert are
        atomic with respect to any other coroutine. Call immediately before the
        await place_order() boundary; release on failure; commit via
        open_position(..., reserved=True).
        """
        if self.has_open_or_pending(symbol):
            return False, f"DUPLICATE_ENTRY: {symbol} already open or pending"
        asset = _underlying_key(underlying or symbol)
        effective = self.open_position_count + len(self._reserved)
        if effective >= self._risk.max_concurrent_positions:
            return False, (
                f"MAX_POSITIONS: {effective}/{self._risk.max_concurrent_positions} open or pending"
            )
        allowed, reason = self.can_open_position(asset, notional_usd)
        if not allowed:
            return False, reason
        self._reserved[symbol] = asset
        return True, ""

    def release_reservation(self, symbol: str) -> None:
        self._reserved.pop(symbol, None)

    def pending_reservation_count(self) -> int:
        return len(self._reserved)

    def remaining_slots(self) -> int:
        return max(0, self._risk.max_concurrent_positions - self.open_position_count)

    def remaining_daily_trades(self, asset: str) -> int:
        used = self._asset_trade_count.get(_underlying_key(asset), 0)
        return max(0, self._risk.max_trades_per_day_per_asset - used)

    def open_risk_usd(self) -> float:
        return sum(p.risk_usd for p in self.open_positions)

    def max_open_risk_usd(self) -> float:
        """Portfolio 1R cap: max_positions × risk_per_trade_pct of equity."""
        equity = self._daily_pnl.current_equity
        pct = max(0.005, min(0.010, self._risk.risk_per_trade_pct / 100.0))
        return equity * pct * self._risk.max_concurrent_positions

    def remaining_risk_usd(self) -> float:
        return max(0.0, self.max_open_risk_usd() - self.open_risk_usd())

    def exposure_cap_usd(self) -> float:
        """Same 20% notional cap used by frozen futures sizing."""
        return self._daily_pnl.current_equity * 0.20

    def signed_delta_notional(self, underlying: str) -> float:
        """
        Combined signed underlying exposure for one asset.

        FUTURES: +notional if LONG, −notional if SHORT.
        OPTIONS: signed delta × spot × qty (call delta > 0, put delta < 0).
        """
        key = _underlying_key(underlying)
        total = 0.0
        for pos in self.open_positions:
            if _underlying_of(pos) != key:
                continue
            total += _signed_exposure_usd(pos)
        return total

    def conviction_scaled_risk_usd(
        self,
        conviction_score: float = 75.0,
        atr_pct: float = 1.0,
        liquidity_score: float = 80.0,
    ) -> float:
        """
        Mirror of the frozen compute_position_size risk budget (not a new formula).
        Used so futures + options of one signal share one per-trade 1R, rather than
        each consuming the full 0.75% independently.
        """
        capital = self._daily_pnl.current_equity
        base_risk_pct = max(0.005, min(0.010, self._risk.risk_per_trade_pct / 100.0))
        conviction_factor = max(0.5, min(1.0, 0.5 + (conviction_score - 60.0) / 40.0))
        vol_factor = max(0.5, min(1.0, 1.0 - max(0.0, atr_pct - 0.5) / 3.0))
        liq_factor = max(0.6, min(1.0, liquidity_score / 100.0))
        return capital * base_risk_pct * conviction_factor * vol_factor * liq_factor

    # ──────────────────────────────────────────────────────────────────────────
    #  Position Lifecycle
    # ──────────────────────────────────────────────────────────────────────────
    def open_position(
        self,
        symbol         : str,
        side           : str,
        size           : float,
        entry_price    : float,
        stop_price     : float,
        target_price   : float = 0.0,
        conviction_score: float = 75.0,
        *,
        instrument_type: str = "FUTURES",
        underlying: str = "",
        delta_notional_usd: float = 0.0,
        risk_usd: float = 0.0,
        slippage_usd: float = 0.0,
        trade_id: str = "",
        entry_fee_usd: float = 0.0,
        skip_portfolio_check: bool = False,
        reserved: bool = False,
    ) -> Optional[Position]:
        """Register a new open position in the risk manager.

        H2: never silently overwrites an existing open position, and rejects a
        duplicate symbol/underlying. When `reserved=True`, consumes the pending
        reservation created by try_reserve_position().
        """
        asset = _underlying_key(underlying or symbol)
        if reserved:
            if symbol not in self._reserved:
                logger.warning("Cannot open %s: no active reservation", symbol)
                return None
            self._reserved.pop(symbol, None)
        elif self.has_open_or_pending(symbol):
            logger.warning("Cannot open position %s: already open or pending", symbol)
            return None

        # Never overwrite an existing open position (H2).
        existing = self._positions.get(symbol)
        if existing is not None and existing.is_open:
            logger.warning("Cannot open position %s: already open (no overwrite)", symbol)
            return None

        if not skip_portfolio_check:
            allowed, reason = self.can_open_position(asset, size * entry_price)
            if not allowed:
                logger.warning("Cannot open position %s: %s", symbol, reason)
                return None

        ps = PositionSide.LONG if side.lower() in ("buy", "long") else PositionSide.SHORT
        notional = size * entry_price
        allocated = risk_usd if risk_usd > 0 else size * abs(entry_price - stop_price)
        pos = Position(
            symbol=symbol, side=ps,
            size=size, avg_entry=entry_price,
            stop_price=stop_price, target_price=target_price,
            notional_usd=notional,
            risk_usd=allocated,
            conviction_score=conviction_score,
            instrument_type=instrument_type,
            underlying=asset,
            delta_notional_usd=delta_notional_usd,
            slippage_usd=slippage_usd,
            trade_id=trade_id,
            entry_fee_usd=entry_fee_usd,
        )
        self._positions[symbol] = pos

        # Increment trade counter
        self._asset_trade_count[asset] = self._asset_trade_count.get(asset, 0) + 1
        logger.info(
            "Position opened: %s %s %s %.4f @ %.2f | stop=%.2f target=%.2f type=%s",
            side, symbol, asset, size, entry_price, stop_price, target_price, instrument_type,
        )
        return pos

    def close_position(
        self,
        symbol    : str,
        exit_price: float,
        fee_usd   : float = 0.0,
    ) -> Optional[float]:
        """Close a tracked position. Returns realised PnL (net of fees)."""
        pos = self._positions.get(symbol)
        if pos is None or not pos.is_open:
            return None

        pos.update_unrealised(exit_price)
        pnl_gross = pos.unrealised_pnl
        pnl_net   = pnl_gross - fee_usd
        pos.realised_pnl = pnl_net
        pos.fee_paid     = fee_usd
        pos.size         = 0.0
        pos.updated_ms   = _now_ms()

        self._daily_pnl.record_trade(pnl_net, fee_usd)

        # Update drawdown peak
        eq = self._daily_pnl.current_equity
        if eq > self._drawdown_peak_equity:
            self._drawdown_peak_equity = eq

        if pnl_net < 0:
            asset = _underlying_of(pos)
            self._last_loss_time[asset] = _now_ms()

        logger.info(
            "Position closed: %s exit=%.2f pnl_net=%.2f fee=%.2f",
            symbol, exit_price, pnl_net, fee_usd,
        )
        return pnl_net

    # ──────────────────────────────────────────────────────────────────────────
    #  Real-Time P&L Update  (Spec §40)
    # ──────────────────────────────────────────────────────────────────────────
    def update_unrealised_pnl(self, symbol: str, current_price: float) -> None:
        pos = self._positions.get(symbol)
        if pos and pos.is_open:
            pos.update_unrealised(current_price)
            pos.update_excursion(current_price)
            self._daily_pnl.unrealised_pnl = sum(
                p.unrealised_pnl for p in self._positions.values() if p.is_open
            )

    def check_stops(self, symbol: str, current_price: float) -> bool:
        """
        Check if hidden local stop has been hit.
        Returns True if stop was triggered (caller must close position).
        """
        pos = self._positions.get(symbol)
        if pos and pos.is_open and pos.stop_triggered(current_price):
            logger.warning(
                "STOP TRIGGERED: %s current=%.2f stop=%.2f",
                symbol, current_price, pos.stop_price,
            )
            return True
        return False

    # ──────────────────────────────────────────────────────────────────────────
    #  Drawdown Check
    # ──────────────────────────────────────────────────────────────────────────
    @property
    def current_drawdown_pct(self) -> float:
        eq = self._daily_pnl.current_equity
        if self._drawdown_peak_equity <= 0:
            return 0.0
        return (self._drawdown_peak_equity - eq) / self._drawdown_peak_equity

    @property
    def daily_pnl_pct(self) -> float:
        return self._daily_pnl.daily_pnl_pct

    @property
    def daily_pnl_usd(self) -> float:
        return self._daily_pnl.total_pnl

    @property
    def open_positions(self) -> List[Position]:
        return [p for p in self._positions.values() if p.is_open]

    @property
    def open_position_count(self) -> int:
        return len(self.open_positions)

    def get_position(self, symbol: str) -> Optional[Position]:
        return self._positions.get(symbol)

    def get_risk_summary(self) -> Dict[str, Any]:
        open_pos = self.open_positions
        total_notional = sum(p.notional_usd for p in open_pos)
        total_risk_usd = sum(p.risk_usd for p in open_pos)
        underlyings = sorted({_underlying_of(p) for p in open_pos if _underlying_of(p)})
        exposure = {u: round(self.signed_delta_notional(u), 2) for u in underlyings}
        return {
            "daily_pnl_usd"      : round(self._daily_pnl.total_pnl, 2),
            "daily_pnl_pct"      : round(self.daily_pnl_pct * 100, 4),
            "drawdown_pct"       : round(self.current_drawdown_pct * 100, 4),
            "current_equity"     : round(self._daily_pnl.current_equity, 2),
            "open_positions"     : len(open_pos),
            "total_notional_usd" : round(total_notional, 2),
            "total_risk_usd"     : round(total_risk_usd, 2),
            "trade_count_today"  : self._daily_pnl.trade_count,
            "signed_exposure_usd": exposure,
            "futures_open"       : sum(1 for p in open_pos if p.instrument_type == "FUTURES"),
            "options_open"       : sum(1 for p in open_pos if p.instrument_type == "OPTIONS"),
        }

    def reset_daily(self) -> None:
        """Call at UTC midnight."""
        self._daily_pnl.reset_daily()
        self._asset_trade_count.clear()
        logger.info("RiskManager: daily reset complete")
