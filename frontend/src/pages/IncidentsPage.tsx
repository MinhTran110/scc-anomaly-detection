import React, { useEffect, useState } from 'react'
import { CheckCircle2, FileSearch, ShieldAlert, XCircle } from 'lucide-react'
import { apiFetch, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow, IncidentDetailData } from '../types'

export function IncidentsPage() {
  const { appliedFilters, refreshTick, triggerRefresh, drillToLogs, prefs, showToast } = useFilters()
  const [incidents, setIncidents] = useState<AnomalyRow[]>([])
  const [severityFilter, setSeverityFilter] = useState('All')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<IncidentDetailData | null>(null)
  const [note, setNote] = useState('')
  const [reviewer, setReviewer] = useState('noc_operator')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    const params = new URLSearchParams({ limit: '150' })
    if (severityFilter !== 'All') params.set('severity', severityFilter)
    if (appliedFilters.detectionStatus !== 'All') params.set('review_label', appliedFilters.detectionStatus)
    apiFetch<AnomalyRow[]>(`/api/v1/incidents?${params.toString()}`).then((rows) => active && setIncidents(rows))
    return () => {
      active = false
    }
  }, [appliedFilters.detectionStatus, severityFilter, refreshTick])

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null)
      return
    }
    let active = true
    apiFetch<IncidentDetailData>(`/api/v1/incidents/${selectedId}`).then((d) => active && setDetail(d))
    return () => {
      active = false
    }
  }, [selectedId, refreshTick])

  const submitReview = async (incidentId: number, label: 'CONFIRMED' | 'FALSE_POSITIVE' | 'INCONCLUSIVE') => {
    setBusy(true)
    try {
      await apiFetch(`/api/v1/incidents/${incidentId}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          review_label: label,
          reviewer: reviewer.trim() || 'noc_operator',
          rationale: note.trim() || `Marked ${label} via Incident Investigation`,
        }),
      })
      setNote('')
      showToast(`Incident #${incidentId} updated to ${label}`)
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <section className="widget">
        <div className="widget-head">
          <div>
            <h2>Incident Management & Investigation</h2>
            <p className="muted">Sentry-style issue list backed by real `detection_incidents` and `detection_reviews` tables (zero fabricated incidents)</p>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <select value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
              <option value="All">Severity: All</option>
              <option value="P1">P1 (Critical)</option>
              <option value="P2">P2 (Warning)</option>
              <option value="ML_RISK">ML_RISK (Shadow)</option>
            </select>
          </div>
        </div>

        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr>
                <th>Incident</th>
                <th>Status</th>
                <th>Detected</th>
                <th>Scope / Carrier</th>
                <th>Error / Detector</th>
                <th>Summary</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {incidents.length === 0 ? (
                <tr><td colSpan={7} className="muted">No incidents recorded for the active criteria.</td></tr>
              ) : (
                incidents.map((inc) => (
                  <tr key={inc.incident_id} className="clickable-row" onClick={() => setSelectedId(inc.incident_id)}>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <b>#{inc.incident_id}</b>
                      <div style={{ marginTop: 4 }}>
                        <span className={`pill ${inc.severity === 'P1' ? 'red' : inc.severity === 'P2' ? 'amber' : 'purple'}`}>
                          {inc.severity}
                        </span>
                      </div>
                    </td>
                    <td>
                      <span className={`pill ${inc.review_label === 'CONFIRMED' ? 'red' : inc.review_label === 'FALSE_POSITIVE' ? 'green' : 'amber'}`}>
                        {inc.review_label}
                      </span>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>{formatTimestamp(inc.bucket_time, prefs.timezone)}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <b>{inc.entity_id}</b>
                      <div className="muted" style={{ fontSize: 11 }}>{inc.entity_type}</div>
                    </td>
                    <td style={{ minWidth: 145, overflowWrap: 'anywhere' }}>
                      <code>{inc.error_code ?? '—'}</code>
                      <div className="muted" style={{ fontSize: 11 }}>{inc.detector_name}</div>
                    </td>
                    <td style={{ minWidth: 220, lineHeight: 1.4 }}>{inc.top_reason}</td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <button className="btn sm" onClick={() => setSelectedId(inc.incident_id)}>Investigate</button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <DetailDrawer
        open={selectedId !== null}
        title={`Incident #${selectedId ?? ''} · ${detail?.severity ?? ''}`}
        subtitle={detail ? `${detail.entity_type}: ${detail.entity_id} · ${detail.detector_name}` : 'Loading...'}
        onClose={() => setSelectedId(null)}
      >
        {detail && (
          <>
            <div className="drawer-kpi-row">
              <div className="mini-stat"><span>Status</span><b>{detail.review_label}</b></div>
              <div className="mini-stat"><span>Calls</span><b>{detail.calls_total}</b></div>
              <div className="mini-stat"><span>SIP Errors</span><b className="c-red">{detail.calls_failed} ({(detail.error_rate * 100).toFixed(1)}%)</b></div>
              <div className="mini-stat"><span>Raw CDRs</span><b>{detail.related_cdr_count}</b></div>
            </div>

            <div className="callout">{detail.top_reason}</div>

            <div style={{ marginTop: 14 }}>
              <button
                className="btn sm"
                onClick={() => {
                  const target = detail
                  setSelectedId(null)
                  drillToLogs({
                    start: target.bucket_time,
                    end: target.bucket_end,
                    carrier: target.entity_type === 'CARRIER' ? target.entity_id : 'All',
                  })
                }}
              >
                <FileSearch size={13} /> Drill Down to {detail.related_cdr_count} Related CDRs
              </button>
            </div>

            <h3 style={{ marginTop: 18 }}>Investigation Notes & Resolution Action</h3>
            <div className="review-form">
              <input
                type="text"
                value={reviewer}
                onChange={(e) => setReviewer(e.target.value)}
                placeholder="Reviewer name"
              />
              <textarea
                rows={3}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Add root-cause investigation note (persisted to detection_reviews)..."
              />
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button className="btn danger sm" disabled={busy} onClick={() => submitReview(detail.incident_id, 'CONFIRMED')}>
                  <ShieldAlert size={13} /> Confirm Incident
                </button>
                <button className="btn success sm" disabled={busy} onClick={() => submitReview(detail.incident_id, 'FALSE_POSITIVE')}>
                  <XCircle size={13} /> Mark False Positive
                </button>
                <button className="btn sm" disabled={busy} onClick={() => submitReview(detail.incident_id, 'INCONCLUSIVE')}>
                  <CheckCircle2 size={13} /> Inconclusive
                </button>
              </div>
            </div>

            <h3 style={{ marginTop: 18 }}>Incident Timeline & Resolution History</h3>
            <div className="timeline-list">
              {detail.timeline.map((t, idx) => (
                <div className="timeline-item" key={idx}>
                  <div className="timeline-dot" />
                  <div>
                    <b>{t.event}</b> · <span className="muted">{formatTimestamp(t.timestamp, prefs.timezone)}</span>
                    <div className="muted">{t.detail}</div>
                  </div>
                </div>
              ))}
            </div>
          </>
        )}
      </DetailDrawer>
    </div>
  )
}
