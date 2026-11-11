"""Immutable raw capture, versioned Parquet normalization and manifests."""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from storage.phase2.schema import (
    ARROW_SCHEMA,
    SCHEMA_VERSION,
    coerce_row,
    iso_utc,
    null_counts,
    rows_to_table,
    utc_now_ms,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config" / "phase2.yaml"

LAYERS = (
    "raw_immutable",
    "normalized",
    "reference",
    "features",
    "labels",
    "reports",
    "manifests",
    "proxy",
    "paper",
    "backups",
)

_SAFE = re.compile(r"[^A-Za-z0-9_.=-]+")


def load_config(path: Optional[Path] = None) -> Dict[str, Any]:
    cfg_path = Path(path) if path else CONFIG_PATH
    with cfg_path.open("r", encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    env_root = os.environ.get("V33_DATA_LAKE_ROOT")
    if env_root:
        cfg["data_lake_root"] = env_root
    return cfg


def safe_name(value: str) -> str:
    return _SAFE.sub("_", str(value)).strip("_") or "unnamed"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp-{uuid.uuid4().hex[:8]}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _date_from_ms(ms: Optional[int]) -> str:
    if not ms:
        return _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y-%m-%d")
    return _dt.datetime.fromtimestamp(ms / 1000.0, tz=_dt.timezone.utc).strftime("%Y-%m-%d")


class Lake:
    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or load_config()
        self.root = Path(self.config["data_lake_root"])
        self.project_root = PROJECT_ROOT
        self.manifest_dir = self.project_root / self.config.get("project_manifest_dir", "data/manifests")
        self.report_dir = self.project_root / self.config.get("project_report_dir", "data/reports")
        self.schema_version = str(self.config.get("schema_version", SCHEMA_VERSION))

    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    def init(self) -> Dict[str, str]:
        created: Dict[str, str] = {}
        for layer in LAYERS:
            path = self.path(layer)
            path.mkdir(parents=True, exist_ok=True)
            created[layer] = str(path)
        for path in (self.manifest_dir, self.report_dir):
            path.mkdir(parents=True, exist_ok=True)
        (self.project_root / "data" / "raw_immutable").mkdir(parents=True, exist_ok=True)
        (self.project_root / "data" / "normalized").mkdir(parents=True, exist_ok=True)
        return created

    def dataset_dir(self, layer: str, venue: str, dataset: str, day: Optional[str] = None) -> Path:
        if layer not in LAYERS:
            raise ValueError(f"unknown layer: {layer}")
        base = self.path(layer, safe_name(venue), safe_name(dataset))
        return base / f"date={day}" if day else base

    def coverage(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"root": str(self.root), "layers": {}}
        for layer in LAYERS:
            base = self.path(layer)
            files = [p for p in base.rglob("*") if p.is_file()] if base.exists() else []
            out["layers"][layer] = {
                "exists": base.exists(),
                "files": len(files),
                "bytes": sum(p.stat().st_size for p in files),
            }
        return out


class RawWriter:
    """Append-only JSONL or exclusive binary capture for one dataset/run."""

    def __init__(self, lake: Lake, venue: str, dataset: str, run_id: Optional[str] = None) -> None:
        self.lake = lake
        self.venue = safe_name(venue)
        self.dataset = safe_name(dataset)
        self.run_id = run_id or (
            _dt.datetime.now(tz=_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        )
        self._fh = None
        self._jsonl_path: Optional[Path] = None
        self._lines = 0
        self._bytes = 0
        self._first_ts: Optional[int] = None
        self._last_ts: Optional[int] = None
        self.blobs: List[Dict[str, Any]] = []

    @property
    def run_id_(self) -> str:
        return self.run_id

    def _open(self, fetched_at_ms: int) -> None:
        if self._fh is not None:
            return
        day = _date_from_ms(fetched_at_ms)
        directory = self.lake.dataset_dir("raw_immutable", self.venue, self.dataset, day)
        directory.mkdir(parents=True, exist_ok=True)
        self._jsonl_path = directory / f"run={self.run_id}.jsonl"
        self._fh = self._jsonl_path.open("x", encoding="utf-8", newline="\n")

    def append_json(
        self,
        payload: Any,
        *,
        endpoint: str,
        fetched_at_ms: Optional[int] = None,
        content_type: str = "application/json",
        meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        fetched = int(fetched_at_ms if fetched_at_ms is not None else utc_now_ms())
        self._open(fetched)
        payload_bytes = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        record = {
            "fetched_at_utc": iso_utc(fetched),
            "endpoint": endpoint,
            "content_type": content_type,
            "payload_sha256": sha256_bytes(payload_bytes),
            "meta": meta or {},
            "payload": payload,
        }
        line = json.dumps(record, sort_keys=True, separators=(",", ":"), default=str) + "\n"
        self._fh.write(line)  # type: ignore[union-attr]
        self._fh.flush()  # type: ignore[union-attr]
        self._lines += 1
        self._bytes += len(line.encode("utf-8"))
        self._first_ts = fetched if self._first_ts is None else min(self._first_ts, fetched)
        self._last_ts = fetched if self._last_ts is None else max(self._last_ts, fetched)
        return {"payload_sha256": record["payload_sha256"], "line": self._lines, "fetched_at_utc": record["fetched_at_utc"]}

    def write_blob(
        self,
        data: bytes,
        *,
        filename: str,
        endpoint: str,
        fetched_at_ms: Optional[int] = None,
        meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        fetched = int(fetched_at_ms if fetched_at_ms is not None else utc_now_ms())
        day = _date_from_ms(fetched)
        directory = self.lake.dataset_dir("raw_immutable", self.venue, self.dataset, day) / f"run={self.run_id}" / "blobs"
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / safe_name(filename)
        digest = sha256_bytes(data)
        meta_path = path.with_suffix(path.suffix + ".meta.json")
        if path.exists():
            existing = sha256_file(path)
            if existing != digest:
                raise FileExistsError(f"immutable raw collision: {path}")
        else:
            with path.open("xb") as fh:
                fh.write(data)
            _atomic_write(
                meta_path,
                json.dumps(
                    {
                        "endpoint": endpoint,
                        "fetched_at_utc": iso_utc(fetched),
                        "sha256": digest,
                        "bytes": len(data),
                        "meta": meta or {},
                    },
                    indent=2,
                    sort_keys=True,
                ),
            )
        record = {"path": str(path), "sha256": digest, "bytes": len(data), "endpoint": endpoint,
                  "fetched_at_utc": iso_utc(fetched), "meta": meta or {}}
        self.blobs.append(record)
        self._first_ts = fetched if self._first_ts is None else min(self._first_ts, fetched)
        self._last_ts = fetched if self._last_ts is None else max(self._last_ts, fetched)
        return record

    def finalize(self) -> Dict[str, Any]:
        if self._fh is not None:
            self._fh.close()
            self._fh = None
        raw: Dict[str, Any] = {
            "run_id": self.run_id,
            "venue": self.venue,
            "dataset": self.dataset,
            "jsonl_path": str(self._jsonl_path) if self._jsonl_path else None,
            "jsonl_sha256": sha256_file(self._jsonl_path) if self._jsonl_path and self._jsonl_path.exists() else None,
            "jsonl_bytes": self._jsonl_path.stat().st_size if self._jsonl_path and self._jsonl_path.exists() else 0,
            "records": self._lines,
            "first_fetch_utc": iso_utc(self._first_ts),
            "last_fetch_utc": iso_utc(self._last_ts),
            "blobs": self.blobs,
        }
        return raw

    def __enter__(self) -> "RawWriter":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.finalize()


class NormalizedWriter:
    def __init__(self, lake: Lake) -> None:
        self.lake = lake

    def write(
        self,
        rows: Iterable[Dict[str, Any]],
        *,
        venue: str,
        dataset: str,
        partition_day: Optional[str] = None,
    ) -> Dict[str, Any]:
        prepared = [coerce_row(dict(r)) for r in rows]
        if not prepared:
            raise ValueError("refusing to write an empty normalized dataset")
        prepared.sort(
            key=lambda r: (
                r.get("event_timestamp_utc") or 0,
                r.get("receive_timestamp_utc") or 0,
                str(r.get("source_row_id") or ""),
            )
        )
        canonical = json.dumps(prepared, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        logical = sha256_bytes(canonical)
        day = partition_day or _date_from_ms(
            min((r.get("event_timestamp_utc") or r.get("receive_timestamp_utc") or 0) for r in prepared)
        )
        directory = self.lake.dataset_dir("normalized", venue, dataset, day)
        directory.mkdir(parents=True, exist_ok=True)
        final = directory / f"part-{logical[:16]}-{len(prepared)}rows.parquet"
        table = rows_to_table(prepared)
        if not table.schema.equals(ARROW_SCHEMA):
            raise ValueError("normalized table does not match canonical schema")

        if final.exists():
            existing = sha256_file(final)
            tmp = directory / f".tmp-{uuid.uuid4().hex}.parquet"
            pq.write_table(table, tmp, compression="zstd", version="2.6")
            new_sha = sha256_file(tmp)
            tmp.unlink()
            if new_sha != existing:
                raise FileExistsError(f"normalized content collision: {final}")
        else:
            tmp = directory / f".tmp-{uuid.uuid4().hex}.parquet"
            pq.write_table(table, tmp, compression="zstd", version="2.6")
            os.replace(tmp, final)

        event_ts = [r.get("event_timestamp_utc") for r in prepared if r.get("event_timestamp_utc")]
        receive_ts = [r.get("receive_timestamp_utc") for r in prepared if r.get("receive_timestamp_utc")]
        return {
            "path": str(final),
            "sha256": sha256_file(final),
            "bytes": final.stat().st_size,
            "rows": table.num_rows,
            "partition_day": day,
            "logical_sha256": logical,
            "event_time_min_utc": iso_utc(min(event_ts) if event_ts else None),
            "event_time_max_utc": iso_utc(max(event_ts) if event_ts else None),
            "receive_time_min_utc": iso_utc(min(receive_ts) if receive_ts else None),
            "receive_time_max_utc": iso_utc(max(receive_ts) if receive_ts else None),
            "columns": table.num_columns,
            "null_counts": null_counts(table),
            "schema_version": SCHEMA_VERSION,
        }


class ManifestStore:
    def __init__(self, lake: Lake) -> None:
        self.lake = lake
        self.root = lake.manifest_dir / "phase2"
        self.root.mkdir(parents=True, exist_ok=True)

    def _dataset_path(self, dataset_id: str) -> Path:
        return self.root / f"{safe_name(dataset_id)}.json"

    def record(self, record: Dict[str, Any], *, now_ms: Optional[int] = None) -> Dict[str, Any]:
        dataset_id = str(record["dataset_id"])
        path = self._dataset_path(dataset_id)
        previous = {}
        if path.exists():
            previous = json.loads(path.read_text(encoding="utf-8"))
        versions = list(previous.get("versions", []))
        version = len(versions) + 1
        entry = dict(record)
        entry["manifest_schema_version"] = "1.0.0"
        entry["dataset_version"] = version
        entry["recorded_at_utc"] = iso_utc(now_ms if now_ms is not None else utc_now_ms())
        canonical = json.dumps(entry, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        entry["content_sha256"] = sha256_bytes(canonical)
        versions.append(entry)
        document = {
            "dataset_id": dataset_id,
            "schema_version": SCHEMA_VERSION,
            "versions": versions,
            "latest": entry,
        }
        _atomic_write(path, json.dumps(document, indent=2, sort_keys=True, default=str))
        history = self.root / "history"
        history.mkdir(parents=True, exist_ok=True)
        _atomic_write(
            history / f"{safe_name(dataset_id)}__v{version}.json",
            json.dumps(entry, indent=2, sort_keys=True, default=str),
        )
        self._update_cumulative(entry, now_ms=now_ms)
        return entry

    def _update_cumulative(self, entry: Dict[str, Any], *, now_ms: Optional[int] = None) -> None:
        cumulative_path = self.lake.manifest_dir / "phase2_manifest.json"
        current: Dict[str, Any] = {}
        if cumulative_path.exists():
            current = json.loads(cumulative_path.read_text(encoding="utf-8"))
        datasets = dict(current.get("datasets", {}))
        version = int(current.get("manifest_version", 0)) + 1
        datasets[entry["dataset_id"]] = {
            "dataset_version": entry["dataset_version"],
            "content_sha256": entry["content_sha256"],
            "recorded_at_utc": entry["recorded_at_utc"],
            "source": entry.get("source"),
            "row_count": entry.get("row_count"),
            "time_range": entry.get("time_range"),
            "raw_sha256": entry.get("raw", {}).get("jsonl_sha256"),
            "normalized_sha256": entry.get("normalized", {}).get("sha256"),
            "proxy_only": entry.get("proxy_only", False),
            "live_signal_allowed": entry.get("live_signal_allowed", True),
            "local_path": entry.get("normalized", {}).get("path"),
            "limitations": entry.get("limitations", []),
        }
        document = {
            "schema_version": SCHEMA_VERSION,
            "manifest_version": version,
            "updated_at_utc": iso_utc(now_ms if now_ms is not None else utc_now_ms()),
            "data_lake_root": str(self.lake.root),
            "datasets": datasets,
        }
        document["content_sha256"] = sha256_bytes(
            json.dumps(document, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        )
        _atomic_write(cumulative_path, json.dumps(document, indent=2, sort_keys=True, default=str))


def build_record(
    *,
    dataset_id: str,
    source: str,
    endpoint: str,
    requested_range: Optional[Dict[str, Any]],
    instruments: List[str],
    raw: Optional[Dict[str, Any]],
    normalized: Dict[str, Any],
    proxy_only: bool,
    live_signal_allowed: bool,
    limitations: Optional[List[str]] = None,
    quality: Optional[Dict[str, Any]] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    record = {
        "dataset_id": dataset_id,
        "source": source,
        "endpoint": endpoint,
        "requested_range": requested_range,
        "instruments": instruments,
        "raw": raw or {},
        "normalized": normalized,
        "row_count": normalized.get("rows"),
        "time_range": {
            "event_min": normalized.get("event_time_min_utc"),
            "event_max": normalized.get("event_time_max_utc"),
            "receive_min": normalized.get("receive_time_min_utc"),
            "receive_max": normalized.get("receive_time_max_utc"),
        },
        "proxy_only": bool(proxy_only),
        "live_signal_allowed": bool(live_signal_allowed),
        "limitations": list(limitations or []),
        "quality": quality or {},
        "schema_version": SCHEMA_VERSION,
    }
    if extra:
        record.update(extra)
    return record
