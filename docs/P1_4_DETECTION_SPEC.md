# P1.4 Entity-level Detection Specification

## Principles

P1.4 extends detection additively:

```text
System baseline remains unchanged
Carrier detection is an additional scope
Campaign detection is gated by data readiness
```

All rates reuse P1.1 canonical metrics. No entity rule may classify a
zero-volume or imputed bucket as an anomaly without an explicit coverage
signal.

## Entity keys and dimensions

### System

```text
entity_type = SYSTEM
entity_id   = SYSTEM
grain       = bucket_time
```

### Carrier

```text
entity_type = CARRIER
entity_id   = normalized carrier
grain       = bucket_time + carrier
```

`UNKNOWN` is a data-quality entity, not a real carrier. It may have a quality
alert but should not create a carrier outage alert without policy approval.

### Campaign

```text
entity_type = CAMPAIGN
entity_id   = valid campaign_id
grain       = bucket_time + campaign_id
```

Campaign ID 0/unknown is not a normal campaign entity. It should be reported
as mapping quality and excluded from campaign performance anomaly alerts.

## Entity metrics

For each entity with a trustworthy total-call denominator:

```text
calls_total
calls_answered
calls_connected
technical_failures
business_failures
unknown_results
avg_duration
```

Derived rates:

```text
connection_rate        = calls_connected / calls_total
technical_failure_rate = technical_failures / calls_total
business_failure_rate  = business_failures / calls_total
```

When `calls_total = 0`, the rate is unavailable, not zero. `is_imputed = true`
or missing raw coverage produces `INSUFFICIENT_COVERAGE`, not `NORMAL` and not
`ANOMALY`.

Carrier shadow observation must obtain `carrier_calls_total` from all raw CDRs
grouped by bucket/carrier. The technical-error detail table supplies failure
and error-code evidence; it is not a standalone denominator source.

## Sample-size policy

Entity detection must use both count and rate. A rate alone is insufficient.

Required gates:

```text
observed bucket
calls_total >= entity_min_volume
technical_failures >= entity_min_failures for technical alerts
mapping completeness acceptable
```

Initial minimums should be configuration, not copied blindly from System
thresholds. They require shadow evaluation. A low-volume entity may be marked
`INSUFFICIENT_SAMPLE` while still contributing to aggregate reporting.

## Baseline and threshold strategy

Each entity baseline should be segmented by available context:

```text
entity_id + hour-of-day + day-of-week
```

Use a minimum history requirement before enabling an entity baseline. Fallback
order should be explicit:

```text
entity/context baseline
→ carrier or campaign broader baseline
→ system baseline for context only
→ insufficient baseline
```

The System threshold is not automatically reused as an entity threshold.

### Technical degradation

Candidate shadow rule:

```text
observed and sufficient sample
AND technical failure count floor
AND entity technical rate exceeds its baseline
   by a configured margin/confidence bound
```

Wilson lower/upper bounds may be used to avoid reacting to unstable small
samples. The exact bound direction and margin require benchmark approval.

### Traffic degradation

Compare entity volume to its own time-context baseline. Do not classify a
campaign with no scheduled activity as a traffic collapse. A scheduler or
activity source is required to distinguish no-demand from missing traffic.

### SIP/error concentration

An error code can be used as an explanation and correlation dimension. A
carrier-specific 503 alert requires carrier denominator, sample sufficiency
and persistence; one 503 in one small sample is not enough.

## Persistence and alert lifecycle

Separate detection records from durable operational incidents:

```text
NORMAL
INSUFFICIENT_SAMPLE
INSUFFICIENT_COVERAGE
SUSPECTED
OPEN
RECOVERING
RESOLVED
SUPPRESSED
```

Recommended persistence key:

```text
entity_type + entity_id + anomaly_type
```

Bucket timestamps are evidence, not necessarily separate incidents. Repeated
anomalous buckets should update one active alert and increment evidence rather
than create duplicate alerts.

Suggested transitions:

```text
SUSPECTED → OPEN after persistence condition
OPEN → RECOVERING after healthy evidence
RECOVERING → RESOLVED after recovery window
OPEN → OPEN while anomaly continues
```

The current System alert behavior must remain compatible while entity state is
introduced in a separate additive path.

## Duplicate-alert policy

When System, Carrier and Campaign alerts overlap:

- Keep one root/system alert for a system-wide incident.
- Attach carrier/campaign observations as child evidence or correlated scopes.
- Emit an independent entity alert only when localized degradation is not
  explained by the active parent incident or has materially different scope.

Correlation should use:

```text
bucket proximity
anomaly type
technical error distribution
entity overlap
```

This prevents one outage from generating one alert per entity while preserving
localized alerts hidden by the system average.

## Campaign-specific rules

Campaign detection is disabled until all are true:

- Migration 006 executed in a controlled environment.
- Campaign ID persisted for new raw CDRs.
- Multi-campaign mapping validated.
- Historical/backfill policy approved.
- Campaign schedule/activity source is available or no-call semantics are
  explicitly limited.
- Campaign has enough observed history and volume.

Campaign status `running` alone does not authorize a no-call alert.

## P1.5/P1.6 boundaries

P1.5 Bytewax may provide streaming/windowing and stateful entity aggregation,
but must consume the same canonical contracts and preserve bucket/event-time
semantics. It should not silently create new result mappings.

P1.6 ML may use entity features only after rule labels, mapping completeness,
baseline quality and ground truth are established. P1.4 must not introduce ML.
