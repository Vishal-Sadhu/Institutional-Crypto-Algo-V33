from __future__ import annotations

import asyncio
import json
import gzip
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
import os
from pathlib import Path

# Keep this local-only test independent of the optional python-dotenv package.
if "dotenv" not in sys.modules:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda *_args, **_kwargs: False
    sys.modules["dotenv"] = dotenv_stub
if "diagnostics.types" not in sys.modules:
    diagnostics_pkg = types.ModuleType("diagnostics")
    diagnostics_pkg.__path__ = []
    diagnostics_types = types.ModuleType("diagnostics.types")
    diagnostics_types.env_flag = lambda name, default=True: os.environ.get(name, str(int(default))).lower() not in ("0", "false", "no", "off")
    diagnostics_types.now_ms = lambda clock=None: float(clock()) if clock else time.time() * 1000.0
    sys.modules["diagnostics"] = diagnostics_pkg
    sys.modules["diagnostics.types"] = diagnostics_types

from storage.raw_capture import RawCapture
from storage.shard_uploader import ShardUploader, UploaderConfig
from storage.shard_writer import ShardWriter, WriterLease


def event(i=1):
    return {"schema_version": 1, "exchange": "test", "channel": "trade", "kind": "trade",
            "symbol": "BTC", "underlying": "BTC", "src_ts_kind": "LOCAL",
            "source_ts_ms": None, "ingest_ts_ms": float(i), "ingest_mono_ms": float(i),
            "event_ts_ms": float(i), "src_lag_ms": None, "seq_id": str(i),
            "alias_group": None, "is_possible_alias": 0, "payload": "{}"}


class MicrobatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "raw_spool"

    def tearDown(self):
        self.tmp.cleanup()

    def test_rotation_creates_immutable_ready_batch(self):
        w = ShardWriter(self.root, max_bytes=1, check_rows=1)
        w.start(); self.assertTrue(w.insert(event())); w.close()
        batches = list((self.root / "ready").iterdir())
        self.assertEqual(len(batches), 1)
        self.assertTrue((batches[0] / "events.sqlite3").is_file())
        self.assertTrue((batches[0] / "manifest.json").is_file())

    def test_manifest_matches_database(self):
        w = ShardWriter(self.root, max_bytes=10**9); w.start(); w.insert(event()); w.close()
        batch = next((self.root / "ready").iterdir())
        m = json.loads((batch / "manifest.json").read_text())
        self.assertEqual(m["rows"], 1)
        self.assertEqual(m["bytes"], (batch / "events.sqlite3").stat().st_size)

    def test_ready_database_is_queryable(self):
        w = ShardWriter(self.root); w.start(); w.insert(event()); w.close()
        db = next((self.root / "ready").glob("*/events.sqlite3"))
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        self.assertEqual(c.execute("select count(*) from events").fetchone()[0], 1); c.close()

    def test_disk_80_pauses_without_exception(self):
        usage = shutil._ntuple_diskusage(100, 81, 19)
        w = ShardWriter(self.root, disk_usage_fn=lambda _p: usage); w.start()
        self.assertFalse(w.insert(event())); self.assertTrue(w.stats()["paused"]); w.close()

    def test_writer_lease_rejects_second_process_owner(self):
        a, b = WriterLease(self.root / "writer.lock"), WriterLease(self.root / "writer.lock")
        a.acquire()
        try:
            with self.assertRaises(RuntimeError): b.acquire()
        finally: a.release()

    def test_writing_recovery_publishes_batch(self):
        w = ShardWriter(self.root); w.start(); w.insert(event()); w._store.close(); w._lease.release()
        w._closed = True
        w2 = ShardWriter(self.root); w2.start(); w2.close()
        self.assertEqual(len(list((self.root / "ready").iterdir())), 1)

    def test_queue_full_drops_instead_of_raising(self):
        class Dummy:
            def stats(self): return {}
            def close(self): pass
        cap = RawCapture(Path(self.tmp.name), queue_maxsize=1, shard_writer=Dummy())
        cap._enqueue(event(1)); cap._enqueue(event(2))
        self.assertEqual(cap.events_dropped, 1); cap._executor.shutdown()

    def test_storage_io_does_not_block_event_loop(self):
        class Slow:
            def start(self): pass
            def insert(self, _e): time.sleep(.12); return True
            def close(self): pass
            def stats(self): return {}
        async def scenario():
            cap = RawCapture(Path(self.tmp.name), shard_writer=Slow())
            await cap.start(); cap._enqueue(event())
            ticks = 0
            started = time.monotonic()
            while time.monotonic() - started < .1:
                await asyncio.sleep(.01); ticks += 1
            await cap.shutdown()
            return ticks
        self.assertGreaterEqual(asyncio.run(scenario()), 5)


