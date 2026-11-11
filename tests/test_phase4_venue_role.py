"""Phase 4 / DEC-017 — venue-role isolation regression tests (audit defect D-14).

The defect this file guards against was:

    perp_trades = ref_trades or delta_trades

which let **Delta — the EXECUTION venue —** populate `GLOBAL_PERP_REFERENCE`
whenever the Binance/Bybit reference tape was empty. DEC-017 forbids that: a
venue's data must never satisfy another venue's role.

Approved roles exercised here
-----------------------------
* Deribit          = `OPTIONS_REFERENCE`       (reference_only, no execution)
* Binance / Bybit  = `GLOBAL_PERP_REFERENCE`   (reference_only, no execution)
* Delta            = `EXECUTION_TRIGGER`       (the only execution venue)

Fixtures are synthetic and exist **only** to isolate this unit behaviour. They are
NOT evidence of real-data institutional performance.

The companion guard in `walkforward/pit_adapter.py` (a `PitAdapterError` unless
`reference_venue` is binance/bybit) is covered by `TestAdapterReferenceVenueGuard`.
"""
import unittest

from features.math_checks import INVALID
from features.three_pillar import perp_reference_features
from replay.engine import ReplayConfig, ReplayEngine
from replay.events import CanonicalEvent

BASE = 1_700_000_000_000
STEPS = 12
# Must match `warmup_lookback_ms` in `_config()`; the engine quarantines every
# channel for this long after the cold-start session reset.
WARMUP_MS = 3_000


# ── fixtures (synthetic, isolated unit tests only) ───────────────────────────
def _ev(ts, venue, etype, seq, payload, *, recv=None, instrument="BTCUSD"):
    return CanonicalEvent(
        event_timestamp=ts,
        receive_timestamp=ts + 1 if recv is None else recv,
        venue=venue,
        instrument=instrument,
        event_type=etype,
        sequence_id=seq,
        source_row_id=f"{venue}:{etype}:{seq}",
        payload=payload,
    )


def _options(ts, i):
    return _ev(
        ts, "deribit", "OPTION_CHAIN", i,
        dict(
            strike=100.0 + i, expiry=BASE + 86_400_000, option_type="CALL",
            implied_volatility=0.55, delta=0.55, gamma=0.02,
            open_interest=100.0 + i, volume=10.0,
            taker_buy_volume=9.0, taker_sell_volume=1.0,
            bid_price=5.0, ask_price=5.2,
        ),
    )


def _book(ts, i):
    return _ev(
        ts, "delta", "BOOK", i,
        dict(
            best_bid=100.0 + i * 0.1,
            best_ask=100.0 + i * 0.1 + 0.1,
            bid_size=50.0, ask_size=50.0, sequence_id=i, is_snapshot=True,
        ),
    )


def _delta_trade(ts, i):
    return _ev(
        ts, "delta", "TRADE", i,
        dict(trade_id=f"d{i}", price=100.0 + i * 0.1 + 0.1, size=3.0, aggressor="BUY"),
    )


def _reference_trade(ts, i, *, venue="binance", proxy_only=False):
    return _ev(
        ts, venue, "TRADE", i,
        dict(
            trade_id=f"{venue[:2]}{i}", price=100.0 + i * 0.1, size=2.0,
            aggressor="BUY", source_venue=venue, proxy_only=proxy_only,
        ),
        instrument="BTCUSDT",
    )


def _funding(ts, i, *, venue="binance", proxy_only=False):
    return _ev(
        ts, venue, "FUNDING", i,
        dict(funding_rate=0.0002, source_venue=venue, proxy_only=proxy_only),
        instrument="BTCUSDT",
    )


def _open_interest(ts, i, *, venue="binance", proxy_only=False):
    return _ev(
        ts, venue, "OPEN_INTEREST", i,
        dict(open_interest=100.0 + i * 5.0, source_venue=venue, proxy_only=proxy_only),
        instrument="BTCUSDT",
    )


