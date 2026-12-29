import React, { useEffect, useMemo, useState } from 'react'
import { Download } from 'lucide-react'
import { apiFetch, buildFilterParams, formatShortTime } from '../api'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type {
  BucketRow,
  BusinessWorkbenchData,
  DurationAnalyticsData,
  ErrorRow,
  HeatmapCompareData,
} from '../types'

type Granularity = '15m' | '1h' | '1d'
type GoldenSort = 'score' | 'asr' | 'volume' | 'hour'

export function AnalyticsPage() {
  const { appliedFilters, refreshTick, drillToLogs, prefs, showToast } = useFilters()
  const [buckets, setBuckets] = useState<BucketRow[]>([])
  const [heatmapData, setHeatmapData] = useState<HeatmapCompareData | null>(null)
  const [durationData, setDurationData] = useState<DurationAnalyticsData | null>(null)
  const [workbench, setWorkbench] = useState<BusinessWorkbenchData | null>(null)
  const [errors, setErrors] = useState<ErrorRow[]>([])
  const [heatmapMetric, setHeatmapMetric] = useState<'volume' | 'error_rate'>('volume')
  const [granularity, setGranularity] = useState<Granularity>('15m')
  const [campaignFilter, setCampaignFilter] = useState<string>('All')
  const [carrierMetric, setCarrierMetric] = useState<'failure_rate_pct' | 'asr_pct'>('failure_rate_pct')
  const [goldenSort, setGoldenSort] = useState<GoldenSort>('score')

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters)
    const syncParams = new URLSearchParams(qs)
    if (campaignFilter !== 'All') syncParams.set('campaign_id', campaignFilter)
    const syncedQs = syncParams.toString()

    Promise.all([
      apiFetch<BucketRow[]>(`/api/v1/operations/timeseries?${syncedQs}`),
      apiFetch<HeatmapCompareData>(`/api/v1/analytics/heatmap?${syncedQs}`),
      apiFetch<DurationAnalyticsData>(`/api/v1/analytics/duration-golden-hour?${syncedQs}`),
      apiFetch<BusinessWorkbenchData>(`/api/v1/analytics/business-workbench?${syncedQs}`),
      apiFetch<ErrorRow[]>(`/api/v1/errors/breakdown?${syncedQs}`),
    ]).then(([b, hm, dur, wb, err]) => {
      if (!active) return
      setBuckets(b)
      setHeatmapData(hm)
      setDurationData(dur)
      setWorkbench(wb)
      setErrors(err)
    })
    return () => {
      active = false
    }
  }, [appliedFilters, refreshTick, campaignFilter])

  // Client-side rollup for 15m / Hourly / Daily time-series switch
  const rolledBuckets = useMemo(() => {
    if (granularity === '15m') return buckets
    const grouped = new Map<string, { total: number; answered: number; connected: number; failed: number; sampleBucket: string }>()
    for (const b of buckets) {
      const key = granularity === '1h' ? b.bucket_time.slice(0, 13) + ':00:00Z' : b.bucket_time.slice(0, 10) + 'T00:00:00Z'
      const cur = grouped.get(key) ?? { total: 0, answered: 0, connected: 0, failed: 0, sampleBucket: key }
      cur.total += b.calls_total
      cur.answered += b.calls_answered
      cur.connected += b.calls_connected
      cur.failed += b.calls_failed
      grouped.set(key, cur)
    }
    return Array.from(grouped.values()).map((g) => ({
      bucket_time: g.sampleBucket,
      calls_total: g.total,
      calls_answered: g.answered,
      calls_connected: g.connected,
      calls_failed: g.failed,
      failure_rate_pct: g.total > 0 ? Number(((100 * g.failed) / g.total).toFixed(2)) : 0,
      failed_carrier: '-',
      specific_error: '-',
    }))
  }, [buckets, granularity])

  const tsOption = useMemo(
    () => ({
      grid: { left: 54, right: 54, top: 46, bottom: 52 },
      tooltip: {
        trigger: 'axis' as const,
        formatter: (params: unknown) => {
          const list = Array.isArray(params) ? params : [params]
          const first = list[0] as { dataIndex?: number; axisValueLabel?: string } | undefined
          const idx = typeof first?.dataIndex === 'number' ? first.dataIndex : -1
          const b = idx >= 0 ? rolledBuckets[idx] : undefined
          if (!b) return ''
          const topErr =
            granularity === '15m' && b.calls_failed > 0 && (b.failed_carrier !== '-' || b.specific_error !== '-')
              ? `<div style="margin-top:4px;padding-top:4px;border-top:1px solid rgba(148,163,184,0.25);font-size:11px">Top SIP Error: <b>${b.failed_carrier}</b> · <code>${b.specific_error}</code></div>`
              : ''
          return [
            `<div style="min-width:215px;line-height:1.55">`,
            `<div style="font-weight:600;margin-bottom:4px">${first?.axisValueLabel ?? ''}</div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#3b82f6;margin-right:6px"></span>Calls Total</span><b>${b.calls_total.toLocaleString()}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#10b981;margin-right:6px"></span>Connected / Answered</span><b>${b.calls_connected.toLocaleString()} / ${b.calls_answered.toLocaleString()}</b></div>`,
            `<div style="display:flex;justify-content:space-between;gap:12px"><span><span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#ef4444;margin-right:6px"></span>Technical Failures</span><b style="color:${b.calls_failed > 0 ? '#ef4444' : 'inherit'}">${b.calls_failed.toLocaleString()} SIP errors (${b.failure_rate_pct.toFixed(2)}%)</b></div>`,
            topErr,
            `</div>`,
          ].join('')
        },
      },
      legend: { top: 4, itemGap: 18 },
      dataZoom: [{ type: 'inside' as const }, { type: 'slider' as const, height: 18, bottom: 6 }],
      xAxis: {
        type: 'category' as const,
        data: rolledBuckets.map((b) =>
          granularity === '1d' ? b.bucket_time.slice(0, 10) : formatShortTime(b.bucket_time, prefs.timezone)
        ),
      },
      yAxis: [
        { type: 'value' as const, name: 'Calls', nameGap: 14 },
        { type: 'value' as const, name: 'Error %', nameGap: 14 },
      ],
      series: [
        { name: 'Calls Total', type: 'line' as const, areaStyle: { opacity: 0.14 }, smooth: true, data: rolledBuckets.map((b) => b.calls_total), itemStyle: { color: '#3b82f6' } },
        { name: 'Connected', type: 'line' as const, smooth: true, data: rolledBuckets.map((b) => b.calls_connected), itemStyle: { color: '#10b981' } },
        { name: 'Failure Rate %', type: 'line' as const, yAxisIndex: 1, smooth: true, data: rolledBuckets.map((b) => b.failure_rate_pct), itemStyle: { color: '#ef4444' } },
      ],
    }),
    [rolledBuckets, granularity, prefs.timezone]
  )

  // Dedicated Power-BI-style Golden Hours combo chart (scales cleanly for any number of hours)
  const sortedGoldenHours = useMemo(() => {
    const list = [...(workbench?.golden_hours_matrix ?? [])]
    if (goldenSort === 'score') list.sort((a, b) => b.golden_score - a.golden_score || b.calls_total - a.calls_total)
    else if (goldenSort === 'asr') list.sort((a, b) => b.asr_pct - a.asr_pct)
    else if (goldenSort === 'volume') list.sort((a, b) => b.calls_total - a.calls_total)
    else list.sort((a, b) => a.hour - b.hour)
    return list
  }, [workbench, goldenSort])

  const goldenChartOption = useMemo(() => {
    const chrono = [...(workbench?.golden_hours_matrix ?? [])].sort((a, b) => a.hour - b.hour)
    const tierColor = (tier: string) =>
      tier === 'GOLDEN' ? '#10b981' : tier === 'GOOD' ? '#3b82f6' : tier === 'AVOID' ? '#ef4444' : '#64748b'
    return {
      grid: { left: 48, right: 48, top: 44, bottom: 32 },
      tooltip: { trigger: 'axis' as const },
      legend: { top: 2, itemGap: 14, textStyle: { fontSize: 11 } },
      xAxis: { type: 'category' as const, data: chrono.map((h) => `${String(h.hour).padStart(2, '0')}:00`) },
      yAxis: [
        { type: 'value' as const, name: 'Score', min: 0, max: 100, nameGap: 12 },
        { type: 'value' as const, name: 'Rate %', min: 0, max: 100, nameGap: 12 },
      ],
      series: [
        {
          name: 'Golden Score',
          type: 'bar' as const,
          barMaxWidth: 28,
          data: chrono.map((h) => ({ value: h.golden_score, itemStyle: { color: tierColor(h.tier) } })),
        },
        {
          name: 'ASR %',
          type: 'line' as const,
          yAxisIndex: 1,
          smooth: true,
          data: chrono.map((h) => h.asr_pct),
          itemStyle: { color: '#38bdf8' },
        },
        {
          name: 'SIP Fail %',
          type: 'line' as const,
          yAxisIndex: 1,
          smooth: true,
          data: chrono.map((h) => h.failure_rate_pct),
          itemStyle: { color: '#ef4444' },
        },
      ],
    }
  }, [workbench])

  const heatmapOption = useMemo(() => {
    if (!heatmapData) return {}
    const cells = heatmapMetric === 'volume' ? heatmapData.heatmap.volume_cells : heatmapData.heatmap.error_rate_cells
    const maxVal = Math.max(...cells.map((c) => c[2]), 1)
    return {
      tooltip: { position: 'top' as const },
      grid: { left: 46, right: 20, top: 14, bottom: 72 },
      xAxis: { type: 'category' as const, data: heatmapData.heatmap.hours, splitArea: { show: true } },
      yAxis: { type: 'category' as const, data: heatmapData.heatmap.days, splitArea: { show: true } },
      visualMap: {
        min: 0,
        max: maxVal,
        calculable: true,
        orient: 'horizontal' as const,
        left: 'center',
        bottom: 4,
        itemHeight: 120,
        itemWidth: 12,
        inRange: {
          color: heatmapMetric === 'volume' ? ['#172554', '#1d4ed8', '#38bdf8', '#10b981'] : ['#1e293b', '#f59e0b', '#ef4444'],
        },
      },
      series: [
        {
          name: heatmapMetric === 'volume' ? 'Call Volume' : 'Failure Rate %',
          type: 'heatmap' as const,
          data: cells,
          label: {
            show: true,
            fontSize: 10,
            formatter: (p: { value?: unknown }) => {
              const vals = Array.isArray(p.value) ? p.value : []
              const num = Number(vals[2] ?? 0)
              return num > 0 ? String(num) : ''
            },
          },
        },
      ],
    } as import('echarts').EChartsOption
  }, [heatmapData, heatmapMetric])

  const histogramOption = useMemo(() => {
    const dist = durationData?.global.distribution ?? {}
    return {
      grid: { left: 52, right: 16, top: 28, bottom: 32 },
      tooltip: { trigger: 'axis' as const },
      xAxis: { type: 'category' as const, data: Object.keys(dist) },
      yAxis: { type: 'value' as const, name: 'Calls', nameGap: 12 },
      series: [
        {
          name: 'Call Count',
          type: 'bar' as const,
          data: Object.entries(dist).map(([k, v]) => ({
            value: v,
            itemStyle: { color: k === '0s' || k === '1-10s' ? '#f59e0b' : '#3b82f6' },
          })),
        },
      ],
    }
  }, [durationData])

  const dispositionOption = useMemo(() => {
    const items = [...(workbench?.disposition_breakdown ?? [])].slice(0, 10).reverse()
    const colorOf = (cat: string) => (cat === 'CONNECTED' ? '#10b981' : cat === 'TECHNICAL_ERROR' ? '#ef4444' : '#f59e0b')
    return {
      grid: { left: 160, right: 24, top: 14, bottom: 26 },
      tooltip: { trigger: 'axis' as const },
      xAxis: { type: 'value' as const },
      yAxis: { type: 'category' as const, data: items.map((d) => d.result_code) },
      series: [
        {
          name: 'Calls',
          type: 'bar' as const,
          data: items.map((d) => ({ value: d.calls, itemStyle: { color: colorOf(d.category) } })),
        },
      ],
    }
  }, [workbench])

  const carrierCompareOption = useMemo(() => {
    const ct = workbench?.carrier_trend
    if (!ct) return {}
    const palette: Record<string, string> = { VIETTEL: '#3b82f6', VNPT: '#10b981', MOBIFONE: '#f59e0b' }
    return {
      grid: { left: 48, right: 20, top: 42, bottom: 34 },
      tooltip: { trigger: 'axis' as const },
      legend: { top: 2, itemGap: 16 },
      xAxis: { type: 'category' as const, data: ct.points.map((p) => formatShortTime(p.bucket_time, prefs.timezone)) },
      yAxis: { type: 'value' as const, name: carrierMetric === 'failure_rate_pct' ? 'Fail %' : 'ASR %', nameGap: 12 },
      series: ct.carriers.map((car) => ({
        name: car,
        type: 'line' as const,
        smooth: true,
        symbolSize: 4,
        itemStyle: { color: palette[car] ?? '#a78bfa' },
        data: ct.points.map((p) => p.carriers[car]?.[carrierMetric] ?? null),
      })),
    }
  }, [workbench, carrierMetric, prefs.timezone])

  const errBarOption = useMemo(() => {
    const byCode: Record<string, number> = {}
    for (const e of errors) byCode[e.error_code] = (byCode[e.error_code] ?? 0) + e.calls_failed
    const entries = Object.entries(byCode).sort((a, b) => b[1] - a[1])
    return {
      grid: { left: 160, right: 20, top: 14, bottom: 26 },
      tooltip: { trigger: 'axis' as const },
      xAxis: { type: 'value' as const },
      yAxis: { type: 'category' as const, data: entries.map(([k]) => k) },
      series: [{ name: 'Failures', type: 'bar' as const, data: entries.map(([, v]) => v), itemStyle: { color: '#ef4444' } }],
    }
  }, [errors])

  const exportCsv = () => {
    const rows = [
      ['section', 'key', 'calls_total', 'asr_pct', 'connection_rate_pct', 'failure_rate_pct', 'avg_duration_s', 'short_call_ratio_pct', 'extra'],
      ...(workbench?.golden_hours_matrix ?? []).map((h) => [
        'GOLDEN_HOUR', h.label, h.calls_total, h.asr_pct, h.connection_rate_pct, h.failure_rate_pct, h.avg_duration_s, h.short_call_ratio_pct, `score=${h.golden_score};tier=${h.tier}`,
      ]),
      ...(workbench?.disposition_breakdown ?? []).map((d) => [
        'DISPOSITION', d.result_code, d.calls, '', '', '', d.avg_duration_s, '', `category=${d.category};share=${d.share_pct}%`,
      ]),
      ...(workbench?.employee_performance ?? []).map((e) => [
        'EMPLOYEE', `${e.employee_code} ${e.full_name}`, e.calls_total, e.asr_pct, e.connection_rate_pct, e.failure_rate_pct, e.avg_duration_s, e.short_call_ratio_pct, e.position,
      ]),
    ]
    const csv = '\uFEFF' + rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n')
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `scc_analytics_${appliedFilters.range}_${new Date().toISOString().slice(0, 10)}.csv`
    a.click()
    URL.revokeObjectURL(url)
    showToast('Exported Analytics CSV (Golden Hours + Dispositions + Agents)')
  }

  const cmp = heatmapData?.comparison
  const hasPrev = (cmp?.previous_period.calls_total ?? 0) > 0
  const sc = workbench?.short_call_summary

  return (
    <div>
      {/* Analytics Scope & Granularity Toolbar */}
      <div className="widget" style={{ marginBottom: 14, padding: '10px 14px' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <span className="muted" style={{ fontWeight: 600 }}>Analytics Scope:</span>
            <select value={campaignFilter} onChange={(e) => setCampaignFilter(e.target.value)} title="Filter analytics by Campaign">
              <option value="All">Campaign: All</option>
              {(workbench?.campaign_rollup ?? []).map((c) => (
                <option key={c.campaign_id} value={String(c.campaign_id)}>
                  #{c.campaign_id} {c.campaign_name} ({c.calls_total.toLocaleString()})
                </option>
              ))}
            </select>
            <div style={{ display: 'flex', gap: 4 }}>
              {(['15m', '1h', '1d'] as Granularity[]).map((g) => (
                <button key={g} className={granularity === g ? 'btn sm primary' : 'btn sm'} onClick={() => setGranularity(g)}>
                  {g === '15m' ? '15m' : g === '1h' ? 'Hourly' : 'Daily'}
                </button>
              ))}
            </div>
          </div>
          <button className="btn sm" onClick={exportCsv} disabled={!workbench}>
            <Download size={13} /> Export CSV
          </button>
        </div>
      </div>

      {/* 4 Compact Non-Overflowing KPIs */}
      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-head"><span>Period-over-Period Volume</span></div>
          <strong>{(cmp?.current_period.calls_total ?? sc?.total_calls ?? 0).toLocaleString()}</strong>
          <small className="muted">
            {hasPrev && cmp
              ? `Prev: ${cmp.previous_period.calls_total.toLocaleString()} (${cmp.deltas.calls_total_pct !== null && cmp.deltas.calls_total_pct > 0 ? '+' : ''}${cmp.deltas.calls_total_pct ?? 0}%)`
              : 'No prior period in selected window'}
          </small>
        </div>

        <div className="kpi-card">
          <div className="kpi-head"><span>Error Rate Delta</span></div>
          {hasPrev && cmp ? (
            <strong className={cmp.deltas.failure_rate_diff_pp > 0 ? 'c-red' : 'c-green'}>
              {cmp.deltas.failure_rate_diff_pp > 0 ? '+' : ''}
              {cmp.deltas.failure_rate_diff_pp} pp
            </strong>
          ) : (
            <strong className="muted">N/A</strong>
          )}
          <small className="muted">
            Current {cmp?.current_period.failure_rate_pct ?? 0}%{hasPrev && cmp ? ` vs Prev ${cmp.previous_period.failure_rate_pct}%` : ' · No prior period'}
          </small>
        </div>

        <div className="kpi-card">
          <div className="kpi-head"><span>ASR Delta</span></div>
          {hasPrev && cmp ? (
            <strong className={cmp.deltas.asr_diff_pp >= 0 ? 'c-green' : 'c-amber'}>
              {cmp.deltas.asr_diff_pp > 0 ? '+' : ''}
              {cmp.deltas.asr_diff_pp} pp
            </strong>
          ) : (
            <strong className="muted">N/A</strong>
          )}
          <small className="muted">
            Current {cmp?.current_period.asr_pct ?? 0}%{hasPrev && cmp ? ` vs Prev ${cmp.previous_period.asr_pct}%` : ' · No prior period'}
          </small>
        </div>

        <div
          className="kpi-card"
          title={`Calls lasting ≤10s (early SIP drops or immediate hangups). Duration percentiles — Median (P50): ${sc?.p50_duration_s ?? 0}s · P90: ${sc?.p90_duration_s ?? 0}s · P95: ${sc?.p95_duration_s ?? 0}s · Mean: ${sc?.mean_duration_s ?? 0}s`}
        >
          <div className="kpi-head"><span>Short Calls (≤10s)</span></div>
          <strong className={(sc?.short_call_ratio_pct ?? 0) >= 40 ? 'c-red' : (sc?.short_call_ratio_pct ?? 0) >= 25 ? 'c-amber' : 'c-blue'}>
            {(sc?.short_call_ratio_pct ?? 0).toFixed(1)}%
          </strong>
          <small className="muted">
            {(sc?.short_calls_le_10s ?? 0).toLocaleString()} calls · Median {sc?.p50_duration_s ?? 0}s · 90% ≤ {sc?.p90_duration_s ?? 0}s
          </small>
        </div>
      </div>

      <div className="grid-12">
        {/* 1. Time-Series Exploration */}
        <section className="widget span-12">
          <div className="widget-head">
            <div>
              <h2>Interactive Time-Series Exploration ({granularity === '15m' ? '15-Min' : granularity === '1h' ? 'Hourly' : 'Daily'})</h2>
              <p className="muted">Scroll or drag slider to zoom · Click any timestamp to inspect raw CDRs in Logs & Traces</p>
            </div>
          </div>
          <EChartBox
            option={tsOption}
            height={280}
            onPointClick={(p) => {
              if (typeof p.dataIndex === 'number' && rolledBuckets[p.dataIndex]) {
                const b = rolledBuckets[p.dataIndex]
                const stepMs = granularity === '15m' ? 15 * 60 * 1000 : granularity === '1h' ? 60 * 60 * 1000 : 24 * 60 * 60 * 1000
                const end = new Date(new Date(b.bucket_time).getTime() + stepMs).toISOString()
                drillToLogs({ start: b.bucket_time, end })
              }
            }}
          />
        </section>

        {/* 2. Dedicated Golden Hours Analysis Panel */}
        <section className="widget span-12">
          <div className="widget-head">
            <div>
              <h2>Golden Hours Performance Matrix</h2>
              <p className="muted">
                Golden Score = 0.45×ASR + 0.30×Conn + 0.15×DurNorm − 0.50×SIP Fail · Top 3 (Score ≥ 45 &amp; Fail &lt; 8%) = GOLDEN · Fail ≥ 8% = AVOID
              </p>
            </div>
            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
              <span className="muted">Sort table:</span>
              <select value={goldenSort} onChange={(e) => setGoldenSort(e.target.value as GoldenSort)}>
                <option value="score">Golden Score</option>
                <option value="asr">ASR %</option>
                <option value="volume">Call Volume</option>
                <option value="hour">Hour (08h → 17h)</option>
              </select>
            </div>
          </div>
          <div className="grid-12">
            <div className="span-6">
              <EChartBox option={goldenChartOption} height={290} />
            </div>
            <div className="span-6">
              <div className="table-wrap" style={{ maxHeight: 290, overflowY: 'auto' }}>
                <table className="dense-table">
                  <thead>
                    <tr>
                      <th>Hour</th>
                      <th>Tier</th>
                      <th>Score</th>
                      <th>Calls</th>
                      <th>ASR %</th>
                      <th>Fail %</th>
                      <th>Avg Dur</th>
                      <th>≤10s %</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedGoldenHours.length === 0 ? (
                      <tr><td colSpan={8} className="muted">No hourly data in selected window.</td></tr>
                    ) : (
                      sortedGoldenHours.map((h) => (
                        <tr key={h.hour}>
                          <td><b>{h.label}</b></td>
                          <td>
                            <span className={`pill ${h.tier === 'GOLDEN' ? 'green' : h.tier === 'GOOD' ? 'blue' : h.tier === 'AVOID' ? 'red' : 'gray'}`}>
                              {h.tier}
                            </span>
                          </td>
                          <td><b>{h.golden_score}</b></td>
                          <td>{h.calls_total.toLocaleString()}</td>
                          <td className="c-green">{h.asr_pct.toFixed(1)}%</td>
                          <td className={h.failure_rate_pct >= 5 ? 'c-red' : 'muted'}>{h.failure_rate_pct.toFixed(2)}%</td>
                          <td>{h.avg_duration_s.toFixed(1)}s</td>
                          <td className={h.short_call_ratio_pct >= 30 ? 'c-amber' : 'muted'}>{h.short_call_ratio_pct.toFixed(1)}%</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </section>

        {/* 3. Heatmap (fixed bottom spacing) + ACD Histogram */}
        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Day-of-Week × Hour Heatmap</h2>
              <p className="muted">Identifies diurnal peak windows and recurring carrier/schedule error hotspots</p>
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button className={heatmapMetric === 'volume' ? 'btn sm primary' : 'btn sm'} onClick={() => setHeatmapMetric('volume')}>Volume</button>
              <button className={heatmapMetric === 'error_rate' ? 'btn sm primary' : 'btn sm'} onClick={() => setHeatmapMetric('error_rate')}>Error Rate %</button>
            </div>
          </div>
          <EChartBox option={heatmapOption} height={310} />
        </section>

        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Call Duration Histogram (ACD)</h2>
              <p className="muted">
                Mean: {sc?.mean_duration_s ?? durationData?.global.duration.mean ?? '—'}s · P50: {sc?.p50_duration_s ?? durationData?.global.duration.median ?? '—'}s · P90: {sc?.p90_duration_s ?? '—'}s · P95: {sc?.p95_duration_s ?? '—'}s
              </p>
            </div>
          </div>
          <EChartBox option={histogramOption} height={310} />
        </section>

        {/* 4. Business Disposition Breakdown + Multi-Carrier Overlay */}
        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Business Outcome &amp; Disposition Breakdown</h2>
              <p className="muted">Full outcomes from calls_stream × call_results (Green: Connected · Amber: Business · Red: SIP Error)</p>
            </div>
          </div>
          <EChartBox
            option={dispositionOption}
            height={280}
            onPointClick={(p) => {
              if (p.name) drillToLogs({ q: `result_code:${p.name}` })
            }}
          />
        </section>

        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Multi-Carrier Benchmark Trend</h2>
              <p className="muted">Direct side-by-side carrier performance comparison across hourly windows</p>
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button className={carrierMetric === 'failure_rate_pct' ? 'btn sm primary' : 'btn sm'} onClick={() => setCarrierMetric('failure_rate_pct')}>Failure %</button>
              <button className={carrierMetric === 'asr_pct' ? 'btn sm primary' : 'btn sm'} onClick={() => setCarrierMetric('asr_pct')}>ASR %</button>
            </div>
          </div>
          <EChartBox option={carrierCompareOption} height={280} />
        </section>

        {/* 5. SIP Error Distribution + Agent Productivity Leaderboard */}
        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Error Code Distribution (Click Bar to Drill-Down)</h2>
              <p className="muted">Canonical technical SIP failure codes</p>
            </div>
          </div>
          <EChartBox
            option={errBarOption}
            height={270}
            onPointClick={(p) => {
              if (p.name) drillToLogs({ errorCode: p.name })
            }}
          />
        </section>

        <section className="widget span-6">
          <div className="widget-head">
            <div>
              <h2>Agent / Employee Productivity Leaderboard</h2>
              <p className="muted">Joined directly with public.employees · Click any agent to trace their CDRs</p>
            </div>
          </div>
          <div className="table-wrap" style={{ maxHeight: 270, overflowY: 'auto' }}>
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Agent</th>
                  <th>Role</th>
                  <th>Calls</th>
                  <th>ASR %</th>
                  <th>Conn %</th>
                  <th>Avg Dur</th>
                  <th>≤10s %</th>
                </tr>
              </thead>
              <tbody>
                {(workbench?.employee_performance ?? []).map((e) => (
                  <tr
                    key={e.employee_id}
                    className="clickable-row"
                    onClick={() => drillToLogs({ q: `employee_id:${e.employee_id}` })}
                  >
                    <td>
                      <b>{e.full_name}</b>
                      <div className="muted" style={{ fontSize: 11 }}><code>{e.employee_code}</code></div>
                    </td>
                    <td className="muted">{e.position}</td>
                    <td><b>{e.calls_total.toLocaleString()}</b></td>
                    <td className="c-green">{e.asr_pct.toFixed(1)}%</td>
                    <td>{e.connection_rate_pct.toFixed(1)}%</td>
                    <td>{e.avg_duration_s.toFixed(1)}s</td>
                    <td className={e.short_call_ratio_pct >= 30 ? 'c-amber' : 'muted'}>{e.short_call_ratio_pct.toFixed(1)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  )
}
