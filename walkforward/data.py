"""Phase 6 — bar loading with explicit provenance.

Every series this module returns is tagged REAL or PROXY at the source, and the
tag travels with the bars into every report. Nothing is silently upgraded: a
proxy series keeps ``proxy_only=True`` and ``live_signal_allowed=False`` so a
proxy-only run can never be presented as live-promotable evidence.

Sources (all on D: or the repo, never C:)
------------------------------------------
* ``backtesting/data/*_1m.csv``            — 1-minute OHLCV (real venue bars)
* ``D:/Crypto_Algo_Resources/data/phase2/normalized/**`` — Phase 2 lake
* ``D:/Crypto_Algo_Resources/tmp/phase2_p2_10_smoke/lake/normalized/**`` — the
  bounded P2-10 smoke lake (14 days of 1-minute bars)

Coverage is measured, not assumed. `coverage_audit` reports exactly how many
continuous days each series supports so a 90-day request that only has 30 days
of real data is reported as a shortfall.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DAY_MS = 86_400_000

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKTEST_DATA = REPO_ROOT / "backtesting" / "data"
D_ROOT = Path("D:/Crypto_Algo_Resources")
LAKE_NORMALIZED = D_ROOT / "data" / "phase2" / "normalized"
SMOKE_LAKE = D_ROOT / "tmp" / "phase2_p2_10_smoke" / "lake" / "normalized"

PROVENANCE_REAL = "REAL"
PROVENANCE_PROXY = "PROXY"


@dataclass
class BarSeries:
    """A loaded bar series with its provenance and coverage facts."""

    name: str
    bars: List[Dict[str, Any]]
    provenance: str
    source_path: str
    bar_ms: int = 60_000
    proxy_only: bool = False
    live_signal_allowed: bool = True
    notes: List[str] = field(default_factory=list)

    @property
    def n_bars(self) -> int:
        return len(self.bars)

    @property
    def start_ms(self) -> Optional[int]:
        return int(self.bars[0]["ts_ms"]) if self.bars else None

    @property
    def end_ms(self) -> Optional[int]:
        return int(self.bars[-1]["ts_ms"]) if self.bars else None

    @property
    def span_days(self) -> float:
        if not self.bars:
            return 0.0
        return (self.end_ms - self.start_ms) / DAY_MS

    def continuity(self) -> float:
        if len(self.bars) < 2:
            return 0.0
        expected = int((self.end_ms - self.start_ms) // self.bar_ms) + 1
        return len({int(b["ts_ms"]) for b in self.bars}) / expected if expected else 0.0

    def as_row(self) -> Dict[str, Any]:
        return {
            "series": self.name,
            "provenance": self.provenance,
            "proxy_only": self.proxy_only,
            "live_signal_allowed": self.live_signal_allowed,
            "n_bars": self.n_bars,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "span_days": round(self.span_days, 4),
            "continuity": round(self.continuity(), 6),
            "bar_ms": self.bar_ms,
            "source": self.source_path,
            "notes": "; ".join(self.notes),
        }


# ══════════════════════════════════════════════════════════════════════════════
#  CSV loaders
# ══════════════════════════════════════════════════════════════════════════════
def load_ohlcv_csv(
    path: Path,
    *,
    name: Optional[str] = None,
    provenance: str = PROVENANCE_REAL,
    proxy_only: bool = False,
    spread_bps: Optional[float] = None,
    depth_usd: Optional[float] = None,
) -> BarSeries:
    """Load a ts_ms/open/high/low/close/volume CSV into a BarSeries."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"bar series not found: {p}")
    bars: List[Dict[str, Any]] = []
    with p.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            try:
                ts = int(float(row["ts_ms"]))
                close = float(row["close"])
            except (KeyError, TypeError, ValueError):
                continue
            if not math.isfinite(close) or close <= 0:
                continue
            bar: Dict[str, Any] = {
                "ts_ms": ts,
                "open": float(row.get("open") or close),
                "high": float(row.get("high") or close),
                "low": float(row.get("low") or close),
                "close": close,
                "volume": float(row.get("volume") or 0.0),
            }
            # Executable prices: without a book, approximate from the bar range.
            bar["bid"] = bar["close"]
            bar["ask"] = bar["close"]
            if spread_bps is not None:
                half = float(spread_bps) / 2.0 / 10_000.0
                bar["bid"] = close * (1.0 - half)
                bar["ask"] = close * (1.0 + half)
                bar["spread_bps"] = float(spread_bps)
            if depth_usd is not None:
                bar["depth_usd"] = float(depth_usd)
            bars.append(bar)
    bars.sort(key=lambda b: b["ts_ms"])
    series = BarSeries(
        name=name or p.stem,
        bars=bars,
        provenance=provenance,
        source_path=str(p),
        proxy_only=proxy_only,
        live_signal_allowed=not proxy_only,
    )
    if spread_bps is not None:
        series.notes.append(f"spread_bps={spread_bps} assumed constant (no book in CSV)")
    if depth_usd is not None:
        series.notes.append(f"depth_usd={depth_usd} assumed constant (no book in CSV)")
    return series


