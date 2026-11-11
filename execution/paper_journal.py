"""
Phase 10 paper observability: signal/trade CSVs, metrics, dashboard.

Does not change scoring or execution gates. Logs every TRADE and NO_TRADE.
"""
from __future__ import annotations

import csv
import datetime
import logging
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

logger = logging.getLogger(__name__)

SIGNAL_FIELDS = [
    "timestamp", "symbol", "spot_price", "deribit_chain_ts", "deribit_chain_age_ms",
    "net_gex", "call_gex", "put_gex", "gamma_flip", "distance_to_flip",
    "distance_to_flip_pct", "vanna", "charm", "gex_regime",
    "gex_valid", "greeks_valid", "flip_valid", "eligible_strikes",
    "cvd_order_flow", "oi_funding", "market_structure", "regime",
    "confirmation", "conflict", "data_quality", "final_score", "raw_score",
    "bias", "decision", "entry_price", "stop", "target", "risk_usd",
    "position_size", "spread_pct", "liquidity_score",
    "component_gex", "component_cvd", "component_options_flow",
    "component_oi_funding", "component_liquidity", "component_structure",
    "component_order_flow", "component_vanna_charm", "component_xex",
    "component_footprint",
    "source_gex", "source_cvd", "source_options_flow", "source_oi_funding",
    "source_liquidity", "source_structure", "source_order_flow",
    "source_footprint", "source_liquidation",
    "paper_position", "signal_action", "reason",
]

PRICE_REFERENCE_FIELDS = [
    "timestamp", "symbol", "delta_execution_price", "deribit_reference_price",
    "delta_bid", "delta_ask", "delta_mark", "delta_last", "delta_status",
]

TRADE_FIELDS = [
    "timestamp", "symbol", "side", "entry_price", "fill_price", "stop", "target",
    "size", "notional_usd", "fee_usd", "outcome", "exit_price", "pnl_usd",
    "r_multiple", "mae_usd", "mfe_usd", "score", "bias", "net_gex", "gamma_flip",
    "reason",
]

METRICS_FIELDS = [
    "timestamp", "equity", "realized_pnl", "unrealized_pnl", "fees",
    "drawdown_pct", "win_rate", "expectancy", "profit_factor", "avg_r",
    "avg_mae_usd", "avg_mfe_usd", "n_trades", "n_wins", "n_signals",
    "n_trade_candidate", "n_no_trade", "open_positions",
]


def _iso(ts_ms: float = 0.0) -> str:
    if ts_ms and ts_ms > 0:
        return datetime.datetime.fromtimestamp(ts_ms / 1000.0, tz=datetime.timezone.utc).isoformat()
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _sum_pnl_column(path: Path, column: str) -> float:
    if not path.exists() or path.stat().st_size <= 0:
        return 0.0
    total = 0.0
    try:
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames or column not in reader.fieldnames:
                return 0.0
            for row in reader:
                raw = row.get(column, "")
                if raw is None or str(raw).strip() == "":
                    continue
                try:
                    total += float(raw)
                except (TypeError, ValueError):
                    continue
    except Exception:
        return 0.0
    return total


