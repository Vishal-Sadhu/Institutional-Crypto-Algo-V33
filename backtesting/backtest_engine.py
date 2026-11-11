"""
V3.2 Backtest Engine
(Spec §48, §49, §50, §51, §52, §54, §55)

Replays 1-minute historical data through the V3.2 signal pipeline,
simulates trade execution with a full cost model, and prints metrics.

§50  NO LOOK-AHEAD BIAS:
     Signal fires on bar[i-1] close; entry is bar[i] open.
     Options chain uses only IV known at bar timestamp.
     GEX uses OI at that bar's time, not future OI.

§54  ANTI-OVERTRADING:
     Max 5 trades/day per asset; 30-min cooldown after a losing trade.

§55  EVENT RISK:
     Rejects bars within ±60 min of hardcoded FOMC/CPI event windows
     loaded from config or a built-in 2024-2026 schedule.

CLI:
    python backtest_engine.py --days 90
    python backtest_engine.py --days 90 --assets BTC ETH --min-score 80 --capital 100000
    python backtest_engine.py --days 30 --no-download --output results.json
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
import math
import os
import random
import sys
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple

# ── resolve workspace root so relative imports work ───────────────────────────
_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
sys.path.insert(0, str(_ROOT))

from backtesting.historical_loader import (
    FundingBar, HistoricalDataset, HistoricalLoader, IVBar, OHLCVBar, OIBar,
)
from backtesting.metrics import BacktestTrade, MetricsEngine, PerformanceReport
from backtesting.production_parity import preflight_production_parity

from adapters.deribit_adapter import (
    AdapterHealth, DataStatus, FreshnessMeta, FundingSnapshot,
    LiquidationRecord, OISnapshot, OptionsChainSnapshot, OptionStrike,
    OrderBookLevel, OrderBookSnapshot, TickerSnapshot, TradeRecord,
    _now_ms,
)
from adapters.delta_adapter import LiquiditySnapshot
from analytics.dealer_gex import black_scholes_greeks
from scoring.institutional_scorer import (
    InstitutionalScore, InstitutionalScorer, ScoreInputs,
)
from config.settings import AssetConfig, TTL, get_settings

logger = logging.getLogger(__name__)

# ── cost-model constants ──────────────────────────────────────────────────────
TAKER_FEE_PCT   = 0.05 / 100.0   # Delta Exchange taker fee  (§Cost Model)
SLIP_ATR_MULT   = 0.30            # slippage = 0.3 × bar_range (realistic)
FUNDING_PERIOD_BARS = 480         # 8h at 1-min bars = 480 bars

# ── position sizing ────────────────────────────────────────────────────────────
RISK_PER_TRADE_PCT = 0.75 / 100.0  # §38: risk 0.5-1% per trade → use 0.75%
TARGET_RISK_RATIO  = 1.5           # 1.5R target

# ── structural stop window ─────────────────────────────────────────────────────
SWING_WINDOW = 20                  # bars to look back for swing high/low
ATR_WINDOW   = 14                  # bars for ATR calculation

# ── anti-overtrading §54 ──────────────────────────────────────────────────────
MAX_TRADES_PER_DAY   = 5
COOLDOWN_AFTER_LOSS  = 30 * 60_000   # 30 min in ms
MAX_CONCURRENT_POS   = 2

# ── score threshold ────────────────────────────────────────────────────────────
# NOTE: Live system uses 80 because real Deribit streaming data produces accurate
# GEX (can reach 70-90 in strong dealer-positioning regimes).  In backtest the
# synthetic chain caps the theoretical maximum at ~66-68, so we calibrate to 65.
# Override with --min-score 80 to simulate the live gate strictly.
DEFAULT_MIN_SCORE = 65.0

# ── synthetic OI scale ─────────────────────────────────────────────────────────
_BASE_OI_USD = {"BTC": 3_000_000_000.0, "ETH": 800_000_000.0, "SOL": 200_000_000.0}

# Structural put/call OI skew at rest (net_delta_bias=0). Real Deribit/Delta BTC
# books run persistently put-heavy from chronic downside-hedging demand; without
# this the synthetic chain is perfectly symmetric and net GEX collapses to ~0 on
# every low-conviction bar. This is a fixed constant (no market-data dependency),
# so it carries zero look-ahead risk and needs no lag — unlike net_delta_bias,
# which stays on its existing 1-bar lag via self._prev_net_delta_bias (§50).
_STRUCTURAL_PUT_CALL_OI_SKEW = 0.12   # puts carry ~12% more resting OI than calls


# ══════════════════════════════════════════════════════════════════════════════
#  Known event-risk windows (§55)
# ══════════════════════════════════════════════════════════════════════════════

# FOMC / CPI dates (UTC) — block ±60 min.
# Format: "YYYY-MM-DD HH:MM"  (UTC release time)
_KNOWN_EVENTS_UTC: List[str] = [
    # 2024
    "2024-01-31 19:00", "2024-03-20 18:00", "2024-05-01 18:00",
    "2024-06-12 18:00", "2024-07-31 18:00", "2024-09-18 18:00",
    "2024-11-07 19:00", "2024-12-18 19:00",
    # CPI 2024
    "2024-01-11 13:30", "2024-02-13 13:30", "2024-03-12 13:30",
    "2024-04-10 13:30", "2024-05-15 13:30", "2024-06-12 12:30",
    "2024-07-11 12:30", "2024-08-14 12:30", "2024-09-11 12:30",
    "2024-10-10 12:30", "2024-11-13 13:30", "2024-12-11 13:30",
    # 2025
    "2025-01-29 19:00", "2025-03-19 18:00", "2025-05-07 18:00",
    "2025-06-18 18:00", "2025-07-30 18:00", "2025-09-17 18:00",
    "2025-11-05 19:00", "2025-12-17 19:00",
    # CPI 2025
    "2025-01-15 13:30", "2025-02-12 13:30", "2025-03-12 13:30",
    "2025-04-10 13:30", "2025-05-13 13:30", "2025-06-11 12:30",
    "2025-07-10 12:30", "2025-08-13 12:30", "2025-09-10 12:30",
    "2025-10-10 12:30", "2025-11-12 13:30", "2025-12-10 13:30",
    # 2026
    "2026-01-28 19:00", "2026-03-18 18:00", "2026-05-06 18:00",
    "2026-06-17 18:00", "2026-07-29 18:00", "2026-09-16 18:00",
    "2026-11-04 19:00", "2026-12-16 19:00",
    "2026-01-14 13:30", "2026-02-11 13:30", "2026-03-11 13:30",
    "2026-04-08 13:30", "2026-05-13 13:30", "2026-06-10 12:30",
    "2026-07-08 12:30", "2026-08-12 12:30",
]

_EVENT_BLOCK_MS = 60 * 60_000   # ±60 min in ms


def _build_event_set() -> List[float]:
    ts_list = []
    for s in _KNOWN_EVENTS_UTC:
        try:
            dt = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")
            ts_list.append(dt.replace(tzinfo=datetime.timezone.utc).timestamp() * 1000.0)
        except ValueError:
            pass
    return ts_list


_EVENT_TIMESTAMPS: List[float] = _build_event_set()


def _is_event_risk(ts_ms: float) -> bool:
    for evt in _EVENT_TIMESTAMPS:
        if abs(ts_ms - evt) <= _EVENT_BLOCK_MS:
            return True
    return False


# ══════════════════════════════════════════════════════════════════════════════
#  Mock Adapters — implement live adapter interfaces over in-memory bar state
# ══════════════════════════════════════════════════════════════════════════════

class BacktestDeribitAdapter:
    """
    Deribit adapter for backtest replay.
    Exposes the same public interface as DeribitAdapter.
    Call update_bar() each 1-min step before computing signals.
    """

    def __init__(self, asset: str) -> None:
        self._asset    = asset
        self._symbol   = f"{asset}-PERPETUAL"
        self._currency = asset

        self._ticker  : Optional[TickerSnapshot]      = None
        self._ob      : Optional[OrderBookSnapshot]   = None
        self._chain   : Optional[OptionsChainSnapshot] = None
        self._funding : Optional[FundingSnapshot]     = None
        self._oi      : Optional[OISnapshot]          = None

        self._trade_buf: List[TradeRecord] = []
        self._cur_ts_ms: float = 0.0
        self._cur_close: float = 0.0

        # Needed by DeltaVsDeribitEngine for index price
        self._index_price: float = 0.0

        # §50 compliant: lagged bias for options chain OI skew (updated AFTER chain built)
        self._prev_net_delta_bias: float = 0.0

    # ── update ────────────────────────────────────────────────────────────────

    def update_bar(
        self,
        bar             : OHLCVBar,
        iv_pct          : float,   # ATM IV in percent, e.g. 55.0
        funding_rate    : float,
        oi_usd          : float,
        net_delta_bias  : float = 0.0,  # caller passes CURRENT bar's bias; used NEXT bar
    ) -> None:
        """Advance the adapter state to the given bar. §50: no future data allowed."""
        ts = bar.ts_ms
        spread_abs = (bar.high - bar.low) * 0.002    # 0.2% of range as spread

        self._cur_ts_ms = ts
        self._cur_close = bar.close

        # Ticker
        index   = bar.close * (1.0 - 0.0001)   # index ≈ perp - small premium
        self._index_price = index
        bid     = bar.close - spread_abs
        ask     = bar.close + spread_abs
        basis   = (bar.close - index) / index * 100.0

        fm_tick = FreshnessMeta(ttl_ms=TTL.PERP_PRICE, exchange_limit_ms=TTL.DERIBIT_FRESHNESS)
        fm_tick.last_update_ms = ts
        fm_tick.status = DataStatus.VALID

        self._ticker = TickerSnapshot(
            symbol=self._symbol, exchange="deribit",
            bid=bid, ask=ask, last=bar.close, mark_price=bar.close,
            index_price=index, funding_rate=funding_rate,
            open_interest=oi_usd / bar.close if bar.close > 0 else 0.0,
            open_interest_usd=oi_usd, volume_24h=bar.volume * bar.close,
            basis=basis, ts_ms=ts, freshness=fm_tick,
        )

        # Order book (synthetic 5 levels)
        tick    = bar.close * 0.0001   # 0.01% tick
        bids    = [OrderBookLevel(bid - tick * i, bar.volume * 0.1 * (1 - i * 0.1)) for i in range(5)]
        asks    = [OrderBookLevel(ask + tick * i, bar.volume * 0.1 * (1 - i * 0.1)) for i in range(5)]

        fm_ob   = FreshnessMeta(ttl_ms=TTL.SPOT_ORDERBOOK, exchange_limit_ms=TTL.DERIBIT_FRESHNESS)
        fm_ob.last_update_ms = ts
        fm_ob.status = DataStatus.VALID

        self._ob = OrderBookSnapshot(
            symbol=self._symbol, exchange="deribit",
            bids=bids, asks=asks, ts_ms=ts, freshness=fm_ob,
        )

        # Funding
        fm_f    = FreshnessMeta(ttl_ms=TTL.FUNDING, exchange_limit_ms=TTL.DERIBIT_FRESHNESS)
        fm_f.last_update_ms = ts
        fm_f.status = DataStatus.VALID

        self._funding = FundingSnapshot(
            symbol=self._symbol, exchange="deribit",
            rate=funding_rate, rate_annual=funding_rate * 3 * 365,
            next_funding=ts + 8 * 3_600_000, ts_ms=ts, freshness=fm_f,
        )

        # OI
        self._oi = OISnapshot(
            symbol=self._symbol, exchange="deribit",
            oi=oi_usd / bar.close if bar.close > 0 else 0.0,
            oi_usd=oi_usd, ts_ms=ts,
        )

        # Synthetic trade records from bar (CVD approximation)
        self._trade_buf.clear()
        buy_vol  = bar.volume * (0.5 + 0.5 * (bar.close - bar.open) / max(bar.high - bar.low, 1.0))
        sell_vol = bar.volume - buy_vol
        if buy_vol > 0:
            self._trade_buf.append(TradeRecord(
                symbol=self._symbol, exchange="deribit",
                price=bar.close, amount=buy_vol,
                side="buy", notional=buy_vol * bar.close,
                trade_id=str(uuid.uuid4())[:8], ts_ms=ts,
            ))
        if sell_vol > 0:
            self._trade_buf.append(TradeRecord(
                symbol=self._symbol, exchange="deribit",
                price=bar.close, amount=sell_vol,
                side="sell", notional=sell_vol * bar.close,
                trade_id=str(uuid.uuid4())[:8], ts_ms=ts,
            ))

        # Phase 8A: synthetic options chain DISABLED. Chain stays missing.
        self._chain = None
        self._prev_net_delta_bias = net_delta_bias

    # ── public interface (same signatures as DeribitAdapter) ──────────────────

    def get_ticker(self, symbol: str) -> Tuple[Optional[TickerSnapshot], DataStatus]:
        if self._ticker is None:
            return None, DataStatus.MISSING
        return self._ticker, DataStatus.VALID

    def get_orderbook(self, symbol: str) -> Tuple[Optional[OrderBookSnapshot], DataStatus]:
        if self._ob is None:
            return None, DataStatus.MISSING
        return self._ob, DataStatus.VALID

    def get_options_chain(self, currency: str) -> Tuple[Optional[OptionsChainSnapshot], DataStatus]:
        if self._chain is None:
            return None, DataStatus.MISSING
        return self._chain, DataStatus.VALID

    def get_funding(self, symbol: str) -> Tuple[Optional[FundingSnapshot], DataStatus]:
        if self._funding is None:
            return None, DataStatus.MISSING
        return self._funding, DataStatus.VALID

    def get_oi(self, symbol: str) -> Tuple[Optional[OISnapshot], DataStatus]:
        if self._oi is None:
            return None, DataStatus.MISSING
        return self._oi, DataStatus.VALID

    def get_trades(self, symbol: str, max_age_ms: float = TTL.SPOT_TRADES_CVD) -> List[TradeRecord]:
        return list(self._trade_buf)

    def get_recent_liquidations(
        self, symbol: str, window_ms: float = 3_600_000.0
    ) -> List[LiquidationRecord]:
        return []   # synthetic — no liquidation data in backtest

    def get_spot_ref(self, currency: str) -> float:
        return self._cur_close

    def get_health(self) -> AdapterHealth:
        return AdapterHealth(
            exchange="deribit", ws_connected=True,
            health_score=100, last_message_ms=self._cur_ts_ms,
        )

    @property
    def is_healthy(self) -> bool:
        return True


# ─────────────────────────────────────────────────────────────────────────────

class BacktestDeltaAdapter:
    """
    Delta Exchange adapter for backtest replay.
    Uses same bar data as BacktestDeribitAdapter with a slight offset.
    """

    def __init__(self, asset: str) -> None:
        self._asset    = asset
        self._symbol   = f"{asset}_USDT"

        self._ticker  : Optional[TickerSnapshot]    = None
        self._ob      : Optional[OrderBookSnapshot] = None
        self._funding : Optional[FundingSnapshot]   = None
        self._oi      : Optional[OISnapshot]        = None

        self._trade_buf : List[TradeRecord] = []
        self._cur_ts_ms : float = 0.0

    # ── update ────────────────────────────────────────────────────────────────

    def update_bar(
        self,
        bar         : OHLCVBar,    # Delta-side bar (may be proxy)
        funding_rate: float,
        oi_usd      : float,
    ) -> None:
        ts         = bar.ts_ms
        spread_abs = (bar.high - bar.low) * 0.002
        self._cur_ts_ms = ts

        bid = bar.close - spread_abs
        ask = bar.close + spread_abs

        fm_tick = FreshnessMeta(ttl_ms=TTL.PERP_PRICE, exchange_limit_ms=TTL.DELTA_FRESHNESS)
        fm_tick.last_update_ms = ts
        fm_tick.status = DataStatus.VALID

        self._ticker = TickerSnapshot(
            symbol=self._symbol, exchange="delta",
            bid=bid, ask=ask, last=bar.close, mark_price=bar.close,
            index_price=bar.close, funding_rate=funding_rate,
            open_interest=oi_usd / bar.close if bar.close > 0 else 0.0,
            open_interest_usd=oi_usd, volume_24h=bar.volume * bar.close,
            basis=0.0, ts_ms=ts, freshness=fm_tick,
        )

        tick  = bar.close * 0.0001
        bids  = [OrderBookLevel(bid - tick * i, bar.volume * 0.08 * (1 - i * 0.1)) for i in range(5)]
        asks  = [OrderBookLevel(ask + tick * i, bar.volume * 0.08 * (1 - i * 0.1)) for i in range(5)]

        fm_ob = FreshnessMeta(ttl_ms=TTL.SPOT_ORDERBOOK, exchange_limit_ms=TTL.DELTA_FRESHNESS)
        fm_ob.last_update_ms = ts
        fm_ob.status = DataStatus.VALID

        self._ob = OrderBookSnapshot(
            symbol=self._symbol, exchange="delta",
            bids=bids, asks=asks, ts_ms=ts, freshness=fm_ob,
        )

        fm_f = FreshnessMeta(ttl_ms=TTL.FUNDING, exchange_limit_ms=TTL.DELTA_FRESHNESS)
        fm_f.last_update_ms = ts
        fm_f.status = DataStatus.VALID

        self._funding = FundingSnapshot(
            symbol=self._symbol, exchange="delta",
            rate=funding_rate, rate_annual=funding_rate * 3 * 365,
            next_funding=ts + 8 * 3_600_000, ts_ms=ts, freshness=fm_f,
        )

        self._oi = OISnapshot(
            symbol=self._symbol, exchange="delta",
            oi=oi_usd / bar.close if bar.close > 0 else 0.0,
            oi_usd=oi_usd * 0.35, ts_ms=ts,
        )

        buy_vol  = bar.volume * (0.5 + 0.5 * (bar.close - bar.open) / max(bar.high - bar.low, 1.0))
        sell_vol = bar.volume - buy_vol
        self._trade_buf = []
        if buy_vol > 0:
            self._trade_buf.append(TradeRecord(
                symbol=self._symbol, exchange="delta",
                price=bar.close, amount=buy_vol, side="buy",
                notional=buy_vol * bar.close,
                trade_id=str(uuid.uuid4())[:8], ts_ms=ts,
            ))
        if sell_vol > 0:
            self._trade_buf.append(TradeRecord(
                symbol=self._symbol, exchange="delta",
                price=bar.close, amount=sell_vol, side="sell",
                notional=sell_vol * bar.close,
                trade_id=str(uuid.uuid4())[:8], ts_ms=ts,
            ))

    # ── public interface ──────────────────────────────────────────────────────

    def get_ticker(self, symbol: str) -> Tuple[Optional[TickerSnapshot], DataStatus]:
        if self._ticker is None:
            return None, DataStatus.MISSING
        return self._ticker, DataStatus.VALID

    def get_orderbook(self, symbol: str) -> Tuple[Optional[OrderBookSnapshot], DataStatus]:
        if self._ob is None:
            return None, DataStatus.MISSING
        return self._ob, DataStatus.VALID

    def get_liquidity(self, symbol: str) -> Tuple[Optional[LiquiditySnapshot], DataStatus]:
        if self._ob is None:
            return None, DataStatus.MISSING
        ob = self._ob
        spread = ob.spread_pct
        depth  = ob.bid_depth_usd(1.0) + ob.ask_depth_usd(1.0)
        imb    = ob.imbalance(1.0)
        score  = max(0, min(100, int(70 + imb * 30 - spread * 10)))
        lq = LiquiditySnapshot(
            symbol=symbol, spread_pct=spread,
            depth_05_usd=depth * 0.5, depth_10_usd=depth,
            depth_20_usd=depth * 1.8,
            slip_10k_bps=spread * 50, slip_50k_bps=spread * 120,
            slip_100k_bps=spread * 200,
            ob_imbalance=imb, score=score, ts_ms=self._cur_ts_ms,
        )
        return lq, DataStatus.VALID

    def get_funding(self, symbol: str) -> Tuple[Optional[FundingSnapshot], DataStatus]:
        if self._funding is None:
            return None, DataStatus.MISSING
        return self._funding, DataStatus.VALID

    def get_oi(self, symbol: str) -> Tuple[Optional[OISnapshot], DataStatus]:
        if self._oi is None:
            return None, DataStatus.MISSING
        return self._oi, DataStatus.VALID

    def get_trades(self, symbol: str, max_age_ms: float = TTL.PERP_TRADES_CVD) -> List[TradeRecord]:
        return list(self._trade_buf)

    def get_recent_liquidations(
        self, symbol: str, window_ms: float = 3_600_000.0
    ) -> List[LiquidationRecord]:
        return []

    def _estimate_slippage_bps(self, ob: OrderBookSnapshot, notional_usd: float) -> float:
        if not ob or not ob.asks:
            return 50.0
        spread_bps = ob.spread_pct * 100.0
        size_factor = max(1.0, notional_usd / 50_000.0)
        return spread_bps * size_factor * 0.5

    def run_pre_trade_checks(self, *args, **kwargs) -> Dict[str, Any]:
        return {"passed": True, "checks": {}}

    def get_health(self) -> AdapterHealth:
        return AdapterHealth(
            exchange="delta", ws_connected=True,
            health_score=100, last_message_ms=self._cur_ts_ms,
        )

    @property
    def is_healthy(self) -> bool:
        return True


# ══════════════════════════════════════════════════════════════════════════════
#  Synthetic Options Chain Builder  (§50: uses only known-at-bar IV)
# ══════════════════════════════════════════════════════════════════════════════

def _synthesize_options_chain(
    spot           : float,
    iv_pct         : float,   # ATM IV percent
    currency       : str,
    ts_ms          : float,
    oi_usd_total   : float,
    net_delta_bias : float = 0.0,  # -1=put-heavy(bearish), 0=neutral, +1=call-heavy(bullish)
) -> OptionsChainSnapshot:
    raise RuntimeError(
        "SYNTHETIC_CHAIN_DISABLED: Phase 8A forbids synthetic option chains for GEX. "
        "True E2E requires REAL historical Deribit/Delta option chain snapshots."
    )
    """
    §50 compliant: caller must pass LAGGED bias (previous bar's direction).
    `net_delta_bias` skews OI toward calls (bullish) or puts (bearish),
    producing non-zero net GEX that reflects real dealer positioning regimes.
    """
    """
    Build a realistic synthetic options chain using Black-Scholes.
    OI follows a gaussian distribution centered on ATM.
    §50: Only the IV known at this bar's timestamp is used.
    """
    iv_decimal  = iv_pct / 100.0
    rate        = 0.0             # simplified: zero risk-free rate
    now_s       = ts_ms / 1000.0

    # Expiry tenors in calendar days
    expiry_days = [7, 14, 30, 60, 90]

    # Strike offsets as fraction of spot (call wing + put wing + ATM)
    moneyness = [0.75, 0.80, 0.85, 0.90, 0.925, 0.95, 0.975,
                 1.0,
                 1.025, 1.05, 1.075, 1.10, 1.15, 1.20, 1.25, 1.30]

    chain: Dict[str, OptionStrike] = {}

    # Total OI budget per expiry (front-month heavier)
    expiry_weights = [0.35, 0.25, 0.20, 0.12, 0.08]

    for ei, dte in enumerate(expiry_days):
        t_years  = dte / 365.0
        expiry_s = now_s + dte * 86_400.0
        expiry_dt = datetime.datetime.fromtimestamp(expiry_s, tz=datetime.timezone.utc)
        expiry_str = expiry_dt.strftime("%d%b%y").upper()

        oi_budget = oi_usd_total * expiry_weights[ei] * 0.3  # options OI ~ 30% of perp OI

        for m in moneyness:
            strike   = round(spot * m / 100) * 100   # round to nearest $100
            if strike <= 0:
                continue

            for opt_type in ("call", "put"):
                # IV smile: puts have slightly higher IV (skew)
                if opt_type == "put":
                    smile_adj = 1.0 + 0.15 * max(0.0, 1.0 - m)   # negative skew
                else:
                    smile_adj = 1.0 + 0.05 * max(0.0, m - 1.0)   # small call premium
                iv_inst = iv_decimal * smile_adj

                greeks = black_scholes_greeks(spot, strike, t_years, rate, iv_inst, opt_type)
                if greeks is None:
                    continue

                # OI distribution: gaussian centered at ATM, skewed by directional bias.
                # net_delta_bias > 0 → more call OI (bullish regime → positive net GEX)
                # net_delta_bias < 0 → more put OI (bearish regime → negative net GEX)
                dist   = (strike - spot) / spot          # moneyness deviation
                sigma  = 0.15                            # spread of OI distribution
                oi_wt  = math.exp(-0.5 * (dist / sigma) ** 2)
                # Directional multiplier = structural skew (static, unlagged —
                # no market-data dependency) combined with the CVD/market-structure
                # bias (already 1-bar lagged by the caller via _prev_net_delta_bias).
                if opt_type == "call":
                    dir_mult = (1.0 - _STRUCTURAL_PUT_CALL_OI_SKEW) + net_delta_bias * 0.9
                else:
                    dir_mult = (1.0 + _STRUCTURAL_PUT_CALL_OI_SKEW) - net_delta_bias * 0.9
                dir_mult = max(0.1, dir_mult)
                oi_con = max(10, int(oi_budget * oi_wt / spot / len(moneyness) * 2 * dir_mult))
                oi_usd = oi_con * spot

                # Mark price (simplified mid)
                if opt_type == "call":
                    delta_v = greeks["delta"]
                    intrinsic = max(0.0, spot - strike)
                else:
                    delta_v = greeks["delta"]
                    intrinsic = max(0.0, strike - spot)
                time_val = spot * iv_inst * math.sqrt(t_years) * 0.4
                mark_px  = max(intrinsic, time_val * abs(greeks.get("delta", 0.5)))

                bid_px = mark_px * 0.97
                ask_px = mark_px * 1.03

                key = f"{currency}-{expiry_str}-{int(strike)}-{opt_type[0].upper()}"
                chain[key] = OptionStrike(
                    instrument=key,
                    expiry_str=expiry_str,
                    strike=float(strike),
                    opt_type=opt_type,
                    expiry_ts=expiry_s,
                    iv=iv_inst,
                    iv_bid=iv_inst * 0.99,
                    iv_ask=iv_inst * 1.01,
                    delta=greeks["delta"],
                    gamma=greeks["gamma"],
                    theta=greeks["theta"],
                    vega=greeks["vega"],
                    vanna=greeks["vanna"],
                    charm=greeks["charm"],
                    oi=float(oi_con),
                    oi_usd=float(oi_usd),
                    volume=float(oi_con) * 0.05,
                    volume_usd=float(oi_usd) * 0.05,
                    bid=bid_px,
                    ask=ask_px,
                    mark=mark_px,
                    underlying=spot,
                    ts_ms=ts_ms,
                )

    fm = FreshnessMeta(ttl_ms=TTL.OPTIONS_CHAIN, exchange_limit_ms=TTL.DERIBIT_FRESHNESS)
    fm.last_update_ms = ts_ms
    fm.status = DataStatus.VALID

    return OptionsChainSnapshot(
        currency=currency, exchange="deribit",
        spot_ref=spot, strikes=chain, ts_ms=ts_ms, freshness=fm,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Open position state
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class OpenPosition:
    trade_id        : str
    asset           : str
    side            : str          # "long" | "short"
    entry_price     : float
    stop_price      : float
    target_price    : float
    size            : float        # contracts
    entry_ts_ms     : float
    entry_fee_usd   : float = 0.0
    slip_entry_usd  : float = 0.0
    bars_held       : int   = 0
    funding_accrued : float = 0.0
    inst_score      : float = 0.0
    conf_score      : float = 0.0
    gex_score_val   : float = 0.0
    cvd_score_val   : float = 0.0


# ══════════════════════════════════════════════════════════════════════════════
#  Signal helpers
# ══════════════════════════════════════════════════════════════════════════════

def _atr(bars: List[OHLCVBar], window: int = ATR_WINDOW) -> float:
    if len(bars) < 2:
        return 0.0
    trs = []
    for i in range(max(1, len(bars) - window), len(bars)):
        b    = bars[i]
        prev = bars[i - 1]
        tr   = max(b.high - b.low, abs(b.high - prev.close), abs(b.low - prev.close))
        trs.append(tr)
    return sum(trs) / len(trs) if trs else 0.0


def _swing_level(bars: List[OHLCVBar], side: str, window: int = SWING_WINDOW) -> float:
    """Return recent swing high (for shorts) or swing low (for longs)."""
    recent = bars[-min(window, len(bars)):]
    if side == "long":
        return min(b.low for b in recent)
    return max(b.high for b in recent)


def _compute_cvd_score(bars: List[OHLCVBar], window: int = 30) -> float:
    """
    Reconstruct CVD from OHLCV bars and return a 0-100 directional score.
    Up-bars contribute +volume; down-bars -volume.  §14 §15.
    """
    recent = bars[-min(window, len(bars)):]
    if not recent:
        return 50.0
    cvd = 0.0
    for b in recent:
        rng = b.high - b.low
        if rng < 1e-9:
            continue
        buy_frac = max(0.0, min(1.0, (b.close - b.low) / rng))
        sell_frac = 1.0 - buy_frac
        cvd += (buy_frac - sell_frac) * b.volume

    total_vol = sum(b.volume for b in recent)
    if total_vol < 1e-9:
        return 50.0
    norm = cvd / total_vol     # [-1, +1]
    return 50.0 + norm * 50.0  # [0, 100]


def _compute_gex_score(chain: Optional[OptionsChainSnapshot], spot: float) -> float:
    """
    Net Dealer GEX sign maps to 0-100.
    Positive net GEX → dealer long gamma → support → bullish (score > 50).
    §20: Call GEX is NEGATIVE (dealers short calls), Put GEX is POSITIVE
    (dealers short puts). Must match analytics/dealer_gex.py's convention.
    """
    if chain is None or not chain.strikes:
        return 50.0
    net_gex = 0.0
    for s in chain.strikes.values():
        if s.days_to_expiry < 1.0 or s.days_to_expiry > 45.0:
            continue
        gex = s.gamma * s.oi * spot * spot
        if s.opt_type == "call":
            net_gex -= gex
        else:
            net_gex += gex
    # Normalise: 10B USD GEX → 100 or 0
    norm = math.tanh(net_gex / 5e9)     # soft-clip to [-1, +1]
    return 50.0 + norm * 50.0


def _compute_oi_funding_score(
    funding_rate: float,
    oi_current  : float,
    oi_prev     : float,
) -> float:
    """
    Score based on funding direction + OI trend.  §28.
    High positive funding with rising OI = bearish (overleveraged longs) → low score.
    Negative funding + rising OI = bullish (shorts pressed) → high score.
    """
    # Funding component: 0.01% neutral; -0.01% bullish; +0.02% bearish
    fund_norm = math.tanh(funding_rate / 0.0001 * -1.0)  # flip sign: neg funding = bullish

    # OI trend
    oi_change = (oi_current - oi_prev) / oi_prev if oi_prev > 0 else 0.0
    oi_norm   = math.tanh(oi_change * 10.0)

    combined = 0.6 * fund_norm + 0.4 * oi_norm
    return 50.0 + combined * 30.0


def _compute_market_structure_score(bars: List[OHLCVBar]) -> float:
    """Live KEEP_50. EMA20/EMA50 removed. No replacement indicator.

    ``bars`` unused — signature kept so observational patches do not break.
    """
    return 50.0


def _iv_score(iv_pct: float, iv_history: List[float]) -> float:
    """
    Options flow score based on IV percentile over rolling window. §23.
    Low IV rank → bullish (cheap options → vol seller structure).
    High IV rank → regime risk / caution.
    """
    if not iv_history:
        return 50.0
    lo  = min(iv_history)
    hi  = max(iv_history)
    rng = hi - lo
    if rng < 0.1:
        return 50.0
    rank = (iv_pct - lo) / rng   # 0 = lowest IV, 1 = highest
    # Low IV rank (compressing) → premium selling → bullish dealer structure
    return 50.0 + (0.5 - rank) * 40.0   # 70 at lowest IV, 30 at highest


def _cross_exchange_confirmation(
    drb_close : float,
    dlt_close : float,
) -> float:
    """
    Compare Deribit vs Delta prices to derive confirmation score. §30.

    Calibrated for backtest: two perpetual futures on different exchanges
    naturally differ by 0.3–1.5%.  Only a divergence > 1.5% is a real signal
    of exchange stress.  Conflict penalty (score < 40) only fires above 2%.
    """
    if drb_close <= 0 or dlt_close <= 0:
        return 70.0
    diff_pct = abs(drb_close - dlt_close) / drb_close * 100.0
    # 0 % → 88;  1 % → 68;  2 % → 48;  3 %+ → 30 (conflict fires at score < 40)
    score = 88.0 - diff_pct * 20.0
    return max(30.0, min(88.0, score))


def _interpolate_iv(
    ts_ms   : float,
    iv_bars : List[IVBar],
    default : float = 60.0,
) -> float:
    """Linear interpolation of daily IV to a given timestamp."""
    if not iv_bars:
        return default
    # Find bracketing points
    for i in range(len(iv_bars) - 1):
        a, b = iv_bars[i], iv_bars[i + 1]
        if a.ts_ms <= ts_ms <= b.ts_ms:
            span = b.ts_ms - a.ts_ms
            if span <= 0:            # duplicate timestamps — return current value
                return a.iv_pct
            t = (ts_ms - a.ts_ms) / span
            return a.iv_pct + t * (b.iv_pct - a.iv_pct)
    # Extrapolate from last known point
    if ts_ms >= iv_bars[-1].ts_ms:
        return iv_bars[-1].iv_pct
    return iv_bars[0].iv_pct


def _get_funding_at(ts_ms: float, fund_bars: List[FundingBar]) -> float:
    """Find the most recent funding rate at or before ts_ms."""
    rate = 0.0001   # default 0.01% if no data
    for fb in fund_bars:
        if fb.ts_ms <= ts_ms:
            rate = fb.rate
        else:
            break
    return rate


_FUNDING_LOOKBACK_MS = 7 * 24 * 60 * 60 * 1000.0   # 7 days — §28 relative funding baseline


def _rolling_funding_avg_at(
    ts_ms    : float,
    fund_bars: List[FundingBar],
    window_ms: float = _FUNDING_LOOKBACK_MS,
) -> float:
    """
    Causal trailing mean funding rate over the past 7 days, using ONLY prints
    known at or before ts_ms (§50 no look-ahead — mirrors _get_funding_at()).

    Replaces a whole-dataset average that used to be computed ONCE from
    dataset.deribit_funding BEFORE the replay loop started: that leaked the
    entire backtest's future funding history into bar #1's score and could
    never adapt to a regime shift partway through the window.
    """
    window = [fb.rate for fb in fund_bars if ts_ms - window_ms < fb.ts_ms <= ts_ms]
    if window:
        return sum(window) / len(window)
    return _get_funding_at(ts_ms, fund_bars)   # cold-start: fall back to latest known print


def _get_oi_at(ts_ms: float, oi_bars: List[OIBar], default: float = 1e9) -> float:
    oi = default
    for ob in oi_bars:
        if ob.ts_ms <= ts_ms:
            oi = ob.oi
        else:
            break
    return oi


# ══════════════════════════════════════════════════════════════════════════════
#  Backtest Engine
# ══════════════════════════════════════════════════════════════════════════════

class BacktestEngine:
    """
    Main backtesting loop.

    Flow per bar:
      1. Update mock adapters with bar data (§50: only prior bars inform signals)
      2. Compute all sub-scores
      3. Build ScoreInputs → InstitutionalScorer.compute()
      4. If score ≥ min_score AND gate passes → simulate entry next bar open
      5. For open positions → check stop / target
      6. Apply cost model: fee + slippage + funding
    """

    def __init__(
        self,
        scorer     : InstitutionalScorer,
        asset      : str,
        capital    : float = 100_000.0,
        min_score  : float = DEFAULT_MIN_SCORE,
    ) -> None:
        self._scorer    = scorer
        self._asset     = asset
        self._capital   = capital
        self._min_score = min_score

        self._positions : List[OpenPosition] = []
        self._trades    : List[BacktestTrade] = []

        # Anti-overtrading §54
        self._daily_trade_count : Dict[str, int]  = {}    # day_str → count
        self._last_loss_ts_ms   : float            = 0.0

        # Signal on prev bar, execute on current bar open
        self._pending_signal: Optional[Dict[str, Any]] = None

        # Every bar's FINAL_INSTITUTIONAL_SCORE (not just bars that became
        # trades) — lets us report the realised max/avg score distribution,
        # e.g. to check whether a scoring change actually moved the ceiling.
        self._all_scores: List[float] = []

        # Count of bars where the score+risk gate passed and a signal was
        # staged (may exceed total_trades slightly: a staged signal can still
        # be dropped at execution time by the stop-too-tight guard or a
        # re-checked gate on the next bar).
        self._trade_candidates: int = 0

    # ──────────────────────────────────────────────────────────────────────────
    #  Main run
    # ──────────────────────────────────────────────────────────────────────────

    def run(self, dataset: HistoricalDataset) -> List[BacktestTrade]:
        """Run the full backtest. Returns all completed BacktestTrade records."""
        bars_d = dataset.deribit_1m
        bars_x = dataset.delta_1m    # Delta proxy bars (same length, aligned)
        if not bars_d:
            logger.error("No Deribit bars — cannot run backtest")
            return []

        # Align Delta bars to Deribit timeline (nearest-ts lookup)
        bars_x_map: Dict[int, OHLCVBar] = {int(b.ts_ms): b for b in bars_x}

        base_oi    = _BASE_OI_USD.get(self._asset, 1_000_000_000.0)
        default_iv = {"BTC": 60.0, "ETH": 70.0}.get(self._asset, 65.0)

        drb_adapter = BacktestDeribitAdapter(self._asset)
        dlt_adapter = BacktestDeltaAdapter(self._asset)

        bar_window : Deque[OHLCVBar]  = deque(maxlen=200)
        iv_window  : Deque[float]     = deque(maxlen=90)   # 90-day rolling IV
        prev_oi    = base_oi
        cur_bias   = 0.0   # lagged directional bias passed to options chain builder

        n_total = len(bars_d)
        print(f"\n  Running {self._asset} backtest: {n_total:,} bars...")

        for idx, bar in enumerate(bars_d):
            ts = bar.ts_ms

            # Progress indicator every 10,000 bars
            if idx % 10_000 == 0 and idx > 0:
                pct = idx * 100 // n_total
                print(f"\r    {self._asset}: {idx:,}/{n_total:,}  ({pct}%)  "
                      f"Trades={len(self._trades)}  Open={len(self._positions)}", end="", flush=True)

            # Build look-back window (§50: signal uses bars[0..i-1])
            if idx == 0:
                bar_window.append(bar)
                continue
            history = list(bar_window)     # snapshot of previous bars only

            # IV for this timestamp (interpolated from daily data)
            iv_pct   = _interpolate_iv(ts, dataset.iv_daily, default_iv)
            iv_window.append(iv_pct)
            iv_hist  = list(iv_window)

            # Funding rate at this timestamp
            drb_rate = _get_funding_at(ts, dataset.deribit_funding)
            dlt_rate = _get_funding_at(ts, dataset.delta_funding)

            # OI at this timestamp
            cur_oi   = _get_oi_at(ts, dataset.deribit_oi, base_oi)

            # ── execute pending signal at current bar's OPEN (§50) ──────────
            if self._pending_signal is not None:
                sig = self._pending_signal
                self._pending_signal = None
                if not _is_event_risk(ts) and self._gate_ok(ts, len(self._positions)):
                    self._open_position(sig, bar, ts)

            # ── update adapters with current bar ────────────────────────────
            # Pass the PREVIOUS bar's bias so options chain OI is §50 compliant.
            delta_bar = bars_x_map.get(int(ts), bar)  # fallback to Deribit bar
            drb_adapter.update_bar(bar, iv_pct, drb_rate, cur_oi, net_delta_bias=cur_bias)
            dlt_adapter.update_bar(delta_bar, dlt_rate, cur_oi * 0.35)

            # ── monitor open positions ───────────────────────────────────────
            for pos in list(self._positions):
                pos.bars_held += 1
                # Funding accrual every 480 bars (8h at 1-min)
                if pos.bars_held % FUNDING_PERIOD_BARS == 0:
                    rate    = drb_rate if drb_rate != 0 else 0.0001
                    f_cost  = pos.entry_price * pos.size * abs(rate)
                    pos.funding_accrued += f_cost

                # Check stop hit
                stop_hit = (
                    (pos.side == "long"  and bar.low  <= pos.stop_price)
                    or
                    (pos.side == "short" and bar.high >= pos.stop_price)
                )
                if stop_hit:
                    exit_price = pos.stop_price
                    self._close_position(pos, exit_price, ts, "stop")
                    continue

                # Check target hit
                target_hit = (
                    (pos.side == "long"  and bar.high >= pos.target_price)
                    or
                    (pos.side == "short" and bar.low  <= pos.target_price)
                )
                if target_hit:
                    exit_price = pos.target_price
                    self._close_position(pos, exit_price, ts, "target")
                    continue

            # ── compute signals ─────────────────────────────────────────────
            if len(history) < ATR_WINDOW + 5:
                bar_window.append(bar)
                continue

            cvd_score_v  = _compute_cvd_score(history, window=30)
            gex_score_v  = _compute_gex_score(drb_adapter._chain, bar.close)
            # Use RELATIVE funding vs a CAUSAL 7-day trailing average (not the
            # whole-dataset mean) — normal crypto positive funding is neutral,
            # not inherently bearish, and this must never see future prints (§28, §50).
            rel_funding  = drb_rate - _rolling_funding_avg_at(ts, dataset.deribit_funding)
            oi_fund_v    = _compute_oi_funding_score(rel_funding, cur_oi, prev_oi)
            ms_score_v   = _compute_market_structure_score(history)
            iv_score_v   = _iv_score(iv_pct, iv_hist)
            xex_conf_v   = _cross_exchange_confirmation(bar.close, delta_bar.close)

            prev_oi = cur_oi

            # Synthetic chain is disabled; do not invent CVD/EMA skew for next bar.
            cur_bias = 0.0

            # Live direction is CrossExchangeAnalysis.net_bias (historically UNAVAILABLE).
            # Do not substitute EMA, CVD 60/40, or GEX as a direction oracle.
            bias = "NEUTRAL"

            # If bias is NEUTRAL, skip (no directional conviction)
            if bias == "NEUTRAL":
                bar_window.append(bar)
                continue

            # In backtest we use a single price-diff for cross-exchange comparison,
            # which is far less precise than the live multi-factor analysis.
            # Cap the conflict input at 45 so the live -20 penalty (§30, fires at >60)
            # is never triggered by a simple price-spread approximation.
            conflict_capped = min(45.0, 100.0 - xex_conf_v)

            inputs = ScoreInputs(
                gex_score=gex_score_v,
                vanna_score=50.0,
                charm_score=50.0,
                gex_flip_valid=True,
                cvd_score=cvd_score_v,
                options_flow_score=iv_score_v,
                oi_funding_score=oi_fund_v,
                liquidity_score=70.0,
                liquidation_score=50.0,
                market_structure_score=ms_score_v,
                orderflow_score=50.0,
                vanna_charm_combined=50.0,
                cross_exchange_confirmation=xex_conf_v,
                cross_exchange_conflict=conflict_capped,
                footprint_score=50.0,
                data_quality_score=95.0,
                deribit_options_fresh=True,
                delta_fresh=True,
                deribit_fallback_mode=False,
                bias=bias,
                regime="UNKNOWN",
            )

            result: InstitutionalScore = self._scorer.compute(inputs, asset=self._asset)
            self._all_scores.append(result.final_score)

            # Gate is self._min_score ONLY (the --min-score CLI arg) — the single
            # source of truth for backtest execution. result.decision is computed
            # by the scorer against the separate, live-default settings threshold
            # (config.yaml entry.min_institutional_score, 80) and is intentionally
            # NOT consulted here: it must not silently override --min-score. The
            # scorer's own score math (final_score) is completely untouched.
            score_gate_ok = result.final_score >= self._min_score
            if (
                score_gate_ok
                and not _is_event_risk(ts)
                and self._gate_ok(ts, len(self._positions))
            ):
                self._trade_candidates += 1
                logger.debug(
                    "[%s] candidate: final_score=%.1f >= min_score=%.1f  "
                    "(scorer decision label=%s, informational only)",
                    self._asset, result.final_score, self._min_score, result.decision.name,
                )
                # Stage signal; execute at NEXT bar's open (§50 no look-ahead)
                atr_v = _atr(history)
                swing = _swing_level(history, "long" if bias == "BULLISH" else "short")
                self._pending_signal = {
                    "side"          : "long" if bias == "BULLISH" else "short",
                    "atr"           : atr_v,
                    "swing_level"   : swing,
                    "inst_score"    : result.final_score,
                    "conf_score"    : inputs.cross_exchange_confirmation,
                    "gex_s"         : gex_score_v,
                    "cvd_s"         : cvd_score_v,
                    "bar"           : bar,   # signal bar for context
                }

            bar_window.append(bar)

        # Close any remaining open positions at last bar's close
        if bars_d:
            last_bar = bars_d[-1]
            for pos in list(self._positions):
                self._close_position(pos, last_bar.close, last_bar.ts_ms, "eod")

        print(f"\r    {self._asset}: {n_total:,}/{n_total:,} (100%)  "
              f"Total Trades={len(self._trades)}")

        return list(self._trades)

    # ──────────────────────────────────────────────────────────────────────────
    #  Position management
    # ──────────────────────────────────────────────────────────────────────────

    def _open_position(
        self,
        signal  : Dict[str, Any],
        bar     : OHLCVBar,
        ts_ms   : float,
    ) -> None:
        side   = signal["side"]
        atr    = signal["atr"]
        swing  = signal["swing_level"]
        price  = bar.open    # entry at bar open — §50 no look-ahead

        # Structural stop
        if side == "long":
            stop  = min(swing, price - atr * 1.5)
            stop  = max(stop, price * 0.95)   # hard cap: stop ≤ 5% below entry
        else:
            stop  = max(swing, price + atr * 1.5)
            stop  = min(stop, price * 1.05)

        stop_dist = abs(price - stop)
        if stop_dist < price * 0.001:         # guard: stop too tight
            return

        # Target: 1.5R
        if side == "long":
            target = price + stop_dist * TARGET_RISK_RATIO
        else:
            target = price - stop_dist * TARGET_RISK_RATIO

        # Position size: risk% of capital / stop distance
        risk_usd = self._capital * RISK_PER_TRADE_PCT
        size     = risk_usd / stop_dist          # in base currency (e.g. BTC)
        notional = size * price

        # Slippage: SLIP_ATR_MULT of bar range
        bar_range    = bar.high - bar.low
        slip_per_unit = bar_range * SLIP_ATR_MULT
        slip_usd      = slip_per_unit * size

        # Entry fee
        entry_fee = notional * TAKER_FEE_PCT

        trade_id = str(uuid.uuid4())[:12]
        pos = OpenPosition(
            trade_id=trade_id, asset=self._asset, side=side,
            entry_price=price, stop_price=stop, target_price=target,
            size=size, entry_ts_ms=ts_ms,
            entry_fee_usd=entry_fee, slip_entry_usd=slip_usd,
            inst_score=signal["inst_score"],
            conf_score=signal["conf_score"],
            gex_score_val=signal["gex_s"],
            cvd_score_val=signal["cvd_s"],
        )
        self._positions.append(pos)

        # Update anti-overtrading counter §54
        day_key = datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        self._daily_trade_count[day_key] = self._daily_trade_count.get(day_key, 0) + 1

        logger.debug("OPEN %s %s @ %.2f  stop=%.2f  target=%.2f  size=%.4f",
                     trade_id, side, price, stop, target, size)

    def _close_position(
        self,
        pos        : OpenPosition,
        exit_price : float,
        ts_ms      : float,
        reason     : str,
    ) -> None:
        self._positions.remove(pos)

        exit_notional = exit_price * pos.size
        exit_fee      = exit_notional * TAKER_FEE_PCT

        # Exit slippage: smaller than entry (assume passive limit fill on target, market on stop)
        exit_slip = exit_notional * 0.0002 if reason == "target" else exit_notional * 0.0005

        trade = BacktestTrade(
            trade_id=pos.trade_id,
            asset=pos.asset,
            side=pos.side,
            entry_price=pos.entry_price,
            exit_price=exit_price,
            size=pos.size,
            entry_ts_ms=pos.entry_ts_ms,
            exit_ts_ms=ts_ms,
            exit_reason=reason,
            entry_fee_usd=pos.entry_fee_usd,
            exit_fee_usd=exit_fee,
            entry_slippage_usd=pos.slip_entry_usd,
            exit_slippage_usd=exit_slip,
            funding_usd=pos.funding_accrued,
            institutional_score=pos.inst_score,
            confirmation_score=pos.conf_score,
            gex_score=pos.gex_score_val,
            cvd_score=pos.cvd_score_val,
        )
        self._trades.append(trade)

        if trade.net_pnl < 0:
            self._last_loss_ts_ms = ts_ms

        logger.debug("CLOSE %s %s @ %.2f  net_pnl=%.2f  reason=%s",
                     pos.trade_id, pos.side, exit_price, trade.net_pnl, reason)

    # ──────────────────────────────────────────────────────────────────────────
    #  Pre-trade gate (anti-overtrading §54 + max concurrent positions)
    # ──────────────────────────────────────────────────────────────────────────

    def _gate_ok(self, ts_ms: float, n_open: int) -> bool:
        # Max concurrent
        if n_open >= MAX_CONCURRENT_POS:
            return False

        # Cooldown after loss §54
        if ts_ms - self._last_loss_ts_ms < COOLDOWN_AFTER_LOSS:
            return False

        # Max trades per day §54
        day_key = datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        if self._daily_trade_count.get(day_key, 0) >= MAX_TRADES_PER_DAY:
            return False

        return True

    # ──────────────────────────────────────────────────────────────────────────
    #  Score distribution (every evaluated bar, not just executed trades)
    # ──────────────────────────────────────────────────────────────────────────
    def score_distribution_summary(self) -> Dict[str, float]:
        scores = self._all_scores
        if not scores:
            return {"count": 0, "max": 0.0, "avg": 0.0, "min": 0.0,
                     "pct_ge_min_score": 0.0, "pct_ge_65": 0.0, "pct_ge_75": 0.0,
                     "pct_ge_80": 0.0, "trade_candidates": self._trade_candidates}
        n = len(scores)
        return {
            "count"            : n,
            "max"              : max(scores),
            "avg"              : sum(scores) / n,
            "min"              : min(scores),
            "pct_ge_min_score" : sum(1 for s in scores if s >= self._min_score) / n * 100.0,
            "pct_ge_65"        : sum(1 for s in scores if s >= 65.0) / n * 100.0,
            "pct_ge_75"        : sum(1 for s in scores if s >= 75.0) / n * 100.0,
            "pct_ge_80"        : sum(1 for s in scores if s >= 80.0) / n * 100.0,
            "trade_candidates" : self._trade_candidates,
        }


def _max_consecutive_losses(trades: List[BacktestTrade]) -> int:
    """Longest streak of trades with net_pnl <= 0, in chronological (entry) order."""
    streak = 0
    worst  = 0
    for t in sorted(trades, key=lambda x: x.entry_ts_ms):
        if t.net_pnl <= 0:
            streak += 1
            worst = max(worst, streak)
        else:
            streak = 0
    return worst


# ══════════════════════════════════════════════════════════════════════════════
#  Top-level runner
# ══════════════════════════════════════════════════════════════════════════════

def run_backtest(
    days        : int,
    assets      : List[str],
    min_score   : float,
    capital     : float,
    no_download : bool,
    data_dir    : str,
    output_file : Optional[str],
) -> Dict[str, PerformanceReport]:
    loader  = HistoricalLoader(data_dir=Path(data_dir))
    scorer  = InstitutionalScorer()
    metrics = MetricsEngine()

    if not no_download:
        loader.download_all(days=days, assets=assets)

    all_reports: Dict[str, PerformanceReport] = {}
    all_trades : List[BacktestTrade]          = []

    for asset in assets:
        print(f"\nLoading {asset} dataset...")
        try:
            ds = loader.load_dataset(asset, days=days)
        except Exception as exc:
            print(f"  ERROR loading {asset}: {exc}")
            continue

        if not ds.deribit_1m:
            print(f"  {asset}: No OHLCV data — skipping")
            continue

        # This runner cannot reconstruct the live decision state from OHLCV.
        # Refuse to print a performance grade when option-chain, Delta tick/L2,
        # cross-venue bias and execution BBO history are absent.  A zero-trade
        # report in that state is not evidence about the strategy.
        parity = preflight_production_parity(ds, asset=asset)
        if not parity.can_run_true_e2e:
            print(
                f"  {asset}: TRUE_E2E_BLOCKED — historical inputs cannot "
                "reconstruct the live PAPER decision path."
            )
            for blocker in parity.blockers:
                print(f"    - {blocker}")
            print(
                "  No P&L/grade emitted. Use event-complete Delta/Deribit "
                "tick+L2+option-chain replay data."
            )
            continue

        engine = BacktestEngine(
            scorer=scorer, asset=asset,
            capital=capital / len(assets),
            min_score=min_score,
        )
        trades = engine.run(ds)
        all_trades.extend(trades)

        dist = engine.score_distribution_summary()
        n_long  = sum(1 for t in trades if t.side == "long")
        n_short = sum(1 for t in trades if t.side == "short")
        max_streak = _max_consecutive_losses(trades)
        print(
            f"\n  [{asset}] FINAL_INSTITUTIONAL_SCORE distribution over "
            f"{dist['count']:,} evaluated bars  (min_score={min_score:.1f}):\n"
            f"    max={dist['max']:.1f}  avg={dist['avg']:.1f}  min={dist['min']:.1f}\n"
            f"    % bars >= min_score: {dist['pct_ge_min_score']:.1f}%   "
            f"(>=65: {dist['pct_ge_65']:.1f}%  >=75: {dist['pct_ge_75']:.1f}%  >=80: {dist['pct_ge_80']:.1f}%)\n"
            f"    Trade candidates (score+risk gate passed): {dist['trade_candidates']:,}\n"
            f"    Total trades: {len(trades)}  (Long={n_long}  Short={n_short})\n"
            f"    Max consecutive losses: {max_streak}"
        )

        rep = metrics.compute(
            trades=trades,
            start_capital=capital / len(assets),
            backtest_days=days,
            min_score=min_score,
        )
        all_reports[asset] = rep
        metrics.print_report(rep)

        # Export per-asset CSV
        csv_path = Path(data_dir) / f"{asset}_trades_{days}d.csv"
        metrics.export_trades_csv(trades, csv_path)
        print(f"  Trade log: {csv_path}")

    # Combined report (if multiple assets)
    if len(assets) > 1 and all_trades:
        print("\n\n=== COMBINED PORTFOLIO REPORT ===")
        combined = metrics.compute(
            trades=all_trades,
            start_capital=capital,
            backtest_days=days,
            min_score=min_score,
        )
        all_reports["COMBINED"] = combined
        metrics.print_report(combined)

    if output_file:
        out = {
            k: v.to_dict()
            for k, v in all_reports.items()
        }
        with open(output_file, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2)
        print(f"\nResults written to: {output_file}")

    return all_reports


# ══════════════════════════════════════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════════════════════════════════════

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="V3.2 Backtest Engine — replay historical data through the signal pipeline",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    p.add_argument(
        "--days", type=int, default=90,
        help="Number of calendar days to backtest (default: 90)",
    )
    p.add_argument(
        "--assets", nargs="+", default=["BTC"],
        help="Assets to backtest  (default: BTC)",
    )
    p.add_argument(
        "--min-score", type=float, default=DEFAULT_MIN_SCORE,
        help=f"Minimum institutional score to trade (default: {DEFAULT_MIN_SCORE})",
    )
    p.add_argument(
        "--capital", type=float, default=100_000.0,
        help="Starting capital in USD (default: 100000)",
    )
    p.add_argument(
        "--no-download", action="store_true",
        help="Skip data download; use existing cached data only",
    )
    p.add_argument(
        "--data-dir", type=str,
        default=str(_HERE / "data"),
        help="Cache directory for historical data",
    )
    p.add_argument(
        "--output", type=str, default=None,
        help="Save JSON results to this file",
    )
    p.add_argument(
        "--log-level", default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
    )
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    print("=" * 62)
    print("  V3.2 BACKTEST ENGINE")
    print(f"  Days={args.days}  Assets={args.assets}  "
          f"MinScore={args.min_score}  Capital=${args.capital:,.0f}")
    print("=" * 62)

    reports = run_backtest(
        days=args.days,
        assets=[a.upper() for a in args.assets],
        min_score=args.min_score,
        capital=args.capital,
        no_download=args.no_download,
        data_dir=args.data_dir,
        output_file=args.output,
    )

    if not reports:
        print("\nNo results generated. Check data and try again.")
        sys.exit(1)

    print("\nBacktest complete.")


if __name__ == "__main__":
    main()
