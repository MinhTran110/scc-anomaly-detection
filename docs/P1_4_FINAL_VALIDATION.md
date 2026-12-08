# P1.4 Final Carrier Detection Validation

## Recommendation

**NO-GO for controlled Carrier Production Detection enablement.**

Carrier shadow detection is technically consistent enough for continued
shadow/staging evaluation, but the evidence is not sufficient to enable
production notifications or operational incidents. The main blockers are the
absence of incident ground truth, the lack of real event-receipt timestamps for
latency measurement, no durable production alert-state store, and the need to
review the one non-System candidate and baseline policy.

## 1. Validation scope and safety

This final validation was read-only. It did not:

- modify source code or database rows;
- run a migration or backfill;
- send Telegram messages;
- create incidents;
- change System detector behavior or thresholds;
- enable Carrier Production Detection.

The existing System-level detector remains the protected baseline.

## 2. Denominator and reconciliation evidence

Carrier totals are computed from all raw `calls_stream` CDRs grouped at:

```text
bucket_time + normalized carrier
```

Technical failures use the canonical P1.1 technical result set. The technical
detail table is not used as the denominator source.

Previously completed denominator validation found:

```text
raw rows:                 445,471
missing/blank carriers:  0
comparable buckets:      1,599
matching buckets:        1,599
mismatching buckets:     0
```

The final current scope changed as the local producer continued writing. The
latest read-only comparison found:

```text
raw carrier buckets:     1,621
summary comparable:      1,600
summary mismatches:      0
```

The difference between raw bucket count and comparable summary count is a
coverage/timing boundary, not evidence that carrier totals are wrong. Current
raw-scope reconciliation remains the required gate before any alert rollout.

## 3. System–Carrier correlation audit

The prior exact shadow run recorded:

```text
carrier candidates:              128
persistent candidates:            25
System-correlated candidates:    127
non-System candidate:              1
```

The non-System candidate is important because it is the only observed case in
which carrier shadow detection identified a candidate while the existing
System rule did not. It must be investigated as one of:

- a genuine localized degradation hidden by the System average;
- a carrier baseline/margin artifact;
- a demo-data pattern without operational ground truth;
- a timing or coverage boundary effect.

It cannot be labelled true positive or false positive from the current data.

Correlation behavior was also verified in state tests:

```text
same bucket + same error signature across carriers
    → SYSTEM_CORRELATED observation

different bucket or error signature
    → ENTITY_LOCAL observation
```

This is correlation metadata only. It does not create a root incident or send
an alert. A many-to-one relationship is therefore represented as one shared
correlation identity with multiple carrier observations, while distinct
signatures remain separate.

## 4. Candidate versus confirmed incident

The current labels mean:

```text
CANDIDATE_LOCALIZED_DEGRADATION
    → threshold/baseline evidence exists in shadow mode

PERSISTENT_CANDIDATE
    → candidate condition continues for the configured consecutive buckets

RECOVERING
    → candidate ended and healthy evidence is accumulating

RESOLVED
    → recovery window completed in shadow state
```

None of these labels is a confirmed operational incident. Confirmation
requires operational ground truth, review or an approved incident source.

## 5. Detection-quality assessment

The shadow run recorded:

```text
observations:                   4,789
INSUFFICIENT_SAMPLE:             4,150
OBSERVED_NORMAL:                   511
CANDIDATE:                         128
PERSISTENT_CANDIDATE:               25
```

These numbers demonstrate detector behavior, not accuracy. There is no
validated incident label, carrier outage ticket, NOC event stream or human
review set that can establish:

- precision/false-positive rate;
- recall/false-negative rate;
- detection delay against incident start;
- recovery accuracy.

Therefore no production quality score is claimed.

## 6. Latency assessment

The two-bucket persistence policy introduces a logical event-time delay of
approximately:

```text
15 minutes
```

This is only a **latency proxy**: the difference between the first candidate
bucket and the next bucket needed for persistence.

It is not an end-to-end latency measurement because the current CDR contract
does not provide reliable:

```text
received_at
processed_at
persisted_at
alert_emitted_at
```

Production latency cannot be evaluated until those timestamps or equivalent
pipeline telemetry exist.

## 7. Operational readiness review

### Passed or available

- Carrier denominator is derived from raw CDRs.
- Carrier totals reconcile with System totals in the validated scope.
- Canonical technical mapping is reused.
- Sample and coverage gates exist.
- Wilson lower-bound evaluation exists in shadow logic.
- Persistence streak is stateful.
- Snapshot/restart continuity was verified at logic level.
- Recovery and resolved transitions were verified at logic level.
- Same-signature multi-carrier correlation was verified.
- System behavior and notifications remain unchanged.

### Not yet production-ready

- Shadow state is not a durable production state store.
- Restart validation used an in-memory/JSON snapshot simulation, not a live
  worker crash and durable recovery test.
- No lease, fencing token or concurrent-worker ownership test has been run for
  entity state.
- No alert delivery retry, deduplication store or audit trail is active for
  Carrier alerts.
- No staging/production load or soak test has been completed.
- No ground-truth incident evaluation exists.
- Baseline/margin/persistence values are not operationally approved.
- The single non-System candidate has no confirmed cause.

## 8. Production gates required before GO

Carrier Production Detection should remain disabled until all gates pass:

1. **Data gate:** current raw/detail/summary reconciliation remains zero
   mismatch for the rollout scope.
2. **Baseline gate:** carrier baseline, margin and minimum sample policy are
   approved using reviewed data.
3. **Ground-truth gate:** a labelled incident/review set exists to estimate
   false positives, recall and detection delay.
4. **State gate:** durable state survives worker restart, duplicate workers,
   lease timeout and retry.
5. **Alert gate:** deduplication, correlation, suppression and recovery are
   persisted and auditable.
6. **Latency gate:** end-to-end detection latency is measured, not inferred
   only from 15-minute bucket spacing.
7. **Rollback gate:** configuration can disable Carrier detection without
   changing System detection or the raw/aggregate pipeline.
8. **Operational gate:** NOC/business owners review candidate examples,
   especially the non-System candidate.

## 9. Current state

```text
Carrier denominator validation:       PASS in validated raw scope
Carrier shadow observation:           PASS at source/read-only level
Persistence/restart/recovery logic:  PASS at state-logic level
Correlation logic:                   PASS at shadow metadata level
Reconciliation:                       PASS in validated scope
Ground-truth quality evaluation:     NOT AVAILABLE
End-to-end latency measurement:      NOT AVAILABLE
Durable production alert lifecycle:  NOT READY
Production Carrier Detection:         DISABLED
System detector behavior:             UNCHANGED
Production readiness:                 NOT DECLARED
```

## Final conclusion

The Carrier detector is technically ready for another controlled shadow or
staging phase, but **not ready for production enablement**. The correct next
step is not to turn on alerts; it is to provide ground truth, durable state and
operational review, then rerun this validation against the approved rollout
scope. The single non-System candidate should be investigated first because it
is the strongest test of whether Carrier detection adds value beyond the
System detector rather than merely duplicating it.
