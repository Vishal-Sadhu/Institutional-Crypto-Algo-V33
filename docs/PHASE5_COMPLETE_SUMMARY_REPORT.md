# Phase 5 — Live PAPER vs Replay Parity

## Scope

Two independently orchestrated pipelines consume the same canonical event stream: the Phase 4 batch `ReplayEngine` and the streaming `PaperSession` (arrival cursor plus the production `PaperJournal` CSV boundary). The decision kernel is shared on purpose — parity proves the orchestration and journal boundary are lossless, not that a duplicated model agrees with itself. The historical Phase 1 PAPER journal is diagnosed separately because it has no temporal overlap with the capture.

## Controlled parity result

- Decisions compared: 120; all exact: **True**; missing PAPER/REPLAY: 0/0
- Journal round-trip: {"comparisons": 720, "decisions": 120, "exact": true, "extra_rows": 0, "journal_rows": 120, "mismatches": [], "missing_rows": 0}

| level | name | compared | matched | match_ratio | hash_equal | paper_blake3 | replay_blake3 | mismatches |
|---|---|---|---|---|---|---|---|---|
| 1 | Raw event parity | 120 | 120 | 1.000000 | True | 7773281e0bc7b9a0 | 7773281e0bc7b9a0 | 0 |
| 2 | Market-state parity | 120 | 120 | 1.000000 | True | 8487ea047710d43c | 8487ea047710d43c | 0 |
| 3 | Feature parity | 120 | 120 | 1.000000 | True | 96903384328b020e | 96903384328b020e | 0 |
| 4 | Score parity | 120 | 120 | 1.000000 | True | c637a882fe016a66 | c637a882fe016a66 | 0 |
| 5 | Gate parity | 120 | 120 | 1.000000 | True | 135abec918a598ca | 135abec918a598ca | 0 |
| 6 | Decision parity | 120 | 120 | 1.000000 | True | 3b7ac7ca33d3ee77 | 3b7ac7ca33d3ee77 | 0 |
| 7 | Simulated execution parity | 120 | 120 | 1.000000 | True | f8edc3b9458bb1b7 | f8edc3b9458bb1b7 | 0 |

## Instrumentation

- Prometheus families: freshness_lag_ms, event_rate_per_sec, ws_reconnect_total, sequence_gap_total, parity_match_ratio, first_divergence_count + clock_offset_ms, exported from an isolated CollectorRegistry and shipped as a verified `.prom` snapshot with a 7-panel Grafana dashboard.
- NTP: MEASURED; per-feed drift measured on 2/4 feeds; 0 freshness-gate flips and 17 deferred (decision, event) pairs attributable to `offset - margin`.
- WebSocket: 1994 books, gap enforcement True, totals `{"backwards": 0, "duplicates": 0, "receive_silences": 0, "reconnects": 0, "sequence_gaps": 0, "snapshot_resyncs": 0}`, 0 decisions quarantined after a boundary; a synthetic gap + snapshot probe proves the detector fires.
- DuckDB: 4 joins (exact id, as-of book, journal temporal, Phase 4 temporal) persisted with their SQL.

## Divergence taxonomy and investigator

17 classes (16 roadmap + `DIFF_BINANCE_PERP_REFERENCE`) are declared and reachable; undeclared fields raise instead of defaulting. Causal ordering is proven by injected probes:

| probe | level | field | first_level | root_stage | root_field | root_class | downstream | passed |
|---|---|---|---|---|---|---|---|---|
| level_1_raw_event | 1 | n_events_known | 1 | raw_event | n_events_known | DIFF_TIMESTAMP_ALIGNMENT |  | True |
| level_2_market_state | 2 | last_price | 2 | state | last_price | DIFF_DELTA_TRIGGER |  | True |
| level_3_feature | 3 | cvd | 3 | feature | cvd | DIFF_FEATURE_STATE |  | True |
| level_4_score | 4 | institutional_score | 4 | score | institutional_score | DIFF_SCORER |  | True |
| level_5_gate | 5 | risk_gate | 5 | gate | risk_gate | DIFF_RISK_GATE |  | True |
| level_6_decision | 6 | primary_reason | 6 | decision | primary_reason | DIFF_CONFIRMATION_RULE |  | True |
| level_7_execution | 7 | sim_fill_status | 7 | execution | sim_fill_status | DIFF_EXECUTION_GATE |  | True |
| causal_chain_state_then_score | 2 | last_price | 2 | state | last_price | DIFF_DELTA_TRIGGER | DIFF_SCORER | True |

