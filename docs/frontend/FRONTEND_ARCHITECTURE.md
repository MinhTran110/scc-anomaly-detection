# Frontend Modernization Architecture

## Decision

Adopt a separate React + TypeScript application built with Vite and communicating only with a backend HTTP API. SQL Aggregation remains the official baseline; event time remains defined by backend contracts; Bytewax, HST, ADWIN, learning and production alerting remain outside the operational frontend unless separately authorized.

## Recommended stack

| Concern | Recommendation | Repository compatibility |
|---|---|---|
| Framework/build | React, TypeScript, Vite | Compatible; `frontend/` already has React/Vite preview. |
| Styling/components | Tailwind CSS + shadcn/ui | Proposed; not installed today. |
| Charts | Apache ECharts | Suitable for dense NOC charts; replace Plotly only after parity. |
| Tables | TanStack Table | Suitable for sorting/filtering/virtualization. |
| Server state | TanStack Query | Suitable for caching, polling, stale/error state and cancellation. |
| Routing | React Router | Needed for deep links and browser navigation. |
| Client state | Zustand, sparingly | UI preferences only; URL owns shareable filters. |
| Icons | Lucide React | Already used by preview. |
| Topology | React Flow | Isolate to configured architecture and verified health overlays. |

Do not install every proposed dependency before contracts are accepted. First slice: React, Router, Tailwind/shadcn, Query, one table solution and one chart solution. React Flow is isolated to topology.

## Feature-based structure

```text
frontend/src/
  app/              router.tsx, providers.tsx, query-client.ts
  components/       ui/, layout/, data-display/
  features/         live-operations/, incident-diagnosis/, topology/, analytics/, reports/, data-quality/
  services/         api-client.ts, health-api.ts, metrics-api.ts, incidents-api.ts
  contracts/        common.ts, metrics.ts, incidents.ts, topology.ts
  stores/           ui-store.ts
  styles/           tokens.css
  main.tsx
```

The browser must not import Python modules or read PostgreSQL, Redis, local CSVs, or migration files. Domain transformations remain backend-owned or limited to presentation formatting.

## Routing

```text
/operations                 Live Operations
/incidents                  Incident Diagnosis
/topology                   System Topology
/analytics                  Reports & Analytics
/analytics/carriers         Carrier analysis
/analytics/errors           Error-code analysis
/analytics/campaigns        Campaign analysis, if available
/data-quality               Data-quality view, if API support exists
```

Future Ground Truth Review, Bytewax shadow analytics, ML evaluation, HST experiments and ADWIN research are feature-flagged extension points and hidden when unavailable.

## State and API boundary

- TanStack Query owns API data, cache, retries, stale times, polling and cancellation.
- URL parameters own date range, carrier, campaign, error code and selected entity.
- Zustand owns theme, sidebar density/collapse and other non-domain preferences.
- Local state owns dialogs and transient chart interactions.

Use a typed HTTP client with timeout/abort, request IDs, normalized errors and boundary validation. Authentication is **UNKNOWN**; design for a future reverse-proxy session or OIDC integration without selecting a provider. Raw CDR endpoints require explicit authorization.

## Realtime

Begin with bounded polling because the verified current dashboard refreshes every 30 seconds and no SSE/WebSocket API exists. Add SSE/WebSocket only after a backend contract defines cursors, reconnect, event identity, authorization and finalization/revision semantics. The UI should say “polled at” unless delivery is actually realtime.

## Design system

Use a dark-first, accessible light theme; slate/blue neutral surfaces; semantic green/amber/red/blue statuses; dense KPI/table layouts for operations; readable spacing for analytics; text plus color for statuses; provenance badges (`SQL official`, `shadow`, `offline`, `demo`); explicit timezone metadata; keyboard focus states.
