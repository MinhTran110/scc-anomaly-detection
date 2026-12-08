# P1.4 Carrier Shadow Observation Report

## Scope

This report records the first P1.4 carrier shadow-observation slice. It is
non-alerting and does not change System-level detection, thresholds, ML inputs,
database schema or aggregate data.

## Changes implemented

### Canonical rates

`anomaly_detection_python/canonical_metrics.py` now exposes explicitly named
rates:

- `answer_rate`: `calls_answered / calls_total`.
- `connection_rate`: `calls_connected / calls_total`.
- `technical_failure_rate`: `technical_failures / calls_total`.
- `business_failure_rate`: `business_failures / calls_total`.
- `unknown_result_rate`: `unknown_results / calls_total`.

It also distinguishes `error_code_rate` over all calls from `error_code_share`
within technical failures. Zero denominator remains unavailable rather than an
observed zero rate.

### Carrier observation query

`dashboard_data.py` now provides `load_carrier_observation()`. It reads all raw
CDRs from `calls_stream` at `bucket_time + normalized carrier`. The denominator
is all raw calls for the carrier, not the technical-error detail table.

### Shadow detector

`entity_detection.py` now provides `carrier_shadow_observation()` with carrier
normalization, coverage gate, minimum volume gate, minimum failure gate and
optional baseline/margin comparison. It does not send messages, create
incidents or mutate System detection.

Possible statuses include:

```text
INSUFFICIENT_COVERAGE
INSUFFICIENT_SAMPLE
DATA_QUALITY
ELIGIBLE_NO_BASELINE
OBSERVED_NORMAL
CANDIDATE_LOCALIZED_DEGRADATION
```

## Read-only shadow run

The observation ran against the local current `calls_stream` scope. No rows
were inserted, updated or deleted.

```text
carrier observations:           4,711
INSUFFICIENT_SAMPLE:             4,080
ELIGIBLE_NO_BASELINE:              631
CANDIDATE_LOCALIZED_DEGRADATION:     0
DATA_QUALITY:                         0
```

The current data contains `VIETTEL`, `VNPT` and `MOBIFONE`; no `UNKNOWN`
carrier rows appeared in this run. Several sufficiently large observations had
technical failure rates near 98–99%, but remain `ELIGIBLE_NO_BASELINE` because
no carrier hour/day baseline has been supplied or approved.

## System comparison

Carrier totals were compared with the existing System summary:

```text
1574 buckets compared
1573 buckets matched
1 bucket differed
```

The remaining local discrepancy is:

```text
bucket:          2026-12-17 12:00
call_timeseries: 70 calls, 1 technical failure
raw stream:      25 calls, 1 technical failure
```

This is an existing local summary/raw reconciliation issue, not a carrier
shadow-code issue. Carrier observation intentionally uses raw `calls_stream` as
its denominator. The bucket must be handled through the existing reconciliation
and legacy/demo policy before production-quality claims.

## Safety verification

The following were not changed or invoked:

- System rules in `daily_reporter.py`.
- ML labels/thresholds in `ml_train_pipeline.py`.
- Inference rules in `ml_inference_engine.py`.
- System P1/P2 thresholds.
- Telegram sending.
- Incident creation.
- Database writes or migrations.

## Tests

Focused tests cover answered versus connected, technical failure denominator,
error-code rate versus share, low/high volume carriers, localized degradation,
unknown carrier quality status, and coverage/sample gates.

Final source test result:

```text
46 passed
```

## Remaining P1.4 work

- Build and validate carrier baselines by hour/day-of-week. A descriptive
  in-memory baseline and shadow runner are now available in
  `carrier_shadow_run.py`; they remain non-alerting and require operational
  review before use in production.
- Add Wilson confidence bounds and persistence evaluation. Wilson lower-bound
  and consecutive-candidate helpers are now implemented for shadow evaluation.
- Maintain one shadow state for a long-running candidate, with a growing
  `persistence_streak`; do not create one alert per bucket.
- Correlate candidates from different carriers sharing the same bucket and
  error signature as a `SYSTEM_CORRELATED` observation only.
- Track `RECOVERING` and `RESOLVED` after a configured healthy recovery window.
- Run correlation against System alerts and error signatures.
- Review the one current local summary/raw mismatch.
- Keep carrier detection shadow-only until baseline and operational review.
- Keep campaign detection gated by migration 006, multi-campaign data and
  activity semantics.

## Status

```text
Carrier total-call observation: implemented
Carrier shadow detector:        implemented
Read-only shadow run:           completed
Production carrier alert:       disabled
System behavior:                unchanged
Telegram alert:                 not sent
Database mutation:              none
Production readiness:           not declared
```