## Historical PAPER journal

All 712,378 PAPER decisions are NO_TRADE. Hard-blocked before scoring: DELTA_STALE 218,379, KILL_SWITCH_ACTIVE 65,915, DERIBIT_OPTIONS_STALE 1,098, DATA_QUALITY 305. The remaining 426,680 reached the scorer and the best scored 74.5428 against a ≥80 threshold (shortfall 5.457204). Recomputing every row with the current weights over only the channels the replay engine populates (73 of 100 weight points) bounds every historical score at 60.7616 and at 81.7123 with the +5 confirmation bonus, so no model-version change between this journal and the current scorer can promote a single historical decision to TRADE. The first divergence is `DELTA_STALE` (DIFF_DELTA_TRIGGER) at `2026-09-13T07:12:21.604429+00:00`, the very first decision; the dominant downstream cause is the scorer, which stays 5.457204 points below the threshold at its best. The journal has no temporal overlap with the replay capture, so this diagnosis is journal-intrinsic plus a counterfactual bound rather than a row-for-row replay comparison.

First decision `2026-09-13T07:12:21.604429+00:00` is already `DELTA_STALE` (DIFF_DELTA_TRIGGER).

## Checklist

**9/9 PASS**

| # | requirement | status |
|---|---|---|
| 1 | All seven parity levels exact (hash-equal, 0 mismatches, 0 missing) | PASS |
| 2 | PAPER journal round-trip is lossless (0 value mismatches, 0 missing/extra rows) | PASS |
| 3 | 17 DIFF classes declared and reachable (17/17); unknown field raises | PASS |
| 4 | Every injected level divergence is attributed to that level's class (7/7 probes) | PASS |
| 5 | Causal ordering roots at the lowest level, not downstream blame | PASS |
| 6 | Historical PAPER journal diagnosed: first divergence + counterfactual, corrupt rows accounted, no fabricated overlap | PASS |
| 7 | Clock drift: NTP status + per-feed offset/freshness impact; every unmeasured feed justified | PASS |
| 8 | WS reconnect / sequence-gap / L2-warmup detector verified by a synthetic probe | PASS |
| 9 | DuckDB joins executed; Prometheus snapshot has all six families + clock; Grafana valid | PASS |

## Deliverables

- `E:\V33_Complete_Download\V 3.3\data\reports\grafana_phase5_parity_dashboard.json`
- `E:\V33_Complete_Download\V 3.3\data\reports\parity_summary.csv`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_divergence_probes.csv`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_duckdb_joins.csv`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_first_divergence_report.md`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_lifecycle.jsonl`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_lifecycle.parquet`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_live_paper_vs_replay_parity_20261107.txt`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_paper_journal.csv`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_parity_audit.html`
- `E:\V33_Complete_Download\V 3.3\data\reports\phase5_prometheus_metrics.prom`

## Guardrails

- No live bot, order, LIVE enablement or production threshold change.
- No bulk download; the bounded P2-15 capture is read locally.
- Phase 2 (P2-08..P2-17) and Phase 3/4 artefacts are unchanged.
- Code and docs on E:; journal and temp files on D:.

## Next

Phase 6 — Walk-Forward Backtesting & 30/90-Day Accumulation Validation, on explicit request. Phase 2 production acquisition and the remaining join gaps (J2/J9 `UNAVAILABLE_BY_VENUE`, J6/J8 `PARTIAL`) still need explicit approval.
