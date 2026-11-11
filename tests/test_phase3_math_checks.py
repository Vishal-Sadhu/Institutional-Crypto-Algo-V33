"""Phase 3 — seven mandatory mathematical check groups with independent dual paths."""
import math
import unittest

import numpy as np
import polars as pl

from features.math_checks import (
    INVALID,
    PASS,
    VALID,
    aggregate_liquidations,
    aggressor_from_is_buyer_maker,
    basis,
    black76_price,
    black_scholes_price,
    cvd_from_trades,
    distance_weighted_obi,
    dual_path_cvd,
    dual_path_obi,
    dual_path_ofi,
    dual_path_realized_volatility,
    funding_cash_flow,
    gamma_flip_root,
    gex_value,
    greeks_analytic,
    greeks_finite_difference,
    implied_vol_normalize,
    liquidation_aggressor_side,
    max_pain,
    next_funding_settlement,
    notional_oi,
    obi,
    ofi_from_quotes,
    oi_change,
    quote_flicker_penalty,
    realized_volatility,
)


class OBITests(unittest.TestCase):
    def test_l1_imbalance(self):
        result = obi(30.0, 10.0)
        self.assertEqual(result.status, VALID)
        self.assertAlmostEqual(result.value, 0.5)

    def test_zero_denominator_is_invalid(self):
        result = obi(0.0, 0.0)
        self.assertEqual(result.status, INVALID)
        self.assertIsNone(result.value)

    def test_negative_size_is_invalid(self):
        self.assertEqual(obi(-1.0, 5.0).status, INVALID)

    def test_distance_weighting(self):
        # L1 OBI = +0.5, L2 OBI = -0.5 -> symmetric weights cancel.
        levels = [
            (100.0, 30.0, 101.0, 10.0),
            (99.0, 10.0, 102.0, 30.0),
        ]
        result = distance_weighted_obi(levels, decay=0.0)
        self.assertAlmostEqual(result.value, 0.0, places=12)
        weighted = distance_weighted_obi(levels, decay=2.0)
        self.assertGreater(weighted.value, 0.0)

    def test_flicker_penalty(self):
        self.assertAlmostEqual(quote_flicker_penalty([0.5, -0.5, 0.5, -0.5]), 1.0)
        self.assertAlmostEqual(quote_flicker_penalty([0.5, 0.6, 0.7]), 0.0)
        self.assertAlmostEqual(quote_flicker_penalty([0.0, 0.0]), 0.0)


class CVDTests(unittest.TestCase):
    def _trade(self, **kw):
        base = dict(
            trade_id="t1",
            event_timestamp=1_000,
            price=100.0,
            size=2.0,
            aggressor="BUY",
        )
        base.update(kw)
        return base

    def test_signed_volume_and_units(self):
        trades = [
            self._trade(trade_id="a", aggressor="BUY", size=2.0),
            self._trade(trade_id="b", aggressor="SELL", size=1.0),
        ]
        result = cvd_from_trades(trades, decision_ts=2_000)
        self.assertEqual(result.status, VALID)
        self.assertAlmostEqual(result.cvd, 1.0)
        self.assertAlmostEqual(result.buy_volume, 2.0)
        self.assertAlmostEqual(result.sell_volume, 1.0)

    def test_duplicate_trade_is_dropped(self):
        trades = [self._trade(trade_id="a", size=2.0), self._trade(trade_id="a", size=2.0)]
        result = cvd_from_trades(trades, decision_ts=2_000)
        self.assertEqual(result.duplicates, 1)
        self.assertAlmostEqual(result.cvd, 2.0)

    def test_future_trade_excluded(self):
        trades = [self._trade(trade_id="a"), self._trade(trade_id="b", event_timestamp=3_000)]
        result = cvd_from_trades(trades, decision_ts=2_000)
        self.assertEqual(result.n_used, 1)

    def test_reset_policy(self):
        trades = [
            self._trade(trade_id="a", event_timestamp=1_000, size=2.0),
            self._trade(trade_id="b", event_timestamp=2_000, size=3.0),
        ]
        result = cvd_from_trades(trades, decision_ts=3_000, reset_ts=1_500)
        self.assertAlmostEqual(result.cvd, 3.0)

    def test_inverse_contract_to_base(self):
        trades = [self._trade(trade_id="a", price=50_000.0, size=1_000.0, aggressor="BUY")]
        result = cvd_from_trades(
            trades, decision_ts=2_000, unit="base", contract_type="inverse"
        )
        self.assertAlmostEqual(result.cvd, 0.02)

    def test_contract_unit_multiplier(self):
        trades = [self._trade(trade_id="a", size=2.0, aggressor="BUY")]
        result = cvd_from_trades(
            trades, decision_ts=2_000, unit="contract", contract_multiplier=0.1
        )
        self.assertAlmostEqual(result.cvd, 0.2)

    def test_is_buyer_maker_semantics(self):
        self.assertEqual(aggressor_from_is_buyer_maker(True), "SELL")
        self.assertEqual(aggressor_from_is_buyer_maker(False), "BUY")


