# P1.1 Canonical Metrics Change Report

## Scope

This change preserves the existing CDR schema, 15-minute grain, anomaly
thresholds, and the database column `calls_failed`. No historical rows are
remapped and no production migration is introduced.

## Mapping changes

`result_code` remains the raw source value. The derived mapping is now defined
in `anomaly_detection_python/result_mapping.py`:

- `ANSWERED_RESULTS`: `ANSWERED` only.
- `CONNECTED_RESULTS`: existing backward-compatible definition:
  `ANSWERED`, `CALLBACK_REQUESTED`, `NOT_INTERESTED`.
- `NON_CONNECTED_RESULTS`: `BUSY`, `NO_ANSWER`, `VOICEMAIL`.
- `BUSINESS_FAILURE_RESULTS`: non-connected outcomes plus `WRONG_NUMBER`.
- `TECHNICAL_FAILURE_RESULTS`: the five existing SIP/technical codes.
- `TRAFFIC_INDICATOR_RESULTS`: `DROP_TRAFFIC`; it is not counted as a
  technical failure.
- Unknown non-empty result codes are not silently remapped to any category.

`failed_carrier` and `specific_error` remain representative aggregate fields,
not complete carrier/error breakdowns. Their database columns are unchanged.

## Metric definitions

`canonical_metrics.metric_counts()` defines the following derived metrics for
valid CDRs in one existing time bucket:

| Metric | Definition |
|---|---|
| `calls_total` | Count of valid CDRs |
| `calls_answered` | Count of `ANSWERED` |
| `calls_connected` | Existing connected set |
| `calls_non_connected` | `calls_total - calls_connected` |
| `technical_failures` | Count of technical failure set |
| `calls_failed` | Backward-compatible alias of `technical_failures` |
| `business_failures` | Count of business failure set |
| `unknown_results` | Non-empty result codes not in the canonical catalog |
| `n_employees` | Distinct non-NULL employee IDs |
| `avg_duration` | Mean duration of records with duration |

`rate(numerator, denominator)` returns `None` when the denominator is zero;
this distinguishes unavailable rates from an observed zero rate.

## Compatibility and constraints

- No column was removed or renamed.
- No database migration was added.
- `calls_failed` continues to feed existing ML/dashboard consumers and is
  explicitly documented as technical failures.
- `DROP_TRAFFIC` is retained as a raw result and traffic indicator, not added
  to the technical failure set.
- System/component and campaign dimensions were not fabricated. Campaign
  remains a business-layer dimension; system/component telemetry remains
  unavailable.

## Test result

The canonical mapping and formula tests are run with the existing CDR and
reliability suite. Database SQL and historical aggregates are not rewritten by
this change.
