"""
V3.2 Institutional Crypto Trading System
Configuration & Environment Loading — Production Grade

Priority chain (highest → lowest):
  1. Environment variables  (from .env or shell export)
  2. config.yaml overrides
  3. Dataclass defaults

Spec references: Section 10 (TTL), 3 (Assets), 6 (WS), 24 (Liquidity),
                 31 (Scoring), 34 (Entry), 37 (Cost), 38-41 (Risk),
                 42 (Latency), 46 (Resilience), 55 (Event Risk), 4.A (Freshness).
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional

import yaml
from dotenv import load_dotenv

from config.execution_mode import (
    ExecutionMode,
    ExecutionModeError,
    LIVE_CONFIRM_TOKEN,
    resolve_execution_mode,
    validate_mode_against_venues,
)

# ── path setup ─────────────────────────────────────────────────────────────────
_V32_ROOT     = Path(__file__).parent.parent        # …/V3.2/
_PROJECT_ROOT = _V32_ROOT.parent                    # …/Crypto_Algo/
_ENV_FILE     = _PROJECT_ROOT / ".env"
_YAML_FILE    = Path(__file__).parent / "config.yaml"

load_dotenv(dotenv_path=_ENV_FILE, override=False)
logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
#  TTL — Data Freshness Thresholds  (Spec §10)
#  All values are milliseconds.  Exceeding → DataStatus.STALE → block trade.
# ══════════════════════════════════════════════════════════════════════════════
class TTL:
    SPOT_PRICE           : int = 500
    SPOT_ORDERBOOK       : int = 500
    SPOT_TRADES_CVD      : int = 1_000
    PERP_PRICE           : int = 500
    PERP_ORDERBOOK       : int = 500
    PERP_TRADES_CVD      : int = 1_000
    OPTIONS_CHAIN        : int = 5_000
    OPTIONS_FLOW         : int = 2_000
    LIQUIDATIONS         : int = 2_000
    OI                   : int = 10_000
    FUNDING              : int = 30_000
    # Per-exchange hard limits (Spec §4.A and §41)
    DELTA_FRESHNESS      : int = 500       # execution venue — strict
    DERIBIT_FRESHNESS    : int = 5_000     # intelligence source — strict


# ══════════════════════════════════════════════════════════════════════════════
#  Exchange API Credentials   (Spec §57 — keys only from env, never hardcoded)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ExchangeCredentials:
    api_key    : str           = ""
    api_secret : str           = ""
    passphrase : Optional[str] = None
    testnet    : bool          = False

    @property
    def has_credentials(self) -> bool:
        return bool(self.api_key and self.api_secret)


def _env_first(*keys: str, default: str = "") -> str:
    for key in keys:
        val = os.environ.get(key)
        if val:
            return val
    return default


def _load_creds(prefix: str) -> ExchangeCredentials:
    """
    Accept common env aliases:
      {PREFIX}_API_KEY | {PREFIX}_CLIENT_ID
      {PREFIX}_API_SECRET | {PREFIX}_CLIENT_SECRET | {PREFIX}_SECRET
    """
    return ExchangeCredentials(
        api_key=_env_first(f"{prefix}_API_KEY", f"{prefix}_CLIENT_ID"),
        api_secret=_env_first(
            f"{prefix}_API_SECRET", f"{prefix}_CLIENT_SECRET", f"{prefix}_SECRET"
        ),
        passphrase=os.environ.get(f"{prefix}_PASSPHRASE") or None,
        testnet=os.environ.get(f"{prefix}_TESTNET", "false").lower() == "true",
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Per-Asset Configuration  (Spec §3 — BTC + ETH primary)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class AssetConfig:
    symbol                   : str   = "BTC"
    enabled                  : bool  = True
    # Contract sizing
    # Deribit BTC/ETH options are 1 coin per contract; inverse perps are $10/contract.
    contract_multiplier      : float = 1.0
    usd_contract_size        : float = 10.0       # Deribit BTC inverse perp: $10 per contract
    # Exchange-specific symbol mappings
    spot_symbol_deribit      : str   = "BTC_USDC"
    perp_symbol_deribit      : str   = "BTC-PERPETUAL"
    spot_symbol_delta        : str   = "BTCUSDT"
    perp_symbol_delta        : str   = "BTCUSDT"
    options_currency         : str   = "BTC"      # Deribit uses currency-based option chains
    # CVD trade filtering (Spec §14)
    wash_trade_min_notional  : float = 500.0      # USD; discard trades below this
    small_trade_threshold_usd: float = 1_000.0    # USD; "small" for aggregation
    # Institutional block detection (Spec §17)
    block_trade_min_usd      : float = 100_000.0
    # Options block (Spec §23)
    options_block_min_usd    : float = 50_000.0
    # Liquidity enforcement (Spec §24)
    max_spread_pct           : float = 0.08       # >0.08% → NO TRADE
    min_liquidity_score      : int   = 60         # 0-100 score threshold
    slippage_check_notionals : list  = field(default_factory=lambda: [10_000, 50_000, 100_000])
    # GEX cross-validation tolerance (Spec §20 / §4.A)
    gex_flip_tolerance_pct   : float = 0.40       # both flips must agree within ±0.4%
    # Options chain filters (Spec §19)
    options_min_expiry_h     : float = 24.0
    options_max_expiry_days  : float = 90.0
    options_min_oi_contracts : int   = 10
    # Basis spread trigger (Spec §4.A)
    basis_spread_trigger_pct : float = 0.15       # >0.15% spread → early Delta move expected


# ══════════════════════════════════════════════════════════════════════════════
#  WebSocket / Connection Configuration  (Spec §6, §46)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class WSConfig:
    reconnect_attempts       : int   = 10
    reconnect_base_delay_s   : float = 1.0
    reconnect_max_delay_s    : float = 60.0
    heartbeat_interval_s     : float = 15.0
    ping_timeout_s           : float = 10.0
    sequence_gap_reset       : bool  = True
    circuit_breaker_errors   : int   = 5          # consecutive errors before circuit break
    circuit_breaker_cooldown_s: float = 30.0
    options_poll_interval_s  : float = 2.0        # REST book-summary cadence (TTL 5s)
    liquidation_poll_interval_s: float = 1.5      # within liquidations TTL 2s


# ══════════════════════════════════════════════════════════════════════════════
#  Risk Parameters  (Spec §38–41)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class RiskConfig:
    capital_usd                     : float = 294.117647  # INR 25,000 / Delta India fixed 85 INR/USD display rate.
    risk_per_trade_pct              : float = 0.75        # range 0.5–1.0
    max_concurrent_positions        : int   = 2
    max_daily_loss_pct              : float = 3.0
    max_drawdown_pct                : float = 10.0
    max_trades_per_day_per_asset    : int   = 5
    cooldown_after_loss_min         : int   = 30
    no_revenge_trading              : bool  = True
    # Kill-switch triggers (Spec §41)
    kill_data_quality_floor         : int   = 50          # score below this
    kill_data_quality_duration_s    : int   = 120         # for this many seconds → kill
    kill_ws_disconnect_s            : int   = 30
    kill_deribit_stale_s            : float = 5.0
    kill_delta_stale_ms             : float = 500.0
    kill_daily_loss_pct             : float = 3.0
    # Confirmed hidden futures exit. Delta is execution truth.
    exit_confirmations_required     : int   = 3
    exit_min_break_ms               : float = 1_000.0
    exit_adverse_book_threshold     : float = 0.15
    exit_adverse_tape_threshold     : float = 0.20
    exit_profit_arm_r               : float = 1.0
    exit_profit_retrace_fraction    : float = 0.35
    exit_disaster_r                 : float = 2.0


# ══════════════════════════════════════════════════════════════════════════════
#  Entry Thresholds  (Spec §31, §34)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class EntryThresholds:
    min_institutional_score          : int  = 80
    watch_institutional_score        : int  = 75
    min_data_quality_score           : int  = 80
    min_confirmation_score           : int  = 60
    max_conflict_score               : int  = 60
    # Score adjustments (Spec §31)
    confirmation_bonus_threshold     : int  = 75    # CONFIRMATION_SCORE > 75 → +5
    confirmation_bonus_value         : int  = 5
    conflict_penalty_threshold       : int  = 60    # CONFLICT_SCORE > 60 → -20
    conflict_penalty_value           : int  = 20
    # Regime-specific adjustments
    high_iv_rank_threshold           : int  = 70    # Spec §27
    low_iv_rank_threshold            : int  = 30
    # Deribit fallback mode (Spec §47)
    deribit_fallback_min_score       : int  = 85
    deribit_fallback_confidence_cut  : int  = 20


# ══════════════════════════════════════════════════════════════════════════════
#  Cost Model  (Spec §37)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class CostConfig:
    delta_taker_fee_pct       : float = 0.05
    delta_maker_fee_pct       : float = 0.02
    funding_apply_threshold_h : float = 8.0     # apply funding cost if held > 8h
    min_net_ev_usd            : float = 0.0     # reject if net EV ≤ 0


# ══════════════════════════════════════════════════════════════════════════════
#  Institutional Score Weights  (Spec §31 — must sum to 100)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ScoringWeights:
    dealer_positioning    : int = 22
    spot_perp_cvd         : int = 18
    options_flow          : int = 6
    oi_funding            : int = 10
    liquidity_liquidation : int = 12
    market_structure      : int = 8
    order_flow            : int = 12
    vanna_charm           : int = 5
    cross_exchange        : int = 5
    footprint             : int = 2

    def validate(self) -> None:
        total = (self.dealer_positioning + self.spot_perp_cvd + self.options_flow
                 + self.oi_funding + self.liquidity_liquidation + self.market_structure
                 + self.order_flow + self.vanna_charm + self.cross_exchange + self.footprint)
        if total != 100:
            raise ValueError(f"ScoringWeights must sum to 100, got {total}")


# ══════════════════════════════════════════════════════════════════════════════
#  Event Risk Windows  (Spec §55)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class EventRiskConfig:
    block_major_expiry_before_h : float = 1.0
    block_major_expiry_after_h  : float = 1.0
    block_funding_window_min    : float = 2.0
    block_fomc                  : bool  = True
    block_cpi                   : bool  = True
    # When True: any configured event type that has no trusted live data source
    # (FOMC, CPI, major-expiry) also yields UNKNOWN → new entries blocked.
    # MUST be True for any LIVE execution path.  PAPER default = False so
    # data collection continues when the optional calendar feed is absent.
    strict_event_risk           : bool  = False


# ══════════════════════════════════════════════════════════════════════════════
#  Execution runtime mode  (Phase 8A — PAPER / TESTNET / LIVE)
#  Strategy weights and gates are NOT in this block.
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class ExecutionRuntimeConfig:
    # YAML default is PAPER. Env V32_EXECUTION_MODE overrides.
    mode: str = "PAPER"
    # BOTH = evaluate futures and options independently (default).
    # FUTURES / OPTIONS = evaluate one instrument class only (test/isolation filters).
    # Not a scoring/strategy change. Env V32_INSTRUMENT_MODE overrides.
    instrument_mode: str = "BOTH"


# ══════════════════════════════════════════════════════════════════════════════
#  Options PAPER execution overlay (Phase 11)
#  Research defaults — not OOS-optimised. Does not alter futures sizing/stops.
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class OptionsExecutionConfig:
    """
    Documented contract-selection and option-risk parameters.

    Futures spread 0.08% and 1.5% ATR stop are NOT reused here.
    Long options only (CALL on BULLISH, PUT on BEARISH).
    """
    # Selection
    target_delta_abs: float = 0.30
    delta_min_abs: float = 0.20
    delta_max_abs: float = 0.45
    min_expiry_h: float = 24.0          # also AssetConfig.options_min_expiry_h
    max_expiry_days: float = 45.0       # tighter than GEX 90d intelligence window
    min_oi_contracts: float = 10.0
    min_volume_contracts: float = 0.0   # 0 = do not reject if volume UNAVAILABLE
    max_spread_pct: float = 8.0         # option bid/ask %, not futures 0.08%
    min_quote: float = 1e-8
    oi_rank_ref: float = 100.0
    volume_rank_ref: float = 50.0
    # Risk / sizing (long option)
    stop_premium_frac: float = 0.50     # stop if option mark falls 50% from fill
    target_r: float = 1.5               # same R-multiple as frozen futures, different 1R unit
    max_premium_alloc_pct: float = 5.0  # max premium / equity per trade
    max_open_premium_pct: float = 10.0  # max sum of open option premiums / equity
    delta_notional_cap_pct: float = 20.0  # |delta|*S*qty / equity; matches 20% cap
    min_lot_max_risk_pct: float = 1.0     # 1-lot exception cap (integer contracts); ≤ risk_per_trade upper bound
    taker_fee_pct_of_underlying: float = 0.03
    fee_cap_pct_of_premium: float = 12.5
    slippage_bps: float = 1.0
    time_exit_hours: float = 12.0       # exit if hours_to_expiry < this
    # Rank weights (must sum 100)
    rank_delta_w: float = 40.0
    rank_spread_w: float = 25.0
    rank_oi_w: float = 20.0
    rank_volume_w: float = 15.0


# ══════════════════════════════════════════════════════════════════════════════
#  Cross-Exchange Dislocation Thresholds  (Spec §29, §30, §4.A)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class DislocConfig:
    # Thresholds at which dislocation is considered "significant"
    price_threshold_pct         : float = 0.05
    basis_spread_trigger_pct    : float = 0.15    # >0.15% → early Delta move expected
    funding_threshold_bps       : float = 5.0
    iv_threshold_pct            : float = 1.0
    oi_threshold_pct            : float = 5.0
    cvd_threshold_pct           : float = 10.0
    ob_imbalance_diff_threshold : float = 0.15   # >15% difference = conflict
    liquidation_diff_threshold  : float = 20.0   # >20% difference in volume
    # Confirmation / conflict scoring thresholds (Spec §30)
    no_trade_confirmation_floor : float = 0.50   # CONFIRMATION < 50% → NO TRADE
    no_trade_conflict_ceiling   : float = 0.60   # CONFLICT > 60% → NO TRADE / reduce


# ══════════════════════════════════════════════════════════════════════════════
#  Analytics Engine Parameters  (Spec §14, §15, §20, §21, §22)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class AnalyticsConfig:
    risk_free_rate              : float = 0.0
    # CVD (Spec §14 / §15)
    cvd_history_maxlen          : int   = 10_000
    cvd_slope_window            : int   = 60
    cvd_accel_window            : int   = 20
    cvd_price_window            : int   = 60
    wash_trade_window_ms        : float = 50.0
    # GEX / Vanna / Charm (Spec §20–22)
    gex_priority                : list  = field(default_factory=lambda: ["deribit", "delta_exchange"])
    cvd_priority                : list  = field(default_factory=lambda: ["delta_exchange", "binance"])
    charm_near_expiry_days      : float = 7.0
    vanna_iv_drop_bullish       : bool  = True
    gex_concentration_top_n     : int   = 5
    # Cross-exchange CVD normalisation
    composite_cvd_delta_weight  : float = 0.70    # Delta is execution truth
    composite_cvd_deribit_weight: float = 0.30


# ══════════════════════════════════════════════════════════════════════════════
#  Latency Thresholds  (Spec §42)
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class LatencyConfig:
    api_degraded_ms          : int   = 500
    ws_lag_degraded_ms       : int   = 200
    order_ack_degraded_ms    : int   = 1_000
    degraded_size_multiplier : float = 0.50    # halve position size in degraded mode


# ══════════════════════════════════════════════════════════════════════════════
#  Composite Settings Root — single object used throughout the system
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class Settings:
    # Exchange credentials
    deribit : ExchangeCredentials = field(default_factory=lambda: _load_creds("DERIBIT"))
    delta   : ExchangeCredentials = field(default_factory=lambda: _load_creds("DELTA"))
    binance : ExchangeCredentials = field(default_factory=lambda: _load_creds("BINANCE"))

    # Sub-configs
    ws         : WSConfig         = field(default_factory=WSConfig)
    risk       : RiskConfig       = field(default_factory=RiskConfig)
    entry      : EntryThresholds  = field(default_factory=EntryThresholds)
    cost       : CostConfig       = field(default_factory=CostConfig)
    weights    : ScoringWeights   = field(default_factory=ScoringWeights)
    event_risk : EventRiskConfig  = field(default_factory=EventRiskConfig)
    execution  : ExecutionRuntimeConfig = field(default_factory=ExecutionRuntimeConfig)
    options_execution: OptionsExecutionConfig = field(default_factory=OptionsExecutionConfig)
    disloc     : DislocConfig     = field(default_factory=DislocConfig)
    latency    : LatencyConfig    = field(default_factory=LatencyConfig)
    analytics  : AnalyticsConfig  = field(default_factory=AnalyticsConfig)

    # Resolved at load_settings(); never inferred from credentials alone.
    execution_mode: ExecutionMode = ExecutionMode.PAPER

    # Per-asset configs (Spec §3 — BTC + ETH primary)
    assets: Dict[str, AssetConfig] = field(default_factory=lambda: {
        "BTC": AssetConfig(symbol="BTC"),
        "ETH": AssetConfig(
            symbol="ETH",
            contract_multiplier  = 1.0,
            usd_contract_size    = 10.0,
            spot_symbol_deribit  = "ETH_USDC",
            perp_symbol_deribit  = "ETH-PERPETUAL",
            spot_symbol_delta    = "ETHUSDT",
            perp_symbol_delta    = "ETHUSDT",
            options_currency     = "ETH",
        ),
    })

    log_level : str           = "INFO"
    log_file  : Optional[str] = None


# ══════════════════════════════════════════════════════════════════════════════
#  YAML Overlay Logic
# ══════════════════════════════════════════════════════════════════════════════
_SECTION_MAP = {
    "ws"        : "ws",
    "risk"      : "risk",
    "entry"     : "entry",
    "cost"      : "cost",
    "weights"   : "weights",
    "event_risk": "event_risk",
    "execution" : "execution",
    "options_execution": "options_execution",
    "disloc"    : "disloc",
    "latency"   : "latency",
    "analytics" : "analytics",
}


def _apply_yaml_overlay(settings: Settings, raw: Dict[str, Any]) -> None:
    for yaml_key, attr_name in _SECTION_MAP.items():
        section_raw = raw.get(yaml_key, {})
        if not section_raw:
            continue
        obj = getattr(settings, attr_name)
        for key, val in section_raw.items():
            if hasattr(obj, key):
                setattr(obj, key, val)
            else:
                logger.warning(
                    "config.yaml: unknown key '%s' in section '%s' — ignored",
                    key, yaml_key,
                )

    for scalar_key in ("log_level", "log_file"):
        if scalar_key in raw:
            setattr(settings, scalar_key, raw[scalar_key])

    for sym, asset_raw in raw.get("assets", {}).items():
        if sym not in settings.assets:
            settings.assets[sym] = AssetConfig(symbol=sym)
        obj = settings.assets[sym]
        for key, val in asset_raw.items():
            if hasattr(obj, key):
                setattr(obj, key, val)
            else:
                logger.warning(
                    "config.yaml: unknown asset key '%s' for asset '%s' — ignored",
                    key, sym,
                )


# ══════════════════════════════════════════════════════════════════════════════
#  Validation
# ══════════════════════════════════════════════════════════════════════════════
def _validate(s: Settings) -> None:
    if s.risk.risk_per_trade_pct > 2.0:
        raise ValueError(
            f"risk_per_trade_pct={s.risk.risk_per_trade_pct} exceeds 2.0% hard cap"
        )
    if s.risk.max_daily_loss_pct > 10.0:
        raise ValueError(
            f"max_daily_loss_pct={s.risk.max_daily_loss_pct} exceeds 10.0% hard cap"
        )
    if s.risk.exit_confirmations_required < 2:
        raise ValueError("exit_confirmations_required must be >= 2; one tick may be a wick")
    if not 0.0 < s.risk.exit_profit_retrace_fraction < 1.0:
        raise ValueError("exit_profit_retrace_fraction must be between 0 and 1")
    if s.risk.exit_disaster_r < 1.25:
        raise ValueError("exit_disaster_r must be >= 1.25")
    if s.entry.min_institutional_score < 60:
        raise ValueError(
            f"min_institutional_score={s.entry.min_institutional_score} is below 60 — safety violation"
        )
    weight_total = (
        s.weights.dealer_positioning + s.weights.spot_perp_cvd
        + s.weights.options_flow + s.weights.oi_funding
        + s.weights.liquidity_liquidation + s.weights.market_structure
        + s.weights.order_flow + s.weights.vanna_charm
        + s.weights.cross_exchange + s.weights.footprint
    )
    if weight_total != 100:
        raise ValueError(f"Scoring weights sum to {weight_total}, must be 100")
    try:
        s.execution_mode = resolve_execution_mode(s.execution.mode)
        validate_mode_against_venues(
            s.execution_mode,
            delta_testnet_flag=s.delta.testnet,
            delta_has_credentials=s.delta.has_credentials,
        )
    except ExecutionModeError:
        raise

    if s.execution_mode is ExecutionMode.LIVE:
        logger.critical(
            "EXECUTION MODE LIVE — real Delta production orders are enabled "
            "(V32_LIVE_CONFIRM=%s)",
            LIVE_CONFIRM_TOKEN,
        )
    elif s.execution_mode is ExecutionMode.TESTNET:
        logger.critical("EXECUTION MODE TESTNET — production Delta orders are blocked")
    else:
        logger.critical("EXECUTION MODE PAPER — Delta create_order is blocked")

    if not s.delta.has_credentials and s.execution_mode is not ExecutionMode.PAPER:
        logger.warning("DELTA credentials missing — TESTNET/LIVE order placement will fail closed")
    if not s.deribit.has_credentials:
        logger.warning(
            "DERIBIT credentials missing — options intelligence limited to public data"
        )
    for sym, acfg in s.assets.items():
        if acfg.max_spread_pct <= 0:
            raise ValueError(f"Asset {sym}: max_spread_pct must be > 0")
        if acfg.gex_flip_tolerance_pct <= 0:
            raise ValueError(f"Asset {sym}: gex_flip_tolerance_pct must be > 0")


# ══════════════════════════════════════════════════════════════════════════════
#  Public API
# ══════════════════════════════════════════════════════════════════════════════
def load_settings() -> Settings:
    """
    Load and validate the full settings hierarchy.
    Call once at startup; use get_settings() everywhere else.
    """
    settings = Settings()
    if _YAML_FILE.exists():
        try:
            with _YAML_FILE.open("r", encoding="utf-8") as fh:
                raw = yaml.safe_load(fh) or {}
            _apply_yaml_overlay(settings, raw)
            logger.info("config.yaml loaded from %s", _YAML_FILE)
        except Exception as exc:
            logger.error(
                "Failed to parse config.yaml: %s — continuing with env + defaults", exc
            )
    else:
        logger.info("No config.yaml at %s — using env + dataclass defaults", _YAML_FILE)

    _validate(settings)
    return settings


_SINGLETON: Optional[Settings] = None


def get_settings() -> Settings:
    """Return the process-wide Settings singleton (lazy init, GIL-safe)."""
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = load_settings()
    return _SINGLETON


def reset_settings() -> None:
    """Reset singleton — useful for tests that need clean state."""
    global _SINGLETON
    _SINGLETON = None
