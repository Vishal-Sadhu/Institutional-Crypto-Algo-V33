"""
V3.2 CVD Engine — Cumulative Volume Delta
(Spec §14, §15)

§14 CVD ENGINE - CORE
  CVD = Σ signed volume (Buy − Sell)
  Maintain:
    • Spot CVD  (Delta primary, Binance secondary)
    • Perp CVD  (Delta primary)
    • Composite CVD (Deribit + Delta normalised, weights in config)
  Calculate:  CVD Slope, CVD Divergence vs Price, CVD Acceleration.
  Signal:
    Price UP + Spot CVD UP + Perp CVD UP = Real buying
    Price UP + CVD DOWN                  = Exhaustion / Distribution
  Filtering:
    Remove wash trades (notional < wash_trade_min_notional)
    Remove small trades (notional < small_trade_threshold_usd)

§15 ADVANCED CVD
  Spot vs Perp CVD Divergence:
    Spot CVD ↑, Perp CVD ↓ → Spot accumulation, Perp short covering → Bullish
    Perp CVD ↑, Spot CVD ↓ → Perp-led pump, spot lagging             → Trap risk
  Delta vs Deribit CVD Divergence:
    Delta CVD = Delta_VS_DERIBIT_DISLOCATION for CVD.
  CVD + OI Confirmation:
    CVD ↑ + OI ↑ = New longs entering
    CVD ↑ + OI ↓ = Short covering

Freshness:
  Delta < 500 ms (TTL.DELTA_FRESHNESS)
  CVD calculation re-runs on every new trade tick.

§4.A CVD_PRIORITY: [delta_exchange, binance] — Delta Perp CVD is execution truth.
"""
from __future__ import annotations

import logging
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional, Tuple

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import AnalyticsConfig, AssetConfig, TTL, get_settings
from adapters.deribit_adapter import (
    DataStatus,
    DeribitAdapter,
    FreshnessMeta,
    TradeRecord,
    _now_ms,
)
from adapters.delta_adapter import DeltaAdapter

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  CVD Signal Classification
# ══════════════════════════════════════════════════════════════════════════════
class CVDSignal(Enum):
    REAL_BUYING       = auto()   # Price UP + Spot CVD UP + Perp CVD UP
    REAL_SELLING      = auto()   # Price DN + Spot CVD DN + Perp CVD DN
    EXHAUSTION        = auto()   # Price UP + CVD DOWN → distribution
    TRAP              = auto()   # Perp CVD UP + Spot CVD DOWN → perp-led, trap risk
    ABSORPTION        = auto()   # Spot CVD UP + Perp CVD DOWN → spot accumulation
    SHORT_COVERING    = auto()   # CVD UP + OI DOWN
    NEW_LONGS         = auto()   # CVD UP + OI UP
    NEW_SHORTS        = auto()   # CVD DOWN + OI UP
    LONG_EXIT         = auto()   # CVD DOWN + OI DOWN
    NEUTRAL           = auto()


