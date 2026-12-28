import React, { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, ArrowUpRight, CheckCircle2, Clock, Radio, ShieldAlert } from 'lucide-react'
import { apiFetch, buildFilterParams, formatShortTime } from '../api'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { AnomalyRow, BucketRow, CarrierRow, SummaryData } from '../types'

export function OverviewPage() {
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
      grid: { left: 54, right: 54, top: 48, bottom: 54 },
      tooltip: {
        trigger: 'axis' as const,
        formatter: (params: unknown) => {
          const list = Array.isArray(params) ? params : [params]
          const first = list[0] as { dataIndex?: number; axisValueLabel?: string } | undefined
          const idx = typeof first?.dataIndex === 'number' ? first.dataIndex : -1
          const b = idx >= 0 ? buckets[idx] : undefined
          if (!b) return ''
          const status = b.severities.includes('P1')
            ? '<span style="color:#ef4444;font-weight:700">P1 CRITICAL</span>'
            : b.severities.includes('P2')
            ? '<span style="color:#f59e0b;font-weight:700">P2 SPIKE</span>'
            : b.severities.includes('ML_RISK')
            ? '<span style="color:#8b5cf6;font-weight:700">ML RISK</span>'
            : '<span style="color:#10b981;font-weight:600">NORMAL</span>'
          const topErr =
            b.calls_failed > 0 && (b.failed_carrier !== '-' || b.specific_error !== '-')
              ? `<div style="margin-top:4px;padding-top:4px;border-top:1px solid rgba(148,163,184,0.25);font-size:11px">Top SIP Error: <b>${b.failed_carrier}</b> · <code>${b.specific_error}</code></div>`
              : ''
          return [
            `<div style="min-width:220px;line-height:1.55">`,
            `<div style="display:flex;justify-content:space-between;gap:12px;margin-bottom:4px;font-weight:600"><span>${first?.axisValueLabel ?? ''}</span>${status}</div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#3b82f6;margin-right:6px"></span>Call Volume</span><b>${b.calls_total.toLocaleString()} calls</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px;font-size:11.5px;opacity:0.85;padding-left:14px"><span>Answered / Connected</span><span>${b.calls_answered.toLocaleString()} / ${b.calls_connected.toLocaleString()}</span></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#94a3b8;margin-right:6px"></span>Baseline Mean (Hour Avg)</span><b>${Math.round(b.baseline_mean).toLocaleString()}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px;font-size:11.5px;opacity:0.85;padding-left:14px"><span>P2 Upper Limit (2.5σ)</span><span>${Math.round(b.baseline_upper).toLocaleString()}</span></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#ef4444;margin-right:6px"></span>Technical Failures</span><b style="color:${b.calls_failed > 0 ? '#ef4444' : 'inherit'}">${b.calls_failed.toLocaleString()} SIP errors (${b.failure_rate_pct.toFixed(2)}%)</b></div>`,
            topErr,
            `</div>`,
          ].join('')
        },
      },
      legend: { top: 4, itemGap: 18, textStyle: { fontSize: 11.5 } },
      dataZoom: [
        { type: 'inside' as const },
        { type: 'slider' as const, height: 18, bottom: 6 },
      ],
      xAxis: { type: 'category' as const, data: times },
      yAxis: [
        { type: 'value' as const, name: 'Calls', nameGap: 14 },
        { type: 'value' as const, name: 'Error %', nameGap: 14, max: (v: { max: number }) => Math.max(10, Math.ceil(v.max * 1.2)) },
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
        <section className="widget span-12">
          <div className="widget-head">
            <div>
              <h2>Call Volume & Technical Failure Rate Trend</h2>
              <p className="muted">Click any 15-minute bar to drill down directly into raw CDRs in Logs & Traces · Blue: Normal · Amber: P2 · Red: P1 · Purple: ML Risk</p>
            </div>
            <span className="pill blue">OFFICIAL SQL AGGREGATION</span>
          </div>
          <EChartBox
            option={volumeOption}
            height={340}
            onPointClick={(p) => {
              if (typeof p.dataIndex === 'number' && buckets[p.dataIndex]) {
                const b = buckets[p.dataIndex]
                const end = new Date(new Date(b.bucket_time).getTime() + 15 * 60 * 1000).toISOString()
                drillToLogs({ start: b.bucket_time, end })
              }
            }}
          />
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
