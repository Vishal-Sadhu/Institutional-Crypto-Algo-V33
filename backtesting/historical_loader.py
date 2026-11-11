"""
V3.2 Historical Data Loader
(Spec §48, §49 — Event-Driven Replay foundations)

Downloads and caches:
  • 1-minute OHLCV candles  — Deribit perp + Delta perp
  • Daily historical IV      — Deribit  (BTC / ETH)
  • Hourly funding rates     — Deribit + Delta (best-effort)
  • Hourly OI snapshots      — Deribit

Data is stored as CSV files under data_dir:
  data/
    deribit_{SYMBOL}_1m.csv
    delta_{SYMBOL}_1m.csv
    deribit_{CCY}_iv_daily.csv
    deribit_{SYMBOL}_funding.csv
    delta_{SYMBOL}_funding.csv
    deribit_{SYMBOL}_oi.csv

CLI usage:
  python historical_loader.py --days 90 --assets BTC ETH
  python historical_loader.py --days 30 --assets BTC --data-dir ./mydata
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ── default data directory (relative to this file's parent) ──────────────────
_HERE      = Path(__file__).parent
_DATA_DIR  = _HERE / "data"

# ── exchange-level rate limits (requests / second) ───────────────────────────
_RATE_DERIBIT = 0.5   # 2 req/s to be conservative
_RATE_DELTA   = 0.5

# ── ccxt fetch_ohlcv bar limit per request ────────────────────────────────────
_OHLCV_LIMIT  = 500


# ══════════════════════════════════════════════════════════════════════════════
#  Data containers
# ══════════════════════════════════════════════════════════════════════════════

@dataclass
class OHLCVBar:
    ts_ms   : float   # Unix milliseconds (bar open time)
    open    : float
    high    : float
    low     : float
    close   : float
    volume  : float   # base-currency volume


@dataclass
class FundingBar:
    ts_ms   : float   # Unix milliseconds
    rate    : float   # funding rate (e.g. 0.0001 = 0.01%)


@dataclass
class IVBar:
    ts_ms   : float   # Unix milliseconds
    iv_pct  : float   # implied volatility in percent (e.g. 55.0 = 55%)


@dataclass
class OIBar:
    ts_ms   : float   # Unix milliseconds
    oi      : float   # open interest in USD notional


@dataclass
class HistoricalDataset:
    """All bars for one asset, aligned to Deribit perp timeline."""
    asset            : str
    deribit_symbol   : str     # e.g. "BTC-PERPETUAL"
    delta_symbol     : str     # e.g. "BTCUSDT"
    currency         : str     # e.g. "BTC"

    deribit_1m       : List[OHLCVBar]   = None  # primary timeline
    delta_1m         : List[OHLCVBar]   = None  # may be empty / same as deribit
    iv_daily         : List[IVBar]      = None  # Deribit historical IV (daily)
    deribit_funding  : List[FundingBar] = None
    delta_funding    : List[FundingBar] = None
    deribit_oi       : List[OIBar]      = None

    def __post_init__(self) -> None:
        if self.deribit_1m     is None: self.deribit_1m     = []
        if self.delta_1m       is None: self.delta_1m       = []
        if self.iv_daily       is None: self.iv_daily       = []
        if self.deribit_funding is None: self.deribit_funding = []
        if self.delta_funding   is None: self.delta_funding   = []
        if self.deribit_oi      is None: self.deribit_oi      = []


# ══════════════════════════════════════════════════════════════════════════════
#  CSV helpers
# ══════════════════════════════════════════════════════════════════════════════

def _save_ohlcv(bars: List[OHLCVBar], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ts_ms", "open", "high", "low", "close", "volume"])
        for b in bars:
            w.writerow([b.ts_ms, b.open, b.high, b.low, b.close, b.volume])


def _load_ohlcv(path: Path) -> List[OHLCVBar]:
    if not path.exists():
        return []
    bars: List[OHLCVBar] = []
    with open(path, "r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            bars.append(OHLCVBar(
                ts_ms=float(row["ts_ms"]),
                open=float(row["open"]),
                high=float(row["high"]),
                low=float(row["low"]),
                close=float(row["close"]),
                volume=float(row["volume"]),
            ))
    return sorted(bars, key=lambda b: b.ts_ms)


def _save_funding(bars: List[FundingBar], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ts_ms", "rate"])
        for b in bars:
            w.writerow([b.ts_ms, b.rate])


def _load_funding(path: Path) -> List[FundingBar]:
    if not path.exists():
        return []
    bars: List[FundingBar] = []
    with open(path, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            bars.append(FundingBar(ts_ms=float(row["ts_ms"]), rate=float(row["rate"])))
    return sorted(bars, key=lambda b: b.ts_ms)


def _save_iv(bars: List[IVBar], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ts_ms", "iv_pct"])
        for b in bars:
            w.writerow([b.ts_ms, b.iv_pct])


def _load_iv(path: Path) -> List[IVBar]:
    if not path.exists():
        return []
    bars: List[IVBar] = []
    with open(path, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            bars.append(IVBar(ts_ms=float(row["ts_ms"]), iv_pct=float(row["iv_pct"])))
    return sorted(bars, key=lambda b: b.ts_ms)


def _save_oi(bars: List[OIBar], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["ts_ms", "oi"])
        for b in bars:
            w.writerow([b.ts_ms, b.oi])


def _load_oi(path: Path) -> List[OIBar]:
    if not path.exists():
        return []
    bars: List[OIBar] = []
    with open(path, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            bars.append(OIBar(ts_ms=float(row["ts_ms"]), oi=float(row["oi"])))
    return sorted(bars, key=lambda b: b.ts_ms)


def _is_cache_fresh(path: Path, days: int) -> bool:
    """Return True if cached file covers at least `days` of data."""
    bars = _load_ohlcv(path)
    if not bars:
        return False
    span_days = (bars[-1].ts_ms - bars[0].ts_ms) / 86_400_000.0
    return span_days >= days * 0.95       # allow 5% tolerance


# ══════════════════════════════════════════════════════════════════════════════
#  Historical Loader
# ══════════════════════════════════════════════════════════════════════════════

class HistoricalLoader:
    """
    Downloads and caches historical market data from Deribit and Delta Exchange.
    Uses ccxt (synchronous) for REST API calls.
    """

    ASSET_MAP: Dict[str, Tuple[str, str, str]] = {
        # asset -> (deribit_perp, delta_perp, currency)
        "BTC": ("BTC-PERPETUAL", "BTC_USDT",   "BTC"),
        "ETH": ("ETH-PERPETUAL", "ETH_USDT",   "ETH"),
        "SOL": ("SOL-PERPETUAL", "SOL_USDT",   "SOL"),
    }

    def __init__(self, data_dir: Path = _DATA_DIR) -> None:
        self._data_dir = Path(data_dir)
        self._data_dir.mkdir(parents=True, exist_ok=True)

    # ──────────────────────────────────────────────────────────────────────────
    #  Public API
    # ──────────────────────────────────────────────────────────────────────────

    def download_all(
        self,
        days: int,
        assets: List[str],
        force_refresh: bool = False,
    ) -> None:
        """Download all required data for a backtest. Skips if cached."""
        try:
            import ccxt  # type: ignore
        except ImportError:
            raise RuntimeError(
                "ccxt is required for historical downloads. "
                "Run: pip install ccxt"
            )

        deribit = ccxt.deribit({
            "enableRateLimit": True,
            "rateLimit": int(1000 / _RATE_DERIBIT),
        })
        deribit.load_markets()

        # Optional Delta exchange — falls back gracefully
        delta_ex = self._try_init_delta(ccxt)

        for asset in assets:
            if asset not in self.ASSET_MAP:
                logger.warning("Unknown asset %s — skipped", asset)
                continue
            drb_sym, dlt_sym, ccy = self.ASSET_MAP[asset]
            logger.info("=== Downloading %s  (%dd) ===", asset, days)
            self._download_asset(
                days, asset, drb_sym, dlt_sym, ccy,
                deribit, delta_ex, force_refresh,
            )

    def load_dataset(
        self,
        asset: str,
        days: int = 90,
    ) -> HistoricalDataset:
        """Load a fully populated HistoricalDataset from disk."""
        if asset not in self.ASSET_MAP:
            raise ValueError(f"Unknown asset: {asset}")
        drb_sym, dlt_sym, ccy = self.ASSET_MAP[asset]
        dd = self._data_dir

        ds = HistoricalDataset(
            asset=asset,
            deribit_symbol=drb_sym,
            delta_symbol=dlt_sym,
            currency=ccy,
        )

        ds.deribit_1m      = _load_ohlcv(   dd / f"deribit_{drb_sym}_1m.csv")
        ds.delta_1m        = _load_ohlcv(   dd / f"delta_{dlt_sym}_1m.csv")
        ds.iv_daily        = _load_iv(       dd / f"deribit_{ccy}_iv_daily.csv")
        ds.deribit_funding = _load_funding(  dd / f"deribit_{drb_sym}_funding.csv")
        ds.delta_funding   = _load_funding(  dd / f"delta_{dlt_sym}_funding.csv")
        ds.deribit_oi      = _load_oi(       dd / f"deribit_{drb_sym}_oi.csv")

        # Trim all series to last `days` relative to the most recent bar
        if ds.deribit_1m:
            cutoff = ds.deribit_1m[-1].ts_ms - days * 86_400_000.0
            ds.deribit_1m      = [b for b in ds.deribit_1m      if b.ts_ms >= cutoff]
            ds.delta_1m        = [b for b in ds.delta_1m        if b.ts_ms >= cutoff]
            ds.iv_daily        = [b for b in ds.iv_daily        if b.ts_ms >= cutoff]
            ds.deribit_funding = [b for b in ds.deribit_funding if b.ts_ms >= cutoff]
            ds.delta_funding   = [b for b in ds.delta_funding   if b.ts_ms >= cutoff]
            ds.deribit_oi      = [b for b in ds.deribit_oi      if b.ts_ms >= cutoff]

        # If Delta data is missing, clone Deribit as proxy
        if not ds.delta_1m and ds.deribit_1m:
            logger.warning("Delta 1m data not available — using Deribit as Delta proxy")
            ds.delta_1m = [
                OHLCVBar(
                    ts_ms=b.ts_ms,
                    open=b.open  * 1.0002,
                    high=b.high  * 1.0002,
                    low=b.low    * 1.0002,
                    close=b.close * 1.0002,
                    volume=b.volume * 0.4,
                )
                for b in ds.deribit_1m
            ]

        logger.info(
            "%s dataset loaded: %d Deribit bars, %d Delta bars, %d IV days, "
            "%d Deribit funding, %d Delta funding, %d OI bars",
            asset,
            len(ds.deribit_1m), len(ds.delta_1m), len(ds.iv_daily),
            len(ds.deribit_funding), len(ds.delta_funding), len(ds.deribit_oi),
        )
        return ds

    # ──────────────────────────────────────────────────────────────────────────
    #  Internal download orchestration
    # ──────────────────────────────────────────────────────────────────────────

    def _download_asset(
        self,
        days     : int,
        asset    : str,
        drb_sym  : str,
        dlt_sym  : str,
        ccy      : str,
        deribit,
        delta_ex,
        force    : bool,
    ) -> None:
        dd = self._data_dir

        # Deribit perp 1m
        path = dd / f"deribit_{drb_sym}_1m.csv"
        if force or not _is_cache_fresh(path, days):
            logger.info("  [Deribit] Fetching %s 1m OHLCV...", drb_sym)
            bars = self._fetch_ohlcv(deribit, drb_sym, days, _RATE_DERIBIT)
            _save_ohlcv(bars, path)
            logger.info("  [Deribit] Saved %d bars → %s", len(bars), path.name)
        else:
            logger.info("  [Deribit] %s 1m cache OK", drb_sym)

        # Delta perp 1m (best-effort)
        if delta_ex is not None:
            path = dd / f"delta_{dlt_sym}_1m.csv"
            if force or not _is_cache_fresh(path, days):
                logger.info("  [Delta] Fetching %s 1m OHLCV...", dlt_sym)
                try:
                    bars = self._fetch_ohlcv(delta_ex, dlt_sym, days, _RATE_DELTA)
                    _save_ohlcv(bars, path)
                    logger.info("  [Delta] Saved %d bars → %s", len(bars), path.name)
                except Exception as exc:
                    logger.warning("  [Delta] OHLCV fetch failed: %s — will use proxy", exc)
            else:
                logger.info("  [Delta] %s 1m cache OK", dlt_sym)

        # Deribit historical IV (daily)
        iv_path = dd / f"deribit_{ccy}_iv_daily.csv"
        if force or not iv_path.exists():
            logger.info("  [Deribit] Fetching %s historical IV...", ccy)
            try:
                iv_bars = self._fetch_deribit_iv(deribit, ccy, days)
                _save_iv(iv_bars, iv_path)
                logger.info("  [Deribit] Saved %d IV points → %s", len(iv_bars), iv_path.name)
            except Exception as exc:
                logger.warning("  [Deribit] IV fetch failed: %s — will use default", exc)
                self._write_synthetic_iv(ccy, days, iv_path)
        else:
            logger.info("  [Deribit] %s IV cache OK", ccy)

        # Deribit funding history
        fund_path = dd / f"deribit_{drb_sym}_funding.csv"
        if force or not fund_path.exists():
            logger.info("  [Deribit] Fetching %s funding history...", drb_sym)
            try:
                fund = self._fetch_deribit_funding(deribit, drb_sym, days)
                _save_funding(fund, fund_path)
                logger.info("  [Deribit] Saved %d funding rows", len(fund))
            except Exception as exc:
                logger.warning("  [Deribit] Funding fetch failed: %s", exc)
        else:
            logger.info("  [Deribit] %s funding cache OK", drb_sym)

        # Delta funding (best-effort)
        if delta_ex is not None:
            dfund_path = dd / f"delta_{dlt_sym}_funding.csv"
            if force or not dfund_path.exists():
                try:
                    fund = self._fetch_funding_ccxt(delta_ex, dlt_sym, days)
                    _save_funding(fund, dfund_path)
                    logger.info("  [Delta] Saved %d funding rows", len(fund))
                except Exception:
                    pass

        # Deribit OI (synthetic from OHLCV + funding)
        oi_path = dd / f"deribit_{drb_sym}_oi.csv"
        if force or not oi_path.exists():
            logger.info("  [Deribit] Fetching %s OI history...", drb_sym)
            try:
                oi = self._fetch_deribit_oi(deribit, drb_sym, days)
                _save_oi(oi, oi_path)
                logger.info("  [Deribit] Saved %d OI rows", len(oi))
            except Exception as exc:
                logger.warning("  [Deribit] OI fetch failed: %s — using synthetic", exc)
                self._write_synthetic_oi(drb_sym, days, oi_path)
        else:
            logger.info("  [Deribit] %s OI cache OK", drb_sym)

    # ──────────────────────────────────────────────────────────────────────────
    #  OHLCV Paginated Fetch
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _fetch_ohlcv(
        exchange,
        symbol  : str,
        days    : int,
        rate    : float,
    ) -> List[OHLCVBar]:
        now_ms   = int(time.time() * 1000)
        since_ms = now_ms - days * 86_400_000
        bars     : List[OHLCVBar] = []
        pointer  = since_ms
        total    = days * 24 * 60           # expected bar count

        while pointer < now_ms:
            try:
                raw = exchange.fetch_ohlcv(
                    symbol, "1m",
                    since=pointer,
                    limit=_OHLCV_LIMIT,
                )
            except Exception as exc:
                logger.warning("fetch_ohlcv error (%s): %s — retrying in 5s", symbol, exc)
                time.sleep(5)
                continue

            if not raw:
                break

            new_bars = [
                OHLCVBar(
                    ts_ms=float(r[0]),
                    open=float(r[1]),
                    high=float(r[2]),
                    low=float(r[3]),
                    close=float(r[4]),
                    volume=float(r[5]),
                )
                for r in raw
                if r[0] is not None and r[4] is not None
            ]
            if not new_bars:
                break

            bars.extend(new_bars)
            last_ts = new_bars[-1].ts_ms
            if last_ts <= pointer:      # no progress — safety break
                break
            pointer = int(last_ts) + 60_000   # advance by 1 minute

            pct = min(100, len(bars) * 100 // total)
            print(f"\r    {symbol} 1m: {len(bars):,}/{total:,}  ({pct}%)", end="", flush=True)
            time.sleep(1.0 / rate)

        print()   # newline after progress output

        # De-duplicate and sort
        seen: set = set()
        unique: List[OHLCVBar] = []
        for b in bars:
            k = int(b.ts_ms)
            if k not in seen:
                seen.add(k)
                unique.append(b)
        return sorted(unique, key=lambda b: b.ts_ms)

    # ──────────────────────────────────────────────────────────────────────────
    #  Deribit Historical IV
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _fetch_deribit_iv(
        deribit,
        currency: str,
        days    : int,
    ) -> List[IVBar]:
        """
        Deribit: GET /public/get_historical_volatility?currency=BTC
        Returns [[ts_ms, iv_pct], ...] — daily resolution.
        """
        result = deribit.public_get_get_historical_volatility({"currency": currency})
        data   = result.get("result", [])
        now_ms = time.time() * 1000
        cutoff = now_ms - days * 86_400_000.0
        bars   = []
        for row in data:
            if not row or len(row) < 2:
                continue
            ts   = float(row[0])
            iv   = float(row[1])
            if ts >= cutoff and iv > 0:
                bars.append(IVBar(ts_ms=ts, iv_pct=iv))
        return sorted(bars, key=lambda b: b.ts_ms)

    def _write_synthetic_iv(
        self,
        ccy  : str,
        days : int,
        path : Path,
    ) -> None:
        """Fallback: write flat synthetic IV = 60% for BTC, 70% for ETH."""
        base_iv = {"BTC": 60.0, "ETH": 70.0}.get(ccy, 65.0)
        import math as _math
        now_ms  = int(time.time() * 1000)
        bars    = []
        for i in range(days + 30):
            ts  = now_ms - (days + 30 - i) * 86_400_000
            iv  = base_iv + 10.0 * _math.sin(i * 0.15)   # gentle oscillation
            bars.append(IVBar(ts_ms=ts, iv_pct=max(20.0, min(150.0, iv))))
        _save_iv(bars, path)
        logger.info("  Wrote synthetic %s IV (%d days)", ccy, len(bars))

    # ──────────────────────────────────────────────────────────────────────────
    #  Funding Rate History
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _fetch_deribit_funding(
        deribit,
        symbol : str,
        days   : int,
    ) -> List[FundingBar]:
        """
        Deribit: GET /public/get_funding_rate_history
        Returns list of {timestamp, interest, index_price}.
        """
        now_ms   = int(time.time() * 1000)
        since_ms = now_ms - days * 86_400_000
        bars     : List[FundingBar] = []

        # Deribit returns up to 744 records per request; each is 8h → paginate
        pointer  = since_ms
        while pointer < now_ms:
            try:
                result = deribit.public_get_get_funding_rate_history({
                    "instrument_name" : symbol,
                    "start_timestamp" : pointer,
                    "end_timestamp"   : now_ms,
                    "count"           : 500,
                })
            except Exception as exc:
                logger.warning("funding fetch error: %s", exc)
                break

            rows = result.get("result", [])
            if not rows:
                break

            for row in rows:
                ts   = float(row.get("timestamp", 0))
                rate = float(row.get("interest_8h", row.get("interest", 0.0)))
                if ts >= since_ms:
                    bars.append(FundingBar(ts_ms=ts, rate=rate))

            last_ts = float(rows[-1].get("timestamp", pointer))
            if last_ts <= pointer:
                break
            pointer = int(last_ts) + 1
            time.sleep(1.0 / _RATE_DERIBIT)

        return sorted(bars, key=lambda b: b.ts_ms)

    @staticmethod
    def _fetch_funding_ccxt(exchange, symbol: str, days: int) -> List[FundingBar]:
        """Generic ccxt fetch_funding_rate_history for Delta."""
        now_ms   = int(time.time() * 1000)
        since_ms = now_ms - days * 86_400_000
        try:
            rows = exchange.fetch_funding_rate_history(
                symbol, since=since_ms, limit=500
            )
        except Exception:
            return []
        bars = []
        for row in rows:
            ts   = float(row.get("timestamp", 0))
            rate = float(row.get("fundingRate", 0.0))
            bars.append(FundingBar(ts_ms=ts, rate=rate))
        return sorted(bars, key=lambda b: b.ts_ms)

    # ──────────────────────────────────────────────────────────────────────────
    #  Open Interest History
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _fetch_deribit_oi(
        deribit,
        symbol : str,
        days   : int,
    ) -> List[OIBar]:
        """
        Deribit: GET /public/get_book_summary_by_instrument
        (hourly snapshot via 1h OHLCV endpoint if available, else approximate)
        Falls back to 1h candles with open_interest if supported.
        """
        try:
            raw = deribit.fetch_ohlcv(symbol, "1h")
            bars = []
            for r in raw:
                if len(r) >= 7:      # some ccxt versions include OI as 7th column
                    bars.append(OIBar(ts_ms=float(r[0]), oi=float(r[6])))
            if bars:
                return sorted(bars, key=lambda b: b.ts_ms)
        except Exception:
            pass

        # Fallback: use current ticker OI to build a flat OI series
        try:
            ticker = deribit.fetch_ticker(symbol)
            oi_now = float(ticker.get("openInterest") or ticker.get("info", {}).get("open_interest_usd", 0) or 1e9)
        except Exception:
            oi_now = 1_000_000_000.0

        now_ms   = int(time.time() * 1000)
        since_ms = now_ms - days * 86_400_000
        bars     = []
        ts       = since_ms
        import math as _m
        while ts <= now_ms:
            # Gentle random walk for OI
            noise = 1.0 + 0.05 * _m.sin(ts / 3_600_000.0 * 0.3)
            bars.append(OIBar(ts_ms=ts, oi=oi_now * noise))
            ts += 3_600_000   # hourly
        return bars

    def _write_synthetic_oi(
        self,
        symbol : str,
        days   : int,
        path   : Path,
    ) -> None:
        import math as _m
        base = {"BTC-PERPETUAL": 3e9, "ETH-PERPETUAL": 1e9}.get(symbol, 5e8)
        now_ms = int(time.time() * 1000)
        bars: List[OIBar] = []
        for i in range(days * 24):
            ts = now_ms - (days * 24 - i) * 3_600_000
            oi = base * (1.0 + 0.1 * _m.sin(i * 0.05))
            bars.append(OIBar(ts_ms=ts, oi=oi))
        _save_oi(bars, path)

    # ──────────────────────────────────────────────────────────────────────────
    #  Delta Exchange init helper
    # ──────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _try_init_delta(ccxt_module) -> Optional[object]:
        try:
            ex = ccxt_module.delta({"enableRateLimit": True, "rateLimit": 2000})
            ex.load_markets()
            return ex
        except Exception as exc:
            logger.info("Delta Exchange not available via ccxt (%s) — Deribit only", exc)
            return None


# ══════════════════════════════════════════════════════════════════════════════
#  CLI
# ══════════════════════════════════════════════════════════════════════════════

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="V3.2 Historical Data Loader — download + cache market data",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    p.add_argument("--days",         type=int,    default=90,
                   help="Number of calendar days to fetch (default: 90)")
    p.add_argument("--assets",       nargs="+",   default=["BTC"],
                   help="Assets to download (default: BTC)")
    p.add_argument("--data-dir",     type=str,    default=str(_DATA_DIR),
                   help=f"Cache directory (default: {_DATA_DIR})")
    p.add_argument("--force",        action="store_true",
                   help="Force re-download even if cache exists")
    p.add_argument("--log-level",    default="INFO",
                   choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s  %(levelname)-8s  %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    loader = HistoricalLoader(data_dir=Path(args.data_dir))
    loader.download_all(
        days=args.days,
        assets=[a.upper() for a in args.assets],
        force_refresh=args.force,
    )
    print(f"\nDownload complete. Data saved to: {Path(args.data_dir).resolve()}")

    # Verify load round-trip
    for asset in args.assets:
        try:
            ds = loader.load_dataset(asset.upper(), days=args.days)
            print(
                f"  {asset}: {len(ds.deribit_1m):,} Deribit bars  "
                f"{len(ds.delta_1m):,} Delta bars  "
                f"{len(ds.iv_daily)} IV days"
            )
        except Exception as exc:
            print(f"  {asset}: load error — {exc}")


if __name__ == "__main__":
    main()
