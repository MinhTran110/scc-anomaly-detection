# WS4.0 – ML Foundation & Feature Contract Audit

**Decision date:** 2026-12-15  
**Scope:** inspection and design only; no HST, ADWIN, Learning Controller, model training, migration, pipeline change, Dashboard change, or Bytewax activation.

## Final decision

WS4.0 is **complete and self-reviewed**. WS4.1 may begin only as a read-only SQL snapshot and validation workstream. The initial ML experiment source is SQL; Bytewax remains isolated/shadow and is not an official ML feature source.

Operational boundaries remain:

```text
SQL Aggregation: official baseline
Dashboard: unchanged
Bytewax: isolated/shadow
Non-alerting Analytics: DEFERRED
Production alerting/Telegram: OFF
HST/ADWIN/Learning Controller: not implemented
```

## 1. Current architecture and evidence

```text
Producer → Redis/DB writer → public.calls_stream
                              ├─ public.call_timeseries
                              ├─ public.call_timeseries_error_detail
                              └─ existing statistical/shadow detection

Redis → isolated Bytewax → AnalyticsSink/SQLite/JSONL
```

The Bytewax path has P1.6 targeted evidence, but it is not promoted to the official ML source. Evidence is preserved under `/home/admin/scc-outbound-timeseries/p1_6_evidence/` and `/home/admin/scc-outbound-timeseries/p1_5_evidence/`.

## 2. Verified source inventory

### Raw CDR: `public.calls_stream`

Declared in `anomaly_detection_python/db_writer.py:182-200`; contract in `anomaly_detection_python/cdr_contract.py:14-96`.

```text
call_id, start_time, end_time, duration, result_code,
carrier, employee_id, campaign_id (optional in contract; current DB inventory may omit it)
```

Read-only inventory evidence (`ws4_0_audit-20261215-01/raw_quality.csv`) recorded:

```text
rows:              556,561
missing start/end: 0/0
missing duration:  0
missing result:    0
missing carrier:   0
missing employee:  0
distinct call_id:  556,561
```

Observed DB range is `2026-10-21 08:00:11` through `2027-01-01 12:44:44`. PostgreSQL stores these columns as `timestamp without time zone`; the approved WS4 convention is to interpret them as UTC for offline snapshots, document that assumption in every snapshot manifest, and reject mixed/ambiguous timezone inputs. This does not alter the database schema.

### System aggregate: `public.call_timeseries`

```text
bucket_time, calls_total, calls_connected, calls_failed,
failed_carrier, specific_error, avg_duration, n_employees,
is_imputed, created_at
```

Read-only inventory recorded `2,583` rows and `14` imputed rows. It is the official System baseline, but `calls_failed` means technical failures and `failed_carrier`/`specific_error` are representative values, not complete distributions.

### Error detail: `public.call_timeseries_error_detail`

```text
bucket_time, carrier, error_code, calls_failed
```

Read-only inventory recorded `8,998` rows, `3` carriers and `5` error codes. It is suitable for error context and future extension, not initially as an independent HST entity stream.

### Existing statistical/shadow outputs

`anomaly_detection_python/canonical_metrics.py` provides canonical counts/rates; `entity_detection.py` provides System/Carrier shadow observations, coverage/sample gates, Wilson analysis and candidate lifecycle; `daily_reporter.py`, `ml_train_pipeline.py`, `ml_baseline_trainer.py`, and `ml_inference_engine.py` contain existing statistical/ML-oriented code. These are not evidence that HST/ADWIN or an adaptive controller is integrated.

## 3. Canonical ML observation contract v1

Initial entities are `SYSTEM` and `CARRIER`; primary window is 15 minutes; Event Time is CDR `start_time` and the SQL bucket time derived from it.

Mandatory:

```text
observation_id
entity_type
entity_id
window_start
window_end
window_size_minutes
source_reference
feature_schema_version
data_quality
features
```

Optional provenance:

```text
processed_at, source_version, finalized, revision, watermark, late_classification
```

`observation_id` is a deterministic identity over source version, entity, window and feature schema. Processing time is telemetry only. Revision is provenance, not an ML numeric feature.

Error-level observations are a future extension/context stream, not an initial HST entity.

## 4. Feature dictionary and availability

