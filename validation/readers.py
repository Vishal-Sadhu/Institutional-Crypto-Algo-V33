"""Read-only access to existing Phase 5/6/7 SQLite files. No new schema."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from features.feature_manifest import MANIFEST_BY_KEY
from validation.eventrisk_replay import HistoricalFunding

_RAW_COLS = (
    "seq_global, exchange, channel, kind, symbol, underlying, "
    "event_ts_ms, ingest_ts_ms, payload"
)


def _open_ro(path: Path) -> sqlite3.Connection:
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only=ON")
    conn.row_factory = sqlite3.Row
    return conn


def sqlite_user_version(path: Path) -> int:
    """Observed PRAGMA user_version from an existing store file. Not invented."""
    conn = _open_ro(path)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


class Phase5FundingReader:
    """Deribit funding snapshots from Phase 5 `events` (channel=funding)."""

    def __init__(self, raw_db_path: Path) -> None:
        self._path = Path(raw_db_path)

    def user_version(self) -> int:
        return sqlite_user_version(self._path)

    def funding_up_to(
        self,
        now_ms: float,
        symbol: str = "BTC-PERPETUAL",
        exchange: str = "deribit",
    ) -> List[HistoricalFunding]:
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                f"SELECT {_RAW_COLS} FROM events "
                "WHERE exchange = ? AND channel = ? AND symbol = ? "
                "AND kind != 'gap' AND event_ts_ms <= ? "
                "ORDER BY event_ts_ms ASC, seq_global ASC",
                (exchange, "funding", symbol, float(now_ms)),
            ).fetchall()
        finally:
            conn.close()
        out: List[HistoricalFunding] = []
        for r in rows:
            payload = r["payload"]
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except json.JSONDecodeError:
                    payload = {}
            payload = payload or {}
            raw_nf = payload.get("next_funding")
            try:
                nf = float(raw_nf) if raw_nf is not None else None
            except (TypeError, ValueError):
                nf = None
            try:
                rate = float(payload.get("rate") or 0.0)
            except (TypeError, ValueError):
                rate = 0.0
            out.append(
                HistoricalFunding(
                    event_ts_ms=float(r["event_ts_ms"]),
                    rate=rate,
                    next_funding_raw=nf if nf and nf > 0 else None,
                    symbol=str(r["symbol"]),
                    exchange=str(r["exchange"]),
                    next_funding_unit="unresolved",
                )
            )
        return out


class Phase6FeatureReader:
    def __init__(self, feature_db_path: Path) -> None:
        self._path = Path(feature_db_path)

    def user_version(self) -> int:
        return sqlite_user_version(self._path)

    def snapshot_at(
        self,
        feature_key: str,
        underlying: str,
        bucket_ts_ms: float,
        feature_version: int = 1,
    ) -> Optional[Dict[str, Any]]:
        spec = MANIFEST_BY_KEY.get(feature_key)
        conn = _open_ro(self._path)
        try:
            row = conn.execute(
                "SELECT feature_key, feature_version, underlying, bucket_ts_ms, "
                "event_ts_ms, value, status, status_reason, src_lag_ms "
                "FROM feature_snapshot WHERE feature_key = ? AND feature_version = ? "
                "AND underlying = ? AND bucket_ts_ms = ?",
                (feature_key, int(feature_version), underlying, float(bucket_ts_ms)),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return {
            "feature_key": row["feature_key"],
            "feature_version": int(row["feature_version"]),
            "underlying": row["underlying"],
            "bucket_ts_ms": float(row["bucket_ts_ms"]),
            "event_ts_ms": float(row["event_ts_ms"] or 0.0),
            "value": None if row["value"] is None else float(row["value"]),
            "status": str(row["status"] or ""),
            "status_reason": str(row["status_reason"] or ""),
            "src_lag_ms": row["src_lag_ms"],
            "grid_ms": int(spec.grid_ms) if spec is not None else 0,
        }

    def snapshots_for_key(
        self,
        feature_key: str,
        underlying: str,
        feature_version: int = 1,
    ) -> List[Dict[str, Any]]:
        spec = MANIFEST_BY_KEY.get(feature_key)
        grid = int(spec.grid_ms) if spec is not None else 0
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                "SELECT feature_key, feature_version, underlying, bucket_ts_ms, "
                "event_ts_ms, value, status, status_reason, src_lag_ms "
                "FROM feature_snapshot WHERE feature_key = ? AND feature_version = ? "
                "AND underlying = ? ORDER BY bucket_ts_ms ASC",
                (feature_key, int(feature_version), underlying),
            ).fetchall()
        finally:
            conn.close()
        return [
            {
                "feature_key": r["feature_key"],
                "feature_version": int(r["feature_version"]),
                "underlying": r["underlying"],
                "bucket_ts_ms": float(r["bucket_ts_ms"]),
                "event_ts_ms": float(r["event_ts_ms"] or 0.0),
                "value": None if r["value"] is None else float(r["value"]),
                "status": str(r["status"] or ""),
                "status_reason": str(r["status_reason"] or ""),
                "src_lag_ms": r["src_lag_ms"],
                "grid_ms": grid,
            }
            for r in rows
        ]

    def manifest_rows(self) -> List[Dict[str, Any]]:
        """Persisted Phase 6 manifest rows. Same columns FeatureStore writes."""
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                "SELECT feature_key, feature_version, definition_hash, grid_ms, active "
                "FROM feature_manifest ORDER BY feature_key, feature_version"
            ).fetchall()
        finally:
            conn.close()
        return [
            {
                "feature_key": str(r["feature_key"]),
                "feature_version": int(r["feature_version"]),
                "definition_hash": str(r["definition_hash"]),
                "grid_ms": int(r["grid_ms"]),
                "active": int(r["active"]),
            }
            for r in rows
        ]

    def snapshot_inventory(self) -> List[Dict[str, Any]]:
        """Read-only counts/spans. Does not join, fill, or mutate the store."""
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                "SELECT underlying, feature_key, status, COUNT(*) AS n, "
                "MIN(bucket_ts_ms) AS t0, MAX(bucket_ts_ms) AS t1 "
                "FROM feature_snapshot "
                "GROUP BY underlying, feature_key, status "
                "ORDER BY underlying, feature_key, status"
            ).fetchall()
        finally:
            conn.close()
        out: List[Dict[str, Any]] = []
        for r in rows:
            t0 = None if r["t0"] is None else float(r["t0"])
            t1 = None if r["t1"] is None else float(r["t1"])
            out.append({
                "underlying": str(r["underlying"]),
                "feature_key": str(r["feature_key"]),
                "status": str(r["status"] or ""),
                "n": int(r["n"]),
                "t0_ms": t0,
                "t1_ms": t1,
                "span_ms": 0.0 if t0 is None or t1 is None else (t1 - t0),
            })
        return out


class Phase7LabelReader:
    def __init__(self, label_db_path: Path) -> None:
        self._path = Path(label_db_path)

    def user_version(self) -> int:
        return sqlite_user_version(self._path)

    def label_at(
        self,
        underlying: str,
        label_ts_ms: float,
        horizon_ms: int,
        label_version: int = 1,
    ) -> Optional[Dict[str, Any]]:
        conn = _open_ro(self._path)
        try:
            row = conn.execute(
                "SELECT h.label_ts_ms, h.horizon_ms, h.return_bps, h.high_bps, "
                "h.low_bps, h.status, h.reason, a.anchor_status "
                "FROM label_horizon h "
                "JOIN label_anchor a ON a.label_version = h.label_version "
                "AND a.underlying = h.underlying AND a.label_ts_ms = h.label_ts_ms "
                "WHERE h.label_version = ? AND h.underlying = ? "
                "AND h.label_ts_ms = ? AND h.horizon_ms = ?",
                (int(label_version), underlying, float(label_ts_ms), int(horizon_ms)),
            ).fetchone()
        finally:
            conn.close()
        if row is None:
            return None
        return {
            "label_ts_ms": float(row["label_ts_ms"]),
            "horizon_ms": int(row["horizon_ms"]),
            "return_bps": None if row["return_bps"] is None else float(row["return_bps"]),
            "high_bps": None if row["high_bps"] is None else float(row["high_bps"]),
            "low_bps": None if row["low_bps"] is None else float(row["low_bps"]),
            "status": str(row["status"] or ""),
            "reason": str(row["reason"] or ""),
            "anchor_status": str(row["anchor_status"] or ""),
        }

    def horizons_for(
        self,
        underlying: str,
        horizon_ms: int,
        label_version: int = 1,
    ) -> List[Dict[str, Any]]:
        """All persisted horizons for one underlying/horizon. Same join as label_at."""
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                "SELECT h.label_ts_ms, h.horizon_ms, h.return_bps, h.high_bps, "
                "h.low_bps, h.status, h.reason, a.anchor_status "
                "FROM label_horizon h "
                "JOIN label_anchor a ON a.label_version = h.label_version "
                "AND a.underlying = h.underlying AND a.label_ts_ms = h.label_ts_ms "
                "WHERE h.label_version = ? AND h.underlying = ? AND h.horizon_ms = ? "
                "ORDER BY h.label_ts_ms ASC",
                (int(label_version), underlying, int(horizon_ms)),
            ).fetchall()
        finally:
            conn.close()
        return [
            {
                "label_ts_ms": float(r["label_ts_ms"]),
                "horizon_ms": int(r["horizon_ms"]),
                "return_bps": None if r["return_bps"] is None else float(r["return_bps"]),
                "high_bps": None if r["high_bps"] is None else float(r["high_bps"]),
                "low_bps": None if r["low_bps"] is None else float(r["low_bps"]),
                "status": str(r["status"] or ""),
                "reason": str(r["reason"] or ""),
                "anchor_status": str(r["anchor_status"] or ""),
            }
            for r in rows
        ]

    def manifest_rows(self) -> List[Dict[str, Any]]:
        """Persisted Phase 7 label_manifest rows."""
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                "SELECT label_version, horizon_ms, settle_ms, mark_source, "
                "definition_hash, active FROM label_manifest "
                "ORDER BY label_version, horizon_ms"
            ).fetchall()
        finally:
            conn.close()
        return [
            {
                "label_version": int(r["label_version"]),
                "horizon_ms": int(r["horizon_ms"]),
                "settle_ms": int(r["settle_ms"]),
                "mark_source": str(r["mark_source"]),
                "definition_hash": str(r["definition_hash"]),
                "active": int(r["active"]),
            }
            for r in rows
        ]

    def label_inventory(self) -> List[Dict[str, Any]]:
        """Read-only counts/spans by underlying, horizon, status. No fill."""
        conn = _open_ro(self._path)
        try:
            rows = conn.execute(
                "SELECT underlying, horizon_ms, status, COUNT(*) AS n, "
                "MIN(label_ts_ms) AS t0, MAX(label_ts_ms) AS t1, "
                "SUM(CASE WHEN return_bps IS NULL THEN 1 ELSE 0 END) AS n_null "
                "FROM label_horizon "
                "GROUP BY underlying, horizon_ms, status "
                "ORDER BY underlying, horizon_ms, status"
            ).fetchall()
        finally:
            conn.close()
        out: List[Dict[str, Any]] = []
        for r in rows:
            t0 = None if r["t0"] is None else float(r["t0"])
            t1 = None if r["t1"] is None else float(r["t1"])
            out.append({
                "underlying": str(r["underlying"]),
                "horizon_ms": int(r["horizon_ms"]),
                "status": str(r["status"] or ""),
                "n": int(r["n"]),
                "n_null_return": int(r["n_null"] or 0),
                "t0_ms": t0,
                "t1_ms": t1,
                "span_ms": 0.0 if t0 is None or t1 is None else (t1 - t0),
            })
        return out
