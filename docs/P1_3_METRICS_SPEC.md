# P1.3 Campaign Metrics Specification

## Contract status

This is a planning specification, not an implementation. It preserves P1.1
and P1.2 metric definitions and does not authorize a schema change yet.

## Proposed grain

The proposed campaign summary grain is:

```text
bucket_time + campaign_id
```

where `bucket_time` is the existing 15-minute event-time bucket derived from
`start_time`. `campaign_id` must be the persisted campaign identity for the
same CDR. It must not be inferred from campaign status or customer targets.

The existing `call_timeseries` grain remains:

```text
bucket_time
```

It must not be changed to include campaign because that would break P1.1 ML,
dashboard and anomaly consumers.

## Required source contract

Before campaign metrics can be computed, each new raw CDR must have one of:

```text
campaign_id = valid existing campaign
campaign_id = explicit UNKNOWN/unassigned state
```

The representation and nullability require an implementation decision. A
missing value must not be silently assigned to campaign `1`.

Legacy rows without campaign identity must be reported separately as
`UNKNOWN_CAMPAIGN` or excluded under an approved policy. They must not be
retroactively assigned from `campaign_targets` without a deterministic
call-to-campaign relationship.

## Metrics

For valid CDRs in one `(bucket_time, campaign_id)` group, reuse P1.1:

```text
calls_total          = count of valid CDRs
calls_answered       = count(result_code = ANSWERED)
calls_connected      = count(result_code in CONNECTED_RESULTS)
technical_failures   = count(result_code in TECHNICAL_FAILURE_RESULTS)
business_failures    = count(result_code in BUSINESS_FAILURE_RESULTS)
unknown_results      = count(unknown non-empty result codes)
avg_duration         = mean of valid duration values
```

Aliases remain unchanged:

```text
calls_failed = technical_failures
calls_503    = compatibility alias only
```

Rates are derived only when the denominator is non-zero:

```text
connection_rate        = calls_connected / calls_total
answer_rate            = calls_answered / calls_total
technical_failure_rate = technical_failures / calls_total
business_failure_rate  = business_failures / calls_total
unknown_result_rate    = unknown_results / calls_total
```

Zero denominator is unavailable (`NULL`/`N/A` at semantic level), not an
observed zero rate. P1.1 threshold and anomaly behavior is unchanged.

## Campaign lifecycle semantics

Campaign configuration fields may be displayed alongside metrics:

```text
campaigns.status
campaigns.start_date
campaigns.end_date
```

They must not be used to manufacture calls or infer that zero observed calls
means inactive. P1.3 should expose separate concepts:

- `configured_status`: status from the campaign table.
- `within_configured_dates`: date-window check.
- `observed_calls`: calls actually present in the raw/aggregate source.
- `coverage_status`: whether the raw source is complete enough to interpret
  zero traffic.

An activity flag requires a verified scheduler or campaign-run source and is
out of scope until then.

## Combination with carrier/error detail

P1.2 detail grain is:

```text
bucket_time + carrier + error_code
```

It has no campaign key and cannot be safely split by campaign. P1.3 must not
claim campaign/carrier/error detail from this table alone.

After campaign identity is persisted, the full future detail grain may be:

```text
bucket_time + campaign_id + carrier + error_code
```

This is a potential new contract, not an immediate schema decision. Existing
P1.2 detail remains unchanged and continues to serve system/carrier/error
rollups.

## Unknown and invalid campaign policy

Recommended policy for new data:

- Valid ID: aggregate under that campaign.
- NULL/missing: aggregate under an explicit unknown/unassigned bucket only if
  business accepts that reporting category.
- Invalid ID: reject the CDR or route it to a data-quality/dead-letter path;
  do not silently map it to a valid campaign.
- Legacy raw rows: keep their unknown status; do not infer from customer,
  employee or target membership.

The exact representation (`NULL`, sentinel, status column or quarantine)
requires approval before implementation.

## Data quality metrics

P1.3 should expose, separately from campaign performance metrics:

```text
campaign_mapping_missing_count
campaign_mapping_invalid_count
campaign_unknown_rate
```

These metrics describe mapping completeness and must not be counted as
technical failures or business failures.

## P1.4 dependencies

P1.4 entity-level anomaly detection needs:

- Stable campaign identity.
- Stable bucket semantics.
- Enough campaign volume for a meaningful sample.
- Mapping completeness and unknown-rate visibility.
- Campaign-specific historical baseline.
- A policy for late CDRs and reopened buckets.
- A decision on whether campaign/carrier/error is used for explanation only or
  as a model feature.

P1.4 must not start carrier/campaign anomaly training from the current
single-campaign demo data.
