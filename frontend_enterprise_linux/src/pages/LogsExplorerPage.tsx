import React, { useEffect, useMemo, useState } from 'react'
import { ChevronLeft, ChevronRight, Search } from 'lucide-react'
import { apiFetch, buildFilterParams, formatShortTime, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { LogDetailData, LogsResponse } from '../types'

const PAGE_SIZE = 50

export function LogsExplorerPage() {
  const { appliedFilters, updateDraft, applyFilters, refreshTick, prefs } = useFilters()
  const [queryText, setQueryText] = useState(appliedFilters.logQuery)
  const [resultClass, setResultClass] = useState<string>('All')
  const [offset, setOffset] = useState(0)
  const [data, setData] = useState<LogsResponse | null>(null)
  const [selectedCallId, setSelectedCallId] = useState<number | null>(null)
  const [detail, setDetail] = useState<LogDetailData | null>(null)
  const [detailTab, setDetailTab] = useState<'table' | 'json' | 'timeline'>('table')

  useEffect(() => {
    setQueryText(appliedFilters.logQuery)
    setOffset(0)
  }, [appliedFilters])

  useEffect(() => {
    let active = true
    const qs = buildFilterParams(appliedFilters, {
      q: appliedFilters.logQuery,
      result_class: resultClass,
      data_quality: appliedFilters.dataQuality,
      limit: PAGE_SIZE,
      offset,
    })
    apiFetch<LogsResponse>(`/api/v1/logs?${qs}`).then((res) => active && setData(res))
    return () => {
      active = false
    }
  }, [appliedFilters, resultClass, offset, refreshTick])

  useEffect(() => {
    if (selectedCallId === null) {
      setDetail(null)
      return
    }
    let active = true
    apiFetch<LogDetailData>(`/api/v1/logs/${selectedCallId}`).then((d) => active && setDetail(d))
    return () => {
      active = false
    }
  }, [selectedCallId])

  const histOption = useMemo(() => {
    const h = data?.histogram ?? []
    return {
      grid: { left: 44, right: 16, top: 14, bottom: 28 },
      tooltip: { trigger: 'axis' as const },
      xAxis: { type: 'category' as const, data: h.map((x) => formatShortTime(x.bucket, prefs.timezone)) },
      yAxis: { type: 'value' as const },
      series: [
        { name: 'Total CDRs', type: 'bar' as const, stack: 'logs', data: h.map((x) => x.total - x.errors), itemStyle: { color: '#3b82f6' } },
        { name: 'SIP Errors', type: 'bar' as const, stack: 'logs', data: h.map((x) => x.errors), itemStyle: { color: '#ef4444' } },
      ],
    }
  }, [data, prefs.timezone])

  const runSearch = () => {
    setOffset(0)
    updateDraft({ logQuery: queryText })
    applyFilters({ logQuery: queryText })
  }

  return (
    <div>
      <section className="widget" style={{ marginBottom: 14 }}>
        <div className="log-search-bar">
          <Search size={15} className="muted-icon" />
          <input
            type="text"
            aria-label="Log Search Query"
            placeholder="Search KQL/Datadog syntax: call_id:100001  carrier:VIETTEL  error:503  -carrier:VNPT  campaign_id:1"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && runSearch()}
          />
          <select value={resultClass} onChange={(e) => { setResultClass(e.target.value); setOffset(0) }}>
            <option value="All">Outcome: All</option>
            <option value="TECHNICAL_FAILURE">Technical Failure (SIP)</option>
            <option value="CONNECTED">Connected</option>
            <option value="BUSINESS_FAILURE">Business Non-Connect</option>
          </select>
          <button className="btn primary sm" onClick={runSearch}>Search</button>
        </div>
        <div className="quick-facets">
          <span className="muted">Quick filters:</span>
          {['error:503', 'carrier:VIETTEL error:503', 'result:ANSWERED', 'campaign_id:2'].map((preset) => (
            <button
              key={preset}
              className="facet-chip"
              onClick={() => {
                setQueryText(preset)
                updateDraft({ logQuery: preset })
                applyFilters({ logQuery: preset })
              }}
            >
              {preset}
            </button>
          ))}
        </div>
      </section>

      <section className="widget" style={{ marginBottom: 14 }}>
        <div className="widget-head">
          <div>
            <h2>Timestamp Histogram ({(data?.total ?? 0).toLocaleString()} matching CDR events)</h2>
            <p className="muted">Distribution of matched calls_stream events over selected time range</p>
          </div>
          <span className="pill gray">Source: calls_stream</span>
        </div>
        <EChartBox option={histOption} height={145} />
      </section>

      <section className="widget">
        <div className="widget-head">
          <div>
            <h2>Raw CDR Log Stream</h2>
            <p className="muted">
              Showing {data && data.total > 0 ? offset + 1 : 0}–{Math.min(offset + PAGE_SIZE, data?.total ?? 0)} of{' '}
              {(data?.total ?? 0).toLocaleString()} · Click any row for raw JSON & processing trace
            </p>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button className="btn sm" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
              <ChevronLeft size={13} /> Prev
            </button>
            <button
              className="btn sm"
              disabled={!data || offset + PAGE_SIZE >= data.total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next <ChevronRight size={13} />
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="dense-table mono-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Call ID</th>
                <th>Carrier</th>
                <th>Result / Error Code</th>
                <th>Duration</th>
                <th>Event Status</th>
                <th>Processing</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {(data?.items ?? []).length === 0 ? (
                <tr><td colSpan={8} className="muted">No CDR logs match the query and time range.</td></tr>
              ) : (
                (data?.items ?? []).map((row) => (
                  <tr key={row.call_id} className="clickable-row" onClick={() => setSelectedCallId(row.call_id)}>
                    <td>{formatTimestamp(row.timestamp, prefs.timezone)}</td>
                    <td><b>{row.call_id}</b></td>
                    <td>{row.carrier}</td>
                    <td>
                      <code className={row.error_code ? 'c-red' : ''}>{row.result_code}</code>
                    </td>
                    <td>{row.duration}s</td>
                    <td>
                      <span className={`pill ${row.event_status === 'ERROR' ? 'red' : row.event_status === 'CONNECTED' ? 'green' : 'gray'}`}>
                        {row.event_status}
                      </span>
                    </td>
                    <td><span className="pill blue">{row.processing_status}</span></td>
                    <td className="muted">{row.source}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      <DetailDrawer
        open={selectedCallId !== null}
        title={`CDR Trace · call_id=${selectedCallId ?? ''}`}
        subtitle={detail ? `Event ID: ${detail.event_id} · Canonical Table: public.calls_stream` : 'Loading...'}
        onClose={() => setSelectedCallId(null)}
      >
        {detail && (
          <>
            <div className="tab-strip">
              <button className={detailTab === 'table' ? 'tab-btn active' : 'tab-btn'} onClick={() => setDetailTab('table')}>Structured Fields</button>
              <button className={detailTab === 'json' ? 'tab-btn active' : 'tab-btn'} onClick={() => setDetailTab('json')}>Raw JSON</button>
              <button className={detailTab === 'timeline' ? 'tab-btn active' : 'tab-btn'} onClick={() => setDetailTab('timeline')}>Processing Timeline</button>
            </div>

            {detailTab === 'table' && (
              <>
                <h3>Raw CDR Record</h3>
                <div className="kv-list">
                  {Object.entries(detail.raw_cdr).map(([k, v]) => (
                    <div className="kv-row" key={k}><span>{k}</span><code>{String(v ?? 'NULL')}</code></div>
                  ))}
                </div>
                <h3 style={{ marginTop: 16 }}>Event Processing State & Provenance</h3>
                <div className="kv-list">
                  {Object.entries(detail.event_processing_state).map(([k, v]) => (
                    <div className="kv-row" key={k}><span>{k}</span><code>{String(v ?? 'NULL')}</code></div>
                  ))}
                  {Object.entries(detail.provenance).map(([k, v]) => (
                    <div className="kv-row" key={k}><span>provenance.{k}</span><code>{String(v)}</code></div>
                  ))}
                </div>
              </>
            )}

            {detailTab === 'json' && (
              <pre className="json-viewer">
                {JSON.stringify(
                  {
                    raw_cdr: detail.raw_cdr,
                    event_processing_state: detail.event_processing_state,
                    provenance: detail.provenance,
                    bucket_aggregate: detail.bucket_aggregate,
                  },
                  null,
                  2
                )}
              </pre>
            )}

            {detailTab === 'timeline' && (
              <div className="timeline-list">
                {detail.processing_timeline.map((step, i) => (
                  <div className="timeline-item" key={i}>
                    <div className="timeline-dot" />
                    <div>
                      <b>{step.stage}</b> · <span className="muted">{formatTimestamp(step.timestamp, prefs.timezone)}</span>
                      <div className="muted">{step.detail}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <h3 style={{ marginTop: 18 }}>Related Anomalies ({detail.related_anomalies.length})</h3>
            {detail.related_anomalies.length === 0 ? (
              <p className="muted">No anomalies flagged for this CDR's 15-minute bucket.</p>
            ) : (
              detail.related_anomalies.map((a) => (
                <div className="callout" key={a.incident_id}>
                  <b>[{a.severity}] {a.detector_name}</b> — {a.top_reason}
                </div>
              ))
            )}
          </>
        )}
      </DetailDrawer>
    </div>
  )
}
