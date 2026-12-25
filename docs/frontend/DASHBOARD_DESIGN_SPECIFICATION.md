# SCC Operational Dashboard Design Specification

## 1. Scope and source boundaries

This specification defines the dashboard for the React replacement of the current Streamlit NOC view. It is based on verified repository behavior and explicitly marks unavailable capabilities. It does not change SQL aggregation, event-time semantics, database schema, producer behavior, Redis ingestion, Bytewax, HST or production alerting.

**Official source:** SQL aggregation, primarily `call_timeseries`, with `call_timeseries_error_detail` and `call_timeseries_campaign` for additive detail. Event time is CDR `start_time`; SQL buckets are 15 minutes.

**Supporting sources:** bounded `calls_stream` queries for diagnosis and reconciliation, only when authorized. Bytewax is shadow-only. HST is offline-only. Candidates and observations are not confirmed incidents.

## 2. Page hierarchy

### Global header

The header contains the title `SCC Outbound Operations`, a short description, selected time range, timezone label, last successful API refresh, freshness/source badge when returned by the API, and a manual refresh control. Global filters are date/time range, carrier and campaign only when the endpoint supports them. Error-code filtering belongs to the error/diagnosis view unless the summary endpoint accepts it.

### Operational summary

| KPI | Formula | Unit/grain | Source |
|---|---|---|---|
| Total calls | `SUM(calls_total)` | calls / selected range; 15-minute source buckets | `call_timeseries` |
| Successful/connected calls | `SUM(calls_connected)` where available | calls / selected range | `call_timeseries` or canonical aggregate response |
| Failed calls | `SUM(calls_failed)` | calls / selected range | `call_timeseries` |
| Success rate | connected ÷ total × 100 | percentage / selected range | same response; null when denominator is zero |
| Error rate | failed ÷ total × 100 | percentage / selected range | same response; null when denominator is zero |
| Average duration | weighted/source aggregate value; no client invention | duration units returned by backend | `call_timeseries`/API |

The API must return formula/source metadata or the UI must show an “unavailable” state. It must not fabricate successful calls or rates from unrelated fields.

### Main monitoring area

1. **Call volume:** line/area chart at 15-minute bucket grain; gaps remain gaps.
2. **Success/error trend:** line chart using API-provided rates and explicit null/quality markers.
3. **Duration:** histogram/box plot only when a bounded distribution or suitable aggregate is available; a single average is not a distribution.
4. **Error distribution:** ranked horizontal bar chart from `call_timeseries_error_detail`.
5. **Carrier comparison:** horizontal bars or comparison table from carrier observations; sort and drill down by carrier.

Every chart has a source badge, range, timezone, axis units, legend, tooltip values, quality state and empty/partial state.

### Anomaly monitoring

Use an event table/timeline rather than decorative charting as the primary view. Show `OBSERVED_NORMAL`, `CANDIDATE`, `PERSISTENT_CANDIDATE`, `REVIEW_REQUIRED`, `CONFIRMED`, `REJECTED`, `RECOVERING` and `RESOLVED` only when returned by the detection API. Show entity type/id, window, metric, observed value, baseline/threshold, source and evidence quality. `CONFIRMED` is shown only for trusted review labels; candidates are never relabeled as incidents by the frontend.

HST and Bytewax badges are offline/shadow and cannot populate the official operational anomaly KPI.

### Detailed analysis

Carrier and error-code analysis use the existing aggregate/detail tables. Campaign analysis uses `call_timeseries_campaign` only when the API exposes it. Employee-level metrics are not currently specified because a verified dashboard API and access policy for employee-level data are not established; show `UNAVAILABLE` until approved. Historical comparison uses the same 15-minute semantics and clearly labels comparison ranges.

### Data quality and system status

Display observed, zero, missing, imputed and invalid states separately. Show coverage and reconciliation only when the API returns them. Ingestion lag is `UNAVAILABLE` unless a received/ingested timestamp exists; aggregate freshness is not the same as ingestion lag. Redis/PostgreSQL health comes from the health endpoint and is labeled runtime health. Do not infer Bytewax health from SQL health.

## 3. Interactions

- Date/time range: presets plus custom start/end; submit only valid half-open ranges.
- Carrier/campaign: populated from API-supported dimensions; no client-only invented options.
- Error code: server-side filter for error detail/diagnosis endpoints.
- Search/sort: server-side for large diagnosis tables; client-side only for bounded result sets.
- Cross-filter: selecting a chart point or table row updates URL filters and requests the supported detail endpoint; it does not recompute metrics in the browser.
- Drill-down: system → carrier → error/campaign; anomaly row → diagnosis route with observation identity.
- Reset: clears URL filters to default, refetches once, and visibly reports the active range.
- Loading: preserve prior data with a refresh indicator for refetch; use skeletons on first load.
- Empty: explain that no rows match the selected range; do not render zero.
- Partial: identify missing source/fields and keep available fields visible.
- Error: show retry, request ID and source; no fallback to demo data in a production-like API session unless explicitly selected as demo mode.

## 4. Time-series and quality semantics

The dashboard must not represent 15-minute SQL aggregates as second-level realtime data. It must not fabricate missing buckets, silently interpolate, smooth, or convert imputed values to ordinary zero. Tooltips and table cells include `OBSERVED`, `ZERO`, `MISSING`, `IMPUTED` or `INVALID` where applicable. The timezone and event-time field appear near every time-series control.

## 5. Performance requirements

TanStack Query (or equivalent) caches identical requests and shares results across cards/charts/tables. Historical finalized ranges use longer stale time; live/follow mode uses bounded polling matching source update frequency. Abort stale requests when filters change. API performs server-side date/dimension filtering and pagination. Secondary diagnosis/topology sections lazy-load. Charts render only the visible/bounded range and avoid independent duplicate queries.

SSE/WebSocket is not required: the verified system currently supports Streamlit polling, not event delivery. Reconsider only after a backend contract defines cursors, reconnect, finalization and authorization.

## 6. Acceptance checklist

- Every KPI has formula, unit, source and 15-minute/selected-range grain.
- Every chart identifies source, purpose and quality semantics.
- Every filter maps to a supported query parameter.
- Missing, zero and imputed buckets remain distinct.
- Candidates never appear as confirmed without trusted labels.
- SQL is visibly marked as official baseline.
- Fixed-range values reconcile against SQL queries.
- Loading, empty, partial and error states are implemented.
- Layout follows the shared Hybrid NOC / Modern SaaS design system.
- No unsupported metric, realtime capability or production alerting is displayed.