def _events(*, reference="binance", with_reference_trades=True, with_oi=True):
    """Full fixture; `reference=None` means NO binance/bybit rows at all."""
    events = []
    for i in range(STEPS):
        ts = BASE + i * 1_000
        events.append(_options(ts, i))
        events.append(_book(ts, i))
        events.append(_delta_trade(ts, i))
        if reference is not None:
            if with_reference_trades:
                events.append(_reference_trade(ts, i, venue=reference))
            if with_oi:
                events.append(_open_interest(ts, i, venue=reference))
            events.append(_funding(ts, i, venue=reference))
    return events


def _config(**overrides):
    base = dict(
        symbol="BTCUSD",
        decision_interval_ms=2_000,
        warmup_lookback_ms=3_000,
        session_gap_ms=60_000,
        max_feature_age_ms=5_000,
        max_quote_age_ms=2_000,
        max_regime_spread_bps=20.0,
        max_order_size=0.005,
        top3_depth_fraction=0.15,
        initial_capital=1_000_000.0,
        maker_fee_bps=2.0,
        taker_fee_bps=5.0,
        latency_ms=50,
        participation_rate=0.15,
        kill_switch=False,
        replay_source="PHASE4_VENUE_ROLE",
    )
    base.update(overrides)
    return ReplayConfig(**base)


def _run(events, **cfg_overrides):
    return ReplayEngine(_config(**cfg_overrides)).run(events)


def _n_fail(result):
    return sum(1 for g in result.ledger["feature_validity_gate"].to_list() if g == "FAIL")


def _reasons(result):
    """Union of primary + secondary NO_TRADE reasons across the WHOLE ledger.

    Includes the cold-start warm-up window, where every channel is legitimately
    quarantined (see `ColdStartWarmupTests`). Use `_steady_reasons()` for
    substantive channel assertions.
    """
    return _reason_union(result.ledger, [True] * result.ledger.height)


def _decision_stamps(ledger):
    """Decision timestamps parsed from the stable `SYMBOL:stamp:source` id."""
    return [int(i.split(":")[1]) for i in ledger["decision_id"].to_list()]


def _steady_mask(ledger):
    """True for decisions AFTER the cold-start warm-up quarantine.

    `ReplayEngine.run` treats the first observed event as a session start
    (`replay/engine.py:223-227`), so `last_reset` is non-zero from the very first
    decision. `_decide` then downgrades every VALID channel to
    `WARMUP_INCOMPLETE` for `warmup_lookback_ms` after that reset
    (`replay/engine.py:471`), and emits BOTH `INVALID` and `WARMUP_INCOMPLETE`
    under the same `FEATURE_INVALID:<name>` label (`replay/engine.py:555-558`).

    A whole-ledger reason union therefore always contains a warm-up
    `FEATURE_INVALID:order_flow`, even for a perfect fixture. Substantive
    assertions must use the steady-state window.
    """
    stamps = _decision_stamps(ledger)
    if not stamps:
        return []
    cutoff = min(stamps) + WARMUP_MS
    return [stamp >= cutoff for stamp in stamps]


def _reason_union(ledger, masks):
    out = set()
    rows = zip(
        ledger["primary_reason"].to_list(),
        ledger["secondary_reasons"].to_list(),
        masks,
    )
    for primary, secondary, included in rows:
        if not included:
            continue
        if primary:
            out.add(str(primary))
        for reason in secondary or []:
            out.add(str(reason))
    return out


def _steady_reasons(result):
    """Channel reasons for steady-state decisions only (excludes warm-up)."""
    return _reason_union(result.ledger, _steady_mask(result.ledger))


