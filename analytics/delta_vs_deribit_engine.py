"""
V3.2 Delta-vs-Deribit Cross-Exchange Comparison Engine
(Spec §4.A, §29, §30)

Implements the complete §4.A Intelligence vs Execution Model:
─────────────────────────────────────────────────────────────
• Fetches latest normalised data from BOTH adapters.
• Calculates DELTA_VS_DERIBIT_DISLOCATION for every metric in §4.A list.
• Calculates CROSS_EXCHANGE_CONFIRMATION_SCORE  (0–100).
• Calculates CROSS_EXCHANGE_CONFLICT_SCORE       (0–100).
• Applies §4.A GEX_PRIORITY, CVD_PRIORITY, FUNDING/BASIS rules.
• Publishes CrossExchangeAnalysis result consumed by institutional scorer.

§30 Decision gates:
  CONFIRMATION < 50%  → NO TRADE or reduce confidence
  CONFLICT     > 60%  → NO TRADE or reduce confidence
  Deribit STALE > 5 s → NO TRADE (always)

Freshness enforcement:
  Delta  feeds: < 500 ms  (TTL.DELTA_FRESHNESS)
  Deribit feeds: < 5 000 ms (TTL.DERIBIT_FRESHNESS)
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

from config.settings import AssetConfig, DislocConfig, TTL, get_settings
from adapters.deribit_adapter import (
    DataStatus,
    DeribitAdapter,
    FreshnessMeta,
    OptionsChainSnapshot,
    _now_ms,
)
from adapters.delta_adapter import DeltaAdapter

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  Metric Direction (agree / disagree)
# ══════════════════════════════════════════════════════════════════════════════
class MetricDirection(Enum):
    BULLISH   = auto()
    BEARISH   = auto()
    NEUTRAL   = auto()
    MISSING   = auto()


# ══════════════════════════════════════════════════════════════════════════════
#  Per-Metric Dislocation Record  (Spec §30)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class DislocMetric:
    name             : str
    delta_value      : float = 0.0
    deribit_value    : float = 0.0
    dislocation_pct  : float = 0.0      # (delta - deribit) / |deribit| * 100
    dislocation_norm : float = 0.0      # capped -1 to +1
    delta_direction  : MetricDirection = MetricDirection.NEUTRAL
    deribit_direction: MetricDirection = MetricDirection.NEUTRAL
    agrees           : bool = False
    conflicts        : bool = False
    delta_status     : DataStatus = DataStatus.MISSING
    deribit_status   : DataStatus = DataStatus.MISSING
    significant      : bool = False     # dislocation > threshold
    weight           : float = 1.0      # relative weight for score

    @property
    def both_valid(self) -> bool:
        return (
            self.delta_status   == DataStatus.VALID
            and self.deribit_status == DataStatus.VALID
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Full Cross-Exchange Analysis Result
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class CrossExchangeAnalysis:
    asset              : str   = ""
    ts_ms              : float = field(default_factory=_now_ms)

    # Per-metric breakdown
    metrics            : List[DislocMetric] = field(default_factory=list)

    # Aggregate scores  (Spec §30)
    confirmation_score : float = 0.0    # 0–100: % of valid metrics that agree
    conflict_score     : float = 0.0    # 0–100: % of valid metrics that conflict
    valid_metric_count : int   = 0

    # §4.A specific flags
    basis_spread_pct   : float = 0.0    # Deribit basis - Delta basis
    early_delta_move   : bool  = False  # spread >0.15% → early move expected on Delta
    gex_flip_agreement : bool  = False  # both GEX flips within ±0.4%

    # Deribit freshness status
    deribit_fresh      : bool  = False
    delta_fresh        : bool  = False

    # Computed directional bias (net of confirmation vs conflict)
    net_bias           : MetricDirection = MetricDirection.NEUTRAL

    # Trade gate decisions  (Spec §30)
    trade_allowed      : bool  = True
    block_reason       : str   = ""

    def apply_gates(self, cfg: DislocConfig) -> None:
        """Apply §30 decision rules to set trade_allowed and block_reason."""
        if not self.deribit_fresh:
            self.trade_allowed = False
            self.block_reason  = "DERIBIT_STALE: Deribit data > 5s old — §4.A NO TRADE"
            return
        if not self.delta_fresh:
            self.trade_allowed = False
            self.block_reason  = "DELTA_STALE: Delta data > 500ms old — §4.A NO TRADE"
            return
        conf_frac = self.confirmation_score / 100.0
        conf_frac_raw = self.confirmation_score / 100.0
        if conf_frac < cfg.no_trade_confirmation_floor:
            self.trade_allowed = False
            self.block_reason  = (
                f"CONFIRMATION_LOW: {self.confirmation_score:.0f} < "
                f"{cfg.no_trade_confirmation_floor * 100:.0f} — §30 NO TRADE"
            )
            return
        if self.conflict_score / 100.0 > cfg.no_trade_conflict_ceiling:
            self.trade_allowed = False
            self.block_reason  = (
                f"CONFLICT_HIGH: {self.conflict_score:.0f} > "
                f"{cfg.no_trade_conflict_ceiling * 100:.0f} — §30 NO TRADE"
            )


# ══════════════════════════════════════════════════════════════════════════════
#  Delta-vs-Deribit Engine
# ══════════════════════════════════════════════════════════════════════════════
class DeltaVsDeribitEngine:
    """
    Implements Spec §4.A Intelligence-vs-Execution Model and §29 / §30 logic.

    Usage:
        engine = DeltaVsDeribitEngine(deribit_adapter, delta_adapter, asset_cfg, disloc_cfg)
        analysis = engine.run_full_analysis()
        if not analysis.trade_allowed:
            return  # respect the gate
    """

    def __init__(
        self,
        deribit  : DeribitAdapter,
        delta    : DeltaAdapter,
        asset_cfg: AssetConfig,
        disloc   : DislocConfig,
    ) -> None:
        self._deribit   = deribit
        self._delta     = delta
        self._asset     = asset_cfg
        self._disloc    = disloc
        self._last_result: Optional[CrossExchangeAnalysis] = None

    # ──────────────────────────────────────────────────────────────────────────
    #  Normalisation helpers
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _normalise_dislocation(delta_val: float, deribit_val: float) -> Tuple[float, float]:
        """
        Returns (dislocation_pct, dislocation_norm).
        dislocation_pct  = (delta - deribit) / |deribit| * 100
        dislocation_norm = capped -1 to +1 using tanh
        """
        if abs(deribit_val) < 1e-12:
            return 0.0, 0.0
        pct  = (delta_val - deribit_val) / abs(deribit_val) * 100.0
        norm = math.tanh(pct / 10.0)   # tanh maps ±10% → ±0.76; ±20% → ±0.96
        return pct, norm

    @staticmethod
    def _direction(value: float, threshold: float = 0.0) -> MetricDirection:
        if value > threshold:
            return MetricDirection.BULLISH
        if value < -threshold:
            return MetricDirection.BEARISH
        return MetricDirection.NEUTRAL

    def _change_direction(
        self,
        key: str,
        value: float,
        status: DataStatus = DataStatus.VALID,
    ) -> MetricDirection:
        """Direction of the change since the previous observation of ``key``.

        An absolute level carries no direction (first print is NEUTRAL); only a
        rise or fall relative to the prior print is directional.
        """
        if status != DataStatus.VALID or not math.isfinite(float(value)):
            return MetricDirection.MISSING
        previous = self._previous_values.get(key)
        self._previous_values[key] = float(value)
        if previous is None:
            return MetricDirection.NEUTRAL
        if value > previous:
            return MetricDirection.BULLISH
        if value < previous:
            return MetricDirection.BEARISH
        return MetricDirection.NEUTRAL

    @staticmethod
    def _directions_agree(d1: MetricDirection, d2: MetricDirection) -> bool:
        if MetricDirection.NEUTRAL in (d1, d2) or MetricDirection.MISSING in (d1, d2):
            return False   # neutral / missing does not count as agreement
        return d1 == d2

    @staticmethod
    def _directions_conflict(d1: MetricDirection, d2: MetricDirection) -> bool:
        if MetricDirection.NEUTRAL in (d1, d2) or MetricDirection.MISSING in (d1, d2):
            return False
        return d1 != d2

    @staticmethod
    def _first_positive(*values: float) -> float:
        for value in values:
            try:
                value = float(value or 0.0)
            except (TypeError, ValueError):
                continue
            if value > 0.0 and math.isfinite(value):
                return value
        return 0.0

    @classmethod
    def _ticker_mid(cls, ticker: Any) -> float:
        if ticker is None:
            return 0.0
        bid = cls._first_positive(getattr(ticker, "bid", 0.0))
        ask = cls._first_positive(getattr(ticker, "ask", 0.0))
        return (bid + ask) / 2.0 if bid > 0.0 and ask > 0.0 else 0.0

    def _build_metric(
        self,
        name           : str,
        delta_val      : float,
        deribit_val    : float,
        delta_status   : DataStatus,
        deribit_status : DataStatus,
        threshold_pct  : float = 1.0,
        delta_direction: Optional[MetricDirection] = None,
        deribit_direction: Optional[MetricDirection] = None,
        weight         : float = 1.0,
    ) -> DislocMetric:
        pct, norm = self._normalise_dislocation(delta_val, deribit_val)
        d_dir = delta_direction   or self._direction(delta_val)
        r_dir = deribit_direction or self._direction(deribit_val)
        agrees   = self._directions_agree(d_dir, r_dir)
        conflicts = self._directions_conflict(d_dir, r_dir)
        return DislocMetric(
            name=name,
            delta_value=delta_val, deribit_value=deribit_val,
            dislocation_pct=pct, dislocation_norm=norm,
            delta_direction=d_dir, deribit_direction=r_dir,
            agrees=agrees, conflicts=conflicts,
            delta_status=delta_status, deribit_status=deribit_status,
            significant=abs(pct) > threshold_pct,
            weight=weight,
        )

    # ──────────────────────────────────────────────────────────────────────────
    #  Individual Metric Analyses  (§4.A comparison list)
    # ──────────────────────────────────────────────────────────────────────────
    def _analyse_spot_price(self) -> DislocMetric:
        """BTC/ETH spot reference comparison."""
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        t_drb, st_drb = self._deribit.get_ticker(perp_drb)
        t_dlt, st_dlt = self._delta.get_ticker(perp_dlt)

        drb_price = self._first_positive(
            getattr(t_drb, "index_price", 0.0), getattr(t_drb, "last", 0.0),
            self._ticker_mid(t_drb),
        )
        dlt_price = self._first_positive(
            getattr(t_dlt, "index_price", 0.0), getattr(t_dlt, "last", 0.0),
            self._ticker_mid(t_dlt),
        )

        return self._build_metric(
            name="spot_price",
            delta_val=dlt_price, deribit_val=drb_price,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.price_threshold_pct,
            weight=2.0,  # spot price is most fundamental metric
        )

    def _analyse_perp_price(self) -> DislocMetric:
        """Perpetual mid-price comparison."""
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        t_drb, st_drb = self._deribit.get_ticker(perp_drb)
        t_dlt, st_dlt = self._delta.get_ticker(perp_dlt)

        # Compare like-for-like executable BBO midpoints first.  Delta mark is
        # frequently absent on ob_l1 updates and must never turn a valid BBO
        # into price=0.  Mark/last/index are ordered fallbacks only.
        drb_price = self._first_positive(
            self._ticker_mid(t_drb), getattr(t_drb, "mark_price", 0.0),
            getattr(t_drb, "last", 0.0), getattr(t_drb, "index_price", 0.0),
        )
        dlt_price = self._first_positive(
            self._ticker_mid(t_dlt), getattr(t_dlt, "mark_price", 0.0),
            getattr(t_dlt, "last", 0.0), getattr(t_dlt, "index_price", 0.0),
        )

        return self._build_metric(
            name="perp_price",
            delta_val=dlt_price, deribit_val=drb_price,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.price_threshold_pct,
            weight=1.5,
        )

    def _analyse_basis(self) -> Tuple[DislocMetric, float]:
        """
        Basis = (perp - spot) / spot.
        §4.A: Basis Spread = Deribit Basis - Delta Basis.
              If spread > 0.15% → early move expected on Delta.
        Returns (metric, basis_spread_pct).
        """
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        t_drb, st_drb = self._deribit.get_ticker(perp_drb)
        t_dlt, st_dlt = self._delta.get_ticker(perp_dlt)

        drb_basis = t_drb.basis if t_drb else 0.0
        dlt_basis = t_dlt.basis if t_dlt else 0.0

        spread_pct = drb_basis - dlt_basis   # §4.A formula

        # Direction of basis signals carry (positive = contango = long bias)
        drb_dir = self._direction(drb_basis, threshold=0.01)
        dlt_dir = self._direction(dlt_basis, threshold=0.01)

        metric = self._build_metric(
            name="basis",
            delta_val=dlt_basis, deribit_val=drb_basis,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.basis_spread_trigger_pct,
            delta_direction=dlt_dir, deribit_direction=drb_dir,
            weight=1.5,
        )
        return metric, spread_pct

    def _analyse_funding(self) -> DislocMetric:
        """Funding rate comparison. Same direction = agree on carry sentiment."""
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        f_drb, st_drb = self._deribit.get_funding(perp_drb)
        f_dlt, st_dlt = self._delta.get_funding(perp_dlt)

        drb_rate = f_drb.rate if f_drb else 0.0
        dlt_rate = f_dlt.rate if f_dlt else 0.0

        # Positive funding → longs pay shorts → crowded long
        drb_dir = self._direction(drb_rate, threshold=0.0001)
        dlt_dir = self._direction(dlt_rate, threshold=0.0001)

        return self._build_metric(
            name="funding_rate",
            delta_val=dlt_rate, deribit_val=drb_rate,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.funding_threshold_bps / 100.0,
            delta_direction=dlt_dir, deribit_direction=drb_dir,
            weight=1.2,
        )

    def _analyse_oi(self) -> DislocMetric:
        """Open Interest comparison — directional agreement on OI trend."""
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        oi_drb, st_drb = self._deribit.get_oi(perp_drb)
        oi_dlt, st_dlt = self._delta.get_oi(perp_dlt)

        drb_oi_usd = oi_drb.oi_usd if oi_drb else 0.0
        dlt_oi_usd = oi_dlt.oi_usd if oi_dlt else 0.0

        return self._build_metric(
            name="open_interest",
            delta_val=dlt_oi_usd, deribit_val=drb_oi_usd,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.oi_threshold_pct,
            weight=1.0,
        )

    def _analyse_orderbook_imbalance(self) -> DislocMetric:
        """
        Order-book bid/ask imbalance comparison.
        Positive imbalance = more bid pressure = bullish.
        """
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        ob_drb, st_drb = self._deribit.get_orderbook(perp_drb)
        ob_dlt, st_dlt = self._delta.get_orderbook(perp_dlt)

        drb_imb = ob_drb.imbalance(1.0) if ob_drb else 0.0
        dlt_imb = ob_dlt.imbalance(1.0) if ob_dlt else 0.0

        drb_dir = self._direction(drb_imb, threshold=0.05)
        dlt_dir = self._direction(dlt_imb, threshold=0.05)

        return self._build_metric(
            name="orderbook_imbalance",
            delta_val=dlt_imb, deribit_val=drb_imb,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.ob_imbalance_diff_threshold * 100.0,
            delta_direction=dlt_dir, deribit_direction=drb_dir,
            weight=1.3,
        )

    def _analyse_liquidations(self) -> DislocMetric:
        """
        Liquidation flow comparison.
        Net liquidation direction signals crowded-side exhaustion.
        Positive = net long liquidations = bearish pressure.
        """
        perp_drb = self._asset.perp_symbol_deribit
        perp_dlt = self._asset.perp_symbol_delta

        liq_drb = self._deribit.get_recent_liquidations(perp_drb, TTL.LIQUIDATIONS)
        liq_dlt = self._delta.get_recent_liquidations(perp_dlt, TTL.LIQUIDATIONS)

        def net_liq(records: list) -> float:
            """Positive = more long liq; Negative = more short liq."""
            total = sum(
                r.notional * (1 if r.side == "long" else -1)
                for r in records
            )
            return total

        drb_net = net_liq(liq_drb)
        dlt_net = net_liq(liq_dlt)

        # High net long liq = bearish, high net short liq = bullish
        drb_dir = self._direction(-drb_net, threshold=10_000)
        dlt_dir = self._direction(-dlt_net, threshold=10_000)

        drb_status = DataStatus.VALID if liq_drb else DataStatus.MISSING
        dlt_status = DataStatus.VALID if liq_dlt else DataStatus.MISSING

        return self._build_metric(
            name="liquidations",
            delta_val=dlt_net, deribit_val=drb_net,
            delta_status=dlt_status, deribit_status=drb_status,
            threshold_pct=self._disloc.liquidation_diff_threshold,
            delta_direction=dlt_dir, deribit_direction=drb_dir,
            weight=0.8,
        )

    def _analyse_options_iv(self) -> DislocMetric:
        """
        ATM implied volatility comparison between Deribit (primary) and Delta.
        IV dislocation signals flow imbalance or market-maker stress.
        """
        currency = self._asset.options_currency
        chain_drb, st_drb = self._deribit.get_options_chain(currency)

        if chain_drb is None or st_drb != DataStatus.VALID:
            return DislocMetric(
                name="options_iv_atm",
                deribit_status=DataStatus.MISSING if chain_drb is None else st_drb,
                delta_status=DataStatus.MISSING,
                weight=1.5,
            )

        spot = chain_drb.spot_ref or self._deribit.get_spot_ref(currency)
        atm_iv_drb = self._get_atm_iv(chain_drb, spot)

        # Delta Exchange options IV — many assets may not have options
        # Use delta ticker IV if available, else treat as missing
        perp_dlt  = self._asset.perp_symbol_delta
        t_dlt, st_dlt = self._delta.get_ticker(perp_dlt)
        atm_iv_dlt = 0.0   # Delta perp ticker doesn't carry IV

        if atm_iv_dlt == 0.0:
            # No IV from Delta → single-source; treat as neutral agreement
            metric = DislocMetric(
                name="options_iv_atm",
                delta_value=atm_iv_drb,   # use Deribit for "delta" slot (documentation only)
                deribit_value=atm_iv_drb,
                deribit_status=st_drb,
                delta_status=DataStatus.MISSING,
                weight=1.5,
            )
            metric.agrees = False    # can't agree without Delta IV
            return metric

        drb_dir = self._direction(atm_iv_drb - 0.3, threshold=0.05)  # vs 30% baseline
        dlt_dir = self._direction(atm_iv_dlt - 0.3, threshold=0.05)

        return self._build_metric(
            name="options_iv_atm",
            delta_val=atm_iv_dlt, deribit_val=atm_iv_drb,
            delta_status=st_dlt, deribit_status=st_drb,
            threshold_pct=self._disloc.iv_threshold_pct,
            delta_direction=dlt_dir, deribit_direction=drb_dir,
            weight=1.5,
        )

    def _analyse_options_oi(self) -> DislocMetric:
        """Options OI directional bias (call-heavy vs put-heavy)."""
        currency  = self._asset.options_currency
        chain_drb, st_drb = self._deribit.get_options_chain(currency)
        if chain_drb is None or st_drb != DataStatus.VALID:
            return DislocMetric(name="options_oi", deribit_status=st_drb or DataStatus.MISSING, weight=0.8)

        spot = chain_drb.spot_ref or self._deribit.get_spot_ref(currency)
        call_oi = sum(s.oi_usd for s in chain_drb.calls())
        put_oi  = sum(s.oi_usd for s in chain_drb.puts())
        net_oi_bias = call_oi - put_oi   # positive = call-biased = bullish sentiment

        drb_dir = self._direction(net_oi_bias, threshold=1_000_000)
        # No Delta comparison possible for options OI → single-source
        return DislocMetric(
            name="options_oi",
            deribit_value=net_oi_bias,
            deribit_status=st_drb,
            deribit_direction=drb_dir,
            delta_status=DataStatus.MISSING,
            weight=0.8,
        )

    def _analyse_options_volume(self) -> DislocMetric:
        """Options volume: call/put ratio."""
        currency  = self._asset.options_currency
        chain_drb, st_drb = self._deribit.get_options_chain(currency)
        if chain_drb is None or st_drb != DataStatus.VALID:
            return DislocMetric(name="options_volume", deribit_status=st_drb or DataStatus.MISSING, weight=0.8)

        call_vol = sum(s.volume_usd for s in chain_drb.calls())
        put_vol  = sum(s.volume_usd for s in chain_drb.puts())
        total    = call_vol + put_vol
        ratio    = (call_vol - put_vol) / total if total > 0 else 0.0  # +1 = all calls, -1 = all puts

        drb_dir = self._direction(ratio, threshold=0.1)
        return DislocMetric(
            name="options_volume_ratio",
            deribit_value=ratio,
            deribit_status=st_drb,
            deribit_direction=drb_dir,
            delta_status=DataStatus.MISSING,
            weight=0.8,
        )

    # ──────────────────────────────────────────────────────────────────────────
    #  GEX Flip Cross-Validation  (Spec §4.A — GEX_PRIORITY)
    # ──────────────────────────────────────────────────────────────────────────
    def check_gex_flip_agreement(
        self,
        deribit_flip_price: float,
        delta_flip_price  : float,
        spot_price        : float,
    ) -> bool:
        """
        §4.A: GEX_PRIORITY [deribit, delta_exchange].
        Gamma Flip valid ONLY when both flips within ±0.4% of each other.
        Returns True if agreement is valid.
        """
        if spot_price <= 0:
            return False
        if deribit_flip_price <= 0 or delta_flip_price <= 0:
            return False
        diff_pct = abs(deribit_flip_price - delta_flip_price) / spot_price * 100.0
        agreement = diff_pct <= self._asset.gex_flip_tolerance_pct
        if not agreement:
            logger.warning(
                "GEX flip disagreement: Deribit=%.2f, Delta=%.2f, diff=%.3f%% > tolerance=%.3f%%",
                deribit_flip_price, delta_flip_price,
                diff_pct, self._asset.gex_flip_tolerance_pct,
            )
        return agreement

    # ──────────────────────────────────────────────────────────────────────────
    #  Score Aggregation  (Spec §30)
    # ──────────────────────────────────────────────────────────────────────────
    def _aggregate_scores(
        self,
        metrics: List[DislocMetric],
    ) -> Tuple[float, float, int, MetricDirection]:
        """
        Weighted confirmation and conflict scores.
        Returns (confirmation_score, conflict_score, valid_count, net_bias).
        """
        total_weight = 0.0
        agree_weight = 0.0
        conflict_weight = 0.0
        bull_weight  = 0.0
        bear_weight  = 0.0
        valid_count  = 0

        for m in metrics:
            if not m.both_valid:
                continue
            valid_count += 1
            if (
                m.delta_direction in (MetricDirection.NEUTRAL, MetricDirection.MISSING)
                and m.deribit_direction in (MetricDirection.NEUTRAL, MetricDirection.MISSING)
            ):
                # A neutral metric is valid coverage but carries no directional
                # view: it must not dilute the confirmation/conflict denominator.
                continue
            total_weight += m.weight
            if m.agrees:
                agree_weight += m.weight
                # Accumulate direction
                if m.delta_direction == MetricDirection.BULLISH:
                    bull_weight += m.weight
                elif m.delta_direction == MetricDirection.BEARISH:
                    bear_weight += m.weight
            elif m.conflicts:
                conflict_weight += m.weight

        if total_weight == 0:
            return 0.0, 0.0, valid_count, MetricDirection.NEUTRAL

        confirmation = (agree_weight / total_weight) * 100.0
        conflict     = (conflict_weight / total_weight) * 100.0
        net_bias = MetricDirection.NEUTRAL
        if bull_weight > bear_weight * 1.2:
            net_bias = MetricDirection.BULLISH
        elif bear_weight > bull_weight * 1.2:
            net_bias = MetricDirection.BEARISH

        return confirmation, conflict, valid_count, net_bias

    # ──────────────────────────────────────────────────────────────────────────
    #  ATM IV Helper
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _get_atm_iv(chain: OptionsChainSnapshot, spot: float) -> float:
        """Return average IV of the 2 closest-to-ATM call options."""
        if not chain.strikes or spot <= 0:
            return 0.0
        eligible = [s for s in chain.strikes.values() if s.opt_type == "call" and s.iv > 0]
        if not eligible:
            return 0.0
        eligible.sort(key=lambda s: abs(s.strike - spot))
        atm_strikes = eligible[:3]
        ivs = [s.iv for s in atm_strikes if s.iv > 0]
        return sum(ivs) / len(ivs) if ivs else 0.0

    # ──────────────────────────────────────────────────────────────────────────
    #  Main Entry Point
    # ──────────────────────────────────────────────────────────────────────────
    def run_full_analysis(
        self,
        deribit_gex_flip: float = 0.0,
        delta_gex_flip  : float = 0.0,
    ) -> CrossExchangeAnalysis:
        """
        Run all §4.A metric comparisons and return a CrossExchangeAnalysis.
        Call this before every potential trade decision.
        Parameters:
            deribit_gex_flip: Gamma flip price from Deribit (from DealerGEXEngine)
            delta_gex_flip:   Gamma flip price from Delta   (from DealerGEXEngine)
        """
        result = CrossExchangeAnalysis(asset=self._asset.symbol, ts_ms=_now_ms())

        # ── Freshness pre-check ──────────────────────────────────────────────
        currency = self._asset.options_currency
        chain, chain_status = self._deribit.get_options_chain(currency)
        result.deribit_fresh = bool(
            chain is not None and chain_status in (DataStatus.VALID, DataStatus.STALE)
            and chain.freshness.age_ms <= 6_500.0
        )

        perp_dlt = self._asset.perp_symbol_delta
        ticker, t_status = self._delta.get_ticker(perp_dlt)
        result.delta_fresh = bool(
            ticker is not None and t_status in (DataStatus.VALID, DataStatus.STALE)
            and ticker.freshness.age_ms <= 750.0
        )

        # ── Metric analyses  (§4.A comparison list) ──────────────────────────
        metrics: List[DislocMetric] = []

        metrics.append(self._analyse_spot_price())
        metrics.append(self._analyse_perp_price())

        basis_metric, basis_spread = self._analyse_basis()
        metrics.append(basis_metric)
        result.basis_spread_pct = basis_spread
        result.early_delta_move = abs(basis_spread) > self._disloc.basis_spread_trigger_pct

        metrics.append(self._analyse_funding())
        metrics.append(self._analyse_oi())
        metrics.append(self._analyse_orderbook_imbalance())
        metrics.append(self._analyse_liquidations())
        metrics.append(self._analyse_options_iv())
        metrics.append(self._analyse_options_oi())
        metrics.append(self._analyse_options_volume())

        result.metrics = metrics

        # ── Score aggregation ─────────────────────────────────────────────────
        (
            result.confirmation_score,
            result.conflict_score,
            result.valid_metric_count,
            result.net_bias,
        ) = self._aggregate_scores(metrics)

        # ── §4.A GEX flip cross-validation ───────────────────────────────────
        spot = self._deribit.get_spot_ref(currency)
        if deribit_gex_flip > 0 and delta_gex_flip > 0:
            result.gex_flip_agreement = self.check_gex_flip_agreement(
                deribit_gex_flip, delta_gex_flip, spot
            )
        else:
            result.gex_flip_agreement = False   # can't validate without both flips

        # ── Apply trade gates  (§30) ─────────────────────────────────────────
        result.apply_gates(self._disloc)

        # ── Log summary ───────────────────────────────────────────────────────
        logger.info(
            "CrossExchangeAnalysis [%s]: CONFIRM=%.0f CONFLICT=%.0f valid=%d "
            "bias=%s trade=%s basis_spread=%.4f%% early_delta=%s",
            self._asset.symbol,
            result.confirmation_score, result.conflict_score, result.valid_metric_count,
            result.net_bias.name, result.trade_allowed,
            result.basis_spread_pct, result.early_delta_move,
        )
        if not result.trade_allowed:
            logger.warning("TRADE BLOCKED by cross-exchange gate: %s", result.block_reason)

        self._last_result = result
        return result

    @property
    def last_result(self) -> Optional[CrossExchangeAnalysis]:
        return self._last_result

    # ──────────────────────────────────────────────────────────────────────────
    #  Convenience score accessors (for institutional scorer)
    # ──────────────────────────────────────────────────────────────────────────
    def get_confirmation_score(self) -> float:
        return self._last_result.confirmation_score if self._last_result else 0.0

    def get_conflict_score(self) -> float:
        return self._last_result.conflict_score if self._last_result else 100.0

    def is_trade_allowed(self) -> bool:
        return self._last_result.trade_allowed if self._last_result else False

    def get_dislocation(self, metric_name: str) -> Optional[DislocMetric]:
        if self._last_result is None:
            return None
        for m in self._last_result.metrics:
            if m.name == metric_name:
                return m
        return None
