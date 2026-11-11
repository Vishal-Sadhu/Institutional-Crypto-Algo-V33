# Raw shard consumer migration

`RawCapture` now writes immutable batches under `datasets/raw_spool/ready/` instead of extending one `raw_events.sqlite3` forever.

FeatureCapture and LabelCapture must remain disabled initially:

```ini
V32_FEATURE_STORE=0
V32_LABEL_STORE=0
```

They currently tail one fixed SQLite path and cannot safely consume shards. A future consumer should:

1. Read only a remote/local batch whose `manifest.json` exists.
2. Verify `events.sqlite3` byte size and MD5 against the manifest.
3. Process batches in `(sealed_utc, batch_id)` order and rows by `seq_global` within each shard.
4. Persist the last completed `batch_id` in the consumer's own database.
5. Commit derived features/labels before advancing that checkpoint.
6. Treat `seq_global` as shard-local; use `(batch_id, seq_global)` as the global identity.

Do not point the existing tail readers at `writing/`, and do not make PAPER depend on a consumer.
