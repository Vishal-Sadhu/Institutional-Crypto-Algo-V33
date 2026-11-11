"""Phase 1B Wave 1A/1B — pure L1 microstructure math (no I/O, no scorer/execution).

Snapshot-to-snapshot CKS algebra is a PROXY on coalesced Delta books.
Ordering is ingest/seq_global (INGEST_ORDERED_PROXY); this module does not
read venue timestamps.

Wave 1B robust-z and sweep helpers are also ingest-ordered PROXY/DERIVED math.
They do not invent venue time, L3 flags, or book/tape unit conversion.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

# Matches adapters.delta_timestamps.DELTA_MD_ORDERING without importing adapters.
CLOCK_CLASS = "INGEST_ORDERED_PROXY"

PROVENANCE_PROXY = "PROXY"
PROVENANCE_DERIVED = "DERIVED"
# Canonical delta_l1_microprice_dev = (microprice-mid)/mid. Not percent, not bps.
MICROPRICE_REPRESENTATION = "relative_fraction"

# Normal consistency constant Φ^{-1}(3/4). Used only to scale MAD to σ under
# a Gaussian reference; not an alert threshold.
ROBUST_Z_SCALE = 0.67448975

# Matches adapters.delta_timestamps.DELTA_MD_ORDERING without importing adapters.
CLOCK_CLASS = "INGEST_ORDERED_PROXY"

PROVENANCE_PROXY = "PROXY"
PROVENANCE_DERIVED = "DERIVED"
# Canonical delta_l1_microprice_dev = (microprice-mid)/mid. Not percent, not bps.
MICROPRICE_REPRESENTATION = "relative_fraction"


@dataclass(frozen=True)
class L1Quote:
    pb: float
    qb: float
    pa: float
    qa: float


def _finite_positive(x: Any) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0.0:
        return None
    return v


def parse_l1(payload: Mapping[str, Any]) -> Optional[L1Quote]:
    """Displayed BBO from a Phase 5 orderbook payload. None if invalid."""
    bids = payload.get("bids") or []
    asks = payload.get("asks") or []
    if not isinstance(bids, Sequence) or not isinstance(asks, Sequence):
        return None
    if not bids or not asks:
        return None
    b0, a0 = bids[0], asks[0]
    if not isinstance(b0, (list, tuple)) or len(b0) < 2:
        return None
    if not isinstance(a0, (list, tuple)) or len(a0) < 2:
        return None
    pb = _finite_positive(b0[0])
    qb = _finite_positive(b0[1])
    pa = _finite_positive(a0[0])
    qa = _finite_positive(a0[1])
    if pb is None or qb is None or pa is None or qa is None:
        return None
    if not (pa > pb):
        return None
    return L1Quote(pb=pb, qb=qb, pa=pa, qa=qa)


def cks_l1_e(prev: L1Quote, cur: L1Quote) -> float:
    """Cont–Kukanov–Stoikov L1 contribution e_n (arXiv:1011.6402 §2.1).

    Tape is not part of this identity. Callers must not apply this across a
    reconnect/gap; this function is pure algebra on two accepted quotes.
    """
    e = 0.0
    if cur.pb >= prev.pb:
        e += cur.qb
    if cur.pb <= prev.pb:
        e -= prev.qb
    if cur.pa <= prev.pa:
        e -= cur.qa
    if cur.pa >= prev.pa:
        e += prev.qa
    return e


def mid_price(q: L1Quote) -> float:
    return (q.pb + q.pa) / 2.0


def microprice(q: L1Quote) -> float:
    denom = q.qb + q.qa
    return (q.pb * q.qa + q.pa * q.qb) / denom


def microprice_deviation(q: L1Quote) -> Optional[float]:
    """(microprice - mid) / mid as relative_fraction (not percent, not bps)."""
    m = mid_price(q)
    if m <= 0.0 or not math.isfinite(m):
        return None
    mp = microprice(q)
    if not math.isfinite(mp):
        return None
    return (mp - m) / m


def queue_pressure(q: L1Quote) -> float:
    """L1-only (qb-qa)/(qb+qa). Distinct from multi-level delta_book_imbalance."""
    return (q.qb - q.qa) / (q.qb + q.qa)


def l1_payload_extras(q: L1Quote) -> dict:
    return {
        "microprice": microprice(q),
        "mid": mid_price(q),
        "pb": q.pb,
        "qb": q.qb,
        "pa": q.pa,
        "qa": q.qa,
        "clock_class": CLOCK_CLASS,
        "provenance": PROVENANCE_DERIVED,
        "representation": MICROPRICE_REPRESENTATION,
    }


def ofi_payload_extras(*, n_transitions: int, transition_break: bool = False) -> dict:
    extra = {
        "n_transitions": int(n_transitions),
        "clock_class": CLOCK_CLASS,
        "provenance": PROVENANCE_PROXY,
    }
    if transition_break:
        extra["transition_break"] = True
    return extra


def _finite_number(x: Any) -> Optional[float]:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return v


def median_of(values: Sequence[float]) -> float:
    """Sample median. Even n: mean of the two central order statistics."""
    n = len(values)
    if n == 0:
        raise ValueError("median_of requires at least one value")
    xs = sorted(values)
    mid = n // 2
    if n % 2 == 1:
        return float(xs[mid])
    return 0.5 * (float(xs[mid - 1]) + float(xs[mid]))


def mad_of(values: Sequence[float], center: float) -> float:
    """MAD = median_i |x_i - center|. Empty sequence is a caller error."""
    if not values:
        raise ValueError("mad_of requires at least one value")
    return median_of([abs(float(v) - float(center)) for v in values])


@dataclass(frozen=True)
class RobustZResult:
    z: Optional[float]
    median_past: Optional[float]
    mad_past: Optional[float]
    n_hist: int
    reason: str  # "" if defined; else INSUFFICIENT_HISTORY / MAD_ZERO / INVALID_X


def robust_z_past_only(
    past: Sequence[float],
    x_t: Any,
    *,
    window_n: int,
    min_obs: int,
    scale: float = ROBUST_Z_SCALE,
) -> RobustZResult:
    """z = scale * (x_t - median_past) / MAD_past using PAST closed values only.

    `past` must already exclude x_t. Only finite values are used. window_n is
    the maximum lookback (last W of `past`). min_obs is the definition's
    minimum PAST count for a defined z (not an alert threshold).
    """
    if window_n <= 0:
        raise ValueError("window_n must be > 0")
    if min_obs <= 0:
        raise ValueError("min_obs must be > 0")
    if min_obs > window_n:
        raise ValueError("min_obs must be <= window_n")
    xt = _finite_number(x_t)
    if xt is None:
        return RobustZResult(None, None, None, 0, "INVALID_X")
    hist = [_finite_number(v) for v in past]
    hist_f = [v for v in hist if v is not None]
    if len(hist_f) != len(past):
        # Caller must not pass non-finite history; treat as invalid baseline.
        return RobustZResult(None, None, None, 0, "INVALID_HISTORY")
    window = hist_f[-window_n:]
    n = len(window)
    if n < min_obs:
        return RobustZResult(None, None, None, n, "INSUFFICIENT_HISTORY")
    med = median_of(window)
    mad = mad_of(window, med)
    if mad == 0.0:
        if xt == med:
            return RobustZResult(0.0, med, 0.0, n, "")
        return RobustZResult(None, med, 0.0, n, "MAD_ZERO")
    z = float(scale) * (xt - med) / mad
    if not math.isfinite(z):
        return RobustZResult(None, med, mad, n, "NONFINITE_Z")
    return RobustZResult(z, med, mad, n, "")


def l1_touch_increments(prev: L1Quote, cur: L1Quote) -> Tuple[int, int, int, int]:
    """Ingest-ordered L1 price-walk increments (not venue-time, not L3).

    Returns (bid_up, bid_dn, ask_dn, ask_up). ask_dn is ask improvement
    (best ask declined).
    """
    return (
        1 if cur.pb > prev.pb else 0,
        1 if cur.pb < prev.pb else 0,
        1 if cur.pa < prev.pa else 0,
        1 if cur.pa > prev.pa else 0,
    )


def signed_touch_progress(
    n_bid_up: int,
    n_bid_dn: int,
    n_ask_dn: int,
    n_ask_up: int,
) -> int:
    """Net displayed best-price walk using all four L1 price transitions.

    bid_up / ask_down contribute +1 (bullish displayed walk).
    bid_down / ask_up contribute -1 (bearish displayed walk).
    A parallel shift (bid_up and ask_up together) nets to 0.
    """
    return (
        int(n_bid_up)
        + int(n_ask_dn)
        - int(n_bid_dn)
        - int(n_ask_up)
    )


def sign_unit(x: float) -> int:
    if x > 0.0:
        return 1
    if x < 0.0:
        return -1
    return 0


def sweep_coincidence(
    agg_signed: Optional[float],
    touch_signed: Optional[float],
    mid_delta: Optional[float],
) -> Tuple[Optional[float], str]:
    """Conservative PROXY coincidence, not sweep truth.

    Returns (±1.0, "") when all three components are present, nonzero, and
    same sign. Returns (0.0, "") when all three are present but not a
    same-sign walk (including true-zero components). MISSING if any
    component is absent.
    """
    if agg_signed is None or touch_signed is None or mid_delta is None:
        return None, "MISSING"
    sa, st, sm = sign_unit(agg_signed), sign_unit(touch_signed), sign_unit(mid_delta)
    if sa != 0 and sa == st == sm:
        return float(sa), ""
    return 0.0, ""
