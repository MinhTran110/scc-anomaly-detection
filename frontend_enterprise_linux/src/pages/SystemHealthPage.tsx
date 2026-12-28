import React, { useEffect, useState } from 'react'
import { apiFetch, formatTimestamp } from '../api'
import { useFilters } from '../context/FilterContext'
import type { SystemHealthData } from '../types'

export function SystemHealthPage() {
  const { refreshTick, prefs } = useFilters()
  const [data, setData] = useState<SystemHealthData | null>(null)

  useEffect(() => {
    let active = true
    apiFetch<SystemHealthData>('/api/v1/system/health').then((d) => active && setData(d))
    return () => {
      active = false
    }
  }, [refreshTick])

  if (!data) return <div className="widget"><p className="muted">Probing platform services...</p></div>

  return (
    <div>
      <div className="alert-banner info">
        <b>Telemetry Honesty Policy:</b> Service statuses come from real runtime/TCP probes. Where host CPU, Memory, or daemon heartbeat telemetry is not instrumented, the platform explicitly reports <code>NO_TELEMETRY</code> or <code>NOT_CONNECTED</code> instead of simulating values.
      </div>

      <section className="widget">
        <div className="widget-head">
          <div>
            <h2>Platform Component Health Matrix</h2>
            <p className="muted">Overall: <b>{data.overall}</b> · Reconciliation: <b>{data.reconciliation.status}</b></p>
          </div>
          <span className={`pill ${data.overall === 'HEALTHY' ? 'green' : 'amber'}`}>{data.overall}</span>
        </div>
        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr>
                <th>Component &amp; Endpoint</th>
                <th>Status</th>
                <th>Latency / Heartbeat</th>
                <th>Throughput / State</th>
                <th>CPU / Memory</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {data.services.map((s) => (
                <tr key={s.name}>
                  <td style={{ minWidth: 185 }}>
                    <b>{s.name}</b>
                    <div className="muted" style={{ fontSize: 11, marginTop: 2, overflowWrap: 'anywhere' }}><code>{s.endpoint}</code></div>
                  </td>
                  <td>
                    <span className={`pill ${s.status === 'HEALTHY' ? 'green' : s.status === 'ON_DEMAND' ? 'blue' : 'amber'}`}>
                      {s.status}
                    </span>
                  </td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    <div><b>{s.latency_ms != null ? `${s.latency_ms} ms` : '—'}</b></div>
                    <div className="muted" style={{ fontSize: 11 }}>{s.last_heartbeat ? formatTimestamp(s.last_heartbeat, prefs.timezone) : '—'}</div>
                  </td>
                  <td style={{ minWidth: 130 }}>{s.throughput}</td>
                  <td className="muted" style={{ whiteSpace: 'nowrap' }}>
                    <div><code>{s.cpu}</code></div>
                    <div style={{ marginTop: 2 }}><code>{s.memory}</code></div>
                  </td>
                  <td className="muted" style={{ minWidth: 210, overflowWrap: 'anywhere', lineHeight: 1.4 }}>{s.detail}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
