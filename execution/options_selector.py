"""
Deterministic Deribit option contract selector.

Uses the live chain only. Does not fabricate OI/IV/greeks.
Greeks: exchange greeks if present and non-zero, else the existing
Black-Scholes method from dealer_gex (CALCULATED from real spot + mark_iv).
"""
from __future__ import annotations

import time
from typing import List, Optional, Tuple

from adapters.deribit_adapter import DataStatus, OptionStrike, OptionsChainSnapshot
from analytics.dealer_gex import black_scholes_greeks
from config.settings import AssetConfig, OptionsExecutionConfig
from execution.options_types import DataOrigin, OptionCandidate


def _origin(exchange_val: float, calculated_val: float, eps: float = 1e-18) -> Tuple[float, DataOrigin]:
    if abs(exchange_val) > eps:
        return float(exchange_val), DataOrigin.REAL_EXCHANGE_DATA
    if abs(calculated_val) > eps:
        return float(calculated_val), DataOrigin.CALCULATED
    return 0.0, DataOrigin.UNAVAILABLE


def _usd(coin_px: float, underlying: float) -> float:
    return float(coin_px) * float(underlying) if underlying > 0 and coin_px > 0 else 0.0


def enrich_candidate(
    opt: OptionStrike,
    currency: str,
    cfg: OptionsExecutionConfig,
    risk_free_rate: float = 0.0,
    now_ts: Optional[float] = None,
) -> OptionCandidate:
    now = now_ts if now_ts is not None else time.time()
    t_years = max(0.0, (opt.expiry_ts - now) / 86_400.0 / 365.0)
    calc = None
    if opt.underlying > 0 and opt.iv > 0.001 and t_years > 1.0 / 365.0:
        calc = black_scholes_greeks(
            opt.underlying, opt.strike, t_years, risk_free_rate, opt.iv, opt.opt_type
        )
    calc = calc or {}

    delta, d_orig = _origin(opt.delta, calc.get("delta", 0.0))
    gamma, g_orig = _origin(opt.gamma, calc.get("gamma", 0.0))
    vega, v_orig = _origin(opt.vega, calc.get("vega", 0.0))
    theta, t_orig = _origin(opt.theta, calc.get("theta", 0.0))

    iv_orig = DataOrigin.REAL_EXCHANGE_DATA if opt.iv > 0 else DataOrigin.UNAVAILABLE
    oi_orig = DataOrigin.REAL_EXCHANGE_DATA if opt.oi > 0 else DataOrigin.UNAVAILABLE
    vol_orig = DataOrigin.REAL_EXCHANGE_DATA if opt.volume > 0 else DataOrigin.UNAVAILABLE
    bid_orig = DataOrigin.REAL_EXCHANGE_DATA if opt.bid > 0 else DataOrigin.UNAVAILABLE
    ask_orig = DataOrigin.REAL_EXCHANGE_DATA if opt.ask > 0 else DataOrigin.UNAVAILABLE

    mid_coin = (opt.bid + opt.ask) / 2.0 if opt.bid > 0 and opt.ask > 0 else 0.0
    spread_pct = (
        (opt.ask - opt.bid) / opt.bid * 100.0
        if opt.bid > 0 and opt.ask >= opt.bid
        else 999.0
    )
    cand = OptionCandidate(
        strike=opt,
        currency=currency.upper(),
        right=opt.opt_type,
        bid_coin=opt.bid,
        ask_coin=opt.ask,
        mid_coin=mid_coin,
        bid_usd=_usd(opt.bid, opt.underlying),
        ask_usd=_usd(opt.ask, opt.underlying),
        mid_usd=_usd(mid_coin, opt.underlying),
        spread_pct=spread_pct,
        delta=delta,
        gamma=gamma,
        vega=vega,
        theta=theta,
        iv=opt.iv,
        oi=opt.oi,
        volume=opt.volume,
        hours_to_expiry=opt.hours_to_expiry,
        provenance={
            "underlying": DataOrigin.REAL_EXCHANGE_DATA.value,
            "instrument": DataOrigin.REAL_EXCHANGE_DATA.value,
            "strike": DataOrigin.REAL_EXCHANGE_DATA.value,
            "expiry": DataOrigin.REAL_EXCHANGE_DATA.value,
            "bid": bid_orig.value,
            "ask": ask_orig.value,
            "mid": DataOrigin.DERIVED_FROM_REAL.value if mid_coin > 0 else DataOrigin.UNAVAILABLE.value,
            "spread": DataOrigin.DERIVED_FROM_REAL.value if spread_pct < 900 else DataOrigin.UNAVAILABLE.value,
            "iv": iv_orig.value,
            "delta": d_orig.value,
            "gamma": g_orig.value,
            "vega": v_orig.value,
            "theta": t_orig.value,
            "vanna": DataOrigin.CALCULATED.value if abs(calc.get("vanna", 0.0)) > 1e-18 else DataOrigin.UNAVAILABLE.value,
            "charm": DataOrigin.CALCULATED.value if abs(calc.get("charm", 0.0)) > 1e-18 else DataOrigin.UNAVAILABLE.value,
            "oi": oi_orig.value,
            "volume": vol_orig.value,
            "bid_usd": DataOrigin.DERIVED_FROM_REAL.value if cand_usd_ok(opt) else DataOrigin.UNAVAILABLE.value,
        },
    )
    return cand


def cand_usd_ok(opt: OptionStrike) -> bool:
    return opt.bid > 0 and opt.underlying > 0


