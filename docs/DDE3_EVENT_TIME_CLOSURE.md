# DDE-3 Event-Time Windows, Watermarks and Late Events

Status: **CLOSED for deterministic fixture scope**

## Acceptance result

Artifact:

```text
p1_8_evidence/dde3_event_time_acceptance.json
```

The fixed fixture passed:

- 1-minute observations;
- 5-minute observations;
- 15-minute observations;
- Global/System scope;
- Carrier scope;
- Error-code scope;
- Carrier+Error scope;
- UTC half-open event-time boundaries;
- watermark progression;
- finalized observations;
- duplicate classification;
- conflicting same-ID payload classification;
- valid late-event revision path;
- too-late classification;
- raw-derived expected observations with zero reconciliation mismatch.

Final fixture summary:

```text
observation counts: 1m=10, 5m=9, 15m=9
scopes:             SYSTEM, CARRIER, ERROR_CODE, CARRIER_ERROR
finalized rows:     22
duplicate:          DUPLICATE
conflict:           CONFLICT
too late:           TOO_LATE
mismatches:         0
```

## Boundaries

Campaign runtime remains deferred. SQL remains the temporary validation
baseline and no permanent duplicate aggregate pipeline is added. This fixture
does not claim production latency or anomaly-detection accuracy. Future-dated
accelerated simulation events remain classified by the P1.8 time-mode policy.

## Next phase

DDE-4: call-duration and Golden Hour analytics over the verified Global,
Carrier and Error dimensions. Adaptive thresholds remain after DDE data
semantics are stable.
