"""
V3.2 Institutional-Grade Crypto Trading System
Data Collector — Production Grade
Exchanges : Deribit (Primary Intelligence) | Delta Exchange (Primary Execution)
            Binance (Secondary CVD/OB)     | Coinbase (Spot Reference)
Data Sources: GEX · Vanna · Charm · IV-Skew · CVD · Market Regimes ·
              OI/Funding · Liquidations · Order-Flow (8 families)
Author: V3.2 Quant Systems
"""

from __future__ import annotations

import asyncio
import aiohttp
import ccxt.pro as ccxtpro
import logging
import math
import os
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np
from scipy.optimize import brentq
from scipy.stats import norm

# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
log = logging.getLogger("v32.data_collector")

# ─────────────────────────────────────────────
# CONSTANTS — V3.2 DATA TTL (seconds)
# ─────────────────────────────────────────────
TTL = {
    "spot_price":       0.50,
    "spot_ob":          0.50,
    "spot_cvd":         1.00,
    "perp_price":       0.50,
    "perp_ob":          0.50,
    "perp_cvd":         1.00,
    "options_chain":    5.00,
    "options_flow":     2.00,
    "liquidations":     2.00,
    "oi":              10.00,
    "funding":         30.00,
}

# Options contract multiplier (BTC = 1 BTC per contract)
CONTRACT_MULTIPLIER = {"BTC": 1.0, "ETH": 1.0}

# Deribit REST base
DERIBIT_BASE = "https://www.deribit.com/api/v2"

# Delta Exchange REST base
DELTA_BASE = "https://api.delta.exchange/v2"

# Min notional for block-trade / large-player detection (USD)
BLOCK_TRADE_THRESHOLD_USD = 100_000

# Min OI for option strike to be included in GEX
MIN_OI_THRESHOLD = 10  # contracts

# Trade size filter for CVD (removes micro/wash trades)
MIN_TRADE_USD = 500

# ─────────────────────────────────────────────
# ENUMS
# ─────────────────────────────────────────────
class DataState(Enum):
    VALID      = "VALID"
    STALE      = "STALE"
    MISSING    = "MISSING"
    INVALID    = "INVALID"
    CONFLICTED = "CONFLICTED"
    DEGRADED   = "DEGRADED"


class EventType(Enum):
    TRADE                = "TRADE"
    ORDERBOOK_UPDATE     = "ORDERBOOK_UPDATE"
    TICKER               = "TICKER"
    OPTIONS_UPDATE       = "OPTIONS_UPDATE"
    OI_UPDATE            = "OI_UPDATE"
    FUNDING_UPDATE       = "FUNDING_UPDATE"
    LIQUIDATION          = "LIQUIDATION"
    MARKET_STATUS        = "MARKET_STATUS"
    SIGNAL               = "SIGNAL"
    RISK_EVENT           = "RISK_EVENT"
    EXECUTION_EVENT      = "EXECUTION_EVENT"
    CROSS_EXCHANGE_ANALYSIS = "CROSS_EXCHANGE_ANALYSIS"
    DATA_QUALITY         = "DATA_QUALITY"
    GEX_UPDATE           = "GEX_UPDATE"
    CVD_UPDATE           = "CVD_UPDATE"
    REGIME_UPDATE        = "REGIME_UPDATE"


class MarketRegime(Enum):
    TRENDING         = "TRENDING"
    MEAN_REVERSION   = "MEAN_REVERSION"
    HIGH_VOLATILITY  = "HIGH_VOLATILITY"
    LOW_VOLATILITY   = "LOW_VOLATILITY"
    EXPIRY_DAY       = "EXPIRY_DAY"
    UNKNOWN          = "UNKNOWN"


# ─────────────────────────────────────────────
# DATACLASSES
# ─────────────────────────────────────────────
@dataclass
class MarketEvent:
    event_type:         EventType
    exchange:           str
    asset:              str           # BTC / ETH
    market_type:        str           # spot / perp / option
    symbol:             str
    sequence_id:        int
    timestamp:          float         # exchange timestamp (UTC epoch s)
    received_timestamp: float         # system time of receipt
    payload:            Dict[str, Any] = field(default_factory=dict)


@dataclass
class OptionStrike:
    instrument:   str
    expiry_ts:    float          # UTC epoch seconds
    strike:       float
    option_type:  str            # 'C' or 'P'
    oi:           float          # open interest in contracts
    volume_24h:   float
    mark_price:   float          # USD
    mark_iv:      float          # annualised decimal
    bid:          float
    ask:          float
    underlying:   float          # spot price
    # BS-derived Greeks (we recompute for Vanna / Charm)
    delta:        float = 0.0
    gamma:        float = 0.0
    vega:         float = 0.0
    theta:        float = 0.0
    vanna:        float = 0.0
    charm:        float = 0.0
    gex_usd:      float = 0.0    # GEX contribution in USD


@dataclass
class GEXSnapshot:
    asset:             str
    timestamp:         float
    spot_price:        float
    net_gex_usd:       float        # total net GEX across all strikes
    call_gex_usd:      float
    put_gex_usd:       float
    gamma_flip_level:  float        # strike price where net GEX = 0
    net_vanna_usd:     float        # Vanna exposure
    net_charm_usd:     float        # Charm exposure
    iv_skew_25d:       float        # 25-delta risk reversal (call IV - put IV)
    iv_atm:            float        # ATM IV
    iv_rank:           float        # 0-100
    gex_by_strike:     Dict[float, float] = field(default_factory=dict)
    state:             DataState = DataState.VALID
    exchange:          str = "deribit"


@dataclass
class CVDSnapshot:
    asset:           str
    exchange:        str
    market_type:     str            # spot / perp
    timestamp:       float
    cvd:             float          # cumulative value
    cvd_slope:       float          # linear-regression slope (last 60 trades)
    cvd_acceleration:float          # delta of slope
    price:           float
    buy_volume:      float
    sell_volume:     float
    state:           DataState = DataState.VALID


@dataclass
class OIFundingSnapshot:
    asset:           str
    exchange:        str
    timestamp:       float
    oi:              float          # USD notional
    oi_change_pct:   float          # vs previous snapshot
    funding_rate:    float          # per 8h (decimal)
    funding_trend:   float          # slope of last 5 funding rates
    basis:           float          # (perp_price - spot_price) / spot_price
    perp_price:      float
    spot_price:      float
    state:           DataState = DataState.VALID


@dataclass
class LiquidationEvent:
    asset:          str
    exchange:       str
    timestamp:      float
    side:           str             # 'long' or 'short'
    qty:            float           # contracts
    price:          float
    notional_usd:   float


