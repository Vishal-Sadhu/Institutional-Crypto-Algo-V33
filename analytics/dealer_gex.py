"""
V3.2 Dealer GEX / Vanna / Charm Engine
(Spec §4.A, §19, §20, §21, §22)

GEX_PRIORITY = [deribit, delta_exchange]
Real Gamma Flip is valid ONLY when both venue flips sit within ±0.4%.
Never trade on Delta GEX alone.
If Deribit options chain STALE > 5 s → NO TRADE.

Dealer-short convention (Spec §20):
  Call GEX  = − gamma · OI · multiplier · S²     (dealers short calls)
  Put  GEX  = + gamma · OI · multiplier · S²     (dealers short puts, sign-flipped)
  Total GEX = Σ Call GEX + Σ Put GEX

Above Flip + Positive GEX → supportive / mean-reversion.
Below Flip + Negative GEX → resistance-heavy / trending.
"""
from __future__ import annotations

import logging
import math
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from config.settings import AnalyticsConfig, AssetConfig, TTL, get_settings
from adapters.deribit_adapter import (
    DataStatus,
    DeribitAdapter,
    FreshnessMeta,
    OptionStrike,
    OptionsChainSnapshot,
    _now_ms,
)
from adapters.delta_adapter import DeltaAdapter

logger = logging.getLogger(__name__)

FLIP_INTERPOLATED = "INTERPOLATED_ZERO_CROSS"
FLIP_EXACT = "EXACT_ZERO"
FLIP_NONE = "NO_ZERO_CROSS"
_GENUINE_FLIP_METHODS = frozenset({FLIP_INTERPOLATED, FLIP_EXACT})

_SQRT_2PI = math.sqrt(2.0 * math.pi)
_SQRT_2 = math.sqrt(2.0)


# ══════════════════════════════════════════════════════════════════════════════
#  Black-Scholes (r typically 0 for crypto). No scipy dependency.
# ══════════════════════════════════════════════════════════════════════════════
def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / _SQRT_2PI


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / _SQRT_2))


