import React, { useEffect, useState } from 'react'
import { CheckCircle2, RotateCcw } from 'lucide-react'
import { apiFetch } from '../api'
import { useFilters } from '../context/FilterContext'
import type { MLDetectorsData } from '../types'

export function MLDriftPage() {
  const { refreshTick, triggerRefresh, showToast } = useFilters()
  const [data, setData] = useState<MLDetectorsData | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    apiFetch<MLDetectorsData>('/api/v1/ml/detectors').then((res) => active && setData(res))
    return () => {
      active = false
    }
  }, [refreshTick])

  const decide = async (version: string, action: 'PROMOTE' | 'ROLLBACK') => {
    setBusy(true)
    try {
      const res = await apiFetch<{ active_version: string }>(
        `/api/v1/governance/adaptation/${encodeURIComponent(version)}/decision`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action }),
        }
      )
      showToast(`${action} applied. Active baseline: ${res.active_version}`)
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  if (!data) return <div className="widget"><p className="muted">Loading ML & Drift inventory...</p></div>

  const ad5Hold = data.evaluation_artifacts.ad5_time_slot_holdout
  const gov = data.governance
  const liveRev = data.live_review_summary
  const earlyLat = data.early_shadow?.latency

  return (
    <div>
      <div className="alert-banner warn">
        <b>Live vs Offline Benchmark Separation:</b> Status <code>{data.ground_truth_status}</code>. Live runtime volume, live NOC reviewed precision, and <code>1m/5m/15m</code> + <code>AD2</code> + <code>HST</code> shadow counts come directly from PostgreSQL; offline Precision/Recall/F1 columns explicitly denote synthetic/holdout benchmarks. HST, AD2, ADWIN, and Early 1m/5m remain strictly <code>SHADOW_ONLY</code>.
      </div>

      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-head"><span>Registered Detectors</span></div>
          <strong>{data.detectors.length}</strong>
          <small className="muted">1 Official · {data.detectors.length - 1} Shadow / Adaptive</small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Live NOC Precision</span></div>
          <strong className={liveRev?.live_precision != null ? 'c-green' : 'muted'}>
            {liveRev?.live_precision != null ? `${(liveRev.live_precision * 100).toFixed(1)}%` : 'No Reviews'}
          </strong>
          <small className="muted">
            TP: {liveRev?.confirmed_tp ?? 0} · FP: {liveRev?.false_positive_fp ?? 0} · Reviewed: {liveRev?.reviewed_total ?? 0}/{liveRev?.total_incidents ?? 0}
          </small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Shadow Eval Latency</span></div>
          <strong>{earlyLat ? `${earlyLat.eval_p50_ms.toFixed(1)} ms` : '—'}</strong>
          <small className="muted">
            P95: {earlyLat ? `${earlyLat.eval_p95_ms.toFixed(1)} ms` : '—'} · Baseline: <code>{gov.active_version}</code>
          </small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>ADWIN Drifted Hour Slots</span></div>
          <strong className="c-amber">{gov.slot_decisions.filter((s) => s.has_drift).length} / {gov.slot_decisions.length}</strong>
          <small className="muted">Uncertain ratio: {(data.uncertain_label_ratio * 100).toFixed(1)}%</small>
        </div>
      </div>

      <section className="widget" style={{ marginBottom: 16 }}>
        <div className="widget-head">
          <div>
            <h2>All Detectors Status · Live Runtime vs Offline Benchmark</h2>
            <p className="muted">Live Runtime Volume &amp; Live NOC Precision come from PostgreSQL; Offline Benchmark F1 comes from controlled synthetic/holdout artifacts</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr>
                <th>Detector</th>
                <th>Mode</th>
                <th>Status</th>
                <th>Live Volume</th>
                <th>Live NOC Prec</th>
                <th>Offline F1</th>
                <th>Provenance / Label Source</th>
              </tr>
            </thead>
            <tbody>
              {data.detectors.map((d) => (
                <tr key={d.name}>
                  <td><b><code>{d.name}</code></b></td>
                  <td><span className={`pill ${d.mode === 'OFFICIAL_ACTIVE' ? 'blue' : 'gray'}`}>{d.mode}</span></td>
                  <td><span className={`pill ${d.status.includes('ACTIVE') || d.status === 'READY' ? 'green' : 'amber'}`}>{d.status}</span></td>
                  <td><b>{d.detection_volume}</b></td>
                  <td>
                    {d.live_reviewed && d.live_reviewed.live_precision != null ? (
                      <span className="c-green"><b>{(d.live_reviewed.live_precision * 100).toFixed(0)}%</b> <span className="muted">({d.live_reviewed.confirmed_tp}/{d.live_reviewed.reviewed})</span></span>
                    ) : (
                      <span className="muted">—</span>
                    )}
                  </td>
                  <td><b>{d.metrics?.f1 != null ? d.metrics.f1.toFixed(3) : '—'}</b></td>
                  <td className="muted">{d.label_source}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {ad5Hold && (
        <div className="grid-12" style={{ marginBottom: 16 }}>
          <section className="widget span-6">
            <div className="widget-head">
              <div>
                <h2>Confusion Matrix · AD-5 Controlled Holdout (Candidate v2)</h2>
                <p className="muted">Source: `p1_8_evidence/ad5_time_slot_adaptation_eval.json` (Controlled Synthetic)</p>
              </div>
              <span className="pill amber">SYNTHETIC HOLDOUT</span>
            </div>
            <div className="cm-grid">
              <div className="cm-cell good"><span>True Positive (TP)</span><strong>{ad5Hold.candidate.tp}</strong></div>
              <div className="cm-cell warn"><span>False Positive (FP)</span><strong>{ad5Hold.candidate.fp}</strong></div>
              <div className="cm-cell danger"><span>False Negative (FN)</span><strong>{ad5Hold.candidate.fn}</strong></div>
              <div className="cm-cell good"><span>True Negative (TN)</span><strong>{ad5Hold.candidate.tn}</strong></div>
            </div>
            <div className="callout">
              Current v1 F1: <b>{ad5Hold.current.f1.toFixed(3)}</b> ({ad5Hold.current.false_alarms_per_day} FP/day) → Candidate v2 F1:{' '}
              <b className="c-green">{ad5Hold.candidate.f1.toFixed(3)}</b> ({ad5Hold.candidate.false_alarms_per_day} FP/day)
            </div>
          </section>

          <section className="widget span-6">
            <div className="widget-head">
              <div>
                <h2>Live Shadow Adaptation Candidate</h2>
                <p className="muted">Explicit human approval required; rollback preserved</p>
              </div>
              <span className="pill blue">{gov.mode}</span>
            </div>
            {gov.shadow_candidate ? (
              <>
                <div className="kv-list">
                  <div className="kv-row"><span>Candidate ID</span><code>{gov.shadow_candidate.candidate_id}</code></div>
                  <div className="kv-row"><span>Adapted Hours</span><b>{gov.shadow_candidate.adapted_hours.map((h) => `${h}:00`).join(', ')}</b></div>
                  <div className="kv-row"><span>Current → Candidate F1</span><b>{gov.shadow_candidate.evaluation.current.f1.toFixed(3)} → {gov.shadow_candidate.evaluation.candidate.f1.toFixed(3)}</b></div>
                  <div className="kv-row"><span>False Alarms / Day</span><b>{gov.shadow_candidate.evaluation.current.false_alarms_per_day} → {gov.shadow_candidate.evaluation.candidate.false_alarms_per_day}</b></div>
                  <div className="kv-row"><span>Untouched Hours Degraded</span><b>{gov.shadow_candidate.evaluation.untouched_hours_degraded ? 'YES (Blocked)' : 'NO (Safe)'}</b></div>
                </div>
                <div style={{ marginTop: 14, display: 'flex', gap: 8 }}>
                  <button className="btn primary sm" disabled={busy} onClick={() => decide(gov.shadow_candidate!.candidate_id, 'PROMOTE')}>
                    <CheckCircle2 size={13} /> Approve Promote Candidate
                  </button>
                </div>
              </>
            ) : (
              <p className="muted">No shadow candidate pending review (no hour slot met sustained healthy drift gate).</p>
            )}
          </section>
        </div>
      )}

      <section className="widget" style={{ marginBottom: 16 }}>
        <div className="widget-head">
          <div>
            <h2>ADWIN Drift & Learning Controller Guardrails by Hour Slot</h2>
            <p className="muted">Healthy multi-day shifts recommend review; unhealthy call outcomes force SUPPRESS_UPDATE</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr>
                <th>Hour</th>
                <th>Baseline → Recent Mean</th>
                <th>ADWIN Drift</th>
                <th>Call-Outcome Health</th>
                <th>NOC Feedback</th>
                <th>Controller Action</th>
              </tr>
            </thead>
            <tbody>
              {gov.slot_decisions.map((s) => (
                <tr key={s.hour}>
                  <td><b>{String(s.hour).padStart(2, '0')}:00</b></td>
                  <td>{s.current_mean_calls.toFixed(0)} → <b>{s.recent_mean_calls.toFixed(0)}</b></td>
                  <td><span className={`pill ${s.has_drift ? 'amber' : 'gray'}`}>{s.has_drift ? `DRIFT (${s.drift_event_count})` : 'STABLE'}</span></td>
                  <td>
                    <span className={`pill ${s.call_outcome_health.healthy ? 'green' : 'red'}`}>
                      {s.call_outcome_health.healthy ? 'HEALTHY' : 'UNHEALTHY'}
                    </span>
                    <span className="muted" style={{ marginLeft: 8 }}>
                      err {((s.call_outcome_health.mean_technical_failure_rate ?? 0) * 100).toFixed(1)}% · acd {s.call_outcome_health.mean_avg_duration_seconds ?? 0}s
                    </span>
                  </td>
                  <td className="muted">FP: {s.noc_feedback.false_positive_reviews} · Conf: {s.noc_feedback.confirmed_anomaly_reviews}</td>
                  <td><span className={`pill ${s.action === 'RECOMMEND_REVIEW' ? 'blue' : s.action === 'OBSERVE' ? 'amber' : 'gray'}`}>{s.action}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="widget">
        <div className="widget-head">
          <div>
            <h2>Version History & Rollback</h2>
            <p className="muted">Every baseline version is tracked with rollback lineage</p>
          </div>
        </div>
        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr><th>Version</th><th>Parent</th><th>Status</th><th>Adapted Hours</th><th>Action</th></tr>
            </thead>
            <tbody>
              {gov.versions.map((v) => (
                <tr key={v.version}>
                  <td><code>{v.version}</code></td>
                  <td><code>{v.parent_version ?? '—'}</code></td>
                  <td><span className={`pill ${v.status === 'ACTIVE' ? 'green' : v.status === 'SHADOW' ? 'blue' : 'gray'}`}>{v.status}</span></td>
                  <td>{v.adapted_hours.length ? v.adapted_hours.map((h) => `${h}:00`).join(', ') : 'Default'}</td>
                  <td>
                    {v.status === 'ACTIVE' && v.parent_version && (
                      <button className="btn danger sm" disabled={busy} onClick={() => decide(v.version, 'ROLLBACK')}>
                        <RotateCcw size={12} /> Rollback to {v.parent_version}
                      </button>
                    )}
                    {v.status === 'SHADOW' && (
                      <button className="btn primary sm" disabled={busy} onClick={() => decide(v.version, 'PROMOTE')}>
                        Promote
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}
