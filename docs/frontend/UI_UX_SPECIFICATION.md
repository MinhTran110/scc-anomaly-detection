# UI/UX Specification

## Application shell

Use a collapsible left sidebar, top bar, breadcrumb/page title, optional global date/time filter, and scrollable main area. Navigation: Live Operations, Incident Diagnosis, System Topology, Reports & Analytics, and Data Quality only when the capability exists. Future research modules are visibly separated and inactive.

The top bar contains environment/read-only status, source badge, last successful refresh, theme control and user/auth controls only when authentication exists. It must not contain alert-send or Telegram actions.

Responsive behavior: collapse the sidebar to a drawer, move filters to a sheet, stack charts, preserve KPI priority, horizontally scroll wide tables, and keep status/provenance visible on narrow screens.

## Live Operations

Use verified dashboard outputs: calls total, interruption/failure rate, P1 windows and P2 windows. Add duration only when returned by the source. Display 15-minute event-time call volume, error rate with baseline/threshold metadata when available, carrier overview, and detection observation summary only when returned by API. Drill-down links preserve date range, carrier and bucket.

Controls: date range, live-follow, carrier and campaign where supported, and refresh. Show source, generated time, completeness, imputation and stale warnings. Start with polling; show “polled at” rather than claiming streaming.

## Incident Diagnosis

This is technical investigation, not generic incident management. Show error signature/code/description, carrier and campaign context where available, affected window, metric snapshot, baseline/threshold/z-score when available, related aggregate/error rows, bounded raw evidence when authorized, source references, quality/finalization state and review state only when durable API persistence is verified.

Do not fabricate traces. Existing Streamlit paths create derived/illustrative component rows; the React page must label those as derived or omit them until backend evidence exists.

## System Topology

React Flow may represent the verified configured path: Producer → Redis Streams → processing/aggregation → PostgreSQL, with carrier/error detail components where verified. Nodes carry type, source (`configured` or `runtime telemetry`), last update and health state. Edges describe configured flow unless telemetry supports observed flow. Missing telemetry is `UNKNOWN`, never healthy by default.

## Reports & Analytics

Provide readable chart-plus-table views for verified dashboard behavior: time-series trends, carrier breakdown, error-code breakdown, campaign breakdown, duration analysis where available and historical comparison. Exports exist only where the backend and authorization support them. SQL Aggregation is always marked official; Bytewax/HST comparisons are shadow/offline and expose alignment/missing categories. No accuracy claim without trusted labels.

## Data states and accessibility

Every page supports loading, empty, partial, stale, API error, unauthorized and unavailable states. Use quality labels `OBSERVED`, `ZERO`, `MISSING`, `IMPUTED`, `INVALID`, `REVIEW_REQUIRED`. Missing and imputed buckets must not render as ordinary zero traffic. Use semantic headings, keyboard-accessible controls, chart summaries, non-color status labels, focus management and bounded/virtualized tables.
