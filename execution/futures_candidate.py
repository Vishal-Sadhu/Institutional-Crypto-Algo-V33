"""
Frozen futures candidate preview.

Reuses the existing Delta ticker / spread / GEX-flip stop / sizing path.
Does not place an order. Does not change stop or size formulas.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from adapters.deribit_adapter import DataStatus
from config.settings import AssetConfig
from risk.risk_manager import RiskManager, select_delta_liquidity_level


@dataclass
class FuturesCandidate:
    approved: bool
    reason: str
    symbol: str = ""
    side: str = ""
    current_price: float = 0.0
    entry: float = 0.0
    stop: float = 0.0
    target: float = 0.0
    size: float = 0.0
    notional: float = 0.0
    risk_usd: float = 0.0
    quality: float = 0.0
    spread_pct: float = 0.0
    atr_pct: float = 0.0
    signed_delta_usd: float = 0.0
    scaled: bool = False

    def scale(self, factor: float) -> "FuturesCandidate":
        if factor >= 1.0 - 1e-12 or self.size <= 0:
            return self
        if factor <= 0:
            self.approved = False
            self.reason = "FUTURES_SCALE_ZERO"
            self.size = 0.0
            self.notional = 0.0
            self.risk_usd = 0.0
            self.signed_delta_usd = 0.0
            self.scaled = True
            return self
        self.size *= factor
        self.notional *= factor
        self.risk_usd *= factor
        self.signed_delta_usd *= factor
        self.scaled = True
        self.reason = f"FUTURES_SCALED:{factor:.4f}"
        return self


def build_futures_candidate(
    *,
    delta: Any,
    risk: RiskManager,
    asset_cfg: AssetConfig,
    bias: str,
    liquidity_score: float,
    conviction_score: float,
    gamma_flip: float,
    gex_valid: bool,
    greeks_valid: bool,
) -> FuturesCandidate:
    """
    Same gates and geometry as main_async._build_and_submit_trade, without execute().
    """
    symbol = asset_cfg.perp_symbol_delta
    rejected = FuturesCandidate(approved=False, reason="", symbol=symbol)

    if not gex_valid or not greeks_valid:
        rejected.reason = "INVALID_GEX_OR_GREEKS"
        return rejected
    if bias == "BULLISH":
        side = "buy"
    elif bias == "BEARISH":
        side = "sell"
    else:
        rejected.reason = "NEUTRAL_BIAS"
        return rejected

    ticker, t_status = delta.get_ticker(symbol)
    if t_status != DataStatus.VALID or not ticker:
        rejected.reason = "DELTA_TICKER_STALE"
        return rejected
    ob, ob_status = delta.get_orderbook(symbol)
    if ob_status != DataStatus.VALID or ob is None or not ob.bids or not ob.asks:
        rejected.reason = "DELTA_ORDER_BOOK_UNAVAILABLE"
        return rejected
    if ob.spread_pct > asset_cfg.max_spread_pct:
        rejected.reason = f"SPREAD={ob.spread_pct:.5f}>{asset_cfg.max_spread_pct}"
        rejected.spread_pct = ob.spread_pct
        return rejected

    current_price = ticker.mark_price or ticker.last
    if current_price <= 0:
        rejected.reason = "DELTA_PRICE_MISSING"
        return rejected

    if side == "buy":
        entry = ticker.bid or current_price * 0.9998
    else:
        entry = ticker.ask or current_price * 1.0002

    liquidity_level = select_delta_liquidity_level(side, ob, current_price)
    stop, target, atr_proxy = risk.compute_live_stop_and_target(
        side=side,
        current_price=current_price,
        entry_price=entry,
        gamma_flip=gamma_flip,
        liquidity_level=liquidity_level,
    )
    risk_dist = abs(entry - stop)
    if risk_dist <= 0:
        rejected.reason = "ZERO_STOP_DISTANCE"
        rejected.entry = entry
        rejected.stop = stop
        return rejected

    sizing = risk.compute_position_size(
        symbol=symbol,
        side=side,
        entry_price=entry,
        stop_price=stop,
        conviction_score=conviction_score,
        atr_pct=(atr_proxy / current_price) * 100.0,
        liquidity_score=liquidity_score,
    )
    if not sizing.allowed:
        rejected.reason = f"SIZING:{sizing.block_reason}"
        rejected.entry = entry
        rejected.stop = stop
        rejected.target = target
        return rejected

    sign = 1.0 if side == "buy" else -1.0
    return FuturesCandidate(
        approved=True,
        reason="OK",
        symbol=symbol,
        side=side,
        current_price=current_price,
        entry=entry,
        stop=stop,
        target=target,
        size=sizing.size,
        notional=sizing.notional_usd,
        risk_usd=sizing.risk_usd,
        quality=float(liquidity_score),
        spread_pct=ob.spread_pct,
        atr_pct=(atr_proxy / current_price) * 100.0,
        signed_delta_usd=sign * sizing.notional_usd,
    )