# ══════════════════════════════════════════════════════════════════════════════
#  Cold-start warm-up: why a whole-ledger reason union is never clean
#  (root cause of the 2026-11-11 D-14 assertion failures)
# ══════════════════════════════════════════════════════════════════════════════
class ColdStartWarmupTests(unittest.TestCase):
    """Documents the mechanism that made two D-14 assertions fail.

    The engine's cold start is itself a session reset, so the first decisions are
    quarantined and labelled `FEATURE_INVALID:<name>` via `WARMUP_INCOMPLETE`.
    That is correct production behaviour (post-reset warm-up quarantine), NOT a
    venue-role defect — so the fix belongs in the test helper, not the engine.
    """

    def test_cold_start_quarantines_the_first_decisions(self):
        result = _run(_events(reference="binance"))
        masks = _steady_mask(result.ledger)
        self.assertIn(False, masks, "expected at least one warm-up decision")
        self.assertIn(True, masks, "expected at least one steady decision")

        gates = result.ledger["feature_validity_gate"].to_list()
        self.assertTrue(
            all(gate == "FAIL" for gate, steady in zip(gates, masks) if not steady),
            "every warm-up decision must fail feature validity",
        )

    def test_whole_ledger_always_contains_the_warmup_order_flow_label(self):
        """Even with a perfect reference tape, the union is not clean."""
        result = _run(_events(reference="binance"))
        self.assertIn("FEATURE_INVALID:order_flow", _reasons(result))

    def test_steady_state_has_no_order_flow_invalidity(self):
        result = _run(_events(reference="binance"))
        self.assertNotIn("FEATURE_INVALID:order_flow", _steady_reasons(result))


# ══════════════════════════════════════════════════════════════════════════════
#  D-14: the execution venue must never populate the global reference pillar
# ══════════════════════════════════════════════════════════════════════════════
class DeltaCannotPopulateReferenceTests(unittest.TestCase):
    """Tests 1 and 6 — Delta data must not satisfy GLOBAL_PERP_REFERENCE."""

    def test_delta_trades_cannot_satisfy_the_global_reference(self):
        """Delta TRADEs present, no binance/bybit tape → reference must fail closed.

        Before the D-14 fix, `perp_trades = ref_trades or delta_trades` made the
        reference pillar VALID here by borrowing Delta's flow.
        """
        without_reference = _run(_events(reference=None))
        self.assertEqual(
            _n_fail(without_reference), without_reference.ledger.height,
            "with no binance/bybit rows, feature validity must fail closed on "
            "every decision even though Delta book + Delta trades are present",
        )
        self.assertNotIn(
            "CONFIRMED", set(without_reference.ledger["confirmation_state"].to_list())
        )

    def test_delta_flow_alone_never_confirms(self):
        reasons = _steady_reasons(_run(_events(reference=None)))
        self.assertIn(
            "FEATURE_INVALID:order_flow",
            reasons,
            "order_flow must be INVALID in steady state when the global reference "
            "tape is absent — even though Delta trades are present",
        )

    def test_reference_absence_is_recorded_in_the_ledger_state(self):
        result = _run(_events(reference=None))
        for state in result.ledger["binance_perp_reference_state"].to_list():
            self.assertTrue(state.startswith("GLOBAL_PERP_REFERENCE:"))
            self.assertIn("reference_only=True", state)
            # provenance is always stated, never implied
            self.assertIn("proxy_only=", state)


class ReferencePresentTests(unittest.TestCase):
    """Test 4 — a valid Binance reference is used and keeps its identity."""

    def test_valid_binance_reference_restores_order_flow(self):
        """Reference tape present ⇒ order_flow is valid once warm-up completes."""
        result = _run(_events(reference="binance"))
        self.assertNotIn("FEATURE_INVALID:order_flow", _steady_reasons(result))

    def test_reference_tape_strictly_improves_validity(self):
        without_ref = _run(_events(reference=None))
        with_ref = _run(_events(reference="binance"))
        self.assertLess(
            _n_fail(with_ref),
            _n_fail(without_ref),
            "supplying the binance/bybit reference tape must reduce the number of "
            "decisions that fail feature validity",
        )

    def test_binance_reference_is_marked_reference_only_and_not_proxy(self):
        result = _run(_events(reference="binance"))
        for state in result.ledger["binance_perp_reference_state"].to_list():
            self.assertIn("reference_only=True", state)
            self.assertIn("proxy_only=False", state)

    def test_missing_reference_trades_alone_breaks_the_pillar(self):
        """Test 2 — OI + funding alone are not the whole reference pillar."""
        result = _run(_events(reference="binance", with_reference_trades=False))
        self.assertIn(
            "FEATURE_INVALID:order_flow", _steady_reasons(result)
        )


