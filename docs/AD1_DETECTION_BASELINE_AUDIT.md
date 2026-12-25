# AD-1 — Existing Anomaly Detection Baseline Audit

Status: **AUDIT COMPLETE — read-only**

This audit records the existing P1.4 detection behavior before any adaptive
threshold or online-learning work. No detection algorithm, threshold, SQL
aggregation, producer, timestamp, Bytewax path, schema, or alerting behavior
was changed.

## Executive summary

| Area | Status | Finding |
|---|---|---|
| System statistical detection | Implemented | `daily_reporter.process_single_date` computes 15-minute metrics, Wilson-style dynamic error threshold, z-score and P1/P2 flags. |
| Carrier detection | Partially implemented / shadow-only | Carrier observations, Wilson lower bound, optional baseline comparison and persistence exist; no production promotion. |
| Error-code detection | Partially implemented | Canonical error mapping and error-detail metrics exist; standalone error candidate lifecycle is not a separate production detector. |
| Persistence/recovery | Implemented in shadow contracts | P1.4 state machine supports candidate, persistent, recovering and resolved states. |
| System correlation | Implemented in shadow | Candidate grouping by bucket and error signature exists; it does not emit alerts. |
| ML scoring | Implemented experimentally | Isolation Forest inference and hard rules exist, but this is not an adaptive online learner. |
| HST | Experimental offline | Deterministic offline HST/prequential evaluation exists; no online or production promotion. |
| ADWIN | Missing / not activated | No active ADWIN implementation or online update path was found. |
| Ground truth evaluation | Partially available | Synthetic scenario labels and reviewed-incident structures exist; trusted historical labels are unavailable. |

## 1. Existing threshold and baseline calculations

### Static system detector

**Entry point:** `anomaly_detection_python/daily_reporter.py`

`process_single_date()` creates a 15-minute grid and calculates:

- total calls, answered calls, technical failures and average duration;
- `error_rate = calls_failed / calls_total`;
- hourly `mu`, `sd`, `upper_limit` and `lower_limit` from `baseline_profile.json`;
- volume z-score `(calls_total - mu) / sd`;
- `dynamic_threshold` using `compute_dynamic_error_threshold()`.

Current parameters consumed by the checked-in profile include:

```text
baseline profile version:       v3.0-scale-10k
base error threshold:           0.08, clipped to [0.08, 0.40]
Wilson calculation p0:           0.05 in daily_reporter
P1 minimum calls:               50
P1 minimum technical failures:  10
P2 minimum spike volume:        500
z-score spike threshold:        2.5
```

The detector flags:

- P1 network error when completed, error rate reaches the dynamic threshold,
  calls meet the volume floor and failures meet the failure floor;
- P1 traffic drop when calls are `<= 15` and the hourly baseline `mu >= 50`;
- P2 volume surge when volume reaches the hourly upper limit or z-score is at
  least `2.5` with the spike volume floor.

**Consumer:** daily report/dashboard calculations and their displayed anomaly
rows. Telegram notification functions exist elsewhere, but alerting was not
enabled or triggered by this audit.

### Configuration inconsistency

`baseline_profile.json` contains `alpha=2.0`, `beta=98.0`, and floors 50/10/500.
`ml_baseline_trainer.py` defaults contain alpha/beta 0.4/19.6 and floors 5/2.
`daily_reporter.py` independently uses `p0=0.05` and `base_threshold=0.08`.
This is an audit finding, not a change request. It should be resolved or
explicitly versioned before adaptive baseline design.

## 2. Wilson/statistical confidence logic

**Source:** `anomaly_detection_python/entity_detection.py`.

`wilson_lower_bound(successes, trials, z=1.96)` is implemented for carrier
shadow observations. `apply_carrier_baseline()` compares the lower bound with
an optional baseline rate plus margin (default `0.05`) and can apply an
optional lower-bound floor.

The system detector's dynamic error threshold is a Wilson-style upper bound,
but it is a separate calculation from the carrier lower-bound helper. There is
no single shared statistical threshold implementation yet.

## 3. Carrier and error-code detection

**Sources:** `entity_detection.py`, `canonical_metrics.py`,
`result_mapping.py`, `db_writer.py`.

Carrier shadow flow:

```text
raw CDRs -> entity_observation -> optional baseline/Wilson comparison
          -> candidate status -> persistence/recovery shadow state
```

It distinguishes insufficient sample, insufficient coverage, data quality,
no baseline, normal and localized degradation. It does not emit alerts or alter
system detection.

Canonical error metrics use `TECHNICAL_FAILURE_RESULTS`; SQL error detail uses
the same canonical mapping. Error-code breakdown is available for metrics and
correlation signatures, but a separately promoted error-code detector is not
implemented.

## 4. Persistence, recovery and correlation

**Sources:** `entity_detection.py`, `p1_4_hardening.py`.

Default shadow lifecycle:

```text
CANDIDATE -> PERSISTENT_CANDIDATE after 2 observations
             -> RECOVERING after normal observations
             -> RESOLVED after 2 recovery buckets
```

