#!/usr/bin/env python
"""Phase 2 acquisition pipeline.

Bounded, resumable-by-hash data collection with immutable raw capture,
canonical normalization, quality gates, manifests and PIT join evidence.

Usage:
  python tools/phase2_pipeline.py init
  python tools/phase2_pipeline.py historical --days 14
  python tools/phase2_pipeline.py live --seconds 900
  python tools/phase2_pipeline.py report

No live bot is started, no orders are submitted and no paid service is called.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import logging
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pyarrow.parquet as pq

from storage.phase2 import delta_l2, l2_replay, sources
from storage.phase2.historical import (
    ARCHIVE_CHUNK_MS,
    dedupe_rows,
    expected_bar_count,
    missing_intervals,
    plan_time_chunks,
)
from storage.phase2.lake import (
    Lake,
    ManifestStore,
    NormalizedWriter,
    RawWriter,
    build_record,
    sha256_bytes,
    load_config,
)
from storage.phase2 import clock as phase2_clock
from storage.phase2.pit import asof_join, assert_no_leakage, join_summary
from storage.phase2.quality import DatasetSpec, validate_rows
from storage.phase2.schema import iso_utc, utc_now_ms

log = logging.getLogger("phase2")

UA = "V33-Phase2-Research/1.0 (public market data; no execution)"
DELTA = "https://api.india.delta.exchange"
DERIBIT = "https://www.deribit.com/api/v2"
BINANCE_VISION = "https://data.binance.vision"
BYBIT = "https://api.bybit.com"
REQUESTED_RANGE_LIMIT = 80 * 1024 * 1024


class HttpError(RuntimeError):
    pass


@dataclass
class Fetch:
    url: str
    status: int
    body: bytes
    content_type: str
    payload: Any
    server_date_utc: str
    clock_offset_ms: Optional[int]
    local_receive_ms: int
    receive_ms: int
    duration_ms: int


class ClockState:
    """Tracks diagnostic offsets without altering raw local timestamps.

    A multi-venue UTC reference, when available, takes precedence over per-request
    ``Date`` samples in diagnostic summaries. Neither estimate is applied to
    capture/decision clocks; derived alignment requires its separate contract.
    """

    def __init__(self) -> None:
        self.offsets: List[int] = []
        self.reference: Optional[Dict[str, Any]] = None
        self._lock = threading.Lock()

    def set_reference(self, estimate: Dict[str, Any]) -> None:
        with self._lock:
            self.reference = dict(estimate)

    def calibrate(self, date_header: str, local_before_ms: int, local_after_ms: int) -> Optional[int]:
        if not date_header:
            return None
        try:
            server = parsedate_to_datetime(date_header)
            if server.tzinfo is None:
                server = server.replace(tzinfo=timezone.utc)
            server_ms = int(server.timestamp() * 1000)
        except (TypeError, ValueError):
            return None
        mid = (local_before_ms + local_after_ms) // 2
        offset = server_ms - mid
        with self._lock:
            self.offsets.append(offset)
        return offset

    def now_ms(self) -> int:
        # Raw local clock only. Estimates belong in derived alignment columns,
        # never in capture/decision timestamps or immutable envelope times.
        return utc_now_ms()

    def summary(self) -> Dict[str, Any]:
        with self._lock:
            values = list(self.offsets)
            reference = dict(self.reference) if self.reference is not None else None
        out: Dict[str, Any] = {
            "active_source": "raw_local_clock",
            "diagnostic_source": "multi_venue_reference" if reference else ("http_date_samples" if values else "local_clock"),
            "clock_offset_applied_ms": 0,
            "reference": reference,
            "date_samples": len(values),
        }
        if values:
            ordered = sorted(values)
            out.update({
                "date_offset_ms_min": ordered[0],
                "date_offset_ms_median": ordered[len(ordered) // 2],
                "date_offset_ms_max": ordered[-1],
            })
        out["method"] = (
            "multi-venue server-time consensus (binance/bybit/deribit); "
            "HTTP Date samples retained for diagnostics only"
            if reference
            else "venue HTTP Date header minus local midpoint of request; +/-1s resolution"
        )
        return out


class HttpClient:
    def __init__(
        self,
        clock: ClockState,
        *,
        timeout_s: float = 25.0,
        retries: int = 3,
        backoff_s: float = 1.5,
        min_interval_s: float = 0.12,
    ) -> None:
        self.clock = clock
        self.timeout_s = float(timeout_s)
        self.retries = int(retries)
        self.backoff_s = float(backoff_s)
        self.min_interval_s = float(min_interval_s)
        self._lock = threading.Lock()
        self._last_call = 0.0

    def _rate_limit(self) -> None:
        with self._lock:
            wait = self.min_interval_s - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.monotonic()

    def fetch(
        self,
        url: str,
        *,
        parse_json: bool = True,
        max_bytes: int = REQUESTED_RANGE_LIMIT,
        attempts: Optional[int] = None,
    ) -> Fetch:
        tries = self.retries if attempts is None else attempts
        last_error: Optional[BaseException] = None
        for attempt in range(tries + 1):
            self._rate_limit()
            before = int(time.time() * 1000)
            try:
                req = urllib.request.Request(
                    url,
                    headers={"User-Agent": UA, "Accept-Encoding": "identity", "Accept": "*/*"},
                )
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    body = resp.read(max_bytes + 1)
                    after = int(time.time() * 1000)
                    if len(body) > max_bytes:
                        raise HttpError(f"response exceeds {max_bytes} bytes: {url}")
                    content_type = resp.headers.get("Content-Type", "")
                    server_date = resp.headers.get("Date", "")
                    status = int(resp.status)
                offset = self.clock.calibrate(server_date, before, after)
                receive = after
                payload = json.loads(body.decode("utf-8")) if parse_json else None
                return Fetch(
                    url=url,
                    status=status,
                    body=body,
                    content_type=content_type,
                    payload=payload,
                    server_date_utc=server_date,
                    clock_offset_ms=offset,
                    local_receive_ms=after,
                    receive_ms=receive,
                    duration_ms=after - before,
                )
            except urllib.error.HTTPError as exc:
                last_error = exc
                if exc.code not in (429, 500, 502, 503, 504):
                    raise HttpError(f"HTTP {exc.code} for {url}") from exc
            except (urllib.error.URLError, TimeoutError, HttpError, json.JSONDecodeError) as exc:
                last_error = exc
            if attempt < tries:
                time.sleep(self.backoff_s ** (attempt + 1))
        raise HttpError(f"fetch failed after {tries + 1} attempts: {url}: {last_error}")


def _stamp_local(rows: Iterable[Dict[str, Any]], fetch: Fetch) -> List[Dict[str, Any]]:
    out = []
    for row in rows:
        row["local_timestamp_utc"] = fetch.local_receive_ms
        row["receive_timestamp_utc"] = fetch.local_receive_ms
        row["ingest_timestamp_utc"] = fetch.local_receive_ms
        row["source_payload_sha256"] = sha256_bytes(json.dumps(
            fetch.payload, sort_keys=True, separators=(",", ":"), default=str,
        ).encode("utf-8"))
        out.append(row)
    return out


def _meta(fetch: Fetch) -> Dict[str, Any]:
    return {
        "url": fetch.url,
        "http_status": fetch.status,
        "server_date_utc": fetch.server_date_utc,
        "local_receive_utc": iso_utc(fetch.local_receive_ms),
        "actual_local_receive_ms": fetch.local_receive_ms,
        "clock_offset_applied_ms": 0,
        "clock_offset_ms": fetch.clock_offset_ms,
        "duration_ms": fetch.duration_ms,
    }


def _link_raw_rows(rows: List[Dict[str, Any]], raw: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Attach only verified payload/actual-receipt identities; never guess lineage."""
    path = raw.get("jsonl_path")
    if not path:
        return rows  # Archive blobs use their separate manifest, not invented JSONL links.
    identities = set()
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            envelope = json.loads(line)
            digest = sha256_bytes(json.dumps(envelope.get("payload"), sort_keys=True,
                separators=(",", ":"), default=str).encode("utf-8"))
            if digest != envelope.get("payload_sha256"):
                raise ValueError("raw payload checksum mismatch")
            meta = envelope.get("meta") or {}
            actual = meta.get("actual_local_receive_ms")
            if (isinstance(actual, int) and not isinstance(actual, bool)
                    and iso_utc(actual) == envelope.get("fetched_at_utc")):
                identities.add((digest, actual))
    for row in rows:
        if (row.get("source_payload_sha256"), row.get("receive_timestamp_utc")) in identities:
            row["source_file"] = str(Path(path).resolve())
        else:
            row["data_quality_flags"] = sorted(set(row.get("data_quality_flags") or []) |
                                               {"MISSING_RAW_PROVENANCE"})
    return rows


def _bar_coverage(
    rows: Iterable[Dict[str, Any]],
    instruments: Iterable[str],
    start_ms: int,
    end_ms: int,
    resolution_ms: int,
) -> Dict[str, Dict[str, Any]]:
    """Derived bar counts per instrument; never assumes a fixed bar total."""
    expected = expected_bar_count(start_ms, end_ms, resolution_ms)
    stamps_by_symbol: Dict[str, List[Optional[int]]] = defaultdict(list)
    for row in rows:
        stamps_by_symbol[str(row.get("symbol"))].append(row.get("event_timestamp_utc"))
    out: Dict[str, Dict[str, Any]] = {}
    for symbol in instruments:
        stamps = stamps_by_symbol.get(symbol, [])
        gaps = missing_intervals(
            stamps, start_ms=start_ms, end_ms=end_ms, resolution_ms=resolution_ms
        )
        out[symbol] = {
            "observed_bars": len({ts for ts in stamps if ts is not None}),
            "expected_bars": expected,
            "missing_bars": max(0, expected - len({ts for ts in stamps if ts is not None})),
            "missing_intervals": len(gaps),
            "first_missing_intervals": [
                {"start_utc": iso_utc(a), "end_utc": iso_utc(b)} for a, b in gaps[:5]
            ],
        }
    return out


