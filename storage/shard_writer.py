"""Crash-safe immutable SQLite micro-batches for raw market events."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import socket
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from storage.raw_event_store import RawEventStore, SCHEMA_VERSION

logger = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def _tree_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.glob("events.sqlite3*") if p.is_file())


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class WriterLease:
    """One RawCapture writer per spool. Linux flock survives stale PID files."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._fh = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a+", encoding="utf-8")
        try:
            import fcntl
            fcntl.flock(self._fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:
            try:
                import msvcrt
                os.lseek(self._fh.fileno(), 0, os.SEEK_SET)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                self._fh.close()
                self._fh = None
                raise RuntimeError(f"raw shard writer already active: {self.path}") from exc
        except BlockingIOError as exc:
            self._fh.close()
            self._fh = None
            raise RuntimeError(f"raw shard writer already active: {self.path}") from exc
        self._fh.seek(0)
        self._fh.truncate()
        self._fh.write(json.dumps({"pid": os.getpid(), "host": socket.gethostname()}))
        self._fh.flush()

    def release(self) -> None:
        if self._fh is None:
            return
        try:
            import fcntl
            fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except ImportError:
            try:
                import msvcrt
                os.lseek(self._fh.fileno(), 0, os.SEEK_SET)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        except OSError:
            pass
        self._fh.close()
        self._fh = None


class ShardWriter:
    """Owns writing/ and atomically publishes sealed batches to ready/."""

    is_sharded = True

    def __init__(
        self,
        spool_dir: Path,
        *,
        max_bytes: Optional[int] = None,
        max_age_s: Optional[int] = None,
        check_rows: Optional[int] = None,
        check_s: float = 1.0,
        disk_usage_fn=shutil.disk_usage,
    ) -> None:
        self.root = Path(spool_dir)
        self.writing = self.root / "writing"
        self.ready = self.root / "ready"
        self.uploading = self.root / "uploading"
        self.failed = self.root / "failed"
        self.max_bytes = max_bytes or _env_int("V33_RAW_SHARD_MAX_BYTES", 250 * 1024 * 1024)
        self.max_age_s = max_age_s or _env_int("V33_RAW_SHARD_MAX_AGE_S", 300)
        self.check_rows = check_rows or _env_int("V33_RAW_SHARD_CHECK_ROWS", 500)
        self.check_s = float(check_s)
        self._disk_usage = disk_usage_fn
        self._lease = WriterLease(self.root / "writer.lock")
        self._store: Optional[RawEventStore] = None
        self._batch_dir: Optional[Path] = None
        self._batch_id: Optional[str] = None
        self._created = 0.0
        self._rows = 0
        self._first_ts = None
        self._last_ts = None
        self._last_check = 0.0
        self._closed = False
        self._paused = False
        self._pause_reason = ""
        self._lock = threading.RLock()
        self._metrics: Dict[str, Any] = {"shards_ready": 0, "rotations": 0, "disk_paused_drops": 0}

    def start(self) -> None:
        with self._lock:
            for d in (self.writing, self.ready, self.uploading, self.failed):
                d.mkdir(parents=True, exist_ok=True)
            self._lease.acquire()
            self._recover_writing()

    def _new_batch(self) -> None:
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        self._batch_id = f"raw-{stamp}-{uuid.uuid4().hex[:8]}"
        self._batch_dir = self.writing / self._batch_id
        self._batch_dir.mkdir()
        self._store = RawEventStore(self._batch_dir / "events.sqlite3")
        self._created = time.time()
        self._rows = 0
        self._first_ts = self._last_ts = None
        self._last_check = self._created

    def _recover_writing(self) -> None:
        for batch in sorted(self.writing.iterdir()):
            if not batch.is_dir():
                continue
            db = batch / "events.sqlite3"
            if not db.exists():
                self._move_failed(batch, "missing events.sqlite3 during writer recovery")
                continue
            try:
                store = RawEventStore(db)
                count = int(store.stats()["total_rows"])
                store.checkpoint_truncate()
                if store.quick_check() != "ok":
                    raise RuntimeError("SQLite quick_check failed")
                store.close()
                self._seal_existing(batch, count, recovered=True)
            except Exception as exc:
                self._move_failed(batch, f"writer recovery failed: {exc}")

    def _move_failed(self, batch: Path, reason: str) -> None:
        (batch / "failure.json").write_text(json.dumps({"reason": reason, "ts": time.time()}), encoding="utf-8")
        target = self.failed / batch.name
        if target.exists():
            target = self.failed / f"{batch.name}-{uuid.uuid4().hex[:6]}"
        os.rename(batch, target)

    def _seal_existing(self, batch: Path, rows: int, recovered: bool) -> Path:
        db = batch / "events.sqlite3"
        manifest = {
            "batch_id": batch.name,
            "schema_version": SCHEMA_VERSION,
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self._created or time.time())),
            "sealed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "rows": rows,
            "bytes": db.stat().st_size,
            "md5": _md5(db),
            "first_event_ts_ms": self._first_ts,
            "last_event_ts_ms": self._last_ts,
            "recovered": recovered,
        }
        tmp = batch / "manifest.json.tmp"
        tmp.write_text(json.dumps(manifest, sort_keys=True, indent=2), encoding="utf-8")
        os.replace(tmp, batch / "manifest.json")
        target = self.ready / batch.name
        os.rename(batch, target)
        self._metrics["shards_ready"] += 1
        return target

    def _rotate(self) -> None:
        if self._store is None or self._batch_dir is None:
            return
        if self._store.quick_check() != "ok":
            raise RuntimeError("SQLite quick_check failed before shard rotation")
        checkpoint = self._store.checkpoint_truncate()
        if checkpoint and int(checkpoint[0]) != 0:
            raise RuntimeError(f"SQLite WAL checkpoint busy: {checkpoint}")
        self._store.close()
        batch = self._batch_dir
        rows = self._rows
        self._store = None
        self._batch_dir = None
        self._seal_existing(batch, rows, recovered=False)
        self._metrics["rotations"] += 1

    def _apply_disk_policy(self) -> None:
        usage = self._disk_usage(self.root)
        pct = (usage.used / usage.total * 100.0) if usage.total else 100.0
        self._metrics["disk_used_pct"] = round(pct, 2)
        if pct >= 75:
            (self.root / ".urgent_upload").touch()
        if pct >= 70:
            (self.root / ".pause_optional").touch()
        if pct >= 80:
            if not self._paused:
                logger.critical("raw shard writes PAUSED at disk %.1f%%; PAPER remains independent", pct)
            self._paused, self._pause_reason = True, "disk>=80%"
        elif pct < 75 and self._paused:
            logger.warning("raw shard writes RESUMED at disk %.1f%%", pct)
            self._paused, self._pause_reason = False, ""
        elif pct >= 65:
            logger.warning("raw shard disk warning %.1f%%", pct)

    def insert(self, event: Dict[str, Any]) -> bool:
        with self._lock:
            if self._closed:
                return False
            now = time.time()
            should_check = self._rows % self.check_rows == 0 or now - self._last_check >= self.check_s
            if should_check:
                self._apply_disk_policy()
                self._last_check = now
            if self._paused:
                self._metrics["disk_paused_drops"] += 1
                return False
            if self._store is None:
                self._new_batch()
            self._store.insert(event)
            self._rows += 1
            ts = event.get("event_ts_ms")
            if self._first_ts is None:
                self._first_ts = ts
            self._last_ts = ts
            if should_check or self._rows % self.check_rows == 0:
                size = _tree_bytes(self._batch_dir)
                if size >= self.max_bytes or now - self._created >= self.max_age_s:
                    self._rotate()
            return True

    def force_rotate(self) -> None:
        with self._lock:
            self._rotate()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            try:
                self._rotate()
            finally:
                self._closed = True
                self._lease.release()

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            out = dict(self._metrics)
            out.update({"active_batch_id": self._batch_id, "active_rows": self._rows,
                        "paused": self._paused, "pause_reason": self._pause_reason})
            return out
