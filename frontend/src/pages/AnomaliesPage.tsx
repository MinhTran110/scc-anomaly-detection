import React, { useEffect, useState } from 'react'
import { FileSearch, RefreshCw, Zap } from 'lucide-react'
import { apiFetch, buildFilterParams, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow, EarlyShadowOverviewData } from '../types'

export function AnomaliesPage() {
  const { appliedFilters, refreshTick, triggerRefresh, drillToLogs, prefs, showToast } = useFilters()
  const [rows, setRows] = useState<AnomalyRow[]>([])
  const [earlyData, setEarlyData] = useState<EarlyShadowOverviewData | null>(null)
  const [classTab, setClassTab] = useState<'All' | 'OFFICIAL_BASELINE' | 'SHADOW_ML' | 'UNCERTAIN' | 'EARLY_SHADOW'>('All')
  const [earlyFilter, setEarlyFilter] = useState<string>('All')
  const [selected, setSelected] = useState<AnomalyRow | null>(null)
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
        <b>Separation Contract:</b> Official P1.4 statistical baseline anomalies (15m SQL) are strictly separated from experimental <b>Early Streaming Shadow (1m / 5m / 15m)</b>, <b>AD2 Dynamic</b>, and <b>HST / ML Shadow</b> detections. Shadow signals are NOT confirmed production alerts.
      </div>

      {/* Live 1m / 5m / 15m Early Shadow Strip */}
      {earlyData && (
        <div className="kpi-grid-4" style={{ marginBottom: 14 }}>
          <div className="kpi-card clickable" onClick={() => { setClassTab('EARLY_SHADOW'); setEarlyFilter('EARLY_1M_SHADOW') }}>
            <div className="kpi-head"><span>Early 1m Signals (60s)</span><Zap size={13} className="c-amber" /></div>
            <strong>{earlyData.summary.early_1m.total}</strong>
            <small className="muted">{earlyData.summary.early_1m.open} open · Bytewax 1m contract</small>
          </div>
          <div className="kpi-card clickable" onClick={() => { setClassTab('EARLY_SHADOW'); setEarlyFilter('EARLY_5M_SHADOW') }}>
            <div className="kpi-head"><span>Early 5m Signals (Persistence)</span><Zap size={13} className="c-blue" /></div>
            <strong>{earlyData.summary.early_5m.total}</strong>
            <small className="muted">{earlyData.summary.early_5m.open} open · 5m confirmation</small>
          </div>
          <div className="kpi-card clickable" onClick={() => { setClassTab('EARLY_SHADOW'); setEarlyFilter('AD2_DYNAMIC') }}>
            <div className="kpi-head"><span>AD2 Dynamic / HST Shadow</span></div>
            <strong>{earlyData.summary.ad2_dynamic.total} / {earlyData.summary.hst_shadow.total}</strong>
            <small className="muted">Live AD2 ({earlyData.summary.ad2_dynamic.total}) · HST ({earlyData.summary.hst_shadow.total})</small>
          </div>
          <div className="kpi-card">
            <div className="kpi-head"><span>Shadow Eval Latency (P50 / P95)</span></div>
            <strong>{earlyData.latency.eval_p50_ms.toFixed(1)} ms</strong>
            <small className="muted">P95: {earlyData.latency.eval_p95_ms.toFixed(1)} ms · {earlyData.latency.sample_count} samples</small>
          </div>
        </div>
      )}

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
        <div className="tab-strip" style={{ marginBottom: 0 }}>
          {(['All', 'OFFICIAL_BASELINE', 'SHADOW_ML', 'UNCERTAIN', 'EARLY_SHADOW'] as const).map((t) => (
            <button key={t} className={classTab === t ? 'tab-btn active' : 'tab-btn'} onClick={() => setClassTab(t)}>
              {t === 'All' && `All 15m (${rows.length})`}
              {t === 'OFFICIAL_BASELINE' && `Official Baseline (${counts.official})`}
              {t === 'SHADOW_ML' && `Shadow ML (${counts.shadow})`}
              {t === 'UNCERTAIN' && `Uncertain (${counts.uncertain})`}
              {t === 'EARLY_SHADOW' && `Early 1m/5m & HST/AD2 (${counts.earlyTotal})`}
            </button>
          ))}
        </div>
        <button className="btn sm" disabled={scanBusy} onClick={triggerShadowScan} title="Re-run 1m/5m/15m Event-Time + AD2 + HST shadow scan on live PostgreSQL data">
          <RefreshCw size={12} /> {scanBusy ? 'Scanning...' : 'Run Shadow Scan'}
        </button>
      </div>

      {classTab === 'EARLY_SHADOW' ? (
        <section className="widget">
          <div className="widget-head">
            <div>
              <h2>Early Detection (1m / 5m / 15m) &amp; Live Shadow Alerts (AD2 / HST)</h2>
              <p className="muted">Persisted in canonical migration 008 tables (<code>detection_shadow_alerts</code>, <code>detection_shadow_state</code>, <code>detection_latency_samples</code>) · Strictly SHADOW_ONLY</p>
            </div>
            <select value={earlyFilter} onChange={(e) => setEarlyFilter(e.target.value)}>
              <option value="All">Source: All Shadow</option>
              <option value="EARLY_1M_SHADOW">EARLY_1M_SHADOW (1 min)</option>
              <option value="EARLY_5M_SHADOW">EARLY_5M_SHADOW (5 min)</option>
              <option value="EARLY_15M_SHADOW">EARLY_15M_SHADOW (15 min parity)</option>
              <option value="AD2_DYNAMIC">AD2_DYNAMIC (rolling temporal)</option>
              <option value="HST_RUNTIME_SHADOW">HST_RUNTIME_SHADOW (prequential)</option>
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
                        <span className={`pill ${al.candidate_id.includes('1M') ? 'amber' : al.candidate_id.includes('5M') ? 'blue' : 'purple'}`}>
                          {al.candidate_id}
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
                <FileSearch size={13} /> Inspect Related Raw CDRs in Logs &amp; Traces
              </button>
            </div>
          </>
        )}
      </DetailDrawer>
    </div>
  )
}
