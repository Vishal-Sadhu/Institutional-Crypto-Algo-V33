"""PAPER A-B observational schema. Mode A = incumbent. Mode B = no execution."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

from ml.contracts import DECISION_INFLUENCE, HYPOTHETICAL_PNL, PAPER_AB_JOURNAL
from ml.incumbent import IncumbentEvent, align_signal_event

PAPER_AB_FIELDS = (
    "timestamp", "ts_ms", "diagnostic_only", "places_orders", "module",
    "symbol", "horizon_ms",
    "mode_a_incumbent_score", "mode_a_decision", "mode_a_bias", "mode_a_action",
    "mode_b_prediction", "mode_b_prediction_status", "mode_b_would_recommend",
    "agreement_status",
    "label_ts_ms", "grid_slack_ms", "return_bps", "label_status",
    "hypothetical_pnl_status",
    "decision_influence", "fail_closed",
)

MODE_B_PRED_STATUS = "NOT_COMPUTED"
AGREEMENT_PENDING = "AGREEMENT_PENDING_NO_CHALLENGER_PRED"


def build_ab_row(
    signal_row: Mapping[str, Any],
    *,
    horizon_ms: int,
    return_bps: Any = "",
    label_status: str = "",
    timestamp_iso: str = "",
) -> Optional[Dict[str, Any]]:
    """Observational row. Mode B prediction is empty — never a fake number."""
    ev = align_signal_event(signal_row)
    if ev is None:
        return None
    return {
        "timestamp": timestamp_iso or str(signal_row.get("timestamp") or ""),
        "ts_ms": ev.ts_ms,
        "diagnostic_only": True,
        "places_orders": False,
        "module": "paper_ab",
        "symbol": ev.symbol,
        "horizon_ms": int(horizon_ms),
        "mode_a_incumbent_score": ev.final_score,
        "mode_a_decision": ev.decision,
        "mode_a_bias": ev.bias,
        "mode_a_action": ev.signal_action,
        "mode_b_prediction": "",
        "mode_b_prediction_status": MODE_B_PRED_STATUS,
        "mode_b_would_recommend": "",
        "agreement_status": AGREEMENT_PENDING,
        "label_ts_ms": ev.label_ts_ms,
        "grid_slack_ms": ev.grid_slack_ms,
        "return_bps": return_bps if return_bps != "" else "",
        "label_status": label_status,
        "hypothetical_pnl_status": HYPOTHETICAL_PNL,
        "decision_influence": DECISION_INFLUENCE,
        "fail_closed": True,
        "artifact": PAPER_AB_JOURNAL,
    }
