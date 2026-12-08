# P1.4 Phase 1 — Ground Truth and Candidate Review

## Status

Phase 1 is prepared as an additive validation workflow. The migration is not
executed and no candidate is automatically labelled. Production alerting
remains disabled.

## Ground-truth contract

Migration `007_ground_truth_review.sql` prepares the review table:

```text
detection_ground_truth
```

It records external incident identity, entity scope, anomaly type, carrier or
campaign scope, error signature, start/end time, severity, evidence source,
reviewer and a controlled label.

Allowed review labels:

```text
UNREVIEWED
CONFIRMED_INCIDENT
FALSE_POSITIVE
INSUFFICIENT_EVIDENCE
DATA_QUALITY
CORRELATED_TO_SYSTEM
```

No automated code maps shadow candidates to these labels. Labels must come
from an approved NOC/operations source or a human review workflow.

## Review workflow

1. Export shadow candidates with bucket time, entity, rate, count, Wilson
   lower bound, baseline, persistence streak and correlation ID.
2. Match candidates to external incident keys by approved time tolerance and
   scope.
3. A reviewer assigns one controlled label and evidence source.
4. Keep unmatched candidates as `UNREVIEWED` or `INSUFFICIENT_EVIDENCE`;
   never infer a false positive from lack of a ticket.
5. Calculate precision/recall only after the review set has sufficient coverage.

## Current audit limitation

The current local environment has no verified incident-label dataset. The
existing 128 candidates and 25 persistent candidates therefore remain shadow
observations, not ground truth. No false-positive or recall percentage is
claimed.

## Phase 1 acceptance

```text
Schema design: prepared
Migration execution: not performed
Incident labels: unavailable
Candidate review: not completed
Production alerts: disabled
```

Phase 2 (durable detection state) must not be used to turn unreviewed shadow
records into operational incidents.
