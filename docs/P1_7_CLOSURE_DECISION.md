# P1.7 Bytewax Shadow Validation Closure Decision

## Scope reset — 2026-12-17

P1.7 is retained as a completed shadow validation foundation for the Data
Diversity & Data Engineering objective. It is not an active source-promotion
plan. Future work is limited to fixing/validating time semantics and using the
minimum replay/recovery evidence required by the 1m/5m/15m event-time and
late-event objectives.

Date: 2026-12-16

## Decision

**P1.7 shadow validation is closed with limitations.** Bytewax is not promoted to the official analytics source. SQL/PostgreSQL remains the official historical baseline and fallback.

## Gate results

| Gate | Result | Evidence |
|---|---|---|
| P1.7.0 Preflight | PASS | `p1_7_evidence/preflight-20261216-01/` |
| P1.7.1 Isolated startup/input/output | PASS | Live runtime outputs in `p1_7_evidence/runtime-20261216-02/` and fixed replay output in `p1_7_evidence/fixed-replay-20261216-01/` |
| P1.7.2 Finalization/sustained observation | PASS with limitation | Live output contains provisional, late-correction and finalized observations; future-dated event-time limits latency interpretation. |
| P1.7.3 Raw/SQL reconciliation | PASS for fixed replay | 669 raw CDRs → SQL aggregate 669/418/10 → Bytewax finalized 669/418/10. |
| P1.7.4 Fault/recovery | PASS at deterministic/isolated level | 14 targeted tests passed; replay/ledger/retention/fault tests included. |
| P1.7.5 Isolation review | PASS | Fixed replay used a separate Redis stream/group; SQL snapshot remained readable and no Bytewax PostgreSQL writes exist in the flow. |
| P1.7.6 Closure decision | CLOSED WITH LIMITATIONS | This document. |

## Fixed-range reconciliation

The original live mismatch was caused by starting with `START_ID=$` after part of the SQL range already existed. A separate fixed replay stream was populated from the complete SQL raw range:

```text
stream:       p1_7_fixture_20261216_01
raw CDRs:     669
sentinel:     1 event to advance watermark
group:        bytewax_p1_7_fixed_replay_01
entries read: 670
pending:      0
lag:          0
```

For `2027-01-13 15:15–15:30 UTC`:

```text
SQL/raw:      669 calls, 418 connected, 10 technical failures
Bytewax:      669 calls, 418 connected, 10 technical failures
Result:       PASS
```

Replay lifecycle output:

```text
PROVISIONAL:       12,018
LATE_CORRECTION:    3,939
FINALIZED:             75
```

## Isolation review

- SQL remains the official baseline.
- Bytewax flow has no PostgreSQL writer and no alert/Telegram path.
- Fixed-range replay used a separate Redis stream, not `scc_call_stream`.
- `scc_call_stream` official consumer groups were not reused for fixed replay.
- PostgreSQL schema/migrations were not changed.
- Producer, Streamlit active route and React promotion were not changed by closure.

The official stream has historical consumer groups with lag/pending from earlier runs. Those groups are not treated as P1.7 fixed-replay evidence and are not cleared or deleted by this closure.

## Limitations and follow-up

1. Runtime producer data contains future-dated `start_time` values relative to processing time. Negative arrival-lag values must not be interpreted as real ingestion latency or freshness.
2. Live run coverage started at a moving `$` boundary; fixed replay is the accepted parity evidence. A long-lived production-like sustained observation remains a separate operational exercise.
3. Bytewax remains shadow-only. This closure does not authorize source conversion, production alerting, HST online scoring, ADWIN, learning control, or React promotion.
4. Any future official-source decision requires a new approval, runtime provenance review, sustained real-world observation and rollback plan.

## Validation summary

```text
Targeted P1.5/P1.6/P1.7 tests: 14 passed
Fixed replay reconciliation:    PASS
Finalization lifecycle:          PASS
ACK/ledger fixed replay:         PASS (pending=0, lag=0)
SQL official path:               preserved
git diff --check:                PASS
```
