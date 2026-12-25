# API Contract Specification

## Current state

No verified FastAPI, Flask, backend-for-frontend route or frontend HTTP API exists. Streamlit calls Python helpers directly. `dashboard_data.py` queries PostgreSQL through `DBWriter`; `dashboard_monitor.py` also uses local CSV/JSON fallback data and dashboard-derived telemetry. React must not connect directly to PostgreSQL or Redis.

## Smallest proposed read-only API

These are proposed contracts, not existing endpoints:

```text
GET /api/v1/health
GET /api/v1/operations/summary?start=&end=&follow=
GET /api/v1/operations/timeseries?start=&end=&carrier=&campaign_id=
GET /api/v1/carriers/observations?start=&end=&carrier=
GET /api/v1/errors/breakdown?start=&end=&carrier=&error_code=
GET /api/v1/campaigns/breakdown?start=&end=&campaign_id=
GET /api/v1/detections/observations?start=&end=&entity_type=&status=
GET /api/v1/diagnosis/{observation_id}
GET /api/v1/topology
```

They are read-only and require no schema changes. Review/ground-truth mutation endpoints are excluded from the first slice.

## Common envelope

```json
{
  "data": [],
  "meta": {
    "source": "sql_aggregate",
    "source_version": "REQUIRES_VERIFICATION",
    "generated_at": "ISO-8601",
    "event_time_field": "start_time",
    "timezone": "REQUIRES_VERIFICATION",
    "coverage": "OBSERVED|PARTIAL|MISSING|UNKNOWN",
    "is_final": true,
    "stale": false,
    "request_id": "string"
  },
  "errors": []
}
```

Missing baseline is represented as missing; it must never become score zero.

## Proposed TypeScript shapes

```typescript
type QualityState = 'OBSERVED' | 'ZERO' | 'MISSING' | 'IMPUTED' | 'INVALID' | 'REVIEW_REQUIRED'
type SourceKind = 'sql_aggregate' | 'raw_cdr' | 'error_detail' | 'campaign_aggregate' | 'shadow' | 'offline'
interface TimeBucket { bucket_time: string; calls_total: number | null; calls_connected?: number | null; calls_failed?: number | null; avg_duration?: number | null; quality: QualityState }
interface CarrierObservation { bucket_time: string; carrier: string; calls_total: number; calls_answered: number; calls_connected: number; technical_failures: number; business_failures: number; unknown_results: number; avg_duration: number | null; n_employees: number; quality: QualityState }
interface ErrorBreakdown { bucket_time: string; carrier: string; error_code: string; calls_failed: number }
interface DetectionObservation { observation_id: string; entity_type: 'SYSTEM' | 'CARRIER' | 'CAMPAIGN'; entity_id: string; window_start: string; window_end?: string; metric: string; status: string; observed_value?: number; baseline_value?: number; threshold_value?: number; zscore?: number; source: SourceKind; quality: QualityState }
```

Names are proposed from verified query columns and detection concepts; exact contracts require backend review. Raw CDR fields and campaign identity must be authorization-scoped.

## Page/source matrix

| Page | Existing source | Missing API capability | Refresh |
|---|---|---|---|
| Live Operations | `call_timeseries`, processed dashboard frames | Summary/timeseries HTTP endpoint | Poll initially |
| Carrier analysis | `load_carrier_observation`, error detail | Carrier endpoint | Poll/manual |
| Error diagnosis | `call_timeseries_error_detail`, bounded `calls_stream` | Diagnosis endpoint and raw-data authorization | Manual/poll |
| Campaign analysis | `call_timeseries_campaign` | Campaign endpoint | Manual/poll |
| Incidents | detection migrations and session state | Durable read API and runtime migration verification | Manual |
| Topology | static graph in dashboard | Topology/config and optional health endpoint | Manual |
| Health | dashboard-derived DB/Redis telemetry | Explicit health API | Poll only with defined semantics |

Use stable errors (`code`, `message`, `request_id`, `retryable`). Cache finalized historical ranges longer than live ranges; mark corrected/revised data stale. Never share-cache unauthorized raw data.
