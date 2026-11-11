"""V3.2 benchmark/label harness (Phase 0) — diagnostic-only, ms-aligned.

Captures a feature snapshot at time t using ONLY information available at t,
then attaches forward-return / MFE / MAE labels only after each horizon has
elapsed. Never places or modifies orders. Never forward-fills stale data.

Isolation guarantees:
  * No import of scoring, risk, kill-switch, or execution modules.
  * Every entry point swallows exceptions — a logging failure cannot affect
    order placement or risk state.
  * Separate source timestamp (snapshot_ts_ms / event ts) and local ingest
    timestamp (local_ingest_ms).
  * Duplicate (symbol, ms) snapshots are dropped.
"""
from __future__ import annotations

import asyncio
import csv
import os
from collections import deque
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from diagnostics.types import env_flag, now_ms

HORIZONS_MS = (5_000, 15_000, 30_000, 60_000)
_CONFIG_TAG = os.environ.get("V32_BENCHMARK_TAG", "PHASE1A_DEWEIGHT")

FEATURE_FIELDS = [
    "config_tag", "symbol", "snapshot_ts_ms", "local_ingest_ms",
    "mid", "bid", "ask",
    "final_score", "raw_score", "decision", "bias",
    "data_quality", "deribit_fresh", "delta_fresh",
    "kill_active", "kill_reason",
    "component_dealer", "component_cvd", "component_options_flow",
    "component_oi_funding", "component_liquidity", "component_structure",
    "component_order_flow", "component_vanna_charm", "component_xex",
    "component_footprint",
    "source_gex", "source_cvd", "source_options_flow", "source_oi_funding",
    "source_liquidity", "source_structure", "source_order_flow",
    "source_footprint", "source_liquidation",
    "shadow_state", "shadow_bull_stage", "shadow_bear_stage", "shadow_event_id",
]

LABEL_FIELDS = [
    "label_ts_ms", "label_status",
    "return_bps_5s", "return_bps_15s", "return_bps_30s", "return_bps_60s",
    "high_bps_5s", "high_bps_15s", "high_bps_30s", "high_bps_60s",
    "low_bps_5s", "low_bps_15s", "low_bps_30s", "low_bps_60s",
    "mfe_bps_5s", "mae_bps_5s", "mfe_bps_15s", "mae_bps_15s",
    "mfe_bps_30s", "mae_bps_30s", "mfe_bps_60s", "mae_bps_60s",
]

BENCH_FIELDS = FEATURE_FIELDS + LABEL_FIELDS


def _token(symbol: str) -> str:
    s = (symbol or "").upper()
    for suf in ("-PERPETUAL", "USDT", "USDC", "USD", "/USDT"):
        s = s.replace(suf, "")
    return s


