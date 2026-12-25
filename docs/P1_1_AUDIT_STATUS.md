# P1.1 Audit Planning Final Status

## Scope reset and canonical roadmap — 2026-12-17

This repository is now narrowed to two primary objectives and one deferred
extension:

1. **Data Diversity & Data Engineering:** reproducible mock CDR diversity,
   carrier/error/campaign dimensions, root-cause drill-down, 1m/5m/15m
   event-time aggregation, watermarks/late events, duration and Golden Hour
   analytics.
2. **Adaptive Anomaly Detection & ML:** dynamic thresholds for irregular
   campaign schedules, offline HST continuation, synthetic ground-truth
   evaluation and ADWIN concept-drift evaluation.
3. **Deferred extension:** read-only Incident Copilot using structured metric
   queries and RAG, only after objectives 1 and 2 are stable.

SQL remains a temporary validation baseline during this roadmap. It is not a
request to build a permanent duplicate aggregation pipeline. Bytewax remains
isolated/shadow-only and is not an official source. React promotion, enterprise
governance/SLA/retention/PII programs and SCC Chatbot work are outside the
active scope.

### Existing task classification

| Existing work | Classification | Scope decision |
|---|---|---|
| P1.1 canonical metrics/result mapping/aggregate consistency | KEEP / completed | Preserve; do not rebuild. |
| P1.2 carrier/error detail rollups and reconciliation | KEEP / finish | Use for root-cause drill-down and data engineering. No second rollup truth. |
| P1.3 campaign identity/aggregation plan | FINISH narrowly | Finish only with verified campaign identity and reproducible multi-campaign data. |
| P1.4 carrier shadow/detection hardening | KEEP / finish | Preserve System baseline; improve adaptive threshold inputs and localized evidence. |
| P1.5 Bytewax foundation | KEEP / simplify | Keep event-time/replay validation only; no official analytics promotion. |
| P1.6 retention | SIMPLIFY | Keep minimum shadow ledger/recovery only; drop formal retention-program expansion. |
| P1.7 shadow validation | FINISH evidence, then maintain shadow | Fixed replay/lifecycle evidence is useful; official-source conversion is deferred. |
| P1.8 data time semantics | FINISH | Resolve simulator time policy and timestamp instrumentation before latency claims. |
| WS4.0–WS4.5 offline ML foundation/HST comparison | KEEP / completed foundation | Continue only with synthetic ground-truth evaluation; no online HST. |
| ADWIN/Learning Controller | DEFER | Research evaluation after dynamic thresholds and synthetic evaluation stabilize. |
| React/Streamlit migration and D5 promotion | DEFER | Keep staging artifacts; pause promotion while objectives 1–2 stabilize. |
| Incident Copilot/RAG | DEFER | Design only after the two primary objectives are stable. |
| Enterprise governance, ownership, PII program, SLA, formal retention | DROP | Explicitly outside this repository scope. |
| SCC Chatbot implementation | DROP | Belongs in its separate repository; do not mix tasks here. |

### Canonical implementation order

```text
Data diversity/reproducible fixtures
  → canonical CDR/result/campaign contracts
  → 1m/5m/15m event-time windows and late corrections
  → duration and Golden Hour analytics
  → dynamic thresholds for irregular schedules
  → synthetic ground-truth evaluation
  → HST offline continuation and ADWIN research evaluation
  → Incident Copilot/RAG design
```

Completed P1.1–P1.4 and WS4 foundations are inputs to this order, not phases
to rebuild. No application code, schema, migration or runtime configuration
change is authorized by this planning update.

### Exact next implementation phase

**DDE-1 — Reproducible Data Diversity and Time Semantics.** It must first
produce deterministic CDR fixtures covering carrier/error/campaign dimensions,
call duration and Golden Hour behavior, while explicitly recording event time,
receive time, processing time and output time. It must not rewrite `start_time`.

Acceptance criteria:

- repeated fixture runs produce the same seed/version and records;
- multiple carriers, canonical technical/business/unknown result codes and
  verified campaign identities are represented;
- raw CDR contract validation rejects invalid/conflicting records;
- event time remains `start_time` and is never clamped to wall clock;
- future-dated events are classified with a clock-skew/simulation-quality
  status rather than converted into fake latency;
- 1m/5m/15m bucket derivation uses half-open event-time windows;
- duration and Golden Hour metrics have explicit formulas and tests;
- raw-to-aggregate reconciliation has zero unexplained mismatch on the fixed
  fixture;
- SQL is used only as the validation baseline and no new schema/pipeline is
  introduced.

## Completed

- Current-state audit across CDR contract, mapping, producer, writer,
  aggregation, ML, dashboard and reporter.
- Canonical result mapping and technical-failure semantics.
- Canonical metric helper and backward-compatible aliases.
- `call_timeseries_error_detail` schema, migration 004 and local backfill.
- Consumer mapping consolidation in producer, reporter and dashboard.
- Affected-bucket summary/detail rebuild and raw-to-aggregate reconciliation.
- Durable rebuild queue schema and worker helper API.
- Explicit-only full rebuild for maintenance/backfill.
- Ordered migration runner with checksum protection.
- Runtime DDL disabled by default; local bootstrap requires explicit opt-in.
- Runtime query bounding and Docker context optimization.
- Source tests and local database verification.

The migration runner refuses to execute numbered migrations against an
existing database that has no migration history. An operator must explicitly
review that database and run `scripts/migrate.py --baseline-existing` before
normal checksum-validated migration execution.

## Verification results

```text
Source test suite: 26 passed
Local migration 004/005: passed and idempotent
Aggregate reconciliation: 0 summary mismatches
Detail reconciliation: 0 detail mismatches
```

## Not executable without external approval or data

These are not silently marked complete because the repository cannot prove
them without an operational environment or business-labelled incidents:

- Production/staging migration execution and production backfill.
- Production load, failover and long-running soak tests.
- Upstream completeness/watermark validation.
- Threshold precision, recall, false-positive/false-negative and detection
  delay benchmark using ground-truth incidents.
- Business approval to change `CALLBACK_REQUESTED` or `NOT_INTERESTED`
  semantics.
- Final decision to remove `calls_503`/`calls_failed` compatibility aliases.
- Production dual-database consistency or a decision to replace dual-write
  with one canonical database plus replication.

## Production readiness conclusion

P1.1 implementation and local validation are complete. The system is not
declared production-ready until the external validation items above are run
and approved. No threshold, raw historical value or production schema was
changed automatically by this work.
