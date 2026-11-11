"""
V3.2 Performance Metrics Engine
(Spec §48, §53)

§53 PERFORMANCE METRICS (NET):
  Report only net after fees, slippage, funding. Gross is vanity.

Metrics produced:
  Net P&L, Total Return %, Annualised Return %
  Sharpe Ratio (annualised, daily returns)
  Sortino Ratio (downside deviation only)
  Calmar Ratio  (ann. return / max drawdown)
  Max Drawdown (USD + % + duration)
  Win Rate, Profit Factor, Expectancy
  Avg Win / Avg Loss / Best / Worst trade
  Trade-level CSV export
"""
from __future__ import annotations

import csv
import json
import math
import statistics
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ══════════════════════════════════════════════════════════════════════════════
#  BacktestTrade — single completed trade record
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class BacktestTrade:
    trade_id              : str
    asset                 : str
    side                  : str          # "long" | "short"
    entry_price           : float
    exit_price            : float
    size                  : float        # contracts / base currency
    entry_ts_ms           : float        # Unix ms
    exit_ts_ms            : float        # Unix ms
    exit_reason           : str          # "stop" | "target" | "forced_close" | "eod"

    # Cost breakdown (all USD)
    entry_fee_usd         : float = 0.0
    exit_fee_usd          : float = 0.0
    entry_slippage_usd    : float = 0.0
    exit_slippage_usd     : float = 0.0
    funding_usd           : float = 0.0  # funding paid/received during hold

    # Signal context at entry
    institutional_score   : float = 0.0
    confirmation_score    : float = 0.0
    gex_score             : float = 0.0
    cvd_score             : float = 0.0

    # ── Computed properties ────────────────────────────────────────────────
    @property
    def gross_pnl(self) -> float:
        if self.side == "long":
            return (self.exit_price - self.entry_price) * self.size
        return (self.entry_price - self.exit_price) * self.size

    @property
    def total_cost_usd(self) -> float:
        return (self.entry_fee_usd + self.exit_fee_usd
                + self.entry_slippage_usd + self.exit_slippage_usd
                + abs(self.funding_usd))

    @property
    def net_pnl(self) -> float:
        """§53: Net P&L after ALL costs. This is the only truth."""
        return self.gross_pnl - self.total_cost_usd

    @property
    def hold_time_h(self) -> float:
        return (self.exit_ts_ms - self.entry_ts_ms) / 1_000.0 / 3_600.0

    @property
    def r_multiple(self) -> float:
        """P&L expressed in units of initial stop distance."""
        stop_dist = abs(self.entry_price - self._stop_price) if hasattr(self, "_stop_price") and self._stop_price > 0 else 0.0
        if stop_dist <= 0 or self.size <= 0:
            return 0.0
        risk = stop_dist * self.size
        return self.net_pnl / risk if risk > 0 else 0.0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "trade_id"           : self.trade_id,
            "asset"              : self.asset,
            "side"               : self.side,
            "entry_price"        : round(self.entry_price, 4),
            "exit_price"         : round(self.exit_price, 4),
            "size"               : round(self.size, 6),
            "entry_ts_ms"        : self.entry_ts_ms,
            "exit_ts_ms"         : self.exit_ts_ms,
            "hold_time_h"        : round(self.hold_time_h, 3),
            "exit_reason"        : self.exit_reason,
            "gross_pnl"          : round(self.gross_pnl, 4),
            "net_pnl"            : round(self.net_pnl, 4),
            "entry_fee_usd"      : round(self.entry_fee_usd, 4),
            "exit_fee_usd"       : round(self.exit_fee_usd, 4),
            "entry_slippage_usd" : round(self.entry_slippage_usd, 4),
            "exit_slippage_usd"  : round(self.exit_slippage_usd, 4),
            "funding_usd"        : round(self.funding_usd, 4),
            "total_cost_usd"     : round(self.total_cost_usd, 4),
            "institutional_score": round(self.institutional_score, 2),
            "confirmation_score" : round(self.confirmation_score, 2),
            "gex_score"          : round(self.gex_score, 2),
            "cvd_score"          : round(self.cvd_score, 2),
        }


