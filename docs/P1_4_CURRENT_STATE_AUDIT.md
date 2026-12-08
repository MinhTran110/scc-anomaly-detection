# P1.4 Current-State Audit

## Scope and evidence

This is a read-only audit. No source, database, migration or model was
changed. P1.4 preserves the current System-level behavior and does not add
entity anomaly detection or ML.

The audit covered `daily_reporter.py`, `ml_train_pipeline.py`,
`ml_inference_engine.py`, `dashboard_monitor.py`, `canonical_metrics.py`,
P1.2 detail rollups, P1.3 campaign aggregate preparation and the existing
tests. The current baseline test suite before P1.4 planning is 39 tests.

## Existing detection architecture

There are several related but not identical detection paths.

### Daily reporter statistical/rule path

`daily_reporter.py` creates a 15-minute grid and calculates:

```text
error_rate = calls_failed / calls_total, or 0 when total is zero
dynamic_threshold = Wilson-style upper bound, clipped to [base 0.08, 0.40]
zscore = (calls_total - hourly mu) / hourly sd
```

Current configuration comes from `baseline_profile.json`:

```text
MIN_CALL_FLOOR       default 4
MIN_FAIL_FLOOR       default 2
MIN_SPIKE_VOLUME_FLOOR default 8
```

Current rules:

```text
P1 network:
  completed bucket
  error_rate >= dynamic_threshold
  calls_total >= MIN_CALL_FLOOR
  calls_failed >= MIN_FAIL_FLOOR

P1 traffic drop:
  completed bucket
  calls_total <= 15
  hourly baseline mu >= 50

P2 traffic spike:
  completed bucket
  calls_total >= hourly upper_limit
  OR zscore >= 2.5 and calls_total >= MIN_SPIKE_VOLUME_FLOOR
  and not P1 drop
```

The reporter still exposes `calls_503` as a compatibility alias, although
its source is the canonical technical-failure set.

### ML training pipeline rule baseline

`ml_train_pipeline.py` creates labels using fixed rules:

```text
P1 drop:  calls_total <= 15 during 08:00–17:00 on weekdays
P1 error: calls_failed >= 20 and error_rate >= 0.30
P2 spike: calls_total >= 550
Bot stuck: calls_total >= 50, calls_connected >= 20, avg_duration <= 3s
```

The statistical comparison path uses an hourly profile from the training
portion, Wilson 95% calculations and a 2.5 standard-deviation volume rule.
The temporal split is 70% train / 30% test without shuffling. This is a
baseline comparison, not incident ground truth.

### Real-time inference path

`ml_inference_engine.py` combines an Isolation Forest score with hard rules:

```text
P1 drop: calls_total <= 15, business hours, weekday
P1 error: calls_failed >= 20 and error_rate >= 0.30
P2 volume: calls_total >= 550
```

The engine can load `isolation_forest.joblib` and `scaler.joblib`. It returns a
single bucket-level anomaly result with severity and reasons. It has no
carrier-level or campaign-level scoring input.

### Dashboard and alert lifecycle

The dashboard consumes processed bucket flags and renders P1/P2 queues. It
creates incident-like records in the UI, but the active investigation status
is currently held in Streamlit session state. A durable incident lifecycle is
not the same as an anomaly detection lifecycle.

The existing incident migration exists, but the dashboard path still documents
that persistent incident events/resolution history are not fully wired. Alert
deduplication is primarily based on bucket/error-derived keys and notification
guards, not a complete durable entity alert state machine.

## Verified entity data availability

### System

Available and currently used:

- 15-minute `call_timeseries` summary.
- Canonical technical failures, connected counts and durations.
- Existing hourly baseline and current hard rules.

System detection is the protected P1.4 baseline and must not change.

### Carrier

P1.2 provides:

```text
call_timeseries_error_detail
  bucket_time + carrier + error_code + calls_failed
```

Carrier rollups can be derived as:

```text
bucket_time + carrier
```

This supports technical failure counts and rates only when a denominator is
available from a verified carrier-level call-total source. The current P1.2
detail table contains technical failures, not all calls by carrier. Therefore
its failure count alone cannot produce a valid carrier failure rate.

There is no verified carrier alias/catalog mapping beyond trimming and the
`UNKNOWN` sentinel policy. No carrier-specific historical baseline or
incident ground truth is available.

### Campaign

P1.3 source preparation adds a proposed `call_timeseries_campaign` contract
and raw `campaign_id` support, but migration 006 has not been executed. The
current database has no validated multi-campaign fixture or campaign history.
Campaign ID 0 is a planned unknown/unassigned aggregate key, not evidence of
a production campaign.

There is no campaign status history or scheduler/run-history source. A
configured campaign status cannot prove activity in a bucket.

## Current baseline limitations

1. `error_rate = 0` for zero-volume buckets conflates unavailable with
   observed zero in some legacy paths.
2. Reporter, training and inference thresholds are not fully identical.
3. Existing threshold labels are demo/operational rules, not validated
   production incident ground truth.
4. System-level averages can hide a localized carrier degradation.
5. Carrier detail lacks carrier-level total-call denominator.
6. Campaign detection is blocked by unexecuted migration, absent backfill and
   absent multi-campaign validation.
7. `is_imputed` and raw coverage must be gates before interpreting entity
   zero traffic.
8. Alert state/persistence is not a complete durable entity lifecycle.

## Boundary for P1.4

P1.4 may plan entity detection, but it must not change System rules, add ML,
or treat demo campaign data as evidence. Immediate implementation can begin
with carrier denominator/data-contract work and shadow evaluation. Campaign
alerts must wait for validated campaign persistence and data.
