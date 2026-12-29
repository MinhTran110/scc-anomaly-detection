import React, { useEffect, useState } from 'react'
import { CheckCircle2, FileSearch, RefreshCw, ShieldAlert, Sparkles, XCircle, Zap } from 'lucide-react'
import { apiFetch, buildFilterParams, formatShortTime, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { RootCauseCard } from '../components/RootCauseCard'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow, AnomalyWindowContextData, EarlyShadowOverviewData } from '../types'

const SHADOW_LABELS: Record<string, string> = {
  EARLY_1M_SHADOW: 'Fast SIP Burst (1m)',
  EARLY_5M_SHADOW: 'Sustained Burst (5m)',
  EARLY_15M_SHADOW: '15m Parity Check',
  AD2_DYNAMIC: 'Adaptive Baseline (AD2)',
  HST_RUNTIME_SHADOW: 'AI Pattern (HST)',
}

const REVIEW_LABELS: Record<string, string> = {
  CONFIRMED: 'Confirmed',
  FALSE_POSITIVE: 'Not an Issue',
  INCONCLUSIVE: 'Needs Check',
  UNREVIEWED: 'Unreviewed',
}

export function AnomaliesPage() {
  const { appliedFilters, refreshTick, triggerRefresh, drillToLogs, prefs, showToast, askAI } = useFilters()
  const [rows, setRows] = useState<AnomalyRow[]>([])
  const [earlyData, setEarlyData] = useState<EarlyShadowOverviewData | null>(null)
  const [classTab, setClassTab] = useState<'All' | 'OFFICIAL_BASELINE' | 'UNCERTAIN' | 'EARLY_SHADOW'>('All')
  const [earlyFilter, setEarlyFilter] = useState<string>('All')
  const [selected, setSelected] = useState<AnomalyRow | null>(null)
  const [contextData, setContextData] = useState<AnomalyWindowContextData | null>(null)
  const [contextLoading, setContextLoading] = useState(false)
  const [reviewer, setReviewer] = useState('noc_operator')
  const [reviewNote, setReviewNote] = useState('')
  const [reviewBusy, setReviewBusy] = useState(false)
  const [scanBusy, setScanBusy] = useState(false)

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters, {
      detector: appliedFilters.detector,
      review_label: appliedFilters.detectionStatus,
      classification: classTab === 'EARLY_SHADOW' ? 'All' : classTab,
      limit: 200,
    })
    Promise.all([
      apiFetch<AnomalyRow[]>(`/api/v1/anomalies?${qs}`),
      apiFetch<EarlyShadowOverviewData>('/api/v1/anomalies/early-shadow?limit=150'),
    ]).then(([anoms, early]) => {
      if (!active) return
      setRows(anoms)
      setEarlyData(early)
    })
    return () => {
      active = false
    }
  }, [appliedFilters, refreshTick, classTab])

  useEffect(() => {
    if (!selected) {
      setContextData(null)
      setReviewNote('')
      return
    }
    let active = true
    setContextLoading(true)
    apiFetch<AnomalyWindowContextData>(`/api/v1/anomalies/${selected.incident_id}/context`)
      .then((d) => {
        if (active) setContextData(d)
      })
      .catch(() => {
        if (active) setContextData(null)
      })
      .finally(() => {
        if (active) setContextLoading(false)
      })
    return () => {
      active = false
    }
  }, [selected?.incident_id, refreshTick])

  const submitBucketReview = async (label: 'CONFIRMED' | 'FALSE_POSITIVE' | 'INCONCLUSIVE') => {
    if (!selected) return
    setReviewBusy(true)
    try {
      const updated = await apiFetch<AnomalyWindowContextData>(`/api/v1/anomalies/${selected.incident_id}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          review_label: label,
          reviewer: reviewer.trim() || 'noc_operator',
          rationale: reviewNote.trim() || `Marked ${label} for 15m bucket #${selected.incident_id}`,
        }),
      })
      setContextData(updated)
      setSelected((prev) => (prev ? { ...prev, review_label: updated.review_label, classification: updated.classification } : null))
      setRows((prev) =>
        prev.map((r) =>
          r.incident_id === updated.incident_id
            ? { ...r, review_label: updated.review_label, classification: updated.classification }
            : r
        )
      )
      setReviewNote('')
      const epInfo = updated.parent_episode
        ? ` · Episode #${updated.parent_episode.incident_id}: ${updated.parent_episode.reviewed_buckets}/${updated.parent_episode.affected_buckets} (${updated.parent_episode.lifecycle_status})`
        : ''
      showToast(`15m Bucket #${updated.incident_id} → ${label}${epInfo}`)
      triggerRefresh()
    } finally {
      setReviewBusy(false)
    }
  }

  const triggerShadowScan = async () => {
    setScanBusy(true)
    try {
      const res = await apiFetch<{ early_alerts: number; ad2_alerts: number; hst_alerts: number; eval_duration_ms: number }>(
        '/api/v1/anomalies/early-shadow/run',
        { method: 'POST' }
      )
      showToast(
        `Shadow scan finished in ${res.eval_duration_ms}ms · Early 1m/5m/15m: ${res.early_alerts} · AD2: ${res.ad2_alerts} · HST: ${res.hst_alerts}`
      )
      triggerRefresh()
    } finally {
      setScanBusy(false)
    }
  }

  const counts = {
    official: rows.filter((r) => r.classification === 'OFFICIAL_BASELINE').length,
    shadow: rows.filter((r) => r.classification === 'SHADOW_ML').length,
    uncertain: rows.filter((r) => r.classification === 'UNCERTAIN').length,
    earlyTotal: earlyData?.alerts.length ?? 0,
  }

  const filteredEarlyAlerts = (earlyData?.alerts ?? []).filter(
    (a) => earlyFilter === 'All' || a.candidate_id === earlyFilter
  )

  return (
    <div>
      <div className="alert-banner info">
        <b>Separation Contract:</b> Official 15m SQL rule detections are strictly separated from shadow <b>Fast/Sustained SIP Burst (1m / 5m)</b>, <b>Adaptive Baseline (AD2)</b>, and <b>AI Pattern (HST)</b> signals. Shadow signals are NOT confirmed production alerts.
      </div>

      {/* Live 1m / 5m Early & AI Signal Strip */}
      {earlyData && (
        <div className="kpi-grid-4" style={{ marginBottom: 14 }}>
          <div
            className="kpi-card clickable"
            title="EARLY_1M_SHADOW · 60-second EventTimeAggregator burst detection"
            onClick={() => { setClassTab('EARLY_SHADOW'); setEarlyFilter('EARLY_1M_SHADOW') }}
          >
            <div className="kpi-head"><span>Fast SIP Burst (1m)</span><Zap size={13} className="c-amber" /></div>
            <strong>{earlyData.summary.early_1m.total}</strong>
            <small className="muted">{earlyData.summary.early_1m.open} open · 60s early detection</small>
          </div>
          <div
            className="kpi-card clickable"
            title="EARLY_5M_SHADOW · 5-minute persistence confirmation"
            onClick={() => { setClassTab('EARLY_SHADOW'); setEarlyFilter('EARLY_5M_SHADOW') }}
          >
            <div className="kpi-head"><span>Sustained Burst (5m)</span><Zap size={13} className="c-blue" /></div>
            <strong>{earlyData.summary.early_5m.total}</strong>
            <small className="muted">{earlyData.summary.early_5m.open} open · 5m confirmation</small>
          </div>
          <div
            className="kpi-card clickable"
            title="AD2_DYNAMIC (per-hour & per-carrier dynamic baseline) / HST_RUNTIME_SHADOW (streaming Half-Space Trees)"
            onClick={() => { setClassTab('EARLY_SHADOW'); setEarlyFilter('AD2_DYNAMIC') }}
          >
            <div className="kpi-head"><span>Adaptive Baseline / AI Pattern</span></div>
            <strong>{earlyData.summary.ad2_dynamic.total} / {earlyData.summary.hst_shadow.total}</strong>
            <small className="muted">Adaptive AD2 ({earlyData.summary.ad2_dynamic.total}) · AI HST ({earlyData.summary.hst_shadow.total})</small>
          </div>
          <div className="kpi-card" title="Median (P50) and 95th percentile evaluation time for the shadow pipeline">
            <div className="kpi-head"><span>AI &amp; Early Eval Latency</span></div>
            <strong>{earlyData.latency.eval_p50_ms.toFixed(1)} ms</strong>
            <small className="muted">P95: {earlyData.latency.eval_p95_ms.toFixed(1)} ms · {earlyData.latency.sample_count} samples</small>
          </div>
        </div>
      )}

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
        <div className="tab-strip" style={{ marginBottom: 0 }}>
          {(['All', 'OFFICIAL_BASELINE', 'UNCERTAIN', 'EARLY_SHADOW'] as const).map((t) => (
            <button key={t} className={classTab === t ? 'tab-btn active' : 'tab-btn'} onClick={() => setClassTab(t)}>
              {t === 'All' && `All 15m (${rows.length})`}
              {t === 'OFFICIAL_BASELINE' && `Official Rule (15m) (${counts.official})`}
              {t === 'UNCERTAIN' && `Uncertain (${counts.uncertain})`}
              {t === 'EARLY_SHADOW' && `Early & AI Signals (${counts.earlyTotal})`}
            </button>
          ))}
        </div>
        <button className="btn sm" disabled={scanBusy} onClick={triggerShadowScan} title="Re-run 1m/5m/15m Early + Adaptive AD2 + AI HST scan on live PostgreSQL data">
          <RefreshCw size={12} /> {scanBusy ? 'Scanning...' : 'Run Shadow Scan'}
        </button>
      </div>

      {classTab === 'EARLY_SHADOW' ? (
        <section className="widget">
          <div className="widget-head">
            <div>
              <h2>Early &amp; AI Signals (Fast 1m / 5m · Adaptive Baseline · AI Pattern)</h2>
              <p className="muted">Persisted in PostgreSQL shadow tables · Strictly SHADOW_ONLY (offline IsolationForest benchmark kept in 08. ML &amp; Drift)</p>
            </div>
            <select value={earlyFilter} onChange={(e) => setEarlyFilter(e.target.value)}>
              <option value="All">Source: All Signals</option>
              <option value="EARLY_1M_SHADOW">Fast SIP Burst (1m)</option>
              <option value="EARLY_5M_SHADOW">Sustained Burst (5m)</option>
              <option value="EARLY_15M_SHADOW">15m Parity Check</option>
              <option value="AD2_DYNAMIC">Adaptive Baseline (AD2)</option>
              <option value="HST_RUNTIME_SHADOW">AI Pattern (HST)</option>
            </select>
          </div>
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Detected Window</th>
                  <th>Detector / Window</th>
                  <th>State</th>
                  <th>Scope / Entity</th>
                  <th>Metric</th>
                  <th>Signal / Signature</th>
                  <th>Drill-Down</th>
                </tr>
              </thead>
              <tbody>
                {filteredEarlyAlerts.length === 0 ? (
                  <tr><td colSpan={7} className="muted">No shadow alerts recorded for this filter.</td></tr>
                ) : (
                  filteredEarlyAlerts.map((al) => (
                    <tr key={al.alert_key}>
                      <td style={{ whiteSpace: 'nowrap' }}>{formatTimestamp(al.first_detected_at, prefs.timezone)}</td>
                      <td>
                        <span
                          className={`pill ${al.candidate_id.includes('1M') ? 'amber' : al.candidate_id.includes('5M') ? 'blue' : 'purple'}`}
                          title={al.candidate_id}
                        >
                          {SHADOW_LABELS[al.candidate_id] ?? al.candidate_id}
                        </span>
                      </td>
                      <td>
                        <span className={`pill ${al.state === 'OPEN' ? 'red' : 'gray'}`}>{al.state}</span>
                      </td>
                      <td><b>{al.entity_id}</b> <span className="muted">({al.entity_type})</span></td>
                      <td><code>{al.metric}</code></td>
                      <td><code>{al.error_signature}</code></td>
                      <td>
                        <button
                          className="btn sm"
                          onClick={() =>
                            drillToLogs({
                              start: al.first_detected_at,
                              end: al.last_observed_at,
                              carrier: al.entity_type === 'CARRIER' ? al.entity_id : 'All',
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
      ) : (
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
                        <span
                          className={`pill ${a.classification === 'OFFICIAL_BASELINE' ? 'blue' : a.classification === 'SHADOW_ML' ? 'purple' : 'amber'}`}
                          title={a.classification}
                        >
                          {a.classification === 'OFFICIAL_BASELINE' ? 'Official Rule (15m)' : a.classification === 'SHADOW_ML' ? 'AI Signal (Shadow)' : 'Uncertain'}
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
                        <span
                          className={`pill ${a.review_label === 'CONFIRMED' ? 'red' : a.review_label === 'FALSE_POSITIVE' ? 'green' : a.review_label === 'INCONCLUSIVE' ? 'amber' : 'gray'}`}
                          title={a.review_label}
                        >
                          {REVIEW_LABELS[a.review_label] ?? a.review_label}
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
      )}

      <DetailDrawer
        open={Boolean(selected)}
        title={`Anomaly Evidence · #${selected?.incident_id ?? ''}`}
        subtitle={selected ? `${selected.detector_name} · ${selected.classification}` : ''}
        onClose={() => setSelected(null)}
      >
        {selected && (
          <>
            <div className="kv-list">
              <div className="kv-row">
                <span>Detection Window (15m)</span>
                <b>
                  {formatTimestamp(selected.bucket_time, prefs.timezone)} → {formatShortTime(selected.bucket_end, prefs.timezone)}
                </b>
              </div>
              <div className="kv-row"><span>Classification</span><b>{selected.classification === 'OFFICIAL_BASELINE' ? 'Official Rule (15m)' : selected.classification}</b></div>
              <div className="kv-row"><span>Severity</span><b>{selected.severity}</b></div>
              <div className="kv-row"><span>Scope / Entity</span><b>{selected.entity_type}: {selected.entity_id}</b></div>
              <div className="kv-row"><span>Error / Anomaly Type</span><code>{selected.error_code ?? '—'}</code></div>
              <div className="kv-row"><span>Score</span><code>{selected.anomaly_score ?? '—'}</code></div>
              <div className="kv-row">
                <span>Review Status</span>
                <span
                  className={`pill ${selected.review_label === 'CONFIRMED' ? 'red' : selected.review_label === 'FALSE_POSITIVE' ? 'green' : selected.review_label === 'INCONCLUSIVE' ? 'amber' : 'gray'}`}
                  title={selected.review_label}
                >
                  {REVIEW_LABELS[selected.review_label] ?? selected.review_label}
                </span>
              </div>
            </div>
            <div className="callout">{selected.top_reason}</div>

            {/* 15-Minute Exact Window Forensic Summary */}
            <h3 style={{ marginTop: 16 }}>15m Summary</h3>
            {contextLoading && !contextData ? (
              <div className="muted" style={{ fontSize: 12, padding: '6px 0' }}>Loading exact 15m telemetry…</div>
            ) : contextData?.window_summary ? (
              <>
                <div className="drawer-kpi-row">
                  <div className="mini-stat">
                    <span>Calls (15m)</span>
                    <b>{contextData.window_summary.calls_total.toLocaleString()}</b>
                  </div>
                  <div className="mini-stat">
                    <span>ASR %</span>
                    <b className="c-green">{contextData.window_summary.asr_pct.toFixed(1)}%</b>
                  </div>
                  <div className="mini-stat">
                    <span>SIP Errors</span>
                    <b className={contextData.window_summary.technical_failures > 0 ? 'c-red' : ''}>
                      {contextData.window_summary.technical_failures} ({contextData.window_summary.failure_rate_pct.toFixed(2)}%)
                    </b>
                  </div>
                  <div className="mini-stat">
                    <span>Avg Dur / Agents</span>
                    <b>{contextData.window_summary.avg_duration_s}s · {contextData.window_summary.active_agents}</b>
                  </div>
                </div>

                <div className="kv-list" style={{ marginTop: 10 }}>
                  <div className="kv-row">
                    <span>Carriers (15m)</span>
                    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                      {contextData.window_summary.carriers.length === 0 ? (
                        <span className="muted">No CDRs</span>
                      ) : (
                        contextData.window_summary.carriers.map((c) => (
                          <span key={c.carrier} className={`pill ${c.failure_rate_pct >= 5 ? 'red' : 'gray'}`}>
                            {c.carrier}: {c.calls_total} ({c.failure_rate_pct}% err)
                          </span>
                        ))
                      )}
                    </span>
                  </div>
                  <div className="kv-row">
                    <span>SIP Errors (15m)</span>
                    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                      {contextData.window_summary.sip_errors.length === 0 ? (
                        <span className="muted">None</span>
                      ) : (
                        contextData.window_summary.sip_errors.slice(0, 4).map((e, idx) => (
                          <code key={`${e.error_code}-${e.carrier}-${idx}`} className="pill red">
                            {e.error_code}@{e.carrier}: {e.count}
                          </code>
                        ))
                      )}
                    </span>
                  </div>
                  <div className="kv-row">
                    <span>Campaigns (15m)</span>
                    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                      {contextData.window_summary.campaigns.length === 0 ? (
                        <span className="muted">No linked campaign</span>
                      ) : (
                        contextData.window_summary.campaigns.slice(0, 3).map((c) => (
                          <span key={c.campaign_id} className="pill blue" title={c.campaign_name}>
                            #{c.campaign_id}: {c.calls_total} calls (ASR {c.asr_pct}%)
                          </span>
                        ))
                      )}
                    </span>
                  </div>
                  <div className="kv-row">
                    <span>Shadow Signals (15m)</span>
                    <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                      {contextData.window_summary.shadow_signals.length === 0 ? (
                        <span className="muted">None overlapping</span>
                      ) : (
                        contextData.window_summary.shadow_signals.slice(0, 4).map((s, idx) => (
                          <span key={`${s.candidate_id}-${idx}`} className="pill purple" title={`${s.candidate_id}: ${s.error_signature}`}>
                            {SHADOW_LABELS[s.candidate_id] ?? s.candidate_id} ({s.entity_id})
                          </span>
                        ))
                      )}
                    </span>
                  </div>
                </div>

                <RootCauseCard
                  rootCause={contextData.root_cause}
                  windowSummary={contextData.window_summary}
                  timezone={prefs.timezone}
                  onInspectCall={(callId) => {
                    const target = selected
                    setSelected(null)
                    drillToLogs({
                      start: target.bucket_time,
                      end: target.bucket_end,
                      q: String(callId),
                    })
                  }}
                />
              </>
            ) : (
              <div className="muted" style={{ fontSize: 12 }}>15m window summary unavailable.</div>
            )}

            {/* Direct Single-Bucket Review Bar */}
            <h3 style={{ marginTop: 16 }}>Quick Review</h3>
            <div className="review-form" style={{ marginTop: 8 }}>
              <div style={{ display: 'flex', gap: 8 }}>
                <input
                  type="text"
                  value={reviewer}
                  onChange={(e) => setReviewer(e.target.value)}
                  placeholder="Reviewer"
                  style={{ maxWidth: 150 }}
                />
                <input
                  type="text"
                  value={reviewNote}
                  onChange={(e) => setReviewNote(e.target.value)}
                  placeholder="Ghi chú ngắn (vd: Burst chiến dịch theo kế hoạch / Lỗi SIP trunk)..."
                  style={{ flex: 1 }}
                />
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  className="btn danger sm"
                  disabled={reviewBusy}
                  title="CONFIRMED · Xác nhận đây là sự cố thật"
                  onClick={() => void submitBucketReview('CONFIRMED')}
                >
                  <ShieldAlert size={13} /> Confirm Issue
                </button>
                <button
                  className="btn success sm"
                  disabled={reviewBusy}
                  title="FALSE_POSITIVE · Cảnh báo nhầm, lưu lượng bình thường hoặc chiến dịch chạy theo kế hoạch"
                  onClick={() => void submitBucketReview('FALSE_POSITIVE')}
                >
                  <XCircle size={13} /> Not an Issue
                </button>
                <button
                  className="btn sm"
                  disabled={reviewBusy}
                  title="INCONCLUSIVE · Chưa rõ nguyên nhân, cần kiểm tra thêm"
                  onClick={() => void submitBucketReview('INCONCLUSIVE')}
                >
                  <CheckCircle2 size={13} /> Needs Check
                </button>
              </div>
            </div>

            {contextData && contextData.reviews.length > 0 && (
              <div style={{ marginTop: 8, fontSize: 11.5 }} className="muted">
                Latest review: <b>{REVIEW_LABELS[contextData.reviews[0].review_label] ?? contextData.reviews[0].review_label}</b> by {contextData.reviews[0].reviewer} ({formatShortTime(contextData.reviews[0].submitted_at, prefs.timezone)}) — {contextData.reviews[0].rationale || 'no note'}
              </div>
            )}

            <h3 style={{ marginTop: 16 }}>Raw Evidence Snapshot (JSON)</h3>
            <pre className="json-viewer">{JSON.stringify(selected.evidence, null, 2)}</pre>
            <div style={{ marginTop: 16, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <button
                className="btn primary sm"
                onClick={() => {
                  const target = selected
                  const carrier = target.entity_type === 'CARRIER' ? target.entity_id : undefined
                  const errCode = target.error_code ?? undefined
                  setSelected(null)
                  askAI(
                    `Phân tích bất thường #${target.incident_id} (${target.severity}, ${target.entity_type}: ${target.entity_id}, loại ${errCode ?? 'UNKNOWN'}, ${target.calls_total} cuộc gọi, tỷ lệ lỗi ${(target.error_rate * 100).toFixed(1)}%, score ${target.anomaly_score ?? 'n/a'}) lúc ${formatTimestamp(target.bucket_time, prefs.timezone)} và đề xuất hành động xử lý`,
                    {
                      incidentId: String(target.incident_id),
                      carrier,
                      errorCode: errCode,
                      summary: `Anomaly #${target.incident_id} (${target.severity} · ${target.entity_id} · ${errCode ?? 'ANOMALY'})`,
                    }
                  )
                }}
              >
                <Sparkles size={13} /> Investigate with AI
              </button>
              <button
                className="btn sm"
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
                <FileSearch size={13} /> Inspect Related Raw CDRs in Logs &amp; Traces
              </button>
            </div>
          </>
        )}
      </DetailDrawer>
    </div>
  )
}
