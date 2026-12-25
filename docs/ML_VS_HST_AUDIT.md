# ML Inference vs HST Audit

Status: **AUDIT COMPLETE — comparative evaluation not promoted**

## Current ML implementation

`anomaly_detection_python/ml_inference_engine.py` loads:

```text
models/isolation_forest.joblib
models/scaler.joblib (loaded but not applied in predict_bucket)
```

Inference builds an 11-value vector:

```text
calls_total, calls_failed, error_rate, avg_duration,
hour, dayofweek, sin_hour, cos_hour,
calls_total_lag1, rolling_mean_4, rolling_std_4
```

It calls Isolation Forest `predict()` and `decision_function()`, then ORs the
model result with hard-coded rules:

```text
P1 drop:  calls_total <= 15, hour 08–17, weekday
P1 error: calls_failed >= 20 and error_rate >= 0.30
P2 surge: calls_total >= 550
critical score: decision_function <= -0.15
```

The engine is inference-only: there is no `partial_fit`, online update,
retraining, drift detector or model state update in `predict_bucket`. If the
artifact is missing it returns NORMAL with a not-trained reason.

## Training path

`ml_train_pipeline.py` creates the same conceptual feature family, adds
synthetic rule labels, performs a temporal 70/30 split, fits RobustScaler on
train only, and trains Isolation Forest with:

```text
n_estimators: 150
contamination: 0.035
random_state: 42
max_samples: auto
```

The checked-in inference engine does not apply the loaded scaler, so artifact
compatibility must be treated as a risk: the trained model and serving vector
must have identical preprocessing assumptions. `ml_baseline_trainer.py` is a
separate older path using four features and Isolation Forest contamination
0.03; it should not be considered the same model contract.

## ML vs HST

| Dimension | Current ML | HST |
|---|---|---|
| Feature order | 11 serving features in `ml_inference_engine.py`; training pipeline has matching 12-column list including `error_rate_lag1` | Fixed 10-feature `FEATURE_ORDER` in `ws4_3_hst_offline.py` |
| Feature families | Volume, failures, rate, duration, clock, lag/rolling context | SQL feature snapshot: volume, connected/answered, failures, rates, duration, employees |
| Model | Trained Isolation Forest plus hard rules | Deterministic research Half-Space Tree ensemble |
| Score | Isolation Forest `decision_function`; lower is more anomalous | HST rarity score; higher is more anomalous |
| Threshold | Model's fitted contamination behavior plus hard-coded rules; no validation-selected serving threshold | Existing runner emits `NO_THRESHOLD`; AD-4 helper selects threshold from validation only |
| Update | Static artifact at inference; no online update | Prequential score-before-update within offline chronological run |
| Warmup | Not represented in serving engine | Explicit warmup, not scored, then score/update |
| Time leakage control | Training split is chronological, but serving lag/rolling construction must be verified | Chronological sorting and score-before-update are explicit |
| Scope | Serving API is bucket-level; entity scope is not intrinsic | Separate ensemble by `(entity_type, entity_id)` |
| Production status | Existing experimental inference path | Offline experimental only |

## Can they be compared?

Yes, but only after an adapter makes the comparison fair:

1. same frozen event-time rows and labels;
2. feature provenance recorded separately for each model;
3. ML prediction generated from the exact training-compatible feature schema;
4. HST retains the fixed feature order and prequential protocol;
5. ML threshold/hard-rule output and HST validation threshold are frozen before
   test evaluation;
6. metrics reported by scenario and scope against P1.4 and AD-2.

The comparison must not claim that different features represent a pure model
comparison. It is a model-plus-feature comparison unless feature parity is
explicitly established.

## HST retention gate

Keep HST only if, on a frozen test set and per-scope/per-scenario report, it
provides a material complementary result such as:

- detects labelled anomalies missed by both P1.4 and AD-2;
- improves recall without unacceptable false-positive increase;
- detects gradual drift scenarios where static/ML rules miss the change;
- provides earlier event-time detection with comparable precision;
- adds useful carrier/error scope coverage unavailable in current ML.

If HST only duplicates current ML/P1.4 detections or performs worse without a
clear operational benefit, retain the experiment artifact for research but do
not keep HST as an active candidate detector.

## ADWIN status

No ADWIN implementation or online update path was found. ADWIN remains
unimplemented and inactive. Its future evaluation must distinguish sustained
behavior drift from short-lived anomalies and must remain separate from HST.

## Decision

Current decision: **do not promote HST and do not activate ADWIN**. First run a
controlled comparative evaluation using the existing ML path, P1.4, AD-2 and
offline HST under the gates above.
