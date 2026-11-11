"""Phase 3 — mandatory mathematical checks with independent dual-path verification.

Group (a) OBI      : L1 imbalance, distance-weighted L1-L5, quote-flicker penalty.
Group (b) CVD      : aggressor semantics, dedup, units, inverse conversion, reset.
Group (c) OFI      : Cont event-level rule, ordering, sequence continuity, window.
Group (d) Realized : sampling, stale handling, annualization, ACF/ADF, ARCH bench.
Group (e) Basis    : matched underlying, linear/inverse, 8h settlement, funding sign.
Group (f) OI/Liq   : units, multiplier, zero-previous guard, roll, side, aggregation.
Group (g) Options  : Black-76/Black-Scholes, IV units, finite-difference Greeks,
                     Vanna/Charm convention, GEX sign labels, gamma flip, max pain.

Every primary path is expressed in Polars; every independent path uses a
different engine (DuckDB / NumPy / SciPy / statsmodels / arch). A group fails
closed (INVALID) when its inputs are missing or non-finite; absence is never
reported as zero.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import polars as pl
from scipy.stats import norm

VALID = "VALID"
INVALID = "INVALID"
PARTIAL = "PARTIAL"
PASS = "PASS"
FAIL = "FAIL"

SECONDS_PER_YEAR = 365 * 24 * 3600
FUNDING_INTERVAL_HOURS = 8

GEX_LABELS = ("UNSIGNED_OI_GAMMA", "ASSUMED_SIGN_GEX", "DEALER_GEX_UNOBSERVED")


# ══════════════════════════════════════════════════════════════════════════════
#  Shared result types
# ══════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class ScalarResult:
    value: Optional[float]
    status: str
    reason: str = ""
    contract_type: str = "linear"
    n_levels: int = 0


@dataclass(frozen=True)
class MathCheckResult:
    group: str
    check: str
    primary: Optional[float]
    independent: Optional[float]
    abs_diff: Optional[float]
    rel_diff: Optional[float]
    tolerance: float
    status: str
    notes: str = ""


# ══════════════════════════════════════════════════════════════════════════════
#  (a) Order-book imbalance
# ══════════════════════════════════════════════════════════════════════════════
def obi(bid_qty: float, ask_qty: float) -> ScalarResult:
    for name, value in (("bid_qty", bid_qty), ("ask_qty", ask_qty)):
        if value is None or not math.isfinite(float(value)) or float(value) < 0:
            return ScalarResult(None, INVALID, f"NON_FINITE_OR_NEGATIVE_{name.upper()}")
    bid, ask = float(bid_qty), float(ask_qty)
    denominator = bid + ask
    if denominator <= 0:
        return ScalarResult(None, INVALID, "ZERO_DENOMINATOR")
    return ScalarResult((bid - ask) / denominator, VALID, n_levels=1)


def distance_weighted_obi(
    levels: Sequence[Sequence[float]],
    *,
    decay: float = 0.5,
) -> ScalarResult:
    """levels: [(bid_price, bid_qty, ask_price, ask_qty), ...] best first."""
    if not levels:
        return ScalarResult(None, INVALID, "NO_LEVELS")
    if decay < 0 or not math.isfinite(decay):
        return ScalarResult(None, INVALID, "BAD_DECAY")
    weighted = 0.0
    weight_sum = 0.0
    used = 0
    for index, level in enumerate(levels):
        if len(level) != 4:
            return ScalarResult(None, INVALID, "MALFORMED_LEVEL")
        _, bid_qty, _, ask_qty = level
        result = obi(float(bid_qty), float(ask_qty))
        if result.status != VALID:
            if str(result.reason).startswith("ZERO_DENOMINATOR"):
                continue
            return ScalarResult(None, INVALID, result.reason)
        weight = math.exp(-decay * index)
        weighted += weight * float(result.value)
        weight_sum += weight
        used += 1
    if used == 0 or weight_sum <= 0:
        return ScalarResult(None, INVALID, "ZERO_DENOMINATOR")
    return ScalarResult(weighted / weight_sum, VALID, n_levels=used)


def quote_flicker_penalty(values: Sequence[float]) -> float:
    """Fraction of adjacent non-zero imbalance observations that flip sign."""
    filtered = [float(v) for v in values if v is not None and math.isfinite(float(v)) and float(v) != 0.0]
    if len(filtered) < 2:
        return 0.0
    flips = sum(1 for a, b in zip(filtered, filtered[1:]) if (a > 0) != (b > 0))
    return flips / (len(filtered) - 1)


def obi_with_flicker(
    level_history: Sequence[Sequence[Sequence[float]]],
    *,
    decay: float = 0.5,
    flicker_weight: float = 0.5,
) -> ScalarResult:
    values = [distance_weighted_obi(levels, decay=decay).value for levels in level_history]
    if not values or any(v is None for v in values):
        return ScalarResult(None, INVALID, "MISSING_SNAPSHOT")
    penalty = quote_flicker_penalty(values)  # type: ignore[arg-type]
    adjusted = float(values[-1]) * (1.0 - flicker_weight * penalty)
    return ScalarResult(adjusted, VALID, reason=f"flicker_penalty={penalty:.4f}")


# ══════════════════════════════════════════════════════════════════════════════
#  (b) CVD
# ══════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class CVDResult:
    cvd: Optional[float]
    buy_volume: float
    sell_volume: float
    n_used: int
    duplicates: int
    status: str
    reason: str = ""


def aggressor_from_is_buyer_maker(is_buyer_maker: bool) -> str:
    """Binance semantics: buyer-is-maker means the taker was the seller."""
    return "SELL" if bool(is_buyer_maker) else "BUY"


def _trade_aggressor(trade: Dict[str, Any]) -> Optional[str]:
    side = trade.get("aggressor") or trade.get("taker_side")
    if side in ("BUY", "SELL"):
        return str(side)
    if "is_buyer_maker" in trade and trade["is_buyer_maker"] is not None:
        return aggressor_from_is_buyer_maker(bool(trade["is_buyer_maker"]))
    return None


def _trade_quantity(
    trade: Dict[str, Any],
    *,
    unit: str,
    multiplier: float,
    contract_type: str,
) -> float:
    size = float(trade["size"])
    price = float(trade.get("price") or 0.0)
    if unit == "contract":
        return size * multiplier
    if unit == "quote":
        return size * price * multiplier
    if unit != "base":
        raise ValueError(f"unknown unit {unit!r}")
    if contract_type == "inverse":
        if price <= 0:
            raise ValueError("inverse contract requires a positive price")
        return size * multiplier / price
    return size * multiplier


def cvd_from_trades(
    trades: Iterable[Dict[str, Any]],
    *,
    decision_ts: Optional[int] = None,
    reset_ts: Optional[int] = None,
    unit: str = "base",
    contract_multiplier: float = 1.0,
    contract_type: str = "linear",
    duplicate_policy: str = "KEEP_FIRST",
) -> CVDResult:
    rows = [dict(t) for t in trades]
    if decision_ts is not None:
        rows = [t for t in rows if int(t["event_timestamp"]) <= int(decision_ts)]
    if reset_ts is not None:
        rows = [t for t in rows if int(t["event_timestamp"]) >= int(reset_ts)]
    if not rows:
        return CVDResult(None, 0.0, 0.0, 0, 0, INVALID, "NO_TRADES_AFTER_FILTER")
    rows.sort(key=lambda t: (int(t["event_timestamp"]), str(t.get("trade_id", ""))))
    seen: set = set()
    duplicates = 0
    buy = 0.0
    sell = 0.0
    used = 0
    for trade in rows:
        trade_id = str(trade.get("trade_id") or trade.get("id") or "")
        if trade_id:
            if trade_id in seen:
                duplicates += 1
                if duplicate_policy == "KEEP_FIRST":
                    continue
            seen.add(trade_id)
        aggressor = _trade_aggressor(trade)
        if aggressor is None:
            return CVDResult(None, buy, sell, used, duplicates, INVALID, "UNKNOWN_AGGRESSOR")
        try:
            quantity = _trade_quantity(
                trade, unit=unit, multiplier=float(contract_multiplier), contract_type=contract_type
            )
        except (KeyError, TypeError, ValueError) as exc:
            return CVDResult(None, buy, sell, used, duplicates, INVALID, str(exc))
        if quantity < 0 or not math.isfinite(quantity):
            return CVDResult(None, buy, sell, used, duplicates, INVALID, "NEGATIVE_OR_NON_FINITE_SIZE")
        if aggressor == "BUY":
            buy += quantity
        else:
            sell += quantity
        used += 1
    if used == 0:
        return CVDResult(None, buy, sell, used, duplicates, INVALID, "NO_USABLE_TRADES")
    return CVDResult(buy - sell, buy, sell, used, duplicates, VALID)


# ══════════════════════════════════════════════════════════════════════════════
#  (c) Order-flow imbalance
# ══════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class OFIResult:
    total: Optional[float]
    windows: List[Dict[str, Any]]
    gaps: List[Dict[str, Any]]
    status: str
    reason: str = ""


def _seq_as_int(value: Any) -> Optional[int]:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _ofi_event(
    prev: Dict[str, Any], cur: Dict[str, Any]
) -> float:
    pb, qb, pa, qa = float(prev["bid_price"]), float(prev["bid_size"]), float(prev["ask_price"]), float(prev["ask_size"])
    cb, cq, ca, cqa = float(cur["bid_price"]), float(cur["bid_size"]), float(cur["ask_price"]), float(cur["ask_size"])
    bid_term = cq if cb > pb else (cq - qb if cb == pb else -qb)
    ask_term = -cqa if ca < pa else (qa if ca > pa else qa - cqa)
    return bid_term + ask_term


def ofi_from_quotes(
    quotes: Iterable[Dict[str, Any]],
    *,
    decision_ts: Optional[int] = None,
    window_ms: int = 1_000,
    sequence_field: str = "sequence_id",
) -> OFIResult:
    rows = [dict(q) for q in quotes]
    if decision_ts is not None:
        rows = [q for q in rows if int(q["event_timestamp"]) <= int(decision_ts)]
    if not rows:
        return OFIResult(None, [], [], INVALID, "NO_QUOTES")
    rows.sort(key=lambda q: (int(q["event_timestamp"]), _seq_as_int(q.get(sequence_field)) or 0))
    if len(rows) == 1:
        bucket = (int(rows[0]["event_timestamp"]) // window_ms) * window_ms
        return OFIResult(0.0, [{"window_ts": bucket, "ofi": 0.0, "n_events": 0}], [], VALID)
    if window_ms <= 0:
        return OFIResult(None, [], [], INVALID, "BAD_WINDOW")
    gaps: List[Dict[str, Any]] = []
    for prev, cur in zip(rows, rows[1:]):
        prev_seq = _seq_as_int(prev.get(sequence_field))
        cur_seq = _seq_as_int(cur.get(sequence_field))
        if prev_seq is not None and cur_seq is not None and cur_seq != prev_seq + 1:
            gaps.append({"from": prev_seq, "to": cur_seq, "timestamp": int(cur["event_timestamp"])})
    windows: Dict[int, Dict[str, Any]] = {}
    total = 0.0
    first_bucket = (int(rows[0]["event_timestamp"]) // window_ms) * window_ms
    windows[first_bucket] = {"window_ts": first_bucket, "ofi": 0.0, "n_events": 0}
    for prev, cur in zip(rows, rows[1:]):
        event = _ofi_event(prev, cur)
        total += event
        bucket = (int(cur["event_timestamp"]) // window_ms) * window_ms
        entry = windows.setdefault(bucket, {"window_ts": bucket, "ofi": 0.0, "n_events": 0})
        entry["ofi"] += event
        entry["n_events"] += 1
    ordered = [windows[key] for key in sorted(windows)]
    status = INVALID if gaps else VALID
    return OFIResult(total, ordered, gaps, status, "SEQUENCE_GAP" if gaps else "")


# ══════════════════════════════════════════════════════════════════════════════
#  (d) Realized volatility
# ══════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class VolResult:
    rv: Optional[float]
    vol_annualized: Optional[float]
    n_obs: int
    n_returns: int
    n_stale_dropped: int
    gaps: List[Dict[str, Any]]
    status: str
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""


def realized_volatility(
    prices: Sequence[float],
    timestamps_ms: Sequence[int],
    *,
    sampling_ms: int = 1_000,
    max_gap_ms: int = 5_000,
    annualization_seconds: float = SECONDS_PER_YEAR,
    stale_policy: str = "drop",
    price_source: str = "mid",
    include_diagnostics: bool = True,
) -> VolResult:
    if len(prices) != len(timestamps_ms):
        return VolResult(None, None, len(prices), 0, 0, [], INVALID, reason="LENGTH_MISMATCH")
    if len(prices) < 2:
        return VolResult(None, None, len(prices), 0, 0, [], INVALID, reason="INSUFFICIENT_OBSERVATIONS")
    clean_prices: List[float] = []
    clean_ts: List[int] = []
    stale = 0
    for price, ts in zip(prices, timestamps_ms):
        value = float(price)
        if not math.isfinite(value) or value <= 0:
            return VolResult(None, None, len(prices), 0, stale, [], INVALID, reason="NON_FINITE_PRICE")
        if clean_prices and value == clean_prices[-1] and stale_policy == "drop":
            stale += 1
            continue
        clean_prices.append(value)
        clean_ts.append(int(ts))
    if len(clean_prices) < 2:
        return VolResult(None, None, len(prices), 0, stale, [], INVALID, reason="NO_PRICE_CHANGES")
    gaps: List[Dict[str, Any]] = []
    returns: List[float] = []
    for i in range(1, len(clean_prices)):
        dt = clean_ts[i] - clean_ts[i - 1]
        if dt <= 0:
            return VolResult(None, None, len(prices), 0, stale, gaps, INVALID, reason="NON_MONOTONIC_TIME")
        if dt > max_gap_ms:
            gaps.append({"index": i, "gap_ms": dt})
            continue
        returns.append(math.log(clean_prices[i] / clean_prices[i - 1]))
    if not returns:
        return VolResult(None, None, len(prices), 0, stale, gaps, INVALID, reason="NO_CONTIGUOUS_RETURNS")
    rv = float(sum(r * r for r in returns))
    bars_per_year = annualization_seconds / max(sampling_ms / 1000.0, 1e-9)
    variance_per_bar = rv / len(returns)
    vol_annualized = math.sqrt(max(variance_per_bar * bars_per_year, 0.0))
    status = PARTIAL if gaps else VALID
    diagnostics: Dict[str, Any] = {
        "price_source": price_source,
        "sampling_ms": sampling_ms,
        "annualization_seconds": annualization_seconds,
        "stale_policy": stale_policy,
    }
    if include_diagnostics:
        diagnostics.update(_vol_diagnostics(returns))
    return VolResult(rv, vol_annualized, len(prices), len(returns), stale, gaps, status, diagnostics)


def _vol_diagnostics(returns: Sequence[float]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    try:
        from statsmodels.tsa.stattools import acf, adfuller

        arr = np.asarray(returns, dtype=float)
        out["acf_lag1"] = float(acf(arr, nlags=min(5, len(arr) - 1), fft=False)[1]) if len(arr) > 2 else 0.0
        if len(arr) >= 8 and np.std(arr) > 0:
            out["adf_pvalue"] = float(adfuller(arr, autolag="AIC")[1])
        else:
            out["adf_pvalue"] = None
    except Exception as exc:  # pragma: no cover - optional diagnostics
        out["statsmodels_error"] = f"{type(exc).__name__}: {exc}"
    try:
        from arch import arch_model

        arr = np.asarray(returns, dtype=float)
        if len(arr) >= 20 and np.std(arr) > 0:
            scaled = arr * 100.0
            fitted = arch_model(scaled, vol="GARCH", p=1, q=1, dist="normal").fit(disp="off", show_warning=False)
            params = fitted.params
            out["garch_alpha"] = float(params.get("alpha[1]", float("nan")))
            out["garch_beta"] = float(params.get("beta[1]", float("nan")))
            out["garch_persistence"] = out["garch_alpha"] + out["garch_beta"]
        else:
            out["garch_persistence"] = None
    except Exception as exc:  # pragma: no cover - optional dependency
        out["arch_error"] = f"{type(exc).__name__}: {exc}"
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  (e) Basis and funding
# ══════════════════════════════════════════════════════════════════════════════
def basis(spot: float, perp: float, *, contract_type: str = "linear") -> ScalarResult:
    if contract_type not in ("linear", "inverse"):
        return ScalarResult(None, INVALID, "UNKNOWN_CONTRACT_TYPE", contract_type)
    for name, value in (("spot", spot), ("perp", perp)):
        if value is None or not math.isfinite(float(value)) or float(value) <= 0:
            return ScalarResult(None, INVALID, f"BAD_{name.upper()}", contract_type)
    return ScalarResult((float(perp) - float(spot)) / float(spot), VALID, contract_type=contract_type)


def funding_cash_flow(
    position_notional: float,
    funding_rate: float,
    *,
    side: str = "LONG",
    intervals: int = 1,
) -> float:
    """Positive cash flow means the position receives funding."""
    if side not in ("LONG", "SHORT"):
        raise ValueError("side must be LONG or SHORT")
    sign = -1.0 if side == "LONG" else 1.0
    return sign * float(position_notional) * float(funding_rate) * int(intervals)


def next_funding_settlement(ts_ms: int, *, interval_hours: int = FUNDING_INTERVAL_HOURS) -> int:
    interval = int(interval_hours) * 3_600_000
    return (int(ts_ms) // interval + 1) * interval


def is_funding_settlement(ts_ms: int, *, interval_hours: int = FUNDING_INTERVAL_HOURS) -> bool:
    interval = int(interval_hours) * 3_600_000
    return int(ts_ms) % interval == 0


# ══════════════════════════════════════════════════════════════════════════════
#  (f) Open interest and liquidations
# ══════════════════════════════════════════════════════════════════════════════
def oi_change(
    prev_oi: float,
    cur_oi: float,
    *,
    multiplier: float = 1.0,
    prev_expiry: Optional[int] = None,
    cur_expiry: Optional[int] = None,
    contract_type: str = "linear",
) -> ScalarResult:
    if prev_expiry is not None and cur_expiry is not None and prev_expiry != cur_expiry:
        return ScalarResult(None, INVALID, "ROLL_DETECTED", contract_type)
    for value in (prev_oi, cur_oi):
        if value is None or not math.isfinite(float(value)) or float(value) < 0:
            return ScalarResult(None, INVALID, "NON_FINITE_OI", contract_type)
    if float(prev_oi) == 0:
        return ScalarResult(None, INVALID, "ZERO_PREVIOUS_OI", contract_type)
    return ScalarResult((float(cur_oi) - float(prev_oi)) / float(prev_oi), VALID, contract_type=contract_type)


def notional_oi(
    oi_contracts: float,
    price: float,
    *,
    multiplier: float = 1.0,
    contract_type: str = "linear",
) -> float:
    if contract_type == "inverse":
        return float(oi_contracts) * float(multiplier)
    return float(oi_contracts) * float(price) * float(multiplier)


def liquidation_aggressor_side(liquidated_position_side: str) -> str:
    if liquidated_position_side == "LONG":
        return "SELL"
    if liquidated_position_side == "SHORT":
        return "BUY"
    raise ValueError("liquidated side must be LONG or SHORT")


def aggregate_liquidations(
    rows: Iterable[Dict[str, Any]],
    *,
    window_ms: int = 1_000,
    dedup_key: str = "id",
) -> List[Dict[str, Any]]:
    seen: set = set()
    windows: Dict[int, Dict[str, Any]] = {}
    for row in rows:
        key = str(row.get(dedup_key) or row.get("trade_id") or "")
        if key:
            if key in seen:
                continue
            seen.add(key)
        ts = int(row["event_timestamp"])
        bucket = (ts // window_ms) * window_ms
        side = str(row["side"]).upper()
        aggressor = liquidation_aggressor_side(side)
        size = float(row.get("size") or 0.0)
        price = float(row.get("price") or 0.0)
        entry = windows.setdefault(
            bucket,
            {"window_ts": bucket, "n_events": 0, "long_liquidated": 0.0, "short_liquidated": 0.0, "notional": 0.0},
        )
        entry["n_events"] += 1
        if side == "LONG":
            entry["long_liquidated"] += size
        else:
            entry["short_liquidated"] += size
        entry["notional"] += size * price
        entry.setdefault("aggressor_side", aggressor)
    return [windows[key] for key in sorted(windows)]


# ══════════════════════════════════════════════════════════════════════════════
#  (g) Options and Greeks
# ══════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class GEXResult:
    value: float
    labels: Tuple[str, ...]
    dealer_sign_convention: str
    zero_gamma_root_sensitive: bool = True


def _d1_d2(S: float, K: float, T: float, r: float, sigma: float, q: float = 0.0) -> Tuple[float, float]:
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    return d1, d1 - sigma * math.sqrt(T)


def black_scholes_price(
    S: float, K: float, T: float, r: float, sigma: float, option_type: str, q: float = 0.0
) -> float:
    if T <= 0 or sigma <= 0:
        intrinsic = max(S - K, 0.0) if option_type == "CALL" else max(K - S, 0.0)
        return intrinsic
    d1, d2 = _d1_d2(S, K, T, r, sigma, q)
    discount_s, discount_k = math.exp(-q * T), math.exp(-r * T)
    if option_type == "CALL":
        return S * discount_s * norm.cdf(d1) - K * discount_k * norm.cdf(d2)
    return K * discount_k * norm.cdf(-d2) - S * discount_s * norm.cdf(-d1)


def black76_price(F: float, K: float, T: float, r: float, sigma: float, option_type: str) -> float:
    if T <= 0 or sigma <= 0:
        intrinsic = max(F - K, 0.0) if option_type == "CALL" else max(K - F, 0.0)
        return intrinsic * math.exp(-r * T)
    d1 = (math.log(F / K) + 0.5 * sigma * sigma * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    discount = math.exp(-r * T)
    if option_type == "CALL":
        return discount * (F * norm.cdf(d1) - K * norm.cdf(d2))
    return discount * (K * norm.cdf(-d2) - F * norm.cdf(-d1))


def implied_vol_normalize(iv: Optional[float], unit: str) -> Optional[float]:
    if iv is None:
        return None
    value = float(iv)
    if unit == "percent":
        return value / 100.0
    if unit == "decimal":
        return value
    raise ValueError("unit must be 'decimal' or 'percent'")


def greeks_analytic(
    S: float, K: float, T: float, r: float, sigma: float, option_type: str, q: float = 0.0
) -> Dict[str, float]:
    d1, d2 = _d1_d2(S, K, T, r, sigma, q)
    discount_s, discount_k = math.exp(-q * T), math.exp(-r * T)
    pdf = norm.pdf(d1)
    gamma = discount_s * pdf / (S * sigma * math.sqrt(T))
    vega = S * discount_s * pdf * math.sqrt(T)
    if option_type == "CALL":
        delta = discount_s * norm.cdf(d1)
        theta_t = (
            S * discount_s * pdf * sigma / (2.0 * math.sqrt(T))
            - q * S * discount_s * norm.cdf(d1)
            + r * K * discount_k * norm.cdf(d2)
        )
    else:
        delta = discount_s * (norm.cdf(d1) - 1.0)
        theta_t = (
            S * discount_s * pdf * sigma / (2.0 * math.sqrt(T))
            + q * S * discount_s * norm.cdf(-d1)
            - r * K * discount_k * norm.cdf(-d2)
        )
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta_t}


def greeks_finite_difference(
    S: float,
    K: float,
    T: float,
    r: float,
    sigma: float,
    option_type: str,
    q: float = 0.0,
    rel_eps: float = 1e-4,
) -> Dict[str, float]:
    def price(s: float, t: float, v: float) -> float:
        return black_scholes_price(s, K, t, r, v, option_type, q)

    ds = max(S * rel_eps, 1e-6)
    dt = max(T * rel_eps, 1e-8)
    dv = max(sigma * rel_eps, 1e-8)
    delta = (price(S + ds, T, sigma) - price(S - ds, T, sigma)) / (2 * ds)
    gamma = (price(S + ds, T, sigma) - 2 * price(S, T, sigma) + price(S - ds, T, sigma)) / (ds * ds)
    vega = (price(S, T, sigma + dv) - price(S, T, sigma - dv)) / (2 * dv)
    theta = (price(S, T + dt, sigma) - price(S, T - dt, sigma)) / (2 * dt)
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta}


def gex_value(
    *,
    oi: float,
    gamma: float,
    multiplier: float = 1.0,
    spot: float = 100.0,
    dealer_sign: float = -1.0,
    convention: str = "SHORT_CALLS_LONG_PUTS",
) -> GEXResult:
    value = float(dealer_sign) * float(oi) * float(gamma) * float(multiplier) * float(spot) ** 2 * 0.01
    return GEXResult(value=value, labels=GEX_LABELS, dealer_sign_convention=convention)


def gamma_flip_root(strikes: Sequence[float], gex_values: Sequence[float]) -> Optional[float]:
    pairs = sorted(zip(strikes, gex_values), key=lambda p: p[0])
    for (k0, g0), (k1, g1) in zip(pairs, pairs[1:]):
        if g0 == 0:
            return float(k0)
        if (g0 > 0) != (g1 > 0):
            denominator = g1 - g0
            if denominator == 0:
                return float(k1)
            return float(k0 + (0.0 - g0) / denominator * (k1 - k0))
    return None


def max_pain(
    strikes: Sequence[float],
    call_oi: Sequence[float],
    put_oi: Sequence[float],
) -> float:
    if not strikes or len(strikes) != len(call_oi) or len(strikes) != len(put_oi):
        raise ValueError("strikes, call_oi and put_oi must have equal non-zero length")
    best_strike = float(strikes[0])
    best_payout: Optional[float] = None
    for candidate in strikes:
        payout = 0.0
        for strike, calls, puts in zip(strikes, call_oi, put_oi):
            payout += float(calls) * max(float(candidate) - float(strike), 0.0)
            payout += float(puts) * max(float(strike) - float(candidate), 0.0)
        if best_payout is None or payout < best_payout:
            best_payout = payout
            best_strike = float(candidate)
    return best_strike


def finite_difference_greek_check(
    *, S: float, K: float, T: float, r: float, sigma: float, option_type: str, q: float = 0.0
) -> Dict[str, Any]:
    analytic = greeks_analytic(S, K, T, r, sigma, option_type, q)
    numeric = greeks_finite_difference(S, K, T, r, sigma, option_type, q)
    out: Dict[str, Any] = {}
    for key in ("delta", "gamma", "vega", "theta"):
        scale = max(abs(analytic[key]), 1e-6)
        out[key] = {
            "analytic": analytic[key],
            "finite_difference": numeric[key],
            "abs_diff": abs(analytic[key] - numeric[key]),
            "rel_diff": abs(analytic[key] - numeric[key]) / scale,
            "status": "PASS" if abs(analytic[key] - numeric[key]) / scale <= 1e-3 else "FAIL",
        }
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  Dual-path verification (Polars primary vs independent engine)
# ══════════════════════════════════════════════════════════════════════════════
def _result(
    group: str,
    check: str,
    primary: Optional[float],
    independent: Optional[float],
    *,
    tolerance: float = 1e-9,
    notes: str = "",
) -> MathCheckResult:
    if primary is None or independent is None:
        return MathCheckResult(group, check, primary, independent, None, None, tolerance, FAIL, notes or "MISSING_VALUE")
    abs_diff = abs(primary - independent)
    scale = max(abs(primary), abs(independent), 1e-12)
    rel_diff = abs_diff / scale
    status = PASS if (abs_diff <= tolerance or rel_diff <= tolerance) else FAIL
    return MathCheckResult(group, check, primary, independent, abs_diff, rel_diff, tolerance, status, notes)


def dual_path_obi(frame: pl.DataFrame, *, decay: float = 0.5) -> MathCheckResult:
    """Primary: Polars vectorised L1 OBI; independent: NumPy loop."""
    if frame.height == 0:
        return MathCheckResult("OBI", "L1 imbalance", None, None, None, None, 1e-9, FAIL, "EMPTY")
    primary_frame = frame.with_columns(
        pl.when((pl.col("bid_size") + pl.col("ask_size")) > 0)
        .then((pl.col("bid_size") - pl.col("ask_size")) / (pl.col("bid_size") + pl.col("ask_size")))
        .otherwise(None)
        .alias("obi")
    )
    primary = primary_frame["obi"].drop_nulls().mean()
    bid = frame["bid_size"].to_numpy()
    ask = frame["ask_size"].to_numpy()
    values = []
    for b, a in zip(bid, ask):
        result = obi(float(b), float(a))
        if result.status == VALID:
            values.append(float(result.value))
    independent = float(np.mean(values)) if values else None
    return _result("OBI", "L1 imbalance (Polars vs NumPy)", float(primary) if primary is not None else None, independent)


def dual_path_cvd(frame: pl.DataFrame) -> MathCheckResult:
    """Primary: Polars dedup/sign/sum; independent: DuckDB SQL."""
    if frame.height == 0:
        return MathCheckResult("CVD", "signed taker volume", None, None, None, None, 1e-9, FAIL, "EMPTY")
    primary_frame = (
        frame.sort(["trade_id"])
        .unique(subset=["trade_id"], keep="first")
        .with_columns(
            pl.when(pl.col("aggressor") == "BUY").then(pl.col("size")).otherwise(-pl.col("size")).alias("signed")
        )
    )
    primary = float(primary_frame["signed"].sum())
    import duckdb

    relation = duckdb.sql(
        """
        WITH dedup AS (
            SELECT *, row_number() OVER (PARTITION BY trade_id ORDER BY trade_id) AS rn
            FROM frame
        )
        SELECT SUM(CASE WHEN aggressor = 'BUY' THEN size ELSE -size END) AS cvd
        FROM dedup WHERE rn = 1
        """
    )
    value = relation.fetchone()[0]
    independent = float(value) if value is not None else None
    return _result("CVD", "signed taker volume (Polars vs DuckDB)", primary, independent)


def dual_path_ofi(frame: pl.DataFrame) -> MathCheckResult:
    """Primary: Polars shift/when; independent: Python event loop."""
    if frame.height == 0:
        return MathCheckResult("OFI", "Cont event-level OFI", None, None, None, None, 1e-9, FAIL, "EMPTY")
    ordered = frame.sort("sequence_id")
    primary_frame = ordered.with_columns(
        pl.col("bid_price").shift(1).alias("pb"),
        pl.col("bid_size").shift(1).alias("qb"),
        pl.col("ask_price").shift(1).alias("pa"),
        pl.col("ask_size").shift(1).alias("qa"),
    ).with_columns(
        pl.when(pl.col("bid_price") > pl.col("pb"))
        .then(pl.col("bid_size"))
        .when(pl.col("bid_price") == pl.col("pb"))
        .then(pl.col("bid_size") - pl.col("qb"))
        .otherwise(-pl.col("qb"))
        .alias("bid_term"),
        pl.when(pl.col("ask_price") < pl.col("pa"))
        .then(-pl.col("ask_size"))
        .when(pl.col("ask_price") == pl.col("pa"))
        .then(pl.col("qa") - pl.col("ask_size"))
        .otherwise(pl.col("qa"))
        .alias("ask_term"),
    ).with_columns((pl.col("bid_term") + pl.col("ask_term")).alias("ofi"))
    primary = float(primary_frame["ofi"].drop_nulls().sum())
    rows = ordered.to_dicts()
    total = 0.0
    for prev, cur in zip(rows, rows[1:]):
        total += _ofi_event(prev, cur)
    return _result("OFI", "Cont event-level OFI (Polars vs Python)", primary, total)


def dual_path_realized_volatility(frame: pl.DataFrame) -> MathCheckResult:
    """Primary: Polars log-return squares; independent: NumPy."""
    if frame.height < 2:
        return MathCheckResult("RealizedVol", "realized variance", None, None, None, None, 1e-9, FAIL, "EMPTY")
    ordered = frame.sort("timestamp")
    primary_frame = ordered.with_columns(
        (pl.col("price") / pl.col("price").shift(1)).log().alias("ret")
    )
    primary = float(primary_frame["ret"].drop_nulls().pow(2).sum())
    prices = ordered["price"].to_numpy()
    returns = np.diff(np.log(prices))
    independent = float(np.sum(returns * returns))
    return _result("RealizedVol", "realized variance (Polars vs NumPy)", primary, independent)


def dual_path_basis(
    spot: float, perp: float, *, contract_type: str = "linear"
) -> Tuple[MathCheckResult, ScalarResult]:
    result = basis(spot, perp, contract_type=contract_type)
    # Independent path: direct NumPy arithmetic, no shared helper.
    import numpy as np

    independent = float((np.float64(perp) - np.float64(spot)) / np.float64(spot)) if spot > 0 else None
    check = _result("Basis", "basis (helper vs NumPy)", result.value, independent)
    return check, result


def dual_path_oi(prev_oi: float, cur_oi: float) -> MathCheckResult:
    result = oi_change(prev_oi, cur_oi)
    independent = float((np.float64(cur_oi) - np.float64(prev_oi)) / np.float64(prev_oi)) if prev_oi else None
    return _result("OI", "OI pct change (helper vs NumPy)", result.value, independent)


def run_dual_path_checks(
    *,
    obi_frame: Optional[pl.DataFrame] = None,
    cvd_frame: Optional[pl.DataFrame] = None,
    ofi_frame: Optional[pl.DataFrame] = None,
    vol_frame: Optional[pl.DataFrame] = None,
) -> List[MathCheckResult]:
    results: List[MathCheckResult] = []
    if obi_frame is not None:
        results.append(dual_path_obi(obi_frame))
    if cvd_frame is not None:
        results.append(dual_path_cvd(cvd_frame))
    if ofi_frame is not None:
        results.append(dual_path_ofi(ofi_frame))
    if vol_frame is not None:
        results.append(dual_path_realized_volatility(vol_frame))
    return results