class BenchmarkHarness:
    def __init__(
        self,
        datasets_dir: Path,
        *,
        delta: Any = None,
        deribit: Any = None,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self.root = Path(datasets_dir)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "V32_BENCHMARK_LABELS.csv"
        self._delta = delta
        self._deribit = deribit
        self._clock = clock
        self._shadow = None
        self._prices: deque = deque(maxlen=50_000)   # (ts_ms, price, token)
        self._pending: Dict[tuple, Dict[str, Any]] = {}
        self._running = False
        self._tasks: list = []
        self._ensure()

    @staticmethod
    def enabled() -> bool:
        return env_flag("V32_BENCHMARK", True)

    def _ensure(self) -> None:
        if self.path.exists() and self.path.stat().st_size > 0:
            with self.path.open("r", encoding="utf-8", newline="") as fh:
                header = next(csv.reader(fh), None)
            if header == BENCH_FIELDS:
                return
        with self.path.open("w", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=BENCH_FIELDS).writeheader()

    def attach_shadow(self, diag: Any) -> None:
        self._shadow = diag

    def on_delta_trade(self, trade: Any) -> None:
        self._ingest(trade)

    def on_deribit_trade(self, trade: Any) -> None:
        self._ingest(trade)

    def _ingest(self, trade: Any) -> None:
        try:
            ts = float(getattr(trade, "ts_ms", 0) or 0)
            px = float(getattr(trade, "price", 0) or 0)
            sym = _token(str(getattr(trade, "symbol", "") or ""))
            if ts > 0 and px > 0 and sym:
                self._prices.append((ts, px, sym))
        except Exception:
            pass

    def capture(self, snapshot: Dict[str, Any]) -> None:
        """Feature snapshot at time t. Non-fatal by design."""
        try:
            sym = _token(str(snapshot.get("symbol", "")))
            ts = float(snapshot.get("snapshot_ts_ms") or now_ms(self._clock))
            snapshot = dict(snapshot)
            snapshot["config_tag"] = _CONFIG_TAG
            snapshot["symbol"] = sym
            snapshot["snapshot_ts_ms"] = ts
            snapshot["local_ingest_ms"] = now_ms(self._clock)
            key = (sym, int(ts))
            if key in self._pending:          # dedupe same symbol/timestamp
                return
            row = {k: snapshot.get(k, "") for k in FEATURE_FIELDS}
            sh = getattr(self._shadow, "last_shadow", None) or {}
            row["shadow_state"] = sh.get("state", "")
            row["shadow_bull_stage"] = sh.get("bull_stage", "")
            row["shadow_bear_stage"] = sh.get("bear_stage", "")
            row["shadow_event_id"] = sh.get("event_id", "")
            self._pending[key] = {"row": row, "entry": float(snapshot.get("mid") or 0)}
        except Exception:
            pass

    def _poll_mid(self) -> None:
        if self._delta is None:
            return
        for token in ("BTC", "ETH"):
            ticker = None
            for sym in (f"{token}USDT", f"{token}USD"):
                try:
                    ticker, _st = self._delta.get_ticker(sym)
                    if ticker is not None:
                        break
                except Exception:
                    continue
            if ticker is None:
                continue
            b = float(getattr(ticker, "bid", 0) or 0)
            a = float(getattr(ticker, "ask", 0) or 0)
            px = (b + a) / 2.0 if (b > 0 and a > 0) else float(
                getattr(ticker, "mark_price", 0) or getattr(ticker, "last", 0) or 0)
            ts = float(getattr(ticker, "ts_ms", 0) or 0) or now_ms(self._clock)
            if px > 0:
                self._prices.append((ts, px, token))

    def _finalize(self) -> None:
        now = now_ms(self._clock)
        done = []
        for key, item in self._pending.items():
            sym, ts = key
            entry = item["entry"]
            if now - ts < max(HORIZONS_MS):
                continue
            row = dict(item["row"])
            row["label_ts_ms"] = now
            samples = [(t, p) for (t, p, k) in self._prices if k == sym and t >= ts]
            ok_all = True
            for h in HORIZONS_MS:
                seg = [(t, p) for (t, p) in samples if t <= ts + h]
                hh = str(h // 1000)
                if not seg or entry <= 0:
                    row[f"return_bps_{hh}s"] = ""
                    row[f"high_bps_{hh}s"] = ""
                    row[f"low_bps_{hh}s"] = ""
                    row[f"mfe_bps_{hh}s"] = ""
                    row[f"mae_bps_{hh}s"] = ""
                    ok_all = False
                    continue
                p_h = seg[-1][1]
                high = max(p for _, p in seg)
                low = min(p for _, p in seg)
                row[f"return_bps_{hh}s"] = round((p_h - entry) / entry * 1e4, 2)
                hi = round((high - entry) / entry * 1e4, 2)
                lo = round((low - entry) / entry * 1e4, 2)
                row[f"high_bps_{hh}s"] = hi
                row[f"low_bps_{hh}s"] = lo
                bias = str(row.get("bias") or "").upper()
                if bias == "BULLISH":
                    row[f"mfe_bps_{hh}s"] = hi
                    row[f"mae_bps_{hh}s"] = -lo
                elif bias == "BEARISH":
                    row[f"mfe_bps_{hh}s"] = -lo
                    row[f"mae_bps_{hh}s"] = hi
                else:
                    row[f"mfe_bps_{hh}s"] = ""
                    row[f"mae_bps_{hh}s"] = ""
            row["label_status"] = "OK" if ok_all else "MISSING"
            self._write(row)
            done.append(key)
        for key in done:
            self._pending.pop(key, None)

    def _write(self, row: Dict[str, Any]) -> None:
        clean = {k: row.get(k, "") for k in BENCH_FIELDS}
        with self.path.open("a", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=BENCH_FIELDS).writerow(clean)

    async def _loop(self) -> None:
        while self._running:
            try:
                self._poll_mid()
                self._finalize()
            except Exception:
                pass
            await asyncio.sleep(1.0)

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._tasks.append(asyncio.create_task(self._loop(), name="benchmark_loop"))

    async def shutdown(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
