"""
PAPER portfolio snapshot: futures and options as separate records.
"""
from __future__ import annotations

import csv
import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from execution.options_paper_engine import OptionsPaperEngine
from risk.risk_manager import RiskManager, _signed_exposure_usd, _underlying_of

PORTFOLIO_FIELDS = [
    "timestamp", "underlying", "instrument_type", "contract", "direction",
    "quantity", "entry", "stop", "target", "fees", "slippage",
    "current_pnl", "realized_pnl", "unrealized_pnl",
    "risk_allocated", "portfolio_exposure",
]


def _iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def snapshot_rows(
    risk: RiskManager,
    options: Optional[OptionsPaperEngine] = None,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    option_keys = set(options.positions.keys()) if options is not None else set()
    for pos in risk.open_positions:
        if pos.instrument_type == "OPTIONS" and pos.symbol in option_keys:
            continue
        rows.append({
            "timestamp": _iso(),
            "underlying": _underlying_of(pos),
            "instrument_type": pos.instrument_type,
            "contract": pos.symbol,
            "direction": pos.side.name,
            "quantity": pos.size,
            "entry": pos.avg_entry,
            "stop": pos.stop_price,
            "target": pos.target_price,
            "fees": pos.fee_paid,
            "slippage": pos.slippage_usd,
            "current_pnl": pos.unrealised_pnl + pos.realised_pnl,
            "realized_pnl": pos.realised_pnl,
            "unrealized_pnl": pos.unrealised_pnl,
            "risk_allocated": pos.risk_usd,
            "portfolio_exposure": _signed_exposure_usd(pos),
        })
    if options is not None:
        for pos in options.positions.values():
            rows.append({
                "timestamp": _iso(),
                "underlying": pos.currency,
                "instrument_type": "OPTIONS",
                "contract": pos.instrument,
                "direction": "LONG",
                "quantity": pos.quantity,
                "entry": pos.fill_px_usd,
                "stop": pos.stop_px_usd,
                "target": pos.target_px_usd,
                "fees": pos.fee_usd,
                "slippage": pos.slippage_usd,
                "current_pnl": 0.0,
                "realized_pnl": 0.0,
                "unrealized_pnl": 0.0,
                "risk_allocated": pos.one_r_usd or pos.risk_allocated,
                "portfolio_exposure": pos.portfolio_exposure,
            })
    return rows


def write_snapshot(
    path: Path,
    risk: RiskManager,
    options: Optional[OptionsPaperEngine] = None,
) -> List[Dict[str, Any]]:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = snapshot_rows(risk, options)
    new_file = (not path.exists()) or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=PORTFOLIO_FIELDS)
        if new_file:
            writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in PORTFOLIO_FIELDS})
    return rows
