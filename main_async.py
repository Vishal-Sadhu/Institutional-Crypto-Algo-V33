"""
V3.2 Institutional Crypto Trading System — Main Production Entry Point
(Spec §5, §34, §58)

Architecture Tasks (Spec §5):
  Market Data, Order Book, Trade Stream, CVD, Options, OI/Funding,
  Liquidation, Analytics, Signal, Risk, Execution, Health.

Entry Conditions (Spec §34):
  FINAL_INSTITUTIONAL_SCORE ≥ 80
  DATA_QUALITY_SCORE ≥ 80
  No critical STALE data
  CROSS_EXCHANGE_CONFIRMATION_SCORE ≥ 60
  Delta liquidity passed
  Regime allows
  No event risk
  Kill switch NOT active

This file wires together:
  DeribitAdapter (intelligence)
  DeltaAdapter   (execution)
  DeltaVsDeribitEngine (§4.A cross-exchange comparison)
  DealerGEXEngine + VannaEngine + CharmEngine (§20-22)
  CVDEngine (§14, §15)
  InstitutionalScorer (§31)
  RiskManager (§35, §38, §39)
  KillSwitch (§41)
  ExecutionEngine (§43)
  EventBus (§7)

Production features:
  • Graceful shutdown via SIGINT/SIGTERM
  • Reconnect logic delegated to adapters
  • Per-asset independent signal pipelines
  • Daily UTC midnight reset
  • Structured JSON logging
"""
from __future__ import annotations

import asyncio
import datetime
import json
import logging
import logging.config
import logging.handlers
import os
import signal
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# ── Ensure project root on path ──────────────────────────────────────────────
_ROOT = Path(__file__).parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from config.settings import Settings, get_settings, load_settings
from config.execution_mode import (
    ExecutionMode,
    ExecutionModeError,
    emergency_kill_active,
    paper_start_requested,
    print_mode_banner,
)
from adapters.deribit_adapter import (
    DataStatus,
    DeribitAdapter,
    _now_ms,
)
from adapters.delta_adapter import DeltaAdapter
from analytics.delta_vs_deribit_engine import (
    CrossExchangeAnalysis,
    DeltaVsDeribitEngine,
    MetricDirection,
)
from analytics.dealer_gex import (
    CharmEngine,
    DealerGEXEngine,
    DealerGEXResult,
    VannaEngine,
)
from analytics.cvd_engine import CVDEngine, CVDResult
from analytics.live_microstructure import LiveMicrostructureFeatures
from scoring.institutional_scorer import (
    InstitutionalScore,
    InstitutionalScorer,
    ScoreInputs,
    TradeDecision,
)
from risk.kill_switch import KillReason, KillSwitch
from risk.risk_manager import RiskManager, select_delta_liquidity_level
from execution.execution_engine import ExecutionEngine, TradeRequest, TradeResult
from execution.paper_journal import PaperJournal
from execution.lifecycle_journal import LifecycleJournal
from execution.options_paper_engine import OptionsPaperEngine
from execution.instrument_router import route_instrument
from execution.futures_candidate import build_futures_candidate
from execution.dual_planner import plan_dual_execution
from execution.paper_portfolio import write_snapshot
from execution.options_types import OptionExitReason
from core.event_bus import EventBus, EventType, MarketEvent, set_event_bus
from diagnostics.coordinator import MicrostructureDiagnostics
from diagnostics.benchmark_harness import BenchmarkHarness
from storage.raw_capture import RawCapture
from features.feature_capture import FeatureCapture
from labels.label_capture import LabelCapture

logger = logging.getLogger(__name__)

# Dedicated logger for the decluttered console (market-state heartbeat + ASCII
# event cards). Its INFO records are allowlisted through the console filter;
# everything it emits is also captured by the file handler for audit.
console_log = logging.getLogger("v32.console")

_IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
_LOG_FILE_MAX_BYTES = 20 * 1024 * 1024
_LOG_FILE_BACKUP_COUNT = 5


def _ist_timestamp(epoch_s: float) -> str:
    return datetime.datetime.fromtimestamp(epoch_s, _IST).strftime(
        "%Y-%m-%d %H:%M:%S"
    ) + " IST"


class _IstFormatter(logging.Formatter):
    """Human-readable log timestamps explicitly in IST (UTC+05:30)."""

    def formatTime(self, record, datefmt=None):  # noqa: N802
        return _ist_timestamp(record.created)


class _ConsoleFormatter(_IstFormatter):
    """One clean console line; heartbeat/cards carry no level prefix."""

    def format(self, record):
        ts = self.formatTime(record, self.datefmt)
        if record.name == console_log.name:
            return f"[{ts}] {record.getMessage()}"
        return f"[{ts}] {record.levelname:<7} {record.name}: {record.getMessage()}"


class _ConsoleFilter(logging.Filter):
    """Pass WARNING+ (safety) and v32.console heartbeat/cards; suppress
    high-frequency INFO/DEBUG noise on stdout only. File logging is untouched."""

    def filter(self, record) -> bool:
        if record.levelno >= logging.WARNING:
            return True
        return record.name == console_log.name


# ══════════════════════════════════════════════════════════════════════════════
#  Console ASCII event cards (decluttered stdout presentation)
# ══════════════════════════════════════════════════════════════════════════════
_CARD_WIDTH = 72


def _emit_card(title: str, rows: List[str]) -> None:
    bar = "=" * _CARD_WIDTH
    card = "\n".join([bar, f"  {title}", bar] + [f"  {r}" for r in rows] + [bar])
    console_log.info("\n%s", card)


