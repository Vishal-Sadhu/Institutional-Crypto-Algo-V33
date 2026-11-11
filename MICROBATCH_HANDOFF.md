# V3.3 LOCAL_MICROBATCH_IMPLEMENTED

Status: local implementation complete; not deployed to VPS.

## Scope

The endless raw SQLite writer is replaced by bounded, immutable SQLite shard creation plus an independent verified uploader. PAPER, scoring, risk, adapters, execution, PHASE10, and lifecycle decision semantics are unchanged.

## Modified files

- `storage/raw_capture.py`
- `storage/raw_event_store.py`
- `main_async.py` (only Feature/Label compatibility guard around their existing initialization)

## New files

- `storage/shard_writer.py`
- `storage/shard_uploader.py`
- `storage/tests/__init__.py`
- `storage/tests/test_microbatch.py`
- `systemd/v33-raw-shard-uploader.service`
- `systemd/raw-shard-uploader.env.example`
- `docs/shard_consumer_migration.md`
- `docs/microbatch_deployment.md`
- `MICROBATCH_HANDOFF.md`

## Defaults

- Queue: 8,000 events, non-blocking/drop-on-full.
- Rotation: 250 MiB or 300 seconds, whichever occurs first.
- Rotation check: every 500 rows or one second.
- Disk: warn 65%, optional-writer flag 70%, urgent-upload flag 75%, raw pause 80%, resume below 75%.
- Uploader timeout: 1,800 seconds; persistent backoff 60 seconds through 3,600 seconds.

## Verification

- Python syntax compilation: PASS.
- Existing lifecycle tests: 20/20 PASS.
- Existing move-analysis tests: 58/58 PASS.
- New micro-batch tests: 15/15 PASS.
- Total observed: 93/93 PASS.
- No real rclone, Drive, network, VPS, service, cron, or dataset operation occurred during tests.

## Important deployment state

Keep the VPS at `V32_RAW_STORE=0` until staged VPS tests pass and the independent uploader is installed. Keep `V32_FEATURE_STORE=0`, `V32_LABEL_STORE=0`, and `V33_DIAGNOSTICS=0` until shard consumers are implemented. Follow `docs/microbatch_deployment.md`; do not deploy by replacing the full project directory.