class OFITests(unittest.TestCase):
    def test_cont_ofi_rule(self):
        quotes = [
            dict(event_timestamp=1_000, bid_price=100.0, bid_size=5.0, ask_price=101.0, ask_size=5.0, sequence_id="1"),
            dict(event_timestamp=1_100, bid_price=101.0, bid_size=3.0, ask_price=102.0, ask_size=5.0, sequence_id="2"),
        ]
        result = ofi_from_quotes(quotes, decision_ts=2_000)
        # bid up -> +3 ; ask up -> +old ask size 5
        self.assertEqual(result.status, VALID)
        self.assertAlmostEqual(result.total, 8.0)

    def test_sequence_gap_invalid(self):
        quotes = [
            dict(event_timestamp=1_000, bid_price=100.0, bid_size=5.0, ask_price=101.0, ask_size=5.0, sequence_id="1"),
            dict(event_timestamp=1_100, bid_price=100.0, bid_size=6.0, ask_price=101.0, ask_size=5.0, sequence_id="3"),
        ]
        result = ofi_from_quotes(quotes, decision_ts=2_000)
        self.assertEqual(result.status, INVALID)
        self.assertTrue(result.gaps)

    def test_post_decision_quote_excluded(self):
        quotes = [
            dict(event_timestamp=1_000, bid_price=100.0, bid_size=5.0, ask_price=101.0, ask_size=5.0, sequence_id="1"),
            dict(event_timestamp=3_000, bid_price=110.0, bid_size=50.0, ask_price=111.0, ask_size=5.0, sequence_id="2"),
        ]
        result = ofi_from_quotes(quotes, decision_ts=2_000)
        self.assertEqual(len(result.windows), 1)


class RealizedVolTests(unittest.TestCase):
    def test_annualization_and_diagnostics(self):
        prices = [100.0, 101.0, 100.0, 102.0, 101.5, 103.0]
        ts = [1_000 * i for i in range(len(prices))]
        result = realized_volatility(prices, ts, sampling_ms=1_000, annualization_seconds=31_536_000)
        self.assertEqual(result.status, VALID)
        self.assertGreater(result.vol_annualized, 0.0)
        self.assertEqual(result.n_obs, len(prices))

    def test_stale_prices_dropped(self):
        prices = [100.0, 100.0, 100.0, 101.0]
        ts = [0, 1_000, 2_000, 3_000]
        result = realized_volatility(prices, ts, sampling_ms=1_000, stale_policy="drop")
        self.assertEqual(result.n_stale_dropped, 2)

    def test_missing_interval_flagged(self):
        prices = [100.0, 101.0, 102.0]
        ts = [0, 1_000, 60_000]
        result = realized_volatility(prices, ts, sampling_ms=1_000, max_gap_ms=5_000)
        self.assertTrue(result.gaps)
        self.assertEqual(result.status, "PARTIAL")


class BasisFundingTests(unittest.TestCase):
    def test_basis(self):
        self.assertAlmostEqual(basis(100.0, 101.0).value, 0.01)
        self.assertEqual(basis(0.0, 101.0).status, INVALID)
        self.assertEqual(basis(100.0, 101.0, contract_type="inverse").contract_type, "inverse")

    def test_funding_sign(self):
        self.assertAlmostEqual(funding_cash_flow(10_000.0, 0.0001, side="LONG"), -1.0)
        self.assertAlmostEqual(funding_cash_flow(10_000.0, 0.0001, side="SHORT"), 1.0)

    def test_next_settlement(self):
        # 2026-01-01T00:00:00Z -> 08:00:00Z
        ts = 1_767_225_600_000
        self.assertEqual(next_funding_settlement(ts), ts + 8 * 3_600_000)
        exact = ts + 8 * 3_600_000
        self.assertEqual(next_funding_settlement(exact), exact + 8 * 3_600_000)


class OILiquidationTests(unittest.TestCase):
    def test_zero_previous_oi_is_invalid(self):
        self.assertEqual(oi_change(0.0, 10.0).status, INVALID)

    def test_pct_change(self):
        self.assertAlmostEqual(oi_change(100.0, 110.0).value, 0.1)

    def test_roll_breaks_comparability(self):
        self.assertEqual(oi_change(100.0, 110.0, prev_expiry=1, cur_expiry=2).status, INVALID)

    def test_notional(self):
        self.assertAlmostEqual(notional_oi(10.0, 100.0, multiplier=2.0), 2_000.0)

    def test_liquidation_side(self):
        self.assertEqual(liquidation_aggressor_side("LONG"), "SELL")
        self.assertEqual(liquidation_aggressor_side("SHORT"), "BUY")

    def test_aggregate_dedup(self):
        rows = [
            dict(id="a", event_timestamp=1_000, side="LONG", size=1.0, price=100.0),
            dict(id="a", event_timestamp=1_000, side="LONG", size=1.0, price=100.0),
            dict(id="b", event_timestamp=1_500, side="SHORT", size=2.0, price=100.0),
        ]
        out = aggregate_liquidations(rows, window_ms=1_000)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["n_events"], 2)
        self.assertAlmostEqual(out[0]["long_liquidated"], 1.0)
        self.assertAlmostEqual(out[0]["short_liquidated"], 2.0)


