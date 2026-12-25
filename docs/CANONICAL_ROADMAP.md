# SCC Canonical Roadmap — Scope Audit

Date: 2026-12-17

## Approved objectives

### Objective 1 — Data Diversity & Data Engineering

- reproducible, diverse mock CDR data;
- carrier, canonical error-code and verified campaign dimensions;
- root-cause drill-down;
- complete 1m/5m/15m event-time windows;
- watermarks and late-arriving event correction;
- call-duration and Golden Hour analytics.

### Objective 2 — Adaptive Anomaly Detection & ML

- dynamic thresholds for irregular campaign schedules;
- continue HST offline research;
- synthetic ground-truth evaluation;
- ADWIN concept-drift/model-adaptation evaluation.

### Deferred extension

Read-only Incident Copilot using structured metric queries and RAG, only after
Objectives 1 and 2 are stable. It is not an SCC Chatbot implementation task.

## Classification of existing work

| Workstream | Classification | Reason |
|---|---|---|
| P1.1 canonical metrics and SQL consistency | KEEP / completed | Foundational contract; do not rebuild. |
| P1.2 carrier/error detail rollups | KEEP / finish | Required for dimensions and root-cause drill-down. |
| P1.3 campaign aggregation | FINISH narrowly | Requires verified campaign identity and reproducible multi-campaign data. |
| P1.4 detection hardening | KEEP / finish | Preserve System baseline; supply adaptive detection evidence. |
| P1.5 Bytewax foundation | KEEP / simplify | Use only for event-time shadow validation and late corrections. |
| P1.6 retention | SIMPLIFY | Keep minimum ledger/recovery; no formal retention program. |
| P1.7 shadow validation | KEEP / finish evidence | Do not promote Bytewax as official source. |
| P1.8 data time semantics | FINISH | Required before latency/freshness claims. |
| WS4.0–WS4.5 | KEEP / completed foundation | Use frozen offline evidence; do not rebuild completed phases. |
| HST | KEEP / offline | Continue after synthetic ground-truth evaluation gate. |
| ADWIN | DEFER | Evaluate after dynamic thresholds and synthetic evaluation. |
| Learning Controller/online learning | DEFER | No implementation in current scope. |
| React/Streamlit promotion | CONTROLLED INTEGRATION | Read-only/shadow results may be exposed after persistence and API contracts pass tests; no detector promotion. |
| Incident Copilot/RAG | DEFER | Last extension after primary objectives. |
| Enterprise governance/ownership/PII/SLA/formal retention | DROP | Explicitly outside scope. |
| SCC Chatbot implementation | DROP | Separate repository/project. |

## Roadmap

```text
DDE-1 Reproducible data diversity + time semantics
  → DDE-2 canonical carrier/error/campaign dimensions and drill-down
  → DDE-3 1m/5m/15m windows, watermark and late correction
  → DDE-4 duration + Golden Hour analytics
  → ADM-1 irregular-schedule dynamic thresholds
  → ADM-2 synthetic ground-truth evaluation
  → ADM-3 HST offline continuation
  → ADM-4 ADWIN drift evaluation
  → EXT-1 read-only Incident Copilot/RAG design
```

SQL remains a temporary validation baseline throughout DDE. It must not be
expanded into an unnecessary permanent duplicate aggregation pipeline. Bytewax
remains isolated/shadow-only until a separate decision is approved.

## Updated persistence and integration boundary

Schema, migrations, persistence, read-only APIs and dashboard/TypeScript/React
integration are now allowed when they store and expose tested results. Every
change must include:

1. versioned migration and documented rollback;
2. explicit data contract with grain, keys, status, provenance and revision;
3. tests for insert, idempotency, duplicate/conflict, correction and queries;
4. reconciliation against raw CDR and the SQL baseline;
5. evidence artifact from the migration/runtime test.

This does not authorize replacement of the SQL baseline or P1.4 production
detector. AD-2, ML and HST outputs remain explicitly `SHADOW`/`OFFLINE` until
separate approval. Campaign runtime remains deferred until canonical
`campaign_id` mapping is approved.

## Next integration phase

**Persistent Event and Shadow State Integration**

- persist ACK, duplicate/conflict, late/too-late, revision and processing state;
- persist P1.4, AD-2, `ML_IF_ONLY`, `ML_ENGINE_FULL` and HST shadow outputs;
- expose read-only API/query paths;
- update Streamlit first, with additive TypeScript/React integration only after
  the API contract passes tests;
- keep rollback and SQL reconciliation available throughout.

## Exact next phase: DDE-1

### Deliverables

1. Versioned deterministic fixture generator covering multiple carriers,
   canonical result classes, verified campaign identity, durations and Golden
   Hour/non-Golden-Hour periods.
2. Time-semantics policy for `start_time`, `received_at`, `processed_at` and
   `output_written_at`.
3. Future-event/clock-skew classification without changing event time.
4. Fixed 1m/5m/15m raw-derived comparison fixture.
5. Duration and Golden Hour formulas with tests.
6. Reconciliation artifact against SQL baseline.

### Acceptance criteria

- fixture seed/version reruns deterministically;
- carrier/error/campaign dimensions are present and traceable;
- invalid/conflicting IDs are rejected or classified;
- `start_time` is preserved exactly;
- future-dated events are quality-classified and excluded from latency SLOs;
- the three window grains use half-open event-time bounds;
- duration and Golden Hour metrics have documented formulas;
- raw and SQL counts reconcile with zero unexplained mismatch;
- no schema, migration, Producer business behavior or new processing layer is
  introduced solely for this phase;
- targeted tests and `git diff --check` pass.
