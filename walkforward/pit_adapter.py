"""Phase 6 — PIT adapter: canonical lake rows → the rows `features/three_pillar.py` consumes.

This module contains **no scoring and no feature business logic**. It only:

1. reads the stored canonical Parquet datasets (Polars, read-only, no network);
2. renames the canonical `*_utc` integer-millisecond columns to the flat
   `event_timestamp` / `receive_timestamp` keys the verified three-pillar
   consumers require;
3. validates units, ordering, duplicates, venue and instrument identity;
4. hoists the payload fields they read (`best_bid`/`best_ask` come from the
   canonical `bid_price`/`ask_price`; option bid/ask volume comes from
   `vendor_fields_json` when present).

The actual pillar logic is called, never re-implemented:
`options_flow_from_chain`, `perp_reference_features`, `execution_trigger`,
`basis_adjust_price`, and `ThreePillarState`.

Every returned row carries `receive_timestamp`, so `features.three_pillar._age_ok`
is the single freshness authority — a row that was not available at the decision
timestamp can never enter a decision.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import polars as pl

from features.three_pillar import (
    ThreePillarState,
    basis_adjust_price,
    execution_trigger,
    options_flow_from_chain,
    perp_reference_features,
)

LAKE_ROOT = Path("D:/Crypto_Algo_Resources/data/phase2/normalized")

# Canonical lake directories per pillar input.
DATASETS: Dict[str, str] = {
    "book": "delta/l2_orderbook",
    "delta_trades": "delta/trades",
    "options": "deribit/options_chain",
    "oi": "binance/futures_open_interest",
    "funding": "binance/futures_funding",
    "bybit_oi": "bybit/open_interest",
    "bybit_funding": "bybit/funding",
}

# The reference pillar may only be fed by Binance (primary) or Bybit (fallback).
REFERENCE_VENUES: Tuple[str, ...] = ("binance", "bybit")

# Sanity floor for millisecond epochs (2001-09-09T01:46:40Z). Anything smaller is
# seconds or microseconds and would silently shift every decision by decades.
MS_FLOOR = 1_000_000_000_000


class PitAdapterError(ValueError):
    """Raised when a stored row cannot satisfy the consumer contract."""


# ── primitive validation ─────────────────────────────────────────────────────
def to_ms(value: Any, *, what: str) -> int:
    """Coerce a stored timestamp to integer milliseconds and prove the unit."""
    if value is None:
        raise PitAdapterError(f"{what}: missing timestamp")
    try:
        ts = int(value)
    except (TypeError, ValueError) as exc:
        raise PitAdapterError(f"{what}: non-numeric timestamp {value!r}") from exc
    if ts < MS_FLOOR:
        raise PitAdapterError(
            f"{what}: timestamp {ts} is below the millisecond floor ({MS_FLOOR}) — "
            "unit is not milliseconds; refusing to guess"
        )
    return ts


def _payload(row: Mapping[str, Any]) -> Dict[str, Any]:
    raw = row.get("vendor_fields_json")
    if not raw:
        return {}
    if isinstance(raw, Mapping):
        return dict(raw)
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return dict(parsed) if isinstance(parsed, Mapping) else {}


def _f(value: Any) -> Optional[float]:
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None  # drop NaN


def _dedupe(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop exact duplicates on (event, receive, sequence, instrument, id)."""
    seen: set = set()
    out: List[Dict[str, Any]] = []
    for row in rows:
        key = (
            row["event_timestamp"],
            row["receive_timestamp"],
            str(row.get("sequence_id") or ""),
            str(row.get("instrument_id") or ""),
            str(row.get("source_row_id") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(row)
    return out


def _order_key(row: Mapping[str, Any]) -> Tuple[int, int, str, str]:
    return (
        int(row["event_timestamp"]),
        int(row["receive_timestamp"]),
        str(row.get("instrument_id") or ""),
        str(row.get("source_row_id") or ""),
    )


def _read(root: Path, dataset: str) -> Optional[pl.DataFrame]:
    files = sorted((root / dataset).glob("date=*/*.parquet"))
    if not files:
        return None
    try:
        return pl.read_parquet([str(f) for f in files])
    except Exception:  # noqa: BLE001 - a corrupt part must not fabricate data
        return None


# ── per-dataset translators (rename/select only) ─────────────────────────────
def _book_rows(df: pl.DataFrame, *, instrument: str) -> List[Dict[str, Any]]:
    """Delta L2 snapshots → execution_trigger rows."""
    if "instrument_id" in df.columns:
        df = df.filter(pl.col("instrument_id") == instrument)
    elif "symbol" in df.columns:
        df = df.filter(pl.col("symbol") == instrument)
    rows: List[Dict[str, Any]] = []
    for row in df.iter_rows(named=True):
        try:
            event_ts = to_ms(row.get("event_timestamp_utc"), what="book.event_timestamp_utc")
            recv_ts = to_ms(row.get("receive_timestamp_utc"), what="book.receive_timestamp_utc")
        except PitAdapterError:
            continue
        payload = _payload(row)
        best_bid = _f(row.get("bid_price"))
        best_ask = _f(row.get("ask_price"))
        bid_size = _f(row.get("bid_size"))
        ask_size = _f(row.get("ask_size"))
        if best_bid is None or best_ask is None:
            top = payload.get("bids_top") or []
            top_ask = payload.get("asks_top") or []
            if top and top_ask:
                best_bid = best_bid if best_bid is not None else _f(top[0][0])
                bid_size = bid_size if bid_size is not None else _f(top[0][1])
                best_ask = best_ask if best_ask is not None else _f(top_ask[0][0])
                ask_size = ask_size if ask_size is not None else _f(top_ask[0][1])
        rows.append(
            {
                "event_timestamp": event_ts,
                "receive_timestamp": recv_ts,
                "best_bid": best_bid,
                "best_ask": best_ask,
                "bid_size": bid_size,
                "ask_size": ask_size,
                "instrument_id": instrument,
                "sequence_id": str(row.get("sequence_id") or ""),
                "source_row_id": str(row.get("source_row_id") or ""),
            }
        )
    return rows


def _trade_rows(
    df: pl.DataFrame, *, instrument: str, venue: str
) -> List[Dict[str, Any]]:
    """Trade tape → cvd_from_trades rows (aggressor side preserved)."""
    if "instrument_id" in df.columns:
        df = df.filter(pl.col("instrument_id") == instrument)
    elif "symbol" in df.columns:
        df = df.filter(pl.col("symbol") == instrument)
    if "source_venue" in df.columns:
        df = df.filter(pl.col("source_venue") == venue)
    rows: List[Dict[str, Any]] = []
    for row in df.iter_rows(named=True):
        try:
            event_ts = to_ms(row.get("event_timestamp_utc"), what=f"{venue}.trade.event")
            recv_ts = to_ms(row.get("receive_timestamp_utc"), what=f"{venue}.trade.recv")
        except PitAdapterError:
            continue
        rows.append(
            {
                "event_timestamp": event_ts,
                "receive_timestamp": recv_ts,
                "price": _f(row.get("price")),
                "size": _f(row.get("size")),
                "side": row.get("side"),
                "trade_id": str(row.get("trade_id") or ""),
                "contract_multiplier": _f(row.get("contract_multiplier")) or 1.0,
                "instrument_id": instrument,
                "venue": venue,
                "source_row_id": str(row.get("source_row_id") or ""),
            }
        )
    return rows


def _option_rows(df: pl.DataFrame, *, underlying: str) -> List[Dict[str, Any]]:
    """Deribit option chain → options_flow_from_chain rows."""
    for col in ("underlying", "symbol", "instrument_id"):
        if col in df.columns:
            filtered = df.filter(pl.col(col).cast(pl.Utf8).str.starts_with(underlying))
            if filtered.height:
                df = filtered
                break
    rows: List[Dict[str, Any]] = []
    for row in df.iter_rows(named=True):
        try:
            event_ts = to_ms(row.get("event_timestamp_utc"), what="options.event")
            recv_ts = to_ms(row.get("receive_timestamp_utc"), what="options.recv")
        except PitAdapterError:
            continue
        payload = _payload(row)
        rows.append(
            {
                "event_timestamp": event_ts,
                "receive_timestamp": recv_ts,
                "delta": _f(row.get("delta")),
                "implied_volatility": _f(row.get("implied_volatility")),
                "open_interest": _f(row.get("open_interest")),
                "volume": _f(row.get("volume")),
                "taker_buy_volume": _f(
                    row.get("taker_buy_volume") or payload.get("taker_buy_volume")
                ),
                "taker_sell_volume": _f(
                    row.get("taker_sell_volume") or payload.get("taker_sell_volume")
                ),
                "strike": _f(row.get("strike")),
                "option_type": row.get("option_type"),
                "instrument_id": str(row.get("instrument_id") or ""),
                "source_row_id": str(row.get("source_row_id") or ""),
            }
        )
    return rows


def _oi_rows(df: pl.DataFrame) -> List[Dict[str, Any]]:
    """Open-interest snapshots → perp_reference_features oi rows."""
    rows: List[Dict[str, Any]] = []
    for row in df.iter_rows(named=True):
        try:
            event_ts = to_ms(row.get("event_timestamp_utc"), what="oi.event")
            recv_ts = to_ms(row.get("receive_timestamp_utc"), what="oi.recv")
        except PitAdapterError:
            continue
        oi = _f(row.get("open_interest"))
        if oi is None:
            continue
        rows.append(
            {
                "event_timestamp": event_ts,
                "receive_timestamp": recv_ts,
                "open_interest": oi,
                "instrument_id": str(row.get("instrument_id") or ""),
                "source_row_id": str(row.get("source_row_id") or ""),
            }
        )
    return rows


def _funding_rows(df: pl.DataFrame) -> List[Dict[str, Any]]:
    """Funding settlements → perp_reference_features funding rows."""
    rows: List[Dict[str, Any]] = []
    for row in df.iter_rows(named=True):
        try:
            event_ts = to_ms(row.get("event_timestamp_utc"), what="funding.event")
            recv_ts = to_ms(row.get("receive_timestamp_utc"), what="funding.recv")
        except PitAdapterError:
            continue
        rate = _f(row.get("funding_rate"))
        if rate is None:
            continue
        rows.append(
            {
                "event_timestamp": event_ts,
                "receive_timestamp": recv_ts,
                "funding_rate": rate,
                "instrument_id": str(row.get("instrument_id") or ""),
                "source_row_id": str(row.get("source_row_id") or ""),
            }
        )
    return rows


# ── the feed ────────────────────────────────────────────────────────────────
@dataclass
class PillarFeed:
    """Point-in-time view over stored pillar inputs for one instrument/venue set.

    ``state_at`` returns a `ThreePillarState` built exclusively by the verified
    three-pillar builders. Nothing here decides anything: if a pillar's rows are
    missing or stale, its own consumer returns INVALID and the caller fails closed.
    """

    instrument: str = "BTCUSD"
    underlying: str = "BTC"
    book: List[Dict[str, Any]] = field(default_factory=list)
    delta_trades: List[Dict[str, Any]] = field(default_factory=list)
    options: List[Dict[str, Any]] = field(default_factory=list)
    oi: List[Dict[str, Any]] = field(default_factory=list)
    funding: List[Dict[str, Any]] = field(default_factory=list)
    index_delta: float = 1.0
    index_deribit: float = 1.0
    max_feature_age_ms: int = 5_000
    max_quote_age_ms: int = 2_000
    funding_max_age_ms: int = 28_800_000
    oi_max_age_ms: int = 600_000
    reference_venue: str = "binance"

    # ── construction ────────────────────────────────────────────────────────
    @classmethod
    def from_lake(
        cls,
        *,
        root: Path = LAKE_ROOT,
        instrument: str = "BTCUSD",
        underlying: str = "BTC",
        reference_venue: str = "binance",
    ) -> "PillarFeed":
        if reference_venue not in REFERENCE_VENUES:
            raise PitAdapterError(
                f"reference venue {reference_venue!r} cannot feed GLOBAL_PERP_REFERENCE; "
                f"allowed: {REFERENCE_VENUES}"
            )
        feed = cls(instrument=instrument, underlying=underlying,
                   reference_venue=reference_venue)
        book_df = _read(root, DATASETS["book"])
        if book_df is not None:
            feed.book = _dedupe(sorted(_book_rows(book_df, instrument=instrument),
                                       key=_order_key))
        trades_df = _read(root, DATASETS["delta_trades"])
        if trades_df is not None:
            feed.delta_trades = _dedupe(sorted(
                _trade_rows(trades_df, instrument=instrument, venue="delta"), key=_order_key))
        options_df = _read(root, DATASETS["options"])
        if options_df is not None:
            feed.options = _dedupe(sorted(
                _option_rows(options_df, underlying=underlying), key=_order_key))
        oi_ds = "oi" if reference_venue == "binance" else "bybit_oi"
        fund_ds = "funding" if reference_venue == "binance" else "bybit_funding"
        oi_df = _read(root, DATASETS[oi_ds])
        if oi_df is None and reference_venue == "binance":
            feed.reference_venue = "bybit"
            oi_df = _read(root, DATASETS["bybit_oi"])
            fund_ds = "bybit_funding"
        if oi_df is not None:
            feed.oi = _dedupe(sorted(_oi_rows(oi_df), key=_order_key))
        funding_df = _read(root, DATASETS[fund_ds])
        if funding_df is not None:
            feed.funding = _dedupe(sorted(_funding_rows(funding_df), key=_order_key))
        return feed

    # ── accessors ───────────────────────────────────────────────────────────
    @property
    def has_reference_data(self) -> bool:
        """True only when a non-Delta reference venue actually supplied OI rows."""
        return bool(self.oi) and self.reference_venue in REFERENCE_VENUES

    def coverage(self) -> Dict[str, int]:
        return {
            "book": len(self.book),
            "delta_trades": len(self.delta_trades),
            "options": len(self.options),
            "oi": len(self.oi),
            "funding": len(self.funding),
        }

    def complete_pillar_overlap(self) -> Tuple[Optional[int], Optional[int]]:
        """First/last timestamp where book, options and OI all exist (else (None, None))."""
        if not (self.book and self.options and self.oi):
            return None, None
        start = max(
            int(self.book[0]["event_timestamp"]),
            int(self.options[0]["event_timestamp"]),
            int(self.oi[0]["event_timestamp"]),
        )
        end = min(
            int(self.book[-1]["event_timestamp"]),
            int(self.options[-1]["event_timestamp"]),
            int(self.oi[-1]["event_timestamp"]),
        )
        return (start, end) if end > start else (None, None)

    def _known(self, rows: Sequence[Mapping[str, Any]], ts: int) -> List[Dict[str, Any]]:
        """Rows whose RECEIVE time is at or before the decision timestamp."""
        return [dict(r) for r in rows if int(r["receive_timestamp"]) <= ts]

    def price_at(self, ts: int) -> Tuple[Optional[float], Optional[float]]:
        """(price_now, price_prev) from Delta book midpoints known at ``ts``."""
        known = self._known(self.book, ts)
        mids: List[float] = []
        for row in known[-2:]:
            bid, ask = row.get("best_bid"), row.get("best_ask")
            if bid and ask and bid > 0 and ask > 0:
                mids.append((float(bid) + float(ask)) / 2.0)
        if not mids:
            return None, None
        now = mids[-1]
        prev = mids[-2] if len(mids) > 1 else mids[-1]
        return now, prev

    # ── the one call the engine makes ───────────────────────────────────────
    def state_at(self, decision_timestamp: int) -> ThreePillarState:
        """Build the three-pillar state using ONLY the verified consumers."""
        ts = int(decision_timestamp)
        price_now, price_prev = self.price_at(ts)
        if price_now is None:
            # Fail closed: a zero/absent price is never fabricated into the state.
            raise PitAdapterError(
                f"NO_PRICE_KNOWN_AT_DECISION: no Delta book row with "
                f"receive_timestamp <= {ts}"
            )
        book = self._known(self.book, ts)
        options = self._known(self.options, ts)
        funding = self._known(self.funding, ts)
        oi = self._known(self.oi, ts)
        delta_trades = self._known(self.delta_trades, ts)

        options_feature = options_flow_from_chain(
            options, decision_timestamp=ts, max_age_ms=self.max_feature_age_ms
        )
        # GLOBAL_PERP_REFERENCE is fed ONLY by Binance/Bybit rows. Delta trades are
        # never substituted here (audit defect D-14); if the reference venue has no
        # trades the pillar degrades to INVALID and the caller fails closed.
        perp = perp_reference_features(
            funding_rows=funding,
            oi_rows=oi,
            trade_rows=[],  # no reference-tape rows exist in the stored lake
            decision_timestamp=ts,
            price_now=float(price_now),
            price_prev=float(price_prev if price_prev is not None else price_now),
            max_age_ms=self.max_feature_age_ms,
            funding_max_age_ms=self.funding_max_age_ms,
            oi_max_age_ms=self.oi_max_age_ms,
        )
        trigger = execution_trigger(
            book=book,
            trades=delta_trades,
            decision_timestamp=ts,
            max_age_ms=self.max_quote_age_ms,
        )
        adjusted = basis_adjust_price(
            float(price_now), self.index_delta, self.index_deribit
        )
        return ThreePillarState(
            options_flow=options_feature,
            oi_funding=perp["oi_funding"],
            market_structure=perp["market_structure"],
            order_flow=perp["order_flow"],
            footprint=perp["footprint"],
            execution=trigger,
            flow_quadrant=str(perp["flow_quadrant"]),
            adjusted_deribit_price=adjusted.value,
            provenance=(
                options_feature.provenance,
                perp["oi_funding"].provenance,
                trigger.provenance,
            ),
        )


def load_pillar_feed(**kwargs: Any) -> PillarFeed:
    """Convenience wrapper mirroring `data.load_all_series()`'s role."""
    return PillarFeed.from_lake(**kwargs)
