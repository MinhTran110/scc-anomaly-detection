# P1.5 acceptance evidence

## Final decision — 2026-12-14

**Status: DEFERRED / NO-GO for activation of non-alerting analytics.**

The P1.5 Bytewax implementation is complete and shadow-validated. The
following remain disabled and unchanged:

- production alerts and new Telegram notifications;
- Incident Management integration;
- PostgreSQL sink or schema migration;
- production use of Carrier/Bytewax output;
- the `scc_aggregator_group` consumer group.

The final replay using the rebuilt Bytewax image achieved zero raw metric
mismatches for the 100-CDR source set (`mismatch_count=0`) and confirmed
ledger/replay safety (`100` rows materialized and acknowledged, Redis
pending/lag `0/0`). Realtime controlled runs also demonstrated valid UTC event
time, watermark/finalization, late correction, too-late classification, and
zero negative arrival lag.

Activation is deferred rather than rejected because the remaining gaps are
acceptance-boundary evidence, not a request to change the public metric grain:

1. a clean full-bucket SQL source-set reconciliation is still required;
2. direct comparison against both SQL aggregate and error-detail tables must
   be preserved for that same source set;
3. bounded-state/retention evidence must be completed;
4. historical replay latency must not be used as live latency evidence.

Until a follow-up decision record closes those gates, SQL remains the source
of truth and Bytewax remains shadow-only.

Acceptance is split into two required groups before considering non-alerting
analytics:

1. SQL reconciliation: raw CDR baseline must match 1m/5m/15m System, Carrier,
   Error and Carrier+Error observations with zero unexplained count mismatch.
2. Live telemetry: receive delay and processing/output timestamps must produce
   p50/p95/p99, missing-timestamp and negative-clock reports.

Late correction evidence must separately show:

```text
PROVISIONAL → LATE_CORRECTION/revision → FINALIZED
TOO_LATE_EVENT for events outside allowed lateness
```

The current code/tests provide the raw-baseline reconciliation helper,
controlled late-event fixture and latency report utility. Operational GO is
not implied until a live run produces the corresponding JSON evidence and the
SQL query comparison is zero-mismatch.