class PaperJournal:
    def __init__(self, datasets_dir: Path) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.signals_path = self.root / "PHASE10_GEX_PAPER_SIGNALS.csv"
        self.trades_path = self.root / "PHASE10_GEX_PAPER_TRADES.csv"
        self.metrics_path = self.root / "PHASE10_GEX_PAPER_METRICS.csv"
        self.price_reference_path = self.root / "V33_EXECUTION_REFERENCE_PRICES.csv"
        self.n_signals = 0
        self.n_trade_candidate = 0
        self.n_no_trade = 0
        self._ensure(self.signals_path, SIGNAL_FIELDS)
        self._ensure(self.trades_path, TRADE_FIELDS)
        self._ensure(self.metrics_path, METRICS_FIELDS)
        self._ensure(self.price_reference_path, PRICE_REFERENCE_FIELDS)

    @staticmethod
    def _ensure(path: Path, fields: Iterable[str]) -> None:
        if path.exists() and path.stat().st_size > 0:
            return
        with path.open("w", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=list(fields)).writeheader()

    def _append(self, path: Path, fields: Iterable[str], row: Dict[str, Any]) -> None:
        cols = list(fields)
        clean = {k: row.get(k, "") for k in cols}
        with path.open("a", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore").writerow(clean)

    def log_signal(self, row: Dict[str, Any]) -> None:
        row = dict(row)
        row.setdefault("timestamp", _iso())
        self.n_signals += 1
        action = str(row.get("signal_action") or row.get("decision") or "")
        if action in ("TRADE", "TRADE_CANDIDATE", "SUBMITTED"):
            self.n_trade_candidate += 1
        else:
            self.n_no_trade += 1
        self._append(self.signals_path, SIGNAL_FIELDS, row)

    def log_trade(self, row: Dict[str, Any]) -> None:
        row = dict(row)
        row.setdefault("timestamp", _iso())
        self._append(self.trades_path, TRADE_FIELDS, row)

    def log_price_reference(self, row: Dict[str, Any]) -> None:
        """Record Delta execution truth beside Deribit intelligence reference."""
        row = dict(row)
        row.setdefault("timestamp", _iso())
        self._append(self.price_reference_path, PRICE_REFERENCE_FIELDS, row)

    def log_metrics(self, row: Dict[str, Any]) -> None:
        row = dict(row)
        row.setdefault("timestamp", _iso())
        row.setdefault("n_signals", self.n_signals)
        row.setdefault("n_trade_candidate", self.n_trade_candidate)
        row.setdefault("n_no_trade", self.n_no_trade)
        self._append(self.metrics_path, METRICS_FIELDS, row)

    def sum_realized_pnl(self) -> float:
        """Deterministic lifetime realized PAPER PnL from existing trade journals.

        Does not create a second ledger. Empty/missing files contribute 0.
        """
        total = _sum_pnl_column(self.trades_path, "pnl_usd")
        total += _sum_pnl_column(self.root / "PHASE11_OPTIONS_PAPER_TRADES.csv", "pnl_usd")
        return total

    def render_dashboard(
        self,
        *,
        symbol: str,
        spot: float,
        net_gex: float,
        gamma_flip: float,
        dist_flip: float,
        vanna: float,
        charm: float,
        cvd: float,
        oi_funding: float,
        structure: float,
        regime: str,
        confirmation: float,
        conflict: float,
        score: float,
        bias: str,
        decision: str,
        reason: str,
        paper_pos: str,
        entry: float,
        stop: float,
        target: float,
        pnl: float,
        equity: float,
        dq: float,
        gex_valid: bool,
    ) -> str:
        lines = [
            f"{'=' * 72}",
            f"V3.2 PAPER  {symbol}  {_iso()}  LIVE_ORDERS=NO",
            f"{'=' * 72}",
            f"  GEX net={net_gex:,.0f}  flip={gamma_flip:,.2f}  spot={spot:,.2f}  "
            f"spot-flip={dist_flip:,.2f}  valid={gex_valid}",
            f"  Vanna={vanna:,.0f}  Charm={charm:,.0f}  CVD/flow={cvd:.1f}  "
            f"OI/F={oi_funding:.1f}  Structure={structure:.1f}",
            f"  Regime={regime}  Conf={confirmation:.1f}  Conflict={conflict:.1f}  DQ={dq:.1f}",
            f"  Score={score:.1f}  Bias={bias}  Signal={decision}  Reason={reason}",
            f"  PaperPos={paper_pos}  Entry={entry:.2f}  Stop={stop:.2f}  Target={target:.2f}",
            f"  PnL={pnl:.2f}  Equity={equity:.2f}",
            f"{'=' * 72}",
        ]
        return "\n".join(lines)
