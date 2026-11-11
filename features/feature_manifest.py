"""Phase 6 — Synchronized feature store manifest (declarative registry).

Each feature is described by a FeatureSpec that fixes its version, materialization
cadence (grid_ms), freshness TTL, source precedence, contributing (exchange,
channel) sources, and a stable definition_hash so any redefinition can be
distinguished as a NEW feature version.

This module imports nothing from scoring/risk/execution. TTLs are declared here
(not imported) and mirror the frozen values in config.settings.TTL /
diagnostics.types to keep the features package self-contained.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

# ── Frozen TTLs (mirror config.settings.TTL / diagnostics.types) ─────────────
TTL_DELTA_MS = 500
TTL_DERIBIT_MS = 5000
TTL_TAPE_MS = 1500
TTL_OPTIONS_MS = 5000
TTL_FUNDING_MS = 30000
TTL_OI_MS = 10000

# ── Materialization cadences ─────────────────────────────────────────────────
GRID_FAST_MS = 1000
GRID_OPTIONS_MS = 5000
GRID_EVENT_MS = 0  # event-driven (no fixed grid)

# Late-event tolerance (ms) beyond a bucket boundary before it is forced closed.
LATE_TOLERANCE_MS = 2000

# ── Canonical venue symbols per underlying (frozen config.assets) ────────────
DELTA_PERP = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
DERIBIT_PERP = {"BTC": "BTC-PERPETUAL", "ETH": "ETH-PERPETUAL"}

# ── Frozen cross-venue CVD weights (config.analytics) ────────────────────────
CVD_DELTA_W = 0.70
CVD_DERIBIT_W = 0.30

# ── Frozen options contract multiplier (config.assets) ───────────────────────
OPTION_MULTIPLIER = 1.0

# Robust-z lookback is hashed into those features' definitions.
# window_n=30 closed 1s buckets: VERIFIED_EXISTING_CONVENTION
#   (diagnostics.types.EWMA_TAU_S = 30s at GRID_FAST_MS).
# min_obs=2: MATHEMATICALLY_JUSTIFIED floor — MAD of a singleton is identically 0,
#   so a 1-point baseline cannot express dispersion. Not an alert threshold.
ROBUST_WINDOW_N = 30
ROBUST_MIN_OBS = 2


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class FeatureSpec:
    feature_key: str
    feature_version: int
    grid_ms: int                       # 0 = event-driven
    ttl_ms: int
    precedence: str                    # delta | deribit | composite | derived
    sources: Tuple[Tuple[str, str], ...]  # (exchange, channel)
    kind: str                          # state | flow | derived
    compute: str                       # dispatch key used by feature_builder
    source_keys: Tuple[str, ...] = ()  # for derived features
    definition: str = ""
    window_n: Optional[int] = None
    min_obs: Optional[int] = None
    active: bool = True

    @property
    def definition_hash(self) -> str:
        payload = {
            "compute": self.compute,
            "sources": list(self.sources),
            "source_keys": list(self.source_keys),
            "def": self.definition,
        }
        # Omit unset window fields so Wave 1A hashes stay byte-stable.
        if self.window_n is not None:
            payload["window_n"] = self.window_n
        if self.min_obs is not None:
            payload["min_obs"] = self.min_obs
        canon = json.dumps(payload, sort_keys=True)
        return _sha(canon)


def _spec(
    feature_key: str,
    grid_ms: int,
    ttl_ms: int,
    precedence: str,
    sources: Tuple[Tuple[str, str], ...],
    kind: str,
    compute: str,
    source_keys: Tuple[str, ...] = (),
    definition: str = "",
    window_n: Optional[int] = None,
    min_obs: Optional[int] = None,
) -> FeatureSpec:
    return FeatureSpec(
        feature_key=feature_key,
        feature_version=1,
        grid_ms=grid_ms,
        ttl_ms=ttl_ms,
        precedence=precedence,
        sources=sources,
        kind=kind,
        compute=compute,
        source_keys=source_keys,
        definition=definition,
        window_n=window_n,
        min_obs=min_obs,
    )


# ── Feature manifest (Phase 6 original 21 + Phase 1B Wave 1A Delta L1) ──
MANIFEST: Tuple[FeatureSpec, ...] = (
    # ── Fast grid (1000 ms): state features ───────────────────────────────
    _spec("delta_perp_mid", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "ticker"),), "state", "delta_mid",
          definition="mid=(bid+ask)/2 else mark/last/index"),
    _spec("delta_perp_bbo_spread_pct", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "ticker"),), "state", "delta_spread",
          definition="(ask-bid)/mid*100"),
    _spec("delta_book_imbalance", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "orderbook"),), "state", "delta_imb",
          definition="(sumBid-sumAsk)/(sumBid+sumAsk)"),
    # Phase 1B Wave 1A — Delta L1 snapshot microstructure (shadow; PROXY OFI).
    _spec("delta_ofi_l1_snapshot_proxy_1s", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "orderbook"),), "flow", "delta_ofi_l1_proxy",
          definition="PROXY snapshot CKS e_n sum on ingest-ordered Delta L1; "
          "not event-complete OFI; clock=INGEST_ORDERED_PROXY; no tape; no gap bridge"),
    _spec("delta_ofi_proxy_accel_1s", GRID_FAST_MS, TTL_DELTA_MS, "derived",
          (("delta", "orderbook"),), "derived", "delta_ofi_proxy_accel",
          source_keys=("delta_ofi_l1_snapshot_proxy_1s",),
          definition="PROXY OFI_k - OFI_{k-1} when both REAL and continuity valid; "
          "never fill missing previous with 0"),
    _spec("delta_l1_microprice_dev", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "orderbook"),), "state", "delta_l1_microprice_dev",
          definition="DERIVED (microprice-mid)/mid relative_fraction (not percent, not bps); "
          "microprice=(pb*qa+pa*qb)/(qb+qa); displayed L1 only; invalid/locked/crossed -> NULL"),
    _spec("delta_l1_queue_pressure", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "orderbook"),), "state", "delta_l1_queue_pressure",
          definition="DERIVED L1 (qb-qa)/(qb+qa); not multi-level delta_book_imbalance"),
    # Phase 1B Wave 1B — shadow sweep PROXY components + past-only robust z.
    _spec("delta_sweep_aggressive_count_1s", GRID_FAST_MS, TTL_TAPE_MS, "delta",
          (("delta", "trade"),), "flow", "delta_sweep_aggressive_count",
          definition="PROXY signed aggressive print count (+buy -sell) from stored "
          "side only; ingest-ordered; not L3 taker flag; count not notional"),
    _spec("delta_sweep_l1_touch_progress_1s", GRID_FAST_MS, TTL_DELTA_MS, "delta",
          (("delta", "orderbook"),), "flow", "delta_sweep_l1_touch_progress",
          definition="PROXY ingest-ordered L1 walk "
          "(+n_bid_up +n_ask_dn -n_bid_down -n_ask_up); "
          "not venue-time; no gap bridge; true zero if transitions net to 0"),
    _spec("delta_sweep_evidence_proxy_1s", GRID_FAST_MS, TTL_DELTA_MS, "derived",
          (("delta", "trade"), ("delta", "orderbook")), "derived", "delta_sweep_evidence",
          source_keys=("delta_sweep_aggressive_count_1s",
                       "delta_sweep_l1_touch_progress_1s"),
          definition="PROXY coincidence: ±1 iff sign(agg_count)==sign(touch)==sign(mid_delta) "
          "all nonzero; 0 if all present but not coincident; MISSING if any component absent; "
          "not sweep/cancel/spoof truth; clock=INGEST_ORDERED_PROXY"),
    _spec("delta_ofi_l1_snapshot_proxy_robust_z_1s", GRID_FAST_MS, TTL_DELTA_MS, "derived",
          (("delta", "orderbook"),), "derived", "delta_ofi_robust_z",
          source_keys=("delta_ofi_l1_snapshot_proxy_1s",),
          window_n=ROBUST_WINDOW_N, min_obs=ROBUST_MIN_OBS,
          definition="PROXY robust z of closed REAL snapshot OFI; past-only window_n=30 "
          "(EWMA_TAU_S convention) min_obs=2 (MAD singleton floor); "
          "z=0.67448975*(x-median_past)/MAD_past; exclude current; "
          "event continuity resets on invalid L1; robust hist resets on gap/reconnect; "
          "MAD=0 and x!=median -> MISSING"),
    _spec("delta_l1_microprice_dev_robust_z_1s", GRID_FAST_MS, TTL_DELTA_MS, "derived",
          (("delta", "orderbook"),), "derived", "delta_microprice_robust_z",
          source_keys=("delta_l1_microprice_dev",),
          window_n=ROBUST_WINDOW_N, min_obs=ROBUST_MIN_OBS,
          definition="DERIVED robust z of closed REAL microprice relative_fraction; "
          "past-only window_n=30 min_obs=2; same MAD=0 / gap-reset rules as OFI z; "
          "queue_pressure not z-scored (already bounded)"),
    _spec("deribit_perp_mid", GRID_FAST_MS, TTL_DERIBIT_MS, "deribit",
          (("deribit", "ticker"),), "state", "deribit_mid",
          definition="mid=(bid+ask)/2 else mark/last/index"),
    _spec("deribit_perp_bbo_spread_pct", GRID_FAST_MS, TTL_DERIBIT_MS, "deribit",
          (("deribit", "ticker"),), "state", "deribit_spread",
          definition="(ask-bid)/mid*100"),
    _spec("deribit_book_imbalance", GRID_FAST_MS, TTL_DERIBIT_MS, "deribit",
          (("deribit", "orderbook"),), "state", "deribit_imb",
          definition="(sumBid-sumAsk)/(sumBid+sumAsk)"),
    # ── Fast grid (1000 ms): flow features (past-only windows, right-closed at t) ──
    _spec("delta_tape_cvd_1s", GRID_FAST_MS, TTL_TAPE_MS, "delta",
          (("delta", "trade"),), "flow", "delta_cvd",
          definition="signed notional, Delta alias-collapsed"),
    _spec("deribit_tape_cvd_1s", GRID_FAST_MS, TTL_TAPE_MS, "deribit",
          (("deribit", "trade"),), "flow", "deribit_cvd",
          definition="signed notional"),
    _spec("delta_tape_velocity_1s", GRID_FAST_MS, TTL_TAPE_MS, "delta",
          (("delta", "trade"),), "flow", "delta_velocity",
          definition="sum abs(notional) per second, Delta alias-collapsed"),
    _spec("deribit_tape_velocity_1s", GRID_FAST_MS, TTL_TAPE_MS, "deribit",
          (("deribit", "trade"),), "flow", "deribit_velocity",
          definition="sum abs(notional) per second"),
    # ── Fast grid (1000 ms): derived features ─────────────────────────────
    _spec("composite_cvd_1s", GRID_FAST_MS, TTL_TAPE_MS, "composite",
          (), "derived", "composite_cvd",
          source_keys=("delta_tape_cvd_1s", "deribit_tape_cvd_1s"),
          definition="0.70*delta_cvd + 0.30*deribit_cvd"),
    _spec("xex_perp_price_discrepancy_pct", GRID_FAST_MS, TTL_DELTA_MS, "derived",
          (), "derived", "xex_discrepancy",
          source_keys=("delta_perp_mid", "deribit_perp_mid"),
          definition="(delta_mid-deribit_mid)/|deribit_mid|*100"),
    # ── Options grid (5000 ms) ────────────────────────────────────────────
    _spec("deribit_atm_iv", GRID_OPTIONS_MS, TTL_OPTIONS_MS, "deribit",
          (("deribit", "options"),), "state", "atm_iv",
          definition="avg IV of 3 calls nearest spot"),
    _spec("deribit_net_oi_usd", GRID_OPTIONS_MS, TTL_OPTIONS_MS, "deribit",
          (("deribit", "options"),), "state", "net_oi",
          definition="call_oi_usd - put_oi_usd"),
    _spec("deribit_call_volume_ratio", GRID_OPTIONS_MS, TTL_OPTIONS_MS, "deribit",
          (("deribit", "options"),), "state", "call_vol_ratio",
          definition="(callVol-putVol)/totalVol"),
    _spec("deribit_gamma_flip", GRID_OPTIONS_MS, TTL_OPTIONS_MS, "deribit",
          (("deribit", "options"),), "state", "gamma_flip",
          definition="strike where cumulative GEX crosses 0 (linear interp)"),
    _spec("deribit_net_gex_usd", GRID_OPTIONS_MS, TTL_OPTIONS_MS, "deribit",
          (("deribit", "options"),), "state", "net_gex",
          definition="sum sign*gamma*OI*mult*S^2 (dealer-short)"),
    # ── Event-driven (25 s poll) ──────────────────────────────────────────
    _spec("delta_funding_rate", GRID_EVENT_MS, TTL_FUNDING_MS, "delta",
          (("delta", "funding"),), "state", "funding",
          definition="funding rate"),
    _spec("delta_oi_usd", GRID_EVENT_MS, TTL_OI_MS, "delta",
          (("delta", "oi"),), "state", "oi",
          definition="open interest usd"),
    _spec("deribit_funding_rate", GRID_EVENT_MS, TTL_FUNDING_MS, "deribit",
          (("deribit", "funding"),), "state", "funding",
          definition="funding rate"),
    _spec("deribit_oi_usd", GRID_EVENT_MS, TTL_OI_MS, "deribit",
          (("deribit", "oi"),), "state", "oi",
          definition="open interest usd"),
)

MANIFEST_BY_KEY: Dict[str, FeatureSpec] = {s.feature_key: s for s in MANIFEST}
