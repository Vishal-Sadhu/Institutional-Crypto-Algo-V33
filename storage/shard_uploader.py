"""Independent verified uploader for immutable raw-event shard directories."""
from __future__ import annotations

import hashlib
import gzip
import json
import logging
import os
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)


class UploadError(RuntimeError):
    pass


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class UploaderConfig:
    spool_dir: Path
    remote: str = "gdrive:V33_RAW_SHARDS"
    poll_s: float = 15.0
    timeout_s: float = 1800.0
    max_retry: int = 20
    gzip_level: int = 1

    @classmethod
    def from_env(cls) -> "UploaderConfig":
        return cls(
            spool_dir=Path(os.environ.get("V33_RAW_SPOOL_DIR", "datasets/raw_spool")),
            remote=os.environ.get("V33_RAW_REMOTE", "gdrive:V33_RAW_SHARDS"),
            poll_s=float(os.environ.get("V33_RAW_UPLOAD_POLL_S", "15")),
            timeout_s=float(os.environ.get("V33_RAW_UPLOAD_TIMEOUT_S", "1800")),
            max_retry=int(os.environ.get("V33_RAW_UPLOAD_MAX_RETRY", "20")),
            gzip_level=max(1, min(9, int(os.environ.get("V33_RAW_GZIP_LEVEL", "1")))),
        )


