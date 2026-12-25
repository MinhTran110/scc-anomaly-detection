# D1-D6 Dashboard Source Migration Gate Report

Date: 2026-12-16

## Gate status

| Gate | Status | Evidence |
|---|---|---|
| D1 Preparation | PASS | Runtime/image/worktree/config/checksum audit in `p1_6_evidence/dashboard-source-unification-20261216-01/`. |
| D2 Controlled rebuild | PASS | Image `scc_dashboard_staging:source-unification-20261216-01` built from the canonical worktree. |
| D3 Staging validation | PASS for runtime/source; PASS for fixed SQL/API contract | Staging runs on `8502` with `DASHBOARD_DATA_SOURCE=postgres`; HTTP 200; fixed snapshot matches SQL/API. |
| D4 Runtime parity | PASS for verified data contract; NOT full visual parity | Summary/carrier/error/time-series values match SQL/API. Browser visual/chart/filter parity requires an approved scripted UI test suite and is not claimed here. |
| D5 Controlled promotion | NOT STARTED | No traffic switch; active Streamlit `8501` remains unchanged. |
| D6 Post-deployment verification | PASS for staging | Staging health, source mode, fixed-range values and freshness metadata verified. No production deployment occurred. |

## Fixed validation scope

```text
start:      2026-11-27T00:00:00
end:        2026-11-27T14:30:00
event time: start_time
grain:      15-minute
source:     PostgreSQL / SQL official baseline
```

Verified values:

```text
calls_total:          9,605
technical_failures:     788
carrier rows:             3
error detail rows:        15
time-series rows:         26
latest event:  2026-11-27T14:29:45
latest aggregate:2026-11-27T14:15:00
```

## Runtime state

```text
Active Streamlit:  http://localhost:8501  (unchanged)
Staging Streamlit: http://localhost:8502  (PostgreSQL-only)
React:             http://localhost:5173
Read-only API:     internal port 8001 via React /api proxy
PostgreSQL:        host port 5433
Redis:             host port 6380
```

D6 artifact: `p1_6_evidence/dashboard-source-unification-20261216-01/d6_post_deployment_verification.json`.

## Promotion decision

D5 was intentionally not performed. There is no approved traffic switch, rollback window, authentication/access review, or owner sign-off recorded in this task. The active Streamlit service remains the fallback and current operational route. Staging is ready for review and controlled promotion planning.
