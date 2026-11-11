"""
V3.3 microstructure diagnostic coordinator.

Parallel to V3.2 PAPER. Never places orders, never calls the scorer,
never touches the kill switch or risk manager.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from adapters.delta_ws_marketdata import DeltaOfficialMarketData
from diagnostics.journal import DiagnosticJournal
from diagnostics.l2_depth import L2Depth
from diagnostics.lead_lag import LeadLag
from diagnostics.shadow_challenger import observe_snapshots
from diagnostics.shadow_exit import observe_exits
from diagnostics.shadow_location import ShadowLocation, observe_location
from diagnostics.shadow_session import ShadowSession, observe_session
from diagnostics.shadow_day_pattern import ShadowDayPattern, observe_day_pattern
from diagnostics.shadow_move import ShadowMove, observe_move
from diagnostics.shadow_sequence import ShadowSequence, observe_sequence
from diagnostics.shadow_regime import ShadowRegime, observe_regime
from diagnostics.shadow_pattern_memory import ShadowPatternMemory, observe_pattern_memory
from diagnostics.shadow_signal import ShadowSignal
from diagnostics.tape_velocity import TapeVelocity
from diagnostics.types import (
    DEFAULT_LARGE_PRINT_USD,
    SNAPSHOT_INTERVAL_S,
    env_flag,
    env_float,
    now_ms,
)

logger = logging.getLogger(__name__)


class MicrostructureDiagnostics:
    def __init__(
        self,
        *,
        datasets_dir: Path,
        delta: Any = None,
        deribit: Any = None,
        large_print_usd: Optional[float] = None,
        testnet: bool = False,
        clock: Optional[Callable[[], float]] = None,
        feature_latest: Optional[Callable[[str], Dict[str, Any]]] = None,
        positions_latest: Optional[Callable[[], Any]] = None,
        gex_latest: Optional[Callable[[str], Any]] = None,
        cvd_latest: Optional[Callable[[str], Any]] = None,
    ) -> None:
        self._delta = delta
        self._deribit = deribit
        self._clock = clock
        self._feature_latest = feature_latest
        self._positions_latest = positions_latest
        self._gex_latest = gex_latest
        self._cvd_latest = cvd_latest
        self._running = False
        self._tasks: list = []
        self.tape = TapeVelocity(
            large_print_usd=float(
                large_print_usd
                if large_print_usd is not None
                else env_float("V33_LARGE_PRINT_USD", DEFAULT_LARGE_PRINT_USD)
            ),
            clock=clock,
        )
        self.l2 = L2Depth(clock=clock)
        self.lead = LeadLag(clock=clock)
        self.shadow = ShadowSignal(clock=clock)
        self.location = ShadowLocation(datasets_dir, clock=clock)
        self.session = ShadowSession(datasets_dir, clock=clock)
        self.day_pattern = ShadowDayPattern(datasets_dir, clock=clock)
        self.move = ShadowMove(datasets_dir, clock=clock)
        self.sequence = ShadowSequence(datasets_dir, clock=clock)
        self.regime = ShadowRegime(clock=clock)
        self.pattern_memory = ShadowPatternMemory(datasets_dir, clock=clock)
        self.journal = DiagnosticJournal(datasets_dir)
        self._l2_md = DeltaOfficialMarketData(
            ["BTCUSD"],
            testnet=testnet,
            on_book=self._on_isolated_l2,
            subscribe_channels=["ob_l2"],
            enable_bbo_watchdog=False,
            enable_l2_watchdog=True,
        )
        self.last_tape: Dict[str, Any] = {}
        self.last_l2: Dict[str, Any] = {}
        self.last_lead: Dict[str, Any] = {}
        self.last_shadow: Dict[str, Any] = {}
        self.last_challenger: Dict[str, Any] = {}
        self.last_exit: list = []
        self.last_location: list = []
        self.last_session: list = []
        self.last_day_pattern: list = []
        self.last_move: list = []
        self.last_sequence: list = []
        self.last_regime: list = []
        self.last_pattern_memory: list = []
        self.n_snapshots = 0
        self._location_symbols = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}

    @staticmethod
    def enabled() -> bool:
        return env_flag("V33_DIAGNOSTICS", True)

    def _on_isolated_l2(self, symbol: str, parsed: Dict[str, Any]) -> None:
        payload = dict(parsed)
        payload["symbol"] = symbol
        self.l2.ingest_book(payload)

    async def on_delta_trade(self, trade: Any) -> None:
        self.tape.ingest(trade, "delta")

    async def on_deribit_trade(self, trade: Any) -> None:
        self.tape.ingest(trade, "deribit")

    @staticmethod
    def _mid_from_ticker(ticker: Any) -> float:
        bid = float(getattr(ticker, "bid", 0) or 0)
        ask = float(getattr(ticker, "ask", 0) or 0)
        if bid > 0 and ask > 0:
            return (bid + ask) / 2.0
        return float(
            getattr(ticker, "mark_price", 0)
            or getattr(ticker, "index_price", 0)
            or 0
        )

    def _delta_mid_status(self, symbol: str) -> tuple:
        if self._delta is None:
            return None, "MISSING"
        ticker = None
        st = None
        try:
            ticker, st = self._delta.get_ticker(symbol)
            if ticker is None and symbol.endswith("USDT"):
                ticker, st = self._delta.get_ticker(symbol[:-1])
        except Exception as exc:
            logger.warning("V3.3 shadow_location ticker failed symbol=%s: %s", symbol, exc)
            return None, "MISSING"
        name = getattr(st, "name", None) or str(st or "MISSING")
        mid = self._mid_from_ticker(ticker) if ticker is not None else 0.0
        if name == "STALE":
            return (mid if mid > 0 else None), "STALE"
        if name != "VALID" or mid <= 0:
            return None, "MISSING"
        return mid, "REAL"

    def _liquidity_map(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Read-only Delta liquidity snapshot. Raw fields only; no new bins."""
        if self._delta is None or not hasattr(self._delta, "get_liquidity"):
            return None
        try:
            liq, st = self._delta.get_liquidity(symbol)
            if liq is None and symbol.endswith("USDT"):
                liq, st = self._delta.get_liquidity(symbol[:-1])
        except Exception as exc:
            logger.warning("V3.3 shadow_regime liquidity failed symbol=%s: %s", symbol, exc)
            return None
        name = getattr(st, "name", None) or str(st or "MISSING")
        if name == "VALID":
            status = "REAL"
        elif name == "STALE":
            status = "STALE"
        else:
            status = "MISSING"
        if liq is None:
            return {"status": status}
        return {
            "status": status,
            "spread_pct": getattr(liq, "spread_pct", ""),
            "depth_05_usd": getattr(liq, "depth_05_usd", ""),
            "depth_10_usd": getattr(liq, "depth_10_usd", ""),
            "depth_20_usd": getattr(liq, "depth_20_usd", ""),
            "slip_10k_bps": getattr(liq, "slip_10k_bps", ""),
            "slip_50k_bps": getattr(liq, "slip_50k_bps", ""),
            "slip_100k_bps": getattr(liq, "slip_100k_bps", ""),
            "ob_imbalance": getattr(liq, "ob_imbalance", ""),
            "score": getattr(liq, "score", ""),
        }

    def poll_l1_mids(self) -> None:
        if self._delta is not None:
            ticker, _st = self._delta.get_ticker("BTCUSDT")
            if ticker is None:
                ticker, _st = self._delta.get_ticker("BTCUSD")
            if ticker is not None:
                mid = self._mid_from_ticker(ticker)
                ts_tick = float(getattr(ticker, "ts_ms", 0) or 0)
                if mid > 0:
                    self.lead.ingest_delta_mid(mid, ts_tick or None)
        if self._deribit is not None:
            ticker, _st = self._deribit.get_ticker("BTC-PERPETUAL")
            if ticker is not None:
                mid = self._mid_from_ticker(ticker)
                ts_tick = float(getattr(ticker, "ts_ms", 0) or 0)
                if mid > 0:
                    self.lead.ingest_deribit_mid(mid, ts_tick or None)

    def snapshot_and_journal(self) -> Dict[str, Any]:
        ts = now_ms(self._clock)
        self.poll_l1_mids()
        tape = self.tape.snapshot(ts)
        l2 = self.l2.snapshot(ts)
        lead = self.lead.snapshot(ts)
        shadow = self.shadow.evaluate(tape, l2, lead, ts)
        self.journal.write_tape(tape)
        self.journal.write_l2(l2)
        self.journal.write_lead(lead)
        self.journal.write_shadow(shadow)
        challenger_btc: Dict[str, Any] = {}
        for und in ("BTC", "ETH"):
            snaps: Dict[str, Any] = {}
            if self._feature_latest is not None:
                try:
                    snaps = dict(self._feature_latest(und) or {})
                except Exception as exc:
                    logger.warning("V3.3 challenger feature_latest failed und=%s: %s", und, exc)
                    snaps = {}
            row = observe_snapshots(snaps, underlying=und, ts_ms=ts)
            self.journal.write_challenger(row)
            if und == "BTC":
                challenger_btc = row
        exit_rows = []
        pos_snaps: list = []
        if self._positions_latest is not None:
            try:
                pos_snaps = list(self._positions_latest() or [])
            except Exception as exc:
                logger.warning("V3.3 shadow_exit positions_latest failed: %s", exc)
                pos_snaps = []
        exit_rows = observe_exits(pos_snaps, ts_ms=ts)
        for erow in exit_rows:
            self.journal.write_exit(erow)
        location_rows = []
        session_rows = []
        day_pattern_rows = []
        move_rows = []
        sequence_rows = []
        regime_rows = []
        memory_rows = []
        for und, symbol in self._location_symbols.items():
            snaps: Dict[str, Any] = {}
            if self._feature_latest is not None:
                try:
                    snaps = dict(self._feature_latest(und) or {})
                except Exception as exc:
                    logger.warning(
                        "V3.3 shadow_location feature_latest failed und=%s: %s",
                        und, exc,
                    )
                    snaps = {}
            gex = None
            if self._gex_latest is not None:
                try:
                    gex = self._gex_latest(und)
                except Exception as exc:
                    logger.warning(
                        "V3.3 shadow_location gex_latest failed und=%s: %s",
                        und, exc,
                    )
                    gex = None
            mid, mid_status = self._delta_mid_status(symbol)
            loc_row: Dict[str, Any] = {}
            drow: Dict[str, Any] = {}
            srows: list = []
            mrow: Dict[str, Any] = {}
            try:
                loc_row = observe_location(
                    self.location,
                    underlying=und,
                    symbol=symbol,
                    mid=mid,
                    mid_status=mid_status,
                    ts_ms=ts,
                    gex=gex,
                    feature_snaps=snaps,
                )
                self.journal.write_location(loc_row)
                location_rows.append(loc_row)
            except Exception as exc:
                logger.warning("V3.3 shadow_location loop failed und=%s: %s", und, exc)
            try:
                srows = observe_session(
                    self.session,
                    underlying=und,
                    symbol=symbol,
                    mid=mid,
                    mid_status=mid_status,
                    ts_ms=ts,
                    gex=gex,
                    feature_snaps=snaps,
                    location_row=loc_row or None,
                )
                for srow in srows:
                    self.journal.write_session(srow)
                    session_rows.append(srow)
            except Exception as exc:
                logger.warning("V3.3 shadow_session loop failed und=%s: %s", und, exc)
                srows = []
            try:
                drow = observe_day_pattern(
                    self.day_pattern,
                    underlying=und,
                    symbol=symbol,
                    ts_ms=ts,
                    location_row=loc_row or None,
                    session_rows=srows,
                )
                self.journal.write_day_pattern(drow)
                day_pattern_rows.append(drow)
            except Exception as exc:
                logger.warning("V3.3 shadow_day_pattern loop failed und=%s: %s", und, exc)
                drow = {}
            try:
                mrow = observe_move(
                    self.move,
                    underlying=und,
                    symbol=symbol,
                    mid=mid,
                    mid_status=mid_status,
                    ts_ms=ts,
                    location_row=loc_row or None,
                    session_rows=srows,
                    day_pattern_row=drow or None,
                    feature_snaps=snaps,
                    gex=gex,
                )
                self.journal.write_move(mrow)
                move_rows.append(mrow)
            except Exception as exc:
                logger.warning("V3.3 shadow_move loop failed und=%s: %s", und, exc)
                mrow = {}
            try:
                if mrow:
                    qrow = observe_sequence(
                        self.sequence,
                        move_row=mrow,
                        ts_ms=ts,
                        underlying=und,
                    )
                    if qrow.get("emit"):
                        self.journal.write_sequence(qrow)
                        sequence_rows.append(qrow)
                        try:
                            mem = observe_pattern_memory(
                                self.pattern_memory,
                                sequence_row=qrow,
                                ts_ms=ts,
                                underlying=und,
                            )
                            if mem.get("emit"):
                                self.journal.write_pattern_memory(mem)
                                memory_rows.append(mem)
                        except Exception as exc:
                            logger.warning(
                                "V3.3 shadow_pattern_memory loop failed und=%s: %s",
                                und, exc,
                            )
            except Exception as exc:
                logger.warning("V3.3 shadow_sequence loop failed und=%s: %s", und, exc)
            try:
                cvd = None
                if self._cvd_latest is not None:
                    try:
                        cvd = self._cvd_latest(und)
                    except Exception as exc:
                        logger.warning(
                            "V3.3 shadow_regime cvd_latest failed und=%s: %s",
                            und, exc,
                        )
                        cvd = None
                rrow = observe_regime(
                    self.regime,
                    underlying=und,
                    symbol=symbol,
                    ts_ms=ts,
                    location_row=loc_row or None,
                    session_rows=srows,
                    move_row=mrow or None,
                    lead_row=lead if und == "BTC" else None,
                    shadow_row=shadow if und == "BTC" else None,
                    gex=gex,
                    feature_snaps=snaps,
                    cvd=cvd,
                    liquidity=self._liquidity_map(symbol),
                )
                self.journal.write_regime(rrow)
                regime_rows.append(rrow)
            except Exception as exc:
                logger.warning("V3.3 shadow_regime loop failed und=%s: %s", und, exc)
        self.last_tape, self.last_l2, self.last_lead, self.last_shadow = tape, l2, lead, shadow
        self.last_challenger = challenger_btc
        self.last_exit = exit_rows
        self.last_location = location_rows
        self.last_session = session_rows
        self.last_day_pattern = day_pattern_rows
        self.last_move = move_rows
        self.last_sequence = sequence_rows
        self.last_regime = regime_rows
        self.last_pattern_memory = memory_rows
        self.n_snapshots += 1
        return {
            "tape": tape, "l2": l2, "lead_lag": lead, "shadow": shadow,
            "challenger": challenger_btc,
            "exit": exit_rows,
            "location": location_rows,
            "session": session_rows,
            "day_pattern": day_pattern_rows,
            "move": move_rows,
            "sequence": sequence_rows,
            "regime": regime_rows,
            "pattern_memory": memory_rows,
        }

    async def _loop(self) -> None:
        last_log = 0.0
        while self._running:
            try:
                snap = self.snapshot_and_journal()
                now_s = now_ms(self._clock) / 1000.0
                if now_s - last_log >= 10.0:
                    logger.info(
                        "V3.3 DIAG tape=%s/%s l2=%s lead=%s shadow=%s bull=%.1f bear=%.1f n=%d",
                        snap["tape"].get("status_1s"),
                        snap["tape"].get("signed_notional_1s"),
                        snap["l2"].get("status"),
                        snap["lead_lag"].get("status"),
                        snap["shadow"].get("state"),
                        float(snap["shadow"].get("bull_pressure") or 0),
                        float(snap["shadow"].get("bear_pressure") or 0),
                        self.n_snapshots,
                    )
                    last_log = now_s
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("V3.3 diagnostic loop error: %s", exc)
            await asyncio.sleep(SNAPSHOT_INTERVAL_S)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._tasks.append(asyncio.create_task(self._l2_md.run(), name="v33:btc_ob_l2"))
        self._tasks.append(asyncio.create_task(self._loop(), name="v33:diag_loop"))
        logger.info(
            "V3.3 diagnostics STARTED (no orders). isolated_l2=BTCUSD ob_l2 large_print_usd=%.0f",
            self.tape.large_print_usd,
        )

    async def shutdown(self) -> None:
        self._running = False
        self._l2_md.stop()
        await self._l2_md.close()
        for t in self._tasks:
            t.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        try:
            self.location.persist()
        except Exception as exc:
            logger.warning("V3.3 shadow_location persist on shutdown failed: %s", exc)
        try:
            self.session.persist()
        except Exception as exc:
            logger.warning("V3.3 shadow_session persist on shutdown failed: %s", exc)
        try:
            self.day_pattern.persist()
        except Exception as exc:
            logger.warning("V3.3 shadow_day_pattern persist on shutdown failed: %s", exc)
        try:
            self.move.persist()
        except Exception as exc:
            logger.warning("V3.3 shadow_move persist on shutdown failed: %s", exc)
        try:
            self.sequence.persist()
        except Exception as exc:
            logger.warning("V3.3 shadow_sequence persist on shutdown failed: %s", exc)
        try:
            self.pattern_memory.persist()
        except Exception as exc:
            logger.warning("V3.3 shadow_pattern_memory persist on shutdown failed: %s", exc)
        logger.info(
            "V3.3 diagnostics STOPPED snapshots=%d tape_rows=%d l2_rows=%d lead_rows=%d shadow_rows=%d challenger_rows=%d exit_rows=%d location_rows=%d session_rows=%d day_pattern_rows=%d move_rows=%d sequence_rows=%d regime_rows=%d pattern_memory_rows=%d",
            self.n_snapshots, self.journal.n_tape, self.journal.n_l2, self.journal.n_lead,
            self.journal.n_shadow, self.journal.n_challenger, self.journal.n_exit,
            self.journal.n_location, self.journal.n_session, self.journal.n_day_pattern,
            self.journal.n_move, self.journal.n_sequence, self.journal.n_regime,
            self.journal.n_pattern_memory,
        )
