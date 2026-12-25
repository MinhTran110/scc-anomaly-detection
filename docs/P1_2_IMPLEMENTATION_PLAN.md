# P1.2 Implementation Plan

## Scope status after 2026-12-17 audit

**KEEP / FINISH.** P1.2 remains the minimum data-engineering foundation for
carrier/error dimensions, raw-to-aggregate reconciliation and root-cause
drill-down. Keep the existing detail-table approach and canonical mappings.

**SIMPLIFY.** Do not add a second persisted rollup, carrier catalog, enterprise
ownership model, formal retention system or observability/SLA layer. SQL is a
temporary validation baseline, not a permanent duplicate processing pipeline.

Any older wording that implies expansion into additional governance or
production-readiness work is superseded by this scope boundary.

## Scope and P1.1 baseline

This review is read-only. No source, database or migration was changed and no
migration was rerun. P1.2 must extend P1.1 additively, without changing raw
CDRs, existing metric definitions, anomaly thresholds or the 15-minute grain.

P1.1 implementation modules are:

- `anomaly_detection_python/result_mapping.py`: canonical result sets.
- `anomaly_detection_python/canonical_metrics.py`: shared metric formulas.
- `anomaly_detection_python/db_writer.py`: raw persistence, summary/detail
  rebuild, queue helpers and reconciliation.
- `anomaly_detection_python/producer.py`, `daily_reporter.py` and
  `dashboard_monitor.py`: canonical consumer usage and compatibility aliases.
- `anomaly_detection_python/dashboard_data.py`: bounded raw/detail reads.

P1.1 schema/migration files are `timeseries.sql` and migrations `001` through
`005`. Tests are the files under `tests/`, including canonical metrics,
aggregate consistency, persistence/recovery, stream reliability and migration
runner tests. The baseline suite had 27 passing tests; focused P1.2 rollup
validation raised the current total to 34 passing tests.

## Current architecture and dependencies

`public.calls_stream` is the raw source of truth. `start_time` is canonical
event time. The bucket identity is exactly:

```sql
date_trunc('hour', start_time)
+ floor(extract(minute FROM start_time) / 15) * interval '15 min'
```

`result_mapping.py` defines `CONNECTED_RESULTS`,
`TECHNICAL_FAILURE_RESULTS`, `BUSINESS_FAILURE_RESULTS`,
`TRAFFIC_INDICATOR_RESULTS` and unknown-result behavior. P1.2 must reuse these
sets and must not create another technical-error list.

`call_timeseries` is the existing one-row-per-bucket summary contract. Its
`failed_carrier` and `specific_error` columns are representative values only.
`call_timeseries_error_detail` has the existing physical grain:

```text
bucket_time + carrier + error_code
```

and stores technical-failure counts. `DROP_TRAFFIC` is excluded.

`db_writer.py` provides affected-bucket rebuild, explicit maintenance full
rebuild, queue enqueue/claim/finish/process, and summary/detail reconciliation.
P1.2 should reuse these paths rather than add a second writer or delta counter.

## Proposed grains

### Carrier level

The first carrier-level output should be a read rollup of the existing detail
table, not another physical table:

```sql
SELECT bucket_time, carrier, SUM(calls_failed) AS technical_failures
FROM call_timeseries_error_detail
GROUP BY bucket_time, carrier;
```

Logical grain:

```text
bucket_time + carrier
```

### Error level

Error-level output should use the existing detail table, either at:

```text
bucket_time + error_code
```

or the more detailed:

```text
bucket_time + carrier + error_code
```

No duplicate error summary table is justified until query plans and workload
show a performance need.

## Carrier and error mapping

There is currently no verified carrier catalog or alias mapping. The existing
policy trims carrier values and represents NULL/blank as `UNKNOWN`. P1.2 may
use this policy only after confirming that an upstream literal `UNKNOWN` cannot
collide with the sentinel. Do not invent carrier aliases or add campaign,
customer, system or component dimensions without a verified source and
consumer.

The canonical error mapping is the raw `result_code` restricted to
`TECHNICAL_FAILURE_RESULTS`. Unknown, business and traffic-indicator values
must remain outside technical error aggregates.

## Required schema changes

The recommended first P1.2 phase requires **no schema change**. Add read/query
helpers, dashboard/report consumers and rollup reconciliation using the
existing detail table. A persisted carrier summary, carrier catalog,
mapping-version fields or freshness columns require separate approval,
migration and backfill plans.

