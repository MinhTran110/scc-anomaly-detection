# WS4.3 Baseline Alignment Audit

## Decision

The statistical baseline alignment phase was run without generating any
synthetic baseline. No repository artifact currently satisfies the required
per-observation contract:

```text
observation_id
entity_type
entity_id
window_start (15-minute bucket)
temporal range/provenance
baseline score/result
```

Existing candidates were inspected:

- `baseline_profile.json`: hourly profile, no observation identity;
- `models/benchmark_report.json`: aggregate benchmark metrics, no observation identity;
- `daily_reporter.py` and `entity_detection.py`: real statistical logic, but no persisted JSONL artifact aligned to the frozen WS4.2 observation IDs.

Therefore the result is:

```text
baseline status:              BASELINE_UNAVAILABLE
synthetic baseline created:   NO
score-zero inference:         NO
missing baseline rows:        explicit and audited
```

The audit tool is `scripts/ws4_3_baseline_alignment_audit.py`. It rejects
candidate files missing identity fields, aligns only exact observation/entity/
window matches, and writes every unmatched observation to
`unmatched_observations.jsonl` with `baseline_score=null`.

This phase does not claim statistical comparison. A future run can become
`ALIGNED` only after a real statistical detection output is exported with the
required identity, 15-minute bucket, temporal range and dataset provenance.
