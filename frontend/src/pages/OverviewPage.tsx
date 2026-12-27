import React, { useEffect, useMemo, useState } from 'react'
import { Activity, AlertTriangle, ArrowUpRight, CheckCircle2, Clock, Radio, ShieldAlert } from 'lucide-react'
import { apiFetch, buildFilterParams, formatShortTime, formatTimestamp } from '../api'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow, BucketRow, CarrierRow, HealthData, SummaryData } from '../types'

export function OverviewPage({ health }: { health: HealthData | null }) {
  const { appliedFilters, refreshTick, setPage, drillToLogs, drillToCarrier, prefs } = useFilters()
  const [summary, setSummary] = useState<SummaryData | null>(null)
  const [buckets, setBuckets] = useState<BucketRow[]>([])
  const [carriers, setCarriers] = useState<CarrierRow[]>([])
  const [anomalies, setAnomalies] = useState<AnomalyRow[]>([])
  const [err, setErr] = useState('')

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters)
    const anomQs = buildFilterParams(appliedFilters, {
      detector: appliedFilters.detector,
      review_label: appliedFilters.detectionStatus,
      limit: 8,
    })
    Promise.all([
      apiFetch<SummaryData>(`/api/v1/operations/summary?${qs}`),
      apiFetch<BucketRow[]>(`/api/v1/operations/timeseries?${qs}`),
      apiFetch<CarrierRow[]>(`/api/v1/carriers/observations?${qs}`),
      apiFetch<AnomalyRow[]>(`/api/v1/anomalies?${anomQs}`),
    ])
      .then(([s, b, c, a]) => {
        if (!active) return
        setSummary(s)
        setBuckets(b)
        setCarriers(c)
        setAnomalies(a)
        setErr('')
      })
      .catch((e) => active && setErr(String(e)))
    return () => {
      active = false
    }
  }, [appliedFilters, refreshTick])

  const volumeOption = useMemo(() => {
    const times = buckets.map((b) => formatShortTime(b.bucket_time, prefs.timezone))
    return {
      grid: { left: 48, right: 48, top: 28, bottom: 52 },
      tooltip: { trigger: 'axis' as const },
      legend: { top: 0, textStyle: { fontSize: 11 } },
      dataZoom: [
        { type: 'inside' as const },
        { type: 'slider' as const, height: 18, bottom: 6 },
      ],
      xAxis: { type: 'category' as const, data: times },
      yAxis: [
        { type: 'value' as const, name: 'Calls' },
        { type: 'value' as const, name: 'Error %', max: (v: { max: number }) => Math.max(10, Math.ceil(v.max * 1.2)) },
      ],
      series: [
        {
          name: 'Call Volume',
          type: 'bar' as const,
          data: buckets.map((b) => ({
            value: b.calls_total,
            itemStyle: {
              color: b.severities.includes('P1')
                ? '#ef4444'
                : b.severities.includes('P2')
                ? '#f59e0b'
                : b.severities.includes('ML_RISK')
                ? '#8b5cf6'
                : '#3b82f6',
            },
          })),
        },
        {
          name: 'Baseline Mean',
          type: 'line' as const,
          smooth: true,
          symbol: 'none',
          lineStyle: { type: 'dashed' as const, color: '#94a3b8', width: 1.5 },
          data: buckets.map((b) => b.baseline_mean),
        },
        {
          name: 'Failure Rate %',
          type: 'line' as const,
          yAxisIndex: 1,
          smooth: true,
          symbol: 'circle',
          symbolSize: 5,
          lineStyle: { color: '#ef4444', width: 2 },
          itemStyle: { color: '#ef4444' },
          data: buckets.map((b) => b.failure_rate_pct),
        },
      ],
    }
  }, [buckets, prefs.timezone])

  const activeTotal = (summary?.incidents.P1 ?? 0) + (summary?.incidents.P2 ?? 0) + (summary?.incidents.ML_RISK ?? 0)

  return (
    <div>
      {err && <div className="alert-banner danger">{err}</div>}

      <div className="kpi-grid-6">
        <button className="kpi-card clickable" onClick={() => setPage('analytics')}>
          <div className="kpi-head"><span>Total Calls</span><ArrowUpRight size={13} /></div>
          <strong>{(summary?.calls_total ?? 0).toLocaleString()}</strong>
          <small className="muted">{summary?.buckets ?? 0} 15m buckets</small>
        </button>

        <button className="kpi-card clickable" onClick={() => setPage('analytics')}>
          <div className="kpi-head"><span>Answered Calls</span><CheckCircle2 size={13} className="c-green" /></div>
          <strong>{(summary?.calls_answered ?? 0).toLocaleString()}</strong>
          <small className="c-green">ASR {(summary?.asr_pct ?? 0).toFixed(1)}%</small>
        </button>

        <button className="kpi-card clickable" onClick={() => setPage('carriers')}>
          <div className="kpi-head"><span>Technical Failure Rate</span><AlertTriangle size={13} className="c-red" /></div>
          <strong className={(summary?.failure_rate_pct ?? 0) > 5 ? 'c-red' : ''}>
            {(summary?.failure_rate_pct ?? 0).toFixed(2)}%
          </strong>
          <small className="muted">{(summary?.technical_failures ?? 0).toLocaleString()} SIP errors</small>
        </button>

        <button className="kpi-card clickable" onClick={() => setPage('carriers')}>
          <div className="kpi-head"><span>Connection Rate</span><Radio size={13} className="c-blue" /></div>
          <strong>{(summary?.connection_rate_pct ?? 0).toFixed(1)}%</strong>
          <small className="muted">Avg duration {(summary?.avg_duration ?? 0).toFixed(1)}s</small>
        </button>

        <button className="kpi-card clickable" onClick={() => setPage('anomalies')}>
          <div className="kpi-head"><span>Active Anomalies</span><ShieldAlert size={13} className="c-amber" /></div>
          <strong className={activeTotal > 0 ? 'c-amber' : 'c-green'}>{activeTotal}</strong>
          <small className="muted">
            P1: {summary?.incidents.P1 ?? 0} · P2: {summary?.incidents.P2 ?? 0} · ML: {summary?.incidents.ML_RISK ?? 0}
          </small>
        </button>

        <button className="kpi-card clickable" onClick={() => setPage('data-quality')}>
          <div className="kpi-head"><span>Data Freshness</span><Clock size={13} className="c-blue" /></div>
          <strong style={{ fontSize: 17 }}>{formatShortTime(summary?.latest_event_time, prefs.timezone)}</strong>
          <small className="muted">
            Baseline: <code>{summary?.active_baseline_version ?? '—'}</code>
          </small>
        </button>
      </div>

      <div className="grid-12">
        <section className="widget span-8">
          <div className="widget-head">
            <div>
              <h2>Call Volume & Technical Failure Rate Trend</h2>
              <p className="muted">Click any 15-minute bar to drill down directly into raw CDRs in Logs & Traces</p>
            </div>
            <span className="pill blue">OFFICIAL SQL AGGREGATION</span>
          </div>
          <EChartBox
            option={volumeOption}
            height={300}
            onPointClick={(p) => {
              if (typeof p.dataIndex === 'number' && buckets[p.dataIndex]) {
                const b = buckets[p.dataIndex]
                const end = new Date(new Date(b.bucket_time).getTime() + 15 * 60 * 1000).toISOString()
                drillToLogs({ start: b.bucket_time, end })
              }
            }}
          />
        </section>

        <section className="widget span-4">
          <div className="widget-head">
            <div>
              <h2>System & Pipeline Status</h2>
              <p className="muted">Live telemetry & reconciliation</p>
            </div>
            <button className="btn sm" onClick={() => setPage('system-health')}>Details</button>
          </div>
          <div className="kv-list">
            <div className="kv-row"><span>Backend API</span><b className="c-green">{health?.status ?? '—'}</b></div>
            <div className="kv-row"><span>Storage Mode</span><code>{health?.storage_backend ?? '—'}</code></div>
            <div className="kv-row"><span>Raw CDR Records</span><b>{(health?.counts.calls_stream ?? 0).toLocaleString()}</b></div>
            <div className="kv-row"><span>15m Aggregate Buckets</span><b>{(health?.counts.call_timeseries ?? 0).toLocaleString()}</b></div>
            <div className="kv-row">
              <span>Raw ↔ Mart Reconcile</span>
              <span className={health?.reconciliation.mismatch_count === 0 ? 'pill green' : 'pill red'}>
                {health?.reconciliation.status ?? '—'} ({health?.reconciliation.mismatch_count ?? 0})
              </span>
            </div>
            <div className="kv-row"><span>ML Engine (Shadow)</span><b>{health?.ml_inference_ready ? 'Ready (<2ms)' : 'Unavailable'}</b></div>
            <div className="kv-row"><span>Latest Event</span><b>{formatTimestamp(summary?.latest_event_time, prefs.timezone)}</b></div>
          </div>
        </section>

        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Carrier Performance</h2>
              <p className="muted">Click a carrier row to open full carrier drill-down</p>
            </div>
            <button className="btn sm" onClick={() => setPage('carriers')}>All Carriers</button>
          </div>
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Carrier</th>
                  <th>Calls</th>
                  <th>Conn %</th>
                  <th>Failure %</th>
                  <th>Avg Dur</th>
                </tr>
              </thead>
              <tbody>
                {carriers.map((c) => (
                  <tr key={c.carrier} className="clickable-row" onClick={() => drillToCarrier(c.carrier)}>
                    <td><b>{c.carrier}</b></td>
                    <td>{c.calls_total.toLocaleString()}</td>
                    <td>{c.connection_rate_pct.toFixed(1)}%</td>
                    <td className={c.failure_rate > 5 ? 'c-red' : c.failure_rate > 2.5 ? 'c-amber' : 'c-green'}>
                      <b>{c.failure_rate.toFixed(2)}%</b>
                    </td>
                    <td>{c.avg_duration.toFixed(1)}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Recent Anomalies</h2>
              <p className="muted">Official baseline vs Shadow ML clearly distinguished</p>
            </div>
            <button className="btn sm" onClick={() => setPage('anomalies')}>View All</button>
          </div>
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Severity</th>
                  <th>Class</th>
                  <th>Entity / Error</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {anomalies.length === 0 ? (
                  <tr><td colSpan={5} className="muted">No anomalies detected in selected filter window.</td></tr>
                ) : (
                  anomalies.map((a) => (
                    <tr
                      key={a.incident_id}
                      className="clickable-row"
                      onClick={() => drillToLogs({ start: a.bucket_time, end: a.bucket_end, carrier: a.entity_type === 'CARRIER' ? a.entity_id : 'All' })}
                    >
                      <td>{formatShortTime(a.bucket_time, prefs.timezone)}</td>
                      <td>
                        <span className={`pill ${a.severity === 'P1' ? 'red' : a.severity === 'P2' ? 'amber' : 'purple'}`}>
                          {a.severity}
                        </span>
                      </td>
                      <td>
                        <span className={`pill ${a.classification === 'OFFICIAL_BASELINE' ? 'blue' : 'gray'}`}>
                          {a.classification === 'OFFICIAL_BASELINE' ? 'OFFICIAL' : 'SHADOW ML'}
                        </span>
                      </td>
                      <td><b>{a.entity_id}</b> · <code>{a.error_code ?? '—'}</code></td>
                      <td><span className="pill gray">{a.review_label}</span></td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  )
}