# ══════════════════════════════════════════════════════════════════════════════
#  Logging Setup
# ══════════════════════════════════════════════════════════════════════════════
def setup_logging(level: str = "INFO", log_file: Optional[str] = None) -> None:
    """Two-handler logging: decluttered stdout + full-detail rotating file.

    Console (stdout):
      * WARNING / ERROR / CRITICAL always shown — kill-switch, circuit-breaker,
        stop/exit and other safety messages are never suppressed.
      * High-frequency INFO/DEBUG (raw tick, WebSocket, analytics, feed diag)
        is suppressed on stdout only.
      * v32.console heartbeat (~10 s) and ASCII event cards are shown.
    File (logs/engine.log):
      * RotatingFileHandler with bounded retention preserves full INFO+
        forensic/debug detail (identical to pre-declutter stdout volume).
    Timestamps are explicitly IST on both handlers. Raw store / feature / label
    timestamps are never touched.
    """
    if not log_file:
        log_file = str(_ROOT / "logs" / "engine.log")

    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Idempotent: drop any prior handlers so re-invocation cannot duplicate.
    for h in list(root.handlers):
        root.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.INFO)
    console.addFilter(_ConsoleFilter())
    console.setFormatter(_ConsoleFormatter())
    root.addHandler(console)

    file_h = logging.handlers.RotatingFileHandler(
        log_file,
        maxBytes=_LOG_FILE_MAX_BYTES,
        backupCount=_LOG_FILE_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_h.setLevel(getattr(logging, level.upper(), logging.INFO))
    file_h.setFormatter(
        _IstFormatter("%(asctime)s %(levelname)-8s %(name)-35s %(message)s")
    )
    root.addHandler(file_h)

    # Reduce noise from ccxt internals
    for noisy in ("ccxt.pro.deribit", "ccxt.base.exchange", "ccxt", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


# ══════════════════════════════════════════════════════════════════════════════
#  Data Quality Engine  (Spec §9)
# ══════════════════════════════════════════════════════════════════════════════
class DataQualityEngine:
    """
    Spec §9: Compute DATA_QUALITY_SCORE 0–100.
    Checks all critical feeds for staleness, gaps, and conflicts.
    Score < 80 → block new trades.
    Score < 50 for > 2 min → kill switch trigger.
    """

    def __init__(self) -> None:
        self._scores: Dict[str, float] = {}

    def compute(
        self,
        deribit   : DeribitAdapter,
        delta     : DeltaAdapter,
        asset_sym : str,
        currency  : str,
    ) -> float:
        score = 100.0

        # Check Delta feeds
        _, s = delta.get_ticker(asset_sym)
        if s != DataStatus.VALID:
            score -= 25.0
        _, s = delta.get_orderbook(asset_sym)
        if s != DataStatus.VALID:
            score -= 20.0
        _, s = delta.get_funding(asset_sym)
        if s != DataStatus.VALID:
            score -= 5.0

        # Check Deribit feeds
        _, s = deribit.get_ticker(f"{currency}-PERPETUAL")
        if s != DataStatus.VALID:
            score -= 15.0
        _, s = deribit.get_options_chain(currency)
        if s != DataStatus.VALID:
            score -= 30.0   # critical for GEX / signal

        # Adapter health
        dh = delta.get_health()
        if dh.health_score < 50:
            score -= 15.0
        elif dh.health_score < 75:
            score -= 5.0

        drb_h = deribit.get_health()
        if drb_h.health_score < 50:
            score -= 10.0

        score = max(0.0, min(100.0, score))
        self._scores[currency] = score
        return score

    def get_score(self, currency: str) -> float:
        return self._scores.get(currency, 0.0)


# ══════════════════════════════════════════════════════════════════════════════
#  Signal Score Builder — populates ScoreInputs for InstitutionalScorer
# ══════════════════════════════════════════════════════════════════════════════
def build_score_inputs(
    gex_result   : Optional[DealerGEXResult],
    cvd_result   : Optional[CVDResult],
    cross_result : Optional[CrossExchangeAnalysis],
    delta        : DeltaAdapter,
    deribit      : DeribitAdapter,
    asset_sym    : str,
    currency     : str,
    dq_score     : float,
    deribit_fallback: bool = False,
    live_features: Optional[LiveMicrostructureFeatures] = None,
) -> ScoreInputs:
    """
    Populates a ScoreInputs from the latest engine results.
    Missing engines produce neutral sub-scores (50).
    """
    inp = ScoreInputs(
        data_quality_score=dq_score,
        deribit_fallback_mode=deribit_fallback,
        component_status={
            "gex": "INVALID",
            "cvd": "INVALID",
            "options_flow": "UNAVAILABLE",
            "oi_funding": "NEUTRAL_50_FALLBACK",
            "liquidity": "INVALID",
            "liquidation": "UNAVAILABLE",
            "market_structure": "UNAVAILABLE",
            "order_flow": "UNAVAILABLE",
            "footprint": "UNAVAILABLE",
            "vanna_charm": "INVALID",
        },
    )
    inp.component_available = {
        "dealer_positioning": False, "spot_perp_cvd": False,
        "options_flow": False, "oi_funding": False, "liquidity_liq": False,
        "market_structure": False, "order_flow": False,
        "vanna_charm": False, "cross_exchange": False, "footprint": False,
    }

    # ── Dealer positioning ───────────────────────────────────────────────────
    if gex_result:
        inp.gex_score        = gex_result.dealer_gex_score
        inp.vanna_score      = gex_result.vanna_score
        inp.charm_score      = gex_result.charm_score
        inp.gex_flip_valid   = gex_result.flip_valid
        inp.vanna_charm_combined = (gex_result.vanna_score + gex_result.charm_score) / 2.0
        inp.deribit_options_fresh = gex_result.deribit_fresh
        inp.gex_valid = bool(gex_result.gex_valid)
        inp.greeks_valid = bool(gex_result.greeks_valid)
        inp.regime = gex_result.regime_hint or inp.regime
        inp.component_status["gex"] = "REAL" if gex_result.gex_valid else "INVALID"
        inp.component_status["vanna_charm"] = "REAL" if gex_result.greeks_valid else "INVALID"
        inp.component_available["dealer_positioning"] = bool(gex_result.gex_valid)
        inp.component_available["vanna_charm"] = bool(gex_result.greeks_valid)

    chain_now, chain_now_status = deribit.get_options_chain(currency)
    inp.deribit_options_fresh = bool(
        chain_now is not None
        and chain_now_status in (DataStatus.VALID, DataStatus.STALE)
        and chain_now.freshness.age_ms <= 6_500.0
    )

    # ── Execution-feed freshness (ticker book, not tape activity) ────────────
    # A quiet tape is a missing CVD input, not a stale execution feed: CPI/CVD
    # freshness must never decide whether the Delta ticker/book is usable.
    ticker_dlt, t_status = delta.get_ticker(asset_sym)
    inp.delta_fresh = t_status == DataStatus.VALID

    # ── CVD ──────────────────────────────────────────────────────────────────
    if cvd_result:
        if cvd_result.delta_perp_fresh:
            inp.cvd_score = cvd_result.cvd_score
            inp.component_status["cvd"] = "REAL"
            inp.component_available["spot_perp_cvd"] = True
        else:
            inp.cvd_score = 50.0
            inp.component_status["cvd"] = "INVALID_STALE_TAPE"
            inp.component_available["spot_perp_cvd"] = False

    # ── Cross-exchange ────────────────────────────────────────────────────────
    if cross_result:
        inp.cross_exchange_confirmation = cross_result.confirmation_score
        inp.cross_exchange_conflict     = cross_result.conflict_score
        inp.bias = cross_result.net_bias.name
        inp.component_status["cross_exchange"] = "REAL"
        inp.component_available["cross_exchange"] = bool(cross_result.deribit_fresh and cross_result.delta_fresh)

    # ── OI / Funding (simple heuristic if no dedicated engine) ───────────────
    if ticker_dlt and t_status == DataStatus.VALID:
        fr = ticker_dlt.funding_rate
        inp.component_status["oi_funding"] = "REAL_PARTIAL"
        inp.component_available["oi_funding"] = True
        if abs(fr) < 0.0001:
            inp.oi_funding_score = 60.0      # near-zero funding = neutral-positive
        elif fr > 0.001:
            inp.oi_funding_score = 35.0      # crowded long = cautious
        elif fr < -0.0005:
            inp.oi_funding_score = 65.0      # negative funding = shorts crowded

    # ── Liquidity ─────────────────────────────────────────────────────────────
    liq, liq_status = delta.get_liquidity(asset_sym)
    if liq and liq_status == DataStatus.VALID:
        inp.liquidity_score = float(liq.score)
        inp.component_status["liquidity"] = "REAL"
        inp.component_available["liquidity_liq"] = True

    if live_features is not None:
        live = live_features.compute(delta, deribit, currency, asset_sym, currency)
        attrs = {"options_flow": "options_flow_score", "order_flow": "orderflow_score",
                 "footprint": "footprint_score", "market_structure": "market_structure_score",
                 "liquidation": "liquidation_score"}
        for name, attr in attrs.items():
            feature = live[name]
            setattr(inp, attr, feature.score)
            inp.component_status[name] = feature.status
            if name != "liquidation":
                inp.component_available[name] = feature.available

    return inp


# ══════════════════════════════════════════════════════════════════════════════
#  Per-Asset Pipeline
# ══════════════════════════════════════════════════════════════════════════════
class AssetPipeline:
    """
    Runs the full analytics → scoring → execution pipeline for one asset.
    One instance per asset (BTC, ETH, …).
    """

    ANALYTICS_INTERVAL_S = 1.0     # run analytics every 1 second
    SIGNAL_INTERVAL_S    = 2.0     # emit signal every 2 seconds
    DAILY_RESET_HOUR_UTC = 0       # midnight UTC

    def __init__(
        self,
        asset_sym   : str,
        settings    : Settings,
        deribit     : DeribitAdapter,
        delta       : DeltaAdapter,
        risk_mgr    : RiskManager,
        kill_switch : KillSwitch,
        exec_engine : ExecutionEngine,
        event_bus   : EventBus,
        journal     : Optional[PaperJournal] = None,
        benchmark   : Optional[BenchmarkHarness] = None,
    ) -> None:
        asset_cfg = settings.assets[asset_sym]
        self._sym       = asset_sym
        self._cfg       = asset_cfg
        self._settings  = settings
        self._deribit   = deribit
        self._delta     = delta
        self._risk      = risk_mgr
        self._kill      = kill_switch
        self._exec      = exec_engine
        self._bus       = event_bus
        self._journal   = journal
        self._benchmark = benchmark

        self._cvd      = CVDEngine(delta, deribit, asset_cfg, settings.analytics)
        self._gex      = DealerGEXEngine(deribit, delta, asset_cfg, settings.analytics)
        self._vanna    = VannaEngine(self._gex)
        self._charm    = CharmEngine(self._gex)
        self._cross    = DeltaVsDeribitEngine(
            deribit=deribit, delta=delta,
            asset_cfg=asset_cfg, disloc=settings.disloc,
        )
        self._scorer   = InstitutionalScorer(
            weights=settings.weights, thresholds=settings.entry
        )
        self._live_features = LiveMicrostructureFeatures()
        self._dq_engine = DataQualityEngine()
        self._options = OptionsPaperEngine(
            deribit=deribit,
            paper=exec_engine._paper,
            settings=settings,
            asset_cfg=asset_cfg,
            datasets_dir=_ROOT / "datasets",
            equity=settings.risk.capital_usd,
            risk_manager=risk_mgr,
            lifecycle_journal=exec_engine._lifecycle,
        )

        self._latest_gex   : Optional[DealerGEXResult]      = None
        self._latest_cvd   : Optional[CVDResult]            = None
        self._latest_cross : Optional[CrossExchangeAnalysis] = None
        self._latest_score : Optional[InstitutionalScore]   = None
        self._latest_dq    : float = 0.0

        self._running   = False
        self._tasks     : List[asyncio.Task] = []
        self._last_daily_reset = datetime.datetime.utcnow().date()
        self._deribit_fallback = False

    # ──────────────────────────────────────────────────────────────────────────
    #  Lifecycle
    # ──────────────────────────────────────────────────────────────────────────
    async def start(self) -> None:
        self._running = True

        # Register trade callbacks on adapters (fast path CVD)
        self._delta.on_trade(self._on_delta_trade)
        self._deribit.on_trade(self._on_deribit_trade)

        self._tasks += [
            asyncio.create_task(self._analytics_loop(), name=f"{self._sym}:analytics"),
            asyncio.create_task(self._signal_loop(),    name=f"{self._sym}:signal"),
            asyncio.create_task(self._daily_reset_loop(),name=f"{self._sym}:daily_reset"),
        ]
        logger.info("AssetPipeline [%s] started", self._sym)

    async def shutdown(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        logger.info("AssetPipeline [%s] shut down", self._sym)

    # ──────────────────────────────────────────────────────────────────────────
    #  Trade callbacks for CVD real-time ingestion
    # ──────────────────────────────────────────────────────────────────────────
    async def _on_delta_trade(self, trade: Any) -> None:
        self._cvd.on_delta_trade(trade)

    async def _on_deribit_trade(self, trade: Any) -> None:
        self._cvd.on_deribit_trade(trade)

    # ──────────────────────────────────────────────────────────────────────────
    #  Analytics Loop
    # ──────────────────────────────────────────────────────────────────────────
    async def _analytics_loop(self) -> None:
        """Run GEX, CVD, Cross-exchange analysis every ANALYTICS_INTERVAL_S."""
        while self._running:
            try:
                # ── GEX / Vanna / Charm ───────────────────────────────────
                self._latest_gex = self._gex.compute()

                # ── CVD ───────────────────────────────────────────────────
                self._latest_cvd = self._cvd.compute()

                # ── Cross-exchange comparison ─────────────────────────────
                self._latest_cross = self._cross.run_full_analysis(
                    deribit_gex_flip=self._gex.get_deribit_flip(),
                    delta_gex_flip=self._gex.get_delta_flip(),
                )

                # ── Publish analytics events ──────────────────────────────
                if self._latest_gex:
                    await self._bus.publish(
                        self._bus.make_event(
                            EventType.GEX_UPDATE, "deribit", self._sym, "BTC-PERPETUAL",
                            self._latest_gex.as_dict(), market_type="option",
                        )
                    )
                if self._latest_cvd:
                    await self._bus.publish(
                        self._bus.make_event(
                            EventType.CVD_UPDATE, "delta", self._sym, self._cfg.perp_symbol_delta,
                            self._latest_cvd.as_dict(),
                        )
                    )
                if self._latest_cross:
                    await self._bus.publish(
                        self._bus.make_event(
                            EventType.CROSS_EXCHANGE_ANALYSIS, "system", self._sym, "cross",
                            {
                                "confirmation": self._latest_cross.confirmation_score,
                                "conflict"    : self._latest_cross.conflict_score,
                                "bias"        : self._latest_cross.net_bias.name,
                                "trade_allowed": self._latest_cross.trade_allowed,
                            },
                            market_type="system",
                        )
                    )
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Analytics loop error [%s]: %s", self._sym, exc)

            await asyncio.sleep(self.ANALYTICS_INTERVAL_S)

    # ──────────────────────────────────────────────────────────────────────────
    #  Signal Loop — scoring and conditional execution
    # ──────────────────────────────────────────────────────────────────────────
    async def _signal_loop(self) -> None:
        """
        Every SIGNAL_INTERVAL_S:
          1. Compute data quality score.
          2. Update kill switch conditions.
          3. Run institutional scorer.
          4. If score ≥ 80 and all gates clear → submit trade request.
        """
        while self._running:
            await asyncio.sleep(self.SIGNAL_INTERVAL_S)

            try:
                currency = self._cfg.options_currency
                asset_sym = self._cfg.perp_symbol_delta

                # Always feed kill-switch monitors so DELTA_STALE can re-arm
                # when a genuine fresh Delta BBO arrives. Trades stay blocked
                # while the switch is still active.
                dq = self._dq_engine.compute(
                    self._deribit, self._delta, asset_sym, currency
                )
                self._latest_dq = dq
                ticker_dlt, _ = self._delta.get_ticker(asset_sym)
                chain, chain_st = self._deribit.get_options_chain(currency)

                kill_fired = self._kill.update(
                    daily_pnl_pct         = self._risk.daily_pnl_pct,
                    drawdown_pct          = self._risk.current_drawdown_pct,
                    data_quality_score    = dq,
                    delta_ws_connected    = self._delta.ws_connected,
                    deribit_options_fresh = bool(
                        chain is not None
                        and chain_st in (DataStatus.VALID, DataStatus.STALE)
                        and chain.freshness.age_ms <= 6_500.0
                    ),
                    delta_fresh           = bool(
                        ticker_dlt is not None
                        and ticker_dlt.freshness.age_ms <= 750.0
                    ),
                )
                if kill_fired:
                    logger.critical(
                        "Kill switch fired [%s]: %s — closing all positions",
                        self._sym, self._kill.reason_detail,
                    )
                    _emit_card("KILL ACTION", [
                        f"Symbol: {self._sym}",
                        f"Reason: {self._kill.reason_detail}",
                    ])
                    await self._exec.close_all_positions(self._kill.reason_detail)
                    self._options.close_all(OptionExitReason.KILL_SWITCH)
                    await self._bus.publish(
                        self._bus.make_event(
                            EventType.KILL_SWITCH, "system", self._sym, "system",
                            self._kill.get_state(), market_type="system",
                        )
                    )
                    continue

                if self._kill.is_active:
                    self._log_signal(
                        score=None, inp=None, action="NO_TRADE",
                        reason="KILL_SWITCH_ACTIVE",
                    )
                    continue

                self._options.poll_exits(
                    chain,
                    chain_st,
                    current_bias=(self._latest_score.bias if self._latest_score else "NEUTRAL"),
                    gex_valid=bool(self._latest_gex and self._latest_gex.gex_valid),
                    kill_active=False,
                )

                # ── Deribit fallback check (§47) ─────────────────────────
                self._deribit_fallback = chain_st != DataStatus.VALID

                # ── Score Inputs ─────────────────────────────────────────
                inp = build_score_inputs(
                    gex_result   = self._latest_gex,
                    cvd_result   = self._latest_cvd,
                    cross_result = self._latest_cross,
                    delta        = self._delta,
                    deribit      = self._deribit,
                    asset_sym    = asset_sym,
                    currency     = currency,
                    dq_score     = dq,
                    deribit_fallback = self._deribit_fallback,
                    live_features = self._live_features,
                )

                # ── Institutional Score ───────────────────────────────────
                score = self._scorer.compute(inp, asset=self._sym)
                self._latest_score = score

                self._capture_benchmark(score, inp, dq, ticker_dlt, chain_st)

                if self._options.positions:
                    self._options.poll_exits(
                        chain, chain_st,
                        current_bias=score.bias,
                        gex_valid=bool(self._latest_gex and self._latest_gex.gex_valid),
                        kill_active=self._kill.is_active,
                    )

                await self._bus.publish(
                    self._bus.make_event(
                        EventType.SIGNAL, "system", self._sym, "system",
                        score.as_dict(), market_type="system",
                    )
                )

                # ── Trade Decision (Spec §34) ─────────────────────────────
                if self._latest_gex is not None and not self._latest_gex.gex_valid:
                    self._log_signal(
                        score=score, inp=inp, action="NO_TRADE",
                        reason=self._latest_gex.block_reason or "INVALID_GEX",
                    )
                    continue

                if score.blocked_by_stale or score.blocked_by_data_quality:
                    self._log_signal(
                        score=score, inp=inp, action="NO_TRADE",
                        reason=score.block_reason or "STALE_OR_DQ",
                    )
                    continue

                if score.decision != TradeDecision.TRADE_CANDIDATE:
                    self._log_signal(
                        score=score, inp=inp, action="NO_TRADE",
                        reason=f"DECISION_{score.decision.name}_SCORE={score.final_score:.1f}",
                    )
                    continue

                if self._latest_cross and not self._latest_cross.trade_allowed:
                    self._log_signal(
                        score=score, inp=inp, action="NO_TRADE",
                        reason=self._latest_cross.block_reason or "CROSS_EXCHANGE_BLOCKED",
                    )
                    continue

                route = route_instrument(
                    bias=score.bias,
                    settings=self._settings,
                    kill_active=self._kill.is_active,
                    gex_valid=bool(self._latest_gex and self._latest_gex.gex_valid),
                    trade_candidate=True,
                )
                if not route.evaluate_futures and not route.evaluate_options:
                    self._log_signal(score, inp, "NO_TRADE", route.reason)
                    continue

                fut = None
                if route.evaluate_futures:
                    gex = self._latest_gex
                    fut = build_futures_candidate(
                        delta=self._delta,
                        risk=self._risk,
                        asset_cfg=self._cfg,
                        bias=score.bias,
                        liquidity_score=inp.liquidity_score,
                        conviction_score=score.final_score,
                        gamma_flip=gex.gamma_flip if gex else 0.0,
                        gex_valid=bool(gex and gex.gex_valid),
                        greeks_valid=bool(gex and gex.greeks_valid),
                    )

                opt_cand = opt_plan = None
                opt_why = "NOT_EVALUATED"
                if route.evaluate_options:
                    self._options.equity = self._risk._daily_pnl.current_equity
                    opt_cand, opt_plan, opt_why = self._options.evaluate(
                        bias=score.bias,
                        chain=chain,
                        chain_status=chain_st,
                        conviction_score=score.final_score,
                        liquidity_score=inp.liquidity_score,
                        skip_max_positions=True,
                    )

                plan = plan_dual_execution(
                    risk=self._risk,
                    settings=self._settings,
                    asset=self._sym,
                    bias=score.bias,
                    futures=fut,
                    options_cand=opt_cand,
                    options_plan=opt_plan,
                    options_reason=opt_why,
                    conviction_score=score.final_score,
                    liquidity_score=inp.liquidity_score,
                    atr_pct=fut.atr_pct if fut is not None else 1.0,
                    mode=route.mode,
                )
                if not plan.any_approved:
                    self._log_signal(score, inp, "NO_TRADE", plan.reason)
                    continue

                if plan.futures_approved and plan.futures is not None:
                    await self._build_and_submit_trade(score, inp, candidate=plan.futures)
                if plan.options_approved and plan.options_cand is not None and plan.options_plan is not None:
                    await self._submit_option_trade(
                        score, inp, plan.reason,
                        cand=plan.options_cand,
                        plan=plan.options_plan,
                    )
                write_snapshot(_ROOT / "datasets" / "PHASE11B_PORTFOLIO.csv", self._risk, self._options)
                logger.info(
                    "[%s] DUAL_PLAN %s reason=%s fut_ok=%s opt_ok=%s combined_1R=%.2f signed_exp=%.2f",
                    self._sym, plan.outcome.value, plan.reason,
                    plan.futures_approved, plan.options_approved,
                    plan.combined_risk_usd, plan.combined_signed_delta_usd,
                )

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Signal loop error [%s]: %s", self._sym, exc, exc_info=True)

    def _log_signal(
        self,
        score: Optional[InstitutionalScore],
        inp: Optional[ScoreInputs],
        action: str,
        reason: str,
        entry: float = 0.0,
        stop: float = 0.0,
        target: float = 0.0,
        risk_usd: float = 0.0,
        size: float = 0.0,
        spread_pct: float = 0.0,
    ) -> None:
        gex = self._latest_gex
        chain, chain_st = self._deribit.get_options_chain(self._cfg.options_currency)
        pos = self._risk.get_position(self._cfg.perp_symbol_delta)
        paper_pos = "FLAT"
        u_pnl = 0.0
        if pos and pos.is_open:
            paper_pos = f"{pos.side.name} {pos.size:.6f}@{pos.avg_entry:.2f}"
            u_pnl = pos.unrealised_pnl
        src = (inp.component_status if inp else {}) or {}
        row = {
            "symbol": self._sym,
            "spot_price": gex.spot_price if gex else 0.0,
            "deribit_chain_ts": chain.ts_ms if chain else "",
            "deribit_chain_age_ms": chain.freshness.age_ms if chain else "",
            "net_gex": gex.net_gex_usd if gex else "",
            "call_gex": gex.call_gex_usd if gex else "",
            "put_gex": gex.put_gex_usd if gex else "",
            "gamma_flip": gex.gamma_flip if gex else "",
            "distance_to_flip": gex.distance_to_flip if gex else "",
            "distance_to_flip_pct": gex.distance_to_flip_pct if gex else "",
            "vanna": gex.net_vanna_usd if gex else "",
            "charm": gex.net_charm_usd if gex else "",
            "gex_regime": gex.regime_hint if gex else "",
            "gex_valid": gex.gex_valid if gex else False,
            "greeks_valid": gex.greeks_valid if gex else False,
            "flip_valid": gex.flip_valid if gex else False,
            "eligible_strikes": gex.eligible_strikes if gex else 0,
            "cvd_order_flow": inp.cvd_score if inp else "",
            "oi_funding": inp.oi_funding_score if inp else "",
            "market_structure": inp.market_structure_score if inp else 50.0,
            "regime": (inp.regime if inp else None) or (gex.regime_hint if gex else "UNKNOWN"),
            "confirmation": inp.cross_exchange_confirmation if inp else "",
            "conflict": inp.cross_exchange_conflict if inp else "",
            "data_quality": inp.data_quality_score if inp else "",
            "final_score": score.final_score if score else 0.0,
            "raw_score": score.raw_score if score else 0.0,
            "bias": (score.bias if score else None) or (inp.bias if inp else "NEUTRAL"),
            "decision": score.decision.name if score else action,
            "entry_price": entry,
            "stop": stop,
            "target": target,
            "risk_usd": risk_usd,
            "position_size": size,
            "spread_pct": spread_pct,
            "liquidity_score": inp.liquidity_score if inp else "",
            "component_gex": score.component_dealer_positioning if score else "",
            "component_cvd": score.component_spot_perp_cvd if score else "",
            "component_options_flow": score.component_options_flow if score else "",
            "component_oi_funding": score.component_oi_funding if score else "",
            "component_liquidity": score.component_liquidity_liq if score else "",
            "component_structure": score.component_market_structure if score else "",
            "component_order_flow": score.component_order_flow if score else "",
            "component_vanna_charm": score.component_vanna_charm if score else "",
            "component_xex": score.component_cross_exchange if score else "",
            "component_footprint": score.component_footprint if score else "",
            "source_gex": src.get("gex", ""),
            "source_cvd": src.get("cvd", ""),
            "source_options_flow": src.get("options_flow", "UNAVAILABLE"),
            "source_oi_funding": src.get("oi_funding", ""),
            "source_liquidity": src.get("liquidity", ""),
            "source_structure": src.get("market_structure", "UNAVAILABLE"),
            "source_order_flow": src.get("order_flow", "UNAVAILABLE"),
            "source_footprint": src.get("footprint", "UNAVAILABLE"),
            "source_liquidation": src.get("liquidation", "UNAVAILABLE"),
            "paper_position": paper_pos,
            "signal_action": action,
            "reason": reason,
        }
        if self._journal is not None:
            self._journal.log_signal(row)
            ticker_dlt, delta_status = self._delta.get_ticker(self._cfg.perp_symbol_delta)
            delta_bid = float(getattr(ticker_dlt, "bid", 0) or 0) if ticker_dlt else 0.0
            delta_ask = float(getattr(ticker_dlt, "ask", 0) or 0) if ticker_dlt else 0.0
            delta_mark = float(getattr(ticker_dlt, "mark_price", 0) or 0) if ticker_dlt else 0.0
            delta_last = float(getattr(ticker_dlt, "last", 0) or 0) if ticker_dlt else 0.0
            delta_price = (
                (delta_bid + delta_ask) / 2.0
                if delta_bid > 0 and delta_ask > 0
                else (delta_mark or delta_last)
            )
            self._journal.log_price_reference({
                "symbol": self._sym,
                "delta_execution_price": delta_price,
                "deribit_reference_price": gex.spot_price if gex else 0.0,
                "delta_bid": delta_bid,
                "delta_ask": delta_ask,
                "delta_mark": delta_mark,
                "delta_last": delta_last,
                "delta_status": getattr(delta_status, "name", str(delta_status)),
            })
            if action == "TRADE":
                side = "BUY" if str(row["bias"]).upper() == "BULLISH" else (
                    "SELL" if str(row["bias"]).upper() == "BEARISH" else str(row["bias"])
                )
                _emit_card("TRADE ENTRY", [
                    f"Symbol: {self._sym}   Side: {side}   Bias: {row['bias']}   "
                    f"Score: {float(row['final_score'] or 0):.1f}",
                    f"Entry: {float(row['entry_price'] or 0):.2f}   "
                    f"Stop: {float(row['stop'] or 0):.2f}   "
                    f"Target: {float(row['target'] or 0):.2f}",
                    f"Size: {row['position_size']}   "
                    f"RiskUSD: {float(row['risk_usd'] or 0):.2f}   "
                    f"SpreadPct: {float(row['spread_pct'] or 0):.5f}",
                    f"Reason: {reason}",
                ])
        else:
            logger.info("[%s] %s %s score=%s", self._sym, action, reason, row["final_score"])

    def heartbeat_snapshot(self) -> Dict[str, Any]:
        """One-shot state snapshot for the ~10 s console market-state heartbeat.

        Read-only: uses only fields already computed by the signal pipeline.
        """
        asset_sym = self._cfg.perp_symbol_delta
        mid = 0.0
        ticker, _st = self._delta.get_ticker(asset_sym)
        if ticker is not None:
            b = float(getattr(ticker, "bid", 0) or 0)
            a = float(getattr(ticker, "ask", 0) or 0)
            mid = (b + a) / 2.0 if b > 0 and a > 0 else float(
                getattr(ticker, "mark_price", 0) or getattr(ticker, "last", 0) or 0
            )
        score = self._latest_score
        cvd = self._latest_cvd
        gex = self._latest_gex
        pos = self._risk.get_position(asset_sym)
        pos_state = "FLAT"
        stop_price = 0.0
        if pos is not None and getattr(pos, "is_open", False):
            side = getattr(pos.side, "name", None) or str(getattr(pos, "side", ""))
            pos_state = f"{side} {pos.size:.4f}"
            stop_price = float(getattr(pos, "stop_price", 0.0) or 0.0)
        return {
            "symbol": self._sym,
            "mid": mid,
            "score": score.final_score if score else 0.0,
            "bias": (score.bias if score else "NEUTRAL"),
            "cvd": cvd.delta_perp_cvd if cvd else 0.0,
            "net_gex": gex.net_gex_usd if gex else 0.0,
            "gamma_flip": gex.gamma_flip if gex else 0.0,
            "dq": self._latest_dq,
            "pos_state": pos_state,
            "stop_price": stop_price,
        }

    # ──────────────────────────────────────────────────────────────────────────
    #  Build and Submit Trade (Spec §34 entry engine)
    # ──────────────────────────────────────────────────────────────────────────
    def _capture_benchmark(self, score, inp, dq, ticker_dlt, chain_st) -> None:
        """Phase 0 label capture — isolated from order execution. Never fatal."""
        if self._benchmark is None:
            return
        try:
            mid = bid = ask = 0.0
            if ticker_dlt is not None:
                b = float(getattr(ticker_dlt, "bid", 0) or 0)
                a = float(getattr(ticker_dlt, "ask", 0) or 0)
                if b > 0 and a > 0:
                    mid = (b + a) / 2.0
                    bid = b
                    ask = a
                else:
                    mid = float(getattr(ticker_dlt, "mark_price", 0)
                                or getattr(ticker_dlt, "last", 0) or 0)
            self._benchmark.capture({
                "symbol": self._sym,
                "snapshot_ts_ms": _now_ms(),
                "mid": mid, "bid": bid, "ask": ask,
                "final_score": score.final_score,
                "raw_score": score.raw_score,
                "decision": score.decision.name,
                "bias": score.bias,
                "data_quality": dq,
                "deribit_fresh": (chain_st == DataStatus.VALID),
                "delta_fresh": bool(ticker_dlt is not None and ticker_dlt.freshness.is_fresh),
                "kill_active": self._kill.is_active,
                "kill_reason": self._kill.reason_detail,
                "component_dealer": score.component_dealer_positioning,
                "component_cvd": score.component_spot_perp_cvd,
                "component_options_flow": score.component_options_flow,
                "component_oi_funding": score.component_oi_funding,
                "component_liquidity": score.component_liquidity_liq,
                "component_structure": score.component_market_structure,
                "component_order_flow": score.component_order_flow,
                "component_vanna_charm": score.component_vanna_charm,
                "component_xex": score.component_cross_exchange,
                "component_footprint": score.component_footprint,
                "source_gex": inp.component_status.get("gex", ""),
                "source_cvd": inp.component_status.get("cvd", ""),
                "source_options_flow": inp.component_status.get("options_flow", ""),
                "source_oi_funding": inp.component_status.get("oi_funding", ""),
                "source_liquidity": inp.component_status.get("liquidity", ""),
                "source_structure": inp.component_status.get("market_structure", ""),
                "source_order_flow": inp.component_status.get("order_flow", ""),
                "source_footprint": inp.component_status.get("footprint", ""),
                "source_liquidation": inp.component_status.get("liquidation", ""),
            })
        except Exception as exc:
            logger.debug("benchmark capture skipped: %s", exc)

    async def _submit_option_trade(
        self,
        score,
        inp,
        route_reason: str,
        cand=None,
        plan=None,
    ) -> None:
        """PAPER options overlay. Independent of the frozen futures path."""
        if cand is None or plan is None:
            currency = self._cfg.options_currency
            chain, chain_st = self._deribit.get_options_chain(currency)
            cand, plan, why = self._options.evaluate(
                bias=score.bias,
                chain=chain,
                chain_status=chain_st,
                conviction_score=score.final_score,
                liquidity_score=inp.liquidity_score,
                skip_max_positions=True,
            )
            if cand is None or plan is None or why != "OK":
                self._log_signal(
                    score, inp, "NO_TRADE",
                    f"OPTIONS_REJECT:{why} ({route_reason})",
                )
                return
        fill = self._options.enter(
            cand, plan, score.bias, conviction_score=score.final_score,
        )
        if fill is None:
            self._log_signal(score, inp, "NO_TRADE", "OPTIONS_PAPER_FILL_FAILED")
            return
        self._log_signal(
            score, inp, "TRADE",
            f"OPTIONS_PAPER {cand.right} {cand.instrument} {route_reason}",
            entry=plan.fill_px_usd,
            stop=plan.stop_px_usd,
            target=plan.target_px_usd,
            risk_usd=plan.one_r_usd,
            size=float(plan.quantity),
            spread_pct=cand.spread_pct,
        )

    async def _build_and_submit_trade(
        self,
        score : InstitutionalScore,
        inp   : ScoreInputs,
        candidate=None,
    ) -> None:
        """
        Construct a TradeRequest from the current analytics state and
        submit to the ExecutionEngine.

        §4.A: entry/stop prices are derived from Delta market data only.
              Deribit GEX flip is used as a reference level, not a direct trigger.
        """
        asset_sym = self._cfg.perp_symbol_delta

        # Use Delta ticker for entry reference (execution truth)
        ticker_dlt, t_status = self._delta.get_ticker(asset_sym)
        if t_status != DataStatus.VALID or not ticker_dlt:
            self._log_signal(score, inp, "NO_TRADE", "DELTA_TICKER_STALE")
            return

        ob, ob_status = self._delta.get_orderbook(asset_sym)
        if ob_status != DataStatus.VALID or ob is None or not ob.bids or not ob.asks:
            self._log_signal(score, inp, "NO_TRADE", "DELTA_ORDER_BOOK_UNAVAILABLE")
            return
        if ob.spread_pct > self._cfg.max_spread_pct:
            self._log_signal(
                score, inp, "NO_TRADE",
                f"SPREAD={ob.spread_pct:.5f}>{self._cfg.max_spread_pct}",
                spread_pct=ob.spread_pct,
            )
            return

        current_price = ticker_dlt.mark_price or ticker_dlt.last
        if current_price <= 0:
            self._log_signal(score, inp, "NO_TRADE", "DELTA_PRICE_MISSING")
            return

        bias = score.bias
        if bias == "BULLISH":
            side = "buy"
        elif bias == "BEARISH":
            side = "sell"
        else:
            self._log_signal(score, inp, "NO_TRADE", "NEUTRAL_BIAS")
            return

        if side == "buy":
            entry = ticker_dlt.bid or current_price * 0.9998
        else:
            entry = ticker_dlt.ask or current_price * 1.0002

        gex = self._latest_gex
        if gex is None or not gex.gex_valid or not gex.greeks_valid:
            self._log_signal(score, inp, "NO_TRADE", "INVALID_GEX_OR_GREEKS")
            return

        gamma_flip = gex.gamma_flip
        liquidity_level = select_delta_liquidity_level(side, ob, current_price)
        stop, target, atr_proxy = self._risk.compute_live_stop_and_target(
            side=side,
            current_price=current_price,
            entry_price=entry,
            gamma_flip=gamma_flip,
            liquidity_level=liquidity_level,
        )
        risk_dist = abs(entry - stop)
        if risk_dist <= 0:
            self._log_signal(score, inp, "NO_TRADE", "ZERO_STOP_DISTANCE", entry=entry, stop=stop)
            return

        # Conservative 1R estimate from CURRENT paper equity (not a fixed 25k size).
        expected_profit = (
            self._risk.get_current_equity()
            * self._settings.risk.risk_per_trade_pct / 100.0
        )

        req = TradeRequest(
            symbol              = asset_sym,
            side                = side,
            entry_price         = entry,
            stop_price          = stop,
            target_price        = target,
            expected_profit_usd = expected_profit,
            institutional_score = score.final_score,
            confirmation_score  = inp.cross_exchange_confirmation,
            data_quality_score  = inp.data_quality_score,
            conviction_score    = score.final_score,
            atr_pct             = (atr_proxy / current_price) * 100.0,
            liquidity_score     = inp.liquidity_score,
            regime              = inp.regime,
            size_override       = candidate.size if candidate is not None and candidate.scaled else 0.0,
            instrument_type     = "FUTURES",
        )

        logger.info(
            "[%s] Submitting trade: %s entry=%.2f stop=%.2f target=%.2f score=%.1f",
            self._sym, side, entry, stop, target, score.final_score,
        )

        result = await self._exec.execute(req)
        action = "TRADE" if result.outcome.name not in (
            "GATE_BLOCKED", "SIZE_BLOCKED", "RISK_BLOCKED", "ERROR"
        ) else "NO_TRADE"
        reason = result.block_reason or f"SUBMITTED_{result.outcome.name}"
        size = result.sizing_result.size if result.sizing_result else 0.0
        risk_usd = result.sizing_result.risk_usd if result.sizing_result else 0.0
        self._log_signal(
            score, inp, action, reason,
            entry=entry, stop=stop, target=target,
            risk_usd=risk_usd, size=size, spread_pct=ob.spread_pct,
        )
        if result.outcome.name != "GATE_BLOCKED":
            await self._bus.publish(
                self._bus.make_event(
                    EventType.EXECUTION_EVENT, "delta", self._sym, asset_sym,
                    {
                        "outcome"     : result.outcome.name,
                        "block_reason": result.block_reason,
                        "latency_ms"  : result.latency_ms,
                    },
                )
            )

    # ──────────────────────────────────────────────────────────────────────────
    #  Daily Reset  (Spec §54)
    # ──────────────────────────────────────────────────────────────────────────
    async def _daily_reset_loop(self) -> None:
        while self._running:
            await asyncio.sleep(60.0)
            today = datetime.datetime.utcnow().date()
            if today > self._last_daily_reset:
                self._last_daily_reset = today
                self._risk.reset_daily()
                self._cvd.reset()
                logger.info("[%s] Daily reset at UTC midnight", self._sym)


# ══════════════════════════════════════════════════════════════════════════════
#  Health Monitor  (Spec §42)
# ══════════════════════════════════════════════════════════════════════════════
async def health_monitor_loop(
    deribit    : DeribitAdapter,
    delta      : DeltaAdapter,
    event_bus  : EventBus,
    interval_s : float = 10.0,
) -> None:
    """Emit health events every interval_s."""
    while True:
        try:
            health = {
                "deribit" : deribit.get_health().__dict__,
                "delta"   : delta.get_health().__dict__,
                "bus"     : event_bus.get_health_dict(),
                "ts_ms"   : _now_ms(),
            }
            # Remove non-serialisable sets
            health["deribit"].pop("active_subs", None)
            health["delta"].pop("active_subs", None)

            await event_bus.publish(
                event_bus.make_event(
                    EventType.HEALTH_UPDATE, "system", "system", "system",
                    health, market_type="system",
                )
            )
            logger.info(
                "FEED DIAG delta=%s deribit=%s",
                delta.feed_diagnostics(),
                deribit.feed_diagnostics(),
            )
            logger.debug("Health: deribit=%s delta=%s bus_dl=%d",
                         health["deribit"].get("health_score"),
                         health["delta"].get("health_score"),
                         event_bus.health.dead_letters)
        except Exception as exc:
            logger.error("Health monitor error: %s", exc)
        await asyncio.sleep(interval_s)


# ══════════════════════════════════════════════════════════════════════════════
#  Main System Coordinator
# ══════════════════════════════════════════════════════════════════════════════
class TradingSystem:
    """
    Top-level coordinator: initialises all subsystems, wires them together,
    and manages graceful lifecycle.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._running  = False

        # ── Core event bus ────────────────────────────────────────────────────
        self._bus = EventBus(max_queue_size=5_000)
        set_event_bus(self._bus)

        # ── Exchange adapters ─────────────────────────────────────────────────
        self._deribit = DeribitAdapter(
            credentials  = settings.deribit,
            ws_config    = settings.ws,
            asset_configs= settings.assets,
        )
        self._delta = DeltaAdapter(
            credentials  = settings.delta,
            ws_config    = settings.ws,
            risk_config  = settings.risk,
            cost_config  = settings.cost,
            latency_cfg  = settings.latency,
            asset_configs= settings.assets,
        )

        # ── Risk layer ────────────────────────────────────────────────────────
        self._risk   = RiskManager(risk_cfg=settings.risk, cost_cfg=settings.cost)
        self._kill   = KillSwitch(risk_cfg=settings.risk)

        self._journal = PaperJournal(_ROOT / "datasets")
        self._lifecycle = LifecycleJournal(_ROOT / "datasets")
        restored = self._journal.sum_realized_pnl()
        if restored != 0.0:
            self._risk.load_lifetime_realized(restored)

        # Phase 0 benchmark/label harness — diagnostic-only, never touches orders.
        self._benchmark: Optional[BenchmarkHarness] = None
        if BenchmarkHarness.enabled():
            self._benchmark = BenchmarkHarness(
                _ROOT / "datasets", delta=self._delta, deribit=self._deribit
            )

        # Phase 5 unified raw event store — additive/passive capture only,
        # default OFF (V32_RAW_STORE=1 to enable). Never touches order paths.
        self._raw_capture: Optional[RawCapture] = None
        if RawCapture.enabled():
            self._raw_capture = RawCapture(
                _ROOT / "datasets", delta=self._delta, deribit=self._deribit
            )

        # Phase 6 synchronized feature store — additive, derived from the raw
        # store via an independent read-only connection. Default OFF
        # (V32_FEATURE_STORE=1 to enable). Requires the Phase 5 raw store.
        # Never touches order paths.
        self._feature_capture: Optional[FeatureCapture] = None
        if self._raw_capture is not None and FeatureCapture.enabled():
            self._feature_capture = FeatureCapture(
                _ROOT / "datasets",
                raw_db_path=(_ROOT / "datasets" / "raw_events.sqlite3"),
            )

        # Phase 7 delayed label store — additive, derived from the raw store
        # via an independent read-only connection. Default OFF
        # (V32_LABEL_STORE=1 to enable). Requires the Phase 5 raw store.
        # Never touches order paths.
        self._label_capture: Optional[LabelCapture] = None
        if self._raw_capture is not None and LabelCapture.enabled():
            self._label_capture = LabelCapture(
                _ROOT / "datasets",
                raw_db_path=(_ROOT / "datasets" / "raw_events.sqlite3"),
            )

        # ── Execution engine ─────────────────────────────────────────────────
        # All assets share one execution engine (one Delta account)
        self._exec = ExecutionEngine(
            delta       = self._delta,
            deribit     = self._deribit,
            risk_manager= self._risk,
            asset_cfg   = list(settings.assets.values())[0],  # primary asset
            kill_switch_fn = lambda: self._kill.is_active,
            paper_journal = self._journal,
            lifecycle_journal = self._lifecycle,
        )

        # ── Per-asset pipelines ───────────────────────────────────────────────
        self._pipelines: Dict[str, AssetPipeline] = {}
        for sym, asset_cfg in settings.assets.items():
            if not asset_cfg.enabled:
                continue
            self._pipelines[sym] = AssetPipeline(
                asset_sym  = sym,
                settings   = settings,
                deribit    = self._deribit,
                delta      = self._delta,
                risk_mgr   = self._risk,
                kill_switch= self._kill,
                exec_engine= self._exec,
                event_bus  = self._bus,
                journal    = self._journal,
                benchmark  = self._benchmark,
            )

        self._tasks: List[asyncio.Task] = []
        self._v33_diag: Optional[MicrostructureDiagnostics] = None

    def _shadow_exit_positions(self) -> List[Dict[str, Any]]:
        """Read-only open-position + Delta ticker snapshot for SHADOW exit journal."""
        rows: List[Dict[str, Any]] = []
        for _key, cfg in self._settings.assets.items():
            if not cfg.enabled:
                continue
            symbol = cfg.perp_symbol_delta
            pos = self._risk.get_position(symbol)
            ticker, t_status = self._delta.get_ticker(symbol)
            price_status = "MISSING"
            current_price = None
            if t_status == DataStatus.STALE:
                price_status = "STALE"
            elif t_status == DataStatus.VALID and ticker is not None:
                px = float(getattr(ticker, "last", 0) or 0) or float(
                    getattr(ticker, "mark_price", 0) or 0
                )
                if px > 0:
                    current_price = px
                    price_status = "REAL"
            if pos is None or not pos.is_open:
                rows.append({
                    "symbol": symbol,
                    "side": "FLAT",
                    "price_status": price_status,
                    "current_price": current_price,
                })
                continue
            side = getattr(pos.side, "name", None) or str(pos.side)
            pipe = self._pipelines.get(_key)
            gex = getattr(pipe, "_latest_gex", None) if pipe is not None else None
            gex_valid = bool(gex is not None and getattr(gex, "gex_valid", False))
            gamma_flip = float(getattr(gex, "gamma_flip", 0.0) or 0.0) if gex_valid else None
            liq_score = None
            liq_status = "MISSING"
            liq, liq_st = self._delta.get_liquidity(symbol)
            if liq_st == DataStatus.VALID and liq is not None:
                liq_score = float(getattr(liq, "score", 0) or 0)
                liq_status = "REAL"
            elif liq_st == DataStatus.STALE:
                liq_status = "STALE"
            dq = ""
            if pipe is not None:
                dq = getattr(pipe, "_latest_dq", "") or ""
            rows.append({
                "symbol": symbol,
                "side": side,
                "size": pos.size,
                "entry_price": pos.avg_entry,
                "stop_price": pos.stop_price,
                "target_price": pos.target_price,
                "opened_ms": pos.opened_ms,
                "current_price": current_price,
                "price_status": price_status,
                "gamma_flip": gamma_flip,
                "gex_valid": gex_valid,
                "mae_usd": pos.mae_usd,
                "mfe_usd": pos.mfe_usd,
                "unrealised_pnl": pos.unrealised_pnl,
                "risk_usd": pos.risk_usd,
                "liquidity_score": liq_score,
                "liquidity_status": liq_status,
                "data_quality_status": dq,
            })
        return rows

    def _shadow_location_gex(self, underlying: str) -> Optional[Dict[str, Any]]:
        """Read-only live DealerGEX snapshot for SHADOW location. Never scores."""
        try:
            pipe = self._pipelines.get(str(underlying or "").upper())
            gex = getattr(pipe, "_latest_gex", None) if pipe is not None else None
            if gex is None:
                return None
            return {
                "gamma_flip": getattr(gex, "gamma_flip", 0.0),
                "distance_to_flip": getattr(gex, "distance_to_flip", 0.0),
                "distance_to_flip_pct": getattr(gex, "distance_to_flip_pct", 0.0),
                "net_gex_usd": getattr(gex, "net_gex_usd", 0.0),
                "gex_valid": bool(getattr(gex, "gex_valid", False)),
                "flip_valid": bool(getattr(gex, "flip_valid", False)),
                "flip_method": getattr(gex, "flip_method", ""),
                "regime_hint": getattr(gex, "regime_hint", ""),
                "spot_price": getattr(gex, "spot_price", 0.0),
            }
        except Exception as exc:
            logger.warning("V3.3 shadow_location gex callback failed und=%s: %s", underlying, exc)
            return None

    def _shadow_regime_cvd(self, underlying: str) -> Optional[Dict[str, Any]]:
        """Read-only live CVD snapshot for SHADOW regime compose. Never scores."""
        try:
            pipe = self._pipelines.get(str(underlying or "").upper())
            cvd = getattr(pipe, "_latest_cvd", None) if pipe is not None else None
            if cvd is None:
                return None
            return {
                "cvd_score": getattr(cvd, "cvd_score", None),
                "delta_perp_cvd": getattr(cvd, "delta_perp_cvd", None),
                "delta_spot_cvd": getattr(cvd, "delta_spot_cvd", None),
                "composite_cvd": getattr(cvd, "composite_cvd", None),
                "delta_perp_fresh": bool(getattr(cvd, "delta_perp_fresh", False)),
                "delta_spot_fresh": bool(getattr(cvd, "delta_spot_fresh", False)),
                "deribit_fresh": bool(getattr(cvd, "deribit_fresh", False)),
            }
        except Exception as exc:
            logger.warning("V3.3 shadow_regime cvd callback failed und=%s: %s", underlying, exc)
            return None

    # ──────────────────────────────────────────────────────────────────────────
    #  Startup
    # ──────────────────────────────────────────────────────────────────────────
    async def start(self) -> None:
        mode = self._settings.execution_mode
        print_mode_banner(mode)
        if emergency_kill_active():
            raise ExecutionModeError(
                "EMERGENCY KILL is active — refusing to start trading loops"
            )
        if mode is ExecutionMode.LIVE:
            logger.critical(
                "LIVE MODE: real Delta production orders will be sent if gates pass"
            )
        if mode is ExecutionMode.PAPER and not paper_start_requested():
            raise ExecutionModeError(
                "PAPER loops not started. After Phase 10 validation, set "
                "V32_PAPER_START=1 and run python main_async.py. LIVE remains blocked."
            )

        logger.info("=" * 60)
        logger.info("V3.2 Institutional Crypto Trading System — STARTING")
        logger.info("Execution mode: %s", mode.value)
        logger.info("Assets: %s", list(self._pipelines.keys()))
        logger.info("Capital: $%.0f | Risk: %.2f%%",
                    self._settings.risk.capital_usd,
                    self._settings.risk.risk_per_trade_pct)
        logger.info("=" * 60)

        self._running = True

        # Phase 5: start the raw event store BEFORE adapters stream so the
        # first market event is captured. Additive/passive only.
        if self._raw_capture is not None:
            self._raw_capture.register_callbacks(self._delta, self._deribit)
            await self._raw_capture.start()
            logger.info("V32_RAW_STORE enabled db=%s", self._raw_capture.db_path)

        # Phase 6: start the feature store AFTER the raw store so the raw DB
        # exists and the writer is live. Independent read-only tail.
        if self._feature_capture is not None:
            await self._feature_capture.start()
            logger.info("V32_FEATURE_STORE enabled db=%s", self._feature_capture.db_path)

        # Phase 7: start the label store AFTER the raw store (and alongside
        # the feature store). Independent read-only tail.
        if self._label_capture is not None:
            await self._label_capture.start()
            logger.info("V32_LABEL_STORE enabled db=%s", self._label_capture.db_path)

        # Connect adapters (starts all WS streams)
        logger.info("Connecting Deribit adapter (intelligence)...")
        await self._deribit.connect()

        logger.info("Connecting Delta adapter (execution)...")
        await self._delta.connect()

        # Wait for initial data to populate (~2 s)
        logger.info("Waiting for initial market data to populate...")
        await asyncio.sleep(2.0)

        # Start execution engine
        await self._exec.start()

        # Start per-asset signal pipelines
        for sym, pipeline in self._pipelines.items():
            await pipeline.start()

        # Start health monitor
        self._tasks.append(asyncio.create_task(
            health_monitor_loop(self._deribit, self._delta, self._bus),
            name="health_monitor",
        ))

        # Start market-state heartbeat (console decluttering)
        self._tasks.append(asyncio.create_task(
            self._heartbeat_loop(), name="heartbeat",
        ))

        if MicrostructureDiagnostics.enabled():
            self._v33_diag = MicrostructureDiagnostics(
                datasets_dir=_ROOT / "datasets",
                delta=self._delta,
                deribit=self._deribit,
                testnet=bool(self._settings.delta.testnet),
                feature_latest=(
                    self._feature_capture.latest_snapshots
                    if self._feature_capture is not None
                    else None
                ),
                positions_latest=self._shadow_exit_positions,
                gex_latest=self._shadow_location_gex,
                cvd_latest=self._shadow_regime_cvd,
            )
            self._delta.on_trade(self._v33_diag.on_delta_trade)
            self._deribit.on_trade(self._v33_diag.on_deribit_trade)
            await self._v33_diag.start()
        else:
            logger.info("V3.3 diagnostics disabled (V33_DIAGNOSTICS=0)")

        if self._benchmark is not None:
            self._delta.on_trade(self._benchmark.on_delta_trade)
            self._deribit.on_trade(self._benchmark.on_deribit_trade)
            if self._v33_diag is not None:
                self._benchmark.attach_shadow(self._v33_diag)
            await self._benchmark.start()

        logger.info("V3.2 System is RUNNING — monitoring %d asset(s)", len(self._pipelines))

    async def _heartbeat_loop(self) -> None:
        """Single-line market-state heartbeat per asset (~10 s) plus ASCII cards
        on position-exit / stop-update / circuit transitions. Console-only
        presentation; never mutates trading state."""
        prev_pos: Dict[str, str] = {}
        prev_stop: Dict[str, float] = {}
        prev_circuit = False
        while self._running:
            await asyncio.sleep(10.0)
            try:
                shadow = "INIT"
                if self._v33_diag is not None:
                    shadow = str(
                        (self._v33_diag.last_shadow or {}).get("state") or "INIT"
                    )
                for sym, pipe in self._pipelines.items():
                    snap = pipe.heartbeat_snapshot()
                    console_log.info(
                        "[%s] %s | Mid: $%.2f | Score: %.1f (%s) | CVD: %.0f | "
                        "NetGEX: %.0f | GammaFlip: %.2f | DQ: %.1f%% | "
                        "Shadow: %s | Pos: %s",
                        self._settings.execution_mode.value,
                        snap["symbol"], snap["mid"], snap["score"], snap["bias"],
                        snap["cvd"], snap["net_gex"], snap["gamma_flip"],
                        snap["dq"], shadow, snap["pos_state"],
                    )
                    prev = prev_pos.get(sym)
                    if prev and prev != "FLAT" and snap["pos_state"] == "FLAT":
                        _emit_card("TRADE EXIT", [
                            f"Symbol: {sym}",
                            f"Prior position: {prev}  ->  FLAT",
                        ])
                    prev_s = prev_stop.get(sym)
                    if snap["stop_price"] > 0 and prev_s and prev_s > 0 \
                            and abs(snap["stop_price"] - prev_s) > 1e-9:
                        _emit_card("STOP RATCHET / TRAIL UPDATE", [
                            f"Symbol: {sym}",
                            f"Stop: {prev_s:.2f}  ->  {snap['stop_price']:.2f}",
                        ])
                    prev_pos[sym] = snap["pos_state"]
                    prev_stop[sym] = snap["stop_price"]

                diag = self._deribit.feed_diagnostics()
                circuit = bool(diag.get("circuit_open"))
                if circuit and not prev_circuit:
                    _emit_card("CIRCUIT ACTION", ["Deribit circuit breaker OPEN"])
                elif prev_circuit and not circuit:
                    _emit_card("CIRCUIT ACTION", ["Deribit circuit breaker CLOSED"])
                prev_circuit = circuit
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Heartbeat loop error: %s", exc)

    # ──────────────────────────────────────────────────────────────────────────
    #  Graceful Shutdown
    # ──────────────────────────────────────────────────────────────────────────
    async def shutdown(self, reason: str = "SIGINT") -> None:
        if not self._running:
            return
        self._running = False
        logger.info("Graceful shutdown initiated — reason=%s", reason)

        # Activate kill switch to block any in-flight order attempts
        self._kill.trigger_manual(f"Shutdown: {reason}")

        # Cancel all open orders and close positions
        for pipeline in self._pipelines.values():
            pipeline._options.close_all(OptionExitReason.SHUTDOWN)
        await self._exec.close_all_positions(reason)

        # Stop pipelines
        for pipeline in self._pipelines.values():
            await pipeline.shutdown()

        # Stop execution engine
        await self._exec.shutdown()

        if self._v33_diag is not None:
            await self._v33_diag.shutdown()
            self._v33_diag = None

        if self._benchmark is not None:
            await self._benchmark.shutdown()
            self._benchmark = None

        # Cancel background tasks
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

        # Disconnect adapters
        await self._deribit.shutdown()
        await self._delta.shutdown()

        if self._feature_capture is not None:
            await self._feature_capture.shutdown()
            self._feature_capture = None

        if self._label_capture is not None:
            await self._label_capture.shutdown()
            self._label_capture = None

        if self._raw_capture is not None:
            await self._raw_capture.shutdown()
            self._raw_capture = None

        if not self._lifecycle.close(timeout_s=15.0):
            logger.warning(
                "Lifecycle journal did not drain cleanly; queue_drops=%d sqlite_drops=%d shutdown_drops=%d",
                self._lifecycle.queue_full_drops,
                self._lifecycle.sqlite_error_drops,
                self._lifecycle.shutdown_drops,
            )

        logger.info("V3.2 System STOPPED cleanly")

    # ──────────────────────────────────────────────────────────────────────────
    #  Run — blocks until shutdown signal
    # ──────────────────────────────────────────────────────────────────────────
    async def run(self) -> None:
        await self.start()
        try:
            # Block until cancelled (SIGINT / SIGTERM triggers cancellation)
            while self._running:
                await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            pass
        finally:
            await self.shutdown("CancelledError")


# ══════════════════════════════════════════════════════════════════════════════
#  Entry Point
# ══════════════════════════════════════════════════════════════════════════════
def _install_signal_handlers(system: TradingSystem, loop: asyncio.AbstractEventLoop) -> None:
    """Install SIGINT / SIGTERM handlers for graceful shutdown."""
    def _handle_signal(sig_name: str) -> None:
        logger.info("Received %s — scheduling graceful shutdown", sig_name)
        loop.create_task(system.shutdown(sig_name))

    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, lambda s=sig.name: _handle_signal(s))
    else:
        # Windows: KeyboardInterrupt is the primary mechanism
        pass


async def _async_main() -> None:
    settings = load_settings()
    setup_logging(level=settings.log_level, log_file=settings.log_file)

    system = TradingSystem(settings)
    loop   = asyncio.get_event_loop()
    _install_signal_handlers(system, loop)

    try:
        await system.run()
    except KeyboardInterrupt:
        await system.shutdown("KeyboardInterrupt")


def main() -> None:
    """Synchronous entry point. Does not auto-enable LIVE."""
    try:
        asyncio.run(_async_main())
    except ExecutionModeError as exc:
        logger.critical("Startup blocked by execution-mode safety: %s", exc)
        print(f"STARTUP BLOCKED: {exc}", flush=True)
        raise SystemExit(2) from exc
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
