# P1.8 Data Time Semantics Audit

Date: 2026-12-17

## Decision

`start_time` remains the CDR event time and is never rewritten, clamped or
shifted by the platform. The producer's accelerated simulator creates event
times from simulated schedule buckets, not wall-clock `now`; therefore
future-dated event time is a simulation-quality condition, not proof of host
clock skew.

## Two execution modes

### `ACCELERATED_SIMULATION`

Used for high-volume deterministic data diversity, scenario behavior,
aggregation and offline ML evaluation. Its metadata declares:

```text
execution_mode=ACCELERATED_SIMULATION
latency_interpretation=NOT_VALID_FOR_INGESTION_SLO
```

Future-dated `start_time` is retained and classified; it is not used to claim
live ingestion latency or freshness.

### `WALL_CLOCK_FIXTURE`

Used only for latency/freshness fixture tests. Generated `start_time` values
are near a supplied UTC reference time. Its metadata declares:

```text
execution_mode=WALL_CLOCK_FIXTURE
latency_interpretation=ELIGIBLE
```

This is not production ingestion and does not authorize alerting or source
promotion.

## Timestamp contract

```text
event_time                 = CDR start_time
received_at                = Redis source receive timestamp
processed_at               = shadow processing timestamp
output_written_at          = durable output write timestamp
event_time_delay           = received_at - start_time
processing_duration        = processed_at - received_at
persistence_duration       = output_written_at - processed_at
end_to_end_duration        = output_written_at - start_time
```

Future events are classified as `FUTURE_DATED_EVENT`; timestamps are not
corrected. Negative event-time delay is not an ingestion SLO measurement.

## Implementation and validation

- `anomaly_detection_python/time_mode.py` defines mode metadata.
- `mock_cdr_scenarios.py` labels accelerated output and adds a wall-clock
  fixture generator.
- `streaming/time_semantics.py` classifies timestamp quality and durations.
- `streaming/analytics_sink.py` persists processing/output timestamps for
  shadow observations.

Validation:

```text
time-mode and mock-scenario tests: PASS
CDR contract/metric/rollup tests: PASS
git diff --check:                 PASS
```

## Scope boundary

No Producer business-time rewrite, schema/migration, SQL behavior, Redis
behavior, anomaly threshold, ML algorithm or production configuration change
is part of this audit. The next data-engineering phase can use accelerated
fixtures for diversity and wall-clock fixtures for latency semantics without
mixing their claims.
