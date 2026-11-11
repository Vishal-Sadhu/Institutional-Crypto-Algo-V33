"""Phase 6 — Synchronized feature builder (pure reducer over the Phase 5 raw store).

A deterministic, side-effect-free reducer that consumes raw rows in `seq_global`
order and materializes aligned feature rows. It never opens or writes the raw
store; it receives already-decoded row dicts from FeatureCapture.

Correctness contract (from the approved change-control review):
  * `seq_global` is lineage only; `event_ts_ms` is the alignment axis.
  * No event with `event_ts_ms > bucket_t` may contribute to bucket `t`.
  * Closed buckets are immutable (rows are emitted exactly once, in order).
  * No stale-state forward-fill: a state bucket with no contributing event is
    emitted as MISSING (value NULL), never carried forward.
  * Past-only rolling windows ARE used for flow features (1 s buckets,
    right-closed at `t`).
  * Delta tape aliases are collapsed for flow accounting (dup_count preserved);
    the Phase 5 raw rows are never modified.
"""
from __future__ import annotations

import json
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

from diagnostics.types import SourceStatus

from features.feature_manifest import (
    CVD_DELTA_W,
    CVD_DERIBIT_W,
    DELTA_PERP,
    DERIBIT_PERP,
    GRID_FAST_MS,
    GRID_OPTIONS_MS,
    LATE_TOLERANCE_MS,
    MANIFEST_BY_KEY,
    OPTION_MULTIPLIER,
    ROBUST_WINDOW_N,
    TTL_DELTA_MS,
    TTL_DERIBIT_MS,
    TTL_TAPE_MS,
)
from features.microstructure import (
    CLOCK_CLASS,
    MICROPRICE_REPRESENTATION,
    PROVENANCE_DERIVED,
    PROVENANCE_PROXY,
    ROBUST_Z_SCALE,
    cks_l1_e,
    l1_payload_extras,
    l1_touch_increments,
    microprice_deviation,
    ofi_payload_extras,
    parse_l1,
    queue_pressure,
    robust_z_past_only,
    signed_touch_progress,
    sweep_coincidence,
)

_REAL = SourceStatus.REAL.value
_PARTIAL = SourceStatus.PARTIAL.value
_STALE = SourceStatus.STALE.value
_MISSING = SourceStatus.MISSING.value

# (feature_key, exchange, channel, ttl_ms) for the fast-grid state features.
_FAST_STATE = (
    ("delta_perp_mid", "delta", "ticker", TTL_DELTA_MS),
    ("delta_perp_bbo_spread_pct", "delta", "ticker", TTL_DELTA_MS),
    ("delta_book_imbalance", "delta", "orderbook", TTL_DELTA_MS),
    ("delta_l1_microprice_dev", "delta", "orderbook", TTL_DELTA_MS),
    ("delta_l1_queue_pressure", "delta", "orderbook", TTL_DELTA_MS),
    ("deribit_perp_mid", "deribit", "ticker", TTL_DERIBIT_MS),
    ("deribit_perp_bbo_spread_pct", "deribit", "ticker", TTL_DERIBIT_MS),
    ("deribit_book_imbalance", "deribit", "orderbook", TTL_DERIBIT_MS),
)

# (feature_key, exchange, ttl_ms, is_cvd) for the fast-grid flow features.
_FAST_FLOW = (
    ("delta_tape_cvd_1s", "delta", TTL_TAPE_MS, True),
    ("delta_tape_velocity_1s", "delta", TTL_TAPE_MS, False),
    ("deribit_tape_cvd_1s", "deribit", TTL_TAPE_MS, True),
    ("deribit_tape_velocity_1s", "deribit", TTL_TAPE_MS, False),
)

# (feature_key, options_metric_key) for the options-grid state features.
_OPT_KEYS = (
    ("deribit_atm_iv", "atm_iv"),
    ("deribit_net_oi_usd", "net_oi_usd"),
    ("deribit_call_volume_ratio", "call_volume_ratio"),
    ("deribit_gamma_flip", "gamma_flip"),
    ("deribit_net_gex_usd", "net_gex_usd"),
)

# Feature keys affected by a late-arriving fast event of a given (exchange, channel).
_FAST_FEATURE_KEYS = {
    ("delta", "ticker"): ("delta_perp_mid", "delta_perp_bbo_spread_pct"),
    ("delta", "orderbook"): (
        "delta_book_imbalance",
        "delta_ofi_l1_snapshot_proxy_1s",
        "delta_ofi_proxy_accel_1s",
        "delta_l1_microprice_dev",
        "delta_l1_queue_pressure",
        "delta_sweep_l1_touch_progress_1s",
        "delta_sweep_evidence_proxy_1s",
        "delta_ofi_l1_snapshot_proxy_robust_z_1s",
        "delta_l1_microprice_dev_robust_z_1s",
    ),
    ("delta", "trade"): (
        "delta_tape_cvd_1s",
        "delta_tape_velocity_1s",
        "delta_sweep_aggressive_count_1s",
        "delta_sweep_evidence_proxy_1s",
    ),
    ("deribit", "ticker"): ("deribit_perp_mid", "deribit_perp_bbo_spread_pct"),
    ("deribit", "orderbook"): ("deribit_book_imbalance",),
    ("deribit", "trade"): ("deribit_tape_cvd_1s", "deribit_tape_velocity_1s"),
}

_OPT_FEATURE_KEYS = tuple(fk for fk, _ in _OPT_KEYS)


