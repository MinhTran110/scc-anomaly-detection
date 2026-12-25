# AD-4 — Offline HST Comparison

Status: **IMPLEMENTED AS OFFLINE EVALUATION ONLY**

## Protocol

- Uses the existing HST `FEATURE_ORDER` unchanged.
- Uses existing chronological prequential `score_before_update` behavior.
- Selects the score threshold from validation labels only.
- Applies the selected threshold once to test outputs.
- Does not use test labels for threshold selection.
- Does not update the HST from future test observations outside the existing
  chronological prequential stream.
- Reports HST separately from P1.4 and AD-2; it does not replace either.

Implementation:

```text
scripts/ad4_hst_comparison.py
```

The existing HST runner remains isolated and offline. This comparison helper
does not connect to runtime systems or promote HST predictions.

## Required reporting dimensions

AD-4 reports results by scenario and scope (`SYSTEM`, `CARRIER`,
`ERROR_CODE`) when those labels and feature rows exist. Each report must
include static P1.4, AD-2 and HST outputs on the same frozen observations.

## Limitations

Trusted historical labels are unavailable. Synthetic labels can validate
protocol behavior but cannot establish production accuracy or justify
promotion.
