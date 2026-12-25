# D5 Controlled Promotion Runbook

## Status

**Prepared only. Not executed.**

This runbook is for a future approved deployment window. It does not authorize traffic switching, Streamlit restart, production frontend replacement, alerting activation, or any change to Producer, Redis ingestion, PostgreSQL schema, SQL aggregation, Bytewax, HST, ADWIN, Telegram, or anomaly-detection behavior.

## 1. Promotion objective

Promote the PostgreSQL-backed React frontend in a reversible manner while retaining the existing Streamlit dashboard as fallback.

Target architecture:

```text
User traffic
    → approved frontend route / reverse proxy
    → React frontend
    → read-only backend API
    → PostgreSQL canonical dashboard source

Fallback route
    → existing Streamlit dashboard :8501
```

The promotion changes the presentation route only. SQL Aggregation remains the official baseline. `calls_stream` remains the canonical raw CDR source; `call_timeseries` remains the official 15-minute aggregate.

## 2. Required deployment window and approvals

Do not begin without a recorded deployment window containing:

```text
window_start / window_end
change owner
technical approver
business/dashboard owner
database owner or delegate
rollback owner
communications channel
incident escalation contact
```

Required approvals:

- D1–D4 gate report reviewed and accepted.
- API/authentication and raw-data access policy approved.
- PII/least-privilege review completed where raw CDR fields are exposed.
- Business owner accepts metric definitions and PostgreSQL canonical-source decision.
- Rollback path tested in staging.
- No active incident or data-quality condition that makes comparison ambiguous.
- Approval to retain Streamlit fallback during the observation period.

Approval record must reference the exact image tags/digests, frontend build artifact, API version, configuration revision and rollback target.

## 3. Pre-checks

Run all checks before the window begins. Save outputs under a new timestamped evidence directory.

### 3.1 Runtime and source identity

```bash
docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}'
docker inspect scc_dashboard --format '{{.Image}}'
docker inspect scc_dashboard_staging --format '{{.Image}}'
docker inspect scc_read_only_api --format '{{.Image}}'
sha256sum shared_dashboard_queries.py api/read_only_api.py
```

Confirm:

- active Streamlit `8501` is healthy;
- staging evidence uses the approved PostgreSQL-only mode;
- React artifact and API image are the approved versions;
- no unapproved source changes are present;
- existing PostgreSQL and Redis containers are the intended runtime targets.

### 3.2 Health and connectivity

```bash
curl --fail http://<frontend-route>/
curl --fail http://<api-route>/api/v1/health
curl --fail http://localhost:8501/
```

Expected:

- frontend returns HTTP 200;
- API reports PostgreSQL healthy and Redis healthy;
- Streamlit fallback returns HTTP 200;
- no database credentials appear in browser configuration or response bodies.

### 3.3 Data and freshness

Record:

- latest raw `start_time`;
- latest `call_timeseries.bucket_time`;
- latest error-detail bucket;
- current row counts;
- current API generated timestamp;
- timezone convention and selected validation range.

Do not call aggregate freshness ingestion lag. A true ingestion lag requires an ingestion/received timestamp, which is not currently verified for `calls_stream`.

### 3.4 Fixed-range parity

Run the approved fixed-range parity suite against both React/API and staging Streamlit. Verify:

- total calls;
- connected/successful calls where supported;
- technical failures;
- success/error rates;
- average duration;
- 15-minute bucket boundaries;
- observed zero, missing and imputed states;
- carrier totals/rates;
- error-code/carrier breakdown;
- campaign metrics where supported;
- date-range and filter behavior;
- empty, partial and error states.

Expected result: zero unexplained differences. Formatting differences must be documented, not silently tolerated.

### 3.5 Safety checks

Confirm:

- no production alerting or Telegram action is part of the deployment;
- Bytewax remains shadow-only;
- HST remains offline-only;
- no schema migration is pending as part of this change;
- no Producer or Redis configuration change is included;
- Streamlit fallback route is reachable from the same operator environment;
- rollback commands have been reviewed and are executable by the rollback owner.

## 4. Deployment sequence

The change owner announces the start of the approved window and records the pre-check evidence directory.

### Step 1 — Freeze the release inputs

Record immutable references for:

```text
React build artifact/hash
API image/tag/digest
frontend configuration revision
reverse-proxy configuration revision
shared query module checksum
```

Do not rebuild during the switch unless the change owner and approver explicitly stop and re-approve the release.

### Step 2 — Verify fallback immediately before switch

Open the existing Streamlit route and verify a representative dashboard page, health indicator and one known metric. Save a screenshot or HTTP evidence.

### Step 3 — Deploy/promote React route

Deploy the approved React artifact and API version through the approved route mechanism. Keep the Streamlit route available. Change only the intended frontend route mapping.

Do not:

- alter database schema;
- restart Producer, Redis or PostgreSQL;
- enable alert delivery;
- make frontend requests directly to PostgreSQL or Redis;
- change SQL aggregation or event-time semantics.

### Step 4 — Canary verification

Send a limited, approved operator cohort or route fraction to React. Verify health, API responses, browser console/network errors, latency and fixed-range values before expanding traffic.

### Step 5 — Expand gradually

Increase traffic only after the canary passes. Keep a timestamped record of each increment and observation result. Do not remove Streamlit fallback during this window.

## 5. Rollback triggers

Rollback immediately, or pause expansion and obtain approver direction, if any of the following occurs:

- React/API cannot load or health becomes unavailable.
- PostgreSQL or Redis health degrades due to the change.
- Any unexplained KPI, rate, bucket, carrier or error-detail mismatch appears.
- Missing/imputed/zero semantics are lost or rendered incorrectly.
- API returns unauthorized raw data or exposes credentials/PII.
- Error rate, latency or request volume exceeds the approved threshold.
- Browser errors prevent diagnosis or drill-down.
- API query load threatens the existing database workload.
- Streamlit fallback becomes unavailable.
- Any unrelated Producer, Redis, SQL aggregation or detection behavior changes.
- The deployment window expires or an approver withdraws approval.

Never wait for full traffic if a rollback trigger is met.

## 6. Rollback sequence

1. Announce rollback and record the trigger, timestamp and evidence.
2. Route traffic back to the verified Streamlit fallback.
3. Stop accepting new React traffic; preserve logs and API evidence.
4. Keep PostgreSQL, Redis, Producer and SQL aggregation running unless independently unhealthy.
5. Confirm Streamlit HTTP health and representative KPI output.
6. Confirm API/React are no longer on the user-facing route.
7. Preserve the release artifact, configuration diff and request/error logs.
8. Notify approvers and open a follow-up investigation before retrying.

Rollback must not delete `stream_buffer.csv`, drop data, revert database rows, or run an unapproved migration.

## 7. Post-checks after successful promotion

Perform at the canary, expanded and end-of-window checkpoints:

### Availability

- React route HTTP/browser health.
- API health and error rates.
- Streamlit fallback still reachable.
- No unexpected port or container conflict.

### Data correctness

- Fixed-range KPI parity.
- 15-minute event-time bucket parity.
- Carrier/error/campaign filter parity.
- Data-quality state parity.
- SQL official-source metadata visible.

### Freshness

- latest raw event time;
- latest aggregate bucket;
- latest API generated time;
- stale/finalization metadata;
- explicit note that aggregate freshness is not ingestion lag.

### Security and operations

- no database credentials in browser/network payloads;
- raw CDR fields are access-controlled and minimized;
- API request IDs and errors are traceable;
- no alert/Telegram side effect occurred;
- database and Redis load remain within approved limits.

## 8. Completion criteria

D5 can be marked **PASS** only when:

- the approved window and approvals are recorded;
- the exact release inputs are recorded;
- canary and gradual rollout checks pass;
- fixed-range parity has no unexplained differences;
- Streamlit fallback remains available;
- rollback was not required, or rollback completed successfully;
- D6 post-check evidence is stored;
- change owner, technical approver and business owner sign off.

If the route is not switched, D5 remains **NOT STARTED**, even if staging is healthy.

## 9. Current repository status

As of this runbook creation:

```text
D1: PASS
D2: PASS
D3: PASS for staging runtime/source
D4: PASS for verified data contract; full visual parity not claimed
D5: NOT STARTED — no approved deployment window
D6: PASS for staging verification
```

The current active Streamlit route at `8501` remains unchanged. Staging is available at `8502`; React is available at `5173`.