# ══════════════════════════════════════════════════════════════════════════════
#  CVD State per stream (spot/perp/composite)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class CVDStream:
    """Rolling CVD state for a single symbol / exchange pair."""
    name          : str          # e.g. "delta_perp_BTCUSDT"
    exchange      : str
    symbol        : str
    maxlen        : int = 10_000

    # Rolling buffers: (ts_ms, signed_volume)
    _ticks        : deque = field(default_factory=lambda: deque(maxlen=10_000))
    # Rolling price buffer: (ts_ms, price)
    _prices       : deque = field(default_factory=lambda: deque(maxlen=10_000))

    # Cumulative value
    cvd           : float = 0.0

    # Derived metrics
    slope         : float = 0.0     # change per minute (slope_window bars)
    acceleration  : float = 0.0     # slope change
    price_divergence: float = 0.0   # normalised CVD divergence vs price direction

    freshness     : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.PERP_TRADES_CVD,
            exchange_limit_ms=TTL.DELTA_FRESHNESS,
            source_exchange="delta",
        )
    )

    def __post_init__(self) -> None:
        self._ticks = deque(maxlen=self.maxlen)
        self._prices = deque(maxlen=self.maxlen)

    def ingest_trade(
        self,
        trade      : TradeRecord,
        min_notional_usd: float,
    ) -> bool:
        """
        Add a trade to the CVD stream.
        Returns True if the trade passed filters and was counted.
        Spec §14: remove wash trades below min_notional_usd.
        """
        if trade.notional < min_notional_usd:
            return False
        signed = trade.amount if trade.side == "buy" else -trade.amount
        self._ticks.append((trade.ts_ms, signed, trade.notional))
        self._prices.append((trade.ts_ms, trade.price))
        self.cvd += signed
        self.freshness.touch()
        return True

    def compute_slope(self, window_bars: int = 60) -> float:
        """CVD slope over last N ticks (change per N trades)."""
        if len(self._ticks) < 2:
            return 0.0
        recent = list(self._ticks)[-min(window_bars, len(self._ticks)):]
        if not recent:
            return 0.0
        start_cvd = sum(t[1] for t in recent[:len(recent) // 2])
        end_cvd   = sum(t[1] for t in recent[len(recent) // 2:])
        self.slope = end_cvd - start_cvd
        return self.slope

    def compute_acceleration(self, window_bars: int = 20) -> float:
        """CVD acceleration: change in slope over recent window."""
        if len(self._ticks) < window_bars * 2:
            return 0.0
        ticks = list(self._ticks)
        mid = len(ticks) - window_bars
        if mid <= 0:
            return 0.0
        slope_recent = sum(t[1] for t in ticks[mid:])
        slope_prior  = sum(t[1] for t in ticks[max(0, mid - window_bars):mid])
        self.acceleration = slope_recent - slope_prior
        return self.acceleration

    def compute_price_divergence(self, price_window: int = 60) -> float:
        """
        Normalised divergence between price direction and CVD direction.
        +1 = price and CVD fully aligned; -1 = fully opposed.
        Positive price move + negative CVD = negative divergence (distribution).
        """
        if len(self._prices) < 2 or len(self._ticks) < 2:
            return 0.0
        prices = list(self._prices)[-min(price_window, len(self._prices)):]
        ticks  = list(self._ticks)[-min(price_window, len(self._ticks)):]

        p_start = prices[0][1]
        p_end   = prices[-1][1]
        price_chg = (p_end - p_start) / p_start if p_start > 0 else 0.0

        cvd_chg = sum(t[1] for t in ticks)
        # Normalise: if price up and cvd up → positive, price up cvd down → negative
        if abs(price_chg) < 1e-8 or cvd_chg == 0:
            return 0.0
        # sign alignment: +1 if same direction, -1 if opposite, scaled
        sign = 1.0 if (price_chg > 0 and cvd_chg > 0) or (price_chg < 0 and cvd_chg < 0) else -1.0
        self.price_divergence = sign
        return sign

    def recent_cvd_change(self, window_trades: int = 60) -> float:
        """Net CVD change over the last N trades."""
        ticks = list(self._ticks)[-window_trades:]
        return sum(t[1] for t in ticks)

    def get_status(self) -> DataStatus:
        return self.freshness.check()

    def snapshot(self) -> Dict[str, Any]:
        return {
            "name"              : self.name,
            "exchange"          : self.exchange,
            "symbol"            : self.symbol,
            "cvd"               : round(self.cvd, 6),
            "slope"             : round(self.slope, 6),
            "acceleration"      : round(self.acceleration, 6),
            "price_divergence"  : round(self.price_divergence, 4),
            "tick_count"        : len(self._ticks),
            "freshness"         : self.freshness.as_dict(),
        }


# ══════════════════════════════════════════════════════════════════════════════
#  Full CVD Result
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class CVDResult:
    asset             : str
    ts_ms             : float = field(default_factory=_now_ms)

    # Per-stream CVD values
    delta_spot_cvd    : float = 0.0
    delta_perp_cvd    : float = 0.0
    deribit_perp_cvd  : float = 0.0
    composite_cvd     : float = 0.0

    # Slope and acceleration (primary = delta perp)
    delta_perp_slope  : float = 0.0
    delta_perp_accel  : float = 0.0
    delta_spot_slope  : float = 0.0

    # Cross-stream divergences  (Spec §15)
    spot_perp_divergence    : float = 0.0  # spot_cvd - perp_cvd (normalised)
    delta_deribit_cvd_dislo : float = 0.0  # delta perp CVD vs deribit perp CVD

    # Price divergence per stream
    spot_price_divergence   : float = 0.0
    perp_price_divergence   : float = 0.0

    # OI context for CVD interpretation  (Spec §15)
    delta_perp_oi     : float = 0.0
    oi_change_pct     : float = 0.0

    # Classification
    primary_signal    : CVDSignal = CVDSignal.NEUTRAL
    spot_perp_signal  : CVDSignal = CVDSignal.NEUTRAL

    # Freshness
    delta_perp_fresh  : bool = False
    delta_spot_fresh  : bool = False
    deribit_fresh     : bool = False

    # Score contribution  (0–100, used by institutional scorer)
    cvd_score         : float = 50.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "asset"                   : self.asset,
            "ts_ms"                   : self.ts_ms,
            "delta_spot_cvd"          : round(self.delta_spot_cvd, 6),
            "delta_perp_cvd"          : round(self.delta_perp_cvd, 6),
            "deribit_perp_cvd"        : round(self.deribit_perp_cvd, 6),
            "composite_cvd"           : round(self.composite_cvd, 6),
            "delta_perp_slope"        : round(self.delta_perp_slope, 6),
            "delta_perp_accel"        : round(self.delta_perp_accel, 6),
            "delta_spot_slope"        : round(self.delta_spot_slope, 6),
            "spot_perp_divergence"    : round(self.spot_perp_divergence, 4),
            "delta_deribit_cvd_dislo" : round(self.delta_deribit_cvd_dislo, 4),
            "spot_price_divergence"   : round(self.spot_price_divergence, 4),
            "perp_price_divergence"   : round(self.perp_price_divergence, 4),
            "oi_change_pct"           : round(self.oi_change_pct, 4),
            "primary_signal"          : self.primary_signal.name,
            "spot_perp_signal"        : self.spot_perp_signal.name,
            "delta_perp_fresh"        : self.delta_perp_fresh,
            "delta_spot_fresh"        : self.delta_spot_fresh,
            "deribit_fresh"           : self.deribit_fresh,
            "cvd_score"               : round(self.cvd_score, 2),
        }


# ══════════════════════════════════════════════════════════════════════════════
#  CVD Engine
# ══════════════════════════════════════════════════════════════════════════════
class CVDEngine:
    """
    Full CVD engine per asset.  Ingests trades from Delta and Deribit adapters,
    maintains rolling CVD streams, and computes the full CVDResult on demand.

    §4.A CVD_PRIORITY: [delta_exchange, binance]
    Delta Perp CVD is execution truth.
    """

    def __init__(
        self,
        delta    : DeltaAdapter,
        deribit  : DeribitAdapter,
        asset_cfg: AssetConfig,
        analytics: Optional[AnalyticsConfig] = None,
    ) -> None:
        self._delta   = delta
        self._deribit = deribit
        self._asset   = asset_cfg
        self._cfg     = analytics or get_settings().analytics

        maxlen = self._cfg.cvd_history_maxlen

        self._delta_spot  = CVDStream(
            name=f"delta_spot_{asset_cfg.spot_symbol_delta}",
            exchange="delta", symbol=asset_cfg.spot_symbol_delta,
            maxlen=maxlen,
        )
        self._delta_perp  = CVDStream(
            name=f"delta_perp_{asset_cfg.perp_symbol_delta}",
            exchange="delta", symbol=asset_cfg.perp_symbol_delta,
            maxlen=maxlen,
        )
        self._deribit_perp = CVDStream(
            name=f"deribit_perp_{asset_cfg.perp_symbol_deribit}",
            exchange="deribit", symbol=asset_cfg.perp_symbol_deribit,
            maxlen=maxlen,
        )
        self._deribit_perp.freshness = FreshnessMeta(
            ttl_ms=TTL.PERP_TRADES_CVD,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )

        # Track previous OI for OI-change computation
        self._prev_oi : float = 0.0
        self._last_result: Optional[CVDResult] = None

    # ──────────────────────────────────────────────────────────────────────────
    #  Trade Ingestion (called by adapter callbacks)
    # ──────────────────────────────────────────────────────────────────────────
    def on_delta_trade(self, trade: TradeRecord) -> None:
        """Process a Delta trade into the appropriate CVD stream."""
        min_notional = self._asset.wash_trade_min_notional
        if trade.symbol == self._asset.perp_symbol_delta:
            self._delta_perp.ingest_trade(trade, min_notional)
        elif trade.symbol == self._asset.spot_symbol_delta:
            self._delta_spot.ingest_trade(trade, min_notional)

    def on_deribit_trade(self, trade: TradeRecord) -> None:
        """Process a Deribit trade into the deribit perp CVD stream."""
        if trade.symbol == self._asset.perp_symbol_deribit:
            self._deribit_perp.ingest_trade(trade, self._asset.wash_trade_min_notional)

    # ──────────────────────────────────────────────────────────────────────────
    #  Bulk ingest from adapter (pulls recent trades directly)
    # ──────────────────────────────────────────────────────────────────────────
    def ingest_from_adapters(self) -> None:
        """
        Pull latest trades from both adapters and update CVD streams.
        Call this on a periodic basis (e.g. every 200 ms) if not using callbacks.
        """
        min_notional = self._asset.wash_trade_min_notional

        delta_perp_trades = self._delta.get_trades(
            self._asset.perp_symbol_delta, max_age_ms=1_000.0
        )
        for t in delta_perp_trades:
            self._delta_perp.ingest_trade(t, min_notional)

        delta_spot_trades = self._delta.get_trades(
            self._asset.spot_symbol_delta, max_age_ms=1_000.0
        )
        for t in delta_spot_trades:
            self._delta_spot.ingest_trade(t, min_notional)

        deribit_perp_trades = self._deribit.get_trades(
            self._asset.perp_symbol_deribit, max_age_ms=1_000.0
        )
        for t in deribit_perp_trades:
            self._deribit_perp.ingest_trade(t, min_notional)

    # ──────────────────────────────────────────────────────────────────────────
    #  Composite CVD (§4.A composite = delta*0.70 + deribit*0.30)
    # ──────────────────────────────────────────────────────────────────────────
    def _composite_cvd(self) -> float:
        dw = float(self._cfg.composite_cvd_delta_weight)
        rw = float(self._cfg.composite_cvd_deribit_weight)
        total_w = dw + rw
        if total_w <= 0:
            return self._delta_perp.cvd
        return (self._delta_perp.cvd * dw + self._deribit_perp.cvd * rw) / total_w

    # ──────────────────────────────────────────────────────────────────────────
    #  CVD + OI Confirmation  (Spec §15)
    # ──────────────────────────────────────────────────────────────────────────
    def _oi_signal(self, cvd_change: float, oi_change_pct: float) -> CVDSignal:
        if cvd_change > 0:
            if oi_change_pct > 0:
                return CVDSignal.NEW_LONGS
            elif oi_change_pct < 0:
                return CVDSignal.SHORT_COVERING
        elif cvd_change < 0:
            if oi_change_pct > 0:
                return CVDSignal.NEW_SHORTS
            elif oi_change_pct < 0:
                return CVDSignal.LONG_EXIT
        return CVDSignal.NEUTRAL

    # ──────────────────────────────────────────────────────────────────────────
    #  Primary Signal Classification  (Spec §14)
    # ──────────────────────────────────────────────────────────────────────────
    def _classify_primary_signal(
        self,
        perp_slope   : float,
        spot_slope   : float,
        price_div    : float,
        perp_accel   : float,
    ) -> CVDSignal:
        """
        Spec §14:
          Price UP + Spot CVD UP + Perp CVD UP = Real buying
          Price UP + CVD DOWN                  = Exhaustion / Distribution
        """
        perp_up   = perp_slope > 0
        spot_up   = spot_slope > 0
        diverging = price_div < -0.3    # price and CVD moving opposite

        if perp_up and spot_up and not diverging:
            return CVDSignal.REAL_BUYING
        if (not perp_up) and (not spot_up) and not diverging:
            return CVDSignal.REAL_SELLING
        if diverging:
            return CVDSignal.EXHAUSTION
        return CVDSignal.NEUTRAL

    # ──────────────────────────────────────────────────────────────────────────
    #  Spot vs Perp Divergence  (Spec §15)
    # ──────────────────────────────────────────────────────────────────────────
    def _classify_spot_perp_signal(
        self,
        spot_slope: float,
        perp_slope: float,
    ) -> CVDSignal:
        """
        Spec §15:
          Spot CVD ↑, Perp CVD ↓ → Spot accumulation, Perp short covering → Bullish
          Perp CVD ↑, Spot CVD ↓ → Perp-led pump, spot lagging             → Trap risk
        """
        if spot_slope > 0 and perp_slope < 0:
            return CVDSignal.ABSORPTION
        if perp_slope > 0 and spot_slope < 0:
            return CVDSignal.TRAP
        return CVDSignal.NEUTRAL

    # ──────────────────────────────────────────────────────────────────────────
    #  Score Computation
    # ──────────────────────────────────────────────────────────────────────────
    def _compute_cvd_score(self, result: CVDResult) -> float:
        score = 50.0

        if result.primary_signal == CVDSignal.REAL_BUYING:
            score += 20.0
        elif result.primary_signal == CVDSignal.REAL_SELLING:
            score -= 20.0
        elif result.primary_signal == CVDSignal.EXHAUSTION:
            score -= 15.0
        elif result.primary_signal == CVDSignal.SHORT_COVERING:
            score += 10.0

        if result.spot_perp_signal == CVDSignal.ABSORPTION:
            score += 15.0
        elif result.spot_perp_signal == CVDSignal.TRAP:
            score -= 15.0

        # Acceleration bonus
        if result.delta_perp_accel > 0 and result.primary_signal == CVDSignal.REAL_BUYING:
            score += 8.0
        elif result.delta_perp_accel < 0 and result.primary_signal == CVDSignal.REAL_SELLING:
            score -= 8.0

        # OI confirmation
        if result.primary_signal in (CVDSignal.NEW_LONGS, CVDSignal.SHORT_COVERING):
            score += 5.0
        elif result.primary_signal in (CVDSignal.NEW_SHORTS, CVDSignal.LONG_EXIT):
            score -= 5.0

        # Freshness penalty
        if not result.delta_perp_fresh:
            score -= 20.0

        return max(0.0, min(100.0, score))

    # ──────────────────────────────────────────────────────────────────────────
    #  Main Compute
    # ──────────────────────────────────────────────────────────────────────────
    def compute(self) -> CVDResult:
        """
        Compute full CVD result.  Call after ingest_from_adapters() or after
        processing individual trade callbacks.
        """
        result = CVDResult(asset=self._asset.symbol, ts_ms=_now_ms())

        slope_win  = self._cfg.cvd_slope_window
        accel_win  = self._cfg.cvd_accel_window
        price_win  = self._cfg.cvd_price_window

        result.delta_perp_cvd   = self._delta_perp.cvd
        result.delta_spot_cvd   = self._delta_spot.cvd
        result.deribit_perp_cvd = self._deribit_perp.cvd
        result.composite_cvd    = self._composite_cvd()

        result.delta_perp_slope  = self._delta_perp.compute_slope(slope_win)
        result.delta_perp_accel  = self._delta_perp.compute_acceleration(accel_win)
        result.delta_spot_slope  = self._delta_spot.compute_slope(slope_win)

        result.spot_price_divergence = self._delta_spot.compute_price_divergence(price_win)
        result.perp_price_divergence = self._delta_perp.compute_price_divergence(price_win)

        # Spot vs Perp CVD divergence (Spec §15)
        sp = result.delta_spot_cvd
        pp = result.delta_perp_cvd
        denominator = max(abs(sp), abs(pp), 1.0)
        result.spot_perp_divergence = (sp - pp) / denominator

        # Delta vs Deribit CVD dislocation (Spec §15)
        if abs(self._deribit_perp.cvd) > 1e-8:
            result.delta_deribit_cvd_dislo = (
                (self._delta_perp.cvd - self._deribit_perp.cvd)
                / abs(self._deribit_perp.cvd) * 100.0
            )

        # OI from Delta adapter
        oi_snap, oi_status = self._delta.get_oi(self._asset.perp_symbol_delta)
        if oi_snap and oi_status == DataStatus.VALID:
            current_oi = oi_snap.oi_usd
            result.delta_perp_oi = current_oi
            if self._prev_oi > 0 and current_oi > 0:
                result.oi_change_pct = (current_oi - self._prev_oi) / self._prev_oi * 100.0
            self._prev_oi = current_oi

        # Freshness checks
        result.delta_perp_fresh  = bool(
            self._delta_perp._ticks
            and self._delta.trade_channel_healthy(self._asset.perp_symbol_delta)
        )
        result.delta_spot_fresh  = self._delta_spot.get_status() == DataStatus.VALID
        result.deribit_fresh     = self._deribit_perp.get_status() == DataStatus.VALID

        # Signal classification
        result.primary_signal = self._classify_primary_signal(
            perp_slope=result.delta_perp_slope,
            spot_slope=result.delta_spot_slope,
            price_div=result.perp_price_divergence,
            perp_accel=result.delta_perp_accel,
        )
        result.spot_perp_signal = self._classify_spot_perp_signal(
            spot_slope=result.delta_spot_slope,
            perp_slope=result.delta_perp_slope,
        )

        # Upgrade primary signal with OI context
        if result.primary_signal == CVDSignal.REAL_BUYING and oi_snap and oi_status == DataStatus.VALID:
            oi_sig = self._oi_signal(result.delta_perp_slope, result.oi_change_pct)
            if oi_sig in (CVDSignal.NEW_LONGS, CVDSignal.SHORT_COVERING):
                result.primary_signal = oi_sig

        result.cvd_score = self._compute_cvd_score(result)

        logger.debug(
            "CVD [%s]: perp=%.2f spot=%.2f composite=%.2f "
            "slope=%.4f signal=%s spot_perp=%s score=%.1f",
            self._asset.symbol,
            result.delta_perp_cvd, result.delta_spot_cvd, result.composite_cvd,
            result.delta_perp_slope,
            result.primary_signal.name, result.spot_perp_signal.name,
            result.cvd_score,
        )

        self._last_result = result
        return result

    @property
    def last_result(self) -> Optional[CVDResult]:
        return self._last_result

    def get_delta_perp_cvd(self) -> float:
        return self._delta_perp.cvd

    def get_delta_spot_cvd(self) -> float:
        return self._delta_spot.cvd

    def is_fresh(self) -> bool:
        return self._delta_perp.get_status() == DataStatus.VALID

    def stream_snapshots(self) -> Dict[str, Any]:
        return {
            "delta_perp"  : self._delta_perp.snapshot(),
            "delta_spot"  : self._delta_spot.snapshot(),
            "deribit_perp": self._deribit_perp.snapshot(),
        }

    def reset(self) -> None:
        """Reset all CVD streams — used on kill-switch re-arm."""
        self._delta_perp.cvd  = 0.0
        self._delta_spot.cvd  = 0.0
        self._deribit_perp.cvd = 0.0
        self._delta_perp._ticks.clear()
        self._delta_spot._ticks.clear()
        self._deribit_perp._ticks.clear()
        self._prev_oi = 0.0
        logger.info("CVDEngine [%s] reset", self._asset.symbol)
