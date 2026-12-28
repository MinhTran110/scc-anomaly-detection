import React, { useEffect, useMemo, useState } from 'react'
import { ExternalLink, FileSearch } from 'lucide-react'
import { apiFetch, buildFilterParams, formatShortTime } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { CarrierDetailData, CarrierRow, ErrorRow } from '../types'

export function CarriersPage() {
  const {
    appliedFilters,
    refreshTick,
    selectedCarrierForDetail,
    setSelectedCarrierForDetail,
    drillToLogs,
    prefs,
  } = useFilters()
  const [carriers, setCarriers] = useState<CarrierRow[]>([])
  const [errors, setErrors] = useState<ErrorRow[]>([])
  const [detail, setDetail] = useState<CarrierDetailData | null>(null)

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters)
    Promise.all([
      apiFetch<CarrierRow[]>(`/api/v1/carriers/observations?${qs}`),
      apiFetch<ErrorRow[]>(`/api/v1/errors/breakdown?${qs}`),
    ]).then(([c, e]) => {
      if (!active) return
      setCarriers(c)
      setErrors(e)
    })
    return () => {
      active = false
    }
  }, [appliedFilters, refreshTick])

  useEffect(() => {
    if (!selectedCarrierForDetail) {
      setDetail(null)
      return
    }
    let active = true
    const qs = buildFilterParams(appliedFilters)
    apiFetch<CarrierDetailData>(`/api/v1/carriers/${encodeURIComponent(selectedCarrierForDetail)}/detail?${qs}`).then(
      (d) => active && setDetail(d)
    )
    return () => {
      active = false
    }
  }, [selectedCarrierForDetail, appliedFilters, refreshTick])

  const ranked = useMemo(() => {
    return [...carriers].sort((a, b) => a.failure_rate - b.failure_rate || b.connection_rate_pct - a.connection_rate_pct)
  }, [carriers])

  const compareOption = useMemo(
    () => ({
      grid: { left: 48, right: 48, top: 28, bottom: 32 },
      tooltip: { trigger: 'axis' as const },
      legend: { top: 0 },
      xAxis: { type: 'category' as const, data: carriers.map((c) => c.carrier) },
      yAxis: [
        { type: 'value' as const, name: 'Calls' },
        { type: 'value' as const, name: 'Failure %' },
      ],
      series: [
        { name: 'Total Calls', type: 'bar' as const, data: carriers.map((c) => c.calls_total), itemStyle: { color: '#3b82f6' } },
        { name: 'Technical Failures', type: 'bar' as const, data: carriers.map((c) => c.technical_failures), itemStyle: { color: '#ef4444' } },
        { name: 'Failure Rate %', type: 'line' as const, yAxisIndex: 1, data: carriers.map((c) => c.failure_rate), itemStyle: { color: '#f59e0b' } },
      ],
    }),
    [carriers]
  )

  const errPieOption = useMemo(() => {
    const byCode: Record<string, number> = {}
    for (const e of errors) byCode[e.error_code] = (byCode[e.error_code] ?? 0) + e.calls_failed
    return {
      tooltip: { trigger: 'item' as const },
      legend: { bottom: 0, textStyle: { fontSize: 10 } },
      series: [
        {
          name: 'SIP Error Code',
          type: 'pie' as const,
          radius: ['42%', '70%'],
          center: ['50%', '43%'],
          data: Object.entries(byCode).map(([name, value]) => ({ name, value })),
        },
      ],
    }
  }, [errors])

  const detailTrendOption = useMemo(() => {
    const ts = detail?.timeseries ?? []
    return {
      grid: { left: 44, right: 40, top: 24, bottom: 32 },
      tooltip: {
        trigger: 'axis' as const,
        formatter: (params: unknown) => {
          const list = Array.isArray(params) ? params : [params]
          const first = list[0] as { dataIndex?: number; axisValueLabel?: string } | undefined
          const idx = typeof first?.dataIndex === 'number' ? first.dataIndex : -1
          const b = idx >= 0 ? ts[idx] : undefined
          if (!b) return ''
          return [
            `<div style="min-width:195px;line-height:1.55">`,
            `<div style="font-weight:600;margin-bottom:4px">${first?.axisValueLabel ?? ''}</div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span>Calls</span><b>${b.calls_total.toLocaleString()}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span>Technical Failures</span><b style="color:${b.calls_failed > 0 ? '#ef4444' : 'inherit'}">${b.calls_failed.toLocaleString()} SIP errors (${b.failure_rate_pct.toFixed(2)}%)</b></div>`,
            `</div>`,
          ].join('')
        },
      },
      xAxis: { type: 'category' as const, data: ts.map((b) => formatShortTime(b.bucket_time, prefs.timezone)) },
      yAxis: [{ type: 'value' as const, name: 'Calls' }, { type: 'value' as const, name: 'Err %' }],
      series: [
        { name: 'Calls', type: 'bar' as const, data: ts.map((b) => b.calls_total), itemStyle: { color: '#3b82f6' } },
        { name: 'Failure %', type: 'line' as const, yAxisIndex: 1, data: ts.map((b) => b.failure_rate_pct), itemStyle: { color: '#ef4444' } },
      ],
    }
  }, [detail, prefs.timezone])

  return (
    <div>
      <div className="grid-12">
        <section className="widget span-7">
          <div className="widget-head">
            <div>
              <h2>Carrier Volume vs Failure Rate Comparison</h2>
              <p className="muted">Click any carrier bar or row below to inspect historical trend and errors</p>
            </div>
          </div>
          <EChartBox
            option={compareOption}
            height={260}
            onPointClick={(p) => p.name && setSelectedCarrierForDetail(p.name)}
          />
        </section>

        <section className="widget span-5">
          <div className="widget-head">
            <div>
              <h2>Technical Error Distribution</h2>
              <p className="muted">Canonical SIP technical failures (`call_timeseries_error_detail`)</p>
            </div>
          </div>
          <EChartBox option={errPieOption} height={260} />
        </section>

        <section className="widget span-12">
          <div className="widget-head">
            <div>
              <h2>Carrier Performance Ranking</h2>
              <p className="muted">Ranked by lowest technical failure rate and highest connection rate</p>
            </div>
            <span className="pill blue">{ranked.length} CARRIERS</span>
          </div>
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Rank</th>
                  <th>Carrier</th>
                  <th>Total Calls</th>
                  <th>Answered (ASR)</th>
                  <th>Connection Rate</th>
                  <th>Technical Failures</th>
                  <th>Failure Rate</th>
                  <th>Avg Duration</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {ranked.map((c, idx) => (
                  <tr key={c.carrier} className="clickable-row" onClick={() => setSelectedCarrierForDetail(c.carrier)}>
                    <td><b>#{idx + 1}</b></td>
                    <td><b>{c.carrier}</b></td>
                    <td>{c.calls_total.toLocaleString()}</td>
                    <td>{c.calls_answered.toLocaleString()} ({c.asr_pct.toFixed(1)}%)</td>
                    <td>{c.connection_rate_pct.toFixed(1)}%</td>
                    <td>{c.technical_failures.toLocaleString()}</td>
                    <td className={c.failure_rate > 5 ? 'c-red' : c.failure_rate > 2.5 ? 'c-amber' : 'c-green'}>
                      <b>{c.failure_rate.toFixed(2)}%</b>
                    </td>
                    <td>{c.avg_duration.toFixed(1)}s</td>
                    <td onClick={(e) => e.stopPropagation()}>
                      <button className="btn sm" onClick={() => setSelectedCarrierForDetail(c.carrier)}>
                        <ExternalLink size={12} /> Inspect
                      </button>{' '}
                      <button className="btn sm" onClick={() => drillToLogs({ carrier: c.carrier })}>
                        <FileSearch size={12} /> Logs
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <DetailDrawer
        open={Boolean(selectedCarrierForDetail)}
        title={`Carrier Detail · ${selectedCarrierForDetail ?? ''}`}
        subtitle="Historical 15m trend, SIP error codes, and related anomalies"
        onClose={() => setSelectedCarrierForDetail(null)}
      >
        {detail?.summary && (
          <div className="drawer-kpi-row">
            <div className="mini-stat"><span>Calls</span><b>{detail.summary.calls_total.toLocaleString()}</b></div>
            <div className="mini-stat"><span>Failure Rate</span><b className="c-red">{detail.summary.failure_rate.toFixed(2)}%</b></div>
            <div className="mini-stat"><span>Conn Rate</span><b className="c-green">{detail.summary.connection_rate_pct.toFixed(1)}%</b></div>
            <div className="mini-stat"><span>Avg Dur</span><b>{detail.summary.avg_duration.toFixed(1)}s</b></div>
          </div>
        )}
        <h3>Historical Trend (15m Buckets)</h3>
        <EChartBox option={detailTrendOption} height={220} />

        <h3 style={{ marginTop: 18 }}>Error Code Breakdown</h3>
        <table className="dense-table">
          <thead>
            <tr><th>Error Code</th><th>Failures</th><th>Buckets</th></tr>
          </thead>
          <tbody>
            {(detail?.errors ?? []).map((e) => (
              <tr key={e.error_code}>
                <td><code>{e.error_code}</code></td>
                <td className="c-red"><b>{e.calls_failed}</b></td>
                <td>{e.affected_buckets}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <div style={{ marginTop: 16 }}>
          <button
            className="btn primary sm"
            onClick={() => {
              const c = selectedCarrierForDetail ?? 'All'
              setSelectedCarrierForDetail(null)
              drillToLogs({ carrier: c })
            }}
          >
            <FileSearch size={13} /> Open {selectedCarrierForDetail} CDRs in Log Explorer
          </button>
        </div>
      </DetailDrawer>
    </div>
  )
}
