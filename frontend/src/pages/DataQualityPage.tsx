import React, { useEffect, useState } from 'react'
import { apiFetch, formatTimestamp } from '../api'
import { useFilters } from '../context/FilterContext'
import type { DataQualityData } from '../types'

export function DataQualityPage() {
  const { refreshTick, prefs } = useFilters()
  const [dq, setDq] = useState<DataQualityData | null>(null)

  useEffect(() => {
    let active = true
    apiFetch<DataQualityData>('/api/v1/data-quality').then((d) => active && setDq(d))
    return () => {
      active = false
    }
  }, [refreshTick])

  if (!dq) return <div className="widget"><p className="muted">Loading Data Quality report...</p></div>

  return (
    <div>
      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-head"><span>Raw CDR Records</span></div>
          <strong>{dq.raw_records.toLocaleString()}</strong>
          <small className="muted">Event records: {dq.event_records.toLocaleString()}</small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Provenance Coverage</span></div>
          <strong className="c-green">{dq.provenance_coverage_pct.toFixed(2)}%</strong>
          <small className="muted">Carrier + start_time populated</small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Raw ↔ Aggregate Reconcile</span></div>
          <strong
            className={
              dq.reconciliation.status === 'MATCH'
                ? 'c-green'
                : dq.reconciliation.status === 'SYNCING'
                ? 'c-amber'
                : 'c-red'
            }
          >
            {dq.reconciliation.status}
          </strong>
          <small className="muted">
            {dq.reconciliation.status === 'SYNCING'
              ? `${dq.reconciliation.syncing_count ?? 1} in-flight bucket(s) syncing · 0 closed drift`
              : `${dq.reconciliation.closed_mismatch_count ?? dq.reconciliation.mismatch_count} closed mismatches across ${dq.reconciliation.agg_buckets} buckets`}
          </small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Imputed Buckets</span></div>
          <strong>{dq.imputed_buckets} / {dq.total_buckets}</strong>
          <small className="muted">Imputed rows never treated as real traffic</small>
        </div>
      </div>

      <div className="grid-12">
        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Completeness, Validity & Idempotency Guards</h2>
              <p className="muted">Directly queried from canonical `calls_stream` & runtime conflict guards</p>
            </div>
          </div>
          <div className="kv-list">
            <div className="kv-row"><span>Missing Required Fields (duration/carrier)</span><b>{dq.missing_records}</b></div>
            <div className="kv-row"><span>Invalid Duration (&lt; 0s)</span><b>{dq.invalid_duration_records}</b></div>
            <div className="kv-row"><span>Zero-Duration Calls (= 0s)</span><b>{dq.zero_duration_records}</b></div>
            <div className="kv-row"><span>NULL campaign_id (deferred compatible)</span><b>{dq.null_campaign_records}</b></div>
            <div className="kv-row"><span>Duplicate Replays Safely Ignored</span><b>{dq.duplicate_records_blocked}</b></div>
            <div className="kv-row"><span>Conflicting / Malformed Payloads Quarantined (DLQ)</span><b className={(dq.dlq_quarantined_records ?? 0) > 0 ? 'c-amber' : ''}>{(dq.dlq_quarantined_records ?? dq.conflict_records_rejected).toLocaleString()}</b></div>
            <div className="kv-row"><span>Aggregate Rebuild Queue (Done / Pending / Failed)</span><b>{dq.rebuild_queue ? `${dq.rebuild_queue.completed} / ${dq.rebuild_queue.pending} / ${dq.rebuild_queue.failed}` : '—'}</b></div>
            <div className="kv-row"><span>Future-Dated / Late Events (start_time &gt; ingested_at)</span><b>{dq.late_or_future_events}</b></div>
          </div>
        </section>

        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Freshness & Raw-to-Aggregate Parity</h2>
              <p className="muted">P1.8 time semantics — event time (`start_time`) is never rewritten</p>
            </div>
          </div>
          <div className="kv-list">
            <div className="kv-row"><span>Latest Raw Event Time</span><b>{formatTimestamp(dq.latest_event_time, prefs.timezone)}</b></div>
            <div className="kv-row"><span>Latest 15m Aggregate Bucket</span><b>{formatTimestamp(dq.latest_aggregate_time, prefs.timezone)}</b></div>
            <div className="kv-row"><span>Freshness Lag (wall clock − latest event)</span><b>{dq.freshness_lag_seconds != null ? `${dq.freshness_lag_seconds.toLocaleString()}s` : '—'}</b></div>
            <div className="kv-row"><span>Raw Buckets Observed</span><b>{dq.reconciliation.raw_buckets}</b></div>
            <div className="kv-row"><span>Aggregated Non-Imputed Buckets</span><b>{dq.reconciliation.agg_buckets}</b></div>
            <div className="kv-row"><span>In-Flight / Queued Buckets (Syncing)</span><b className={(dq.reconciliation.syncing_count ?? 0) > 0 ? 'c-amber' : ''}>{dq.reconciliation.syncing_count ?? 0}</b></div>
            <div className="kv-row"><span>Closed Bucket Reconciliation Mismatches</span><b className={(dq.reconciliation.closed_mismatch_count ?? dq.reconciliation.mismatch_count) === 0 ? 'c-green' : 'c-red'}>{dq.reconciliation.closed_mismatch_count ?? dq.reconciliation.mismatch_count}</b></div>
          </div>
        </section>
      </div>
    </div>
  )
}
