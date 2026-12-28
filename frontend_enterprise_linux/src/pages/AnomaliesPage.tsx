import React, { useEffect, useState } from 'react'
import { FileSearch } from 'lucide-react'
import { apiFetch, buildFilterParams, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow } from '../types'

export function AnomaliesPage() {
  const { appliedFilters, refreshTick, drillToLogs, prefs } = useFilters()
  const [rows, setRows] = useState<AnomalyRow[]>([])
  const [classTab, setClassTab] = useState<'All' | 'OFFICIAL_BASELINE' | 'SHADOW_ML' | 'UNCERTAIN'>('All')
  const [selected, setSelected] = useState<AnomalyRow | null>(null)

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters, {
      detector: appliedFilters.detector,
      review_label: appliedFilters.detectionStatus,
      classification: classTab,
      limit: 200,
    })
    apiFetch<AnomalyRow[]>(`/api/v1/anomalies?${qs}`).then((data) => active && setRows(data))
    return () => {
      active = false
    }
  }, [appliedFilters, refreshTick, classTab])

  const counts = {
    official: rows.filter((r) => r.classification === 'OFFICIAL_BASELINE').length,
    shadow: rows.filter((r) => r.classification === 'SHADOW_ML').length,
    uncertain: rows.filter((r) => r.classification === 'UNCERTAIN').length,
  }

  return (
    <div>
      <div className="alert-banner info">
        <b>Separation Contract:</b> Official P1.4 statistical baseline anomalies are strictly separated from experimental Shadow ML detections and Uncertain observations. Shadow ML results are NOT confirmed production alerts.
      </div>

      <div className="tab-strip">
        {(['All', 'OFFICIAL_BASELINE', 'SHADOW_ML', 'UNCERTAIN'] as const).map((t) => (
          <button key={t} className={classTab === t ? 'tab-btn active' : 'tab-btn'} onClick={() => setClassTab(t)}>
            {t === 'All' && `All (${rows.length})`}
            {t === 'OFFICIAL_BASELINE' && `Official Baseline (${counts.official})`}
            {t === 'SHADOW_ML' && `Shadow ML (${counts.shadow})`}
            {t === 'UNCERTAIN' && `Uncertain (${counts.uncertain})`}
          </button>
        ))}
      </div>

      <section className="widget">
        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr>
                <th>Detection Timestamp</th>
                <th>Classification</th>
                <th>Severity</th>
                <th>Detector</th>
                <th>Carrier / Scope</th>
                <th>Error / Type</th>
                <th>Status</th>
                <th>Evidence Summary</th>
                <th>Drill-Down</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 ? (
                <tr><td colSpan={9} className="muted">No anomalies match the active filters.</td></tr>
              ) : (
                rows.map((a) => (
                  <tr key={a.incident_id} className="clickable-row" onClick={() => setSelected(a)}>
                    <td>{formatTimestamp(a.bucket_time, prefs.timezone)}</td>
                    <td>
                      <span className={`pill ${a.classification === 'OFFICIAL_BASELINE' ? 'blue' : a.classification === 'SHADOW_ML' ? 'purple' : 'amber'}`}>
                        {a.classification}
                      </span>
                    </td>
                    <td>
                      <span className={`pill ${a.severity === 'P1' ? 'red' : a.severity === 'P2' ? 'amber' : 'purple'}`}>
                        {a.severity}
                      </span>
                    </td>
                    <td><code>{a.detector_name}</code></td>
                    <td><b>{a.entity_id}</b> <span className="muted">({a.entity_type})</span></td>
                    <td><code>{a.error_code ?? '—'}</code></td>
                    <td>
                      <span className={`pill ${a.review_label === 'CONFIRMED' ? 'red' : a.review_label === 'FALSE_POSITIVE' ? 'green' : 'gray'}`}>
                        {a.review_label}
                      </span>
                    </td>
                    <td className="muted">{a.calls_total} calls · {(a.error_rate * 100).toFixed(1)}% err · {a.avg_duration}s</td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <button
                        className="btn sm"
                        onClick={() =>
                          drillToLogs({
                            start: a.bucket_time,
                            end: a.bucket_end,
                            carrier: a.entity_type === 'CARRIER' ? a.entity_id : 'All',
                          })
                        }
                      >
                        <FileSearch size={12} /> CDRs
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <DetailDrawer
        open={Boolean(selected)}
        title={`Anomaly Evidence · #${selected?.incident_id ?? ''}`}
        subtitle={selected ? `${selected.detector_name} · ${selected.classification}` : ''}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <>
            <div className="kv-list">
              <div className="kv-row"><span>Detection Window</span><b>{formatTimestamp(selected.bucket_time, prefs.timezone)}</b></div>
              <div className="kv-row"><span>Classification</span><b>{selected.classification}</b></div>
              <div className="kv-row"><span>Severity</span><b>{selected.severity}</b></div>
              <div className="kv-row"><span>Scope / Entity</span><b>{selected.entity_type}: {selected.entity_id}</b></div>
              <div className="kv-row"><span>Error / Anomaly Type</span><code>{selected.error_code ?? '—'}</code></div>
              <div className="kv-row"><span>Score</span><code>{selected.anomaly_score ?? '—'}</code></div>
              <div className="kv-row"><span>Review Status</span><b>{selected.review_label}</b></div>
            </div>
            <div className="callout">{selected.top_reason}</div>
            <h3 style={{ marginTop: 16 }}>Raw Evidence Snapshot (JSON)</h3>
            <pre className="json-viewer">{JSON.stringify(selected.evidence, null, 2)}</pre>
            <div style={{ marginTop: 16 }}>
              <button
                className="btn primary sm"
                onClick={() => {
                  const target = selected
                  setSelected(null)
                  drillToLogs({
                    start: target.bucket_time,
                    end: target.bucket_end,
                    carrier: target.entity_type === 'CARRIER' ? target.entity_id : 'All',
                  })
                }}
              >
                <FileSearch size={13} /> Inspect Related Raw CDRs in Logs & Traces
              </button>
            </div>
          </>
        )}
      </DetailDrawer>
    </div>
  )
}
