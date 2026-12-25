# P1.3 Campaign Aggregation Implementation Plan

## Scope status after 2026-12-17 audit

**KEEP / FINISH, narrowly.** Campaign identity, reproducible campaign
fixtures, campaign/error dimensions and campaign reconciliation are part of
Data Diversity & Data Engineering. Finish only when the raw campaign mapping
is verified and the existing runtime schema/contract supports it.

**DEFER.** Campaign-specific anomaly alerts, campaign ownership/activity
frameworks and any enterprise campaign governance are outside the approved
scope. Do not infer campaign activity from no calls and do not add a second
analytics pipeline.

## Recommendation before implementation

Do not add a campaign aggregate table yet. First resolve the raw contract gap:
`calls_stream` currently has no `campaign_id`, while the producer payload and
business `calls` table do. A campaign aggregate built now would require
guessing or joining through non-immutable business relationships.

## Phase 0: Decisions and source verification

1. Confirm the upstream owner of `campaign_id`.
2. Confirm whether every new CDR must carry a campaign ID.
3. Define missing, invalid and legacy campaign policies.
4. Confirm whether campaign metrics are canonical from raw `calls_stream`.
5. Provide a multi-campaign fixture or staging data set.
6. Define lifecycle activity source; do not infer activity from no calls.

Acceptance: a deterministic CDR-to-campaign mapping can be demonstrated for
multiple campaigns and invalid cases.

## Phase 1: Extend the raw contract

If the decisions approve it, add `campaign_id` to the canonical CDR contract,
producer payload validation, Redis serialization and `calls_stream` persistence.
Keep it nullable only if the approved legacy/unknown policy requires that.

Update all raw insert/replay/conflict comparisons to include campaign identity
in the payload fingerprint. A replay with the same `call_id` but a different
campaign must be a conflict, not an ignored retry.

Do not change P1.1 summary grain or P1.2 existing detail grain in this phase.

## Phase 2: Campaign aggregate design

Only after Phase 1 has verified data should an additive aggregate be chosen.
Recommended physical contract:

```text
call_timeseries_campaign
  bucket_time
  campaign_id/status representation
  calls_total
  calls_answered
  calls_connected
  technical_failures
  business_failures
  unknown_results
  avg_duration
  n_employees
  is_imputed
```

Primary key:

```text
(bucket_time, campaign_id)
```

This is a proposed schema, not approved for migration. The summary table must
remain unchanged. A campaign/error/carrier detail table should be considered
only if consumers need that cross-product and its cardinality is measured.

## Phase 3: Recompute and queue integration

Reuse P1.1/P1.2 affected-bucket mechanics:

```text
raw CDR insert
→ derive bucket and campaign
→ enqueue affected bucket
→ recompute campaign aggregate from raw CDRs
→ reconcile campaign totals against raw
→ mark queue work complete
```

Late CDRs reopen/recompute the same `(bucket_time, campaign_id)` group. Queue
coalescing must operate at least by bucket; the worker must recompute all
campaign groups in that bucket so a late correction cannot leave one campaign
stale.

## Phase 4: Reconciliation

For each current-raw-scope range, compare raw CDRs with campaign aggregate on:

- calls total.
- answered/connected counts.
- technical and business failures.
- unknown results.
- average duration.
- employee count.

Also verify:

```text
SUM(campaign totals for bucket) = existing summary total
SUM(campaign technical failures for bucket) = existing summary calls_failed
```

If unknown/unassigned campaign is allowed, include it explicitly in the sum.
Legacy demo/future summary buckets remain outside current raw validation, as
already documented for P1.2.

## Phase 5: Dashboard/report integration

Add a separate Campaign breakdown section to Reports only after campaign
mapping is verified. It must be additive:

- Existing summary KPIs remain unchanged.
- Existing carrier/error section remains unchanged.
- Campaign detail query failure must not break existing dashboard views.
- Display mapping completeness and unknown campaign counts.
- Do not call campaign status “active traffic” without an activity source.

No campaign-specific anomaly alert is part of P1.3.

## Migration plan

Potential migrations, only after approval:

1. Add campaign identity to the canonical raw schema/contract.
2. Add required indexes for `(start_time, campaign_id)`.
3. Add the campaign aggregate table if read/query requirements justify it.
4. Backfill only rows with deterministic campaign identity.
5. Reconcile before enabling consumer reads.

Never infer historical campaign IDs from `campaign_targets` merely because a
customer appears in a campaign; that relationship is not a call-time event
mapping.

## Regression and integration tests

- Multi-campaign CDRs remain separated by campaign.
- Same `call_id` with changed campaign is rejected as a conflict.
- NULL/missing and invalid campaign policy is enforced.
- Campaign status/date changes do not rewrite historical call assignment.
- Zero calls do not imply inactive campaign.
- One bucket with multiple campaigns reconciles to the existing summary.
- Carrier/error rollups remain unchanged for P1.2 consumers.
- Late CDR updates the correct campaign and bucket.
- Duplicate replay is idempotent.
- Unknown campaign mapping is visible in data-quality metrics.
- Queue coalescing and retry do not double count.
- Legacy P1.1/P1.2 tests remain green.

## Acceptance criteria

P1.3 implementation may be accepted only when:

1. Campaign ID source and persistence are verified for multiple campaigns.
2. Missing/invalid/legacy policy is approved and tested.
3. Campaign metrics match P1.1 formulas exactly.
4. Campaign grain is stable at `(bucket_time, campaign_id)`.
5. Campaign totals reconcile to raw and existing summary within current raw
   scope.
6. Late/replayed CDR behavior is idempotent.
7. Dashboard addition is additive and does not affect ML/threshold behavior.
8. Migration/backfill is tested on clean and representative existing data.

## Final readiness conclusion

P1.3 **planning is complete**, but implementation should not begin until the
raw campaign mapping and unknown/invalid policy are approved. The current
single-campaign demo data is insufficient evidence for a production campaign
dimension or for P1.4 entity-level anomaly detection.
