# Comparative Detection Evaluation Gate

Status: **AUDIT GATE COMPLETE — ML BLOCKED UNTIL CONTRACT RECONCILIATION**

## Current finding

Persisted `isolation_forest.joblib` and `scaler.joblib` each report 11 input
features. The current `ml_train_pipeline.py` feature declaration contains 12
features, including `error_rate_lag1`. The serving engine constructs 11
features and loads, but does not apply, the scaler.

Therefore ML output must not be silently compared until the training artifact,
training declaration and serving preprocessing are reconciled. The evaluator
returns `ML_UNAVAILABLE` under this mismatch while preserving P1.4, AD-2 and
HST path results.

## Comparative evaluator

```text
anomaly_detection_python/comparative_evaluation.py
scripts/comparative_detection_audit.py
```

All paths are evaluated on the same labelled rows and report separately:

```text
P1.4
AD-2
current ML
HST
```

For ML, the evaluation keeps two outputs separate:

```text
ML_IF_ONLY       = IsolationForest.predict()/decision score output
ML_ENGINE_FULL   = ML_IF_ONLY OR existing ml_inference_engine hard rules
```

The two outputs must not be collapsed into one ML label because the full engine
contains independent drop, error, volume and severity rules.

The current artifact is a protocol/compatibility audit, not a performance
claim. HST remains offline and is retained only conditionally: it must detect
labelled anomalies missed by both P1.4 and AD-2, or provide material recall,
false-positive, delay or scope coverage improvement.

## Required next step

Reconcile ML feature provenance without changing production behavior:

1. identify the exact training feature order that produced the 11-feature
   artifact;
2. verify whether scaler application was part of that artifact's training;
3. create a versioned adapter or retrain only under explicit approval;
4. freeze validation threshold and test protocol;
5. run per-scenario/per-scope comparison against P1.4, AD-2 and HST.

No retraining, threshold change, HST promotion or ADWIN activation is done by
this phase.
