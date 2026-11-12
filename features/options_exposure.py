"""D-13 RECONSTRUCTED from the recovered report and replay consumer contract.

Estimated exposures under SHORT_CALLS_LONG_PUTS; never observed dealer inventory.
Vanna is dDelta/dVol, charm is dDelta/dTimeToExpiry (per year). Forward-time
delta change is minus charm; hedge interpretation also depends on assumed inventory.
This consumer requires decimal IV. Phase 2 storage retains native venue units;
the Deribit replay loader explicitly converts percent to decimal before this call.
Missing/invalid inputs remain unavailable; units are never guessed by magnitude.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Mapping, Sequence

from features.math_checks import GEX_LABELS, gamma_flip_root, gex_value, greeks_analytic

CONVENTION = 'SHORT_CALLS_LONG_PUTS'
YEAR_MS = 365.25 * 24 * 60 * 60 * 1000


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def exposure_to_score(value: float | None, reference: float = 1.0) -> float | None:
    value, reference = _number(value), _number(reference)
    if value is None or reference is None or reference <= 0:
        return None
    return max(0.0, min(100.0, 50.0 + 50.0 * math.tanh(value / reference)))


@dataclass(frozen=True)
class OptionsExposure:
    net_gex: float | None = None
    net_vanna: float | None = None
    net_charm: float | None = None
    gex_imbalance: float | None = None
    vanna_imbalance: float | None = None
    charm_imbalance: float | None = None
    gamma_flip: float | None = None
    n_strikes: int = 0
    convention: str = CONVENTION
    labels: tuple[str, ...] = GEX_LABELS

    @property
    def flip_valid(self) -> bool:
        return self.gamma_flip is not None and self.n_strikes >= 2

    @property
    def dealer_positioning_available(self) -> bool:
        return self.net_gex is not None and self.n_strikes >= 2

    @property
    def charm_available(self) -> bool:
        return self.net_charm is not None

    @property
    def vanna_available(self) -> bool:
        return self.net_vanna is not None

    def as_row(self) -> dict[str, Any]:
        return {**asdict(self), 'flip_valid': self.flip_valid,
                'dealer_positioning_available': self.dealer_positioning_available,
                'charm_available': self.charm_available, 'vanna_available': self.vanna_available}


def _aggregate(values: list[float]) -> tuple[float | None, float | None]:
    if not values:
        return None, None
    total, absolute = math.fsum(values), math.fsum(abs(v) for v in values)
    return total, total / absolute if absolute > 0 else None


def dealer_options_exposure(
    rows: Sequence[Mapping[str, Any]], *, spot: float | None, now_ms: int,
    multiplier: float = 1.0, convention: str = CONVENTION,
) -> OptionsExposure:
    if convention != CONVENTION:
        raise ValueError('unsupported dealer sign convention')
    spot, multiplier = _number(spot), _number(multiplier)
    if spot is None or spot <= 0 or multiplier is None or multiplier <= 0:
        return OptionsExposure()
    gex_values, vannas, charms = [], [], []
    by_strike: dict[float, list[float]] = {}
    for row in rows:
        kind = str(row.get('option_type', '')).upper()
        strike, oi = _number(row.get('strike')), _number(row.get('open_interest'))
        expiry = _number(row.get('expiry'))
        if kind not in ('CALL', 'PUT') or strike is None or strike <= 0 or oi is None or oi <= 0:
            continue
        if expiry is not None and expiry <= now_ms:
            continue
        sign = -1.0 if kind == 'CALL' else 1.0
        sigma = _number(row.get('implied_volatility'))
        years = (expiry - now_ms) / YEAR_MS if expiry is not None else None
        model = years is not None and years > 0 and sigma is not None and sigma > 0
        gamma = _number(row.get('gamma'))
        if gamma is None and model:
            gamma = float(greeks_analytic(spot, strike, years, 0.0, sigma, kind)['gamma'])
        if gamma is not None and gamma >= 0:
            value = gex_value(oi=oi, gamma=gamma, spot=spot, multiplier=multiplier,
                              dealer_sign=sign, convention=convention).value
            if math.isfinite(value):
                gex_values.append(value)
                by_strike.setdefault(strike, []).append(value)
        if model:
            dv, dt = sigma * 1e-4, years * 1e-4
            def delta(t, vol):
                return float(greeks_analytic(spot, strike, t, 0.0, vol, kind)['delta'])
            scale = sign * oi * multiplier * spot
            vanna = scale * (delta(years, sigma + dv) - delta(years, sigma - dv)) / (2 * dv)
            charm = scale * (delta(years + dt, sigma) - delta(years - dt, sigma)) / (2 * dt)
            if math.isfinite(vanna):
                vannas.append(vanna)
            if math.isfinite(charm):
                charms.append(charm)
    strikes = sorted(by_strike)
    curve = [math.fsum(by_strike[k]) for k in strikes]
    # Require an actual crossing across distinct strikes. A cancelled same-strike
    # exposure or an all-zero curve cannot fabricate a gamma flip.
    flip = None
    for i in range(len(strikes) - 1):
        if curve[i] * curve[i + 1] < 0:
            flip = gamma_flip_root(strikes[i:i + 2], curve[i:i + 2])
            break
    net_gex, gex_imbalance = _aggregate(gex_values)
    net_vanna, vanna_imbalance = _aggregate(vannas)
    net_charm, charm_imbalance = _aggregate(charms)
    return OptionsExposure(net_gex, net_vanna, net_charm, gex_imbalance,
                           vanna_imbalance, charm_imbalance, flip, len(strikes))