def _d1_d2(spot: float, strike: float, t_years: float, rate: float, iv: float) -> Optional[Tuple[float, float]]:
    if spot <= 0.0 or strike <= 0.0 or t_years <= 1e-8 or iv <= 1e-8:
        return None
    vol_sqrt_t = iv * math.sqrt(t_years)
    if vol_sqrt_t <= 1e-12:
        return None
    d1 = (math.log(spot / strike) + (rate + 0.5 * iv * iv) * t_years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    return d1, d2


def black_scholes_greeks(
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    iv: float,
    opt_type: str,
) -> Optional[Dict[str, float]]:
    """
    Analytical BS greeks.
    Vanna = dΔ/dσ = −n(d1)·d2 / σ
    Charm = dΔ/dτ (per year); r=q=0 → n(d1)·d2 / (2T) for a call,
            with the put adjustment − r·N(−d1) collapsing to the same n(d1) term
            plus the digital decay of N(d1)−1.
    """
    pair = _d1_d2(spot, strike, t_years, rate, iv)
    if pair is None:
        return None
    d1, d2 = pair
    n_d1 = _norm_pdf(d1)
    sqrt_t = math.sqrt(t_years)
    is_call = opt_type.lower().startswith("c")

    delta = _norm_cdf(d1) if is_call else _norm_cdf(d1) - 1.0
    gamma = n_d1 / (spot * iv * sqrt_t)
    vega = spot * n_d1 * sqrt_t / 100.0          # USD per 1 vol-point
    # Theta (per calendar day)
    theta_yr = -(spot * n_d1 * iv) / (2.0 * sqrt_t)
    disc = math.exp(-rate * t_years)
    if is_call:
        theta_yr -= rate * strike * disc * _norm_cdf(d2)
    else:
        theta_yr += rate * strike * disc * _norm_cdf(-d2)
    theta = theta_yr / 365.0

    vanna = -n_d1 * d2 / iv                      # dΔ / dσ  (vol in decimal)

    # Charm (per year). With r≈0: n(d1)*d2/(2T) for calls;
    # puts add the decay of the −1 digital.
    denom = 2.0 * t_years * iv * sqrt_t
    if abs(denom) < 1e-16:
        charm = 0.0
    else:
        charm = -n_d1 * (2.0 * rate * t_years - d2 * iv * sqrt_t) / denom
        if not is_call:
            charm += rate * _norm_pdf(-d1) * 0.0   # r=0 → no extra term
            charm -= 0.0

    return {
        "delta": delta,
        "gamma": gamma,
        "vega": vega,
        "theta": theta,
        "vanna": vanna,
        "charm": charm,
        "d1": d1,
        "d2": d2,
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Per-strike GEX / Vanna / Charm row
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ZeroCross:
    """Zero-cross result. flip is 0.0 unless the method is genuine."""
    method: str = FLIP_NONE
    flip: float = 0.0
    nearest_abs_gex_strike: float = 0.0
    nearest_abs_gex: float = 0.0
    from_strike: float = 0.0
    to_strike: float = 0.0


@dataclass
class GEXStrikeRow:
    instrument      : str
    expiry_str      : str
    expiry_ts       : float
    strike          : float
    opt_type        : str
    iv              : float
    oi              : float
    oi_usd          : float
    volume          : float
    gamma           : float
    delta           : float
    vega            : float
    theta           : float
    vanna           : float
    charm           : float
    gex_usd         : float
    vanna_usd       : float
    charm_usd       : float
    days_to_expiry  : float


# ══════════════════════════════════════════════════════════════════════════════
#  Venue snapshot (Deribit or Delta)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class VenueGEXSnapshot:
    exchange            : str
    asset               : str
    spot_price          : float = 0.0
    ts_ms               : float = field(default_factory=_now_ms)

    net_gex_usd         : float = 0.0
    call_gex_usd        : float = 0.0
    put_gex_usd         : float = 0.0
    gamma_flip          : float = 0.0
    zero_gamma          : float = 0.0

    net_vanna_usd       : float = 0.0
    vanna_flip          : float = 0.0
    net_charm_usd       : float = 0.0

    iv_atm              : float = 0.0
    iv_rank             : float = 50.0
    iv_skew_25d         : float = 0.0

    gex_by_strike       : Dict[float, float] = field(default_factory=dict)
    gex_by_expiry       : Dict[str, float] = field(default_factory=dict)
    gex_by_maturity_bucket: Dict[str, float] = field(default_factory=dict)
    vanna_by_strike     : Dict[float, float] = field(default_factory=dict)
    charm_by_strike     : Dict[float, float] = field(default_factory=dict)
    concentration_top_n : float = 0.0
    eligible_strikes    : int = 0
    gex_valid           : bool = False
    greeks_valid        : bool = False
    rows                : List[GEXStrikeRow] = field(default_factory=list)

    flip_method         : str = FLIP_NONE
    nearest_abs_gex_strike: float = 0.0
    nearest_abs_gex     : float = 0.0
    flip_from_strike    : float = 0.0
    flip_to_strike      : float = 0.0

    freshness           : FreshnessMeta = field(default_factory=FreshnessMeta)
    status              : DataStatus = DataStatus.MISSING

    @property
    def above_flip(self) -> bool:
        return self.spot_price > 0.0 and self.gamma_flip > 0.0 and self.spot_price >= self.gamma_flip

    @property
    def positive_gex(self) -> bool:
        return self.net_gex_usd > 0.0

    @property
    def supportive(self) -> bool:
        """Spec §20: Above Flip + Positive GEX = Supportive."""
        return self.above_flip and self.positive_gex

    @property
    def resistance_heavy(self) -> bool:
        """Spec §20: Below Flip + Negative GEX = Resistance heavy / trending."""
        return (not self.above_flip) and (not self.positive_gex) and self.gamma_flip > 0.0


# ══════════════════════════════════════════════════════════════════════════════
#  Combined dealer positioning result
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class DealerGEXResult:
    asset                   : str
    ts_ms                   : float = field(default_factory=_now_ms)

    deribit                 : Optional[VenueGEXSnapshot] = None
    delta                   : Optional[VenueGEXSnapshot] = None

    # Primary (Deribit) levels used for trading
    gamma_flip              : float = 0.0
    zero_gamma              : float = 0.0
    net_gex_usd             : float = 0.0
    net_vanna_usd           : float = 0.0
    net_charm_usd           : float = 0.0
    vanna_flip              : float = 0.0

    flip_agreement          : bool = False
    flip_diff_pct           : float = 0.0
    flip_valid              : bool = False          # both flips within ±0.4%
    flip_method             : str = FLIP_NONE
    delta_flip_method       : str = FLIP_NONE

    # Design-only matched-surface compare. Never used for scoring or flip_valid.
    matched_delta_flip      : float = 0.0
    matched_deribit_flip    : float = 0.0
    matched_delta_method    : str = FLIP_NONE
    matched_deribit_method  : str = FLIP_NONE
    matched_overlap_pairs   : int = 0
    matched_delta_pairs     : int = 0
    matched_deribit_pairs   : int = 0
    matched_coverage_delta  : float = 0.0
    matched_coverage_deribit: float = 0.0
    matched_overlap_expiries: int = 0

    gex_valid               : bool = False          # Deribit chain produced eligible GEX rows
    greeks_valid            : bool = False
    eligible_strikes        : int = 0
    call_gex_usd            : float = 0.0
    put_gex_usd             : float = 0.0
    distance_to_flip        : float = 0.0
    distance_to_flip_pct    : float = 0.0
    gex_by_maturity_bucket  : Dict[str, float] = field(default_factory=dict)
    gex_by_expiry           : Dict[str, float] = field(default_factory=dict)
    spot_price              : float = 0.0

    dealer_gex_score        : float = 50.0          # 0–100
    vanna_score             : float = 50.0
    charm_score             : float = 50.0
    regime_hint             : str = "UNKNOWN"       # MEAN_REVERSION | TRENDING | MIXED

    deribit_fresh           : bool = False
    delta_fresh             : bool = False
    trade_allowed           : bool = False
    block_reason            : str = ""

    freshness               : FreshnessMeta = field(
        default_factory=lambda: FreshnessMeta(
            ttl_ms=TTL.OPTIONS_CHAIN,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
            source_exchange="deribit",
        )
    )

    def as_dict(self) -> Dict[str, Any]:
        return {
            "asset": self.asset,
            "ts_ms": self.ts_ms,
            "gamma_flip": self.gamma_flip,
            "zero_gamma": self.zero_gamma,
            "net_gex_usd": self.net_gex_usd,
            "net_vanna_usd": self.net_vanna_usd,
            "net_charm_usd": self.net_charm_usd,
            "vanna_flip": self.vanna_flip,
            "flip_agreement": self.flip_agreement,
            "flip_diff_pct": self.flip_diff_pct,
            "flip_valid": self.flip_valid,
            "flip_method": self.flip_method,
            "delta_flip_method": self.delta_flip_method,
            "matched_delta_flip": self.matched_delta_flip,
            "matched_deribit_flip": self.matched_deribit_flip,
            "matched_delta_method": self.matched_delta_method,
            "matched_deribit_method": self.matched_deribit_method,
            "matched_overlap_pairs": self.matched_overlap_pairs,
            "matched_coverage_delta": self.matched_coverage_delta,
            "matched_coverage_deribit": self.matched_coverage_deribit,
            "gex_valid": self.gex_valid,
            "greeks_valid": self.greeks_valid,
            "eligible_strikes": self.eligible_strikes,
            "call_gex_usd": self.call_gex_usd,
            "put_gex_usd": self.put_gex_usd,
            "distance_to_flip": self.distance_to_flip,
            "distance_to_flip_pct": self.distance_to_flip_pct,
            "gex_by_maturity_bucket": dict(self.gex_by_maturity_bucket),
            "gex_by_expiry": dict(self.gex_by_expiry),
            "spot_price": self.spot_price,
            "dealer_gex_score": self.dealer_gex_score,
            "vanna_score": self.vanna_score,
            "charm_score": self.charm_score,
            "regime_hint": self.regime_hint,
            "deribit_fresh": self.deribit_fresh,
            "delta_fresh": self.delta_fresh,
            "trade_allowed": self.trade_allowed,
            "block_reason": self.block_reason,
            "freshness": self.freshness.as_dict(),
        }


# ══════════════════════════════════════════════════════════════════════════════
#  Engine
# ══════════════════════════════════════════════════════════════════════════════
class DealerGEXEngine:
    """
    Primary: Deribit options chain.
    Confirmation: Delta options chain (when listed).
    Spec §4.A: Deribit data must NOT directly trigger a Delta order —
    this engine only publishes scores / levels.
    """

    def __init__(
        self,
        deribit: DeribitAdapter,
        delta: DeltaAdapter,
        asset_cfg: AssetConfig,
        analytics: Optional[AnalyticsConfig] = None,
    ) -> None:
        self._deribit = deribit
        self._delta = delta
        self._asset = asset_cfg
        self._cfg = analytics or get_settings().analytics
        self._iv_history: List[float] = []
        self._last_result: Optional[DealerGEXResult] = None
        self._last_deribit: Optional[VenueGEXSnapshot] = None
        self._last_delta: Optional[VenueGEXSnapshot] = None

    # ──────────────────────────────────────────────────────────────────────────
    #  Public API
    # ──────────────────────────────────────────────────────────────────────────
    def compute(self) -> DealerGEXResult:
        result = DealerGEXResult(asset=self._asset.symbol, ts_ms=_now_ms())
        currency = self._asset.options_currency

        drb_chain, drb_status = self._deribit.get_options_chain(currency)
        result.deribit_fresh = drb_status == DataStatus.VALID
        result.freshness = (
            drb_chain.freshness
            if drb_chain is not None
            else FreshnessMeta(
                ttl_ms=TTL.OPTIONS_CHAIN,
                exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
                source_exchange="deribit",
            )
        )
        result.freshness.check()

        if drb_chain is None or drb_status != DataStatus.VALID:
            result.trade_allowed = False
            result.block_reason = (
                "DERIBIT_OPTIONS_STALE: chain missing or age > 5s — §4.A / §41 NO TRADE"
            )
            logger.warning("DealerGEX [%s]: %s", self._asset.symbol, result.block_reason)
            self._last_result = result
            return result

        spot = drb_chain.spot_ref or self._deribit.get_spot_ref(currency)
        if spot <= 0.0:
            result.trade_allowed = False
            result.block_reason = "SPOT_MISSING: cannot compute GEX without a spot reference"
            self._last_result = result
            return result

        deribit_snap = self._compute_venue(
            exchange="deribit",
            chain=drb_chain,
            status=drb_status,
            spot=spot,
            exchange_limit_ms=TTL.DERIBIT_FRESHNESS,
        )
        result.deribit = deribit_snap
        self._last_deribit = deribit_snap

        dlt_chain, dlt_status = self._delta.get_options_chain(currency)
        result.delta_fresh = dlt_status == DataStatus.VALID
        delta_snap: Optional[VenueGEXSnapshot] = None
        if dlt_chain is not None and dlt_status == DataStatus.VALID and dlt_chain.strikes:
            dlt_spot = dlt_chain.spot_ref or spot
            delta_snap = self._compute_venue(
                exchange="delta",
                chain=dlt_chain,
                status=dlt_status,
                spot=dlt_spot,
                exchange_limit_ms=TTL.OPTIONS_CHAIN,
            )
            result.delta = delta_snap
            self._last_delta = delta_snap

        # Primary levels always come from Deribit
        result.gamma_flip = deribit_snap.gamma_flip
        result.zero_gamma = deribit_snap.zero_gamma
        result.flip_method = deribit_snap.flip_method
        result.delta_flip_method = delta_snap.flip_method if delta_snap is not None else FLIP_NONE
        self._attach_matched_surface(result, deribit_snap, delta_snap)
        result.net_gex_usd = deribit_snap.net_gex_usd
        result.net_vanna_usd = deribit_snap.net_vanna_usd
        result.net_charm_usd = deribit_snap.net_charm_usd
        result.vanna_flip = deribit_snap.vanna_flip
        result.call_gex_usd = deribit_snap.call_gex_usd
        result.put_gex_usd = deribit_snap.put_gex_usd
        result.eligible_strikes = deribit_snap.eligible_strikes
        result.gex_valid = deribit_snap.gex_valid
        result.greeks_valid = deribit_snap.greeks_valid
        result.gex_by_maturity_bucket = dict(deribit_snap.gex_by_maturity_bucket)
        result.gex_by_expiry = dict(deribit_snap.gex_by_expiry)
        result.spot_price = deribit_snap.spot_price
        if deribit_snap.spot_price > 0.0 and deribit_snap.gamma_flip > 0.0:
            result.distance_to_flip = deribit_snap.spot_price - deribit_snap.gamma_flip
            result.distance_to_flip_pct = (
                result.distance_to_flip / deribit_snap.spot_price * 100.0
            )

        if not result.gex_valid:
            result.trade_allowed = False
            result.block_reason = (
                "INVALID_GEX: no eligible Deribit option rows after expiry/OI/IV/greeks filter"
            )
            logger.warning("DealerGEX [%s]: %s", self._asset.symbol, result.block_reason)
            self._last_result = result
            return result

        # §4.A / §20: flip valid only when both venues have a genuine
        # zero-cross and agree within ±0.4%. Fallback strikes are not flips.
        if (
            delta_snap is not None
            and delta_snap.gamma_flip > 0.0
            and deribit_snap.gamma_flip > 0.0
            and delta_snap.flip_method in _GENUINE_FLIP_METHODS
            and deribit_snap.flip_method in _GENUINE_FLIP_METHODS
            and spot > 0.0
        ):
            result.flip_diff_pct = (
                abs(deribit_snap.gamma_flip - delta_snap.gamma_flip) / spot * 100.0
            )
            result.flip_agreement = result.flip_diff_pct <= self._asset.gex_flip_tolerance_pct
            result.flip_valid = result.flip_agreement
            if not result.flip_agreement:
                logger.warning(
                    "GEX flip disagreement [%s]: Deribit=%.2f Delta=%.2f diff=%.3f%% (tol=%.3f%%)",
                    self._asset.symbol,
                    deribit_snap.gamma_flip,
                    delta_snap.gamma_flip,
                    result.flip_diff_pct,
                    self._asset.gex_flip_tolerance_pct,
                )
        else:
            result.flip_agreement = False
            result.flip_valid = False
            # Spec: never trade on Delta GEX alone. Deribit-only is usable
            # for scoring but the flip is NOT "real" until confirmed.
            logger.info(
                "GEX flip unconfirmed [%s]: Delta chain %s deribit_method=%s delta_method=%s — flip not marked valid",
                self._asset.symbol,
                "missing" if delta_snap is None else f"status={delta_snap.status.name}",
                deribit_snap.flip_method,
                delta_snap.flip_method if delta_snap is not None else FLIP_NONE,
            )

        result.dealer_gex_score = self._score_gex(deribit_snap, result.flip_valid)
        result.vanna_score = self._score_vanna(deribit_snap)
        result.charm_score = self._score_charm(deribit_snap)
        result.regime_hint = self._regime_hint(deribit_snap)

        # Hard gates
        if not result.deribit_fresh:
            result.trade_allowed = False
            result.block_reason = "DERIBIT_OPTIONS_STALE"
        else:
            result.trade_allowed = True
            result.block_reason = ""

        logger.info(
            "DealerGEX [%s]: net=%.0f flip=%.2f method=%s valid=%s score=%.1f vanna=%.0f charm=%.0f "
            "regime=%s delta_eligible=%d delta_flip=%.2f delta_method=%s flip_diff_pct=%.3f "
            "matched_d=%.2f/%s matched_r=%.2f/%s cov_d=%.3f cov_r=%.3f overlap=%d",
            self._asset.symbol,
            result.net_gex_usd,
            result.gamma_flip,
            result.flip_method,
            result.flip_valid,
            result.dealer_gex_score,
            result.net_vanna_usd,
            result.net_charm_usd,
            result.regime_hint,
            delta_snap.eligible_strikes if delta_snap else 0,
            delta_snap.gamma_flip if delta_snap else 0.0,
            result.delta_flip_method,
            result.flip_diff_pct,
            result.matched_delta_flip,
            result.matched_delta_method,
            result.matched_deribit_flip,
            result.matched_deribit_method,
            result.matched_coverage_delta,
            result.matched_coverage_deribit,
            result.matched_overlap_pairs,
        )
        self._last_result = result
        return result

    @property
    def last_result(self) -> Optional[DealerGEXResult]:
        return self._last_result

    def get_deribit_flip(self) -> float:
        return self._last_deribit.gamma_flip if self._last_deribit else 0.0

    def get_delta_flip(self) -> float:
        return self._last_delta.gamma_flip if self._last_delta else 0.0

    def is_flip_valid(self) -> bool:
        return bool(self._last_result and self._last_result.flip_valid)

    # ──────────────────────────────────────────────────────────────────────────
    #  Per-venue computation
    # ──────────────────────────────────────────────────────────────────────────
    def _compute_venue(
        self,
        exchange: str,
        chain: OptionsChainSnapshot,
        status: DataStatus,
        spot: float,
        exchange_limit_ms: int,
    ) -> VenueGEXSnapshot:
        eligible = chain.filter_eligible(
            min_expiry_h=self._asset.options_min_expiry_h,
            max_expiry_days=self._asset.options_max_expiry_days,
            min_oi=self._asset.options_min_oi_contracts,
        )
        snap = VenueGEXSnapshot(
            exchange=exchange,
            asset=self._asset.symbol,
            spot_price=spot,
            ts_ms=_now_ms(),
            freshness=FreshnessMeta(
                ttl_ms=TTL.OPTIONS_CHAIN,
                exchange_limit_ms=exchange_limit_ms,
                last_update_ms=chain.freshness.last_update_ms,
                source_exchange=exchange,
            ),
            status=status,
        )
        snap.freshness.check()
        if not eligible or spot <= 0.0:
            snap.status = DataStatus.INVALID if status == DataStatus.VALID else status
            return snap

        multiplier = float(self._asset.contract_multiplier) or 1.0
        rate = float(self._cfg.risk_free_rate)
        now = time.time()

        net_gex = 0.0
        call_gex = 0.0
        put_gex = 0.0
        net_vanna = 0.0
        net_charm = 0.0
        gex_by_strike: Dict[float, float] = defaultdict(float)
        gex_by_expiry: Dict[str, float] = defaultdict(float)
        gex_by_bucket: Dict[str, float] = defaultdict(float)
        vanna_by_strike: Dict[float, float] = defaultdict(float)
        charm_by_strike: Dict[float, float] = defaultdict(float)
        call_iv_25: List[float] = []
        put_iv_25: List[float] = []
        atm_ivs: List[float] = []
        rows: List[GEXStrikeRow] = []

        for opt in eligible:
            t_years = max(0.0, (opt.expiry_ts - now) / 86_400.0 / 365.0)
            if t_years <= 1.0 / 365.0:
                continue

            iv = opt.iv
            if iv <= 0.001:
                continue

            greeks = black_scholes_greeks(spot, opt.strike, t_years, rate, iv, opt.opt_type)
            if greeks is None:
                continue

            gamma = greeks["gamma"] if abs(opt.gamma) < 1e-18 else opt.gamma
            vanna = greeks["vanna"] if abs(opt.vanna) < 1e-18 else opt.vanna
            charm = greeks["charm"] if abs(opt.charm) < 1e-18 else opt.charm
            delta = greeks["delta"] if abs(opt.delta) < 1e-18 else opt.delta
            vega = greeks["vega"] if abs(opt.vega) < 1e-18 else opt.vega
            theta = greeks["theta"] if abs(opt.theta) < 1e-18 else opt.theta

            # Spec §20: GEX = gamma * OI * multiplier * S²
            raw_gex = gamma * opt.oi * multiplier * (spot ** 2)
            if opt.opt_type == "call":
                gex_usd = -abs(raw_gex) if raw_gex != 0 else 0.0
                # Keep sign of computed gamma (always ≥0) then force negative for calls
                gex_usd = -raw_gex
                call_gex += gex_usd
            else:
                gex_usd = raw_gex
                put_gex += gex_usd

            vanna_usd = vanna * opt.oi * multiplier * spot
            charm_usd = charm * opt.oi * multiplier * spot

            net_gex += gex_usd
            net_vanna += vanna_usd
            net_charm += charm_usd
            gex_by_strike[opt.strike] += gex_usd
            gex_by_expiry[opt.expiry_str] += gex_usd
            gex_by_bucket[self._maturity_bucket(opt.days_to_expiry)] += gex_usd
            vanna_by_strike[opt.strike] += vanna_usd
            charm_by_strike[opt.strike] += charm_usd

            abs_delta = abs(delta)
            if 0.20 <= abs_delta <= 0.30:
                if opt.opt_type == "call":
                    call_iv_25.append(iv)
                else:
                    put_iv_25.append(iv)
            if 0.45 <= abs_delta <= 0.55:
                atm_ivs.append(iv)

            rows.append(GEXStrikeRow(
                instrument=opt.instrument,
                expiry_str=opt.expiry_str,
                expiry_ts=opt.expiry_ts,
                strike=opt.strike,
                opt_type=opt.opt_type,
                iv=iv,
                oi=opt.oi,
                oi_usd=opt.oi_usd,
                volume=opt.volume,
                gamma=gamma,
                delta=delta,
                vega=vega,
                theta=theta,
                vanna=vanna,
                charm=charm,
                gex_usd=gex_usd,
                vanna_usd=vanna_usd,
                charm_usd=charm_usd,
                days_to_expiry=opt.days_to_expiry,
            ))

        snap.net_gex_usd = net_gex
        snap.call_gex_usd = call_gex
        snap.put_gex_usd = put_gex
        snap.net_vanna_usd = net_vanna
        snap.net_charm_usd = net_charm
        snap.gex_by_strike = dict(gex_by_strike)
        snap.gex_by_expiry = dict(gex_by_expiry)
        snap.gex_by_maturity_bucket = dict(gex_by_bucket)
        snap.vanna_by_strike = dict(vanna_by_strike)
        snap.charm_by_strike = dict(charm_by_strike)
        snap.rows = rows
        snap.eligible_strikes = len(rows)
        snap.gex_valid = len(rows) > 0
        snap.greeks_valid = len(rows) > 0

        if not rows:
            snap.gamma_flip = 0.0
            snap.zero_gamma = 0.0
            snap.vanna_flip = 0.0
            snap.flip_method = FLIP_NONE
            return snap

        gex_cross = self._locate_zero_cross(gex_by_strike, spot)
        snap.gamma_flip = gex_cross.flip
        snap.zero_gamma = gex_cross.flip
        snap.flip_method = gex_cross.method
        snap.nearest_abs_gex_strike = gex_cross.nearest_abs_gex_strike
        snap.nearest_abs_gex = gex_cross.nearest_abs_gex
        snap.flip_from_strike = gex_cross.from_strike
        snap.flip_to_strike = gex_cross.to_strike
        vanna_cross = self._locate_zero_cross(vanna_by_strike, spot)
        snap.vanna_flip = vanna_cross.flip

        snap.concentration_top_n = self._concentration(
            gex_by_strike, int(self._cfg.gex_concentration_top_n)
        )

        if atm_ivs:
            snap.iv_atm = sum(atm_ivs) / len(atm_ivs)
            self._iv_history.append(snap.iv_atm)
            if len(self._iv_history) > 252:
                self._iv_history = self._iv_history[-252:]
            snap.iv_rank = self._iv_rank(snap.iv_atm)
        if call_iv_25 and put_iv_25:
            snap.iv_skew_25d = (
                (sum(call_iv_25) / len(call_iv_25))
                - (sum(put_iv_25) / len(put_iv_25))
            )
        return snap

    @staticmethod
    def _maturity_bucket(days_to_expiry: float) -> str:
        if days_to_expiry <= 7.0:
            return "0-7d"
        if days_to_expiry <= 30.0:
            return "7-30d"
        return "30-90d"

    @staticmethod
    def _surface_pair_key(row: GEXStrikeRow) -> Tuple[int, float]:
        """Calendar-day + strike key for matched-surface overlap."""
        day = int(row.expiry_ts // 86_400.0) if row.expiry_ts > 0 else 0
        return (day, round(float(row.strike), 4))

    @staticmethod
    def _locate_zero_cross(by_strike: Dict[float, float], spot: float) -> ZeroCross:
        """
        Genuine flip only on a cumulative sign-change.
        Interpolated walk is unchanged. Listed-strike fallback is diagnostic-only.
        """
        if not by_strike:
            return ZeroCross(method=FLIP_NONE)
        strikes = sorted(by_strike.keys())
        nearest = min(strikes, key=lambda k: (abs(by_strike[k]), abs(k - spot)))
        base = ZeroCross(
            method=FLIP_NONE,
            flip=0.0,
            nearest_abs_gex_strike=nearest,
            nearest_abs_gex=float(by_strike[nearest]),
        )
        cumulative = 0.0
        prev_strike = strikes[0]
        prev_cum = 0.0
        for strike in strikes:
            cumulative += by_strike[strike]
            if prev_cum != 0.0 and (cumulative > 0) != (prev_cum > 0):
                denom = abs(prev_cum) + abs(cumulative)
                frac = abs(prev_cum) / denom if denom > 0 else 0.5
                flip = prev_strike + frac * (strike - prev_strike)
                exact = cumulative == 0.0 or abs(flip - strike) <= 1e-12 or abs(flip - prev_strike) <= 1e-12
                return ZeroCross(
                    method=FLIP_EXACT if exact else FLIP_INTERPOLATED,
                    flip=flip,
                    nearest_abs_gex_strike=nearest,
                    nearest_abs_gex=float(by_strike[nearest]),
                    from_strike=prev_strike,
                    to_strike=strike,
                )
            prev_strike = strike
            prev_cum = cumulative
        return base

    @staticmethod
    def _find_zero_cross(by_strike: Dict[float, float], spot: float) -> float:
        """Genuine flip price, or 0.0 if there is no cumulative sign-change."""
        return DealerGEXEngine._locate_zero_cross(by_strike, spot).flip

    def _attach_matched_surface(
        self,
        result: DealerGEXResult,
        deribit_snap: VenueGEXSnapshot,
        delta_snap: Optional[VenueGEXSnapshot],
    ) -> None:
        """
        Design-only: GEX on (expiry-day, strike) pairs present on both venues.
        OI already coin-equivalent (Delta `oi` coin, Deribit 1-coin contracts).
        Does not write result.gamma_flip / flip_valid / scores.
        """
        if delta_snap is None or not deribit_snap.rows or not delta_snap.rows:
            return
        d_keys = {self._surface_pair_key(r) for r in delta_snap.rows}
        r_keys = {self._surface_pair_key(r) for r in deribit_snap.rows}
        overlap = d_keys & r_keys
        result.matched_delta_pairs = len(d_keys)
        result.matched_deribit_pairs = len(r_keys)
        result.matched_overlap_pairs = len(overlap)
        result.matched_overlap_expiries = len({day for day, _k in overlap})
        if d_keys:
            result.matched_coverage_delta = len(overlap) / float(len(d_keys))
        if r_keys:
            result.matched_coverage_deribit = len(overlap) / float(len(r_keys))
        if not overlap:
            return
        d_by: Dict[float, float] = defaultdict(float)
        r_by: Dict[float, float] = defaultdict(float)
        for row in delta_snap.rows:
            if self._surface_pair_key(row) in overlap:
                d_by[row.strike] += row.gex_usd
        for row in deribit_snap.rows:
            if self._surface_pair_key(row) in overlap:
                r_by[row.strike] += row.gex_usd
        d_cross = self._locate_zero_cross(dict(d_by), delta_snap.spot_price or result.spot_price)
        r_cross = self._locate_zero_cross(dict(r_by), deribit_snap.spot_price or result.spot_price)
        result.matched_delta_flip = d_cross.flip
        result.matched_delta_method = d_cross.method
        result.matched_deribit_flip = r_cross.flip
        result.matched_deribit_method = r_cross.method

    @staticmethod
    def _concentration(by_strike: Dict[float, float], top_n: int) -> float:
        if not by_strike:
            return 0.0
        abs_vals = sorted((abs(v) for v in by_strike.values()), reverse=True)
        total = sum(abs_vals)
        if total <= 0:
            return 0.0
        return sum(abs_vals[: max(1, top_n)]) / total

    def _iv_rank(self, current: float) -> float:
        if current <= 0 or len(self._iv_history) < 10:
            return 50.0
        lo = min(self._iv_history)
        hi = max(self._iv_history)
        if hi <= lo:
            return 50.0
        return max(0.0, min(100.0, 100.0 * (current - lo) / (hi - lo)))

    # ──────────────────────────────────────────────────────────────────────────
    #  Scores 0–100
    # ──────────────────────────────────────────────────────────────────────────
    def _score_gex(self, snap: VenueGEXSnapshot, flip_valid: bool) -> float:
        score = 50.0
        if snap.supportive:
            score += 25.0
        elif snap.resistance_heavy:
            score -= 25.0
        elif snap.positive_gex:
            score += 8.0
        else:
            score -= 8.0

        # Distance to flip: closer + positive GEX = stronger pin / support
        if snap.spot_price > 0 and snap.gamma_flip > 0:
            dist_pct = abs(snap.spot_price - snap.gamma_flip) / snap.spot_price * 100.0
            if dist_pct < 0.5 and snap.positive_gex:
                score += 10.0
            elif dist_pct > 3.0 and not snap.positive_gex:
                score -= 5.0

        # Concentration: high concentration near spot is more meaningful
        score += max(-10.0, min(10.0, (snap.concentration_top_n - 0.4) * 25.0))

        if flip_valid:
            score += 10.0
        else:
            score -= 10.0   # unconfirmed flip must not look like a high-conviction pin

        return max(0.0, min(100.0, score))

    def _score_vanna(self, snap: VenueGEXSnapshot) -> float:
        """
        Spec §21: High positive Vanna + IV drop → dealers buy spot (bullish tailwind).
        Without a live IV-change feed we score the *positioning* itself:
        positive net vanna = bullish *if* IV compresses; negative = the opposite.
        """
        score = 50.0
        # Scale: tanh so extreme notionals don't explode the score
        scale = max(1.0, abs(snap.net_gex_usd) * 0.05) if snap.net_gex_usd else 1.0
        norm = math.tanh(snap.net_vanna_usd / (scale * 1_000.0 + 1.0))
        score += 30.0 * norm
        if snap.iv_rank > 70 and snap.net_vanna_usd > 0:
            score += 8.0    # elevated IV + +vanna: compression would be a tailwind
        if snap.iv_rank < 30 and snap.net_vanna_usd < 0:
            score -= 8.0
        return max(0.0, min(100.0, score))

    def _score_charm(self, snap: VenueGEXSnapshot) -> float:
        """
        Spec §22: High Charm near expiry = accelerated dealer hedging.
        """
        score = 50.0
        near = any(
            r.days_to_expiry <= self._cfg.charm_near_expiry_days for r in snap.rows
        )
        scale = max(1.0, abs(snap.net_gex_usd) * 0.05) if snap.net_gex_usd else 1.0
        norm = math.tanh(snap.net_charm_usd / (scale * 1_000.0 + 1.0))
        score += 20.0 * norm
        if near:
            score += 15.0 * (1.0 if snap.net_charm_usd > 0 else -1.0)
        return max(0.0, min(100.0, score))

    @staticmethod
    def _regime_hint(snap: VenueGEXSnapshot) -> str:
        if snap.supportive:
            return "MEAN_REVERSION"
        if snap.resistance_heavy:
            return "TRENDING"
        if snap.positive_gex:
            return "MEAN_REVERSION"
        if snap.net_gex_usd < 0:
            return "TRENDING"
        return "MIXED"


class VannaEngine:
    """Thin façade over DealerGEXEngine for callers that want Vanna in isolation (Spec §21)."""

    def __init__(self, gex_engine: DealerGEXEngine) -> None:
        self._gex = gex_engine

    def compute(self) -> Dict[str, Any]:
        result = self._gex.last_result or self._gex.compute()
        snap = result.deribit
        return {
            "net_vanna_usd": result.net_vanna_usd,
            "vanna_flip": result.vanna_flip,
            "vanna_score": result.vanna_score,
            "vanna_by_strike": dict(snap.vanna_by_strike) if snap else {},
            "freshness": result.freshness.as_dict(),
            "is_fresh": result.deribit_fresh,
        }


class CharmEngine:
    """Thin façade over DealerGEXEngine for callers that want Charm in isolation (Spec §22)."""

    def __init__(self, gex_engine: DealerGEXEngine) -> None:
        self._gex = gex_engine

    def compute(self) -> Dict[str, Any]:
        result = self._gex.last_result or self._gex.compute()
        snap = result.deribit
        return {
            "net_charm_usd": result.net_charm_usd,
            "charm_score": result.charm_score,
            "charm_by_strike": dict(snap.charm_by_strike) if snap else {},
            "freshness": result.freshness.as_dict(),
            "is_fresh": result.deribit_fresh,
        }
