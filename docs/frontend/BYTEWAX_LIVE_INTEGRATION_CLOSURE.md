# Bytewax Live Integration Workstream Closure

Date: 2026-12-16

## Scope

React promotion remains deferred. SQL remains the official historical baseline and fallback. Bytewax remains isolated/shadow-only; no production alerting or official analytics activation occurred.

## Six requested work items

| Work item | Status | Evidence |
|---|---|---|
| Live window finalization and late correction | **Implemented/tested** | `streaming/event_time_aggregator.py`, `streaming/live_stateful_aggregation.py`; provisional/finalized/correction/late classification and revisions are covered by P1.5 tests. |
| Bytewax vs raw CDR and SQL reconciliation | **Implemented at contract level/tested; live runtime pending** | Existing `streaming/reconciliation.py` compares raw-derived observations; existing SQL reconciliation contracts and tests pass. A continuous live runtime reconciliation report still requires an approved Bytewax run and fixed source snapshot. |
| Bytewax output storage and API | **Implemented** | `streaming/shadow_store.py`, `api/shadow_api.py`, analytics sink integration, read-only `/api/v1/shadow/observations`. SQLite/JSONL remains isolated from PostgreSQL official analytics. |
| Bytewax in Live Operations provisional/finalized | **Implemented UI/API path; runtime data pending** | Read-only API exposes shadow observations; React overview displays provisional/finalized/correction counts with SQL official label. Counts remain zero/empty until shadow output is populated. |
| SQL historical baseline/fallback | **Preserved** | SQL API remains official source; shadow API metadata declares `official_baseline: sql`; no SQL behavior or schema changed. |
| Evaluate official source conversion | **Deferred by design** | Requires live reconciliation, sustained observation, approval and a separate promotion decision. |

## Validation

```text
Python syntax checks: PASS
React TypeScript/Vite build: PASS
P1.5 event-time/reconciliation/ledger/watermark tests: 12 passed
PYTHONPATH=. pytest command: PASS
Git diff check: PASS
```

## Runtime boundary

No Bytewax official runtime was started, no production traffic was switched, no PostgreSQL schema was changed, and no alert/Telegram path was enabled. The shadow API is read-only and can be run under the opt-in P1.5 profile.

## Remaining gate

The remaining gate is **live shadow evidence**, not code plumbing: run the isolated Bytewax flow against its dedicated consumer group, persist output, reconcile against the same raw CDR and SQL range, inspect late/correction/finalized counts, and observe stability before considering any official-source decision.
