"""RECONSTRUCTED independent behavioral tests. All inputs UNIT_TEST_ONLY."""
import math

import pytest

from features.options_exposure import dealer_options_exposure, exposure_to_score, YEAR_MS


def row(kind='CALL', strike=100.0, oi=2.0, gamma=0.01, **extra):
    return dict(option_type=kind, strike=strike, open_interest=oi, gamma=gamma, **extra)


def test_formula_and_assumed_sign_labels():
    result = dealer_options_exposure([row()], spot=100, now_ms=0, multiplier=3)
    assert result.net_gex == -6
    assert set(result.labels) == {'UNSIGNED_OI_GAMMA', 'ASSUMED_SIGN_GEX', 'DEALER_GEX_UNOBSERVED'}
    assert not hasattr(result, 'direction')


def test_put_sign_and_distinct_strike_crossing():
    result = dealer_options_exposure([row(), row('PUT', 120)], spot=100, now_ms=0)
    assert result.net_gex == 0
    assert result.gamma_flip == 110
    assert result.flip_valid and result.dealer_positioning_available


def test_same_strike_cancellation_never_fabricates_flip():
    result = dealer_options_exposure([row(), row('PUT')], spot=100, now_ms=0)
    assert result.n_strikes == 1 and not result.flip_valid
    assert not result.dealer_positioning_available


def test_non_crossing_curve_has_no_flip():
    result = dealer_options_exposure([row(), row(strike=120)], spot=100, now_ms=0)
    assert result.gamma_flip is None


def test_analytic_vanna_charm_oracle():
    # Independent closed-form derivatives of N(d1), no production FD helper.
    s, k, vol, years = 100., 110., .6, .25
    d1 = (math.log(s / k) + vol * vol * years / 2) / (vol * math.sqrt(years))
    density = math.exp(-d1*d1/2) / math.sqrt(2*math.pi)
    vanna = density * (math.sqrt(years) - d1 / vol)
    charm = density * (-math.log(s/k)/(2*vol*years**1.5) + vol/(4*math.sqrt(years)))
    result = dealer_options_exposure([row(strike=k, expiry=years*YEAR_MS, implied_volatility=vol)], spot=s, now_ms=0)
    assert result.net_vanna == pytest.approx(-2*s*vanna, rel=1e-6)
    assert result.net_charm == pytest.approx(-2*s*charm, rel=1e-6)


def test_analytic_gamma_fallback():
    result = dealer_options_exposure([row(gamma=None, expiry=YEAR_MS, implied_volatility=.5)], spot=100, now_ms=0)
    expected = -2 * math.exp(-.25*.25/2) / math.sqrt(2*math.pi) / (100*.5) * 100**2 * .01
    assert result.net_gex == pytest.approx(expected)


def test_missing_model_inputs_stay_unavailable():
    result = dealer_options_exposure([row()], spot=100, now_ms=0)
    assert result.net_vanna is None and result.net_charm is None
    assert not result.charm_available and not result.vanna_available


@pytest.mark.parametrize('bad', [dict(open_interest=0), dict(open_interest=-1),
    dict(option_type='UNKNOWN'), dict(strike=0), dict(gamma=float('nan')),
    dict(expiry=0)])
def test_invalid_rows_fail_closed(bad):
    r = row(); r.update(bad)
    assert dealer_options_exposure([r], spot=100, now_ms=0).net_gex is None


@pytest.mark.parametrize('spot', [None, 0, -1, float('inf')])
def test_invalid_spot(spot):
    assert dealer_options_exposure([row()], spot=spot, now_ms=0).net_gex is None


def test_imbalance_scale_invariance():
    a = dealer_options_exposure([row(), row('PUT', 120, oi=1)], spot=100, now_ms=0)
    b = dealer_options_exposure([row(oi=20), row('PUT', 120, oi=10)], spot=100, now_ms=0)
    assert a.gex_imbalance == pytest.approx(-1/3)
    assert b.gex_imbalance == a.gex_imbalance


def test_score_symmetry_bounds_and_missing():
    assert exposure_to_score(0) == 50
    assert exposure_to_score(None) is None and exposure_to_score(1, 0) is None
    assert exposure_to_score(float('nan')) is None
    assert exposure_to_score(1) + exposure_to_score(-1) == pytest.approx(100)
    assert 0 <= exposure_to_score(-1e6) <= exposure_to_score(1e6) <= 100


def test_empty_chain_and_unsupported_convention():
    assert dealer_options_exposure([], spot=100, now_ms=0).net_gex is None
    with pytest.raises(ValueError):
        dealer_options_exposure([row()], spot=100, now_ms=0, convention='OBSERVED')
