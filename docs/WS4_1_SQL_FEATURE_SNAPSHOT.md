# WS4.1 – SQL Feature Snapshot & Validation

## Status

**Implemented and validated as read-only offline snapshot tooling.** No database writes, migrations, SQL aggregation changes, Dashboard changes, Bytewax activation, model training, HST, ADWIN or Learning Controller were introduced.

## Artifacts

```text
scripts/ws4_1_sql_feature_snapshot.py
tests/test_ws4_1_sql_feature_snapshot.py
/home/admin/scc-outbound-timeseries/p1_6_evidence/ws4_1_sql_snapshot-20261215-01/
```

The snapshot contains `observations.jsonl`, `manifest.json`, and captured stdout. The script reads `public.calls_stream` and `call_timeseries` metadata only; it never writes PostgreSQL.

## Contract implemented

- System and Carrier entities.
- One primary 15-minute event-time window.
- PostgreSQL naive timestamps interpreted as UTC under the approved WS4.0 convention.
- Deterministic `observation_id` including source version, entity, window and feature schema version.
- Explicit quality fields for coverage, sample, imputation and source row count.
- Rates retain `None` when their denominator is zero.
- Temporal train/test split is ordered by window start per entity.
- Duplicate observation IDs and split overlap are validation errors.

## Current validation result

```text
raw records:       556,561
observations:      7,976
entities:          4
duplicate IDs:     0
validation errors: 0
temporal overlap:  0
```

Entities are:

```text
SYSTEM:SYSTEM
CARRIER:MOBIFONE
CARRIER:VIETTEL
CARRIER:VNPT
```

Automated WS4.1 tests:

```text
2 passed
```

## Important interpretation

The snapshot is a read-only SQL-derived offline feature foundation. It is not an HST training run and is not an official online feature source. Error detail remains context/future extension; it is not emitted as an independent HST entity in WS4.1.

Missing buckets are not silently converted to zero observations. Imputed System buckets are represented through quality metadata and must be excluded from primary learning rows unless a later decision explicitly uses them for missingness analysis.

## Review gate

## Bucket coverage validation

`scripts/ws4_1_bucket_coverage.py` adds a read-only coverage layer around the
existing snapshot extraction. It does not change SQL aggregation or snapshot
feature extraction.

The requested interval is half-open: `[snapshot_start, snapshot_end)`. Both
boundaries are normalized to UTC and canonical 15-minute bucket boundaries;
every bucket in that aligned interval appears in `coverage_manifest.json`.

Classification precedence is:

```text
INVALID > IMPUTED > OBSERVED_ZERO > OBSERVED > MISSING
```

Rules:

- duplicate aggregate rows are `INVALID`;
- aggregate plus valid raw CDR evidence is `OBSERVED`;
- aggregate marked `is_imputed=true` without raw evidence is `IMPUTED`;
- aggregate marked imputed while valid raw evidence exists is `INVALID`;
- raw evidence without aggregate is `INVALID`;
- aggregate without raw evidence is `INVALID`;
- no aggregate and no raw evidence is `MISSING`;
- `OBSERVED_ZERO` requires explicit source coverage evidence with zero valid
  CDRs and an aggregate `calls_total=0`.

Aggregate presence and raw coverage are reported independently for every
bucket. Missing, imputed and invalid buckets are never converted into zero
observations.

The current database evidence is stored in:

```text
/home/admin/scc-outbound-timeseries/p1_6_evidence/ws4_1_sql_snapshot-20261215-02/
```

Current coverage result:

```text
expected buckets:       6,931
observed buckets:        1,993
observed zero:               0
missing:                4,915
imputed:                    1
invalid:                   22
coverage ratio:        0.2875486943
```

The invalid buckets are intentionally visible; they include aggregate/raw
coverage contradictions rather than being silently treated as zero or
missing.

Targeted coverage tests:

```text
7 passed
```

## Review gate

WS4.1 snapshot and bucket coverage validation are ready for review. HST/ADWIN/controller work remains blocked until the snapshot schema, timezone convention, feature availability and quality/exclusion rules are approved.
