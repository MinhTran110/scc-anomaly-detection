# Frontend Audit

## Scope

This audit is based on repository inspection. **VERIFIED** means supported by repository source. **UNKNOWN** and **REQUIRES VERIFICATION** identify information not established by source inspection or not safe to infer. This task does not implement the replacement frontend or change backend behavior.

## Current frontend

| Finding | Evidence | Responsibility | Migration consideration |
|---|---|---|---|
| Streamlit entry point | `anomaly_detection_python/dashboard_monitor.py`, `Dockerfile`, `docker-compose.yml` | Presentation plus orchestration | Keep as fallback until parity acceptance. |
| Main navigation | `dashboard_monitor.py:1874-1936` | Presentation/session routing | Current sections: Live Operations, Incidents, Analytics, Reports, System Health. |
| Refresh | `dashboard_monitor.py:1919-1920` | Presentation/runtime behavior | `streamlit-autorefresh` is used every 30 seconds for live operations. This is not an API realtime contract. |
| Theme | `dashboard_monitor.py` CSS/theme block | Presentation | Extract into design tokens. |
| React preview | `frontend/` | Presentation prototype | Uses demo data and has no backend API adapter; it is not parity or production-ready. |

## Existing page and component inventory

### Live Operations

`render_live_monitoring_fragment()` and the main rendering block provide date/live-follow selection, four KPI cards, 15-minute Plotly traffic and error-rate charts, dynamic threshold/baseline-related traces, carrier/error breakdowns, campaign breakdowns, raw/filtered tables and downloads.

Verified controls/components include `st.metric`, `st.plotly_chart`, `st.dataframe`, `st.date_input`, `st.selectbox`, `st.radio`, and `st.download_button`.

### Incidents and diagnosis

`render_incident_queue_only`, `render_incident_workspace_only`, `render_incident_investigation`, and legacy variants provide error/carrier/status/priority/assignment filters, candidate/incident tables, Trace/Logs/Evidence tabs, metric snapshots, bounded raw-call inspection, CSV download, a Plotly component map and a trace timeline.

The source also states that some state is held in Streamlit session state and that durable incident event/evidence persistence is not complete in legacy paths. A React UI must not imply durable workflow support unless the active API and runtime schema verify it.

### Analytics, Reports, System Health

The dashboard contains Plotly views and tables for 24-hour trends, multi-day comparisons, quality, funnel/history, carrier score matrices, error distributions and synchronization/reconciliation summaries. Exact runtime reachability of every conditional block requires a representative-data run and is therefore **REQUIRES VERIFICATION**.

`get_system_telemetry()` exposes database counts/status and Redis-oriented status text. This is dashboard-derived telemetry, not a verified standalone health API. Bytewax remains isolated/shadow-only.

## Business logic and data access

| File | Responsibility | Layer | Migration consideration |
|---|---|---|---|
| `anomaly_detection_python/dashboard_data.py` | Bounded PostgreSQL queries for raw calls and carrier/error/campaign rollups | Data access | Preserve query semantics behind a read-only API. |
| `anomaly_detection_python/db_writer.py` | PostgreSQL connection/retry/write, aggregate rebuild and reconciliation | Data access + processing | Must remain outside the browser and frontend package. |
| `canonical_metrics.py` | Canonical counts/rates | Domain logic | Backend remains source of truth. |
| `result_mapping.py` | Result-code classifications | Domain logic | Do not duplicate mappings in TypeScript. |
| `daily_reporter.py` | Statistical detection, thresholds and reporting | Detection logic | Return evidence/provenance through API; do not recompute in UI. |
| `entity_detection.py`, `p1_4_hardening.py` | System/carrier detection lifecycle and quality gates | Detection logic | Expose only verified read models. |
| `p1_4_repository.py` | Incident/evidence/review persistence interface | Data access/domain boundary | Verify active persistence and applied migrations before exposing mutations. |
| `dashboard_monitor.py` | Rendering, filtering, transformations and orchestration | Mixed layer | Split at an API boundary incrementally. |

## API and deployment findings

No FastAPI, Flask, backend-for-frontend route, or frontend HTTP API was found in the inspected repository. Streamlit directly uses Python helpers, PostgreSQL, Redis-oriented state and local CSV/JSON fallback data. React must not connect directly to PostgreSQL or Redis.

`docker-compose.yml` verifies Redis host port `6380`, PostgreSQL host port `5433`, Streamlit `8501`, Grafana `3000`, and an opt-in Bytewax profile. No production React container or reverse-proxy route is configured. `Dockerfile` runs Streamlit on `8501`.

Python dependencies are pinned in `requirements.txt`; `frontend/package.json` currently contains React/Vite/Lucide and React type packages. Tailwind, shadcn/ui, ECharts, React Flow, TanStack Table/Query, React Router and Zustand are not currently installed.

## Tests and gaps

The repository contains extensive Python tests for contracts, aggregation, detection, persistence/recovery and Bytewax shadow behavior. No React test runner is configured; frontend currently has a Vite build script only.

- Active production API/authentication contract: **UNKNOWN**.
- Runtime authorization and PII policy for raw CDR: **REQUIRES VERIFICATION**.
- Applied migration state in the active runtime: **REQUIRES VERIFICATION**.
- Durable incident review behavior versus session-only behavior: **REQUIRES VERIFICATION**.
- SSE/WebSocket capability: **UNKNOWN**; verified current mechanism is Streamlit polling.
- Trusted ground truth and production alert authorization: unavailable/not authorized by project boundary.
