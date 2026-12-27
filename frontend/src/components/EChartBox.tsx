import React, { useEffect, useRef } from 'react'
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { useFilters } from '../context/FilterContext'

interface EChartBoxProps {
  option: EChartsOption
  height?: number
  onPointClick?: (params: { name?: string; seriesName?: string; dataIndex?: number; value?: unknown }) => void
}

export function EChartBox({ option, height = 270, onPointClick }: EChartBoxProps) {
  const hostRef = useRef<HTMLDivElement | null>(null)
  const chartRef = useRef<echarts.ECharts | null>(null)
  const { prefs } = useFilters()

  useEffect(() => {
    const el = hostRef.current
    if (!el) return
    const instance = echarts.init(el)
    chartRef.current = instance
    const ro = new ResizeObserver(() => instance.resize())
    ro.observe(el)
    return () => {
      ro.disconnect()
      instance.dispose()
      chartRef.current = null
    }
  }, [])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const isLight = prefs.theme === 'light'
    const themed: EChartsOption = {
      backgroundColor: 'transparent',
      textStyle: {
        color: isLight ? '#334155' : '#94a3b8',
        fontFamily: 'Inter, system-ui, sans-serif',
        fontSize: 11,
      },
      tooltip: {
        backgroundColor: isLight ? '#ffffff' : '#0f172a',
        borderColor: isLight ? '#cbd5e1' : '#334155',
        textStyle: { color: isLight ? '#0f172a' : '#f1f5f9', fontSize: 12 },
        ...(typeof option.tooltip === 'object' ? option.tooltip : {}),
      },
      ...option,
    }
    chart.setOption(themed, true)
  }, [option, prefs.theme])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart || !onPointClick) return
    const handler = (params: unknown) => {
      onPointClick(params as { name?: string; seriesName?: string; dataIndex?: number; value?: unknown })
    }
    chart.on('click', handler)
    return () => {
      chart.off('click', handler)
    }
  }, [onPointClick])

  return <div ref={hostRef} style={{ width: '100%', height }} />
}