# ══════════════════════════════════════════════════════════════════════════════
#  PerformanceReport — all computed metrics
# ══════════════════════════════════════════════════════════════════════════════
@dataclass
class PerformanceReport:
    # Metadata
    backtest_days         : int   = 0
    start_capital         : float = 0.0
    end_capital           : float = 0.0
    min_score_threshold   : float = 80.0

    # P&L (§53 — net only)
    gross_pnl             : float = 0.0
    total_fees_usd        : float = 0.0
    total_slippage_usd    : float = 0.0
    total_funding_usd     : float = 0.0
    net_pnl               : float = 0.0

    # Return
    total_return_pct      : float = 0.0
    annualised_return_pct : float = 0.0

    # Trade stats
    total_trades          : int   = 0
    winning_trades        : int   = 0
    losing_trades         : int   = 0
    win_rate              : float = 0.0
    profit_factor         : float = 0.0
    expectancy            : float = 0.0

    avg_win_usd           : float = 0.0
    avg_loss_usd          : float = 0.0
    best_trade_usd        : float = 0.0
    worst_trade_usd       : float = 0.0
    avg_hold_time_h       : float = 0.0

    # Exit breakdown
    exits_stop            : int   = 0
    exits_target          : int   = 0
    exits_forced          : int   = 0

    # Risk-adjusted
    sharpe_ratio          : float = 0.0
    sortino_ratio         : float = 0.0
    calmar_ratio          : float = 0.0

    # Drawdown
    max_drawdown_usd      : float = 0.0
    max_drawdown_pct      : float = 0.0
    max_drawdown_duration : int   = 0    # in trades

    # Equity curve snapshot (10 evenly-spaced points for display)
    equity_snapshots      : List[float] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "backtest_days"         : self.backtest_days,
            "start_capital"         : self.start_capital,
            "end_capital"           : round(self.end_capital, 2),
            "net_pnl"               : round(self.net_pnl, 2),
            "gross_pnl"             : round(self.gross_pnl, 2),
            "total_fees_usd"        : round(self.total_fees_usd, 2),
            "total_slippage_usd"    : round(self.total_slippage_usd, 2),
            "total_funding_usd"     : round(self.total_funding_usd, 2),
            "total_return_pct"      : round(self.total_return_pct, 4),
            "annualised_return_pct" : round(self.annualised_return_pct, 4),
            "total_trades"          : self.total_trades,
            "winning_trades"        : self.winning_trades,
            "losing_trades"         : self.losing_trades,
            "win_rate"              : round(self.win_rate, 4),
            "profit_factor"         : round(self.profit_factor, 4) if not math.isinf(self.profit_factor) else 999.0,
            "expectancy"            : round(self.expectancy, 2),
            "avg_win_usd"           : round(self.avg_win_usd, 2),
            "avg_loss_usd"          : round(self.avg_loss_usd, 2),
            "best_trade_usd"        : round(self.best_trade_usd, 2),
            "worst_trade_usd"       : round(self.worst_trade_usd, 2),
            "avg_hold_time_h"       : round(self.avg_hold_time_h, 3),
            "exits_stop"            : self.exits_stop,
            "exits_target"          : self.exits_target,
            "exits_forced"          : self.exits_forced,
            "sharpe_ratio"          : round(self.sharpe_ratio, 4),
            "sortino_ratio"         : round(self.sortino_ratio, 4),
            "calmar_ratio"          : round(self.calmar_ratio, 4),
            "max_drawdown_usd"      : round(self.max_drawdown_usd, 2),
            "max_drawdown_pct"      : round(self.max_drawdown_pct, 4),
            "max_drawdown_duration" : self.max_drawdown_duration,
            "min_score_threshold"   : self.min_score_threshold,
        }