## Recompute strategy

Use the existing flow:

```text
raw CDR
→ derive affected bucket from start_time
→ enqueue/coalesce bucket
→ rebuild call_timeseries
→ rebuild detail rows for that bucket
→ verify detail total equals summary calls_failed
→ mark queue item completed
```

Do not delete the complete detail table during normal ingestion, increment
counts without rebuilding the affected bucket, re-bucket by processing time,
or treat representative fields as full breakdowns.

## Reconciliation strategy

For each range, compare raw CDRs with summary and detail:

- Summary: `calls_total`, `calls_connected`, `calls_failed`, `n_employees`,
  `avg_duration` per bucket.
- Detail: raw technical CDRs grouped by bucket, normalized carrier and raw
  technical `result_code`.
- Carrier rollup: sum detail rows per bucket/carrier.
- Error rollup: sum detail rows per bucket/error code.
- Bucket total: sum all detail rows equals `call_timeseries.calls_failed`.

Reconciliation must exclude `call_timeseries.is_imputed = true` buckets from
observed-data equality checks. An imputed zero-traffic bucket intentionally
has no raw technical rows and therefore no detail rows; it is a data-coverage
state, not a detail mismatch.

Test empty technical buckets, multiple carriers/errors, unknown carrier,
late CDRs, duplicate retries and half-open range boundaries.

## Dashboard, ML and reporter impact

- Dashboard summaries continue reading `call_timeseries`.
- Carrier/error drill-down reads `call_timeseries_error_detail`.
- Raw CDR is loaded only for a selected investigation range.
- Existing `calls_503` and `calls_failed` aliases remain during compatibility.
- New labels should use `technical_failures`, not “503”, when multiple error
  codes are included.
- ML feature names, thresholds and model inputs remain unchanged in P1.2.
- Carrier-specific anomaly features require a separate benchmark.
- Reporter may add carrier/error output but must not redefine existing totals.

## Regression test plan

1. Test carrier normalization for NULL, blank, whitespace and normal values.
2. Test every technical result exactly once; exclude business, unknown and
   `DROP_TRAFFIC` values.
3. Test `:00`, `:15`, `:30`, `:45` bucket boundaries and half-open ranges.
4. Test one/multiple carrier-error combinations.
5. Test idempotent rebuild and late CDR updates to both aggregates.
6. Test stale detail removal when a rebuilt bucket has no technical failures.
7. Test queue coalescing, worker claim exclusivity and failed retry state.
8. Test migration runner on clean, migrated and checksum-changed databases.
9. Verify existing dashboard/ML/reporter columns and no implicit full rebuild.

## Implementation sequence

1. Confirm carrier source/catalog and the `UNKNOWN` policy.
2. Add pure carrier/error rollup query helpers without schema changes.
3. Add mapping, boundary and rollup arithmetic tests.
4. Add carrier/error reconciliation queries.
5. Update dashboard drill-down and reporter output to use detail rollups.
6. Run P1.1 regression tests and local integration comparisons.
7. Consider a persisted rollup only after measured query-performance evidence.
8. Stage with dual-read comparison before consumer cutover.

## Risks and unresolved decisions

- No canonical carrier catalog is currently verified.
- `UNKNOWN` may collide with an upstream literal value.
- Late CDRs can change a bucket after an anomaly was emitted.
- Dual-write DB1/DB2 is not a distributed transaction.
- Raw/detail reconciliation proves consistency with received raw rows, not
  completeness from the upstream system.
- `calls_503` remains compatibility debt.
- Carrier-specific anomaly detection is not approved.
- A second persisted summary can create duplicate aggregate truth.

## Recommendation

P1.2 can begin safely in an **additive read/rollup phase** without modifying
completed P1.1 logic or the database schema. Reuse the current detail table,
affected-bucket rebuild and reconciliation mechanisms. Do not add a carrier
catalog, new dimensions, persisted rollup or carrier-specific anomaly rule
until source mapping, sentinel policy and consumer requirements are approved.

The first implementation slice described here is intentionally limited to
read helpers and rollup reconciliation. It does not change any P1.1 metric,
schema or anomaly behavior.

The additive dashboard slice is now planned as a separate breakdown section:
it reads carrier/error rollups from the detail table while leaving existing
summary KPIs, legacy aliases, ML inputs and thresholds untouched. A detail
query failure must degrade to an unavailable breakdown, not fail the legacy
dashboard.
