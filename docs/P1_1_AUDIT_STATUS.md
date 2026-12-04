# P1.1 Audit Planning Final Status

## Completed

- Current-state audit across CDR contract, mapping, producer, writer,
  aggregation, ML, dashboard and reporter.
- Canonical result mapping and technical-failure semantics.
- Canonical metric helper and backward-compatible aliases.
- `call_timeseries_error_detail` schema, migration 004 and local backfill.
- Consumer mapping consolidation in producer, reporter and dashboard.
- Affected-bucket summary/detail rebuild and raw-to-aggregate reconciliation.
- Durable rebuild queue schema and worker helper API.
- Explicit-only full rebuild for maintenance/backfill.
- Ordered migration runner with checksum protection.
- Runtime DDL disabled by default; local bootstrap requires explicit opt-in.
- Runtime query bounding and Docker context optimization.
- Source tests and local database verification.

The migration runner refuses to execute numbered migrations against an
existing database that has no migration history. An operator must explicitly
review that database and run `scripts/migrate.py --baseline-existing` before
normal checksum-validated migration execution.

## Verification results

```text
Source test suite: 26 passed
Local migration 004/005: passed and idempotent
Aggregate reconciliation: 0 summary mismatches
Detail reconciliation: 0 detail mismatches
```

## Not executable without external approval or data

These are not silently marked complete because the repository cannot prove
them without an operational environment or business-labelled incidents:

- Production/staging migration execution and production backfill.
- Production load, failover and long-running soak tests.
- Upstream completeness/watermark validation.
- Threshold precision, recall, false-positive/false-negative and detection
  delay benchmark using ground-truth incidents.
- Business approval to change `CALLBACK_REQUESTED` or `NOT_INTERESTED`
  semantics.
- Final decision to remove `calls_503`/`calls_failed` compatibility aliases.
- Production dual-database consistency or a decision to replace dual-write
  with one canonical database plus replication.

## Production readiness conclusion

P1.1 implementation and local validation are complete. The system is not
declared production-ready until the external validation items above are run
and approved. No threshold, raw historical value or production schema was
changed automatically by this work.