@dataclass
class OrderFlowSnapshot:
    asset:            str
    exchange:         str
    timestamp:        float
    bid_depth_usd:    float
    ask_depth_usd:    float
    imbalance:        float         # (bid - ask) / (bid + ask), range -1 to +1
    aggressive_buy_usd:   float     # last 60s
    aggressive_sell_usd:  float
    sweep_detected:   bool
    sweep_direction:  str           # 'buy' or 'sell' or ''
    large_trade_count:int           # trades > BLOCK_TRADE_THRESHOLD_USD in last 60s
    orderflow_score:  float         # -100 to +100
    state:            DataState = DataState.VALID


@dataclass
class DataQualityReport:
    timestamp:       float
    overall_score:   float          # 0-100
    per_source:      Dict[str, float] = field(default_factory=dict)
    per_source_state:Dict[str, DataState] = field(default_factory=dict)
    critical_stale:  bool = False   # ANY critical source is stale/missing


# ─────────────────────────────────────────────
# BLACK-SCHOLES UTILITIES
# ─────────────────────────────────────────────
def _bs_d1_d2(S: float, K: float, T: float, r: float, sigma: float) -> Tuple[float, float]:
    d1 = (math.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    return d1, d2


def black_scholes_greeks(
    S: float, K: float, T: float, r: float, sigma: float, option_type: str = "C"
) -> Optional[Dict[str, float]]:
    """
    Full analytical Black-Scholes greeks.
    T in years, sigma annualised.  Returns None on degenerate inputs.
    """
    if T <= 1e-6 or sigma <= 1e-6 or S <= 0 or K <= 0:
        return None
    try:
        d1, d2 = _bs_d1_d2(S, K, T, r, sigma)
        n_d1 = norm.pdf(d1)

        if option_type == "C":
            delta = norm.cdf(d1)
        else:
            delta = norm.cdf(d1) - 1.0

        gamma  = n_d1 / (S * sigma * math.sqrt(T))
        vega   = S * n_d1 * math.sqrt(T) / 100.0   # per 1% IV move
        theta  = (-(S * n_d1 * sigma) / (2.0 * math.sqrt(T)) -
                  r * K * math.exp(-r * T) * norm.cdf(d2)) / 365.0

        # Vanna  = d²V / (dS dσ)  =  –N'(d1)·d2 / σ
        vanna  = -n_d1 * d2 / sigma

        # Charm  = –dΔ/dt  (annualised)
        # = –N'(d1) * [2rT – d2·σ√T] / (2T·σ√T)
        denom_charm = 2.0 * T * sigma * math.sqrt(T)
        if abs(denom_charm) > 1e-12:
            charm = -n_d1 * (2.0 * r * T - d2 * sigma * math.sqrt(T)) / denom_charm
        else:
            charm = 0.0

        return {
            "delta": delta, "gamma": gamma, "vega": vega, "theta": theta,
            "vanna": vanna, "charm": charm, "d1": d1, "d2": d2,
        }
    except Exception:
        return None


def implied_vol(
    market_price: float, S: float, K: float, T: float, r: float, option_type: str = "C"
) -> Optional[float]:
    """
    IV via Brent's method.  Returns None when inputs are degenerate or solver fails.
    """
    if T <= 1e-6 or market_price <= 0 or S <= 0 or K <= 0:
        return None

    intrinsic = max(0.0, (S - K) if option_type == "C" else (K - S))
    if market_price < intrinsic - 1.0:
        return None

    def objective(sigma: float) -> float:
        g = black_scholes_greeks(S, K, T, r, sigma, option_type)
        if g is None:
            return -market_price
        bs_price = (
            (S * norm.cdf(g["d1"]) - K * math.exp(-r * T) * norm.cdf(g["d2"]))
            if option_type == "C"
            else (K * math.exp(-r * T) * norm.cdf(-g["d2"]) - S * norm.cdf(-g["d1"]))
        )
        return bs_price - market_price

    try:
        return brentq(objective, 0.001, 10.0, xtol=1e-7, maxiter=200)
    except Exception:
        return None


# ─────────────────────────────────────────────
# CVD CALCULATOR
# ─────────────────────────────────────────────
class CVDCalculator:
    """
    Maintains per-exchange per-market CVD.
    Slope computed via least-squares on the last `slope_window` data points.
    """

    def __init__(self, window: int = 500, slope_window: int = 60):
        self._window       = window
        self._slope_window = slope_window
        # keyed by (exchange, asset, market_type)
        self._cvd:            Dict[tuple, float]          = defaultdict(float)
        self._buy_vol:        Dict[tuple, float]          = defaultdict(float)
        self._sell_vol:       Dict[tuple, float]          = defaultdict(float)
        self._slope_history:  Dict[tuple, Deque[float]]   = defaultdict(lambda: deque(maxlen=slope_window))
        self._price_history:  Dict[tuple, Deque[float]]   = defaultdict(lambda: deque(maxlen=slope_window))
        self._prev_slope:     Dict[tuple, float]          = defaultdict(float)
        self._last_ts:        Dict[tuple, float]          = defaultdict(float)

    def process_trade(
        self,
        exchange: str,
        asset: str,
        market_type: str,
        side: str,        # 'buy' or 'sell'
        qty: float,       # base currency
        price: float,
        timestamp: float,
    ) -> Optional[CVDSnapshot]:
        key = (exchange, asset, market_type)
        notional = qty * price
        if notional < MIN_TRADE_USD:
            return None  # filter micro/wash trades

        signed_vol = qty if side == "buy" else -qty
        self._cvd[key]      += signed_vol
        self._buy_vol[key]  += qty if side == "buy" else 0.0
        self._sell_vol[key] += qty if side == "sell" else 0.0

        self._slope_history[key].append(self._cvd[key])
        self._price_history[key].append(price)
        self._last_ts[key]   = timestamp

        slope, acceleration = self._compute_slope_accel(key)
        return CVDSnapshot(
            asset=asset, exchange=exchange, market_type=market_type,
            timestamp=timestamp,
            cvd=self._cvd[key],
            cvd_slope=slope,
            cvd_acceleration=acceleration,
            price=price,
            buy_volume=self._buy_vol[key],
            sell_volume=self._sell_vol[key],
            state=DataState.VALID,
        )

    def _compute_slope_accel(self, key: tuple) -> Tuple[float, float]:
        vals = list(self._slope_history[key])
        n = len(vals)
        if n < 4:
            return 0.0, 0.0
        x = np.arange(n, dtype=float)
        slope = float(np.polyfit(x, vals, 1)[0])
        accel = slope - self._prev_slope[key]
        self._prev_slope[key] = slope
        return slope, accel


# ─────────────────────────────────────────────
# OPTIONS CHAIN PROCESSOR  (GEX / Vanna / Charm / IV-Skew)
# ─────────────────────────────────────────────
class OptionsChainProcessor:
    """
    Processes a full options chain (list[OptionStrike]) into
    GEX, Vanna, Charm, and IV-Skew snapshots.
    Stores rolling IV history for IV-Rank calculation.
    """

    _IV_RANK_WINDOW = 252   # trading days

    def __init__(self, asset: str, risk_free_rate: float = 0.05):
        self.asset  = asset
        self.r      = risk_free_rate
        # 252-day rolling ATM IV for rank
        self._iv_history: Deque[float] = deque(maxlen=self._IV_RANK_WINDOW)

    def process(self, chain: List[OptionStrike], spot: float) -> Optional[GEXSnapshot]:
        if not chain or spot <= 0:
            return None

        multiplier = CONTRACT_MULTIPLIER.get(self.asset, 1.0)
        now = time.time()

        net_gex   = 0.0
        call_gex  = 0.0
        put_gex   = 0.0
        net_vanna = 0.0
        net_charm = 0.0
        gex_by_strike: Dict[float, float] = defaultdict(float)

        call_ivs_by_delta: List[Tuple[float, float]] = []   # (delta, iv)
        put_ivs_by_delta:  List[Tuple[float, float]] = []
        atm_ivs:           List[float]                = []

        for opt in chain:
            T = (opt.expiry_ts - now) / 86400.0 / 365.0
            if T < 1.0 / 365.0:          # skip < 24h
                continue
            if T > 90.0 / 365.0:         # skip > 90 days
                continue
            if opt.oi < MIN_OI_THRESHOLD:
                continue

            iv = opt.mark_iv if opt.mark_iv > 0.001 else implied_vol(
                opt.mark_price, spot, opt.strike, T, self.r, opt.option_type
            )
            if iv is None or iv <= 0.001:
                continue

            g = black_scholes_greeks(spot, opt.strike, T, self.r, iv, opt.option_type)
            if g is None:
                continue

            # Assign computed greeks back
            opt.delta  = g["delta"]
            opt.gamma  = g["gamma"]
            opt.vanna  = g["vanna"]
            opt.charm  = g["charm"]

            # GEX per strike (USD)
            # Net GEX: calls positive, puts negative (standard dealer-short assumption)
            gex_strike = g["gamma"] * opt.oi * multiplier * (spot ** 2)
            if opt.option_type == "C":
                opt.gex_usd  = gex_strike
                call_gex    += gex_strike
            else:
                opt.gex_usd  = -gex_strike
                put_gex     -= gex_strike
            gex_by_strike[opt.strike] += opt.gex_usd
            net_gex += opt.gex_usd

            # Vanna / Charm exposure (USD notional)
            vanna_usd = g["vanna"] * opt.oi * multiplier * spot
            charm_usd = g["charm"] * opt.oi * multiplier * spot
            net_vanna += vanna_usd
            net_charm += charm_usd

            # Collect for skew
            abs_delta = abs(g["delta"])
            if 0.20 <= abs_delta <= 0.30:    # 25-delta range
                if opt.option_type == "C":
                    call_ivs_by_delta.append((abs_delta, iv))
                else:
                    put_ivs_by_delta.append((abs_delta, iv))
            if 0.45 <= abs_delta <= 0.55:    # ATM range
                atm_ivs.append(iv)

        # Gamma Flip Level (interpolate across sorted strikes)
        gamma_flip = self._find_gamma_flip(gex_by_strike, spot)

        # 25-delta IV skew  (call_iv - put_iv);  positive = call skew
        skew_25d = 0.0
        if call_ivs_by_delta and put_ivs_by_delta:
            avg_call_iv = np.mean([iv for _, iv in call_ivs_by_delta])
            avg_put_iv  = np.mean([iv for _, iv in put_ivs_by_delta])
            skew_25d    = avg_call_iv - avg_put_iv

        # ATM IV and IV Rank
        iv_atm = float(np.mean(atm_ivs)) if atm_ivs else 0.0
        if iv_atm > 0:
            self._iv_history.append(iv_atm)
        iv_rank = self._iv_rank(iv_atm)

        return GEXSnapshot(
            asset=self.asset, timestamp=now, spot_price=spot,
            net_gex_usd=net_gex, call_gex_usd=call_gex, put_gex_usd=put_gex,
            gamma_flip_level=gamma_flip,
            net_vanna_usd=net_vanna, net_charm_usd=net_charm,
            iv_skew_25d=skew_25d, iv_atm=iv_atm, iv_rank=iv_rank,
            gex_by_strike=dict(gex_by_strike),
            state=DataState.VALID,
        )

    @staticmethod
    def _find_gamma_flip(gex_by_strike: Dict[float, float], spot: float) -> float:
        """
        Interpolate the strike level where cumulative GEX crosses zero,
        starting from ATM moving outward.
        """
        if not gex_by_strike:
            return spot
        strikes = sorted(gex_by_strike.keys())
        # Compute cumulative GEX from lowest strike
        cumulative = 0.0
        prev_strike, prev_cum = strikes[0], 0.0
        for s in strikes:
            cumulative += gex_by_strike[s]
            if prev_cum != 0 and np.sign(cumulative) != np.sign(prev_cum):
                # Linear interpolation
                frac = abs(prev_cum) / (abs(prev_cum) + abs(cumulative))
                return prev_strike + frac * (s - prev_strike)
            prev_strike, prev_cum = s, cumulative
        return spot  # no flip found

    def _iv_rank(self, current_iv: float) -> float:
        if len(self._iv_history) < 10 or current_iv <= 0:
            return 50.0
        min_iv = min(self._iv_history)
        max_iv = max(self._iv_history)
        if max_iv <= min_iv:
            return 50.0
        return 100.0 * (current_iv - min_iv) / (max_iv - min_iv)


# ─────────────────────────────────────────────
# REGIME CLASSIFIER
# ─────────────────────────────────────────────
class RegimeClassifier:
    """
    Classifies market regime using ADX + GEX + IV Rank.
    ADX is computed from a rolling OHLCV price series.
    """
    _ADX_PERIOD = 14

    def __init__(self):
        self._highs:  Deque[float] = deque(maxlen=100)
        self._lows:   Deque[float] = deque(maxlen=100)
        self._closes: Deque[float] = deque(maxlen=100)

    def update_ohlcv(self, high: float, low: float, close: float) -> None:
        self._highs.append(high)
        self._lows.append(low)
        self._closes.append(close)

    def classify(
        self,
        gex: Optional[GEXSnapshot],
        next_expiry_hours: float,
    ) -> Tuple[MarketRegime, Dict[str, float]]:
        """Returns (regime, metrics_dict)."""
        metrics: Dict[str, float] = {}

        iv_rank    = gex.iv_rank if gex else 50.0
        net_gex    = gex.net_gex_usd if gex else 0.0
        gamma_flip = gex.gamma_flip_level if gex else 0.0
        spot       = gex.spot_price if gex else 0.0

        adx = self._compute_adx()
        metrics["adx"] = adx
        metrics["iv_rank"] = iv_rank
        metrics["net_gex_usd"] = net_gex

        # Priority 1: Expiry Day
        if next_expiry_hours <= 24.0:
            return MarketRegime.EXPIRY_DAY, metrics

        # Priority 2: High / Low Volatility by IV Rank
        if iv_rank > 70.0:
            return MarketRegime.HIGH_VOLATILITY, metrics
        if iv_rank < 30.0:
            return MarketRegime.LOW_VOLATILITY, metrics

        # Priority 3: Trending vs Mean-Reversion via ADX + GEX
        if adx > 25.0 and net_gex < 0:          # negative GEX = trending
            return MarketRegime.TRENDING, metrics
        if adx <= 25.0 and net_gex > 0 and spot > 0 and abs(spot - gamma_flip) / spot < 0.02:
            return MarketRegime.MEAN_REVERSION, metrics
        if adx > 25.0:
            return MarketRegime.TRENDING, metrics

        return MarketRegime.MEAN_REVERSION, metrics

    def _compute_adx(self) -> float:
        n = self._ADX_PERIOD
        h = list(self._highs)
        l = list(self._lows)
        c = list(self._closes)
        if len(c) < n + 1:
            return 15.0  # neutral default

        # True Range
        tr_arr, dm_plus, dm_minus = [], [], []
        for i in range(1, len(c)):
            tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
            tr_arr.append(tr)
            dmp = max(h[i] - h[i - 1], 0) if (h[i] - h[i - 1]) > (l[i - 1] - l[i]) else 0
            dmm = max(l[i - 1] - l[i], 0) if (l[i - 1] - l[i]) > (h[i] - h[i - 1]) else 0
            dm_plus.append(dmp)
            dm_minus.append(dmm)

        def ema_smooth(arr, period):
            result = [sum(arr[:period]) / period]
            for v in arr[period:]:
                result.append(result[-1] - result[-1] / period + v)
            return result

        atr    = ema_smooth(tr_arr, n)
        di_p   = ema_smooth(dm_plus, n)
        di_m   = ema_smooth(dm_minus, n)
        if len(atr) < n:
            return 15.0

        dx_vals = []
        for i in range(len(atr)):
            atr_v = atr[i]
            if atr_v == 0:
                continue
            dip = 100.0 * di_p[i] / atr_v
            dim = 100.0 * di_m[i] / atr_v
            dx  = 100.0 * abs(dip - dim) / (dip + dim) if (dip + dim) > 0 else 0.0
            dx_vals.append(dx)
        if not dx_vals:
            return 15.0
        return float(np.mean(dx_vals[-n:]))


# ─────────────────────────────────────────────
# LIQUIDATION TRACKER
# ─────────────────────────────────────────────
class LiquidationTracker:
    _CASCADE_WINDOW_S = 60.0
    _CASCADE_MIN_COUNT = 3

    def __init__(self):
        self._events: Deque[LiquidationEvent] = deque(maxlen=1000)

    def add(self, event: LiquidationEvent) -> None:
        self._events.append(event)

    def cascade_detected(self) -> Tuple[bool, str, float]:
        """Returns (is_cascade, direction, total_notional)."""
        now = time.time()
        recent = [e for e in self._events if now - e.timestamp <= self._CASCADE_WINDOW_S]
        long_liqs = [e for e in recent if e.side == "long"]
        short_liqs = [e for e in recent if e.side == "short"]

        if len(long_liqs) >= self._CASCADE_MIN_COUNT:
            notional = sum(e.notional_usd for e in long_liqs)
            return True, "long", notional
        if len(short_liqs) >= self._CASCADE_MIN_COUNT:
            notional = sum(e.notional_usd for e in short_liqs)
            return True, "short", notional
        return False, "", 0.0

    def stats_window(self, window_s: float = 300.0) -> Dict[str, float]:
        now = time.time()
        recent = [e for e in self._events if now - e.timestamp <= window_s]
        long_vol  = sum(e.notional_usd for e in recent if e.side == "long")
        short_vol = sum(e.notional_usd for e in recent if e.side == "short")
        return {"long_liq_usd": long_vol, "short_liq_usd": short_vol, "count": len(recent)}


# ─────────────────────────────────────────────
# ORDER-FLOW ANALYZER
# ─────────────────────────────────────────────
class OrderFlowAnalyzer:
    """
    Tracks aggressive trades, book imbalance, sweep detection.
    Outputs ORDERFLOW_SCORE -100 to +100.
    """
    _WINDOW_S = 60.0
    _SWEEP_WINDOW_MS = 500.0

    def __init__(self):
        self._trades:     Deque[Dict]   = deque(maxlen=5000)
        self._ob_bids:    Dict[float, float] = {}
        self._ob_asks:    Dict[float, float] = {}
        self._sweep_buf:  Deque[Dict]   = deque(maxlen=200)

    def update_orderbook(self, bids: List[List[float]], asks: List[List[float]]) -> None:
        self._ob_bids = {b[0]: b[1] for b in bids}
        self._ob_asks = {a[0]: a[1] for a in asks}

    def add_trade(self, trade: Dict) -> None:
        self._trades.append(trade)
        self._sweep_buf.append(trade)
        # Purge old sweep buffer
        now = trade.get("timestamp", time.time() * 1000)
        while self._sweep_buf and now - self._sweep_buf[0].get("timestamp", now) > self._SWEEP_WINDOW_MS:
            self._sweep_buf.popleft()

    def compute(self, asset: str, exchange: str) -> OrderFlowSnapshot:
        now = time.time()
        window_start = now - self._WINDOW_S

        recent = [t for t in self._trades if t.get("timestamp", 0) / 1000 >= window_start]
        agg_buy  = sum(t["amount"] * t["price"] for t in recent if t.get("side") == "buy")
        agg_sell = sum(t["amount"] * t["price"] for t in recent if t.get("side") == "sell")
        large_cnt = sum(
            1 for t in recent
            if t["amount"] * t["price"] >= BLOCK_TRADE_THRESHOLD_USD
        )

        # Order book depth within 1%
        best_bid = max(self._ob_bids.keys(), default=0.0)
        best_ask = min(self._ob_asks.keys(), default=0.0) if self._ob_asks else 0.0
        mid = (best_bid + best_ask) / 2.0 if best_bid and best_ask else 0.0

        bid_depth = sum(
            p * q for p, q in self._ob_bids.items()
            if mid > 0 and p >= mid * 0.99
        )
        ask_depth = sum(
            p * q for p, q in self._ob_asks.items()
            if mid > 0 and p <= mid * 1.01
        )
        total_depth = bid_depth + ask_depth
        imbalance = (bid_depth - ask_depth) / total_depth if total_depth > 0 else 0.0

        # Sweep detection: >=3 trades hitting same side within SWEEP_WINDOW_MS
        sweep, sweep_dir = False, ""
        if len(self._sweep_buf) >= 3:
            buf_buys  = sum(1 for t in self._sweep_buf if t.get("side") == "buy")
            buf_sells = sum(1 for t in self._sweep_buf if t.get("side") == "sell")
            if buf_buys >= 3 and buf_buys > buf_sells * 2:
                sweep, sweep_dir = True, "buy"
            elif buf_sells >= 3 and buf_sells > buf_buys * 2:
                sweep, sweep_dir = True, "sell"

        # ORDERFLOW_SCORE: blend of imbalance + aggressive flow + large trade direction
        flow_ratio = (agg_buy - agg_sell) / (agg_buy + agg_sell + 1e-9)
        large_score = min(large_cnt * 10.0, 30.0) * (1.0 if flow_ratio > 0 else -1.0)
        sweep_bonus = 20.0 if sweep and sweep_dir == "buy" else (-20.0 if sweep and sweep_dir == "sell" else 0.0)
        raw_score = (imbalance * 30.0 + flow_ratio * 50.0 + large_score + sweep_bonus)
        score = max(-100.0, min(100.0, raw_score))

        return OrderFlowSnapshot(
            asset=asset, exchange=exchange, timestamp=now,
            bid_depth_usd=bid_depth, ask_depth_usd=ask_depth,
            imbalance=imbalance,
            aggressive_buy_usd=agg_buy, aggressive_sell_usd=agg_sell,
            sweep_detected=sweep, sweep_direction=sweep_dir,
            large_trade_count=large_cnt, orderflow_score=score,
            state=DataState.VALID,
        )


# ─────────────────────────────────────────────
# DATA QUALITY ENGINE
# ─────────────────────────────────────────────
class DataQualityEngine:
    """
    Tracks last update timestamps per source.
    Scores 0-100 weighted by source importance.
    Critical failure = overall_score < 50 or any critical source STALE/MISSING.
    """
    _WEIGHTS = {
        "deribit_options":   20,
        "delta_perp_cvd":    15,
        "deribit_cvd":       10,
        "binance_spot_cvd":  10,
        "delta_ob":          10,
        "delta_oi_funding":  10,
        "deribit_oi":         5,
        "liquidations":       5,
        "delta_ticker":       5,
        "deribit_ticker":     5,
        "regime":             5,
    }
    _CRITICAL = {"deribit_options", "delta_perp_cvd", "delta_ob", "delta_ticker"}

    def __init__(self):
        self._last_update: Dict[str, float] = {}

    def touch(self, source: str) -> None:
        self._last_update[source] = time.time()

    def score(self) -> DataQualityReport:
        now = time.time()
        per_source: Dict[str, float] = {}
        per_state:  Dict[str, DataState] = {}
        total_weight = sum(self._WEIGHTS.values())
        weighted_score = 0.0
        critical_stale = False

        for source, weight in self._WEIGHTS.items():
            last = self._last_update.get(source)
            ttl_key = self._ttl_key(source)
            ttl = TTL.get(ttl_key, 5.0)

            if last is None:
                state = DataState.MISSING
                src_score = 0.0
            else:
                age = now - last
                if age <= ttl:
                    state = DataState.VALID
                    src_score = 100.0
                elif age <= ttl * 3:
                    state = DataState.STALE
                    src_score = max(0.0, 100.0 - (age - ttl) / ttl * 50.0)
                else:
                    state = DataState.STALE
                    src_score = 0.0

            per_source[source] = src_score
            per_state[source]  = state
            weighted_score    += src_score * weight / total_weight

            if source in self._CRITICAL and state != DataState.VALID:
                critical_stale = True

        return DataQualityReport(
            timestamp=now,
            overall_score=weighted_score,
            per_source=per_source,
            per_source_state=per_state,
            critical_stale=critical_stale,
        )

    @staticmethod
    def _ttl_key(source: str) -> str:
        mapping = {
            "deribit_options":  "options_chain",
            "delta_perp_cvd":   "perp_cvd",
            "deribit_cvd":      "spot_cvd",
            "binance_spot_cvd": "spot_cvd",
            "delta_ob":         "perp_ob",
            "delta_oi_funding": "oi",
            "deribit_oi":       "oi",
            "liquidations":     "liquidations",
            "delta_ticker":     "perp_price",
            "deribit_ticker":   "perp_price",
            "regime":           "options_chain",
        }
        return mapping.get(source, "options_chain")


# ─────────────────────────────────────────────
# MAIN DATA COLLECTOR
# ─────────────────────────────────────────────
class DataCollector:
    """
    Async data collection hub.
    Streams and processes all 8 data families, publishes MarketEvents to event_bus.
    """

    def __init__(self, event_bus: asyncio.Queue, assets: List[str] = None):
        self.event_bus    = event_bus
        self.assets       = assets or ["BTC", "ETH"]
        self._seq_id      = 0

        # Per-asset state
        self.gex_snapshot:   Dict[str, Optional[GEXSnapshot]]       = {a: None for a in self.assets}
        self.cvd_snapshots:  Dict[str, Dict[str, CVDSnapshot]]       = {a: {} for a in self.assets}
        self.oi_funding:     Dict[str, Dict[str, OIFundingSnapshot]] = {a: {} for a in self.assets}
        self.orderflow:      Dict[str, Dict[str, OrderFlowSnapshot]] = {a: {} for a in self.assets}
        self.regime:         Dict[str, MarketRegime]                 = {a: MarketRegime.UNKNOWN for a in self.assets}
        self.spot_price:     Dict[str, float]                        = {a: 0.0 for a in self.assets}
        self.perp_price:     Dict[str, Dict[str, float]]             = {a: {} for a in self.assets}

        # Processing engines
        self._cvd_calc:     Dict[str, CVDCalculator]         = {a: CVDCalculator() for a in self.assets}
        self._opt_proc:     Dict[str, OptionsChainProcessor] = {a: OptionsChainProcessor(a) for a in self.assets}
        self._regime_cls:   Dict[str, RegimeClassifier]      = {a: RegimeClassifier() for a in self.assets}
        self._liq_tracker:  Dict[str, LiquidationTracker]    = {a: LiquidationTracker() for a in self.assets}
        self._of_analyzers: Dict[str, Dict[str, OrderFlowAnalyzer]] = {
            a: {"delta": OrderFlowAnalyzer(), "binance": OrderFlowAnalyzer(), "deribit": OrderFlowAnalyzer()}
            for a in self.assets
        }
        self._dq = DataQualityEngine()

        # OI history for change-% computation
        self._prev_oi: Dict[str, Dict[str, float]] = {a: {} for a in self.assets}
        self._prev_funding: Dict[str, Dict[str, Deque]] = {
            a: {"delta": deque(maxlen=5), "deribit": deque(maxlen=5)} for a in self.assets
        }

        # Exchange handles (initialised in start())
        self._exchanges: Dict[str, Any] = {}

        # Background task references
        self._tasks: List[asyncio.Task] = []

        # aiohttp session for direct Deribit/Delta REST calls
        self._http: Optional[aiohttp.ClientSession] = None

    # ── LIFECYCLE ─────────────────────────────
    async def start(self) -> None:
        self._http = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=10),
            connector=aiohttp.TCPConnector(limit=50),
        )
        await self._init_exchanges()

        for asset in self.assets:
            # WS streams
            self._tasks += [
                asyncio.create_task(self._stream_trades("binance",  asset, "spot")),
                asyncio.create_task(self._stream_trades("binance",  asset, "perp")),
                asyncio.create_task(self._stream_trades("delta",    asset, "perp")),
                asyncio.create_task(self._stream_trades("deribit",  asset, "perp")),
                asyncio.create_task(self._stream_ob("delta",    asset)),
                asyncio.create_task(self._stream_ob("binance",  asset)),
                asyncio.create_task(self._stream_ob("deribit",  asset)),
                asyncio.create_task(self._stream_ticker("delta",    asset)),
                asyncio.create_task(self._stream_ticker("deribit",  asset)),
                # REST polling loops
                asyncio.create_task(self._poll_options_chain(asset)),
                asyncio.create_task(self._poll_oi_funding("delta",   asset)),
                asyncio.create_task(self._poll_oi_funding("deribit", asset)),
                asyncio.create_task(self._poll_liquidations(asset)),
                asyncio.create_task(self._poll_regime(asset)),
                asyncio.create_task(self._publish_data_quality()),
            ]

        log.info("DataCollector started for assets: %s", self.assets)
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        for ex in self._exchanges.values():
            try:
                await ex.close()
            except Exception:
                pass
        if self._http:
            await self._http.close()
        log.info("DataCollector stopped.")

    async def _init_exchanges(self) -> None:
        common_opts = {"enableRateLimit": True, "newUpdates": True}

        self._exchanges["binance"] = ccxtpro.binance({
            **common_opts,
            "apiKey":    os.getenv("BINANCE_API_KEY", ""),
            "secret":    os.getenv("BINANCE_SECRET", ""),
        })
        self._exchanges["deribit"] = ccxtpro.deribit({
            **common_opts,
            "apiKey":    os.getenv("DERIBIT_CLIENT_ID", ""),
            "secret":    os.getenv("DERIBIT_CLIENT_SECRET", ""),
        })
        self._exchanges["delta"] = ccxtpro.delta({
            **common_opts,
            "apiKey":    os.getenv("DELTA_API_KEY", ""),
            "secret":    os.getenv("DELTA_SECRET", ""),
        })

    # ── SYMBOL HELPERS ────────────────────────
    @staticmethod
    def _symbol(exchange: str, asset: str, market_type: str) -> str:
        if market_type == "spot":
            return f"{asset}/USDT"
        if market_type == "perp":
            if exchange == "deribit":
                return f"{asset}_USDC-PERPETUAL"
            return f"{asset}/USDT:USDT"
        return f"{asset}/USDT"

    # ── WEBSOCKET STREAMS ─────────────────────
    async def _stream_trades(self, exchange: str, asset: str, market_type: str) -> None:
        symbol = self._symbol(exchange, asset, market_type)
        ex     = self._exchanges.get(exchange)
        if ex is None:
            return
        retry_delay = 1.0
        while True:
            try:
                trades = await ex.watch_trades(symbol)
                for trade in trades:
                    await self._on_trade(exchange, asset, market_type, trade)
                retry_delay = 1.0
            except ccxtpro.NetworkError as e:
                log.warning("WS trade %s/%s/%s NetworkError: %s – retry in %.1fs", exchange, asset, market_type, e, retry_delay)
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30.0)
            except Exception as e:
                log.error("WS trade %s/%s/%s error: %s", exchange, asset, market_type, e, exc_info=True)
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30.0)

    async def _on_trade(self, exchange: str, asset: str, market_type: str, trade: Dict) -> None:
        side  = trade.get("side", "")
        qty   = float(trade.get("amount", 0))
        price = float(trade.get("price", 0))
        ts    = trade.get("timestamp", time.time() * 1000) / 1000.0

        if side not in ("buy", "sell") or qty <= 0 or price <= 0:
            return

        # Update spot price reference
        if market_type == "spot" and exchange in ("binance", "coinbase"):
            self.spot_price[asset] = price
        if market_type == "perp":
            self.perp_price[asset][exchange] = price

        # Feed order-flow analyzer
        of_key = exchange if exchange in self._of_analyzers[asset] else "binance"
        self._of_analyzers[asset][of_key].add_trade({
            "side": side, "amount": qty, "price": price, "timestamp": trade.get("timestamp", ts * 1000),
        })

        # CVD
        snap = self._cvd_calc[asset].process_trade(exchange, asset, market_type, side, qty, price, ts)
        if snap:
            key = f"{exchange}_{market_type}"
            self.cvd_snapshots[asset][key] = snap
            src = "delta_perp_cvd" if exchange == "delta" and market_type == "perp" else "binance_spot_cvd"
            self._dq.touch(src)
            await self._publish(EventType.CVD_UPDATE, exchange, asset, market_type,
                                self._symbol(exchange, asset, market_type), snap.__dict__)

        # OHLCV approximation for ADX
        self._regime_cls[asset].update_ohlcv(price, price, price)

        dq_key = f"{exchange}_cvd" if exchange == "deribit" else None
        if dq_key:
            self._dq.touch(dq_key)

    async def _stream_ob(self, exchange: str, asset: str) -> None:
        symbol = self._symbol(exchange, asset, "perp" if exchange != "binance" else "spot")
        ex     = self._exchanges.get(exchange)
        if ex is None:
            return
        retry_delay = 1.0
        while True:
            try:
                ob = await ex.watch_order_book(symbol, limit=50)
                bids = ob.get("bids", [])
                asks = ob.get("asks", [])

                of_key = exchange if exchange in self._of_analyzers[asset] else "binance"
                self._of_analyzers[asset][of_key].update_orderbook(bids, asks)

                market_type = "perp" if exchange != "binance" else "spot"
                of_snap = self._of_analyzers[asset][of_key].compute(asset, exchange)
                self.orderflow[asset][exchange] = of_snap

                if exchange == "delta":
                    self._dq.touch("delta_ob")

                await self._publish(EventType.ORDERBOOK_UPDATE, exchange, asset, market_type,
                                    symbol, {"bids": bids[:10], "asks": asks[:10],
                                             "imbalance": of_snap.imbalance,
                                             "orderflow_score": of_snap.orderflow_score})
                retry_delay = 1.0
            except ccxtpro.NetworkError as e:
                log.warning("WS OB %s/%s NetworkError: %s", exchange, asset, e)
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30.0)
            except Exception as e:
                log.error("WS OB %s/%s error: %s", exchange, asset, e, exc_info=True)
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30.0)

    async def _stream_ticker(self, exchange: str, asset: str) -> None:
        symbol = self._symbol(exchange, asset, "perp")
        ex     = self._exchanges.get(exchange)
        if ex is None:
            return
        retry_delay = 1.0
        while True:
            try:
                ticker = await ex.watch_ticker(symbol)
                ts = ticker.get("timestamp", time.time() * 1000) / 1000.0
                price = float(ticker.get("last", 0))
                if price > 0:
                    self.perp_price[asset][exchange] = price

                dq_map = {"delta": "delta_ticker", "deribit": "deribit_ticker"}
                if exchange in dq_map:
                    self._dq.touch(dq_map[exchange])

                await self._publish(EventType.TICKER, exchange, asset, "perp", symbol,
                                    {"price": price, "timestamp": ts,
                                     "bid": ticker.get("bid"), "ask": ticker.get("ask"),
                                     "volume": ticker.get("baseVolume")})
                retry_delay = 1.0
            except ccxtpro.NetworkError as e:
                log.warning("WS Ticker %s/%s NetworkError: %s", exchange, asset, e)
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30.0)
            except Exception as e:
                log.error("WS Ticker %s/%s error: %s", exchange, asset, e, exc_info=True)
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30.0)

    # ── REST POLLING LOOPS ─────────────────────
    async def _poll_options_chain(self, asset: str) -> None:
        """Deribit primary → full options chain → GEX, Vanna, Charm, Skew."""
        while True:
            try:
                chain = await self._fetch_deribit_options(asset)
                spot  = self.spot_price.get(asset, 0.0)
                if not spot:
                    # Fall back to Deribit's underlying price from first option
                    spot = chain[0].underlying if chain else 0.0
                if spot > 0 and chain:
                    gex = self._opt_proc[asset].process(chain, spot)
                    if gex:
                        self.gex_snapshot[asset] = gex
                        self._dq.touch("deribit_options")
                        await self._publish(EventType.GEX_UPDATE, "deribit", asset, "option",
                                            f"{asset}-OPTIONS", gex.__dict__)
            except Exception as e:
                log.error("Options chain poll %s error: %s", asset, e, exc_info=True)
            await asyncio.sleep(TTL["options_chain"])

    async def _fetch_deribit_options(self, asset: str) -> List[OptionStrike]:
        """
        Calls Deribit /public/get_book_summary_by_currency.
        Returns parsed list of OptionStrike.
        """
        url    = f"{DERIBIT_BASE}/public/get_book_summary_by_currency"
        params = {"currency": asset, "kind": "option"}
        try:
            async with self._http.get(url, params=params) as resp:
                data = await resp.json()
        except Exception as e:
            log.warning("Deribit options fetch error for %s: %s", asset, e)
            return []

        results = data.get("result", [])
        now     = time.time()
        out: List[OptionStrike] = []

        for item in results:
            name = item.get("instrument_name", "")
            # e.g. BTC-26SEP25-60000-C
            parts = name.split("-")
            if len(parts) != 4:
                continue
            try:
                strike      = float(parts[2])
                opt_type    = parts[3]   # 'C' or 'P'
                # Parse expiry: e.g. 26SEP25 → use creation_timestamp if available
                # Deribit provides estimated_delivery_price timestamp elsewhere;
                # we approximate expiry from instrument meta
                expiry_ts   = self._parse_deribit_expiry(parts[1])
                oi          = float(item.get("open_interest", 0))
                volume      = float(item.get("volume", 0))
                mark_price  = float(item.get("mark_price", 0))
                mark_iv     = float(item.get("mark_iv", 0)) / 100.0  # convert % to decimal
                underlying  = float(item.get("underlying_price", 0))
                bid         = float(item.get("bid_price") or 0)
                ask         = float(item.get("ask_price") or 0)

                out.append(OptionStrike(
                    instrument=name, expiry_ts=expiry_ts, strike=strike,
                    option_type=opt_type, oi=oi, volume_24h=volume,
                    mark_price=mark_price, mark_iv=mark_iv, bid=bid, ask=ask,
                    underlying=underlying,
                ))
            except (ValueError, KeyError, IndexError):
                continue

        return out

    @staticmethod
    def _parse_deribit_expiry(date_str: str) -> float:
        """Parse Deribit date format like '26SEP25' → UTC epoch seconds."""
        import datetime
        month_map = {
            "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
            "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
        }
        try:
            day  = int(date_str[:2])
            mon  = month_map[date_str[2:5].upper()]
            yr   = int(date_str[5:]) + 2000
            dt   = datetime.datetime(yr, mon, day, 8, 0, 0, tzinfo=datetime.timezone.utc)
            return dt.timestamp()
        except Exception:
            return time.time() + 30 * 86400  # fallback: 30 days

    async def _poll_oi_funding(self, exchange: str, asset: str) -> None:
        """Polls OI and Funding rate. Computes OI change % and Basis."""
        poll_interval = TTL["funding"] if exchange == "deribit" else TTL["oi"]
        ex = self._exchanges.get(exchange)

        while True:
            try:
                symbol      = self._symbol(exchange, asset, "perp")
                spot        = self.spot_price.get(asset, 0.0)
                perp        = self.perp_price[asset].get(exchange, 0.0)
                basis       = (perp - spot) / spot if spot > 0 else 0.0

                # Fetch OI
                oi_data     = await ex.fetch_open_interest(symbol)
                oi_usd      = float(oi_data.get("openInterestValue", 0) or
                                    oi_data.get("openInterest", 0) or 0)

                prev_oi     = self._prev_oi[asset].get(exchange, oi_usd)
                oi_chg      = (oi_usd - prev_oi) / prev_oi * 100.0 if prev_oi > 0 else 0.0
                self._prev_oi[asset][exchange] = oi_usd

                # Fetch Funding
                fund_data   = await ex.fetch_funding_rate(symbol)
                fund_rate   = float(fund_data.get("fundingRate", 0))
                self._prev_funding[asset][exchange].append(fund_rate)
                fund_hist   = list(self._prev_funding[asset][exchange])
                fund_slope  = (
                    float(np.polyfit(range(len(fund_hist)), fund_hist, 1)[0])
                    if len(fund_hist) >= 2 else 0.0
                )

                snap = OIFundingSnapshot(
                    asset=asset, exchange=exchange, timestamp=time.time(),
                    oi=oi_usd, oi_change_pct=oi_chg,
                    funding_rate=fund_rate, funding_trend=fund_slope,
                    basis=basis, perp_price=perp, spot_price=spot,
                    state=DataState.VALID,
                )
                self.oi_funding[asset][exchange] = snap

                dq_key = "delta_oi_funding" if exchange == "delta" else "deribit_oi"
                self._dq.touch(dq_key)

                await self._publish(EventType.OI_UPDATE, exchange, asset, "perp",
                                    symbol, snap.__dict__)

            except Exception as e:
                log.error("OI/Funding poll %s/%s error: %s", exchange, asset, e, exc_info=True)

            await asyncio.sleep(poll_interval)

    async def _poll_liquidations(self, asset: str) -> None:
        """
        Polls liquidation data from Delta (primary) and Deribit (secondary).
        Detects cascades.
        """
        while True:
            try:
                for exchange in ("delta", "deribit"):
                    ex = self._exchanges.get(exchange)
                    if ex is None:
                        continue
                    symbol = self._symbol(exchange, asset, "perp")
                    try:
                        liqs = await ex.fetch_liquidations(symbol)
                    except Exception:
                        liqs = []

                    for liq in liqs:
                        side     = liq.get("side", "")
                        qty      = float(liq.get("amount", 0))
                        price    = float(liq.get("price", 0))
                        ts       = liq.get("timestamp", time.time() * 1000) / 1000.0
                        notional = qty * price
                        if notional < 100:
                            continue

                        ev = LiquidationEvent(
                            asset=asset, exchange=exchange, timestamp=ts,
                            side="long" if side == "buy" else "short",
                            qty=qty, price=price, notional_usd=notional,
                        )
                        self._liq_tracker[asset].add(ev)
                        self._dq.touch("liquidations")
                        await self._publish(EventType.LIQUIDATION, exchange, asset, "perp",
                                            symbol, ev.__dict__)

                cascade, direction, notional = self._liq_tracker[asset].cascade_detected()
                if cascade:
                    log.warning("Liquidation CASCADE detected: %s %s $%.0f", asset, direction, notional)
                    await self._publish(EventType.RISK_EVENT, "system", asset, "perp", asset, {
                        "event": "LIQUIDATION_CASCADE",
                        "direction": direction,
                        "notional_usd": notional,
                    })

            except Exception as e:
                log.error("Liquidation poll %s error: %s", asset, e, exc_info=True)

            await asyncio.sleep(TTL["liquidations"])

    async def _poll_regime(self, asset: str) -> None:
        """Classifies market regime every 10 seconds."""
        while True:
            await asyncio.sleep(10.0)
            try:
                gex = self.gex_snapshot.get(asset)
                # Next major expiry: approximate from options chain
                next_expiry_hours = self._next_expiry_hours(asset)
                regime, metrics   = self._regime_cls[asset].classify(gex, next_expiry_hours)
                self.regime[asset] = regime
                self._dq.touch("regime")

                await self._publish(EventType.REGIME_UPDATE, "system", asset, "all", asset, {
                    "regime": regime.value,
                    "metrics": metrics,
                })
                log.info("Regime %s → %s | ADX=%.1f IV_Rank=%.1f",
                         asset, regime.value,
                         metrics.get("adx", 0), metrics.get("iv_rank", 0))
            except Exception as e:
                log.error("Regime poll %s error: %s", asset, e, exc_info=True)

    def _next_expiry_hours(self, asset: str) -> float:
        """Returns hours to next major Deribit expiry from cached options chain."""
        gex = self.gex_snapshot.get(asset)
        if gex is None:
            return 999.0
        # Options chain expiries are not stored directly in GEXSnapshot;
        # use a fixed 24h boundary check based on iv_rank as proxy
        # (Full expiry calendar integration handled by options_engine.py module)
        return 48.0  # placeholder: will use options_engine expiry calendar in production

    async def _publish_data_quality(self) -> None:
        """Publishes DQ report every 5 seconds."""
        while True:
            await asyncio.sleep(5.0)
            try:
                report = self._dq.score()
                await self._publish(EventType.DATA_QUALITY, "system", "ALL", "all", "DQ",
                                    report.__dict__)
                if report.critical_stale:
                    log.warning("DATA QUALITY CRITICAL — score=%.1f — TRADE BLOCKED", report.overall_score)
                elif report.overall_score < 80:
                    log.warning("Data quality degraded: %.1f", report.overall_score)
            except Exception as e:
                log.error("DQ publish error: %s", e, exc_info=True)

    # ── EVENT BUS PUBLISH ─────────────────────
    async def _publish(
        self,
        event_type: EventType,
        exchange: str,
        asset: str,
        market_type: str,
        symbol: str,
        payload: Dict[str, Any],
    ) -> None:
        self._seq_id += 1
        event = MarketEvent(
            event_type=event_type,
            exchange=exchange,
            asset=asset,
            market_type=market_type,
            symbol=symbol,
            sequence_id=self._seq_id,
            timestamp=time.time(),
            received_timestamp=time.time(),
            payload=payload,
        )
        try:
            self.event_bus.put_nowait(event)
        except asyncio.QueueFull:
            log.warning("Event bus full — dropping event %s/%s", event_type.value, asset)

    # ── PUBLIC ACCESSORS ──────────────────────
    def get_data_quality(self) -> DataQualityReport:
        return self._dq.score()

    def get_liquidation_stats(self, asset: str) -> Dict[str, float]:
        return self._liq_tracker[asset].stats_window()

    def get_orderflow(self, asset: str, exchange: str = "delta") -> Optional[OrderFlowSnapshot]:
        return self.orderflow[asset].get(exchange)

    def get_cvd(self, asset: str, key: str = "delta_perp") -> Optional[CVDSnapshot]:
        return self.cvd_snapshots[asset].get(key)


# ─────────────────────────────────────────────
# ENTRY POINT (standalone test)
# ─────────────────────────────────────────────
async def main() -> None:
    bus = asyncio.Queue(maxsize=10_000)
    collector = DataCollector(event_bus=bus, assets=["BTC", "ETH"])

    async def drain():
        while True:
            ev: MarketEvent = await bus.get()
            if ev.event_type not in (EventType.ORDERBOOK_UPDATE, EventType.TRADE):
                log.info("[EVENT] %s | %s | %s", ev.event_type.value, ev.asset, ev.exchange)

    await asyncio.gather(collector.start(), drain())


if __name__ == "__main__":
    asyncio.run(main())