def _instruments_meta(payload: Any, key: str = "instrument_name") -> Dict[str, Dict[str, Any]]:
    result = payload.get("result", payload) if isinstance(payload, dict) else payload
    if isinstance(result, dict):
        result = [result]
    return {str(item.get(key)): item for item in result or [] if isinstance(item, dict)}


def _delta_products_meta(payload: Any) -> Dict[str, Dict[str, Any]]:
    result = payload.get("result", payload) if isinstance(payload, dict) else payload
    if isinstance(result, dict):
        result = [result]
    return {str(item.get("symbol")): item for item in result or [] if isinstance(item, dict)}


def _is_number(value: Any) -> bool:
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def parse_zip_csv(data: bytes) -> List[List[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        if not names:
            return []
        with zf.open(names[0]) as fh:
            text = io.TextIOWrapper(fh, encoding="utf-8-sig", newline="")
            rows = list(csv.reader(text))
    if rows and rows[0] and not _is_number(rows[0][0]):
        rows = rows[1:]
    return rows


def tail_zip_csv(data: bytes, limit: int) -> List[List[str]]:
    """Stream a large archive and keep only its tail sample (bounded memory)."""
    from collections import deque

    keep: deque = deque(maxlen=int(limit))
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in zf.namelist() if not n.endswith("/")]
        if not names:
            return []
        with zf.open(names[0]) as fh:
            text = io.TextIOWrapper(fh, encoding="utf-8-sig", newline="")
            for idx, row in enumerate(csv.reader(text)):
                if idx == 0 and row and not _is_number(row[0]):
                    continue
                keep.append(row)
    return list(keep)


class Pipeline:
    def __init__(self, cfg: Optional[Dict[str, Any]] = None) -> None:
        self.cfg = cfg or load_config()
        self.lake = Lake(self.cfg)
        self.lake.init()
        self.clock = ClockState()
        http_cfg = self.cfg.get("http", {})
        self.http = HttpClient(
            self.clock,
            timeout_s=http_cfg.get("timeout_s", 25),
            retries=http_cfg.get("retries", 3),
            backoff_s=http_cfg.get("backoff_s", 1.5),
            min_interval_s=http_cfg.get("min_interval_s", 0.12),
        )
        self.assets = self.cfg.get("assets", {})
        stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.run_id = f"{stamp}-{os.getpid()}"
        self.results: List[Dict[str, Any]] = []
        self.errors: List[Dict[str, Any]] = []

    # ------------------------------------------------------------- reporting
    def _record_error(self, dataset_id: str, stage: str, exc: BaseException) -> None:
        log.error("%s %s: %s", dataset_id, stage, exc)
        self.errors.append({"dataset_id": dataset_id, "stage": stage, "error": str(exc),
                            "at_utc": iso_utc(self.clock.now_ms())})

    def _write_dataset(
        self,
        *,
        dataset_id: str,
        venue: str,
        dataset: str,
        rows: List[Dict[str, Any]],
        spec: DatasetSpec,
        raw: Optional[Dict[str, Any]],
        endpoint: str,
        source: str,
        instruments: Sequence[str],
        requested_range: Dict[str, Any],
        proxy_only: bool,
        live_signal_allowed: bool,
        limitations: Sequence[str] = (),
        extra: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        if not rows:
            self._record_error(dataset_id, "normalize", RuntimeError("no rows produced"))
            return None
        try:
            linked = _link_raw_rows(rows, raw or {})
            annotated, report = validate_rows(linked, spec)
            normalized = NormalizedWriter(self.lake).write(annotated, venue=venue, dataset=dataset)
            record = build_record(
                dataset_id=dataset_id,
                source=source,
                endpoint=endpoint,
                requested_range=requested_range,
                instruments=list(instruments),
                raw=raw,
                normalized=normalized,
                proxy_only=proxy_only,
                live_signal_allowed=live_signal_allowed,
                limitations=list(limitations),
                quality=report.to_dict(),
                extra=extra,
            )
            ManifestStore(self.lake).record(record, now_ms=self.clock.now_ms())
            quality_path = self.lake.report_dir / "phase2" / "quality" / f"{dataset_id}.json"
            quality_path.parent.mkdir(parents=True, exist_ok=True)
            quality_path.write_text(
                json.dumps(
                    {"dataset_id": dataset_id, "record": record, "quality": report.to_dict()},
                    indent=2,
                    sort_keys=True,
                    default=str,
                ),
                encoding="utf-8",
            )
            result = {
                "dataset_id": dataset_id,
                "rows": normalized["rows"],
                "invalid": report.invalid,
                "partial": report.partial,
                "valid": report.valid,
                "path": normalized["path"],
                "sha256": normalized["sha256"],
                "quality": report.to_dict(),
            }
            self.results.append(result)
            log.info(
                "dataset %s rows=%d valid=%d partial=%d invalid=%d",
                dataset_id, normalized["rows"], report.valid, report.partial, report.invalid,
            )
            return result
        except Exception as exc:  # keep raw evidence, record the failure
            self._record_error(dataset_id, "write", exc)
            return None

    # ------------------------------------------------------------- metadata
    def _delta_products(self, dataset_id: str = "delta_products_live") -> Dict[str, Dict[str, Any]]:
        fetch = self.http.fetch(f"{DELTA}/v2/products?contract_types=call_options,put_options")
        meta = _delta_products_meta(fetch.payload)
        writer = RawWriter(self.lake, "delta", "option_products", run_id=self.run_id)
        writer.append_json(fetch.payload, endpoint="/v2/products?contract_types=call_options,put_options",
                           fetched_at_ms=fetch.receive_ms, meta=_meta(fetch))
        raw = writer.finalize()
        rows = _stamp_local(sources.normalize_delta_products(fetch.payload, receive_ts=fetch.receive_ms), fetch)
        self._write_dataset(
            dataset_id=dataset_id,
            venue="delta", dataset="option_products", rows=rows,
            spec=DatasetSpec("delta_products_live", event_time_required=False),
            raw=raw,
            endpoint="GET /v2/products?contract_types=call_options,put_options",
            source="delta",
            instruments=sorted({r["symbol"] for r in rows if r.get("symbol")}),
            requested_range={"snapshot": True},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Delta products endpoint returns instrument metadata; no venue event time per row."],
        )
        return meta

    def _deribit_instruments(self, suffix: str = "live") -> Dict[str, Any]:
        meta: Dict[str, Any] = {"options": {}, "perp": {}}
        writers = {
            "options": RawWriter(self.lake, "deribit", "instruments_options", run_id=self.run_id),
            "perp": RawWriter(self.lake, "deribit", "instruments_perp", run_id=self.run_id),
        }
        rows_by_kind: Dict[str, List[Dict[str, Any]]] = {"options": [], "perp": []}
        instruments = {"options": [], "perp": []}
        for asset, cfg in self.assets.items():
            fx = self.http.fetch(
                f"{DERIBIT}/public/get_instruments?currency={cfg['deribit_currency']}&kind=option&expired=false",
                max_bytes=REQUESTED_RANGE_LIMIT,
            )
            writers["options"].append_json(fx.payload, endpoint="/public/get_instruments?kind=option",
                                           fetched_at_ms=fx.receive_ms, meta=_meta(fx))
            result = fx.payload.get("result") if isinstance(fx.payload, dict) else []
            meta["options"].update(_instruments_meta({"result": result}))
            rows_by_kind["options"].extend(
                _stamp_local(
                    sources.normalize_deribit_instruments(result, receive_ts=fx.receive_ms, kind="option"),
                    fx,
                )
            )

            fp = self.http.fetch(
                f"{DERIBIT}/public/get_instrument?instrument_name={cfg['deribit_perp']}"
            )
            writers["perp"].append_json(fp.payload, endpoint="/public/get_instrument",
                                        fetched_at_ms=fp.receive_ms, meta=_meta(fp))
            pres = fp.payload.get("result") if isinstance(fp.payload, dict) else {}
            if isinstance(pres, dict):
                meta["perp"][cfg["deribit_perp"]] = pres
                instruments["perp"].append(cfg["deribit_perp"])
            rows_by_kind["perp"].extend(
                _stamp_local(
                    sources.normalize_deribit_instruments([pres] if pres else [], receive_ts=fp.receive_ms, kind="perpetual"),
                    fp,
                )
            )
            instruments["options"].extend(sorted(
                r["symbol"] for r in rows_by_kind["options"]
                if r["symbol"].startswith(f"{cfg['deribit_currency']}-")
            ))

        raw_options = writers["options"].finalize()
        raw_perp = writers["perp"].finalize()
        self._write_dataset(
            dataset_id=f"deribit_instruments_options_{suffix}",
            venue="deribit", dataset="instruments_options", rows=rows_by_kind["options"],
            spec=DatasetSpec("deribit_instruments_options_live", event_time_required=False),
            raw=raw_options, endpoint="GET /public/get_instruments?kind=option",
            source="deribit",
            instruments=sorted(set(instruments["options"])),
            requested_range={"snapshot": True},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Static instrument metadata; no venue event timestamp."],
        )
        self._write_dataset(
            dataset_id=f"deribit_instruments_perp_{suffix}",
            venue="deribit", dataset="instruments_perp", rows=rows_by_kind["perp"],
            spec=DatasetSpec("deribit_instruments_perp_live", event_time_required=False),
            raw=raw_perp, endpoint="GET /public/get_instrument",
            source="deribit", instruments=instruments["perp"],
            requested_range={"snapshot": True},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Static instrument metadata; no venue event timestamp."],
        )
        return meta

    def _seed_clock_reference(self) -> None:
        """Seed the capture clock from a bounded multi-venue UTC reference.

        Read-only and fail-open: if fewer than three millisecond samples arrive,
        the existing HTTP Date calibration stays in effect.
        """
        try:
            estimate = phase2_clock.sample_reference_clocks()
        except Exception as exc:  # noqa: BLE001 - capture must not fail on clocks
            log.warning("clock reference sampling failed: %s", exc)
            return
        if estimate is None:
            log.warning("clock reference unavailable; falling back to venue HTTP Date samples")
            return
        self.clock.set_reference(estimate.as_dict())
        log.info("clock reference seeded: %s", estimate.as_dict())

    # ------------------------------------------------------------- live
    def live(self, seconds: int) -> Dict[str, Any]:
        seconds = int(seconds)
        if seconds < 10:
            raise ValueError("live capture must be at least 10 seconds")
        self._seed_clock_reference()
        log.info("live capture starting: %ss run_id=%s", seconds, self.run_id)
        delta_products = self._delta_products()
        deribit_meta = self._deribit_instruments()

        # Warm the clock and capture the first reference prices for ATM selection.
        self.http.fetch(f"{DERIBIT}/public/ticker?instrument_name="
                               f"{self.assets['BTC']['deribit_perp']}")

        writers = {
            "delta_ticker": RawWriter(self.lake, "delta", "ticker", run_id=self.run_id),
            "delta_trades": RawWriter(self.lake, "delta", "trades", run_id=self.run_id),
            "delta_chain": RawWriter(self.lake, "delta", "options_chain", run_id=self.run_id),
            "deribit_ticker": RawWriter(self.lake, "deribit", "perp_ticker", run_id=self.run_id),
            "deribit_chain": RawWriter(self.lake, "deribit", "options_chain", run_id=self.run_id),
        }
        rows: Dict[str, List[Dict[str, Any]]] = {k: [] for k in writers}
        trades_seen: Dict[str, set] = {cfg["delta_symbol"]: set() for cfg in self.assets.values()}
        ticker_seen: Dict[str, set] = {cfg["delta_symbol"]: set() for cfg in self.assets.values()}
        repeat_counts = {"delta_ticker": 0}
        stop = time.monotonic() + seconds
        thread_errors: List[str] = []
        http_cfg = self.cfg.get("http", {})
        delta_http = HttpClient(self.clock, timeout_s=http_cfg.get("timeout_s", 25),
                                retries=http_cfg.get("retries", 3),
                                backoff_s=http_cfg.get("backoff_s", 1.5),
                                min_interval_s=http_cfg.get("min_interval_s", 0.12))
        deribit_http = HttpClient(self.clock, timeout_s=http_cfg.get("timeout_s", 25),
                                  retries=http_cfg.get("retries", 3),
                                  backoff_s=http_cfg.get("backoff_s", 1.5),
                                  min_interval_s=http_cfg.get("min_interval_s", 0.12))

        delta_asset_cfg = list(self.assets.values())
        deribit_asset_cfg = list(self.assets.values())

        def delta_loop() -> None:
            next_ticker = next_trades = next_chain = time.monotonic()
            try:
                while time.monotonic() < stop:
                    now = time.monotonic()
                    if now >= next_chain:
                        try:
                            f = delta_http.fetch(
                                f"{DELTA}/v2/tickers?contract_types=call_options,put_options",
                                max_bytes=REQUESTED_RANGE_LIMIT,
                            )
                            writers["delta_chain"].append_json(
                                f.payload, endpoint="/v2/tickers?contract_types=call_options,put_options",
                                fetched_at_ms=f.receive_ms, meta=_meta(f),
                            )
                            chain_rows = sources.normalize_delta_option_chain(
                                f.payload,
                                underlyings=list(self.assets.keys()),
                                receive_ts=f.receive_ms,
                                products_meta=delta_products,
                            )
                            rows["delta_chain"].extend(_stamp_local(chain_rows, f))
                        except Exception as exc:
                            thread_errors.append(f"delta_chain: {exc}")
                        next_chain = max(next_chain + 60.0, time.monotonic())
                    now = time.monotonic()
                    if now >= next_ticker:
                        for cfg in delta_asset_cfg:
                            sym = cfg["delta_symbol"]
                            try:
                                f = delta_http.fetch(f"{DELTA}/v2/tickers/{sym}")
                                writers["delta_ticker"].append_json(
                                    f.payload, endpoint=f"/v2/tickers/{sym}",
                                    fetched_at_ms=f.receive_ms, meta=_meta(f),
                                )
                                got = sources.normalize_delta_ticker(
                                    f.payload, symbol=sym, underlying=cfg["deribit_currency"],
                                    receive_ts=f.receive_ms,
                                )
                                fresh = []
                                for row in got:
                                    stamp = row.get("event_timestamp_utc")
                                    if stamp is not None and stamp in ticker_seen[sym]:
                                        repeat_counts["delta_ticker"] += 1
                                        continue
                                    if stamp is not None:
                                        ticker_seen[sym].add(stamp)
                                    fresh.append(row)
                                rows["delta_ticker"].extend(_stamp_local(fresh, f))
                            except Exception as exc:
                                thread_errors.append(f"delta_ticker {sym}: {exc}")
                        next_ticker = max(next_ticker + float(self.cfg["coverage"]["ticker_interval_s"]),
                                          time.monotonic())
                    now = time.monotonic()
                    if now >= next_trades:
                        for cfg in delta_asset_cfg:
                            sym = cfg["delta_symbol"]
                            try:
                                f = delta_http.fetch(f"{DELTA}/v2/trades/{sym}")
                                writers["delta_trades"].append_json(
                                    f.payload, endpoint=f"/v2/trades/{sym}",
                                    fetched_at_ms=f.receive_ms, meta=_meta(f),
                                )
                                got = sources.normalize_delta_trades(
                                    f.payload, symbol=sym, underlying=cfg["deribit_currency"],
                                    receive_ts=f.receive_ms, seen=trades_seen[sym],
                                )
                                rows["delta_trades"].extend(_stamp_local(got, f))
                            except Exception as exc:
                                thread_errors.append(f"delta_trades {sym}: {exc}")
                        next_trades = max(next_trades + 5.0, time.monotonic())
                    sleep_for = min(0.25, max(0.0, min(next_ticker, next_trades, next_chain)
                                               - time.monotonic()), max(0.0, stop - time.monotonic()))
                    if sleep_for > 0:
                        time.sleep(sleep_for)
            except Exception as exc:
                thread_errors.append(f"delta_loop: {exc}")

        def deribit_loop() -> None:
            next_ticker = time.monotonic()
            next_chain = time.monotonic() + 0.5  # let the first reference ticker land first
            try:
                while time.monotonic() < stop:
                    now = time.monotonic()
                    if now >= next_chain:
                        for cfg in deribit_asset_cfg:
                            cur = cfg["deribit_currency"]
                            try:
                                f = deribit_http.fetch(
                                    f"{DERIBIT}/public/get_book_summary_by_currency?currency={cur}&kind=option",
                                    max_bytes=REQUESTED_RANGE_LIMIT,
                                )
                                writers["deribit_chain"].append_json(
                                    f.payload, endpoint="/public/get_book_summary_by_currency",
                                    fetched_at_ms=f.receive_ms, meta=_meta(f),
                                )
                                got = sources.normalize_deribit_book_summary(
                                    f.payload.get("result") if isinstance(f.payload, dict) else [],
                                    underlying=cur, receive_ts=f.receive_ms,
                                    instruments_meta=deribit_meta["options"],
                                )
                                rows["deribit_chain"].extend(_stamp_local(got, f))
                            except Exception as exc:
                                thread_errors.append(f"deribit_chain {cur}: {exc}")
                        next_chain = max(next_chain + float(self.cfg['coverage'].get('chain_interval_s', 60.0)), time.monotonic())
                    now = time.monotonic()
                    if now >= next_ticker:
                        for cfg in deribit_asset_cfg:
                            sym = cfg["deribit_perp"]
                            try:
                                f = deribit_http.fetch(f"{DERIBIT}/public/ticker?instrument_name={sym}")
                                writers["deribit_ticker"].append_json(
                                    f.payload, endpoint="/public/ticker",
                                    fetched_at_ms=f.receive_ms, meta=_meta(f),
                                )
                                meta = deribit_meta["perp"].get(sym, {})
                                got = sources.normalize_deribit_ticker(
                                    f.payload.get("result") if isinstance(f.payload, dict) else {},
                                    contract_size=meta.get("contract_size"),
                                    receive_ts=f.receive_ms,
                                )
                                rows["deribit_ticker"].extend(_stamp_local(got, f))
                            except Exception as exc:
                                thread_errors.append(f"deribit_ticker {sym}: {exc}")
                        next_ticker = max(next_ticker + 2.0, time.monotonic())
                    sleep_for = min(0.25, max(0.0, min(next_ticker, next_chain)
                                               - time.monotonic()), max(0.0, stop - time.monotonic()))
                    if sleep_for > 0:
                        time.sleep(sleep_for)
            except Exception as exc:
                thread_errors.append(f"deribit_loop: {exc}")

        started = time.monotonic()
        with __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(delta_loop), pool.submit(deribit_loop)]
            for fut in futures:
                fut.result()
        elapsed = time.monotonic() - started
        log.info("capture loops finished in %.1fs; errors=%d", elapsed, len(thread_errors))

        raw = {name: w.finalize() for name, w in writers.items()}
        self._write_dataset(
            dataset_id="delta_ticker_live", venue="delta", dataset="ticker",
            rows=rows["delta_ticker"],
            spec=DatasetSpec(
                "delta_ticker_live", require_price=True, require_bid_ask=True,
                check_event_regression=True,
                max_event_lag_ms=10_000, max_future_skew_ms=10_000,
                duplicate_keys=("source_venue", "symbol", "event_timestamp_utc"),
                expected_interval_ms=int(float(self.cfg["coverage"]["ticker_interval_s"]) * 1000),
                check_price_jumps=True,
            ),
            raw=raw["delta_ticker"], endpoint="GET /v2/tickers/{symbol}",
            source="delta", instruments=[c["delta_symbol"] for c in delta_asset_cfg],
            requested_range={"live_seconds": seconds, "capture_start_utc": iso_utc(
                self.clock.now_ms() - int(elapsed * 1000))},
            proxy_only=False, live_signal_allowed=True,
            limitations=[
                "Delta ticker has no index_price field; spot_price is retained as spot, not relabelled.",
                "Delta ISO `time` field was observed 24h behind its own microsecond timestamp; microsecond clock used.",
                "Repeated polls returning an unchanged venue timestamp are collapsed; raw retains every poll.",
            ],
            extra={"repeat_observations_dropped": repeat_counts["delta_ticker"]},
        )
        self._write_dataset(
            dataset_id="delta_trades_live", venue="delta", dataset="trades",
            rows=rows["delta_trades"],
            spec=DatasetSpec(
                "delta_trades_live", require_price=True, max_event_lag_ms=30_000,
                duplicate_keys=("source_row_id",), check_price_jumps=True,
            ),
            raw=raw["delta_trades"], endpoint="GET /v2/trades/{symbol}",
            source="delta", instruments=[c["delta_symbol"] for c in delta_asset_cfg],
            requested_range={"live_seconds": seconds, "poll_interval_s": 5},
            proxy_only=False, live_signal_allowed=True,
            limitations=[
                "Delta public trades endpoint returns the last 50 prints and publishes no trade_id or sequence; "
                "overlapping polls are deduplicated on (symbol,timestamp,price,size), which cannot distinguish "
                "genuine identical prints in the same microsecond.",
            ],
        )
        self._write_dataset(
            dataset_id="delta_options_chain_live", venue="delta", dataset="options_chain",
            rows=rows["delta_chain"],
            spec=DatasetSpec(
                "delta_options_chain_live", require_bid_ask=True, event_time_required=False,
                max_event_lag_ms=120_000, check_price_jumps=True,
            ),
            raw=raw["delta_chain"], endpoint="GET /v2/tickers?contract_types=call_options,put_options",
            source="delta", instruments=sorted({r["symbol"] for r in rows["delta_chain"]}),
            requested_range={"live_seconds": seconds, "snapshot_interval_s": 60},
            proxy_only=False, live_signal_allowed=True,
            limitations=[
                "Snapshot rows carry no venue event timestamp; receive time is the availability time for PIT joins.",
                "Only BTC/ETH option underlyings are retained from the venue-wide chain response.",
            ],
        )
        self._write_dataset(
            dataset_id="deribit_perp_ticker_live", venue="deribit", dataset="perp_ticker",
            rows=rows["deribit_ticker"],
            spec=DatasetSpec(
                "deribit_perp_ticker_live", require_price=True, require_bid_ask=True,
                max_event_lag_ms=10_000, max_future_skew_ms=10_000,
                duplicate_keys=("source_venue", "symbol", "event_timestamp_utc"),
                expected_interval_ms=2000, check_price_jumps=True,
            ),
            raw=raw["deribit_ticker"], endpoint="GET /public/ticker",
            source="deribit", instruments=[c["deribit_perp"] for c in deribit_asset_cfg],
            requested_range={"live_seconds": seconds, "poll_interval_s": 2},
            proxy_only=False, live_signal_allowed=True,
            limitations=[
                "Reference data only; Deribit is never used as the Delta execution price.",
                "open_interest is reported by Deribit in USD notional, not contracts.",
            ],
        )
        self._write_dataset(
            dataset_id="deribit_options_chain_live", venue="deribit", dataset="options_chain",
            rows=rows["deribit_chain"],
            spec=DatasetSpec(
                "deribit_options_chain_live", require_bid_ask=True, event_time_required=False,
                max_event_lag_ms=120_000, check_price_jumps=True,
            ),
            raw=raw["deribit_chain"], endpoint="GET /public/get_book_summary_by_currency",
            source="deribit", instruments=sorted({r["symbol"] for r in rows["deribit_chain"]}),
            requested_range={"live_seconds": seconds, "snapshot_interval_s": float(self.cfg['coverage'].get('chain_interval_s', 60.0))},
            proxy_only=False, live_signal_allowed=True,
            limitations=[
                "Book summary has no per-row event timestamp and no Greeks; strike/expiry/multiplier come from "
                "the instrument metadata snapshot captured in the same run.",
            ],
        )
        return {
            "run_id": self.run_id,
            "seconds": seconds,
            "elapsed_s": round(elapsed, 2),
            "clock": self.clock.summary(),
            "thread_errors": thread_errors,
            "results": self.results,
            "errors": self.errors,
        }

    # ------------------------------------------------------------- delta l2
    def l2(self, seconds: int) -> Dict[str, Any]:
        """Bounded Delta ob_updates L2 capture; read-only public market data."""
        seconds = int(seconds)
        if seconds < 10:
            raise ValueError("L2 capture must be at least 10 seconds")
        symbols = [cfg["delta_symbol"] for cfg in self.assets.values()]
        underlying = {cfg["delta_symbol"]: cfg["deribit_currency"] for cfg in self.assets.values()}
        self._seed_clock_reference()
        self.http.fetch(f"{DELTA}/v2/tickers/{symbols[0]}")  # diagnostics only once a reference is seeded
        log.info("delta L2 capture starting: %ss symbols=%s run_id=%s", seconds, symbols, self.run_id)
        writer = RawWriter(self.lake, "delta", "l2_orderbook", run_id=self.run_id)
        started = time.monotonic()
        rows, stats = asyncio.run(
            delta_l2.capture_delta_l2(
                symbols=symbols,
                seconds=seconds,
                raw_writer=writer,
                underlying_by_symbol=underlying,
                clock_ms=self.clock.now_ms,
            )
        )
        elapsed = time.monotonic() - started
        raw = writer.finalize()
        self._write_dataset(
            dataset_id="delta_l2_orderbook_live",
            venue="delta",
            dataset="l2_orderbook",
            rows=rows,
            spec=DatasetSpec(
                "delta_l2_orderbook_live",
                require_bid_ask=True,
                max_event_lag_ms=5_000,
                max_future_skew_ms=5_000,
                duplicate_keys=("source_row_id",),
                check_sequence=True,
                check_l2=True,
                check_crossed=True,
            ),
            raw=raw,
            endpoint="WS ob_updates",
            source="delta",
            instruments=symbols,
            requested_range={"live_seconds": seconds, "channel": delta_l2.DELTA_L2_CHANNEL},
            proxy_only=False,
            live_signal_allowed=True,
            limitations=[
                "Full-depth snapshots and incremental levels are preserved verbatim in raw JSONL; normalized rows "
                "keep top-of-book plus the top 10 levels per side.",
                "Sequence gaps, checksum mismatches and liveness gaps force a resubscribe; they are counted, never filled.",
                "ob_updates timestamps are epoch microseconds per the API global rule; raw_event_time keeps the venue value.",
                "Read-only public market data; no order, risk, execution or scoring path is touched.",
            ],
            extra={"l2_capture": stats.to_dict(), "clock": self.clock.summary()},
        )
        return {
            "run_id": self.run_id,
            "seconds": seconds,
            "elapsed_s": round(elapsed, 2),
            "symbols": symbols,
            "l2_capture": stats.to_dict(),
            "results": self.results,
            "errors": self.errors,
        }

    def l2_replay(self, raw_root: str) -> Dict[str, Any]:
        """Deterministic replay of captured Delta L2 raw JSONL; read-only input."""
        started = time.monotonic()
        raw_root = str(raw_root)
        files = l2_replay.discover_raw_files(raw_root)
        frames = list(l2_replay.iter_raw_frames(files))
        underlying = {cfg["delta_symbol"].upper(): cfg["deribit_currency"] for cfg in self.assets.values()}
        replay = l2_replay.replay_frames(frames, underlying_by_symbol=underlying)
        elapsed = time.monotonic() - started
        symbols = sorted(replay.final_books)
        log.info(
            "delta L2 replay %s: files=%d frames=%d rows=%d segments=%d gaps=%d",
            raw_root, len(files), replay.stats.frames, len(replay.rows),
            replay.stats.segments, replay.stats.sequence_gaps,
        )
        self._write_dataset(
            dataset_id="delta_l2_orderbook_replay",
            venue="delta",
            dataset="l2_orderbook",
            rows=replay.rows,
            spec=DatasetSpec(
                "delta_l2_orderbook_replay",
                require_bid_ask=True,
                freshness_mode="archive",
                duplicate_keys=("source_row_id",),
                check_sequence=True,
                check_l2=True,
                check_crossed=True,
            ),
            raw=None,
            endpoint="REPLAY raw_immutable/delta/l2_orderbook",
            source="delta",
            instruments=symbols,
            requested_range={"raw_root": raw_root, "files": [str(f) for f in files]},
            proxy_only=False,
            live_signal_allowed=False,
            limitations=[
                "Replay reads immutable raw JSONL only; it performs no network request and writes no raw data.",
                (
                    "Normalized rows keep top-of-book plus the top 10 levels per side; full depth is retained in the "
                    "source raw records and summarised by the full-depth book digest in the manifest."
                ),
                (
                    "A sequence gap, checksum mismatch or invalid book ends the segment; no row is emitted until the "
                    "next venue snapshot and gaps are never filled."
                ),
                "Rows are historical replay state, reused for research only; they are not a live signal.",
            ],
            extra={
                "l2_replay": replay.stats.to_dict(),
                "final_books": replay.final_books,
                "row_digest": replay.row_digest,
                "source_raw_files": [
                    {"path": str(path), "sha256": sha256_bytes(path.read_bytes())}
                    for path in files
                ],
            },
        )
        return {
            "run_id": self.run_id,
            "raw_root": raw_root,
            "elapsed_s": round(elapsed, 2),
            "files": [str(f) for f in files],
            "symbols": symbols,
            "l2_replay": replay.stats.to_dict(),
            "final_books": replay.final_books,
            "row_digest": replay.row_digest,
            "results": self.results,
            "errors": self.errors,
        }

    # ------------------------------------------------------------- historical
    def historical(self, days: int = 14) -> Dict[str, Any]:
        days = int(days)

        # Delta instrument metadata (first request also calibrates the venue clock)
        prods = self.http.fetch(f"{DELTA}/v2/products?contract_types=perpetual_futures")
        now = self.clock.now_ms()
        end_ms = now
        start_ms = now - days * 86_400_000
        log.info("historical acquisition: %s days ending %s", days, iso_utc(end_ms))
        w = RawWriter(self.lake, "delta", "perp_products", run_id=self.run_id)
        w.append_json(prods.payload, endpoint="/v2/products?contract_types=perpetual_futures",
                      fetched_at_ms=prods.receive_ms, meta=_meta(prods))
        self._delta_products(dataset_id="delta_option_products")
        perp_rows = _stamp_local(sources.normalize_delta_products(prods.payload, receive_ts=prods.receive_ms), prods)
        raw_perps = w.finalize()
        self._write_dataset(
            dataset_id="delta_perp_products", venue="delta", dataset="perp_products", rows=perp_rows,
            spec=DatasetSpec("delta_perp_products", event_time_required=False),
            raw=raw_perps, endpoint="GET /v2/products?contract_types=perpetual_futures",
            source="delta", instruments=sorted({r["symbol"] for r in perp_rows}),
            requested_range={"snapshot": True},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Static metadata snapshot."],
        )

        # Delta candles: 2-day windows, venue cap is ~4,000 one-minute bars.
        candle_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "delta", "candles", run_id=self.run_id)
        delta_chunks = plan_time_chunks(start_ms, end_ms, ARCHIVE_CHUNK_MS)
        delta_symbols = [c["delta_symbol"] for c in self.assets.values()]
        for asset, cfg in self.assets.items():
            sym = cfg["delta_symbol"]
            for chunk_start, chunk_end in delta_chunks:
                url = (f"{DELTA}/v2/history/candles?resolution=1m&symbol={sym}"
                       f"&start={chunk_start // 1000}&end={chunk_end // 1000}")
                try:
                    f = self.http.fetch(url)
                    w.append_json(f.payload, endpoint="/v2/history/candles", fetched_at_ms=f.receive_ms, meta=_meta(f))
                    candle_rows.extend(_stamp_local(
                        sources.normalize_delta_candles(
                            f.payload, symbol=sym, underlying=asset, resolution_ms=60_000,
                            receive_ts=f.receive_ms,
                        ), f))
                except Exception as exc:
                    self._record_error(
                        "delta_candles_14d", f"candles {sym} {iso_utc(chunk_start)}", exc
                    )
        candle_rows, delta_dupes = dedupe_rows(candle_rows, ("symbol", "event_timestamp_utc"))
        raw_candles = w.finalize()
        self._write_dataset(
            dataset_id="delta_candles_14d", venue="delta", dataset="candles", rows=candle_rows,
            spec=DatasetSpec("delta_candles_14d", require_price=True, freshness_mode="archive",
                             expected_interval_ms=60_000, check_price_jumps=False),
            raw=raw_candles, endpoint="GET /v2/history/candles?resolution=1m",
            source="delta", instruments=delta_symbols,
            requested_range={"start_utc": iso_utc(start_ms), "end_utc": iso_utc(end_ms),
                             "resolution": "1m", "chunks": len(delta_chunks),
                             "expected_bars_per_instrument":
                                 expected_bar_count(start_ms, end_ms, 60_000)},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Candles cannot reconstruct tick order flow or L2 execution."],
            extra={"bar_coverage": _bar_coverage(candle_rows, delta_symbols, start_ms, end_ms, 60_000),
                   "boundary_duplicates_removed": delta_dupes},
        )

        # Delta trades snapshot (no historical trade archive found on the public API)
        trade_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "delta", "trades_snapshot", run_id=self.run_id)
        for asset, cfg in self.assets.items():
            sym = cfg["delta_symbol"]
            try:
                f = self.http.fetch(f"{DELTA}/v2/trades/{sym}")
                w.append_json(f.payload, endpoint=f"/v2/trades/{sym}", fetched_at_ms=f.receive_ms, meta=_meta(f))
                trade_rows.extend(_stamp_local(
                    sources.normalize_delta_trades(f.payload, symbol=sym, underlying=asset,
                                                   receive_ts=f.receive_ms), f))
            except Exception as exc:
                self._record_error("delta_trades_snapshot", f"trades {sym}", exc)
        raw_trades = w.finalize()
        self._write_dataset(
            dataset_id="delta_trades_snapshot", venue="delta", dataset="trades_snapshot",
            rows=trade_rows,
            spec=DatasetSpec("delta_trades_snapshot", require_price=True, max_event_lag_ms=60_000,
                             duplicate_keys=("source_row_id",)),
            raw=raw_trades, endpoint="GET /v2/trades/{symbol}", source="delta",
            instruments=[c["delta_symbol"] for c in self.assets.values()],
            requested_range={"snapshot": True},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Public REST exposes only ~50 recent prints; no historical trade archive was found."],
        )

        # Deribit metadata
        dm = self._deribit_instruments(suffix="historical")

        # Deribit funding
        funding_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "deribit", "funding", run_id=self.run_id)
        for asset, cfg in self.assets.items():
            sym = cfg["deribit_perp"]
            url = (f"{DERIBIT}/public/get_funding_rate_history?instrument_name={sym}"
                   f"&start_timestamp={start_ms}&end_timestamp={end_ms}")
            try:
                f = self.http.fetch(url)
                w.append_json(f.payload, endpoint="/public/get_funding_rate_history",
                              fetched_at_ms=f.receive_ms, meta=_meta(f))
                result = f.payload.get("result") if isinstance(f.payload, dict) else []
                funding_rows.extend(_stamp_local(
                    sources.normalize_deribit_funding(result, symbol=sym, receive_ts=f.receive_ms), f))
            except Exception as exc:
                self._record_error("deribit_funding_14d", f"funding {sym}", exc)
        raw_funding = w.finalize()
        self._write_dataset(
            dataset_id="deribit_funding_14d", venue="deribit", dataset="funding",
            rows=funding_rows,
            spec=DatasetSpec("deribit_funding_14d", freshness_mode="archive",
                             duplicate_keys=("source_row_id",)),
            raw=raw_funding, endpoint="GET /public/get_funding_rate_history", source="deribit",
            instruments=[c["deribit_perp"] for c in self.assets.values()],
            requested_range={"start_utc": iso_utc(start_ms), "end_utc": iso_utc(end_ms)},
            proxy_only=False, live_signal_allowed=True,
            limitations=["interest_8h is the realized 8h rate; interest_1h retained separately, never derived."],
        )

        # Deribit candles: 2-day windows, venue cap is ~5,000 one-minute bars.
        chart_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "deribit", "candles", run_id=self.run_id)
        chart_chunks = plan_time_chunks(start_ms, end_ms, ARCHIVE_CHUNK_MS)
        chart_symbols = [c["deribit_perp"] for c in self.assets.values()]
        for asset, cfg in self.assets.items():
            sym = cfg["deribit_perp"]
            for chunk_start, chunk_end in chart_chunks:
                url = (f"{DERIBIT}/public/get_tradingview_chart_data?instrument_name={sym}"
                       f"&start_timestamp={chunk_start}&end_timestamp={chunk_end}&resolution=1")
                try:
                    f = self.http.fetch(url)
                    w.append_json(f.payload, endpoint="/public/get_tradingview_chart_data",
                                  fetched_at_ms=f.receive_ms, meta=_meta(f))
                    result = f.payload.get("result") if isinstance(f.payload, dict) else {}
                    chart_rows.extend(_stamp_local(
                        sources.normalize_deribit_chart(result, symbol=sym, underlying=asset,
                                                        resolution_ms=60_000, receive_ts=f.receive_ms), f))
                except Exception as exc:
                    self._record_error(
                        "deribit_candles_14d", f"chart {sym} {iso_utc(chunk_start)}", exc
                    )
        chart_rows, chart_dupes = dedupe_rows(chart_rows, ("symbol", "event_timestamp_utc"))
        raw_chart = w.finalize()
        self._write_dataset(
            dataset_id="deribit_candles_14d", venue="deribit", dataset="candles",
            rows=chart_rows,
            spec=DatasetSpec("deribit_candles_14d", require_price=True,
                             freshness_mode="archive", expected_interval_ms=60_000),
            raw=raw_chart, endpoint="GET /public/get_tradingview_chart_data", source="deribit",
            instruments=chart_symbols,
            requested_range={"start_utc": iso_utc(start_ms), "end_utc": iso_utc(end_ms),
                             "resolution": "1m", "chunks": len(chart_chunks),
                             "expected_bars_per_instrument":
                                 expected_bar_count(start_ms, end_ms, 60_000)},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Reference candles; not an execution price."],
            extra={"bar_coverage": _bar_coverage(chart_rows, chart_symbols, start_ms, end_ms, 60_000),
                   "boundary_duplicates_removed": chart_dupes},
        )

        # Deribit recent trades
        deribit_trade_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "deribit", "trades", run_id=self.run_id)
        for asset, cfg in self.assets.items():
            sym = cfg["deribit_perp"]
            url = f"{DERIBIT}/public/get_last_trades_by_instrument?instrument_name={sym}&count=1000"
            try:
                f = self.http.fetch(url)
                w.append_json(f.payload, endpoint="/public/get_last_trades_by_instrument",
                              fetched_at_ms=f.receive_ms, meta=_meta(f))
                result = f.payload.get("result") if isinstance(f.payload, dict) else {}
                deribit_trade_rows.extend(_stamp_local(
                    sources.normalize_deribit_trades(result, receive_ts=f.receive_ms), f))
            except Exception as exc:
                self._record_error("deribit_trades_1000", f"trades {sym}", exc)
        raw_dtrades = w.finalize()
        self._write_dataset(
            dataset_id="deribit_trades_1000", venue="deribit", dataset="trades",
            rows=deribit_trade_rows,
            spec=DatasetSpec("deribit_trades_1000", require_price=True, max_event_lag_ms=86_400_000,
                             duplicate_keys=("trade_id",), check_sequence=True),
            raw=raw_dtrades, endpoint="GET /public/get_last_trades_by_instrument",
            source="deribit", instruments=[c["deribit_perp"] for c in self.assets.values()],
            requested_range={"count": 1000},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Recent trades only; no full historical trade archive downloaded."],
        )

        # ATM option ticker snapshot (Greeks)
        atm_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "deribit", "option_ticker", run_id=self.run_id)
        for asset, cfg in self.assets.items():
            cur = cfg["deribit_currency"]
            perp = cfg["deribit_perp"]
            try:
                pf = self.http.fetch(f"{DERIBIT}/public/ticker?instrument_name={perp}")
                mark = None
                pres = pf.payload.get("result") if isinstance(pf.payload, dict) else {}
                if pres:
                    mark = float(pres.get("mark_price") or pres.get("index_price") or 0) or None
                selected = self._atm_instruments(dm["options"].values(), cur, mark, per_asset=4)
                for sym in selected:
                    f = self.http.fetch(f"{DERIBIT}/public/ticker?instrument_name={sym}")
                    w.append_json(f.payload, endpoint="/public/ticker", fetched_at_ms=f.receive_ms, meta=_meta(f))
                    result = f.payload.get("result") if isinstance(f.payload, dict) else {}
                    atm_rows.extend(_stamp_local(
                        sources.normalize_deribit_option_ticker(
                            result, receive_ts=f.receive_ms, instrument_meta=dm["options"].get(sym, {})
                        ), f))
            except Exception as exc:
                self._record_error("deribit_option_ticker_snapshot", f"atm {cur}", exc)
        raw_atm = w.finalize()
        self._write_dataset(
            dataset_id="deribit_option_ticker_snapshot", venue="deribit", dataset="option_ticker",
            rows=atm_rows,
            spec=DatasetSpec("deribit_option_ticker_snapshot", require_bid_ask=True,
                             max_event_lag_ms=60_000, duplicate_keys=("trade_id",)),
            raw=raw_atm, endpoint="GET /public/ticker", source="deribit",
            instruments=sorted({r["symbol"] for r in atm_rows}),
            requested_range={"snapshot": True},
            proxy_only=False, live_signal_allowed=True,
            limitations=["Bounded ATM sample for Greeks provenance; not a full option tick archive."],
        )

        # Binance proxy: daily klines, one day of aggTrades, monthly funding.
        self._binance_proxy(days, end_ms)
        # Bybit proxy: funding, open interest, recent trades.
        self._bybit_proxy(days, end_ms)
        # Reference event calendar raw capture.
        self._reference_capture()

        report = self.report()
        return {
            "run_id": self.run_id,
            "days": days,
            "clock": self.clock.summary(),
            "results": self.results,
            "errors": self.errors,
            "coverage": report,
        }

    @staticmethod
    def _atm_instruments(
        instruments: Iterable[Dict[str, Any]], currency: str, mark: Optional[float], per_asset: int = 4
    ) -> List[str]:
        now_ms = utc_now_ms()
        candidates = []
        for item in instruments:
            name = str(item.get("instrument_name") or "")
            if not name.startswith(f"{currency}-"):
                continue
            expiry = int(item.get("expiration_timestamp") or 0)
            if expiry < now_ms + 7 * 86_400_000 or expiry > now_ms + 60 * 86_400_000:
                continue
            candidates.append(item)
        if not candidates:
            return []
        expiries = sorted({int(c["expiration_timestamp"]) for c in candidates})
        chosen_expiry = expiries[0]
        near = [c for c in candidates if int(c["expiration_timestamp"]) == chosen_expiry]
        if mark:
            near.sort(key=lambda c: abs(float(c.get("strike") or 0) - mark))
        out: List[str] = []
        for option_type in ("call", "put"):
            picked = [c for c in near if c.get("option_type") == option_type][: max(1, per_asset // 2)]
            out.extend(str(c["instrument_name"]) for c in picked)
        return out

    def _binance_proxy(self, days: int, end_ms: int) -> None:
        # Klines: daily archives, bounded by `days`.
        kline_rows: List[Dict[str, Any]] = []
        w = RawWriter(self.lake, "binance", "futures_klines", run_id=self.run_id)
        funding_rows: List[Dict[str, Any]] = []
        fw = RawWriter(self.lake, "binance", "futures_funding", run_id=self.run_id)
        agg_rows: List[Dict[str, Any]] = []
        aw = RawWriter(self.lake, "binance", "futures_aggtrades", run_id=self.run_id)
        end_day = datetime.fromtimestamp(end_ms / 1000, tz=timezone.utc).date()
        day_list = [end_day - timedelta(days=i) for i in range(1, days + 1)]
        for asset, cfg in self.assets.items():
            sym = cfg["binance_symbol"]
            for day in day_list:
                url = (f"{BINANCE_VISION}/data/futures/um/daily/klines/{sym}/1m/"
                       f"{sym}-1m-{day.isoformat()}.zip")
                try:
                    f = self.http.fetch(url, parse_json=False, max_bytes=5 * 1024 * 1024)
                    w.write_blob(f.body, filename=f"{sym}-1m-{day}.zip", endpoint=url,
                                 fetched_at_ms=f.receive_ms, meta=_meta(f))
                    rows = parse_zip_csv(f.body)
                    kline_rows.extend(sources.normalize_binance_klines(
                        rows, symbol=sym, target_symbol=cfg["delta_symbol"], receive_ts=f.receive_ms,
                        resolution_ms=60_000, endpoint="data.binance.vision daily klines",
                    ))
                except Exception as exc:
                    self._record_error("binance_klines_14d", f"klines {sym} {day}", exc)
            # One day of aggTrades per asset, bounded.
            agg_day = day_list[0]
            url = (f"{BINANCE_VISION}/data/futures/um/daily/aggTrades/{sym}/"
                   f"{sym}-aggTrades-{agg_day.isoformat()}.zip")
            try:
                f = self.http.fetch(url, parse_json=False, max_bytes=120 * 1024 * 1024)
                aw.write_blob(f.body, filename=f"{sym}-aggTrades-{agg_day}.zip", endpoint=url,
                              fetched_at_ms=f.receive_ms, meta=_meta(f))
                rows = tail_zip_csv(f.body, 50_000)
                agg_rows.extend(sources.normalize_binance_aggtrades(
                    rows, symbol=sym, target_symbol=cfg["delta_symbol"], receive_ts=f.receive_ms,
                    endpoint="data.binance.vision daily aggTrades tail sample (50k prints)",
                ))
            except Exception as exc:
                self._record_error("binance_aggtrades_1d", f"aggTrades {sym}", exc)
            # Monthly funding: only complete months are published as archives.
            last_complete = end_day.replace(day=1) - timedelta(days=1)
            months = sorted({
                (last_complete.replace(day=1).year, last_complete.replace(day=1).month),
                ((last_complete.replace(day=1) - timedelta(days=1)).replace(day=1).year,
                 (last_complete.replace(day=1) - timedelta(days=1)).replace(day=1).month),
            })
            for year, month in months:
                url = (f"{BINANCE_VISION}/data/futures/um/monthly/fundingRate/{sym}/"
                       f"{sym}-fundingRate-{year:04d}-{month:02d}.zip")
                try:
                    f = self.http.fetch(url, parse_json=False, max_bytes=5 * 1024 * 1024)
                    fw.write_blob(f.body, filename=f"{sym}-funding-{year}-{month:02d}.zip",
                                  endpoint=url, fetched_at_ms=f.receive_ms, meta=_meta(f))
                    rows = parse_zip_csv(f.body)
                    funding_rows.extend(sources.normalize_binance_funding(
                        rows, symbol=sym, target_symbol=cfg["delta_symbol"], receive_ts=f.receive_ms,
                        endpoint="data.binance.vision monthly fundingRate",
                    ))
                except Exception as exc:
                    self._record_error("binance_funding_monthly", f"funding {sym} {year}-{month}", exc)
        self._write_dataset(
            dataset_id="binance_klines_14d", venue="binance", dataset="futures_klines",
            rows=kline_rows,
            spec=DatasetSpec("binance_klines_14d", require_price=True,
                             freshness_mode="archive",
                             expected_interval_ms=60_000, proxy_expected=True),
            raw=w.finalize(), endpoint="data.binance.vision futures/um daily klines",
            source="binance", instruments=[c["binance_symbol"] for c in self.assets.values()],
            requested_range={"days": days, "resolution": "1m"},
            proxy_only=True, live_signal_allowed=False,
            limitations=["PROXY ONLY. Binance is not Delta execution truth and is not a live decision input."],
        )
        self._write_dataset(
            dataset_id="binance_aggtrades_1d", venue="binance", dataset="futures_aggtrades",
            rows=agg_rows,
            spec=DatasetSpec("binance_aggtrades_1d", require_price=True,
                             freshness_mode="archive",
                             duplicate_keys=("trade_id",), proxy_expected=True),
            raw=aw.finalize(), endpoint="data.binance.vision futures/um daily aggTrades",
            source="binance", instruments=[c["binance_symbol"] for c in self.assets.values()],
            requested_range={"days": 1},
            proxy_only=True, live_signal_allowed=False,
            limitations=["PROXY ONLY. aggTrades are aggregated prints, not Delta fills or L2."],
        )
        self._write_dataset(
            dataset_id="binance_funding_monthly", venue="binance", dataset="futures_funding",
            rows=funding_rows,
            spec=DatasetSpec("binance_funding_monthly", freshness_mode="archive",
                             duplicate_keys=("source_row_id",), proxy_expected=True),
            raw=fw.finalize(), endpoint="data.binance.vision futures/um monthly fundingRate",
            source="binance", instruments=[c["binance_symbol"] for c in self.assets.values()],
            requested_range={"months": sorted({f"{y}-{m:02d}" for y, m in
                                               {(d.year, d.month) for d in day_list}})},
            proxy_only=True, live_signal_allowed=False,
            limitations=["PROXY ONLY. Binance funding is not Delta funding."],
        )

    def _bybit_proxy(self, days: int, end_ms: int) -> None:
        start_ms = end_ms - days * 86_400_000
        funding_rows: List[Dict[str, Any]] = []
        fw = RawWriter(self.lake, "bybit", "funding", run_id=self.run_id)
        oi_rows: List[Dict[str, Any]] = []
        ow = RawWriter(self.lake, "bybit", "open_interest", run_id=self.run_id)
        trade_rows: List[Dict[str, Any]] = []
        tw = RawWriter(self.lake, "bybit", "trades", run_id=self.run_id)
        for asset, cfg in self.assets.items():
            sym = cfg["bybit_symbol"]
            try:
                url = (f"{BYBIT}/v5/market/funding/history?category=linear&symbol={sym}"
                       f"&startTime={start_ms}&endTime={end_ms}&limit=200")
                f = self.http.fetch(url)
                fw.append_json(f.payload, endpoint="/v5/market/funding/history",
                               fetched_at_ms=f.receive_ms, meta=_meta(f))
                items = (((f.payload or {}).get("result") or {}).get("list") or [])
                funding_rows.extend(sources.normalize_bybit_funding(
                    items, symbol=sym, target_symbol=cfg["delta_symbol"],
                    receive_ts=f.receive_ms, endpoint="GET /v5/market/funding/history"))
            except Exception as exc:
                self._record_error("bybit_funding_14d", f"funding {sym}", exc)
            try:
                url = (f"{BYBIT}/v5/market/open-interest?category=linear&symbol={sym}"
                       f"&intervalTime=5min&limit=200")
                f = self.http.fetch(url)
                ow.append_json(f.payload, endpoint="/v5/market/open-interest",
                               fetched_at_ms=f.receive_ms, meta=_meta(f))
                items = (((f.payload or {}).get("result") or {}).get("list") or [])
                oi_rows.extend(sources.normalize_bybit_oi(
                    items, symbol=sym, target_symbol=cfg["delta_symbol"],
                    receive_ts=f.receive_ms, endpoint="GET /v5/market/open-interest"))
            except Exception as exc:
                self._record_error("bybit_open_interest", f"oi {sym}", exc)
            try:
                url = f"{BYBIT}/v5/market/recent-trade?category=linear&symbol={sym}&limit=1000"
                f = self.http.fetch(url)
                tw.append_json(f.payload, endpoint="/v5/market/recent-trade",
                               fetched_at_ms=f.receive_ms, meta=_meta(f))
                items = (((f.payload or {}).get("result") or {}).get("list") or [])
                trade_rows.extend(sources.normalize_bybit_trades(
                    items, symbol=sym, target_symbol=cfg["delta_symbol"],
                    receive_ts=f.receive_ms, endpoint="GET /v5/market/recent-trade"))
            except Exception as exc:
                self._record_error("bybit_trades", f"trades {sym}", exc)
        self._write_dataset(
            dataset_id="bybit_funding_14d", venue="bybit", dataset="funding", rows=funding_rows,
            spec=DatasetSpec("bybit_funding_14d", freshness_mode="archive",
                             duplicate_keys=("source_row_id",), proxy_expected=True),
            raw=fw.finalize(), endpoint="GET /v5/market/funding/history", source="bybit",
            instruments=[c["bybit_symbol"] for c in self.assets.values()],
            requested_range={"start_utc": iso_utc(start_ms), "end_utc": iso_utc(end_ms)},
            proxy_only=True, live_signal_allowed=False,
            limitations=["PROXY ONLY. Bybit funding is not Delta funding."],
        )
        self._write_dataset(
            dataset_id="bybit_open_interest", venue="bybit", dataset="open_interest", rows=oi_rows,
            spec=DatasetSpec("bybit_open_interest", max_event_lag_ms=86_400_000,
                             duplicate_keys=("source_row_id",), proxy_expected=True),
            raw=ow.finalize(), endpoint="GET /v5/market/open-interest", source="bybit",
            instruments=[c["bybit_symbol"] for c in self.assets.values()],
            requested_range={"interval": "5min", "limit": 200},
            proxy_only=True, live_signal_allowed=False,
            limitations=["PROXY ONLY. 5-minute OI snapshots, not Delta OI."],
        )
        self._write_dataset(
            dataset_id="bybit_trades", venue="bybit", dataset="trades", rows=trade_rows,
            spec=DatasetSpec("bybit_trades", require_price=True, max_event_lag_ms=86_400_000,
                             duplicate_keys=("trade_id",), proxy_expected=True),
            raw=tw.finalize(), endpoint="GET /v5/market/recent-trade", source="bybit",
            instruments=[c["bybit_symbol"] for c in self.assets.values()],
            requested_range={"limit": 1000},
            proxy_only=True, live_signal_allowed=False,
            limitations=[
                "PROXY ONLY. Recent-trade sample; Bybit public daily archive was verified at "
                "55,065,579 bytes for BTCUSDT 2026-10-22 but not downloaded to respect the bounded-download rule.",
            ],
        )

    def _reference_capture(self) -> None:
        year = datetime.now(tz=timezone.utc).year
        refs = [
            ("fomc_calendar", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
             "FOMC meeting dates"),
            ("bls_release_schedule", f"https://www.bls.gov/schedule/news_release/{year}_sched.htm",
             "BLS release schedule"),
            ("tardis_home", "https://tardis.dev/",
             "Tardis public site reachability; no purchase"),
        ]
        events: List[Dict[str, Any]] = []
        writer = RawWriter(self.lake, "reference", "event_calendar", run_id=self.run_id)
        for name, url, _purpose in refs:
            try:
                f = self.http.fetch(url, parse_json=False, max_bytes=5 * 1024 * 1024)
                writer.write_blob(f.body, filename=f"{name}.html", endpoint=url,
                                  fetched_at_ms=f.receive_ms, meta=_meta(f))
                if name == "fomc_calendar":
                    events.extend(self._parse_fomc(f.body.decode("utf-8", errors="replace")))
            except Exception as exc:
                self._record_error("reference_event_calendar", name, exc)
        raw = writer.finalize()
        ref_dir = self.lake.path("reference", "event_calendar")
        ref_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "captured_at_utc": iso_utc(self.clock.now_ms()),
            "events": events,
            "provenance": [
                {"name": name, "url": url, "purpose": purpose} for name, url, purpose in refs
            ],
            "limitations": [
                "Parsed FOMC dates are reference metadata, not a complete economic calendar.",
                "No paid calendar provider is used.",
            ],
            "raw": raw,
        }
        (ref_dir / "events.json").write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    @staticmethod
    def _parse_fomc(html: str) -> List[Dict[str, Any]]:
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"&nbsp;?", " ", text)
        text = re.sub(r"\s+", " ", text)
        events: List[Dict[str, Any]] = []
        pattern = re.compile(
            r"(January|February|March|April|May|June|July|August|September|October|November|December)"
            r"\s+(\d{1,2})(?:-(\d{1,2}))?[,\s]+(20\d{2})"
        )
        for match in pattern.finditer(text):
            month, day, end_day, year = match.groups()
            try:
                start = datetime.strptime(f"{month} {day} {year}", "%B %d %Y").replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if not (2020 <= start.year <= 2030):
                continue
            events.append({
                "event": "FOMC_MEETING",
                "date_utc": start.date().isoformat(),
                "end_date_utc": (
                    datetime.strptime(f"{month} {end_day} {year}", "%B %d %Y").date().isoformat()
                    if end_day else start.date().isoformat()
                ),
                "source": "federalreserve.gov FOMC calendar",
            })
        unique = {(e["date_utc"], e["end_date_utc"]): e for e in events}
        return [unique[k] for k in sorted(unique)]

    # ------------------------------------------------------------- report
    def report(self) -> Dict[str, Any]:
        cumulative_path = self.lake.manifest_dir / "phase2_manifest.json"
        if not cumulative_path.exists():
            raise RuntimeError("no Phase 2 manifest yet; run acquisition first")
        cumulative = json.loads(cumulative_path.read_text(encoding="utf-8"))
        quality = {}
        qdir = self.lake.report_dir / "phase2" / "quality"
        if qdir.exists():
            for path in sorted(qdir.glob("*.json")):
                doc = json.loads(path.read_text(encoding="utf-8"))
                quality[doc["dataset_id"]] = doc.get("quality", {})
        datasets = []
        for dataset_id, entry in sorted(cumulative.get("datasets", {}).items()):
            q = quality.get(dataset_id, {})
            datasets.append({
                "dataset_id": dataset_id,
                "rows": entry.get("row_count"),
                "source": entry.get("source"),
                "proxy_only": entry.get("proxy_only"),
                "live_signal_allowed": entry.get("live_signal_allowed"),
                "time_range": entry.get("time_range"),
                "raw_sha256": entry.get("raw_sha256"),
                "normalized_sha256": entry.get("normalized_sha256"),
                "local_path": entry.get("local_path"),
                "quality": {
                    "freshness_mode": q.get("freshness_mode"),
                    "valid": q.get("valid"),
                    "partial": q.get("partial"),
                    "invalid": q.get("invalid"),
                    "duplicates": q.get("duplicates"),
                    "sequence_gaps": q.get("sequence_gaps"),
                    "crossed_books": q.get("crossed_books"),
                    "stale_rows": q.get("stale_rows"),
                    "future_events": q.get("future_events"),
                    "flags": q.get("flags"),
                    "lag_ms": q.get("lag_ms"),
                },
                "limitations": entry.get("limitations", []),
            })
        layer_coverage = self.lake.coverage()
        report: Dict[str, Any] = {
            "generated_at_utc": iso_utc(self.clock.now_ms()),
            "manifest_version": cumulative.get("manifest_version"),
            "schema_version": cumulative.get("schema_version"),
            "data_lake_root": cumulative.get("data_lake_root"),
            "clock": self.clock.summary(),
            "datasets": datasets,
            "layers": layer_coverage["layers"],
            "errors": self.errors,
            "proxy_policy": {
                "venues": sorted(list(self.cfg.get("proxy", {}).get("venues", []))),
                "target_venue": self.cfg.get("proxy", {}).get("target_venue", "delta"),
                "rule": "proxy rows are permanently proxy_only=true and live_signal_allowed=false",
            },
        }
        joins = self._pit_evidence()
        report["pit_joins"] = joins
        outdir = self.lake.report_dir / "phase2"
        outdir.mkdir(parents=True, exist_ok=True)
        (outdir / "coverage_report.json").write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str), encoding="utf-8"
        )
        (outdir / "coverage_report.md").write_text(self._render_markdown(report), encoding="utf-8")
        return report

    def _load_parquet(self, dataset_id: str):
        path = self.lake.manifest_dir / "phase2" / f"{dataset_id}.json"
        if not path.exists():
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
        latest = doc.get("latest", {})
        local = (latest.get("normalized") or {}).get("path")
        if not local or not Path(local).exists():
            return None
        try:
            return pq.read_table(local)
        except Exception as exc:
            log.warning("cannot read %s: %s", local, exc)
            return None

    def _pit_evidence(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        join_dir = self.lake.report_dir / "phase2" / "joins"
        join_dir.mkdir(parents=True, exist_ok=True)

        def run(name: str, left_id: str, right_id: str, max_age_ms: int,
                left_time: str, right_time: str, extra_left: Sequence[str] = ()) -> None:
            left_tbl = self._load_parquet(left_id)
            right_tbl = self._load_parquet(right_id)
            if left_tbl is None or right_tbl is None:
                out[name] = {"status": "MISSING_INPUT", "left": left_id, "right": right_id}
                return
            if "underlying" not in left_tbl.column_names or "underlying" not in right_tbl.column_names:
                out[name] = {"status": "MISSING_KEY", "left": left_id, "right": right_id}
                return
            cols = ["underlying", left_time] + [c for c in extra_left if c in left_tbl.column_names]
            left = left_tbl.select([c for c in cols if c in left_tbl.column_names])
            right_cols = ["underlying", right_time, "event_timestamp_utc", "mark_price", "price",
                          "bid_price", "ask_price", "bid_size", "ask_size", "open_interest",
                          "funding_rate", "implied_volatility", "data_status"]
            right = right_tbl.select([c for c in right_cols if c in right_tbl.column_names])
            try:
                joined = asof_join(left, right, left_time=left_time, right_time=right_time,
                                   keys=("underlying",), max_age_ms=max_age_ms,
                                   event_time_required=True)
                summary = join_summary(joined)
                leakage = summary.get("leakage_rows", 0)
                if leakage:
                    assert_no_leakage(joined)
                target = join_dir / f"{name}.parquet"
                pq.write_table(joined, target, compression="zstd")
                complete_inputs = all(
                    row.get("event_timestamp_utc") is not None
                    and row.get("source_file") and row.get("source_payload_sha256")
                    and row.get("data_status") in ("REAL", "PROXY")
                    for tbl in (left_tbl, right_tbl) for row in tbl.to_pylist()
                )
                all_joined = summary["rows"] > 0 and summary["status_counts"].get("JOINED", 0) == summary["rows"]
                out[name] = {
                    "status": "JOINED_BOUNDED" if all_joined and complete_inputs else "INSUFFICIENT_DATA",
                    "input_provenance_fields_complete": bool(complete_inputs),
                    "left": left_id, "right": right_id,
                    "summary": summary,
                    "parquet": str(target),
                    "sha256": sha256_bytes(target.read_bytes()),
                }
            except Exception as exc:
                out[name] = {"status": "ERROR", "error": str(exc), "left": left_id, "right": right_id}

        run("delta_ticker_vs_deribit_reference", "delta_ticker_live", "deribit_perp_ticker_live",
            2000, "receive_timestamp_utc", "receive_timestamp_utc",
            extra_left=("symbol", "price", "event_timestamp_utc"))
        run("delta_trade_vs_delta_ticker", "delta_trades_live", "delta_ticker_live",
            5000, "receive_timestamp_utc", "receive_timestamp_utc",
            extra_left=("symbol", "price", "event_timestamp_utc"))
        run("deribit_option_vs_perp_reference", "deribit_options_chain_live", "deribit_perp_ticker_live",
            120000, "receive_timestamp_utc", "receive_timestamp_utc",
            extra_left=("symbol", "strike", "expiry"))
        return out

    @staticmethod
    def _render_markdown(report: Dict[str, Any]) -> str:
        lines = [
            "# Phase 2 coverage report",
            "",
            f"Generated: {report.get('generated_at_utc')}",
            f"Manifest version: {report.get('manifest_version')}",
            f"Data lake root: `{report.get('data_lake_root')}`",
            "",
            "## Clock",
            "",
            f"`{json.dumps(report.get('clock', {}), sort_keys=True)}`",
            "",
            "## Datasets",
            "",
            "| dataset | rows | proxy | valid | partial | invalid | dup | gaps | crossed |",
            "|---|---:|---|---:|---:|---:|---:|---:|---:|",
        ]
        for d in report.get("datasets", []):
            q = d.get("quality") or {}
            lines.append(
                f"| {d['dataset_id']} | {d.get('rows')} | {d.get('proxy_only')} | "
                f"{q.get('valid')} | {q.get('partial')} | {q.get('invalid')} | "
                f"{q.get('duplicates')} | {q.get('sequence_gaps')} | {q.get('crossed_books')} |"
            )
        lines += ["", "## Point-in-time joins", ""]
        for name, info in (report.get("pit_joins") or {}).items():
            lines.append(f"- **{name}**: {info.get('status')} `{info.get('summary', {})}`")
        lines += ["", "## Errors", ""]
        if report.get("errors"):
            for e in report["errors"]:
                lines.append(f"- {e.get('dataset_id')} [{e.get('stage')}]: {e.get('error')}")
        else:
            lines.append("None.")
        lines += ["", "## Layer coverage", ""]
        for layer, info in (report.get("layers") or {}).items():
            lines.append(f"- {layer}: files={info.get('files')} bytes={info.get('bytes')}")
        lines.append("")
        return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase 2 data acquisition")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    h = sub.add_parser("historical")
    h.add_argument("--days", type=int, default=None)
    l = sub.add_parser("live")
    l.add_argument("--seconds", type=int, default=None)
    q = sub.add_parser("l2")
    q.add_argument("--seconds", type=int, default=None)
    r = sub.add_parser("l2-replay")
    r.add_argument("--raw-root", required=True)
    sub.add_parser("report")
    sub.add_parser("all")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = _parser().parse_args(argv)
    cfg = load_config()
    coverage = cfg.get("coverage", {})
    pipeline = Pipeline(cfg)
    if args.command == "init":
        print(json.dumps(pipeline.lake.init(), indent=2))
        print(json.dumps(pipeline.lake.coverage(), indent=2))
        return 0
    if args.command == "historical":
        result = pipeline.historical(args.days or int(coverage.get("history_days", 14)))
    elif args.command == "live":
        result = pipeline.live(args.seconds or int(coverage.get("live_capture_seconds", 900)))
    elif args.command == "l2":
        result = pipeline.l2(args.seconds or 60)
    elif args.command == "l2-replay":
        result = pipeline.l2_replay(args.raw_root)
    elif args.command == "all":
        result = pipeline.historical(int(coverage.get("history_days", 14)))
        live_result = pipeline.live(int(coverage.get("live_capture_seconds", 900)))
        result["live"] = live_result
    else:
        result = pipeline.report()
    print(json.dumps(result, indent=2, sort_keys=True, default=str)[:12000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
