# Frontend Migration Plan

## Scope status after 2026-12-17 audit

**DEFER.** React modernization and D5 promotion are paused while the two main
objectives are stabilized: data engineering/time semantics and adaptive
detection/ML evaluation. Keep the existing staging work and rollback runbook,
but do not expand frontend architecture, enterprise API governance or
production promotion work in the next phase.

**DROP from the active roadmap.** Any frontend work that introduces a second
analytics pipeline, enterprise ownership/SLA/PII program, unnecessary service
layer or SCC Chatbot implementation is out of scope.

## Principles

Migrate in parallel and keep Streamlit as a reversible fallback. Do not rewrite Producer, Redis ingestion, PostgreSQL schema, SQL aggregation or Bytewax. Do not claim production readiness from frontend tests alone.

## Phases and acceptance criteria

### 0. Freeze current behavior

Inventory reachable navigation, screenshots, metric definitions, filters, downloads, source labels and session behavior.

**Accept:** approved parity matrix; no undocumented critical KPI/navigation behavior; baseline artifacts stored.

### 1. Establish API contracts

Define read-only schemas, authorization, error envelope, freshness/finalization metadata and bounded raw-data policy. Implement a separate adapter without changing SQL semantics.

**Accept:** contract tests; fixed-range results reconcile with existing helper queries; browser has no DB credentials; security review passes.

### 2. Build shell and design system

Use Vite, TypeScript, Tailwind, shadcn primitives, routing, Query provider and accessible states. Feature-flag unavailable modules.

**Accept:** type/build/lint checks; responsive shell; keyboard/theme checks; error/unavailable states; Streamlit unchanged.

### 3. Migrate Live Operations

Implement KPI, 15-minute charts, carrier summary, filters and provenance with polling and explicit refresh timestamp.

**Accept:** totals, bucket boundaries, rates and quality states match Streamlit for identical ranges; missing/imputed are not zero; no processing side effects.

### 4. Migrate Reports & Analytics

Migrate verified carrier, error, campaign, duration and historical views. Add tables and exports only where API and authorization support them.

**Accept:** report/filter/export regression passes; SQL official badge remains; unavailable datasets are explicit.

### 5. Migrate Incident Diagnosis

Implement technical diagnosis and evidence views from durable API data. Keep review mutations out until persistence, authorization and append-only semantics are verified.

**Accept:** displayed fields trace to response metadata; no fabricated traces; candidates are not confirmed; raw access is bounded/authorized.

### 6. Build System Topology

Add React Flow for configured architecture and optional health overlays. Separate configured, simulated and runtime states.

**Accept:** nodes/edges match verified services; missing telemetry shows unknown; static graph is not presented as live health.

### 7. Reconcile in shadow

Run React and Streamlit in parallel on fixed and live-like ranges; compare JSON snapshots, screenshots, KPIs, chart buckets, tables and error states.

**Accept:** agreed tolerance is zero for counts/rates/labels except documented formatting; load is acceptable; rollback runbook tested.

### 8. Switch default and retain fallback

Deploy React behind a reversible route/reverse-proxy switch. Keep Streamlit at its existing route/port during an approved observation period.

**Accept:** health, access control, performance, rollback and ownership approvals complete; only then consider retiring Streamlit.

## Risks and controls

| Risk | Control |
|---|---|
| Presentation/business logic mixed in Streamlit | Freeze outputs and move logic behind API incrementally. |
| No current API | Add a small read-only adapter; never expose DB credentials. |
| Session-only incident state | Mark unsupported/draft; verify durable persistence before migration. |
| Metric drift | Fixed-range reconciliation against SQL/helper queries. |
| Realtime overclaim | Poll first; require explicit SSE/WebSocket contract. |
| Raw CDR/PII exposure | Authorization, bounded queries, field minimization and audit review. |
| Migration uncertainty | Verify applied migrations; no schema change in this task. |
| Bytewax/HST confusion | Provenance badges and feature flags; SQL remains official. |
| Frontend failure | Keep Streamlit fallback and proxy rollback. |

## Recommended order

Freeze/parity matrix → API contract/read-only adapter → shell/design system → Live Operations → Reports → Incident Diagnosis → Topology → reconciliation → controlled default switch. Ground Truth, Bytewax analytics, ML/HST/ADWIN and data-quality modules remain extension points until backend capability and activation are verified.