class OptionsGreekTests(unittest.TestCase):
    def test_put_call_parity_black76(self):
        F, K, T, r, sigma = 100.0, 100.0, 0.25, 0.01, 0.5
        call = black76_price(F, K, T, r, sigma, "CALL")
        put = black76_price(F, K, T, r, sigma, "PUT")
        self.assertAlmostEqual(call - put, math.exp(-r * T) * (F - K), places=8)

    def test_black_scholes_matches_black76_when_forward_priced(self):
        S, K, T, r, sigma = 100.0, 95.0, 0.5, 0.02, 0.4
        forward = S * math.exp(r * T)
        bs = black_scholes_price(S, K, T, r, sigma, "CALL")
        b76 = black76_price(forward, K, T, r, sigma, "CALL")
        self.assertAlmostEqual(bs, b76, places=7)

    def test_iv_unit_normalisation(self):
        self.assertAlmostEqual(implied_vol_normalize(55.0, "percent"), 0.55)
        self.assertAlmostEqual(implied_vol_normalize(0.55, "decimal"), 0.55)
        self.assertIsNone(implied_vol_normalize(None, "decimal"))

    def test_finite_difference_matches_analytic(self):
        kw = dict(S=100.0, K=100.0, T=0.5, r=0.02, sigma=0.4, option_type="CALL")
        analytic = greeks_analytic(**kw)
        fd = greeks_finite_difference(**kw)
        for key in ("delta", "gamma", "vega", "theta"):
            self.assertAlmostEqual(analytic[key], fd[key], delta=max(abs(analytic[key]) * 1e-3, 1e-4), msg=key)

    def test_gex_labels_and_flip(self):
        result = gex_value(oi=100.0, gamma=0.02, multiplier=1.0, spot=100.0)
        self.assertIn("UNSIGNED_OI_GAMMA", result.labels)
        self.assertIn("ASSUMED_SIGN_GEX", result.labels)
        self.assertIn("DEALER_GEX_UNOBSERVED", result.labels)
        strikes = [90.0, 100.0, 110.0]
        gex = [100.0, 20.0, -80.0]
        root = gamma_flip_root(strikes, gex)
        self.assertIsNotNone(root)
        self.assertGreater(root, 100.0)
        self.assertLess(root, 110.0)

    def test_max_pain_heuristic(self):
        strike = max_pain([90.0, 100.0, 110.0], [10.0, 50.0, 20.0], [5.0, 40.0, 60.0])
        self.assertIn(strike, (90.0, 100.0, 110.0))


class DualPathTests(unittest.TestCase):
    def test_obi_dual_path(self):
        frame = pl.DataFrame(
            {
                "bid_size": [30.0, 10.0, 0.0, 5.0],
                "ask_size": [10.0, 30.0, 0.0, 5.0],
            }
        )
        result = dual_path_obi(frame)
        self.assertEqual(result.status, PASS)

    def test_cvd_dual_path(self):
        frame = pl.DataFrame(
            {
                "trade_id": ["a", "b", "a", "c"],
                "aggressor": ["BUY", "SELL", "BUY", "BUY"],
                "size": [2.0, 1.0, 2.0, 0.5],
            }
        )
        result = dual_path_cvd(frame)
        self.assertEqual(result.status, PASS)
        self.assertAlmostEqual(result.primary, 1.5)

    def test_ofi_dual_path(self):
        frame = pl.DataFrame(
            {
                "sequence_id": ["1", "2", "3"],
                "bid_price": [100.0, 101.0, 101.0],
                "bid_size": [5.0, 3.0, 4.0],
                "ask_price": [101.0, 102.0, 102.0],
                "ask_size": [5.0, 5.0, 6.0],
            }
        )
        result = dual_path_ofi(frame)
        self.assertEqual(result.status, PASS)

    def test_realized_vol_dual_path(self):
        frame = pl.DataFrame(
            {
                "timestamp": [0, 1_000, 2_000, 3_000, 4_000],
                "price": [100.0, 101.0, 100.5, 102.0, 101.0],
            }
        )
        result = dual_path_realized_volatility(frame)
        self.assertEqual(result.status, PASS)


if __name__ == "__main__":
    unittest.main()
