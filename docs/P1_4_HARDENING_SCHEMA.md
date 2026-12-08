# P1.4 hardening schema

The existing `incidents` table is a legacy/demo operational model and is not
changed. The H1/H2 contract is additive:

* `detection_incidents` stores the review identity. `incident_key` is unique;
  `UNREVIEWED` is explicit and is never interpreted as false positive.
* `detection_evidence` stores a reproducible metric/error snapshot. It may
  link a candidate to an incident and uses `source_reference` instead of
  requiring tracing.
* `detection_reviews` is append-only review history. Its idempotency key
  makes repeated submissions safe.
* `detection_shadow_state`, `detection_shadow_alerts` and
  `detection_latency_samples` are H3-H5 shadow-only persistence contracts.

Candidate identity means one evaluation of an entity/metric/bucket/version.
Incident identity means a reviewed operational condition that may group many
candidates. A candidate therefore never automatically becomes an incident.

Migration `007` creates H1/H2 tables; `008` creates H3-H5 tables. They have
not been executed and no historical data is backfilled. Approved rollback is
reverse-order table removal after backup: `008`, then `007`; existing tables
are not removed.
