# P1.1 Consumer and CDR Aggregation Completion Report

## Scope completed

This phase closes the consumer and aggregate consistency gaps identified in
the audit. It does not change anomaly thresholds or historical raw CDR values.

The runtime optimization changes are documented separately in
`P1_1_RUNTIME_OPTIMIZATION_REPORT.md`; this report records the final
consumer/aggregation controls added after that report.

## Canonical consumer mapping

The technical-result set is now imported from `result_mapping.py` by:

- `daily_reporter.py`
- `producer.py`
- `dashboard_monitor.py`

The previous duplicated five-code sets were removed from these consumers.
`SYSTEM_ERROR_RESULTS` is retained only as a compatibility alias for code
that imports the old name. `calls_503` remains a data/display alias for
backward compatibility, but its source is the canonical technical-failure set;
new metric output also exposes `technical_failures`.

## Aggregate consistency

`db_writer.py` now treats the raw `calls_stream` table as the source of truth
for both aggregate layers:

1. `call_timeseries` is rebuilt from the canonical connected and technical
   result sets.
2. `call_timeseries_error_detail` is rebuilt from the same raw rows and the
   same technical result set.
3. Full synchronization refreshes both aggregate layers.
4. Affected-bucket synchronization refreshes the requested total and detail
   buckets idempotently.
5. `reconcile_timeseries()` checks total aggregate metrics.
6. `reconcile_error_detail()` checks every bucket/carrier/error combination.

An implicit full rebuild is now refused by `sync_timeseries_aggregation()`.
Full rebuild is available only through the explicit maintenance method
`rebuild_all_timeseries()`. Ingestion continues to use affected-bucket
rebuilds, so it does not delete and recreate the complete detail table.

The new `DBWriter` queue helpers support the next operational step:

- `enqueue_rebuild_buckets()` coalesces affected bucket requests.
- `claim_rebuild_buckets()` uses `FOR UPDATE SKIP LOCKED` for worker claims.
- `finish_rebuild_buckets()` records completed or failed processing.

Migration `005_aggregate_rebuild_control.sql` adds the durable
`aggregate_rebuild_queue` and `schema_migrations` tables. The queue schema is
installed and smoke-tested locally; a full deployment migration runner is not
claimed as complete yet.

`DROP_TRAFFIC` is excluded from technical failures and technical detail.
Unknown and business outcomes are not silently added to technical failure
counts.

## Environment verification

The local PostgreSQL Docker database was refreshed through `DBWriter` and the
runtime configuration exposed two targets. Both targets connected during the
verification run and completed aggregate synchronization.

The checks returned:

```text
aggregate_refresh = ok
timeseries_mismatches = 0
detail_mismatches = 0
```

Migration 004 and detail backfill were previously verified with 0 raw/detail
key mismatches. No raw table was deleted or rewritten.

## Tests

Source tests after this phase:

```text
25 passed
```

Python compilation passed for all modules. The host system Python does not
have `psycopg2`; database integration was therefore run with the project's
Python environment, which has the PostgreSQL driver installed.

## Intentionally unchanged

- 15-minute aggregation grain.
- Existing anomaly formulas and thresholds.
- `calls_503` compatibility field/name.
- Raw `result_code` values and historical CDR rows.
- Production migration/backfill execution.
- Automatic production aggregate worker deployment.
- A production-grade migration runner/checksum enforcement.

The repository now includes `scripts/migrate.py` with ordered migration
execution and checksum protection. Runtime schema initialization defaults to
disabled; local/demo environments must explicitly set
`ALLOW_RUNTIME_SCHEMA_INIT=true` if they need the old bootstrap behavior.

Threshold benchmark and production approval still require operational ground
truth and are not substituted with source-level tests.