def _bucket(ts: float, grid: int) -> float:
    return float((int(ts) // grid) * grid)


def _ticker_metrics(p: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    bid = float(p.get("bid") or 0.0)
    ask = float(p.get("ask") or 0.0)
    last = float(p.get("last") or 0.0)
    mark = float(p.get("mark_price") or 0.0)
    index = float(p.get("index_price") or 0.0)
    mid = (bid + ask) / 2.0 if bid > 0 and ask > 0 else (mark or last or index or 0.0)
    spread = None
    if bid > 0 and ask > 0 and mid > 0:
        spread = (ask - bid) / mid * 100.0
    return (mid if mid > 0 else None), spread


def _book_imbalance(p: Dict[str, Any]) -> Optional[float]:
    bids = p.get("bids") or []
    asks = p.get("asks") or []
    bd = sum(float(lvl[1]) for lvl in bids if isinstance(lvl, (list, tuple)) and len(lvl) >= 2)
    ad = sum(float(lvl[1]) for lvl in asks if isinstance(lvl, (list, tuple)) and len(lvl) >= 2)
    if bd + ad <= 0:
        return None
    return (bd - ad) / (bd + ad)


def _trade_flow(p: Dict[str, Any]) -> Tuple[float, float]:
    notional = float(p.get("notional") or 0.0)
    if notional <= 0:
        notional = float(p.get("price") or 0.0) * float(p.get("amount") or 0.0)
    side = str(p.get("side") or "").lower()
    sign = 1.0 if side == "buy" else (-1.0 if side == "sell" else 0.0)
    return sign * notional, abs(notional)


def _funding_value(p: Dict[str, Any]) -> float:
    return float(p.get("rate") or 0.0)


def _oi_value(p: Dict[str, Any]) -> float:
    v = p.get("oi_usd")
    if v is None:
        v = p.get("oi")
    return float(v or 0.0)


def _options_metrics(p: Dict[str, Any]) -> Dict[str, Any]:
    """Compute all five options-grid metrics from one Deribit options snapshot."""
    strikes = p.get("strikes") or []
    spot = float(p.get("spot_ref") or 0.0)
    mult = float(OPTION_MULTIPLIER)

    call_oi_usd = 0.0
    put_oi_usd = 0.0
    call_vol = 0.0
    put_vol = 0.0
    for s in strikes:
        if s.get("opt_type") == "call":
            call_oi_usd += float(s.get("oi_usd") or 0.0)
            call_vol += float(s.get("volume_usd") or 0.0)
        else:
            put_oi_usd += float(s.get("oi_usd") or 0.0)
            put_vol += float(s.get("volume_usd") or 0.0)
    net_oi = call_oi_usd - put_oi_usd
    total_vol = call_vol + put_vol
    ratio = ((call_vol - put_vol) / total_vol) if total_vol > 0 else 0.0

    # ATM IV: calls with IV > 0 nearest spot (top 3, averaged).
    calls = [s for s in strikes if s.get("opt_type") == "call" and float(s.get("iv") or 0.0) > 0]
    atm_iv: Optional[float] = None
    if calls and spot > 0:
        calls_sorted = sorted(calls, key=lambda s: abs(float(s.get("strike") or 0.0) - spot))
        ivs = [float(s.get("iv") or 0.0) for s in calls_sorted[:3]]
        if ivs:
            atm_iv = sum(ivs) / len(ivs)

    # Net GEX + gamma flip (dealer-short assumption, frozen).
    net_gex: Optional[float] = None
    gamma_flip: Optional[float] = None
    if spot > 0:
        rows = []
        for s in strikes:
            strike = float(s.get("strike") or 0.0)
            gamma = float(s.get("gamma") or 0.0)
            oi = float(s.get("oi") or 0.0)
            sign = -1.0 if s.get("opt_type") == "call" else 1.0
            rows.append((strike, sign * gamma * oi * mult * spot * spot))
        rows.sort(key=lambda x: x[0])
        cum = 0.0
        prev_strike: Optional[float] = None
        prev_cum: Optional[float] = None
        flip: Optional[float] = None
        for strike, gex in rows:
            new_cum = cum + gex
            if prev_cum is not None and prev_strike is not None and flip is None:
                if (prev_cum > 0 > new_cum) or (prev_cum < 0 < new_cum):
                    denom = prev_cum - new_cum
                    if abs(denom) > 1e-12:
                        frac = prev_cum / denom
                        flip = prev_strike + frac * (strike - prev_strike)
            prev_strike = strike
            prev_cum = new_cum
            cum = new_cum
        net_gex = cum
        gamma_flip = flip

    return {
        "atm_iv": atm_iv,
        "net_oi_usd": net_oi,
        "call_volume_ratio": ratio,
        "net_gex_usd": net_gex,
        "gamma_flip": gamma_flip,
    }


def _new_flow() -> Dict[str, Any]:
    return {"signed": 0.0, "volume": 0.0, "count": 0, "dup": 0, "event_ts": 0.0, "seq": 0}


def _new_ofi() -> Dict[str, Any]:
    return {"sum_e": 0.0, "n": 0, "event_ts": 0.0, "seq": 0, "lag": None, "src_ts": None}


def _new_sweep() -> Dict[str, Any]:
    return {
        "n_buy": 0,
        "n_sell": 0,
        "n_side_unknown": 0,
        "n_bid_up": 0,
        "n_bid_dn": 0,
        "n_ask_dn": 0,
        "n_ask_up": 0,
        "n_l1_progress": 0,
        "first_mid": None,
        "last_mid": None,
        "saw_trade": False,
        "saw_l1": False,
        "event_ts": 0.0,
        "seq": 0,
    }


def _new_robust_hist() -> Deque[float]:
    return deque(maxlen=ROBUST_WINDOW_N)


_OFI_Z_K = "delta_ofi_l1_snapshot_proxy_robust_z_1s"
_MP_Z_K = "delta_l1_microprice_dev_robust_z_1s"
_SWEEP_AGG_K = "delta_sweep_aggressive_count_1s"
_SWEEP_TOUCH_K = "delta_sweep_l1_touch_progress_1s"
_SWEEP_EV_K = "delta_sweep_evidence_proxy_1s"
_ROBUST_HIST_KEYS = (_OFI_Z_K, _MP_Z_K)


def _combine(a: str, b: str) -> str:
    if a == _REAL and b == _REAL:
        return _REAL
    if a == _REAL or b == _REAL:
        return _PARTIAL
    if a == _MISSING and b == _MISSING:
        return _MISSING
    return _STALE


class FeatureBuilder:
    def __init__(self) -> None:
        self._watermark = 0.0
        self._last_seq = 0
        self._states: Dict[str, Dict[str, Any]] = {}

    # ── State helpers ─────────────────────────────────────────────────────────
    @staticmethod
    def _new_state(underlying: str) -> Dict[str, Any]:
        return {
            "underlying": underlying,
            "fast_open": None,          # current fast-grid bucket_ts (or None)
            "fast_vals": {},            # feature_key -> {value,event_ts,seq,lag,src_ts}
            "fast_flows": {},           # exchange -> {signed,volume,count,dup,event_ts,seq}
            "fast_gap": {},             # (exchange, channel) -> sticky gap flag
            "transition_break": {},     # (exchange, channel) -> BBO continuity broken
            "last_trade_ts": {},        # exchange -> last trade event_ts
            "l1_prev": {},              # exchange -> last accepted L1Quote (not bucket-scoped)
            "ofi_acc": {},              # exchange -> current-bucket OFI accumulator
            "prev_ofi_closed": {},      # exchange -> last REAL closed OFI value (or absent)
            "sweep_acc": {},            # exchange -> current-bucket sweep PROXY accumulator
            "robust_hist": {            # past-only closed REAL series for robust z
                "delta_ofi_l1_snapshot_proxy_robust_z_1s": _new_robust_hist(),
                "delta_l1_microprice_dev_robust_z_1s": _new_robust_hist(),
            },
            "aliases": {},              # alias_group -> {count,signed,volume,event_ts,seq}
            "seen": set(),              # feature_keys ever seen for this underlying
            "opt_open": None,           # current options-grid bucket_ts (or None)
            "opt": None,                # latest options metrics + meta
            "opt_gap": False,
        }

    def invalidate_transition_continuity(self, st: Dict[str, Any], exchange: str, channel: str) -> None:
        """Mark that L1/book transitions must not bridge this gap/reconnect."""
        st["transition_break"][(exchange, channel)] = True
        if channel == "orderbook":
            # Gap/reconnect: drop event-transition state AND count-based robust
            # windows (unweighted n-history would silently span a time hole).
            self._break_delta_l1_continuity(st, exchange, reset_robust=True)

    @staticmethod
    def _break_delta_l1_continuity(
        st: Dict[str, Any], exchange: str, *, reset_robust: bool = False,
    ) -> None:
        """Drop prev L1, in-bucket OFI/sweep acc, and accel baseline.

        reset_robust: True on gap/reconnect only. A single invalid L1 must
        not delete the rolling REAL distribution (that is a location/scale
        baseline, not an event-to-event difference).
        """
        st["l1_prev"][exchange] = None
        st["prev_ofi_closed"].pop(exchange, None)
        st["ofi_acc"].pop(exchange, None)
        st["sweep_acc"].pop(exchange, None)
        if reset_robust and exchange == "delta":
            for fk in _ROBUST_HIST_KEYS:
                st["robust_hist"][fk] = _new_robust_hist()

    def _reset_fast(self, st: Dict[str, Any]) -> None:
        st["fast_vals"].clear()
        st["fast_flows"].clear()
        st["aliases"].clear()
        st["ofi_acc"].clear()
        st["sweep_acc"].clear()

    # ── Row emission ──────────────────────────────────────────────────────────
    def _make_row(
        self,
        st: Dict[str, Any],
        feature_key: str,
        bucket_ts: float,
        value: Optional[float],
        status: str,
        reason: str,
        event_ts: float,
        seq: int,
        lag: Optional[float],
        src_ts: Optional[float],
        payload: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        spec = MANIFEST_BY_KEY[feature_key]
        return {
            "feature_key": feature_key,
            "feature_version": spec.feature_version,
            "underlying": st["underlying"],
            "exchange": spec.precedence,
            "bucket_ts_ms": float(bucket_ts),
            "event_ts_ms": float(event_ts),
            "seq_global": int(seq),
            "value": None if value is None else float(value),
            "value_text": None,
            "status": status,
            "status_reason": reason,
            "src_lag_ms": None if lag is None else float(lag),
            "source_ts_ms": None if src_ts is None else float(src_ts),
            "payload": payload or {},
            "updated_by_seq": int(seq),
        }

    def _state_status(self, st, exchange, channel, rec, ttl, now):
        if st["fast_gap"].get((exchange, channel)):
            return _STALE, "GAP"
        if rec is None:
            return _MISSING, "MISSING"
        if (now - rec["event_ts"]) > ttl:
            return _STALE, "AGE"
        return _REAL, ""

    def _flow_status(self, st, exchange, rec, ttl, now):
        if st["fast_gap"].get((exchange, "trade")):
            return _STALE, "GAP"
        last_ts = st["last_trade_ts"].get(exchange)
        if last_ts is None or (now - last_ts) > ttl:
            return _STALE, "AGE"
        return _REAL, ""

    def _late_record(self, st, row, feature_key, bucket_ts):
        return {
            "seq_global": int(row["seq_global"]),
            "feature_key": feature_key,
            "underlying": st["underlying"],
            "target_bucket": float(bucket_ts),
            "event_ts_ms": float(row["event_ts_ms"] or 0.0),
            "payload": json.dumps(
                {"exchange": row["exchange"], "channel": row["channel"], "raw": row["payload"]},
                sort_keys=True,
            ),
        }

    # ── Fast-grid bucket emission ─────────────────────────────────────────────
    def _emit_fast_bucket(self, st, bucket_ts, out, now):
        vals = st["fast_vals"]
        flows = st["fast_flows"]
        gap = st["fast_gap"]
        seen = st["seen"]

        # Fold pending Delta alias groups into the delta flow accumulator once.
        if st["aliases"]:
            f = flows.setdefault("delta", _new_flow())
            sw = st["sweep_acc"].setdefault("delta", _new_sweep())
            for e in st["aliases"].values():
                f["signed"] += e["signed"]
                f["volume"] += e["volume"]
                f["count"] += 1
                f["dup"] += (e["count"] - 1)
                f["event_ts"] = max(f["event_ts"], e["event_ts"])
                f["seq"] = max(f["seq"], e["seq"])
                sw["saw_trade"] = True
                sw["event_ts"] = max(sw["event_ts"], e["event_ts"])
                sw["seq"] = max(sw["seq"], e["seq"])
                side = str(e.get("side") or "").lower()
                if side == "buy":
                    sw["n_buy"] += 1
                elif side == "sell":
                    sw["n_sell"] += 1
                else:
                    sw["n_side_unknown"] += 1
            st["aliases"].clear()

        for fk, ex, ch, ttl in _FAST_STATE:
            rec = vals.get(fk)
            if rec is None:
                if fk in seen:
                    out.append(self._make_row(
                        st, fk, bucket_ts, None, _MISSING, "MISSING",
                        bucket_ts, self._last_seq, None, None, {},
                    ))
                continue
            status, reason = self._state_status(st, ex, ch, rec, ttl, now)
            if rec.get("invalid_l1") and rec.get("value") is None:
                status, reason = _MISSING, "INVALID_BOOK"
            payload = dict(rec.get("payload") or {})
            if rec.get("transition_break"):
                payload["transition_break"] = True
            out.append(self._make_row(
                st, fk, bucket_ts, rec["value"], status, reason,
                rec["event_ts"], rec["seq"], rec["lag"], rec["src_ts"], payload,
            ))

        for fk, ex, ttl, is_cvd in _FAST_FLOW:
            if fk not in seen:
                continue
            rec = flows.get(ex)
            last_ts = st["last_trade_ts"].get(ex)
            if rec is not None:
                status, reason = self._flow_status(st, ex, rec, ttl, now)
                value = rec["signed"] if is_cvd else rec["volume"]
                cnt = rec["count"]
                dup = rec["dup"]
                evt = rec["event_ts"] or bucket_ts
                seq = rec["seq"] or self._last_seq
            elif gap.get((ex, "trade")):
                status, reason = _STALE, "GAP"
                value = None
                cnt = dup = 0
                evt = bucket_ts
                seq = self._last_seq
            elif last_ts is None:
                status, reason = _MISSING, "MISSING"
                value = None
                cnt = dup = 0
                evt = bucket_ts
                seq = self._last_seq
            elif (now - last_ts) > ttl:
                status, reason = _STALE, "AGE"
                value = None
                cnt = dup = 0
                evt = bucket_ts
                seq = self._last_seq
            else:
                # Last trade is still fresh and this bucket had no prints → verified zero.
                status, reason = _REAL, ""
                value = 0.0
                cnt = dup = 0
                evt = bucket_ts
                seq = self._last_seq
            out.append(self._make_row(
                st, fk, bucket_ts, value, status, reason,
                evt, seq, None, None, {"count": cnt, "dup_count": dup},
            ))

        # Derived: composite_cvd_1s (0.70*delta + 0.30*deribit).
        if "delta_tape_cvd_1s" in seen or "deribit_tape_cvd_1s" in seen:
            d = flows.get("delta")
            r = flows.get("deribit")
            d_st, _ = self._flow_status(st, "delta", d, TTL_TAPE_MS, now)
            r_st, _ = self._flow_status(st, "deribit", r, TTL_TAPE_MS, now)
            comb = _combine(d_st, r_st)
            value = None
            if d_st == _REAL and r_st == _REAL and d is not None and r is not None:
                value = CVD_DELTA_W * d["signed"] + CVD_DERIBIT_W * r["signed"]
            out.append(self._make_row(
                st, "composite_cvd_1s", bucket_ts, value, comb,
                "" if comb == _REAL else comb, bucket_ts, self._last_seq, None, None, {},
            ))

        # Derived: xex_perp_price_discrepancy_pct.
        if "delta_perp_mid" in seen and "deribit_perp_mid" in seen:
            dm = vals.get("delta_perp_mid")
            rm = vals.get("deribit_perp_mid")
            d_st, _ = self._state_status(st, "delta", "ticker", dm, TTL_DELTA_MS, now)
            r_st, _ = self._state_status(st, "deribit", "ticker", rm, TTL_DERIBIT_MS, now)
            comb = _combine(d_st, r_st)
            value = None
            if (d_st == _REAL and r_st == _REAL and dm is not None and rm is not None
                    and dm.get("value") is not None and rm.get("value") not in (None, 0.0)):
                value = (dm["value"] - rm["value"]) / abs(rm["value"]) * 100.0
            out.append(self._make_row(
                st, "xex_perp_price_discrepancy_pct", bucket_ts, value, comb,
                "" if comb == _REAL else comb, bucket_ts, self._last_seq, None, None, {},
            ))

        self._emit_delta_ofi(st, bucket_ts, out, now)
        self._emit_delta_sweep(st, bucket_ts, out, now)

    def _emit_delta_ofi(self, st, bucket_ts, out, now):
        if "delta_ofi_l1_snapshot_proxy_1s" not in st["seen"]:
            return
        acc = st["ofi_acc"].get("delta")
        n = int(acc["n"]) if acc is not None else 0
        gap = bool(st["fast_gap"].get(("delta", "orderbook")))
        if n > 0 and acc is not None:
            rec = {
                "event_ts": acc["event_ts"] or bucket_ts,
                "seq": acc["seq"] or self._last_seq,
                "lag": acc.get("lag"),
                "src_ts": acc.get("src_ts"),
            }
            status, reason = self._state_status(
                st, "delta", "orderbook", rec, TTL_DELTA_MS, now,
            )
            value = float(acc["sum_e"])
            evt = rec["event_ts"]
            seq = rec["seq"]
            lag = rec["lag"]
            src_ts = rec["src_ts"]
        elif gap:
            status, reason = _STALE, "GAP"
            value = None
            evt, seq, lag, src_ts = bucket_ts, self._last_seq, None, None
        else:
            status, reason = _MISSING, "MISSING"
            value = None
            evt, seq, lag, src_ts = bucket_ts, self._last_seq, None, None
        ofi_pl = ofi_payload_extras(n_transitions=n)
        out.append(self._make_row(
            st, "delta_ofi_l1_snapshot_proxy_1s", bucket_ts, value, status, reason,
            evt, seq, lag, src_ts, ofi_pl,
        ))

        prev = st["prev_ofi_closed"].get("delta")
        accel_ok = status == _REAL and value is not None and prev is not None
        if accel_ok:
            accel_val = float(value) - float(prev)
            a_status, a_reason = _REAL, ""
        else:
            accel_val = None
            a_status, a_reason = _MISSING, "MISSING"
        a_pl = {
            "provenance": PROVENANCE_PROXY,
            "clock_class": CLOCK_CLASS,
            "prev_ofi": prev,
            "cur_ofi": value,
        }
        out.append(self._make_row(
            st, "delta_ofi_proxy_accel_1s", bucket_ts, accel_val, a_status, a_reason,
            evt, seq, None, None, a_pl,
        ))
        if status == _REAL and value is not None:
            st["prev_ofi_closed"]["delta"] = float(value)
        else:
            st["prev_ofi_closed"].pop("delta", None)

        self._emit_robust_z(
            st, _OFI_Z_K, value, status, bucket_ts, out, evt, seq,
            extra_payload={"source": "delta_ofi_l1_snapshot_proxy_1s",
                           "provenance": PROVENANCE_PROXY},
        )
        mp_rec = st["fast_vals"].get("delta_l1_microprice_dev")
        mp_val = None if mp_rec is None else mp_rec.get("value")
        if mp_rec is None:
            mp_st = _MISSING
        elif mp_rec.get("invalid_l1") and mp_val is None:
            mp_st = _MISSING
        else:
            mp_st, _ = self._state_status(
                st, "delta", "orderbook", mp_rec, TTL_DELTA_MS, now,
            )
        self._emit_robust_z(
            st, _MP_Z_K, mp_val, mp_st, bucket_ts, out, evt, seq,
            extra_payload={"source": "delta_l1_microprice_dev",
                           "provenance": PROVENANCE_DERIVED},
        )

    def _emit_robust_z(
        self, st, z_key, x_t, src_status, bucket_ts, out, evt, seq, extra_payload,
    ) -> None:
        if z_key not in st["seen"]:
            return
        spec = MANIFEST_BY_KEY[z_key]
        if spec.window_n is None or spec.min_obs is None:
            raise RuntimeError(
                f"{z_key} requires hashed window_n and min_obs on FeatureSpec"
            )
        window_n = int(spec.window_n)
        min_obs = int(spec.min_obs)
        hist = st["robust_hist"][z_key]
        pl = {
            "clock_class": CLOCK_CLASS,
            "window_n": window_n,
            "min_obs": min_obs,
            "scale": ROBUST_Z_SCALE,
            "n_hist": len(hist),
            **extra_payload,
        }
        if src_status != _REAL or x_t is None:
            out.append(self._make_row(
                st, z_key, bucket_ts, None, _MISSING, "MISSING",
                evt, seq, None, None, pl,
            ))
            return
        rz = robust_z_past_only(
            list(hist), x_t, window_n=window_n, min_obs=min_obs,
        )
        pl.update({
            "median_past": rz.median_past,
            "mad_past": rz.mad_past,
            "n_hist": rz.n_hist,
        })
        if rz.z is None:
            out.append(self._make_row(
                st, z_key, bucket_ts, None, _MISSING, rz.reason or "MISSING",
                evt, seq, None, None, pl,
            ))
        else:
            out.append(self._make_row(
                st, z_key, bucket_ts, rz.z, _REAL, "",
                evt, seq, None, None, pl,
            ))
        hist.append(float(x_t))

    def _emit_delta_sweep(self, st, bucket_ts, out, now) -> None:
        seen = st["seen"]
        if not ({_SWEEP_AGG_K, _SWEEP_TOUCH_K, _SWEEP_EV_K} & seen):
            return
        acc = st["sweep_acc"].get("delta") or _new_sweep()
        gap_ob = bool(st["fast_gap"].get(("delta", "orderbook")))
        gap_tr = bool(st["fast_gap"].get(("delta", "trade")))
        last_ts = st["last_trade_ts"].get("delta")
        n_buy = int(acc["n_buy"])
        n_sell = int(acc["n_sell"])
        n_unk = int(acc["n_side_unknown"])
        classified = n_buy + n_sell
        evt = acc["event_ts"] or bucket_ts
        seq = acc["seq"] or self._last_seq

        agg_val: Optional[float] = None
        agg_st, agg_rs = _MISSING, "MISSING"
        if _SWEEP_AGG_K in seen:
            if gap_tr:
                agg_st, agg_rs = _STALE, "GAP"
            elif classified > 0:
                agg_val = float(n_buy - n_sell)
                agg_st, agg_rs = _REAL, ""
            elif acc["saw_trade"] and n_unk > 0:
                agg_st, agg_rs = _MISSING, "UNCLASSIFIED_SIDE"
            elif last_ts is None:
                agg_st, agg_rs = _MISSING, "MISSING"
            elif (now - last_ts) > TTL_TAPE_MS:
                agg_st, agg_rs = _STALE, "AGE"
            else:
                # Fresh tape channel, no prints this bucket → verified zero count.
                agg_val = 0.0
                agg_st, agg_rs = _REAL, ""
            out.append(self._make_row(
                st, _SWEEP_AGG_K, bucket_ts, agg_val, agg_st, agg_rs,
                evt, seq, None, None,
                {
                    "n_buy": n_buy, "n_sell": n_sell, "n_side_unknown": n_unk,
                    "clock_class": CLOCK_CLASS, "provenance": PROVENANCE_PROXY,
                    "unit": "signed_print_count",
                },
            ))

        touch_val: Optional[float] = None
        touch_st, touch_rs = _MISSING, "MISSING"
        mid_delta: Optional[float] = None
        if _SWEEP_TOUCH_K in seen:
            if gap_ob:
                touch_st, touch_rs = _STALE, "GAP"
            elif int(acc["n_l1_progress"]) > 0:
                touch_val = float(signed_touch_progress(
                    acc["n_bid_up"], acc["n_bid_dn"],
                    acc["n_ask_dn"], acc["n_ask_up"],
                ))
                touch_st, touch_rs = _REAL, ""
                if acc["first_mid"] is not None and acc["last_mid"] is not None:
                    mid_delta = float(acc["last_mid"]) - float(acc["first_mid"])
            out.append(self._make_row(
                st, _SWEEP_TOUCH_K, bucket_ts, touch_val, touch_st, touch_rs,
                evt, seq, None, None,
                {
                    "n_bid_up": acc["n_bid_up"], "n_bid_dn": acc["n_bid_dn"],
                    "n_ask_dn": acc["n_ask_dn"], "n_ask_up": acc["n_ask_up"],
                    "n_l1_progress": acc["n_l1_progress"],
                    "first_mid": acc["first_mid"], "last_mid": acc["last_mid"],
                    "mid_delta": mid_delta,
                    "clock_class": CLOCK_CLASS, "provenance": PROVENANCE_PROXY,
                    "unit": "signed_touch_count",
                },
            ))

        if _SWEEP_EV_K in seen:
            coinc_in_agg = agg_val if agg_st == _REAL else None
            coinc_in_touch = touch_val if touch_st == _REAL else None
            coinc_mid = mid_delta if touch_st == _REAL else None
            ev_val, ev_reason = sweep_coincidence(coinc_in_agg, coinc_in_touch, coinc_mid)
            ev_st = _REAL if ev_val is not None else _MISSING
            if gap_ob or gap_tr:
                ev_val, ev_st, ev_reason = None, _STALE, "GAP"
            out.append(self._make_row(
                st, _SWEEP_EV_K, bucket_ts, ev_val, ev_st, ev_reason if ev_st != _REAL else "",
                evt, seq, None, None,
                {
                    "agg_signed": coinc_in_agg,
                    "touch_signed": coinc_in_touch,
                    "mid_delta": coinc_mid,
                    "clock_class": CLOCK_CLASS, "provenance": PROVENANCE_PROXY,
                    "unit": "coincidence_sign",
                },
            ))

    def _apply_delta_l1(self, st, payload, event_ts, seq, row, extra, base):
        """Update Delta L1 state features and OFI accumulator. No tape in OFI."""
        l1 = parse_l1(payload)
        payload_break = bool(payload.get("transition_break"))
        broke = bool(extra.get("transition_break")) or payload_break
        st["seen"].update((
            "delta_l1_microprice_dev",
            "delta_l1_queue_pressure",
            "delta_ofi_l1_snapshot_proxy_1s",
            "delta_ofi_proxy_accel_1s",
            _SWEEP_TOUCH_K,
            _SWEEP_EV_K,
            _OFI_Z_K,
            _MP_Z_K,
        ))
        if l1 is None:
            # Invalid L1 is untrusted continuity (OFI.md: drop undefined size/locked).
            # Do not let Valid A -> Invalid B -> Valid C difference C against A,
            # and do not keep a pre-invalid OFI sum or accel baseline.
            self._break_delta_l1_continuity(st, "delta")
            st["transition_break"][("delta", "orderbook")] = True
            pl = {
                "provenance": "DERIVED",
                "clock_class": CLOCK_CLASS,
                "continuity_break": True,
            }
            st["fast_vals"]["delta_l1_microprice_dev"] = {
                **base, "value": None, "invalid_l1": True, **extra,
                "payload": {**pl, "representation": MICROPRICE_REPRESENTATION},
            }
            st["fast_vals"]["delta_l1_queue_pressure"] = {
                **base, "value": None, "invalid_l1": True, **extra,
                "payload": dict(pl),
            }
            return
        extras = l1_payload_extras(l1)
        if extra.get("transition_break") or payload_break:
            extras["transition_break"] = True
        qp_pl = {k: v for k, v in extras.items() if k != "representation"}
        st["fast_vals"]["delta_l1_microprice_dev"] = {
            **base, "value": microprice_deviation(l1), **extra, "payload": extras,
        }
        st["fast_vals"]["delta_l1_queue_pressure"] = {
            **base, "value": queue_pressure(l1), **extra, "payload": qp_pl,
        }
        if broke:
            self._break_delta_l1_continuity(st, "delta")
            st["l1_prev"]["delta"] = l1
            sw = st["sweep_acc"].setdefault("delta", _new_sweep())
            sw["saw_l1"] = True
            sw["first_mid"] = (l1.pb + l1.pa) / 2.0
            sw["last_mid"] = sw["first_mid"]
            sw["event_ts"] = event_ts
            sw["seq"] = seq
            return
        prev = st["l1_prev"].get("delta")
        sw = st["sweep_acc"].setdefault("delta", _new_sweep())
        sw["saw_l1"] = True
        mid_now = (l1.pb + l1.pa) / 2.0
        if sw["first_mid"] is None:
            sw["first_mid"] = mid_now
        sw["last_mid"] = mid_now
        sw["event_ts"] = event_ts
        sw["seq"] = seq
        if prev is None:
            st["l1_prev"]["delta"] = l1
            return
        e = cks_l1_e(prev, l1)
        acc = st["ofi_acc"].setdefault("delta", _new_ofi())
        acc["sum_e"] += e
        acc["n"] += 1
        acc["event_ts"] = event_ts
        acc["seq"] = seq
        acc["lag"] = row.get("src_lag_ms")
        acc["src_ts"] = row.get("source_ts_ms")
        bu, bd, ad, au = l1_touch_increments(prev, l1)
        sw["n_bid_up"] += bu
        sw["n_bid_dn"] += bd
        sw["n_ask_dn"] += ad
        sw["n_ask_up"] += au
        sw["n_l1_progress"] += 1
        st["l1_prev"]["delta"] = l1

    def _advance_fast(self, st, b, row, out, late):
        open_b = st["fast_open"]
        if open_b is None:
            st["fast_open"] = b
            return
        if b < open_b:
            for fk in _FAST_FEATURE_KEYS.get((row["exchange"], row["channel"]), ()):
                late.append(self._late_record(st, row, fk, b))
            return
        if b == open_b:
            return
        # b > open_b: close open bucket at its own right edge, emit skipped
        # buckets as MISSING.
        self._emit_fast_bucket(st, open_b, out, open_b + GRID_FAST_MS)
        self._reset_fast(st)
        g = open_b + GRID_FAST_MS
        while g < b:
            self._emit_fast_bucket(st, g, out, g + GRID_FAST_MS)
            self._reset_fast(st)
            g += GRID_FAST_MS
        st["fast_open"] = b

    # ── Options-grid bucket emission ──────────────────────────────────────────
    def _emit_opt_bucket(self, st, bucket_ts, out, now):
        opt = st["opt"]
        seen = st["seen"]
        for fk, mkey in _OPT_KEYS:
            if fk not in seen:
                continue
            if opt is None:
                out.append(self._make_row(
                    st, fk, bucket_ts, None, _MISSING, "MISSING",
                    bucket_ts, self._last_seq, None, None, {},
                ))
                continue
            if st["opt_gap"]:
                status, reason = _STALE, "GAP"
            elif (now - opt["event_ts"]) > TTL_DERIBIT_MS:
                status, reason = _STALE, "AGE"
            else:
                status, reason = _REAL, ""
            out.append(self._make_row(
                st, fk, bucket_ts, opt["metrics"].get(mkey), status, reason,
                opt["event_ts"], opt["seq"], opt["lag"], opt["src_ts"], {},
            ))

    def _advance_opt(self, st, b, row, out, late):
        open_b = st["opt_open"]
        if open_b is None:
            st["opt_open"] = b
            return
        if b < open_b:
            for fk in _OPT_FEATURE_KEYS:
                late.append(self._late_record(st, row, fk, b))
            return
        if b == open_b:
            return
        self._emit_opt_bucket(st, open_b, out, open_b + GRID_OPTIONS_MS)
        st["opt"] = None
        g = open_b + GRID_OPTIONS_MS
        while g < b:
            self._emit_opt_bucket(st, g, out, g + GRID_OPTIONS_MS)
            st["opt"] = None
            g += GRID_OPTIONS_MS
        st["opt_open"] = b

    # ── Raw-row application ───────────────────────────────────────────────────
    def _apply_fast_event(self, st, exchange, channel, payload, event_ts, seq, row):
        st["fast_gap"][(exchange, channel)] = False
        broke = bool(st["transition_break"].pop((exchange, channel), False))
        extra = {"transition_break": True} if broke else {}
        base = {
            "event_ts": event_ts, "seq": seq,
            "lag": row.get("src_lag_ms"), "src_ts": row.get("source_ts_ms"),
        }
        if channel == "ticker":
            mid, spread = _ticker_metrics(payload)
            if exchange == "delta":
                st["fast_vals"]["delta_perp_mid"] = {**base, "value": mid, **extra}
                st["fast_vals"]["delta_perp_bbo_spread_pct"] = {**base, "value": spread, **extra}
                st["seen"].update(("delta_perp_mid", "delta_perp_bbo_spread_pct"))
            else:
                st["fast_vals"]["deribit_perp_mid"] = {**base, "value": mid, **extra}
                st["fast_vals"]["deribit_perp_bbo_spread_pct"] = {**base, "value": spread, **extra}
                st["seen"].update(("deribit_perp_mid", "deribit_perp_bbo_spread_pct"))
        elif channel == "orderbook":
            imb = _book_imbalance(payload)
            fk = "delta_book_imbalance" if exchange == "delta" else "deribit_book_imbalance"
            st["fast_vals"][fk] = {**base, "value": imb, **extra}
            st["seen"].add(fk)
            if exchange == "delta":
                self._apply_delta_l1(st, payload, event_ts, seq, row, extra, base)
        elif channel == "trade":
            signed, avol = _trade_flow(payload)
            st["last_trade_ts"][exchange] = event_ts
            if exchange == "delta":
                st["seen"].update((
                    "delta_tape_cvd_1s", "delta_tape_velocity_1s",
                    _SWEEP_AGG_K, _SWEEP_EV_K,
                ))
                side = str(payload.get("side") or "").lower()
                ag = row.get("alias_group")
                if ag:
                    e = st["aliases"].setdefault(
                        ag, {"count": 0, "signed": 0.0, "volume": 0.0,
                             "event_ts": 0.0, "seq": 0, "side": ""}
                    )
                    e["count"] += 1
                    e["signed"] = signed
                    e["volume"] = avol
                    e["event_ts"] = event_ts
                    e["seq"] = seq
                    e["side"] = side
                    return
                sw = st["sweep_acc"].setdefault("delta", _new_sweep())
                sw["saw_trade"] = True
                sw["event_ts"] = event_ts
                sw["seq"] = seq
                if side == "buy":
                    sw["n_buy"] += 1
                elif side == "sell":
                    sw["n_sell"] += 1
                else:
                    sw["n_side_unknown"] += 1
            else:
                st["seen"].update(("deribit_tape_cvd_1s", "deribit_tape_velocity_1s"))
            f = st["fast_flows"].setdefault(exchange, _new_flow())
            f["signed"] += signed
            f["volume"] += avol
            f["count"] += 1
            f["event_ts"] = max(f["event_ts"], event_ts)
            f["seq"] = seq

    def _apply_opt_event(self, st, payload, event_ts, seq, row):
        st["opt_gap"] = False
        st["opt"] = {
            "metrics": _options_metrics(payload),
            "event_ts": event_ts, "seq": seq,
            "lag": row.get("src_lag_ms"), "src_ts": row.get("source_ts_ms"),
        }
        st["seen"].update(_OPT_FEATURE_KEYS)

    def _eventdriven_key(self, exchange, channel):
        return f"{exchange}_funding_rate" if channel == "funding" else f"{exchange}_oi_usd"

    def _apply_eventdriven(self, st, exchange, channel, payload, event_ts, seq, row, out):
        st["fast_gap"][(exchange, channel)] = False
        fk = self._eventdriven_key(exchange, channel)
        st["seen"].add(fk)
        value = _funding_value(payload) if channel == "funding" else _oi_value(payload)
        out.append(self._make_row(
            st, fk, event_ts, value, _REAL, "",
            event_ts, seq, row.get("src_lag_ms"), row.get("source_ts_ms"), {},
        ))

    def _apply_row(self, st, row, out, late):
        exchange = row["exchange"]
        channel = row["channel"]
        kind = row["kind"]
        symbol = row["symbol"]
        underlying = st["underlying"]
        event_ts = float(row["event_ts_ms"] or 0.0)
        seq = int(row["seq_global"])

        self._watermark = max(self._watermark, event_ts, float(row.get("ingest_ts_ms") or 0.0))
        self._last_seq = max(self._last_seq, seq)

        under = row["underlying"] == underlying
        is_delta_under = exchange == "delta" and under
        is_deribit_under = exchange == "deribit" and under
        is_delta_canon = is_delta_under and symbol == DELTA_PERP.get(underlying)
        is_deribit_canon = is_deribit_under and symbol == DERIBIT_PERP.get(underlying)
        is_drb_opt = exchange == "deribit" and channel == "options" and under

        # Gap markers: set sticky flags and close affected buckets.
        if kind == "gap":
            if channel == "trade" and (is_delta_under or is_deribit_canon):
                b = _bucket(event_ts, GRID_FAST_MS)
                self._advance_fast(st, b, row, out, late)
                st["fast_gap"][(exchange, "trade")] = True
                self.invalidate_transition_continuity(st, exchange, "trade")
            elif channel in ("ticker", "orderbook") and (is_delta_canon or is_deribit_canon):
                b = _bucket(event_ts, GRID_FAST_MS)
                self._advance_fast(st, b, row, out, late)
                st["fast_gap"][(exchange, channel)] = True
                self.invalidate_transition_continuity(st, exchange, channel)
            elif channel in ("funding", "oi") and (is_delta_canon or is_deribit_canon):
                fk = self._eventdriven_key(exchange, channel)
                st["seen"].add(fk)
                out.append(self._make_row(
                    st, fk, event_ts, None, _STALE, "GAP",
                    event_ts, seq, None, None, {},
                ))
            elif is_drb_opt:
                b = _bucket(event_ts, GRID_OPTIONS_MS)
                self._advance_opt(st, b, row, out, late)
                st["opt_gap"] = True
            return

        payload = json.loads(row["payload"]) if isinstance(row["payload"], str) else (row["payload"] or {})

        if channel == "trade" and (is_delta_under or is_deribit_canon):
            b = _bucket(event_ts, GRID_FAST_MS)
            self._advance_fast(st, b, row, out, late)
            self._apply_fast_event(st, exchange, channel, payload, event_ts, seq, row)
        elif channel in ("ticker", "orderbook") and (is_delta_canon or is_deribit_canon):
            b = _bucket(event_ts, GRID_FAST_MS)
            self._advance_fast(st, b, row, out, late)
            self._apply_fast_event(st, exchange, channel, payload, event_ts, seq, row)
        elif is_drb_opt:
            b = _bucket(event_ts, GRID_OPTIONS_MS)
            self._advance_opt(st, b, row, out, late)
            self._apply_opt_event(st, payload, event_ts, seq, row)
        elif channel in ("funding", "oi") and (is_delta_canon or is_deribit_canon):
            self._apply_eventdriven(st, exchange, channel, payload, event_ts, seq, row, out)

    # ── Public API ────────────────────────────────────────────────────────────
    def consume(
        self,
        rows: List[Dict[str, Any]],
        flush_ts: Optional[float] = None,
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Consume raw rows (sorted by seq_global) and return (snapshots, late_updates)."""
        out: List[Dict[str, Any]] = []
        late: List[Dict[str, Any]] = []
        for r in rows:
            underlying = r.get("underlying")
            if underlying not in ("BTC", "ETH"):
                continue
            st = self._states.get(underlying)
            if st is None:
                st = self._states[underlying] = self._new_state(underlying)
            self._apply_row(st, r, out, late)
        if flush_ts is not None:
            self._watermark = max(self._watermark, flush_ts)
            for st in self._states.values():
                self._flush_fast(st, out)
                self._flush_opt(st, out)
        return out, late

    def _flush_fast(self, st, out):
        open_b = st["fast_open"]
        if open_b is None:
            return
        # Close a bucket only once its right edge is LATE_TOLERANCE in the past
        # (i.e. the watermark has advanced past bucket_end by the tolerance).
        # Closing on the bucket *start* would shut the current bucket early and
        # misclassify still-in-window events as "late".
        while open_b + GRID_FAST_MS <= self._watermark - LATE_TOLERANCE_MS:
            self._emit_fast_bucket(st, open_b, out, open_b + GRID_FAST_MS)
            self._reset_fast(st)
            open_b += GRID_FAST_MS
        st["fast_open"] = open_b

    def _flush_opt(self, st, out):
        open_b = st["opt_open"]
        if open_b is None:
            return
        while open_b + GRID_OPTIONS_MS <= self._watermark - LATE_TOLERANCE_MS:
            self._emit_opt_bucket(st, open_b, out, open_b + GRID_OPTIONS_MS)
            st["opt"] = None
            open_b += GRID_OPTIONS_MS
        st["opt_open"] = open_b

    def seen_keys(self) -> Set[Tuple[str, str]]:
        seen: Set[Tuple[str, str]] = set()
        for underlying, st in self._states.items():
            for fk in st["seen"]:
                seen.add((fk, underlying))
        return seen

    def watermark(self) -> float:
        """Max event_ts_ms consumed so far (data watermark, NOT wall clock)."""
        return self._watermark

    def last_seq(self) -> int:
        return self._last_seq