class ShardUploader:
    def __init__(self, config: UploaderConfig, runner: Callable = subprocess.run) -> None:
        self.cfg = config
        self.root = Path(config.spool_dir)
        self.ready = self.root / "ready"
        self.uploading = self.root / "uploading"
        self.failed = self.root / "failed"
        self._run_command = runner
        self._stop = False

    def _run(self, args, *, allow_missing: bool = False) -> subprocess.CompletedProcess:
        try:
            result = self._run_command(
                args, capture_output=True, text=True, timeout=self.cfg.timeout_s, check=False
            )
        except subprocess.TimeoutExpired as exc:
            raise UploadError(f"command timeout: {args[:2]}") from exc
        except OSError as exc:
            raise UploadError(f"cannot run {args[0]}: {exc}") from exc
        if result.returncode != 0 and not allow_missing:
            raise UploadError(f"command failed rc={result.returncode}: {result.stderr[-500:]}")
        return result

    def startup_recovery(self) -> None:
        for d in (self.ready, self.uploading, self.failed):
            d.mkdir(parents=True, exist_ok=True)
        for batch in sorted(self.uploading.iterdir()):
            if batch.is_dir():
                os.rename(batch, self.ready / batch.name)
        self._release_due_failures()

    def _release_due_failures(self) -> None:
        now = time.time()
        for batch in sorted(self.failed.iterdir()):
            retry_path = batch / "retry.json"
            if not batch.is_dir() or not retry_path.exists():
                continue
            try:
                retry = json.loads(retry_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if retry.get("attempt", 0) <= self.cfg.max_retry and retry.get("next_retry_ts", 0) <= now:
                os.rename(batch, self.ready / batch.name)

    def _remote_file(self, batch_id: str, name: str, *, temp: bool = False) -> str:
        base = self.cfg.remote.rstrip("/")
        if temp:
            return f"{base}/.uploading/{batch_id}/{name}.partial"
        return f"{base}/{batch_id}/{name}"

    def _remote_meta(self, remote_file: str) -> Optional[tuple]:
        size_result = self._run(["rclone", "size", "--json", remote_file], allow_missing=True)
        if size_result.returncode != 0:
            return None
        try:
            payload = json.loads(size_result.stdout)
            if int(payload.get("count", 0)) != 1:
                return None
            size = int(payload["bytes"])
        except (ValueError, KeyError, TypeError):
            return None
        md5_result = self._run(["rclone", "md5sum", remote_file], allow_missing=True)
        if md5_result.returncode != 0 or not md5_result.stdout.strip():
            return None
        return size, md5_result.stdout.split()[0].lower()

    def _verified(self, local: Path, remote_file: str) -> bool:
        meta = self._remote_meta(remote_file)
        return bool(meta and meta == (local.stat().st_size, _md5(local)))

    def _upload_one_file(self, local: Path, batch_id: str, remote_name: str) -> None:
        final = self._remote_file(batch_id, remote_name)
        if self._verified(local, final):
            return
        temp = self._remote_file(batch_id, remote_name, temp=True)
        self._run(["rclone", "copyto", str(local), temp, "--transfers", "1", "--checkers", "1"])
        if not self._verified(local, temp):
            raise UploadError(f"temporary remote verification failed: {batch_id}/{remote_name}")
        self._run(["rclone", "moveto", temp, final])
        if not self._verified(local, final):
            raise UploadError(f"final remote verification failed: {batch_id}/{remote_name}")

    def _validate_batch(self, batch: Path) -> dict:
        manifest_path = batch / "manifest.json"
        db = batch / "events.sqlite3"
        if not manifest_path.is_file():
            raise UploadError("batch missing manifest.json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("batch_id") != batch.name:
            raise UploadError("manifest batch_id does not match directory")
        if db.is_file() and (
            int(manifest.get("bytes", -1)) != db.stat().st_size
            or manifest.get("md5") != _md5(db)
        ):
            raise UploadError("local batch failed size/checksum validation")
        return manifest

    def _gzip_source_md5(self, archive: Path) -> tuple[int, str]:
        size = 0
        digest = hashlib.md5()
        try:
            with gzip.open(archive, "rb") as src:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    size += len(chunk)
                    digest.update(chunk)
        except (OSError, EOFError) as exc:
            raise UploadError(f"gzip integrity check failed: {exc}") from exc
        return size, digest.hexdigest()

    def _prepare_payload(self, batch: Path, manifest: dict) -> tuple[Path, Path]:
        """Create and verify a streaming gzip payload, then release the large DB."""
        db = batch / "events.sqlite3"
        archive = batch / "events.sqlite3.gz"
        transport_path = batch / "transport.json"
        tmp = batch / "events.sqlite3.gz.tmp"

        if not archive.exists():
            if not db.exists():
                raise UploadError("batch has neither events.sqlite3 nor verified gzip payload")
            try:
                with db.open("rb") as src, tmp.open("wb") as raw_out:
                    with gzip.GzipFile(
                        filename="events.sqlite3", mode="wb", fileobj=raw_out,
                        compresslevel=self.cfg.gzip_level, mtime=0,
                    ) as zipped:
                        shutil.copyfileobj(src, zipped, length=1024 * 1024)
                    raw_out.flush()
                    os.fsync(raw_out.fileno())
                os.replace(tmp, archive)
            finally:
                tmp.unlink(missing_ok=True)

        source_size, source_md5 = self._gzip_source_md5(archive)
        if source_size != int(manifest.get("bytes", -1)) or source_md5 != manifest.get("md5"):
            raise UploadError("compressed payload does not reproduce source size/checksum")

        transport = {
            "batch_id": batch.name,
            "codec": "gzip",
            "gzip_level": self.cfg.gzip_level,
            "payload": archive.name,
            "compressed_bytes": archive.stat().st_size,
            "compressed_md5": _md5(archive),
            "source_bytes": source_size,
            "source_md5": source_md5,
        }
        transport_tmp = batch / "transport.json.tmp"
        transport_tmp.write_text(json.dumps(transport, sort_keys=True, indent=2), encoding="utf-8")
        os.replace(transport_tmp, transport_path)
        if db.exists():
            db.unlink()
        return archive, transport_path

    def _record_failure(self, batch: Path, exc: Exception) -> None:
        old = batch / "retry.json"
        attempt = 1
        if old.exists():
            try:
                attempt = int(json.loads(old.read_text(encoding="utf-8")).get("attempt", 0)) + 1
            except (OSError, ValueError):
                pass
        delay = min(60 * (2 ** max(0, attempt - 1)), 3600)
        old.write_text(json.dumps({"attempt": attempt, "next_retry_ts": time.time() + delay,
                                   "error": str(exc), "updated_ts": time.time()}, indent=2), encoding="utf-8")
        target = self.failed / batch.name
        if batch.parent != self.failed:
            os.rename(batch, target)
        logger.error("raw shard upload failed batch=%s attempt=%d: %s", batch.name, attempt, exc)

    def process_once(self) -> bool:
        self._release_due_failures()
        candidates = [p for p in sorted(self.ready.iterdir()) if p.is_dir()]
        if not candidates:
            return False
        batch = candidates[0]
        claimed = self.uploading / batch.name
        os.rename(batch, claimed)
        try:
            manifest = self._validate_batch(claimed)
            payload, transport = self._prepare_payload(claimed, manifest)
            compressed_size = payload.stat().st_size
            self._upload_one_file(payload, claimed.name, payload.name)
            self._upload_one_file(claimed / "manifest.json", claimed.name, "manifest.json")
            # transport.json is last: its presence marks a complete compressed remote batch.
            self._upload_one_file(transport, claimed.name, "transport.json")
            shutil.rmtree(claimed)
            logger.info(
                "raw shard compressed, verified and deleted locally batch=%s source=%d compressed=%d",
                batch.name, int(manifest["bytes"]), compressed_size,
            )
        except Exception as exc:
            self._record_failure(claimed, exc)
        return True

    def run_forever(self) -> None:
        self.startup_recovery()
        while not self._stop:
            worked = self.process_once()
            urgent = self.root / ".urgent_upload"
            if urgent.exists():
                urgent.unlink(missing_ok=True)
            if not worked:
                time.sleep(max(1.0, self.cfg.poll_s))

    def stop(self, *_args) -> None:
        self._stop = True


def main() -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    uploader = ShardUploader(UploaderConfig.from_env())
    signal.signal(signal.SIGTERM, uploader.stop)
    signal.signal(signal.SIGINT, uploader.stop)
    uploader.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