| Feature | Definition/source | Availability | Rule |
|---|---|---|---|
| `total_calls` | `calls_total` | SQL System/Carrier or raw recomputation | count, non-negative |
| `answered_calls` | `ANSWERED` count | canonical/raw; not a persisted System column | null if not selected, not invented |
| `connected_calls` | canonical connected set | SQL/canonical | count |
| `technical_failures` | technical result mapping / `calls_failed` | SQL/detail/canonical | count |
| `business_failures` | canonical business set | raw/carrier query; not in System table | future SQL snapshot derivation |
| `unknown_results` | outside known result set | canonical/raw | data quality feature |
| `technical_failure_rate` | technical failures / total | canonical | `None` if denominator zero |
| `connection_rate` | connected / total | canonical | `None` if denominator zero |
| `error_code_rate` | error count / total | canonical/detail derivation | `None` if denominator zero |
| `error_code_share` | error count / technical failures | canonical/detail derivation | `None` if technical failures zero |
| `avg_duration_seconds` | mean raw duration | SQL/canonical | null for unavailable; do not silently impute |
| `employee_count` | distinct non-null employee IDs | SQL/canonical | count |
| `is_imputed` | SQL coverage flag | System SQL | never equate with zero traffic |
| lag/rolling features | prior 15m observations | not persisted canonical source | future deterministic builder |
| duration percentiles | raw duration distribution | unavailable in current aggregate | future aggregation required |

## 5. Data-quality and exclusion rules

```text
observed zero traffic ≠ missing bucket ≠ imputed bucket ≠ invalid bucket
```

Exclude from initial ML training/evaluation:

- invalid/ambiguous event-time CDRs;
- duplicate/conflicting call IDs;
- `is_imputed=true` for primary learning rows;
- insufficient coverage/sample rows;
- denominator-zero rates represented as zero without a quality flag;
- Bytewax provisional/correction/too-late rows unless latest finalized semantics are explicitly selected;
- rows lacking source version or feature schema version.

Keep exclusions in a quality report; do not silently drop them.

Repository finding: `cdr_contract.py` converts `None` result/carrier values through `str(...)`, so the WS4.1 snapshot validator must explicitly reject literal/null-like values before feature generation. No source fix is made in WS4.0.

## 6. Window strategy

Use one non-overlapping 15-minute primary observation stream. Derive lag/rolling context only from prior ordered 15-minute observations. Do not feed 1m, 5m and 15m rows as independent HST samples because they overlap the same CDRs and would overweight correlated traffic.

Late/revised SQL buckets must be snapshot-versioned. For a snapshot, select one deterministic latest source state; do not mix revisions.

## 7. Source decision

Use SQL (`call_timeseries` plus raw `calls_stream` validation and error detail context) for initial offline ML experiments. Evaluate Bytewax later only as a shadow streaming adapter after feature-level provenance, finalized/latest semantics, missingness, duplicate behavior and source-version parity are established.

## 8. Self-chosen unresolved decisions

The following decisions are closed for WS4.0:

1. PostgreSQL naive timestamps are treated as UTC by explicit snapshot convention; mixed/ambiguous timestamps are excluded.
2. Initial entity set is System and Carrier; Error is context/future extension.
3. Primary ML cadence is 15 minutes.
4. SQL is the initial trusted offline source; Bytewax is not trusted as official ML input.
5. `None`/missing rates remain missing, not zero.
6. Imputed buckets are excluded from primary training rows but reported separately.
7. Existing carrier sample gates are reference only, not final HST thresholds.
8. No model training or online learning begins before the snapshot contract passes validation.

Still requiring explicit WS4.1 implementation choices: snapshot storage format, deterministic source-version query, entity normalization, model grouping (one model vs separate System/Carrier models), and retention of feature snapshots.

## 9. WS4.1 order

1. Implement read-only SQL snapshot extraction with no schema change.
2. Emit manifest containing source query/version, UTC convention, time range, row counts and quality counts.
3. Validate missing/zero/imputed/duplicate/revised buckets and denominator semantics.
4. Add deterministic temporal split and leakage checks.
5. Produce System/Carrier feature availability/distribution report.
6. Review and freeze snapshot before any HST work.
7. Design Bytewax shadow feature adapter only after SQL snapshot review.

## Readiness

```text
WS4.0 audit/design:             COMPLETE
Contract decisions:             SELF-REVIEWED/CLOSED FOR WS4.0
WS4.1 SQL snapshot:             NEXT, NOT STARTED
HST/ADWIN/controller:           BLOCKED until snapshot review
Production/Bytewax activation:  NOT ALLOWED
```

No WS4.1 implementation or model work was started by this audit.
