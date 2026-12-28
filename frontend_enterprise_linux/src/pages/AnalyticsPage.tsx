import React, { useEffect, useMemo, useState } from 'react'
import { apiFetch, buildFilterParams, formatShortTime } from '../api'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { BucketRow, DurationAnalyticsData, ErrorRow, HeatmapCompareData } from '../types'

export function AnalyticsPage() {
  const { appliedFilters, refreshTick, drillToLogs, prefs } = useFilters()
  const [buckets, setBuckets] = useState<BucketRow[]>([])
  const [heatmapData, setHeatmapData] = useState<HeatmapCompareData | null>(null)
  const [durationData, setDurationData] = useState<DurationAnalyticsData | null>(null)
  const [errors, setErrors] = useState<ErrorRow[]>([])
  const [heatmapMetric, setHeatmapMetric] = useState<'volume' | 'error_rate'>('volume')

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters)
    Promise.all([
      apiFetch<BucketRow[]>(`/api/v1/operations/timeseries?${qs}`),
      apiFetch<HeatmapCompareData>(`/api/v1/analytics/heatmap?${qs}`),
      apiFetch<DurationAnalyticsData>(`/api/v1/analytics/duration-golden-hour?${qs}`),
      apiFetch<ErrorRow[]>(`/api/v1/errors/breakdown?${qs}`),
    ]).then(([b, hm, dur, err]) => {
      if (!active) return
      setBuckets(b)
      setHeatmapData(hm)
      setDurationData(dur)
      setErrors(err)
    })
    return () => {
      active = false
    }
  }, [appliedFilters, refreshTick])

  const tsOption = useMemo(
    () => ({
      grid: { left: 48, right: 48, top: 28, bottom: 52 },
      tooltip: { trigger: 'axis' as const },
      legend: { top: 0 },
      dataZoom: [{ type: 'inside' as const }, { type: 'slider' as const, height: 18, bottom: 6 }],
      xAxis: { type: 'category' as const, data: buckets.map((b) => formatShortTime(b.bucket_time, prefs.timezone)) },
      yAxis: [{ type: 'value' as const, name: 'Calls' }, { type: 'value' as const, name: 'Error %' }],
      series: [
        { name: 'Calls Total', type: 'line' as const, areaStyle: { opacity: 0.15 }, smooth: true, data: buckets.map((b) => b.calls_total), itemStyle: { color: '#3b82f6' } },
        { name: 'Connected', type: 'line' as const, smooth: true, data: buckets.map((b) => b.calls_connected), itemStyle: { color: '#10b981' } },
        { name: 'Failure Rate %', type: 'line' as const, yAxisIndex: 1, smooth: true, data: buckets.map((b) => b.failure_rate_pct), itemStyle: { color: '#ef4444' } },
      ],
    }),
    [buckets, prefs.timezone]
  )

  const heatmapOption = useMemo(() => {
    if (!heatmapData) return {}
    const cells = heatmapMetric === 'volume' ? heatmapData.heatmap.volume_cells : heatmapData.heatmap.error_rate_cells
    const maxVal = Math.max(...cells.map((c) => c[2]), 1)
    return {
      tooltip: { position: 'top' as const },
      grid: { left: 46, right: 20, top: 14, bottom: 48 },
      xAxis: { type: 'category' as const, data: heatmapData.heatmap.hours, splitArea: { show: true } },
      yAxis: { type: 'category' as const, data: heatmapData.heatmap.days, splitArea: { show: true } },
      visualMap: {
        min: 0,
        max: maxVal,
        calculable: true,
        orient: 'horizontal' as const,
        left: 'center',
        bottom: 0,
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
      grid: { left: 48, right: 16, top: 20, bottom: 32 },
      tooltip: { trigger: 'axis' as const },
      xAxis: { type: 'category' as const, data: Object.keys(dist) },
      yAxis: { type: 'value' as const, name: 'Calls' },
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

  const errBarOption = useMemo(() => {
    const byCode: Record<string, number> = {}
    for (const e of errors) byCode[e.error_code] = (byCode[e.error_code] ?? 0) + e.calls_failed
    const entries = Object.entries(byCode).sort((a, b) => b[1] - a[1])
    return {
      grid: { left: 155, right: 20, top: 14, bottom: 26 },
      tooltip: { trigger: 'axis' as const },
      xAxis: { type: 'value' as const },
      yAxis: { type: 'category' as const, data: entries.map(([k]) => k) },
      series: [{ name: 'Failures', type: 'bar' as const, data: entries.map(([, v]) => v), itemStyle: { color: '#ef4444' } }],
    }
  }, [errors])

  const cmp = heatmapData?.comparison

  return (
    <div>
      {cmp && (
        <div className="kpi-grid-4">
          <div className="kpi-card">
            <div className="kpi-head"><span>Period-over-Period Volume</span></div>
            <strong>{cmp.current_period.calls_total.toLocaleString()}</strong>
            <small className="muted">
              Prev: {cmp.previous_period.calls_total.toLocaleString()} (
              {cmp.deltas.calls_total_pct === null ? 'N/A' : `${cmp.deltas.calls_total_pct > 0 ? '+' : ''}${cmp.deltas.calls_total_pct}%`})
            </small>
          </div>
          <div className="kpi-card">
            <div className="kpi-head"><span>Error Rate Delta</span></div>
            <strong className={cmp.deltas.failure_rate_diff_pp > 0 ? 'c-red' : 'c-green'}>
              {cmp.deltas.failure_rate_diff_pp > 0 ? '+' : ''}
              {cmp.deltas.failure_rate_diff_pp} pp
            </strong>
            <small className="muted">
              Current {cmp.current_period.failure_rate_pct}% vs Prev {cmp.previous_period.failure_rate_pct}%
            </small>
          </div>
          <div className="kpi-card">
            <div className="kpi-head"><span>ASR Delta</span></div>
            <strong className={cmp.deltas.asr_diff_pp >= 0 ? 'c-green' : 'c-amber'}>
              {cmp.deltas.asr_diff_pp > 0 ? '+' : ''}
              {cmp.deltas.asr_diff_pp} pp
            </strong>
            <small className="muted">
              Current {cmp.current_period.asr_pct}% vs Prev {cmp.previous_period.asr_pct}%
            </small>
          </div>
          <div className="kpi-card">
            <div className="kpi-head"><span>Data-Driven Golden Hours</span></div>
            <strong className="c-green">
              {(durationData?.golden_hour.top_hours ?? []).map((h) => `${String(h).padStart(2, '0')}h`).join(' · ') || '—'}
            </strong>
            <small className="muted">Top observed traffic hours ({durationData?.records.toLocaleString() ?? 0} calls)</small>
          </div>
        </div>
      )}

      <div className="grid-12">
        <section className="widget span-12">
          <div className="widget-head">
            <div>
              <h2>Interactive Time-Series Exploration (Zoom & Drill-Down)</h2>
              <p className="muted">Scroll or drag slider to zoom · Click any timestamp to inspect CDRs in Logs & Traces</p>
            </div>
          </div>
          <EChartBox
            option={tsOption}
            height={280}
            onPointClick={(p) => {
              if (typeof p.dataIndex === 'number' && buckets[p.dataIndex]) {
                const b = buckets[p.dataIndex]
                const end = new Date(new Date(b.bucket_time).getTime() + 15 * 60 * 1000).toISOString()
                drillToLogs({ start: b.bucket_time, end })
              }
            }}
          />
        </section>

        <section className="widget span-7">
          <div className="widget-head">
            <div>
              <h2>Day-of-Week × Hour Heatmap</h2>
              <p className="muted">Identifies diurnal peak windows and recurring carrier/schedule error hotspots</p>
            </div>
            <div style={{ display: 'flex', gap: 6 }}>
              <button className={heatmapMetric === 'volume' ? 'btn primary sm' : 'btn sm'} onClick={() => setHeatmapMetric('volume')}>
                Volume
              </button>
              <button className={heatmapMetric === 'error_rate' ? 'btn primary sm' : 'btn sm'} onClick={() => setHeatmapMetric('error_rate')}>
                Error Rate %
              </button>
            </div>
          </div>
          <EChartBox option={heatmapOption} height={290} />
        </section>

        <section className="widget span-5">
          <div className="widget-head">
            <div>
              <h2>Call Duration Histogram (ACD)</h2>
              <p className="muted">
                Mean: {durationData?.global.duration.mean ?? 0}s · Median: {durationData?.global.duration.median ?? 0}s
              </p>
            </div>
          </div>
          <EChartBox option={histogramOption} height={290} />
        </section>

        <section className="widget span-12">
          <div className="widget-head">
            <div>
              <h2>Error Code Distribution (Click Bar to Drill-Down to Logs)</h2>
              <p className="muted">Canonical technical SIP failure codes</p>
            </div>
          </div>
          <EChartBox option={errBarOption} height={210} onPointClick={(p) => p.name && drillToLogs({ errorCode: p.name })} />
        </section>
      </div>
    </div>
  )
}