`p1_4_hardening.py` additionally provides idempotent evaluation identity,
incident/candidate identity, UTC validation, review labels and latency field
calculation. `correlate_shadow_candidates()` groups candidates by bucket and
error signature and marks `SYSTEM_CORRELATED` when multiple entities share a
group.

These are shadow/non-alerting contracts. They are not evidence of a production
incident state store or production alert-delivery SLA.

## 5. Scoring, filtering and downstream consumers

**Source:** `anomaly_detection_python/ml_inference_engine.py`.

The inference engine optionally loads Isolation Forest and scaler artifacts.
It uses calls total, failures, error rate, duration, hour/day-of-week,
lag/rolling features and cyclical hour features. It also contains fixed
fail-safe rules for traffic drop, high error and volume surge. If artifacts are
unavailable it returns NORMAL with a model-not-trained reason.

This is experimental/offline-capable scoring, not adaptive online learning.
The dashboard can display model/anomaly evidence, but no production promotion
was performed.

## 6. DDE-4 hourly and Golden Hour inputs

`duration_analytics.py` provides pure hourly volume, technical-failure rate,
duration summaries and data-driven top observed hours. It can supply future
baseline features at Global, Carrier and Error Code scopes. It does not itself
change detection decisions. Golden Hour is observed-volume based and does not
assume a fixed business schedule.

The current system detector still consumes the hourly profile in
`baseline_profile.json`; it does not yet consume the DDE-4 Golden Hour result
as a threshold or online baseline.

## 7. HST, ADWIN and online learning

### HST — experimental/offline

Sources: `scripts/ws4_3_hst_offline.py`, `scripts/ws4_3_hst_evaluation.py` and
related tests. The implementation is chronological/prequential, has warmup,
score-before-update behavior and explicit output metadata. It reports real
world evaluation as unavailable when trusted labels are absent. It is not wired
as the official detector.

### ADWIN — missing/not activated

No ADWIN implementation, update loop or online drift promotion was found in the
audited Python sources. No online learning is active.

## 8. Data, tests and evaluation capability

Available data support:

- deterministic diverse and replay-edge mock profiles;
- synthetic anomaly plans and labels for spike, drop, carrier degradation and
  technical failures;
- event-time 1m/5m/15m windows and late-event classifications;
- duration quality, hourly metrics and data-driven Golden Hour;
- Global, Carrier and Error Code reconciliation.

Existing relevant tests include P1.4 entity/shadow tests, canonical metric and
CDR-contract tests, DDE-1 through DDE-4 acceptance tests, and offline HST
tests. The targeted suites previously recorded for these foundations passed;
this AD-1 audit itself is read-only and adds no test behavior.

Missing for reliable Precision/Recall/F1 and detection delay:

1. trusted incident-level labels aligned to event-time windows;
2. an explicit label-to-candidate matching policy and tolerance window;
3. a frozen train/calibration/evaluation split;
4. prediction records with first-detection timestamps and entity scope;
5. duplicate/recovery handling rules for incident-level scoring;
6. metric computation for TP, FP, FN, precision, recall, F1 and delay;
7. separate evaluation of SYSTEM, CARRIER and ERROR_CODE scopes;
8. a clear distinction between synthetic behavior tests and real-world
   performance claims.

## Reusable static baseline

Keep unchanged for comparison:

- canonical CDR/result/error semantics;
- SQL-derived Global/Carrier/Error metrics;
- current `daily_reporter.process_single_date()` decisions and parameter set;
- P1.4 shadow persistence/recovery/correlation behavior;
- offline HST as a separately versioned experiment;
- synthetic labels as behavior fixtures, not production truth.

Reusable for adaptive detection:

- DDE-4 hourly and duration features;
- `baseline_profile.json` shape and provenance fields;
- Wilson helper and sample/coverage gates;
- candidate identity, lifecycle and correlation records;
- HST prequential evaluation harness;
- review-label and evaluation metadata structures.

## AD-1 conclusion

The repository has a functioning static system detector, a non-alerting
carrier shadow detector, reusable lifecycle/correlation contracts and an
offline HST experiment. It does not yet have a unified, validated adaptive
baseline or trusted labeled evaluation. Time-of-day support exists through an
hourly profile. Day-of-week features exist in ML inference/training, but a
validated day-of-week statistical baseline is not established.

## Recommended minimal sequence

### AD-2 — Freeze and evaluate the static baseline

Version the current threshold/profile inputs without changing their behavior;
produce deterministic system/carrier/error candidate outputs on a frozen
fixture and define label matching plus Precision/Recall/F1/delay calculations.

### AD-3 — Offline adaptive baseline proposal

Using DDE-4 features, design a time-of-day/day-of-week baseline in shadow mode;
compare it against the frozen static baseline on synthetic labels and any
reviewed labels. Do not promote thresholds or enable online learning.

### AD-4 — Offline model/drift evaluation

Evaluate HST against the frozen baseline and adaptive proposal. Only after
offline evidence is sufficient should ADWIN be considered as a research
evaluation; no ADWIN activation or production promotion is included here.
