# AD-2 — Temporal Baseline and Controlled Update

Status: **IMPLEMENTED OFFLINE / SHADOW-ONLY**

## Scope

AD-2 builds a reproducible temporal baseline from CDR event time. It is not
connected to the Producer, dashboard, Telegram, static P1.4 detector, SQL
aggregation, Bytewax or any production threshold path.

## AD-2.1 Temporal baseline

Implementation:

```text
anomaly_detection_python/temporal_baseline.py
```

The builder:

- uses `start_time` as the event-time field;
- normalizes observations into 15-minute event-time buckets;
- records hour-of-day and day-of-week dimensions;
- summarizes volume (`calls_total`) and technical failure rate;
- records sample count, mean, population standard deviation, min, max, p05,
  p50 and p95;
- marks profiles with insufficient observations rather than fabricating a
  baseline;
- excludes rows marked `label_status=CONFIRMED` or
  `confirmed_anomaly=true` from learning.

No wall-clock timestamp is used to classify an event's hour or weekday.

## AD-2.2 Dynamic threshold boundary

AD-2 provides the corresponding temporal statistics for a future threshold
proposal, but does **not** apply a new threshold. Existing P1.4 static
detection remains unchanged and is the comparison baseline.

The artifact is therefore a baseline input, not a production detector output.

## AD-2.3 Controlled update

`update_baseline()` performs an explicit offline rebuild from existing trusted
observations plus new records. It:

- does not mutate the existing baseline object;
- excludes confirmed anomalies;
- applies a minimum sample gate;
- is deterministic for the same input order/content and configuration;
- does not write runtime configuration or model artifacts.

## Evidence and tests

Acceptance script:

```text
scripts/ad2_temporal_baseline_acceptance.py
```

Evidence artifact:

```text
p1_8_evidence/ad2_temporal_baseline.json
```

Targeted tests:

```text
tests/test_temporal_baseline.py
```

## Boundaries

- Existing thresholds are not changed.
- No dynamic detector is promoted.
- No online learning, HST update or ADWIN activation.
- No Producer, SQL, schema, event timestamp, Bytewax or alerting change.
- Synthetic fixtures remain behavior validation, not production accuracy.

## Next step

AD-2.2 can next add an offline comparison function that applies a separately
versioned candidate threshold to this baseline and compares it with the static
P1.4 output. Promotion must wait for AD-3 labeled evaluation.
