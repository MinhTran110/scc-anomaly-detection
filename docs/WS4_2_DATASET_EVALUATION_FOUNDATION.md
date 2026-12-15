# WS4.2 – Dataset & Evaluation Foundation

## Status

Implemented as an offline, dependency-free foundation. No model, training,
online scoring, database migration, SQL aggregation change, Dashboard change,
Bytewax ML integration or production behavior was added.

## Artifacts

```text
scripts/ws4_2_dataset_foundation.py
tests/test_ws4_2_dataset_foundation.py
```

The generator consumes validated WS4.1 `observations.jsonl`, preserves the
original observation ID/source reference/schema version, excludes ineligible
records with an explicit reason, and emits a manifest plus deterministic
chronological splits.

Ground truth supports `NORMAL`, `ANOMALY`, `UNKNOWN`, and `REVIEW_REQUIRED`.
Unknown/conflicting labels are retained and never silently converted to a
normal label. The repository has no trusted historical incident-label source;
definitive supervised metrics are therefore unavailable until reviewed labels
exist.

Synthetic scenarios are copied from the eligible dataset, never mutate the
source, record modified feature names/parameters/version/reference, and are
not real ground truth. Supported scenarios use only current features:
traffic increase/decrease, failure-rate increase, and average-duration
increase/decrease.

Evaluation helpers provide deterministic confusion metrics and explicit
undefined values for unavailable denominators. A baseline alignment helper
joins existing statistical outputs only by observation ID/entity/time and
marks missing baseline rows instead of inventing alignment.

## Required future work

- Run the CLI against the validated WS4.1 snapshot to produce the reviewed
  example dataset artifact.
- Add reviewed historical labels if available.
- Define score/ranking inputs before calculating PR-AUC/ROC-AUC; do not report
  fabricated AUC values.
- Add a concrete statistical-output adapter once its observation identity and
  time alignment are confirmed.

HST, ADWIN, Learning Controller, model training and WS4.2 online integration
remain blocked by design.
