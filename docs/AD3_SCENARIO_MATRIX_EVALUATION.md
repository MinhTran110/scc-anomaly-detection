# AD-3 — Scenario Matrix and Detection Delay Evaluation

Status: **IMPLEMENTED OFFLINE / SYNTHETIC ONLY**

## Implemented

- interval-based labels aligned to `start_time` bucket boundaries;
- NORMAL, ANOMALY and REVIEW_REQUIRED handling;
- static P1.4 versus dynamic AD-2 candidate comparison on identical rows;
- TP/FP/FN/TN, precision, recall, F1 and false-positive rate for both paths;
- `REVIEW_REQUIRED` and `UNKNOWN` counts reported separately;
- `DATA_QUALITY` and `INSUFFICIENT_COVERAGE` counts reported separately and
  excluded from detection scoring;
- `RECOVERY` evaluated by recovery rate and recovery delay, never converted to
  `NORMAL` for confusion metrics;
- first event-time detection delay by scenario;
- persistence delay separately from first candidate delay;
- persistence confirmation latency from first candidate to persistent candidate;
- p50/p95/max delay summaries;
- provisional versus corrected late-event decisions and revision counts;
- deterministic scenario matrix covering stable traffic, failure burst,
  carrier degradation and recovery.

Artifact:

```text
p1_8_evidence/ad3_scenario_matrix.json
```

## Delay semantics

The current evaluator reports first detection delay in event-time minutes. It
does not claim ingestion or processing latency. Persistence delay and corrected
late-event delay remain follow-up fields for the next evaluation extension.

The confusion-matrix population is explicitly restricted to `NORMAL` and
`ANOMALY`. This prevents a bucket that represents recovery from being counted
as a normal detection outcome while still preserving recovery evidence.

Recovery, persistence and correction are separate metrics:

```text
first detection delay:       first candidate - anomaly start
persistence delay:           persistent candidate - anomaly start
persistence confirmation:    persistent candidate - first candidate
recovery delay:              recovered bucket - anomaly end
correction metrics:          provisional decision versus revised decision
```

## Boundaries

No threshold is promoted, no P1.4 logic changes, and no Producer, SQL,
Bytewax, HST, ADWIN or alerting path is activated. Synthetic labels are
behavior evidence only; trusted historical labels are still required before
production performance claims.