def reject_reason(cand: OptionCandidate, cfg: OptionsExecutionConfig, currency: str) -> str:
    inst = cand.instrument.upper()
    ccy = currency.upper()
    if not inst.startswith(f"{ccy}-"):
        return "CURRENCY_MISMATCH"
    if cand.right not in ("call", "put"):
        return "INVALID_RIGHT"
    if cand.hours_to_expiry <= 0:
        return "EXPIRED"
    if cand.hours_to_expiry < cfg.min_expiry_h:
        return "EXPIRY_TOO_NEAR"
    if cand.hours_to_expiry > cfg.max_expiry_days * 24.0:
        return "EXPIRY_TOO_FAR"
    if cand.provenance.get("bid") != DataOrigin.REAL_EXCHANGE_DATA.value:
        return "MISSING_BID"
    if cand.provenance.get("ask") != DataOrigin.REAL_EXCHANGE_DATA.value:
        return "MISSING_ASK"
    if cand.ask_coin < cand.bid_coin:
        return "CROSSED_QUOTE"
    if cand.bid_coin < cfg.min_quote or cand.ask_coin < cfg.min_quote:
        return "QUOTE_TOO_SMALL"
    if cand.spread_pct > cfg.max_spread_pct:
        return "SPREAD_TOO_WIDE"
    if cand.provenance.get("iv") == DataOrigin.UNAVAILABLE.value:
        return "IV_UNAVAILABLE"
    abs_d = abs(cand.delta)
    if abs_d < cfg.delta_min_abs or abs_d > cfg.delta_max_abs:
        return "DELTA_OUT_OF_RANGE"
    if cand.provenance.get("oi") == DataOrigin.UNAVAILABLE.value or cand.oi < cfg.min_oi_contracts:
        return "INSUFFICIENT_OI"
    if cfg.min_volume_contracts > 0 and cand.volume < cfg.min_volume_contracts:
        return "INSUFFICIENT_VOLUME"
    if cand.provenance.get("delta") == DataOrigin.UNAVAILABLE.value:
        return "DELTA_UNAVAILABLE"
    return ""


def rank_candidate(cand: OptionCandidate, cfg: OptionsExecutionConfig) -> float:
    """Higher is better. Objective, not OOS-fit."""
    target = cfg.target_delta_abs
    delta_pen = min(1.0, abs(abs(cand.delta) - target) / max(target, 1e-6))
    spread_pen = min(1.0, cand.spread_pct / max(cfg.max_spread_pct, 1e-6))
    oi_term = min(1.0, cand.oi / max(cfg.oi_rank_ref, 1.0))
    if cand.provenance.get("volume") == DataOrigin.REAL_EXCHANGE_DATA.value:
        vol_term = min(1.0, cand.volume / max(cfg.volume_rank_ref, 1.0))
    else:
        vol_term = 0.0
    return (
        cfg.rank_delta_w * (1.0 - delta_pen)
        + cfg.rank_spread_w * (1.0 - spread_pen)
        + cfg.rank_oi_w * oi_term
        + cfg.rank_volume_w * vol_term
    )


def select_option(
    chain: Optional[OptionsChainSnapshot],
    chain_status: DataStatus,
    currency: str,
    bias: str,
    cfg: OptionsExecutionConfig,
    asset_cfg: Optional[AssetConfig] = None,
    risk_free_rate: float = 0.0,
) -> Tuple[Optional[OptionCandidate], List[OptionCandidate], str]:
    """
    Return (best, all_evaluated, reject_or_ok).
    Neutral/failed gates must be handled by the caller — this only filters contracts.
    """
    ccy = currency.upper()
    if bias == "BULLISH":
        right = "call"
    elif bias == "BEARISH":
        right = "put"
    else:
        return None, [], "NO_TRADE_NEUTRAL_BIAS"

    if chain is None or chain_status != DataStatus.VALID:
        return None, [], "CHAIN_STALE_OR_MISSING"
    if chain.currency.upper() != ccy:
        return None, [], "CHAIN_CURRENCY_MISMATCH"
    if not chain.freshness.is_fresh:
        return None, [], "CHAIN_STALE"

    min_oi = cfg.min_oi_contracts
    min_h = cfg.min_expiry_h
    if asset_cfg is not None:
        min_oi = max(min_oi, float(asset_cfg.options_min_oi_contracts))
        min_h = max(min_h, float(asset_cfg.options_min_expiry_h))

    evaluated: List[OptionCandidate] = []
    eligible: List[OptionCandidate] = []
    for opt in chain.strikes.values():
        cand = enrich_candidate(opt, ccy, cfg, risk_free_rate=risk_free_rate)
        if cand.right != right:
            cand.reject_reason = "WRONG_RIGHT"
            evaluated.append(cand)
            continue
        reason = reject_reason(cand, cfg, ccy)
        if min_h > cfg.min_expiry_h and cand.hours_to_expiry < min_h:
            reason = reason or "EXPIRY_TOO_NEAR"
        if cand.oi < min_oi and not reason:
            reason = "INSUFFICIENT_OI"
        cand.reject_reason = reason
        cand.rank_score = 0.0 if reason else rank_candidate(cand, cfg)
        evaluated.append(cand)
        if not reason:
            eligible.append(cand)

    if not eligible:
        return None, evaluated, "NO_ELIGIBLE_CONTRACT"

    eligible.sort(key=lambda c: (-c.rank_score, c.spread_pct, -c.oi))
    best = eligible[0]
    return best, evaluated, "OK"
