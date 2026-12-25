# WS4.2 Closure Audit

## Scope reset — 2026-12-17

WS4.2 remains a completed offline dataset/evaluation foundation. It is kept as
input to synthetic ground-truth evaluation and later HST/ADWIN research. It
does not authorize online scoring, production alerts, Bytewax ML promotion or
enterprise ML governance. No completed WS4 work is to be rebuilt.

**Decision:** offline dataset/evaluation foundation is closed for the current scope. HST may proceed to a separately reviewed implementation phase. No HST, ADWIN, Learning Controller, model training, online scoring, Bytewax ML integration, SQL/Dashboard change or production activation is included here.

## 1. Dataset manifest and provenance

Reviewed artifact:

```text
/home/admin/scc-outbound-timeseries/p1_6_evidence/ws4_2_dataset-20261215-01/
```

All `7,976` dataset records contain:

```text
observation_id
dataset_id
dataset_version
dataset_source_snapshot
entity_type/entity_id
window_start/window_end
feature_schema_version
source_reference
data_quality
features
```

Audit result:

```text
missing required fields: 0
provenance mismatches:   0
duplicate observation IDs: 0
manifest count mismatch: 0
reproducibility hash:     stable
dataset ID on rerun:      stable
```

## 2. Exclusion consistency with WS4.1

WS4.2 eligibility excludes the same quality categories established by WS4.1:

- missing/insufficient coverage;
- imputed observations;
- invalid rows;
- insufficient sample;
- missing provenance/schema version;
- negative feature values.

It does not convert excluded records to zeros. The current validated WS4.1 snapshot had no ineligible observation rows, so the generated dataset contains `7,976` eligible and `0` excluded rows. This does not erase WS4.1 timeline coverage findings; missing/invalid bucket coverage remains represented in the separate WS4.1 coverage manifest.

## 3. Temporal leakage audit

Splits are chronological and independently grouped by System/Carrier entity:

```text
train:       4,784
validation:  1,593
test:        1,599
```

The audit verified:

- no random/shuffled split;
- train ends before validation starts for every entity;
- validation ends before test starts for every entity;
- no duplicate observation IDs;
- event-time ordering is preserved;
- rerun produces identical split counts and boundaries.

```text
leakage errors: 0
```

No normalization, imputation or scaling parameters are fitted in WS4.2. Any future transformation must be fitted on train only.

## 4. Ground truth and statistical baseline limitations

Ground truth is explicitly limited:

```text
trusted historical incident labels: unavailable
definitive supervised metrics:      unavailable
```

The framework preserves `NORMAL`, `ANOMALY`, `UNKNOWN`, and `REVIEW_REQUIRED`; conflicting labels are retained rather than overwritten. Synthetic scenarios are not real ground truth and are not used to claim real-world accuracy.

The statistical baseline limitation is also recorded:

- existing statistical output is not yet connected through a complete concrete adapter with proven observation-ID/time alignment;
- missing baseline rows are marked `BASELINE_MISSING`, not fabricated;
- Precision/Recall/F1/PR-AUC/ROC-AUC are not reported without trusted labels and model scores;
- SQL remains the official baseline and Bytewax is not an official ML feature source.

## Tests and evidence

```text
WS4.2 targeted tests:       6 passed
WS4.1 + WS4.2 tests:       13 passed
dataset rerun:             stable dataset_id and reproducibility_hash
```

## Final status

```text
WS4.0:                     CLOSED
WS4.1:                     CLOSED
WS4.2 offline foundation:  CLOSED
HST:                       ALLOWED TO START AS NEXT REVIEWED PHASE
ADWIN:                     NOT STARTED
Learning Controller:       NOT STARTED
Bytewax ML integration:   NOT STARTED
Production activation:    OFF
```

“HST allowed to start” means the next implementation phase may be planned and reviewed using this frozen offline foundation. It does not authorize model training in production, online scoring, alerting, or promotion of Bytewax.
