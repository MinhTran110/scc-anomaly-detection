import React from 'react'
import { Crosshair, ExternalLink } from 'lucide-react'
import { formatShortTime } from '../api'
import type { RootCauseAnalysis, TimezonePref, WindowForensicSummary } from '../types'

const LAYER_META: Record<string, { label: string; tone: string }> = {
  CARRIER_TRUNK: { label: 'Carrier Trunk', tone: 'red' },
  PBX_OR_SBC_UPSTREAM: { label: 'SBC / Upstream PBX', tone: 'red' },
  PBX_OR_PIPELINE: { label: 'PBX / Ingest Pipeline', tone: 'red' },
  BOT_OR_AUDIO_QUALITY: { label: 'Auto-Dialer / Bot Quality', tone: 'purple' },
  AGENT_SCOPED: { label: 'Single Agent', tone: 'amber' },
  CAMPAIGN_BURST: { label: 'Campaign Burst', tone: 'blue' },
  DIALER_PACING_OVERLOAD: { label: 'Dialer Pacing Overload', tone: 'amber' },
  MIXED_SYSTEM: { label: 'System / Multi-Factor', tone: 'gray' },
}

interface RootCauseCardProps {
  rootCause?: RootCauseAnalysis
  windowSummary?: WindowForensicSummary
  timezone: TimezonePref
  showCarrierBreakdown?: boolean
  onInspectCall: (callId: number) => void
}

export function RootCauseCard({
  rootCause,
  windowSummary,
  timezone,
  showCarrierBreakdown = false,
  onInspectCall,
}: RootCauseCardProps) {
  if (!rootCause && !windowSummary) return null
  const layer = rootCause ? (LAYER_META[rootCause.primary_layer] ?? { label: rootCause.primary_layer, tone: 'gray' }) : null
  const employees = windowSummary?.employees ?? []
  const sampleCdrs = windowSummary?.sample_cdrs ?? []

  return (
    <div style={{ marginTop: 14 }}>
      {rootCause && (
        <div
          style={{
            border: '1px solid var(--border)',
            borderRadius: 8,
            padding: '10px 12px',
            background: 'rgba(15, 23, 42, 0.35)',
            marginBottom: 12,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', marginBottom: 6 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600, fontSize: 12.5 }}>
              <Crosshair size={13} className="c-blue" /> Root-Cause Trace
            </span>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {layer && <span className={`pill ${layer.tone}`}>{layer.label}</span>}
              {rootCause.dominant_share_pct > 0 && (
                <span className="pill gray">{rootCause.dominant_share_pct.toFixed(1)}% share</span>
              )}
            </div>
          </div>
          <div style={{ fontSize: 12.5, fontWeight: 600, marginBottom: 4 }}>{rootCause.primary_entity}</div>
          <div className="muted" style={{ fontSize: 12, lineHeight: 1.5 }}>{rootCause.summary}</div>
          <div style={{ marginTop: 6, fontSize: 11.5, color: 'var(--accent, #60a5fa)' }}>
            <b>Action:</b> {rootCause.recommended_action}
          </div>
        </div>
      )}

      {showCarrierBreakdown && windowSummary && (
        <div className="kv-list" style={{ marginBottom: 12 }}>
          <div className="kv-row">
            <span>Carriers</span>
            <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
              {windowSummary.carriers.length === 0 ? (
                <span className="muted">No CDRs</span>
              ) : (
                windowSummary.carriers.map((c) => (
                  <span key={c.carrier} className={`pill ${c.failure_rate_pct >= 5 ? 'red' : 'gray'}`}>
                    {c.carrier}: {c.calls_total} ({c.technical_failures} err · {c.failure_rate_pct}%)
                  </span>
                ))
              )}
            </span>
          </div>
          <div className="kv-row">
            <span>Top SIP Errors</span>
            <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
              {windowSummary.sip_errors.length === 0 ? (
                <span className="muted">None</span>
              ) : (
                windowSummary.sip_errors.slice(0, 4).map((e, idx) => (
                  <code key={`${e.error_code}-${e.carrier}-${idx}`} className="pill red">
                    {e.error_code}@{e.carrier}: {e.count}
                  </code>
                ))
              )}
            </span>
          </div>
          <div className="kv-row">
            <span>Campaigns</span>
            <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
              {windowSummary.campaigns.length === 0 ? (
                <span className="muted">None</span>
              ) : (
                windowSummary.campaigns.slice(0, 3).map((c) => (
                  <span key={c.campaign_id} className="pill blue" title={c.campaign_name}>
                    #{c.campaign_id}: {c.calls_total} calls (ASR {c.asr_pct}%)
                  </span>
                ))
              )}
            </span>
          </div>
          {windowSummary.short_call_ratio_pct != null && (
            <div className="kv-row">
              <span>Short Calls (≤10s)</span>
              <span className={windowSummary.short_call_ratio_pct >= 40 ? 'c-red' : 'muted'}>
                <b>{windowSummary.short_calls_le_10s ?? 0}</b> ({windowSummary.short_call_ratio_pct.toFixed(1)}%)
              </span>
            </div>
          )}
        </div>
      )}

      {employees.length > 0 && (
        <div className="kv-list" style={{ marginBottom: 12 }}>
          <div className="kv-row">
            <span>Top Agents</span>
            <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
              {employees.slice(0, 3).map((e) => (
                <span key={e.employee_id} className="pill gray" title={`${e.employee_code} · ASR ${e.asr_pct}% · ≤10s ${e.short_call_ratio_pct}%`}>
                  {e.full_name}: {e.calls_total} (ACD {e.avg_duration_s}s)
                </span>
              ))}
            </span>
          </div>
        </div>
      )}

      {sampleCdrs.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <h3 style={{ margin: '0 0 6px', fontSize: 12.5 }}>Sample Evidence CDRs (Click to Trace)</h3>
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Call ID</th>
                  <th>Time</th>
                  <th>Carrier</th>
                  <th>Result</th>
                  <th>Dur</th>
                </tr>
              </thead>
              <tbody>
                {sampleCdrs.map((c) => (
                  <tr key={c.call_id} className="clickable-row" onClick={() => onInspectCall(c.call_id)}>
                    <td>
                      <code style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                        #{c.call_id} <ExternalLink size={10} />
                      </code>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>{formatShortTime(c.start_time, timezone)}</td>
                    <td><b>{c.carrier}</b></td>
                    <td>
                      <span
                        className={`pill ${
                          /^[45]\d\d_/.test(c.result_code)
                            ? 'red'
                            : c.result_code === 'ANSWERED'
                              ? 'green'
                              : 'gray'
                        }`}
                      >
                        {c.result_code}
                      </span>
                    </td>
                    <td>{c.duration}s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
