# AD-3 — Offline Ground-Truth Evaluation

Status: **AVAILABLE FOR SYNTHETIC FIXTURE ONLY**

## Scope

AD-3 evaluates the AD-2 candidate failure-rate threshold against explicit
synthetic bucket labels. It does not modify or replace the P1.4 static
detector.

## Protocol

```text
Training:   three prior Tuesdays at the same event-time hour
Evaluation: held-out Tuesday with one NORMAL and one ANOMALY bucket
Labels:     explicit NORMAL / ANOMALY synthetic labels
Matching:   bucket_time exact match
Delay:      first detected anomaly event-time minus first labelled anomaly
```

Unknown and review-required labels are excluded from confusion metrics.

## Metrics

The evaluation reports:

- TP, FP, FN, TN;
- precision, recall and F1;
- false-positive rate;
- evaluation coverage and exclusions;
- event-time detection delay.

Artifact:

```text
p1_8_evidence/ad3_ground_truth_evaluation.json
```

## Interpretation boundary

This is a protocol and synthetic behavior check, not a production accuracy
claim. Trusted historical incident labels are still unavailable. Candidate
thresholds remain offline/shadow-only; no alerting, persistence promotion,
Producer change, HST update or ADWIN activation occurs.

## Next gate

Before any threshold promotion, repeat the same protocol with reviewed or
trusted labels, freeze the temporal split and compare static P1.4 versus AD-2
candidate outputs on identical observations.
