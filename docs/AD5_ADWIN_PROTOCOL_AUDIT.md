# AD-5 — ADWIN Drift-vs-Anomaly Protocol Audit

Status: **NOT IMPLEMENTED / NOT ACTIVATED**

The repository audit found no active ADWIN implementation or online update
loop. Therefore AD-5 is a protocol boundary, not an activated detector.

## Required future evaluation

ADWIN must be tested against two separate classes:

1. sustained behavior change/drift that should eventually be recognized as a
   baseline change;
2. short-lived anomaly bursts that must not be treated as permanent behavior
   change.

The evaluation must report detection time, false drift alarms, reset/recovery
behavior and interaction with P1.4/AD-2. It must use event-time ordered data,
frozen scenarios and explicit labels. No ADWIN state may be updated from test
labels or future observations outside the chronological stream.

ADWIN remains research-only until such an evaluation exists. No dependency,
online learning loop, threshold or production path is added by this audit.
