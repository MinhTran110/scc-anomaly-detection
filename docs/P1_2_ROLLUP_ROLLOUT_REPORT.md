# P1.2 Rollup Rollout Report

## Completed in the first additive slice

- Added carrier rollup reads at `bucket_time + carrier`.
- Added error rollup reads at `bucket_time + error_code`.
- Both rollups read the existing `call_timeseries_error_detail` table.
- Added `reconcile_detail_rollups()` for observed, non-imputed buckets.
- Added regression tests for existing detail-table usage and rollup
  reconciliation.
- Added an additive technical breakdown section to the Reports dashboard.

## Compatibility behavior

The new section does not replace or modify:

- `call_timeseries` summary KPIs.
- `calls_failed` or `calls_503` compatibility fields.
- Existing ML inputs.
- Existing anomaly thresholds.
- The 15-minute bucket identity.

If the detail query is unavailable, the new section shows an unavailable/info
state while the existing dashboard summary remains available.

## Reconciliation scope

The local database contains legacy demo/seed summary buckets outside the
currently retained `calls_stream` range. Those buckets are classified as
`LEGACY_DEMO_AGGREGATE / OUT_OF_CURRENT_RAW_SCOPE` and are not used as P1.2
rollup validation data. Observed current-raw detail reconciliation remains the
validation scope.

## Not included

- No new table or dimension.
- No carrier alias/catalog mapping.
- No carrier-specific anomaly rule.
- No threshold change.
- No migration rerun or production migration.