class ReferenceProvenanceTests(unittest.TestCase):
    """Test 5 — the approved Bybit fallback keeps Bybit provenance."""

    def test_bybit_fallback_is_accepted_and_identified(self):
        result = _run(_events(reference="bybit"))
        self.assertNotIn("FEATURE_INVALID:order_flow", _steady_reasons(result))
        self.assertLess(
            _n_fail(result), _n_fail(_run(_events(reference=None)))
        )

    def test_bybit_provenance_names_bybit_not_binance(self):
        features = perp_reference_features(
            funding_rows=[dict(event_timestamp=900, funding_rate=0.0002,
                               receive_timestamp=910, source_venue="bybit",
                               proxy_only=False)],
            oi_rows=[dict(event_timestamp=900, open_interest=100.0,
                          receive_timestamp=910, source_venue="bybit",
                          proxy_only=False)],
            trade_rows=[],
            decision_timestamp=1_000,
            price_now=100.0,
            price_prev=100.0,
            max_age_ms=5_000,
        )
        self.assertEqual(features["oi_funding"].provenance.venue, "bybit")
        self.assertTrue(features["oi_funding"].provenance.reference_only)
        self.assertFalse(features["oi_funding"].provenance.live_signal_allowed)

    def test_proxy_rows_are_flagged_as_proxy(self):
        features = perp_reference_features(
            funding_rows=[dict(event_timestamp=900, funding_rate=0.0002,
                               receive_timestamp=910, source_venue="binance",
                               proxy_only=True)],
            oi_rows=[dict(event_timestamp=900, open_interest=100.0,
                          receive_timestamp=910, source_venue="binance",
                          proxy_only=True)],
            trade_rows=[],
            decision_timestamp=1_000,
            price_now=100.0,
            price_prev=100.0,
            max_age_ms=5_000,
        )
        self.assertTrue(features["oi_funding"].provenance.proxy_only)

    def test_unknown_provenance_defaults_to_proxy(self):
        """Fail-safe: absent provenance is treated as proxy, never as live."""
        features = perp_reference_features(
            funding_rows=[dict(event_timestamp=900, funding_rate=0.0002,
                               receive_timestamp=910)],
            oi_rows=[dict(event_timestamp=900, open_interest=100.0,
                          receive_timestamp=910)],
            trade_rows=[],
            decision_timestamp=1_000,
            price_now=100.0,
            price_prev=100.0,
            max_age_ms=5_000,
        )
        self.assertTrue(features["oi_funding"].provenance.proxy_only)


