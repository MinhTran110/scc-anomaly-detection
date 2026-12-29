import React, { useEffect, useMemo, useState } from 'react'
import { Check, CheckCircle2, FileSearch, RotateCcw, ShieldAlert, Sparkles, XCircle } from 'lucide-react'
import { apiFetch, formatShortTime, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { RootCauseCard } from '../components/RootCauseCard'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow, IncidentDetailData } from '../types'

export function IncidentsPage() {
  const { appliedFilters, refreshTick, triggerRefresh, drillToLogs, prefs, showToast, askAI } = useFilters()
  const [incidents, setIncidents] = useState<AnomalyRow[]>([])
  const [severityFilter, setSeverityFilter] = useState('All')
  const [lifecycleFilter, setLifecycleFilter] = useState('All')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<IncidentDetailData | null>(null)
  const [note, setNote] = useState('')
  const [reviewer, setReviewer] = useState('noc_operator')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    const params = new URLSearchParams({ limit: '150' })
    if (severityFilter !== 'All') params.set('severity', severityFilter)
    if (lifecycleFilter !== 'All') params.set('lifecycle_status', lifecycleFilter)
    if (appliedFilters.detectionStatus !== 'All') params.set('review_label', appliedFilters.detectionStatus)
    apiFetch<AnomalyRow[]>(`/api/v1/incidents?${params.toString()}`).then((rows) => active && setIncidents(rows))
    return () => {
      active = false
    }
  }, [appliedFilters.detectionStatus, severityFilter, lifecycleFilter, refreshTick])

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

  const transitionLifecycle = async (incidentId: number, action: 'ACKNOWLEDGE' | 'RESOLVE' | 'REOPEN') => {
    setBusy(true)
    try {
      await apiFetch(`/api/v1/incidents/${incidentId}/lifecycle`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action,
          actor: reviewer.trim() || 'noc_operator',
          note: note.trim(),
        }),
      })
      showToast(`Incident #${incidentId} → ${action}`)
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const submitReview = async (incidentId: number, label: 'CONFIRMED' | 'FALSE_POSITIVE' | 'INCONCLUSIVE') => {
    setBusy(true)
    try {
      const updated = await apiFetch<IncidentDetailData>(`/api/v1/incidents/${incidentId}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          review_label: label,
          reviewer: reviewer.trim() || 'noc_operator',
          rationale: note.trim() || `Marked ${label} across entire incident episode`,
        }),
      })
      setNote('')
      showToast(
        `Incident #${incidentId} (${updated.affected_buckets ?? 1} bucket(s)) marked ${label} · Lifecycle: ${updated.lifecycle_status}`
      )
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const stats = useMemo(() => {
    const open = incidents.filter((i) => i.lifecycle_status === 'OPEN').length
    const ack = incidents.filter((i) => i.lifecycle_status === 'ACKNOWLEDGED').length
    const resolved = incidents.filter((i) => i.lifecycle_status === 'RESOLVED').length
    const rawTotal = incidents.reduce((sum, i) => sum + (i.affected_buckets ?? 1), 0)
    const reductionPct = rawTotal > 0 ? Math.round(((rawTotal - incidents.length) / rawTotal) * 100) : 0
    return { open, ack, resolved, rawTotal, reductionPct }
  }, [incidents])

  return (
    <div>
      <div className="kpi-grid-4">
        <div className="kpi-card clickable" onClick={() => setLifecycleFilter('OPEN')}>
          <div className="kpi-head"><span>Open Incidents</span></div>
          <strong className={stats.open > 0 ? 'c-red' : 'c-green'}>{stats.open}</strong>
          <small className="muted">Waiting for NOC acknowledgement</small>
        </div>
        <div className="kpi-card clickable" onClick={() => setLifecycleFilter('ACKNOWLEDGED')}>
          <div className="kpi-head"><span>Acknowledged (In Progress)</span></div>
          <strong className="c-amber">{stats.ack}</strong>
          <small className="muted">Claimed &amp; under investigation</small>
        </div>
        <div className="kpi-card clickable" onClick={() => setLifecycleFilter('RESOLVED')}>
          <div className="kpi-head"><span>Resolved Cases</span></div>
          <strong className="c-green">{stats.resolved}</strong>
          <small className="muted">Verdict submitted to ground truth</small>
        </div>
        <div className="kpi-card clickable" onClick={() => setLifecycleFilter('All')}>
          <div className="kpi-head"><span>Episode Noise Reduction</span></div>
          <strong className="c-blue">-{stats.reductionPct}%</strong>
          <small className="muted">{stats.rawTotal} raw anomalies → {incidents.length} episodes</small>
        </div>
      </div>

      <section className="widget">
        <div className="widget-head">
          <div>
            <h2>NOC Incident Episodes (Grouped Case Management)</h2>
            <p className="muted">
              Contiguous anomalies sharing root scope/error are grouped into a single incident episode (`OPEN → ACKNOWLEDGED → RESOLVED`). Reviewing 1 episode propagates Ground Truth to all member buckets.
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <select value={lifecycleFilter} onChange={(e) => setLifecycleFilter(e.target.value)}>
              <option value="All">Lifecycle: All</option>
              <option value="OPEN">OPEN</option>
              <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
              <option value="RESOLVED">RESOLVED</option>
            </select>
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
                <th>Lifecycle / Verdict</th>
                <th>Window &amp; Duration</th>
                <th>Affected Scope / Error</th>
                <th>Episode Impact</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {incidents.length === 0 ? (
                <tr><td colSpan={6} className="muted">No incident episodes match the active filters.</td></tr>
              ) : (
                incidents.map((inc) => (
                  <tr key={inc.episode_key ?? inc.incident_id} className="clickable-row" onClick={() => setSelectedId(inc.incident_id)}>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <b>#{inc.incident_id}</b>
                      <div style={{ marginTop: 4 }}>
                        <span className={`pill ${inc.severity === 'P1' ? 'red' : inc.severity === 'P2' ? 'amber' : 'purple'}`}>
                          {inc.severity}
                        </span>
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <span className={`pill ${inc.lifecycle_status === 'OPEN' ? 'red' : inc.lifecycle_status === 'ACKNOWLEDGED' ? 'amber' : 'green'}`}>
                        {inc.lifecycle_status ?? 'OPEN'}
                      </span>
                      <div style={{ marginTop: 4 }}>
                        <span className={`pill ${inc.review_label === 'CONFIRMED' ? 'red' : inc.review_label === 'FALSE_POSITIVE' ? 'green' : 'gray'}`}>
                          {inc.review_label}
                        </span>
                      </div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      <b>{formatShortTime(inc.start_time ?? inc.bucket_time, prefs.timezone)}</b>
                      <span className="muted"> → {formatShortTime(inc.end_time ?? inc.bucket_end, prefs.timezone)}</span>
                      <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>
                        {inc.affected_buckets ?? 1} bucket(s) · {inc.duration_minutes ?? 15}m
                      </div>
                    </td>
                    <td style={{ minWidth: 165 }}>
                      <b>{inc.entity_id}</b> <span className="muted" style={{ fontSize: 11 }}>({inc.entity_type})</span>
                      <div style={{ marginTop: 2 }}><code>{inc.error_code ?? '—'}</code></div>
                    </td>
                    <td style={{ minWidth: 190 }}>
                      <b>{inc.calls_total.toLocaleString()}</b> calls · <span className={inc.calls_failed > 0 ? 'c-red' : 'muted'}>{inc.calls_failed.toLocaleString()} SIP err</span>
                      <div className="muted" style={{ fontSize: 11, marginTop: 2 }}>
                        Peak err {((inc.peak_error_rate ?? inc.error_rate) * 100).toFixed(1)}% · ACD {inc.avg_duration}s
                      </div>
                    </td>
                    <td onClick={(e) => e.stopPropagation()} style={{ whiteSpace: 'nowrap' }}>
                      <div style={{ display: 'flex', gap: 6 }}>
                        {inc.lifecycle_status === 'OPEN' && (
                          <button
                            className="btn sm"
                            disabled={busy}
                            onClick={() => transitionLifecycle(inc.incident_id, 'ACKNOWLEDGE')}
                            title="Acknowledge & claim this incident"
                          >
                            <Check size={12} /> Ack
                          </button>
                        )}
                        <button className="btn sm primary" onClick={() => setSelectedId(inc.incident_id)}>Investigate</button>
                      </div>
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
        title={`Incident #${selectedId ?? ''} · ${detail?.severity ?? ''} (${detail?.lifecycle_status ?? ''})`}
        subtitle={detail ? `${detail.entity_type}: ${detail.entity_id} · ${detail.affected_buckets ?? 1} bucket(s) (${detail.duration_minutes ?? 15}m)` : 'Loading...'}
        onClose={() => setSelectedId(null)}
      >
        {detail && (
          <>
            <div className="drawer-kpi-row">
              <div className="mini-stat"><span>Lifecycle</span><b>{detail.lifecycle_status}</b></div>
              <div className="mini-stat"><span>Buckets</span><b>{detail.affected_buckets ?? 1} ({detail.duration_minutes ?? 15}m)</b></div>
              <div className="mini-stat"><span>SIP Errors</span><b className="c-red">{detail.calls_failed} ({(detail.error_rate * 100).toFixed(1)}%)</b></div>
              <div className="mini-stat"><span>Raw CDRs</span><b>{detail.related_cdr_count.toLocaleString()}</b></div>
            </div>

            <div className="callout">{detail.top_reason}</div>

            <RootCauseCard
              rootCause={detail.root_cause}
              windowSummary={detail.window_summary}
              timezone={prefs.timezone}
              showCarrierBreakdown
              onInspectCall={(callId) => {
                const target = detail
                setSelectedId(null)
                drillToLogs({
                  start: target.start_time ?? target.bucket_time,
                  end: target.end_time ?? target.bucket_end,
                  q: String(callId),
                })
              }}
            />

            <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              {detail.lifecycle_status === 'OPEN' && (
                <button className="btn sm" disabled={busy} onClick={() => transitionLifecycle(detail.incident_id, 'ACKNOWLEDGE')}>
                  <Check size={13} /> Acknowledge Case
                </button>
              )}
              {detail.lifecycle_status === 'RESOLVED' && (
                <button className="btn sm" disabled={busy} onClick={() => transitionLifecycle(detail.incident_id, 'REOPEN')}>
                  <RotateCcw size={13} /> Reopen Case
                </button>
              )}
              <button
                className="btn sm primary"
                onClick={() => {
                  const target = detail
                  const carrier = target.entity_type === 'CARRIER' ? target.entity_id : undefined
                  const errCode = target.error_code ?? undefined
                  setSelectedId(null)
                  askAI(
                    `Điều tra Incident #${target.incident_id} (${target.severity}, ${target.entity_id}${errCode ? `, mã lỗi ${errCode}` : ''}) và đề xuất SOP xử lý từ Neo4j Knowledge Graph`,
                    {
                      incidentId: String(target.incident_id),
                      carrier,
                      errorCode: errCode,
                      summary: `Incident #${target.incident_id} (${target.severity} · ${target.entity_id})`,
                    }
                  )
                }}
              >
                <Sparkles size={13} /> Investigate with AI
              </button>
              <button
                className="btn sm"
                onClick={() => {
                  const target = detail
                  setSelectedId(null)
                  drillToLogs({
                    start: target.start_time ?? target.bucket_time,
                    end: target.end_time ?? target.bucket_end,
                    carrier: target.entity_type === 'CARRIER' ? target.entity_id : 'All',
                  })
                }}
              >
                <FileSearch size={13} /> Drill Down to {detail.related_cdr_count.toLocaleString()} CDRs
              </button>
            </div>

            {(detail.member_anomalies?.length ?? 0) > 1 && (
              <>
                <h3 style={{ marginTop: 18 }}>Grouped Buckets Inside This Episode ({detail.member_anomalies!.length})</h3>
                <div className="table-wrap" style={{ maxHeight: 160, overflowY: 'auto' }}>
                  <table className="dense-table">
                    <thead>
                      <tr><th>Bucket</th><th>Calls</th><th>Errors</th><th>Rate</th><th>Verdict</th></tr>
                    </thead>
                    <tbody>
                      {detail.member_anomalies!.map((m) => (
                        <tr key={m.incident_id}>
                          <td>{formatShortTime(m.bucket_time, prefs.timezone)}</td>
                          <td>{m.calls_total}</td>
                          <td className="c-red">{m.calls_failed}</td>
                          <td>{(m.error_rate * 100).toFixed(1)}%</td>
                          <td><code>{m.review_label}</code></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}

            <h3 style={{ marginTop: 18 }}>Ground Truth Verdict &amp; Close Episode</h3>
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
                placeholder="Add root-cause note (propagates verdict to all buckets in this episode)..."
              />
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button className="btn danger sm" disabled={busy} onClick={() => submitReview(detail.incident_id, 'CONFIRMED')}>
                  <ShieldAlert size={13} /> Confirm &amp; Resolve ({detail.affected_buckets ?? 1})
                </button>
                <button className="btn success sm" disabled={busy} onClick={() => submitReview(detail.incident_id, 'FALSE_POSITIVE')}>
                  <XCircle size={13} /> False Positive &amp; Resolve
                </button>
                <button className="btn sm" disabled={busy} onClick={() => submitReview(detail.incident_id, 'INCONCLUSIVE')}>
                  <CheckCircle2 size={13} /> Inconclusive
                </button>
              </div>
            </div>

            <h3 style={{ marginTop: 18 }}>Episode Timeline</h3>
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
