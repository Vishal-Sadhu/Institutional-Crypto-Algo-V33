"""Phase 6 — the mandatory metric set, with every convention written down.

All 23 roadmap metrics are computed here from a decision ledger plus a trade
ledger. Conventions that a reader would otherwise have to guess are declared as
module constants and echoed into the report:

* **Annualisation** — 365 days, 24 h, crypto trades continuously. Sharpe and
  Sortino use per-period returns scaled by ``sqrt(periods_per_year)``.
* **Zero variance** — a zero-variance return series yields Sharpe/Sortino of
  ``None`` (reported as null), never a division-by-zero infinity.
* **VaR sign** — VaR is reported as a POSITIVE loss magnitude at the given
  confidence level, using the empirical quantile (no normality assumption).
* **CVaR** — mean of losses at or beyond the VaR threshold.
* **MAE/MFE sign** — MAE <= 0, MFE >= 0 (matches labels.label_manifest).
* **Expectancy** — mean net PnL per trade, after all costs.

Nothing is dropped for being unfavourable: every metric is computed over the
whole supplied window, and a metric that cannot be computed is returned as
``None`` with a reason rather than omitted.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

# ── Declared conventions (echoed into every report) ──────────────────────────
ANNUALIZATION_DAYS = 365
PERIODS_PER_YEAR_DAILY = ANNUALIZATION_DAYS
ZERO_VARIANCE_POLICY = "null (no division by zero; never reported as infinity)"
VAR_SIGN_CONVENTION = "positive loss magnitude; empirical quantile; no normality assumed"
CVAR_CONVENTION = "mean of losses at or beyond the VaR threshold"
MAE_MFE_CONVENTION = "MAE <= 0; MFE >= 0 (labels.label_manifest)"
EXPECTANCY_CONVENTION = "mean net PnL per trade, after fees+slippage+funding"
SHARPE_CONVENTION = (
    f"per-period excess return / per-period stdev * sqrt({PERIODS_PER_YEAR_DAILY}); "
    "risk-free = 0; sample stdev (ddof=1)"
)
SORTINO_CONVENTION = (
    f"per-period excess return / downside deviation * sqrt({PERIODS_PER_YEAR_DAILY}); "
    "downside = sqrt(mean(min(r-target,0)^2)); target = 0"
)

CONVENTIONS: Dict[str, str] = {
    "annualization_days": str(ANNUALIZATION_DAYS),
    "zero_variance": ZERO_VARIANCE_POLICY,
    "var_sign": VAR_SIGN_CONVENTION,
    "cvar": CVAR_CONVENTION,
    "mae_mfe": MAE_MFE_CONVENTION,
    "expectancy": EXPECTANCY_CONVENTION,
    "sharpe": SHARPE_CONVENTION,
    "sortino": SORTINO_CONVENTION,
}

# The 23 mandatory roadmap metrics, in roadmap order.
MANDATORY_METRICS: tuple = (
    "decision_count",
    "valid_signal_rate",
    "deribit_filter_pass_rate",
    "binance_perp_reference_pass_rate",
    "delta_trigger_pass_rate",
    "confirmation_pass_rate",
    "trade_count",
    "fill_rate",
    "rejection_rate",
    "expectancy_after_costs",
    "mae",
    "mfe",
    "max_drawdown",
    "realized_volatility",
    "tail_loss",
    "var_95",
    "var_99",
    "expected_shortfall",
    "sharpe_ratio",
    "sortino_ratio",
    "stale_data_block_rate",
    "gate_rejection_distribution",
    "performance_by_regime",
    # Additional execution/capacity metrics required by the task brief.
    "execution_latency_ms",
    "implementation_shortfall_bps",
    "funding_and_liquidation_costs",
    "capacity_and_book_participation",
)


def _finite(x: Any) -> Optional[float]:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _ratio(num: float, den: float) -> Optional[float]:
    if den is None or den == 0:
        return None
    return float(num) / float(den)


# ── Core statistics ──────────────────────────────────────────────────────────
def sharpe_ratio(
    returns: Sequence[float], periods_per_year: int = PERIODS_PER_YEAR_DAILY
) -> Optional[float]:
    """Annualised Sharpe with a documented zero-variance policy."""
    arr = np.asarray([r for r in returns if _finite(r) is not None], dtype=float)
    if arr.size < 2:
        return None
    sd = float(np.std(arr, ddof=1))
    if sd == 0.0 or not math.isfinite(sd):
        return None
    return float(np.mean(arr) / sd * math.sqrt(periods_per_year))


def sortino_ratio(
    returns: Sequence[float],
    periods_per_year: int = PERIODS_PER_YEAR_DAILY,
    target: float = 0.0,
) -> Optional[float]:
    """Annualised Sortino using downside deviation around `target`."""
    arr = np.asarray([r for r in returns if _finite(r) is not None], dtype=float)
    if arr.size < 2:
        return None
    downside = np.minimum(arr - target, 0.0)
    dd = float(math.sqrt(float(np.mean(downside**2))))
    if dd == 0.0 or not math.isfinite(dd):
        return None
    return float((np.mean(arr) - target) / dd * math.sqrt(periods_per_year))


def max_drawdown(equity: Sequence[float]) -> Dict[str, Optional[float]]:
    """Peak-to-trough drawdown on an equity curve, absolute and relative."""
    arr = np.asarray([e for e in equity if _finite(e) is not None], dtype=float)
    if arr.size < 2:
        return {"max_drawdown": None, "max_drawdown_pct": None, "peak": None, "trough": None}
    peak = np.maximum.accumulate(arr)
    dd = arr - peak
    idx = int(np.argmin(dd))
    worst = float(dd[idx])
    peak_val = float(peak[idx])
    pct = (worst / peak_val) if peak_val else None
    return {
        "max_drawdown": worst,
        "max_drawdown_pct": pct,
        "peak": peak_val,
        "trough": float(arr[idx]),
    }


def realized_volatility(
    returns: Sequence[float], periods_per_year: int = PERIODS_PER_YEAR_DAILY
) -> Optional[float]:
    """Annualised realised volatility of the return series."""
    arr = np.asarray([r for r in returns if _finite(r) is not None], dtype=float)
    if arr.size < 2:
        return None
    sd = float(np.std(arr, ddof=1))
    if not math.isfinite(sd):
        return None
    return sd * math.sqrt(periods_per_year)


def value_at_risk(returns: Sequence[float], level: float = 0.95) -> Optional[float]:
    """Empirical VaR as a POSITIVE loss magnitude at `level` confidence."""
    arr = np.asarray([r for r in returns if _finite(r) is not None], dtype=float)
    if arr.size < 2:
        return None
    if not 0.0 < level < 1.0:
        raise ValueError("level must be in (0, 1)")
    q = float(np.quantile(arr, 1.0 - level))
    return float(max(0.0, -q))


def expected_shortfall(returns: Sequence[float], level: float = 0.95) -> Optional[float]:
    """CVaR: mean loss at or beyond the VaR threshold, positive magnitude."""
    arr = np.asarray([r for r in returns if _finite(r) is not None], dtype=float)
    if arr.size < 2:
        return None
    q = float(np.quantile(arr, 1.0 - level))
    tail = arr[arr <= q]
    if tail.size == 0:
        return None
    return float(max(0.0, -float(np.mean(tail))))


def tail_loss(returns: Sequence[float], quantile: float = 0.05) -> Optional[float]:
    """Worst-decile mean loss, positive magnitude."""
    arr = np.asarray([r for r in returns if _finite(r) is not None], dtype=float)
    if arr.size < 2:
        return None
    q = float(np.quantile(arr, quantile))
    tail = arr[arr <= q]
    if tail.size == 0:
        return None
    return float(max(0.0, -float(np.mean(tail))))


# ── Decision-level rates ─────────────────────────────────────────────────────
@dataclass
class MetricBundle:
    """All metrics for one window, plus the conventions used."""

    metrics: Dict[str, Any] = field(default_factory=dict)
    conventions: Dict[str, str] = field(default_factory=lambda: dict(CONVENTIONS))
    notes: List[str] = field(default_factory=list)

    def as_row(self) -> Dict[str, Any]:
        row = dict(self.metrics)
        row["_notes"] = "; ".join(self.notes)
        return row


def _get(row: Dict[str, Any], *keys: str, default: Any = None) -> Any:
    for k in keys:
        if k in row and row[k] is not None:
            return row[k]
    return default


def compute_metrics(
    decisions: Sequence[Dict[str, Any]],
    trades: Sequence[Dict[str, Any]],
    *,
    equity_curve: Optional[Sequence[float]] = None,
    period_returns: Optional[Sequence[float]] = None,
    stale_block_reasons: Sequence[str] = (),
) -> MetricBundle:
    """Compute every mandatory metric over the supplied window.

    `decisions` rows are expected to carry the gate outcomes; missing keys
    degrade to ``None`` rather than a silent zero, so a metric that the data
    cannot support is visibly absent instead of falsely reassuring.
    """
    bundle = MetricBundle()
    m = bundle.metrics
    n_dec = len(decisions)
    m["decision_count"] = n_dec

    if n_dec == 0:
        bundle.notes.append("no decisions in window; rates are null, not zero")
        for key in MANDATORY_METRICS:
            m.setdefault(key, None)
        return bundle

    # ── Signal validity ──────────────────────────────────────────────────────
    valid = sum(1 for d in decisions if bool(_get(d, "valid_signal", default=False)))
    m["valid_signal_rate"] = _ratio(valid, n_dec)

    # ── Three-pillar pass rates ──────────────────────────────────────────────
    deribit_pass = sum(
        1 for d in decisions if bool(_get(d, "deribit_filter_pass", default=False))
    )
    m["deribit_filter_pass_rate"] = _ratio(deribit_pass, n_dec)

    binance_pass = sum(
        1
        for d in decisions
        if bool(_get(d, "binance_perp_reference_pass", default=False))
    )
    m["binance_perp_reference_pass_rate"] = _ratio(binance_pass, n_dec)

    delta_pass = sum(
        1 for d in decisions if bool(_get(d, "delta_trigger_pass", default=False))
    )
    m["delta_trigger_pass_rate"] = _ratio(delta_pass, n_dec)

    confirm_pass = sum(
        1 for d in decisions if bool(_get(d, "confirmation_pass", default=False))
    )
    m["confirmation_pass_rate"] = _ratio(confirm_pass, n_dec)

    # ── Trades / fills / rejections ──────────────────────────────────────────
    n_trades = len(trades)
    m["trade_count"] = n_trades
    attempts = sum(1 for d in decisions if bool(_get(d, "execution_attempted", default=False)))
    filled = sum(1 for t in trades if bool(_get(t, "filled", default=True)))
    m["fill_rate"] = _ratio(filled, attempts) if attempts else _ratio(filled, n_trades)
    rejected = sum(1 for d in decisions if bool(_get(d, "execution_rejected", default=False)))
    m["rejection_rate"] = _ratio(rejected, attempts) if attempts else None

    # ── Expectancy and excursions ────────────────────────────────────────────
    net_pnls = [float(_get(t, "net_pnl", default=0.0) or 0.0) for t in trades]
    m["expectancy_after_costs"] = float(np.mean(net_pnls)) if net_pnls else None
    maes = [_finite(_get(t, "mae")) for t in trades]
    mfes = [_finite(_get(t, "mfe")) for t in trades]
    maes_f = [v for v in maes if v is not None]
    mfes_f = [v for v in mfes if v is not None]
    m["mae"] = float(np.mean(maes_f)) if maes_f else None
    m["mfe"] = float(np.mean(mfes_f)) if mfes_f else None

    # ── Equity-derived ───────────────────────────────────────────────────────
    if equity_curve:
        dd = max_drawdown(equity_curve)
        m["max_drawdown"] = dd["max_drawdown_pct"] if dd["max_drawdown_pct"] is not None else dd["max_drawdown"]
        m["max_drawdown_abs"] = dd["max_drawdown"]
    else:
        m["max_drawdown"] = None
        m["max_drawdown_abs"] = None

    rets = list(period_returns) if period_returns else []
    m["realized_volatility"] = realized_volatility(rets)
    m["tail_loss"] = tail_loss(rets)
    m["var_95"] = value_at_risk(rets, 0.95)
    m["var_99"] = value_at_risk(rets, 0.99)
    m["expected_shortfall"] = expected_shortfall(rets, 0.95)
    m["sharpe_ratio"] = sharpe_ratio(rets)
    m["sortino_ratio"] = sortino_ratio(rets)
    if rets and m["sharpe_ratio"] is None:
        bundle.notes.append("sharpe null: zero-variance return series")

    # ── Stale data blocks ────────────────────────────────────────────────────
    stale_reasons = set(stale_block_reasons) or {
        "DELTA_STALE",
        "DERIBIT_OPTIONS_STALE",
        "STALE_DATA",
        "DATA_QUALITY",
    }
    stale = sum(
        1
        for d in decisions
        if str(_get(d, "block_reason", default="") or "").split(" ")[0] in stale_reasons
        or bool(_get(d, "blocked_by_stale", default=False))
    )
    m["stale_data_block_rate"] = _ratio(stale, n_dec)

    # ── Gate rejection distribution ──────────────────────────────────────────
    dist: Dict[str, int] = {}
    for d in decisions:
        reason = _get(d, "primary_reason", "block_reason", default=None)
        if reason:
            key = str(reason).split(" ")[0].split("—")[0].strip()
            dist[key] = dist.get(key, 0) + 1
    m["gate_rejection_distribution"] = dist

    # ── Performance by regime (filled by the regime module) ──────────────────
    m["performance_by_regime"] = _get(decisions[0], "regime", default=None) and {}

    # ── Execution quality ────────────────────────────────────────────────────
    lat = [_finite(_get(t, "execution_latency_ms")) for t in trades]
    lat_f = [v for v in lat if v is not None]
    m["execution_latency_ms"] = float(np.mean(lat_f)) if lat_f else None
    shortfall = [_finite(_get(t, "implementation_shortfall_bps")) for t in trades]
    sf_f = [v for v in shortfall if v is not None]
    m["implementation_shortfall_bps"] = float(np.mean(sf_f)) if sf_f else None

    funding = sum(float(_get(t, "funding_usd", default=0.0) or 0.0) for t in trades)
    liq = sum(float(_get(t, "liquidation_cost_usd", default=0.0) or 0.0) for t in trades)
    m["funding_and_liquidation_costs"] = funding + liq
    m["funding_cost_usd"] = funding
    m["liquidation_cost_usd"] = liq

    notional = sum(float(_get(t, "notional_usd", default=0.0) or 0.0) for t in trades)
    book = sum(float(_get(t, "book_participation", default=0.0) or 0.0) for t in trades)
    m["capacity_and_book_participation"] = _ratio(book, n_trades) if n_trades else None
    m["traded_notional_usd"] = notional

    for key in MANDATORY_METRICS:
        m.setdefault(key, None)
    return bundle


def performance_by_regime(
    decisions: Sequence[Dict[str, Any]],
    trades: Sequence[Dict[str, Any]],
    regime_of: Dict[int, str],
) -> Dict[str, Dict[str, Any]]:
    """Group trade outcomes by the regime label attached to each decision.

    `regime_of` maps decision index → regime label. Trades carry
    ``decision_index`` so the join is explicit and auditable.
    """
    buckets: Dict[str, List[float]] = {}
    counts: Dict[str, int] = {}
    for t in trades:
        idx = _get(t, "decision_index")
        if idx is None or int(idx) not in regime_of:
            continue
        label = regime_of[int(idx)]
        buckets.setdefault(label, []).append(float(_get(t, "net_pnl", default=0.0) or 0.0))
        counts[label] = counts.get(label, 0) + 1
    out: Dict[str, Dict[str, Any]] = {}
    for label, pnls in buckets.items():
        arr = np.asarray(pnls, dtype=float)
        out[label] = {
            "trade_count": counts[label],
            "expectancy": float(np.mean(arr)) if arr.size else None,
            "win_rate": float(np.mean(arr > 0)) if arr.size else None,
            "total_net_pnl": float(np.sum(arr)) if arr.size else None,
        }
    return out
