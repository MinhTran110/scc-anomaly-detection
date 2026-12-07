# P1.3 Current-State Audit

## Audit scope

This audit was read-only. No source, database or dashboard code was changed and
no migration was executed. P1.1/P1.2 behavior remains the baseline.

## Verified source and schema facts

### Business campaign model

`timeseries.sql` defines:

- `campaigns(campaign_id, status, start_date, end_date, ...)`.
- `campaign_targets(campaign_id, customer_id, status, ...)`.
- `calls(..., customer_id, campaign_id, ...)`.

`calls.campaign_id` is nullable and references `campaigns(campaign_id)` with
`ON DELETE SET NULL`.

### Operational raw model

`calls_stream` currently contains:

```text
call_id, start_time, end_time, duration,
result_code, carrier, employee_id
```

It does **not** contain `campaign_id` or `customer_id`. Therefore the current
canonical operational raw source for P1.1/P1.2 cannot directly produce a
campaign aggregate.

### Producer and writer behavior

`producer.py` creates records with `campaign_id = 1` and `customer_id`, but
`db_writer.py` inserts only the canonical raw fields into `calls_stream`.
When the optional business `calls` table exists, the writer currently inserts
`campaign_id = 1` and derives a customer from the configured target list.

This means campaign information is present in the producer payload and
business-table write path, but it is not persisted in `calls_stream`, the raw
source used by current aggregation/recovery.

### Local database observations

Read-only inspection of the configured local database found:

```text
campaigns rows:       1
campaign id/status:   1 / running
campaign dates:       2026-10-01 through 2026-12-31
calls rows:           343,452
calls campaign_id:    343,452 non-NULL
calls_stream rows:    343,452
campaign-target join: 343,452 matching rows
```

This verifies the current demo dataset is effectively single-campaign and
does not prove that a multi-campaign production mapping is preserved through
the operational pipeline. It also does not prove that every historical raw
row was originally produced with a reliable campaign assignment.

## Campaign mapping status

| Question | Finding | Status |
|---|---|---|
| Does `campaigns` exist? | Yes | Verified |
| Does `calls` carry `campaign_id`? | Yes, nullable | Verified |
| Does `calls_stream` carry `campaign_id`? | No | Verified gap |
| Does producer payload carry campaign? | Yes, currently hardcoded to `1` | Verified, not sufficient |
| Does writer persist campaign into raw stream? | No | Verified gap |
| Is multi-campaign mapping tested? | No | Missing |
| Are NULL/invalid raw campaign values observable? | Not in current raw schema | Cannot verify |

## Campaign lifecycle audit

The campaign table has `draft`, `running`, `paused`, `completed` and
`canceled` status values in its check constraint, plus `start_date` and
optional `end_date`.

These fields can describe configured lifecycle state, but current metrics
must not infer inactivity from zero calls. A campaign can be active with no
calls because of scheduling, targeting, queue state or ingestion delay.

Recommended activity interpretation for a future campaign aggregate:

- Configuration activity: status and date window from `campaigns`.
- Observed traffic: calls actually persisted for the campaign and bucket.
- No-call bucket: observed zero, unknown coverage, or not scheduled must be
  distinguished; they are not interchangeable.

No scheduler/run-history table or campaign activity event source was verified.
Therefore P1.3 cannot define a reliable “campaign active at bucket” flag yet.

## Current dashboard/ML impact

The dashboard currently reads raw/summary operational data and has no verified
campaign field in its operational DataFrame contract. ML pipeline inputs are
based on `call_timeseries` and do not include campaign grain. Adding campaign
rows to the existing summary table would change its one-row-per-bucket
contract and is not safe.

## Main audit finding

Campaign data exists in the business schema and demo producer payload, but the
canonical raw aggregation path drops it. Campaign-level aggregation cannot be
implemented correctly from `calls_stream` until campaign identity is persisted
through the raw contract or a separately verified immutable event mapping is
provided.

The current single campaign and full `calls` mapping are demo evidence only;
they are not sufficient to invent a production campaign dimension in the raw
stream.

## P1.3 blockers

1. Decide whether `calls_stream` is extended with a nullable/required
   `campaign_id` for new CDRs.
2. Define behavior for legacy rows with no campaign identity.
3. Define invalid/unknown campaign policy.
4. Define whether campaign metrics use raw `calls_stream` or business `calls`
   as their canonical source.
5. Verify multi-campaign producer/upstream mapping.
6. Define campaign activity semantics separately from observed call volume.