def load_deribit_series() -> BarSeries:
    """Deribit BTC-PERPETUAL 1-minute bars — REAL venue bars."""
    return load_ohlcv_csv(
        BACKTEST_DATA / "deribit_BTC-PERPETUAL_1m.csv",
        name="deribit_BTC-PERPETUAL_1m",
        provenance=PROVENANCE_REAL,
    )


def load_delta_series() -> BarSeries:
    """Delta BTC_USDT 1-minute bars.

    The stored CSV has volume populated on only 51 of 43,500 rows, so it is
    usable for price but NOT for participation. That limitation is recorded
    rather than papered over.
    """
    series = load_ohlcv_csv(
        BACKTEST_DATA / "delta_BTC_USDT_1m.csv",
        name="delta_BTC_USDT_1m",
        provenance=PROVENANCE_REAL,
    )
    nonzero = sum(1 for b in series.bars if float(b.get("volume") or 0.0) > 0)
    series.notes.append(
        f"volume populated on {nonzero}/{series.n_bars} bars -> price-only for participation"
    )
    return series


def load_binance_proxy_series() -> Optional[BarSeries]:
    """Binance futures klines from the P2-10 smoke lake — PROXY (reference only)."""
    candidates = sorted(
        (SMOKE_LAKE / "binance" / "futures_klines").glob("date=*/*.parquet")
    )
    if not candidates:
        return None
    import polars as pl

    frames = []
    for path in candidates:
        try:
            frames.append(pl.read_parquet(path))
        except Exception:  # noqa: BLE001 - a corrupt part must not kill the load
            continue
    if not frames:
        return None
    df = pl.concat(frames, how="vertical_relaxed")
    if "symbol" in df.columns:
        df = df.filter(pl.col("symbol") == "BTCUSDT")
    if df.height == 0:
        return None
    df = df.sort("event_timestamp_utc")
    bars: List[Dict[str, Any]] = []
    for row in df.iter_rows(named=True):
        close = row.get("close_price") or row.get("price")
        if close is None:
            continue
        try:
            close = float(close)
            ts = int(row["event_timestamp_utc"])
        except (TypeError, ValueError):
            continue
        if not math.isfinite(close) or close <= 0:
            continue
        bars.append(
            {
                "ts_ms": ts,
                "open": float(row.get("open_price") or close),
                "high": float(row.get("high_price") or close),
                "low": float(row.get("low_price") or close),
                "close": close,
                "volume": float(row.get("volume") or 0.0),
                "bid": close,
                "ask": close,
            }
        )
    return BarSeries(
        name="binance_futures_klines_BTCUSDT",
        bars=bars,
        provenance=PROVENANCE_PROXY,
        source_path=str(SMOKE_LAKE / "binance" / "futures_klines"),
        proxy_only=True,
        live_signal_allowed=False,
        notes=["proxy reference only; cannot justify live promotion alone"],
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Real L2 for the microstructure regime
# ══════════════════════════════════════════════════════════════════════════════
def load_l2_levels(
    *,
    max_rows: int = 5000,
    symbol: str = "ETHUSD",
) -> List[Dict[str, Any]]:
    """Load real Delta L2 snapshots with L1–L5 depths parsed from the payload.

    Returns bars carrying ``bids``/``asks`` level lists so the microstructure
    regime can compute genuine multi-level OBI. This is REAL data
    (``proxy_only=False`` in the lake), and the row count is bounded.
    """
    paths = sorted((LAKE_NORMALIZED / "delta" / "l2_orderbook").glob("date=*/*.parquet"))
    if not paths:
        return []
    import json

    import polars as pl

    out: List[Dict[str, Any]] = []
    for path in paths:
        try:
            df = pl.read_parquet(path)
        except Exception:  # noqa: BLE001
            continue
        if "symbol" in df.columns:
            df = df.filter(pl.col("symbol") == symbol)
        df = df.sort("event_timestamp_utc")
        for row in df.iter_rows(named=True):
            if len(out) >= max_rows:
                return out
            payload = row.get("vendor_fields_json") or "{}"
            try:
                parsed = json.loads(payload) if isinstance(payload, str) else payload
            except (TypeError, ValueError):
                continue
            bids_raw = parsed.get("bids_top") or parsed.get("bids") or []
            asks_raw = parsed.get("asks_top") or parsed.get("asks") or []
            bids = [(float(p), float(s)) for p, s in bids_raw if p and s]
            asks = [(float(p), float(s)) for p, s in asks_raw if p and s]
            if len(bids) < 2 or len(asks) < 2:
                continue
            best_bid, best_ask = bids[0][0], asks[0][0]
            mid = (best_bid + best_ask) / 2.0
            spread_bps = (best_ask - best_bid) / mid * 10_000.0 if mid else None
            depth_usd = min(
                sum(p * s for p, s in bids[:5]), sum(p * s for p, s in asks[:5])
            )
            out.append(
                {
                    "ts_ms": int(row["event_timestamp_utc"]),
                    "close": mid,
                    "open": mid,
                    "high": mid,
                    "low": mid,
                    "volume": 0.0,
                    "bid": best_bid,
                    "ask": best_ask,
                    "bids": bids,
                    "asks": asks,
                    "spread_bps": spread_bps,
                    "depth_usd": depth_usd,
                }
            )
    return out


# ══════════════════════════════════════════════════════════════════════════════
#  Coverage audit
# ══════════════════════════════════════════════════════════════════════════════
def longest_continuous_days(bars: Sequence[Dict[str, Any]], bar_ms: int = 60_000) -> float:
    """Longest uninterrupted run of bars, in days."""
    if len(bars) < 2:
        return 0.0
    ts = sorted(int(b["ts_ms"]) for b in bars)
    best = 0
    run_start = ts[0]
    for prev, cur in zip(ts, ts[1:]):
        if cur - prev > bar_ms:
            best = max(best, prev - run_start)
            run_start = cur
    best = max(best, ts[-1] - run_start)
    return best / DAY_MS


def coverage_audit(series: Iterable[BarSeries]) -> List[Dict[str, Any]]:
    """Report each series' real coverage so shortfalls are visible up front."""
    rows: List[Dict[str, Any]] = []
    for s in series:
        row = s.as_row()
        row["longest_continuous_days"] = round(longest_continuous_days(s.bars, s.bar_ms), 4)
        rows.append(row)
    return rows


def load_all_series() -> Dict[str, BarSeries]:
    """Load every available series, skipping the ones that are absent."""
    out: Dict[str, BarSeries] = {}
    for loader in (load_deribit_series, load_delta_series, load_binance_proxy_series):
        try:
            series = loader()
        except FileNotFoundError:
            continue
        if series is not None and series.n_bars:
            out[series.name] = series
    return out
