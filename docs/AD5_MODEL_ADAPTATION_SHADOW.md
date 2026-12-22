# AD-5 Model Adaptation (Shadow Only)

Pipeline:

```text
ADWIN Drift Signal
  -> Learning Controller
  -> Model Adaptation Candidate
  -> Evaluate Candidate vs Current Model
  -> Accept / Reject recommendation
```

Candidates are built from a bounded rolling window and evaluated on an
independent labeled holdout. The implementation never mutates P1.4/AD-2,
changes a production threshold, retrains automatically, or promotes a
candidate. Persistence is additive through migration `009_add_model_adaptation_state.sql`.

The multi-window evaluation protocol keeps the existing feature, scoring, and
metrics contracts and reports per-window F1, precision, recall, incremental
F1 value, and stability aggregates across independent seeded scenarios.