# ══════════════════════════════════════════════════════════════════════════════
#  Metrics Engine
# ══════════════════════════════════════════════════════════════════════════════
class MetricsEngine:
    """
    Computes all performance metrics from a list of BacktestTrade objects.
    Only net P&L (after fees, slippage, funding) is reported — §53.
    """

    TRADING_DAYS_PER_YEAR = 365

    def __init__(self, risk_free_rate_annual: float = 0.0) -> None:
        self._rfr = risk_free_rate_annual

    # ──────────────────────────────────────────────────────────────────────────
    #  Main compute
    # ──────────────────────────────────────────────────────────────────────────
    def compute(
        self,
        trades         : List[BacktestTrade],
        start_capital  : float = 100_000.0,
        backtest_days  : int   = 90,
        min_score      : float = 80.0,
    ) -> PerformanceReport:
        rep = PerformanceReport(
            start_capital=start_capital,
            backtest_days=backtest_days,
            min_score_threshold=min_score,
            total_trades=len(trades),
        )

        rep.end_capital = start_capital     # populated early so zero-trade reports are correct
        if not trades:
            return rep

        # ── Net P&L breakdown ────────────────────────────────────────────────
        rep.gross_pnl         = sum(t.gross_pnl     for t in trades)
        rep.total_fees_usd    = sum(t.entry_fee_usd + t.exit_fee_usd for t in trades)
        rep.total_slippage_usd = sum(t.entry_slippage_usd + t.exit_slippage_usd for t in trades)
        rep.total_funding_usd  = sum(abs(t.funding_usd) for t in trades)
        rep.net_pnl            = sum(t.net_pnl for t in trades)

        # ── Return ────────────────────────────────────────────────────────────
        rep.end_capital         = start_capital + rep.net_pnl  # override the early-set default
        rep.total_return_pct    = rep.net_pnl / start_capital * 100.0
        years = backtest_days / 365.0
        if years > 0 and rep.end_capital > 0 and start_capital > 0:
            rep.annualised_return_pct = (
                (rep.end_capital / start_capital) ** (1.0 / years) - 1.0
            ) * 100.0

        # ── Win / Loss stats ─────────────────────────────────────────────────
        net_pnls = [t.net_pnl for t in trades]
        wins     = [p for p in net_pnls if p > 0]
        losses   = [p for p in net_pnls if p <= 0]

        rep.winning_trades = len(wins)
        rep.losing_trades  = len(losses)
        rep.win_rate       = len(wins) / len(trades)

        gross_wins   = sum(wins)  if wins   else 0.0
        gross_losses = abs(sum(losses)) if losses else 0.0

        rep.profit_factor = (
            gross_wins / gross_losses if gross_losses > 0
            else (math.inf if gross_wins > 0 else 0.0)
        )

        rep.avg_win_usd   = gross_wins   / len(wins)   if wins   else 0.0
        rep.avg_loss_usd  = gross_losses / len(losses) if losses else 0.0
        loss_rate         = 1.0 - rep.win_rate
        rep.expectancy    = rep.avg_win_usd * rep.win_rate - rep.avg_loss_usd * loss_rate

        rep.best_trade_usd  = max(net_pnls)
        rep.worst_trade_usd = min(net_pnls)
        rep.avg_hold_time_h = sum(t.hold_time_h for t in trades) / len(trades)

        # ── Exit breakdown ────────────────────────────────────────────────────
        rep.exits_stop   = sum(1 for t in trades if t.exit_reason == "stop")
        rep.exits_target = sum(1 for t in trades if t.exit_reason == "target")
        rep.exits_forced = sum(1 for t in trades if t.exit_reason in ("forced_close", "eod"))

        # ── Equity curve ──────────────────────────────────────────────────────
        equity_curve = self._build_equity_curve(trades, start_capital)
        rep.equity_snapshots = self._sample_equity(equity_curve, 10)

        # ── Drawdown ──────────────────────────────────────────────────────────
        rep.max_drawdown_usd, rep.max_drawdown_pct, rep.max_drawdown_duration = \
            self._max_drawdown(equity_curve)

        # ── Daily returns for Sharpe / Sortino ───────────────────────────────
        daily_rets = self._daily_returns(trades, start_capital, backtest_days)
        rep.sharpe_ratio  = self._sharpe(daily_rets)
        rep.sortino_ratio = self._sortino(daily_rets)

        if rep.max_drawdown_pct > 0:
            rep.calmar_ratio = rep.annualised_return_pct / rep.max_drawdown_pct

        return rep

    # ──────────────────────────────────────────────────────────────────────────
    #  Equity curve builders
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _build_equity_curve(
        trades: List[BacktestTrade], start: float
    ) -> List[float]:
        eq = start
        curve = [eq]
        for t in sorted(trades, key=lambda x: x.exit_ts_ms):
            eq += t.net_pnl
            curve.append(eq)
        return curve

    @staticmethod
    def _sample_equity(curve: List[float], n: int) -> List[float]:
        if len(curve) <= n:
            return curve
        step = max(1, len(curve) // n)
        return [curve[i] for i in range(0, len(curve), step)][:n]

    # ──────────────────────────────────────────────────────────────────────────
    #  Drawdown
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _max_drawdown(
        equity: List[float],
    ) -> Tuple[float, float, int]:
        if len(equity) < 2:
            return 0.0, 0.0, 0
        peak      = equity[0]
        peak_idx  = 0
        max_dd    = 0.0
        max_dd_pct = 0.0
        max_dur   = 0

        for i, eq in enumerate(equity):
            if eq > peak:
                peak     = eq
                peak_idx = i
            dd      = peak - eq
            dd_pct  = dd / peak * 100.0 if peak > 0 else 0.0
            dur     = i - peak_idx
            if dd > max_dd:
                max_dd     = dd
                max_dd_pct = dd_pct
            if dur > max_dur:
                max_dur = dur

        return max_dd, max_dd_pct, max_dur

    # ──────────────────────────────────────────────────────────────────────────
    #  Daily returns
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _daily_returns(
        trades: List[BacktestTrade],
        start_capital: float,
        backtest_days: int,
    ) -> List[float]:
        if not trades:
            return [0.0] * backtest_days
        t0 = min(t.exit_ts_ms for t in trades)
        day_pnl: Dict[int, float] = {}
        for t in trades:
            d = int((t.exit_ts_ms - t0) / 86_400_000)
            day_pnl[d] = day_pnl.get(d, 0.0) + t.net_pnl

        rets = []
        eq   = start_capital
        for d in range(backtest_days):
            pnl = day_pnl.get(d, 0.0)
            rets.append(pnl / eq if eq > 0 else 0.0)
            eq += pnl
        return rets

    # ──────────────────────────────────────────────────────────────────────────
    #  Sharpe / Sortino
    # ──────────────────────────────────────────────────────────────────────────
    def _sharpe(self, rets: List[float]) -> float:
        if len(rets) < 2:
            return 0.0
        rfr_d   = self._rfr / self.TRADING_DAYS_PER_YEAR
        excess  = [r - rfr_d for r in rets]
        mu      = sum(excess) / len(excess)
        try:
            std = statistics.stdev(excess)
        except statistics.StatisticsError:
            return 0.0
        if std < 1e-12:
            return 0.0
        return (mu / std) * math.sqrt(self.TRADING_DAYS_PER_YEAR)

    def _sortino(self, rets: List[float]) -> float:
        if len(rets) < 2:
            return 0.0
        rfr_d    = self._rfr / self.TRADING_DAYS_PER_YEAR
        excess   = [r - rfr_d for r in rets]
        mu       = sum(excess) / len(excess)
        downside = [r for r in excess if r < 0]
        if not downside:
            return math.inf if mu > 0 else 0.0
        dd_var = sum(r * r for r in downside) / len(downside)
        dd_std = math.sqrt(dd_var)
        if dd_std < 1e-12:
            return 0.0
        return (mu / dd_std) * math.sqrt(self.TRADING_DAYS_PER_YEAR)

    # ──────────────────────────────────────────────────────────────────────────
    #  Report printing
    # ──────────────────────────────────────────────────────────────────────────
    def print_report(self, rep: PerformanceReport) -> None:
        W = 62
        div = "=" * W
        thin = "-" * W

        def row(label: str, value: str) -> None:
            print(f"  {label:<28} {value}")

        print(f"\n{div}")
        print(f"  V3.2 BACKTEST PERFORMANCE REPORT  —  {rep.backtest_days}d")
        print(div)
        row("Start Capital",        f"${rep.start_capital:>14,.2f}")
        row("End Capital",          f"${rep.end_capital:>14,.2f}")
        row("Net P&L",              f"${rep.net_pnl:>+14,.2f}")
        row("Total Return",         f"{rep.total_return_pct:>+14.2f}%")
        row("Annualised Return",    f"{rep.annualised_return_pct:>+14.2f}%")
        print(thin)

        print("  TRADE STATISTICS")
        row("Total Trades",         f"{rep.total_trades:>15d}")
        row("Win / Loss",           f"    {rep.winning_trades}W / {rep.losing_trades}L    ({rep.win_rate*100:.1f}%)")
        row("Profit Factor",        f"{rep.profit_factor:>15.3f}")
        row("Expectancy (net)",     f"${rep.expectancy:>+13,.2f}")
        row("Avg Win",              f"${rep.avg_win_usd:>+14,.2f}")
        row("Avg Loss",             f"${rep.avg_loss_usd:>-14,.2f}")
        row("Best Trade",           f"${rep.best_trade_usd:>+14,.2f}")
        row("Worst Trade",          f"${rep.worst_trade_usd:>+14,.2f}")
        row("Avg Hold Time",        f"{rep.avg_hold_time_h:>13.1f}h")
        row("Exits: Stop/Target/Forced", f"  {rep.exits_stop} / {rep.exits_target} / {rep.exits_forced}")
        print(thin)

        print("  RISK-ADJUSTED METRICS")
        row("Sharpe Ratio",         f"{rep.sharpe_ratio:>15.4f}")
        row("Sortino Ratio",        f"{rep.sortino_ratio:>15.4f}")
        row("Calmar Ratio",         f"{rep.calmar_ratio:>15.4f}")
        row("Max Drawdown",         f"${rep.max_drawdown_usd:>13,.2f}  ({rep.max_drawdown_pct:.2f}%)")
        row("Max DD Duration",      f"{rep.max_drawdown_duration:>12d} trades")
        print(thin)

        print("  COST BREAKDOWN  (§53 — Net only matters)")
        row("Gross P&L",            f"${rep.gross_pnl:>+14,.2f}")
        row("Fees paid",            f"${rep.total_fees_usd:>-14,.2f}")
        row("Slippage paid",        f"${rep.total_slippage_usd:>-14,.2f}")
        row("Funding paid",         f"${rep.total_funding_usd:>-14,.2f}")
        row("Net P&L (truth)",      f"${rep.net_pnl:>+14,.2f}")
        print(thin)

        if rep.equity_snapshots:
            pts = "  ".join(f"${e:,.0f}" for e in rep.equity_snapshots)
            print(f"  Equity Curve (sampled): {pts}")
            print(thin)

        grade = self._grade(rep)
        print(f"  STRATEGY GRADE : {grade}")
        print(f"{div}\n")

    @staticmethod
    def _grade(r: PerformanceReport) -> str:
        if r.sharpe_ratio >= 2.0 and r.win_rate >= 0.55 and r.max_drawdown_pct < 5.0:
            return "A+  Excellent"
        if r.sharpe_ratio >= 1.5 and r.win_rate >= 0.50 and r.max_drawdown_pct < 10.0:
            return "A   Very Good"
        if r.sharpe_ratio >= 1.0 and r.profit_factor >= 1.5:
            return "B   Good"
        if r.sharpe_ratio >= 0.5 and r.profit_factor >= 1.2:
            return "C   Acceptable"
        if r.net_pnl > 0:
            return "D   Marginal — needs optimisation"
        return "F   Losing — do NOT trade live"

    # ──────────────────────────────────────────────────────────────────────────
    #  Export helpers
    # ──────────────────────────────────────────────────────────────────────────
    @staticmethod
    def export_trades_csv(trades: List[BacktestTrade], path: Path) -> None:
        """Write trade-level detail to a CSV file."""
        if not trades:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(trades[0].as_dict().keys()))
            writer.writeheader()
            for t in sorted(trades, key=lambda x: x.entry_ts_ms):
                writer.writerow(t.as_dict())

    @staticmethod
    def export_report_json(rep: PerformanceReport, path: Path) -> None:
        """Write summary metrics to JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(rep.to_dict(), fh, indent=2)