class InvalidReferenceTests(unittest.TestCase):
    """Test 3 — a present-but-stale reference must not silently pass."""

    def test_stale_reference_fails_closed(self):
        # OI/funding land only at t0; decisions run far past oi_max_age_ms.
        events = _events(reference="binance", with_oi=True)
        head = BASE
        events = [
            e for e in events
            if e.event_type not in ("OPEN_INTEREST", "FUNDING")
        ] + [
            _open_interest(head, 0),
            _funding(head, 0),
        ]
        result = _run(events, oi_max_age_ms=500, funding_max_age_ms=500)

        # The reference pillar must be INVALID once OI/funding fall outside their
        # freshness windows ...
        self.assertIn("FEATURE_INVALID:oi_funding", _steady_reasons(result))

        # ... and an invalid/stale reference must NEVER authorise a trade
        # (ARCH-04: valid Deribit ref AND valid global-perp ref AND fresh Delta
        # trigger are all required). Before the engine fix, `tradable` ignored the
        # reference pillar and this fixture produced TRADE_CONFIRMED rows whose
        # failure list was discarded.
        masks = _steady_mask(result.ledger)
        steady_decisions = [
            decision
            for decision, steady in zip(result.ledger["final_decision"].to_list(), masks)
            if steady
        ]
        self.assertNotIn(
            "TRADE", steady_decisions,
            "stale reference data authorised a trade",
        )

    def test_empty_reference_tape_is_invalid_at_the_consumer(self):
        features = perp_reference_features(
            funding_rows=[dict(event_timestamp=900, funding_rate=0.0002,
                               receive_timestamp=910, source_venue="binance",
                               proxy_only=False)],
            oi_rows=[
                dict(event_timestamp=900, open_interest=100.0,
                     receive_timestamp=910, source_venue="binance", proxy_only=False),
                dict(event_timestamp=950, open_interest=105.0,
                     receive_timestamp=960, source_venue="binance", proxy_only=False),
            ],
            trade_rows=[],  # ← the D-14 condition
            decision_timestamp=1_000,
            price_now=100.0,
            price_prev=100.0,
            max_age_ms=5_000,
        )
        self.assertEqual(features["order_flow"].status, INVALID)
        self.assertEqual(features["footprint"].status, INVALID)
        self.assertIsNone(features["order_flow"].score)


class ExistingPillarBehaviourUnchangedTests(unittest.TestCase):
    """Tests 7 and 8 — Deribit and Delta behaviour must not move."""

    def test_deribit_and_delta_states_are_unchanged_by_reference_presence(self):
        with_ref = _run(_events(reference="binance"))
        without_ref = _run(_events(reference=None))

        for result in (with_ref, without_ref):
            for state in result.ledger["deribit_reference_state"].to_list():
                self.assertTrue(state.startswith("OPTIONS_REFERENCE:"))
                self.assertIn("reference_only=True", state)
            for state in result.ledger["delta_trigger_state"].to_list():
                self.assertIn("EXECUTION_TRIGGER:", state)
                self.assertIn("reference_only=False", state)

        self.assertEqual(
            with_ref.ledger["delta_trigger_state"].to_list(),
            without_ref.ledger["delta_trigger_state"].to_list(),
            "removing the reference tape must not change Delta trigger state",
        )

    def test_delta_remains_the_only_execution_venue(self):
        result = _run(_events(reference="binance"))
        for state in result.ledger["deribit_reference_state"].to_list():
            self.assertIn("reference_only=True", state)
        for state in result.ledger["binance_perp_reference_state"].to_list():
            self.assertIn("reference_only=True", state)
        # Delta is the only pillar whose state records reference_only=False
        for state in result.ledger["delta_trigger_state"].to_list():
            self.assertIn("reference_only=False", state)

    def test_decisions_remain_deterministic_across_runs(self):
        first = _run(_events(reference="binance"))
        second = _run(_events(reference="binance"))
        self.assertEqual(first.ledger_hash, second.ledger_hash)
        self.assertTrue(first.ledger.equals(second.ledger))


# ══════════════════════════════════════════════════════════════════════════════
#  The Phase 6 boundary guard (same rule, different entry point)
# ══════════════════════════════════════════════════════════════════════════════
class TestAdapterReferenceVenueGuard(unittest.TestCase):
    def test_adapter_rejects_non_reference_venue(self):
        from walkforward.pit_adapter import PitAdapterError, PillarFeed

        self.assertFalse(PillarFeed().has_reference_data)
        with self.assertRaises(PitAdapterError):
            PillarFeed.from_lake(reference_venue="delta")


class TestD15NormaliserSurface(unittest.TestCase):
    """D-15 is inspected here, not repaired (Step 2C owns the wiring)."""

    def test_shared_scorer_exposes_a_decision_timestamp_override(self):
        import inspect

        from replay.engine import build_institutional_score

        params = inspect.signature(build_institutional_score).parameters
        self.assertIn("decision_ts", params)
        self.assertIsNone(params["decision_ts"].default)


if __name__ == "__main__":
    unittest.main()