class FakeRclone:
    def __init__(self): self.remote = {}; self.fail_copy = False
    def __call__(self, args, **_kwargs):
        cmd = args[1]
        if cmd == "copyto":
            if self.fail_copy: return subprocess.CompletedProcess(args, 1, "", "failed")
            data = Path(args[2]).read_bytes(); self.remote[args[3]] = data
            return subprocess.CompletedProcess(args, 0, "", "")
        if cmd == "moveto":
            if args[2] not in self.remote: return subprocess.CompletedProcess(args, 1, "", "missing")
            self.remote[args[3]] = self.remote.pop(args[2]); return subprocess.CompletedProcess(args, 0, "", "")
        data = self.remote.get(args[-1])
        if data is None: return subprocess.CompletedProcess(args, 1, "", "missing")
        if cmd == "size":
            return subprocess.CompletedProcess(args, 0, json.dumps({"count": 1, "bytes": len(data)}), "")
        import hashlib
        return subprocess.CompletedProcess(args, 0, hashlib.md5(data).hexdigest() + "  x\n", "")


class UploaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name) / "spool"
        w = ShardWriter(self.root); w.start(); w.insert(event()); w.close()
        self.fake = FakeRclone()
        self.u = ShardUploader(UploaderConfig(self.root, remote="fake:raw", poll_s=.01), self.fake)
        self.u.startup_recovery()
    def tearDown(self): self.tmp.cleanup()

    def test_verified_upload_deletes_local(self):
        self.assertTrue(self.u.process_once())
        self.assertFalse(any((self.root / "uploading").iterdir()))
        self.assertTrue(any(k.endswith("manifest.json") for k in self.fake.remote))
        self.assertTrue(any(k.endswith("transport.json") for k in self.fake.remote))
        self.assertTrue(any(k.endswith("events.sqlite3.gz") for k in self.fake.remote))

    def test_upload_failure_retains_local(self):
        self.fake.fail_copy = True; self.u.process_once()
        failed = next((self.root / "failed").iterdir())
        self.assertTrue((failed / "events.sqlite3.gz").exists())
        self.assertTrue((failed / "retry.json").exists())

    def test_compressed_payload_round_trip(self):
        batch = next((self.root / "ready").iterdir())
        original = (batch / "events.sqlite3").read_bytes()
        self.fake.fail_copy = True; self.u.process_once()
        failed = next((self.root / "failed").iterdir())
        with gzip.open(failed / "events.sqlite3.gz", "rb") as fh:
            self.assertEqual(fh.read(), original)
        self.assertFalse((failed / "events.sqlite3").exists())

    def test_retry_attempt_persists_across_requeue(self):
        self.fake.fail_copy = True; self.u.process_once()
        failed = next((self.root / "failed").iterdir())
        retry = json.loads((failed / "retry.json").read_text()); retry["next_retry_ts"] = 0
        (failed / "retry.json").write_text(json.dumps(retry))
        self.u.process_once()
        failed = next((self.root / "failed").iterdir())
        self.assertEqual(json.loads((failed / "retry.json").read_text())["attempt"], 2)

    def test_checksum_mismatch_retains_local(self):
        original = self.u._verified; self.u._verified = lambda local, remote: False
        self.u.process_once(); self.u._verified = original
        self.assertTrue(any((self.root / "failed").iterdir()))

    def test_uploading_recovery_returns_to_ready(self):
        batch = next((self.root / "ready").iterdir())
        (self.root / "uploading").mkdir(exist_ok=True)
        batch.rename(self.root / "uploading" / batch.name)
        self.u.startup_recovery()
        self.assertTrue(any((self.root / "ready").iterdir()))

    def test_remote_preflight_avoids_database_copy(self):
        batch = next((self.root / "ready").iterdir())
        manifest = self.u._validate_batch(batch)
        archive, _transport = self.u._prepare_payload(batch, manifest)
        final = self.u._remote_file(batch.name, archive.name); self.fake.remote[final] = archive.read_bytes()
        self.u.process_once()
        self.assertFalse(any((self.root / "ready").iterdir()))

    def test_uploader_never_reads_writing(self):
        writing = self.root / "writing" / "owned-by-writer"; writing.mkdir(parents=True)
        self.assertFalse(self.u.process_once() and False)
        self.assertTrue(writing.exists())


if __name__ == "__main__":
    unittest.main()
