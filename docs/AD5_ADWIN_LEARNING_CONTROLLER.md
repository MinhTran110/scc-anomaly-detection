# AD-5 — ADWIN and Learning Controller

Status: **IMPLEMENTED OFFLINE/SHADOW-ONLY — NOT ACTIVATED IN PRODUCTION**

## Signals

ADWIN monitors four numeric event-time bucket signals independently:

```text
technical_failure_rate
connection_rate
total_calls
avg_duration_seconds
```

It returns drift evidence only. It does not return `NORMAL`/`ANOMALY`, emit
alerts, change thresholds or update a model.

## Learning Controller

The controller consumes ADWIN drift evidence and returns one of:

```text
SUPPRESS_UPDATE
OBSERVE
RECOMMEND_REVIEW
```

It always returns:

```text
model_update: false
threshold_update: false
mode: SHADOW_ONLY
```

Multiple concurrent drift signals produce `RECOMMEND_REVIEW`; this is a review
recommendation, not an automatic learning action.

## Boundaries

- ADWIN is not an anomaly detector.
- No automatic retraining.
- No automatic baseline update.
- No threshold promotion.
- No production alerting.
- HST remains shadow-only.
- SQL remains authoritative aggregation.

## Next evaluation gate

Evaluate ADWIN on frozen sustained-drift and short-lived-anomaly scenarios.
Report drift detection delay, false drift alarms, reset behavior and recovery.
Only after reviewed evidence may a future phase design a validated learning
update mechanism.

## Offline evaluation artifact

The first frozen protocol runner is:

```text
scripts/ad5_drift_evaluation.py
tests/test_ad5_drift_evaluation.py
```

It includes stable, sustained-drift and short-recovery periods and records
ADWIN signal rows plus the Learning Controller recommendation. The result is
behavior evidence only; runtime activation remains a separate gate.
