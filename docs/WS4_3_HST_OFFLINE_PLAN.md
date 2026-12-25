# WS4.3 – HST Offline Experiment Foundation

## Scope status after 2026-12-17 audit

**KEEP / FINISH as offline research.** Continue HST only over the frozen,
reproducible dataset and add synthetic ground-truth evaluation. Preserve the
limitation that synthetic labels do not establish production accuracy.

**DEFER.** Online HST scoring, Bytewax ML integration, production alerts,
ADWIN activation and Learning Controller work are not in the next phase.

**DROP from this repository's roadmap.** Any enterprise model governance,
ownership framework or formal SLA/observability program is not required for
this objective.

## Explicit boundaries

HST is implemented only as an offline research runner over frozen WS4.2
JSONL. It does not connect to Redis, Bytewax, PostgreSQL, Dashboard, Telegram
or production alerting. SQL remains the official baseline.

## Seven-step execution order

1. **Architecture:** frozen dataset → feature adapter → HST experiment runner → score/output artifact → evaluation/baseline comparison.
2. **Input:** preserve WS4.2 observation identity, provenance and feature schema; fixed deterministic feature order.
3. **Granularity:** System and Carrier, one 15-minute observation per entity/window.
4. **Window strategy:** event-time chronological 15-minute stream; no shuffle; HST score-before-update prequential protocol.
5. **Controlled scenarios:** synthetic scenarios are behavior/sensitivity tests only and never substitute for real-world evaluation.
6. **Baseline adapter:** explicit join by `observation_id`, entity and window; missing rows become `BASELINE_MISSING`, never fabricated.
7. **Review:** reproducibility, output contract, labels, score semantics and limitations must be reviewed before any later online design.

## Output contract

`hst_scores.jsonl` retains:

```text
observation_id, entity_type, entity_id, window_start, window_end,
window_size_minutes, model_family, model_version,
output_schema_version, experiment_id, feature_schema_version,
score, prediction, threshold, status, data_quality,
source_reference, source_observation_id
```

`status=UNSCORED` is emitted for ineligible/imputed observations. There is no
alert or incident output.

## Evaluation limitation

The repository has no trusted historical incident labels. Therefore real-world
Precision, Recall, F1, PR-AUC, ROC-AUC and operational detection quality are
`UNAVAILABLE`. Synthetic scenarios are separate controlled behavior tests and
must not be reported as production accuracy.

## Evaluation artifact

`scripts/ws4_3_hst_evaluation.py` produces a real-dataset score summary and
separate traffic/failure/duration behavior scenarios. The scenario section is
explicitly marked `synthetic_not_real_world_evaluation=true`. The baseline
adapter emits `BASELINE_MISSING` when no statistical result is supplied and
never creates a synthetic baseline value.
