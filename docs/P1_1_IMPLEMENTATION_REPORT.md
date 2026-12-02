# P1.1 Canonical Metrics Implementation Report

## Scope and status

Implemented in phases without changing anomaly thresholds, aggregation grain,
raw CDR values, or existing `call_timeseries` columns. The work is additive
and backward-compatible. No production migration was executed.

## Phase 1: Mapping contract

Completed in `anomaly_detection_python/result_mapping.py`:

- Raw `result_code` is preserved.
- `ANSWERED_RESULTS` is `ANSWERED` only.
- Existing `CONNECTED_RESULTS` remains `ANSWERED`, `CALLBACK_REQUESTED`,
  `NOT_INTERESTED` for backward compatibility.
- `NON_CONNECTED_RESULTS` is `BUSY`, `NO_ANSWER`, `VOICEMAIL`.
- `BUSINESS_FAILURE_RESULTS` adds `WRONG_NUMBER`.
- `TECHNICAL_FAILURE_RESULTS` contains the five existing technical codes.
- `DROP_TRAFFIC` is a traffic indicator and is not a technical failure.
- Unknown non-empty codes are not silently remapped.

## Phase 2: Canonical metrics

Added `anomaly_detection_python/canonical_metrics.py` with tested formulas:

- `calls_total`: valid CDR count.
- `calls_answered`: `ANSWERED` count.
- `calls_connected`: existing connected set.
- `calls_non_connected`: total minus connected.
- `technical_failures`: technical-code count.
- `calls_failed`: backward-compatible alias of `technical_failures`.
- `business_failures`: business-failure count.
- `unknown_results`: unmapped-result count.
- `n_employees`: distinct known employee IDs.
- `avg_duration`: mean valid duration.
- `rate()`: returns unavailable (`None`) when denominator is zero.

The existing anomaly thresholds were intentionally not changed. A future
threshold benchmark must compare static, baseline and sustained rules before
enabling any new threshold.

## Phase 3: Full technical error breakdown

Added the additive table:

```text
call_timeseries_error_detail
  bucket_time
  carrier
  error_code
  calls_failed
  primary key (bucket_time, carrier, error_code)
```

This table stores every technical-failure combination in a bucket. It does not
include `DROP_TRAFFIC`. Existing `call_timeseries.failed_carrier` and
`specific_error` remain representative backward-compatible fields.

Files:

- `timeseries.sql`
- `migrations/004_add_timeseries_error_detail.sql`
- `anomaly_detection_python/db_writer.py`

Affected-bucket recalculation now deletes and rebuilds detail rows from raw
`calls_stream` data, making retries and late-arriving CDRs idempotent.

## Phase 4: Consumer and threshold status

The canonical helper and mapping are ready for consumers. Existing ML,
dashboard and reporter thresholds are intentionally preserved in this phase.
Existing display aliases such as `calls_503` remain for compatibility and must
be renamed in a later consumer-focused change after comparison testing.

Recommended next benchmark:

1. Data-quality gate (`is_imputed`, unknown-result rate, sample sufficiency).
2. Volume and failure floors.
3. Baseline by hour/weekday and, when sufficiently populated, carrier.
4. Static-vs-baseline-vs-sustained threshold comparison.
5. Precision, recall, false-positive rate, false-negative rate and detection delay.

## Constraints and fields not added

- No system/component dimension was fabricated.
- No campaign/customer fields were added to raw CDR in this phase.
- No `received_at`, `processed_at`, `persisted_at`, trace or SIP fields were added.
- No historical data was remapped.
- No destructive SQL was introduced.

## Tests

The canonical CDR, Redis reliability, recovery and canonical metric tests are
run together. The detail table SQL is additive and is covered by static SQL
inspection; live staging migration and full database reconciliation remain
manual verification steps.
