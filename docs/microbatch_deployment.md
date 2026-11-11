# V3.3 raw micro-batch deployment and rollback

This change is storage-only. It does not alter adapters, scoring, risk, order execution, PHASE10, or lifecycle semantics.

## Safety contract

- PAPER callbacks use a bounded, non-blocking queue.
- SQLite and shard finalization run on one background executor thread.
- A Linux file lock prevents two writers from owning one spool.
- The uploader is a separate systemd service and has no dependency on `v33-paper`.
- Local batches are deleted only after final remote database and manifest verification.
- The uploader converts a sealed database to streaming gzip, verifies that decompression
  reproduces the original size/MD5, then uploads `events.sqlite3.gz`. `transport.json`
  is published last as the remote completion marker.
- `writing/` belongs only to the writer; `ready/`, `uploading/`, and `failed/` belong to the uploader.
- At 80% disk use raw writes pause/drop; PAPER continues. A finite disk cannot retain unlimited data during a Drive outage.

## Deployment order

1. Keep a verified backup of the current project and current raw database.
2. Copy the changed/new files into a staging directory on the VPS.
3. Run `py_compile` and `python -m unittest storage.tests.test_microbatch -v` in staging.
4. Stop `v33-paper` for the shortest possible cutover window.
5. Copy only the files listed in `MICROBATCH_HANDOFF.md` into the project.
6. Install the uploader env file and systemd unit; run `systemctl daemon-reload`.
7. Keep `V32_FEATURE_STORE=0`, `V32_LABEL_STORE=0`, and `V33_DIAGNOSTICS=0`.
8. Enable/start the uploader, then set `V32_RAW_STORE=1` and restart PAPER.
9. Confirm PAPER active, spool rotation, remote manifest/database verification, and stable disk use.

Never paste shell prompts such as `root@host:#`; paste commands only. Review exact paths before any `cp`, `mv`, or delete.

## Rollback

1. Set `V32_RAW_STORE=0` and restart PAPER so trading continues without raw capture.
2. Stop/disable `v33-raw-shard-uploader`.
3. Restore the backed-up `storage/raw_capture.py`, `storage/raw_event_store.py`, and `main_async.py`.
4. Leave every unverified `writing/`, `ready/`, `uploading/`, and `failed/` batch intact.
5. Do not re-enable the endless raw DB on the 20 GB VPS until adequate storage is available.
