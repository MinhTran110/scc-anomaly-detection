# Dashboard Data Source Unification Closure Report

Date: 2026-12-16

## Decision

PostgreSQL is the canonical dashboard source. `public.calls_stream` is the canonical raw CDR source; `public.call_timeseries` is the official 15-minute system aggregate; `public.call_timeseries_error_detail` is the technical error detail source; campaign detail is `public.call_timeseries_campaign` where available. `stream_buffer.csv` is retained as a legacy producer/dashboard buffer and diagnostic artifact, not the canonical dashboard source.

## Implemented

- Added `shared_dashboard_queries.py` for read-only SQL semantics, technical failure definitions, half-open time ranges, normalization and campaign/error/carrier/time-series query definitions.
- Updated `api/read_only_api.py` to use the shared query module.
- Added `scripts/reconcile_dashboard_sources.py`, a read-only `call_id` reconciliation tool.
- Added the read-only API service definition to `docker-compose.yml` and mounted the shared query module.
- Recreated only the API adapter container with the shared module mounted. Streamlit, PostgreSQL and Redis were not restarted or modified.

## Snapshot reconciliation

Scope: `2026-11-27 00:00:00` inclusive to `2026-11-27 14:30:00` exclusive; `call_id` identity; `start_time` event time.

- CSV rows: 6,308
- PostgreSQL rows: 9,605
- Matching IDs: 6,308
- CSV-only IDs: 0
- PostgreSQL-only IDs: 3,297
- Duplicate CSV IDs: 0
- Duplicate PostgreSQL IDs: 0
- Payload differences among matching IDs: 138
- Differing fields: `start_time` 138, `end_time` 137, `duration` 135, `result_code` 88, `carrier` 76

Artifact: `p1_6_evidence/dashboard-source-reconciliation-20261216-01/source_reconciliation.json`.

This proves the difference is not duplicate IDs and is not safe to describe only as stale CSV. All CSV IDs exist in PostgreSQL for this range, PostgreSQL has 3,297 additional IDs, and 138 matching IDs have payload differences.

## SQL/API validation

The fixed-range SQL/API validation matched:

- total calls: 9,605;
- technical failures: 788;
- average duration: 65.07;
- carrier rows and rates;
- all 15 error-code/carrier detail rows;
- 26 15-minute aggregate rows;
- `is_imputed` values for the checked range.

React reaches the API through Vite `/api` proxy on port `5173`; the API health endpoint reports PostgreSQL and Redis healthy. React does not connect directly to either datastore.

## Runtime provenance

The active Streamlit container uses image digest `sha256:4a859192defc2ad1ebe45fdd78d3169e9375fda22eb19f457cb5d893e9eb96b8` and mounts:

```text
/home/admin/scc-outbound-timeseries/scc-outbound-timeseries/anomaly_detection_python
```

The inspected host worktree is:

```text
/home/admin/scc-outbound-timeseries/scc-anomaly-detection-git
```

Host/container checksums differ for `dashboard_data.py` and `dashboard_monitor.py`; `producer.py` matched. The active container therefore is not source-aligned with the current host worktree. The current Streamlit container was not restarted.

## Not closed

- Active Streamlit still prioritizes `stream_buffer.csv`; full active UI parity is therefore not closed.
- Streamlit runtime source version alignment requires a controlled rebuild/rollout, not an in-place restart in this task.
- The host Compose project has fixed container names and the existing stack is managed from another project path; `docker compose up read_only_api` cannot safely recreate the running base services. The API was validated in an isolated container instead.
- Authentication, raw CDR authorization/PII policy, production API governance and reverse-proxy deployment remain unresolved.

## Rollout recommendation

Build a versioned image from the intended canonical worktree, deploy it in a separate staging project, verify that Streamlit and React both use PostgreSQL/shared query semantics, run the fixed-range parity suite, then perform an approved reversible switch. Retain the CSV file and current Streamlit route as fallback until that acceptance completes.

## Boundary confirmation

No schema/migration, Producer, Redis ingestion, SQL aggregation behavior, Bytewax official path, HST online scoring, ADWIN, learning controller, production alerting or Telegram behavior was changed.

## Controlled staging command

The isolated staging runtime is started with:

```bash
scripts/run_streamlit_staging.sh
```

It uses `DASHBOARD_DATA_SOURCE=postgres`, host ports for the already-running PostgreSQL/Redis services, and binds only to `127.0.0.1:8502`. It does not restart `scc_dashboard:8501`.
