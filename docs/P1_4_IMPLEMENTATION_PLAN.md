# P1.4 Implementation Plan

## Scope status after 2026-12-17 audit

**KEEP / FINISH.** Preserve canonical System behavior and finish the minimum
carrier/root-cause shadow metrics needed for Data Engineering and adaptive
detection evaluation. Improve dynamic thresholds for irregular campaign
schedules without changing the protected baseline until evaluation passes.

**SIMPLIFY.** Keep entity detection read-only and evidence-oriented. Do not
build production incident management, ownership frameworks, alert routing or
formal operational readiness programs.

**DEFER.** ADWIN and model adaptation remain research/evaluation work after
synthetic ground-truth evaluation. HST remains offline research. Production
entity alerting is not part of this roadmap.

## Phase 0 — Freeze and document System baseline

1. Add contract tests around current System reporter and inference rules.
2. Record current thresholds and output fields as compatibility tests.
3. Confirm `is_imputed` and current-raw coverage gates.
4. Do not alter System flags, threshold values or ML artifacts.

## Phase 1 — Prepare carrier detection data

1. Add a verified carrier-total source. P1.2 technical detail alone is not a
   denominator; use raw grouping or an approved aggregate source.
2. Reuse canonical carrier normalization without inventing aliases.
3. Produce carrier metrics at `bucket_time + carrier`.
4. Add mapping/coverage/sample-size fields.
5. Add read-only shadow detector that emits candidate results without changing
   System alerts.

The first source-level shadow slice includes a raw carrier observation query
and `entity_detection.carrier_shadow_observation()`. It computes the carrier
denominator and canonical rates, applies coverage/sample gates and returns
candidate statuses only; it does not send notifications or mutate System
detection.

## Phase 2 — Carrier shadow evaluation

Test:

- One carrier degrades while system average remains below the System rule.
- All carriers degrade together.
- One carrier has a 503 concentration.
- Low-volume carrier has a high raw rate.
- Carrier is `UNKNOWN`.
- Imputed and zero-volume buckets.
- Late CDR recomputation.

Compare candidate results with raw/detail reconciliation and inspect false
positive behavior. Do not enable notifications until sample floors, baseline
history and persistence are approved.

## Phase 3 — Alert correlation/lifecycle

1. Define durable entity alert identity and state transitions.
2. Correlate entity observations with existing System alerts.
3. Add suppression/deduplication tests.
4. Keep current System alert rendering unchanged.
5. Roll out entity alerts as shadow/read-only or explicitly marked candidate
   alerts first.

## Phase 4 — Campaign readiness gate

Before campaign detection implementation:

1. Execute migration 006 only in clean/staging environments.
2. Validate campaign ID through upstream, Redis, CDR contract and raw table.
3. Create deterministic multi-campaign fixtures; never randomize historical
   campaign assignment.
4. Validate valid, NULL/legacy and invalid campaign handling.
5. Reconcile `call_timeseries_campaign` to raw and System totals.
6. Establish campaign activity/scheduling semantics.

If any gate fails, keep campaign detection disabled and report mapping/data
quality instead.

## Phase 5 — Campaign shadow detection

Only after Phase 4:

1. Build campaign metrics from `bucket_time + campaign_id`.
2. Require observed volume and history per campaign.
3. Exclude campaign 0 from normal campaign anomaly alerts.
4. Add campaign-specific baseline by hour/day where sample permits.
5. Compare campaign alerts against System and Carrier scopes.
6. Do not alter System rules or introduce ML.

## Required source changes

Likely modules:

- New pure entity detection module for shared gates/baselines/rules.
- `daily_reporter.py` and `ml_inference_engine.py` adapters only after
  compatibility tests; System path remains unchanged.
- `dashboard_data.py` for entity metrics and alert evidence.
- `db_writer.py` or a separate read service for entity reconciliation.
- Durable alert persistence module/table if lifecycle cannot use existing
  incident schema.

No source change should duplicate canonical result mappings.

## Test plan

### Unit/regression

- Preserve all System threshold outputs.
- Wilson/sample-size edge cases.
- Zero denominator and `INSUFFICIENT_SAMPLE`.
- Imputed bucket gate.
- Carrier normalization and unknown handling.
- Campaign valid/missing/invalid handling.

### Aggregate/integration

- Carrier technical rate with a valid denominator.
- Multiple carriers with one localized outage.
- Multi-campaign bucket totals reconcile to System totals.
- Late CDR updates entity aggregate and recalculates detection.
- Duplicate replay is idempotent.
- Current raw scope excludes legacy demo/future summary buckets.

### Alert lifecycle

- Persistence across consecutive anomalous buckets.
- Suppression of repeated evidence.
- Recovery window and resolution.
- System parent plus entity child correlation.
- Independent localized entity alert when System stays healthy.

### Evaluation data

Current data can test System behavior, carrier detail arithmetic and synthetic
unit scenarios. It cannot validate production carrier/campaign precision or
recall. Campaign evaluation requires migration 006, deterministic
multi-campaign fixtures or validated staging data. Production quality requires
incident ground truth.

## Acceptance criteria

1. System detection behavior is unchanged by regression tests.
2. Carrier metrics have a trustworthy denominator and coverage state.
3. Entity rules do not alert on insufficient sample or imputed data.
4. Localized carrier degradation is detectable without changing System rules.
5. Duplicate alerts are correlated/suppressed according to policy.
6. Campaign detection remains disabled until its data gates pass.
7. No ML model is introduced in P1.4.
8. Reconciliation covers raw, summary, carrier and campaign scopes.
9. Threshold evaluation reports limitations instead of fabricating accuracy.

## Blocked items and unresolved decisions

- Carrier alias/catalog approval.
- Carrier denominator source and minimum sample values.
- Exact Wilson bound/margin and persistence window.
- Durable entity alert schema and ownership.
- System/entity duplicate-alert correlation policy.
- Campaign migration/backfill execution.
- Campaign scheduler/activity source.
- Campaign ground truth and history sufficiency.
- P1.5 Bytewax state/watermark contract.
- P1.6 ML label, feature and ground-truth governance.

## Recommendation

Implement immediately only the **carrier shadow-metric/detection foundation**
after its denominator and sample policy are approved, while preserving System
behavior. Campaign anomaly detection must wait for migration 006, validated
multi-campaign data and lifecycle/activity semantics. P1.4 planning is
complete; production entity alerting and ML remain gated by data and approval.
