# DDE-4 Call Duration & Golden Hour Analytics

Status: **CLOSED for deterministic fixture scope**

## Existing functionality audited

The existing reporter already derives 15-minute `avg_duration`, hourly
traffic baselines and ACD-style reports. The dashboard already has duration
distribution buckets. DDE-4 adds a pure, independently testable analytics
contract rather than duplicating those presentation calculations.

## Implemented

- `anomaly_detection_python/duration_analytics.py`
  - explicit valid/missing/invalid duration classification;
  - min, max, mean, median and zero-duration counts;
  - duration distribution;
  - hourly volume and technical-failure rate;
  - Global, Carrier and Error Code breakdowns;
  - data-driven Golden Hour: top observed volume hours, not fixed 08:00–17:30.
- `scripts/dde4_duration_acceptance.py`
- `tests/test_dde4_duration_analytics.py`

## Acceptance artifact

```text
p1_8_evidence/dde4_duration_acceptance.json
```

The fixture includes valid, missing, invalid, zero-duration and technical-error
records. Results are independently derived from raw fixture rows.

## Boundaries

- no schema or migration;
- no permanent aggregation pipeline;
- no campaign runtime integration;
- no anomaly threshold or ML change;
- no Telegram/production alerting;
- no Bytewax official-source promotion;
- SQL remains the temporary independent validation baseline.

## Next phase

The next approved phase is adaptive detection: dynamic thresholds for
irregular schedules, followed by synthetic ground-truth evaluation. HST stays
offline and ADWIN remains research-only until those gates pass.
