import React, { useEffect, useMemo, useState } from 'react'
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  GitBranch,
  Layers,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import type { EChartsCoreOption } from 'echarts/core'
import { apiFetch, formatShortTime } from '../api'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { MLDetectorsData, SlotDecision } from '../types'

type SubTab = 'drift' | 'detectors' | 'versions'

const DETECTOR_CATALOG: Record<string, { label: string; group: string; summary: string }> = {
  P1_4_STATIC: {
    label: 'Official Rule (15m SQL)',
    group: 'Official Rule',
    summary: 'Wilson 95% SIP failure guard, PBX traffic drop, and hourly baseline Z-score.',
  },
  EARLY_1M_5M_SHADOW: {
    label: 'Fast & Sustained Burst (1m / 5m)',
    group: 'Early Streaming',
    summary: '60s & 5m event-time burst detectors catching outages before 15m SQL closes.',
  },
  AD2_DYNAMIC: {
    label: 'Adaptive Baseline (AD2)',
    group: 'Adaptive Threshold',
    summary: 'Leak-free rolling temporal & per-carrier Z-score baseline (prequential).',
  },
  HST_RUNTIME_SHADOW: {
    label: 'AI Pattern (HST Online)',
    group: 'Online ML',
    summary: 'Half-Space Trees scoring hour-residualized 4D KPIs online (score-then-update).',
  },
  ML_IF_ONLY: {
    label: 'Isolation Forest (Offline)',
    group: 'Offline Benchmark',
    summary: 'Static 11-feature IsolationForest benchmark artifact (no online drift learning).',
  },
  ML_ENGINE_FULL: {
    label: 'Stuck-Bot & Quality Guard',
    group: 'Quality Rule + ML',
    summary: 'Flags silent quality drops (ACD ≤ 6s or conn ≤ 35%) when SIP 5xx is low.',
  },
  ADWIN_DRIFT: {
    label: 'ADWIN Drift Monitor',
    group: 'Drift Detection',
    summary: 'Tracks distribution shifts per business hour (08:00–17:00) via Hoeffding bound.',
  },
  LEARNING_CONTROLLER: {
    label: 'Learning Controller',
    group: 'Governance Guardrail',
    summary: 'Combines ADWIN + call health + NOC reviews to propose safe baseline versions.',
  },
}

function p2SurgeLimit(mean: number, stddev: number): number {
  return Math.ceil(Math.max(mean + 2.5 * Math.max(stddev, 10), mean + 60))
}

function formatSlotReason(slot: SlotDecision): string {
  const violations = slot.call_outcome_health.violations ?? []
  if (violations.length > 0) {
    const human = violations.map((v) => {
      if (v.startsWith('confirmed_noc_anomalies=')) {
        return `${v.split('=')[1]} confirmed issue(s)`
      }
      if (v.startsWith('mean_technical_failure_rate=')) {
        const pct = ((slot.call_outcome_health.mean_technical_failure_rate ?? 0) * 100).toFixed(1)
        return `SIP err ${pct}% > 5%`
      }
      if (v.startsWith('mean_connection_rate=')) {
        const pct = ((slot.call_outcome_health.mean_connection_rate ?? 0) * 100).toFixed(1)
        return `Conn ${pct}% < 45%`
      }
      if (v.startsWith('mean_avg_duration_seconds=')) {
        return `ACD ${slot.call_outcome_health.mean_avg_duration_seconds ?? 0}s < 15s`
      }
      return v
    })
    return `Blocked: ${human.join(' · ')}`
  }
  if (slot.action === 'RECOMMEND_REVIEW') {
    const triggers: string[] = []
    if (slot.has_drift) triggers.push(`ADWIN drift (${slot.drift_event_count})`)
    if (slot.noc_feedback.false_positive_reviews >= 3) {
      triggers.push(`${slot.noc_feedback.false_positive_reviews} "Not an Issue" reviews`)
    }
    return `Ready: Healthy ${slot.sustained_days}d · ${triggers.join(' + ')}`
  }
  if (slot.action === 'OBSERVE') {
    return `Observing: ${slot.sustained_days}/${slot.min_sustained_days} sustained days`
  }
  return 'Stable: No drift and < 3 "Not an Issue" reviews'
}

export function MLDriftPage() {
  const { refreshTick, triggerRefresh, showToast, prefs, askAI } = useFilters()
  const [data, setData] = useState<MLDetectorsData | null>(null)
  const [subTab, setSubTab] = useState<SubTab>('drift')
  const [expandedVersion, setExpandedVersion] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [scanBusy, setScanBusy] = useState(false)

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
      showToast(`${action} applied · Active baseline is now ${res.active_version}`)
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const runShadowScan = async () => {
    setScanBusy(true)
    try {
      const res = await apiFetch<{ early_alerts: number; ad2_alerts: number; hst_alerts: number; eval_duration_ms: number }>(
        '/api/v1/anomalies/early-shadow/run',
        { method: 'POST' }
      )
      showToast(
        `Shadow scan done in ${res.eval_duration_ms}ms · Early: ${res.early_alerts} · AD2: ${res.ad2_alerts} · HST: ${res.hst_alerts}`
      )
      triggerRefresh()
    } finally {
      setScanBusy(false)
    }
  }

  const slotChartOption = useMemo<EChartsCoreOption>(() => {
    if (!data) return {}
    const slots = data.governance.slot_decisions
    const candProfiles = data.governance.shadow_candidate?.hour_profiles ?? {}
    const activeProfiles = data.governance.active_hour_profiles ?? {}
    const labels = slots.map((s) => `${String(s.hour).padStart(2, '0')}:00`)
    const baselineSeries = slots.map((s) => Math.round(s.current_mean_calls))
    const recentSeries = slots.map((s) => ({
      value: Math.round(s.recent_mean_calls),
      itemStyle: {
        color:
          s.action === 'RECOMMEND_REVIEW'
            ? '#22c55e'
            : !s.call_outcome_health.healthy
              ? '#ef4444'
              : '#3b82f6',
      },
    }))
    const proposedSeries = slots.map((s) => {
      const p = candProfiles[String(s.hour)]
      return p ? Math.round(p.mean) : null
    })

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : []
          const idx = (arr[0] as { dataIndex?: number } | undefined)?.dataIndex ?? 0
          const s = slots[idx]
          if (!s) return ''
          const baseProf = activeProfiles[String(s.hour)]
          const baseStd = baseProf ? Math.round(baseProf.stddev) : 0
          const shiftPct =
            s.current_mean_calls > 0
              ? (((s.recent_mean_calls - s.current_mean_calls) / s.current_mean_calls) * 100).toFixed(1)
              : '0.0'
          const cand = candProfiles[String(s.hour)]
          const errPct = ((s.call_outcome_health.mean_technical_failure_rate ?? 0) * 100).toFixed(1)
          const connPct = ((s.call_outcome_health.mean_connection_rate ?? 0) * 100).toFixed(1)
          return [
            `<b>${String(s.hour).padStart(2, '0')}:00 – ${String(s.hour + 1).padStart(2, '0')}:00</b>`,
            `Active Baseline: <b>${Math.round(s.current_mean_calls)} ± ${baseStd}</b> calls/15m`,
            `Recent Observed: <b>${Math.round(s.recent_mean_calls)}</b> calls/15m (${Number(shiftPct) >= 0 ? '+' : ''}${shiftPct}%)`,
            cand ? `Proposed Shadow: <b style="color:#a855f7">${Math.round(cand.mean)} ± ${Math.round(cand.stddev)}</b> (P2 > ${p2SurgeLimit(cand.mean, cand.stddev)})` : '',
            `Health: <b>${s.call_outcome_health.healthy ? 'HEALTHY' : 'UNHEALTHY'}</b> · Err ${errPct}% · Conn ${connPct}% · ACD ${s.call_outcome_health.mean_avg_duration_seconds ?? 0}s`,
            `NOC Reviews: Not-an-Issue ${s.noc_feedback.false_positive_reviews} · Confirmed ${s.noc_feedback.confirmed_anomaly_reviews}`,
            `<span style="color:#94a3b8">${formatSlotReason(s)}</span>`,
          ]
            .filter(Boolean)
            .join('<br/>')
        },
      },
      legend: {
        top: 0,
        data: ['Active Baseline Mean', 'Recent Observed Mean', 'Proposed Shadow Mean'],
      },
      grid: { left: 48, right: 20, top: 34, bottom: 28 },
      xAxis: { type: 'category', data: labels },
      yAxis: { type: 'value', name: 'Calls / 15m' },
      series: [
        {
          name: 'Active Baseline Mean',
          type: 'bar',
          barMaxWidth: 20,
          itemStyle: { color: '#64748b', opacity: 0.75, borderRadius: [3, 3, 0, 0] },
          data: baselineSeries,
        },
        {
          name: 'Recent Observed Mean',
          type: 'bar',
          barMaxWidth: 20,
          itemStyle: { borderRadius: [3, 3, 0, 0] },
          data: recentSeries,
        },
        {
          name: 'Proposed Shadow Mean',
          type: 'line',
          symbol: 'diamond',
          symbolSize: 10,
          connectNulls: false,
          lineStyle: { width: 2, type: 'dashed', color: '#a855f7' },
          itemStyle: { color: '#a855f7' },
          data: proposedSeries,
        },
      ],
    }
  }, [data])

  const detectorVolumeOption = useMemo<EChartsCoreOption>(() => {
    if (!data) return {}
    const items = data.detectors.filter((d) => d.name !== 'ADWIN_DRIFT' && d.name !== 'LEARNING_CONTROLLER')
    return {
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 195, right: 32, top: 12, bottom: 24 },
      xAxis: { type: 'value', name: 'Detections' },
      yAxis: {
        type: 'category',
        inverse: true,
        data: items.map((d) => DETECTOR_CATALOG[d.name]?.label ?? d.name),
      },
      series: [
        {
          type: 'bar',
          barMaxWidth: 18,
          data: items.map((d) => ({
            value: d.detection_volume,
            itemStyle: {
              color: d.mode === 'OFFICIAL_ACTIVE' ? '#3b82f6' : d.name === 'HST_RUNTIME_SHADOW' ? '#a855f7' : '#0ea5e9',
              borderRadius: [0, 4, 4, 0],
            },
          })),
          label: { show: true, position: 'right', formatter: '{c}' },
        },
      ],
    }
  }, [data])

  if (!data) {
    return (
      <div className="widget">
        <p className="muted">Loading ML &amp; Drift Workbench...</p>
      </div>
    )
  }

  const gov = data.governance
  const liveRev = data.live_review_summary
  const earlyLat = data.early_shadow?.latency
  const ad5Hold = data.evaluation_artifacts.ad5_time_slot_holdout
  const cand = gov.shadow_candidate
  const activeProfiles = gov.active_hour_profiles ?? {}
  const readySlots = gov.slot_decisions.filter((s) => s.action === 'RECOMMEND_REVIEW')
  const blockedSlots = gov.slot_decisions.filter((s) => !s.call_outcome_health.healthy)
  const driftedCount = gov.slot_decisions.filter((s) => s.has_drift).length
  const hasOfflineMetrics = data.detectors.some((d) => d.metrics?.f1 != null)

  return (
    <div>
      {/* Executive MLOps Summary Strip */}
      <div className="kpi-grid-4" style={{ marginBottom: 14 }}>
        <div
          className="kpi-card clickable"
          onClick={() => setSubTab(cand ? 'drift' : 'versions')}
          title="Currently active P1.4 hourly baseline profile"
        >
          <div className="kpi-head">
            <span>Active Baseline</span>
            <GitBranch size={13} className="c-blue" />
          </div>
          <strong style={{ fontSize: 19 }}>{gov.active_version}</strong>
          <small className="muted">
            {cand ? (
              <span className="c-green">Proposal ready: {cand.adapted_hours.map((h) => `${h}:00`).join(', ')}</span>
            ) : (
              'No pending threshold proposal'
            )}
          </small>
        </div>

        <div className="kpi-card" title="Calculated strictly from live NOC reviews in PostgreSQL">
          <div className="kpi-head">
            <span>Live Reviewed Precision</span>
            <Activity size={13} className="c-green" />
          </div>
          <strong
            className={
              liveRev?.live_precision == null
                ? 'muted'
                : liveRev.live_precision >= 0.7
                  ? 'c-green'
                  : liveRev.live_precision >= 0.4
                    ? 'c-amber'
                    : 'c-red'
            }
          >
            {liveRev?.live_precision != null ? `${(liveRev.live_precision * 100).toFixed(1)}%` : 'No Reviews'}
          </strong>
          <small className="muted">
            TP: {liveRev?.confirmed_tp ?? 0} · Not-Issue: {liveRev?.false_positive_fp ?? 0} · Reviewed:{' '}
            {liveRev?.reviewed_total ?? 0}/{liveRev?.total_incidents ?? 0}
          </small>
        </div>

        <div
          className="kpi-card clickable"
          onClick={() => setSubTab('drift')}
          title="Hour slots passing all health guardrails vs blocked by incidents/errors"
        >
          <div className="kpi-head">
            <span>Hour-Slot Readiness</span>
            <ShieldCheck size={13} className="c-amber" />
          </div>
          <strong className={readySlots.length > 0 ? 'c-green' : ''}>
            {readySlots.length} / {gov.slot_decisions.length} ready
          </strong>
          <small className="muted">
            {blockedSlots.length} blocked by health · {driftedCount} ADWIN drift · Unreviewed {(data.uncertain_label_ratio * 100).toFixed(0)}%
          </small>
        </div>

        <div className="kpi-card clickable" onClick={() => setSubTab('detectors')}>
          <div className="kpi-head">
            <span>Shadow Pipeline</span>
            <Layers size={13} className="c-purple" />
          </div>
          <strong>{earlyLat ? `${earlyLat.eval_p50_ms.toFixed(1)} ms` : '—'}</strong>
          <small className="muted">
            P95: {earlyLat ? `${earlyLat.eval_p95_ms.toFixed(1)} ms` : '—'} · {data.detectors.length} detectors (Shadow-Only)
          </small>
        </div>
      </div>

      {/* Sub-tab Navigation + Action Bar */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, marginBottom: 14 }}>
        <div className="tab-strip" style={{ marginBottom: 0 }}>
          <button className={subTab === 'drift' ? 'tab-btn active' : 'tab-btn'} onClick={() => setSubTab('drift')}>
            Drift &amp; Adaptation {cand ? `(${cand.adapted_hours.length} ready)` : ''}
          </button>
          <button className={subTab === 'detectors' ? 'tab-btn active' : 'tab-btn'} onClick={() => setSubTab('detectors')}>
            Detectors &amp; Shadow ({data.detectors.length})
          </button>
          <button className={subTab === 'versions' ? 'tab-btn active' : 'tab-btn'} onClick={() => setSubTab('versions')}>
            Versions &amp; Rollback ({gov.versions.length})
          </button>
        </div>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn sm" disabled={scanBusy} onClick={() => void runShadowScan()}>
            <RefreshCw size={12} /> {scanBusy ? 'Scanning...' : 'Run Shadow Scan'}
          </button>
          <button
            className="btn sm"
            onClick={() =>
              askAI(
                `Đánh giá trạng thái ML & Drift hiện tại (baseline ${gov.active_version}, Live Precision ${liveRev?.live_precision != null ? `${(liveRev.live_precision * 100).toFixed(1)}%` : 'N/A'}, ${readySlots.length} khung giờ đề xuất thích nghi${cand ? ` là ${cand.adapted_hours.map((h) => `${h}:00`).join(', ')} với F1 delta ${cand.evaluation.improvement_f1 >= 0 ? '+' : ''}${cand.evaluation.improvement_f1.toFixed(3)}` : ''}) và tư vấn có nên Promote không`
              )
            }
          >
            <Sparkles size={12} /> Ask AI Advisor
          </button>
        </div>
      </div>

      {/* ================= SUB-TAB 1: DRIFT & ADAPTATION ================= */}
      {subTab === 'drift' && (
        <>
          <section className="widget" style={{ marginBottom: 16 }}>
            <div className="widget-head">
              <div>
                <h2>Hourly Baseline vs Observed Traffic &amp; Shadow Proposal (08:00–17:00)</h2>
                <p className="muted">
                  Green bar = Ready to adapt (healthy ≥ 3d) · Blue bar = Healthy stable · Red bar = Blocked by SIP errors or confirmed issues · Purple diamond = Proposed baseline
                </p>
              </div>
              <span className="pill blue">ACTIVE: {gov.active_version}</span>
            </div>
            <EChartBox option={slotChartOption} height={275} />
          </section>

          {/* Pending Baseline Change Proposal — ALWAYS visible whenever a candidate exists */}
          <section className="widget" style={{ marginBottom: 16 }}>
            <div className="widget-head">
              <div>
                <h2>Baseline Adaptation Proposal (Before → After)</h2>
                <p className="muted">
                  Only approved healthy hour slots change; all other business hours remain untouched. Human approval is required to activate.
                </p>
              </div>
              {cand ? (
                <span className={`pill ${cand.evaluation.recommendation === 'ACCEPT_CANDIDATE' ? 'green' : 'amber'}`}>
                  {cand.evaluation.recommendation}
                </span>
              ) : (
                <span className="pill gray">NO PENDING PROPOSAL</span>
              )}
            </div>

            {cand ? (
              <>
                <div className="grid-12" style={{ marginBottom: 12 }}>
                  {/* Before -> After Threshold Diff Table */}
                  <div className="span-7">
                    <div className="table-wrap">
                      <table className="dense-table">
                        <thead>
                          <tr>
                            <th>Adapted Hour</th>
                            <th>Current ({cand.parent_version})</th>
                            <th>Current P2 Limit</th>
                            <th>Proposed ({cand.candidate_id.slice(0, 14)}…)</th>
                            <th>Proposed P2 Limit</th>
                            <th>Mean Shift</th>
                          </tr>
                        </thead>
                        <tbody>
                          {cand.adapted_hours.map((h) => {
                            const cur = activeProfiles[String(h)] ?? { mean: 0, stddev: 0 }
                            const next = cand.hour_profiles[String(h)] ?? { mean: 0, stddev: 0 }
                            const shiftPct = cur.mean > 0 ? ((next.mean - cur.mean) / cur.mean) * 100 : 0
                            return (
                              <tr key={h}>
                                <td><b>{String(h).padStart(2, '0')}:00</b></td>
                                <td>{cur.mean.toFixed(0)} ± {cur.stddev.toFixed(0)}</td>
                                <td className="muted">&gt; {p2SurgeLimit(cur.mean, cur.stddev)}</td>
                                <td><b className="c-green">{next.mean.toFixed(0)} ± {next.stddev.toFixed(0)}</b></td>
                                <td><b>&gt; {p2SurgeLimit(next.mean, next.stddev)}</b></td>
                                <td>
                                  <span className={`pill ${shiftPct >= 0 ? 'blue' : 'amber'}`}>
                                    {shiftPct >= 0 ? '+' : ''}{shiftPct.toFixed(1)}%
                                  </span>
                                </td>
                              </tr>
                            )
                          })}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Holdout Validation Scorecard */}
                  <div className="span-5">
                    <div className="kv-list">
                      <div className="kv-row">
                        <span>Candidate Version</span>
                        <code>{cand.candidate_id}</code>
                      </div>
                      <div className="kv-row">
                        <span>Holdout F1 (Current → Proposed)</span>
                        <b>
                          {cand.evaluation.current.f1.toFixed(3)} →{' '}
                          <span className={cand.evaluation.improvement_f1 >= 0 ? 'c-green' : 'c-red'}>
                            {cand.evaluation.candidate.f1.toFixed(3)} ({cand.evaluation.improvement_f1 >= 0 ? '+' : ''}
                            {cand.evaluation.improvement_f1.toFixed(3)})
                          </span>
                        </b>
                      </div>
                      <div className="kv-row">
                        <span>Precision / Recall</span>
                        <b>
                          {(cand.evaluation.candidate.precision * 100).toFixed(1)}% / {(cand.evaluation.candidate.recall * 100).toFixed(1)}%
                        </b>
                      </div>
                      <div className="kv-row">
                        <span>False Alarms / Day (Holdout)</span>
                        <b>
                          {cand.evaluation.current.false_alarms_per_day} →{' '}
                          <span className="c-green">{cand.evaluation.candidate.false_alarms_per_day}</span>
                        </b>
                      </div>
                      <div className="kv-row">
                        <span>Holdout Matrix (TP / FP / TN / FN)</span>
                        <code>
                          {cand.evaluation.candidate.tp ?? '—'} / {cand.evaluation.candidate.fp ?? '—'} /{' '}
                          {cand.evaluation.candidate.tn ?? '—'} / {cand.evaluation.candidate.fn ?? '—'}
                        </code>
                      </div>
                      <div className="kv-row">
                        <span>Untouched Hours ({gov.slot_decisions.length - cand.adapted_hours.length} slots)</span>
                        <span className={`pill ${cand.evaluation.untouched_hours_degraded ? 'red' : 'green'}`}>
                          {cand.evaluation.untouched_hours_degraded ? 'DEGRADED (BLOCKED)' : 'NO DEGRADATION (SAFE)'}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>

                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                  <button
                    className="btn primary sm"
                    disabled={busy || cand.evaluation.untouched_hours_degraded}
                    onClick={() => void decide(cand.candidate_id, 'PROMOTE')}
                  >
                    <CheckCircle2 size={13} /> Approve &amp; Promote ({cand.adapted_hours.map((h) => `${h}:00`).join(', ')})
                  </button>
                  <button
                    className="btn sm"
                    onClick={() => {
                      const diffText = cand.adapted_hours
                        .map((h) => {
                          const cur = activeProfiles[String(h)]
                          const next = cand.hour_profiles[String(h)]
                          return `${h}:00 (${cur?.mean.toFixed(0) ?? '?'} -> ${next?.mean.toFixed(0) ?? '?'})`
                        })
                        .join(', ')
                      askAI(
                        `Kiểm tra đề xuất nâng baseline ${cand.candidate_id} từ ${cand.parent_version} cho các khung giờ ${diffText}, holdout F1 ${cand.evaluation.current.f1.toFixed(3)} -> ${cand.evaluation.candidate.f1.toFixed(3)}, false alarms/day ${cand.evaluation.current.false_alarms_per_day} -> ${cand.evaluation.candidate.false_alarms_per_day}, untouched_hours_degraded=${cand.evaluation.untouched_hours_degraded}. Đánh giá rủi ro trước khi Promote.`
                      )
                    }}
                  >
                    <Sparkles size={13} /> Ask AI to Review Proposal
                  </button>
                </div>
              </>
            ) : (
              <div className="muted" style={{ fontSize: 12.5 }}>
                No hour slot currently satisfies all 3 promotion gates (Healthy call outcomes + ADWIN drift or ≥ 3 &ldquo;Not an Issue&rdquo; reviews + ≥ 3 sustained days).
              </div>
            )}
          </section>

          {/* Hour-Slot Guardrail Matrix with Explicit Reasons */}
          <section className="widget">
            <div className="widget-head">
              <div>
                <h2>Hour-Slot Guardrail Matrix (08:00–17:00)</h2>
                <p className="muted">
                  Exact numeric inputs &amp; guardrail decision per hour (Health rules: Conf = 0, SIP err ≤ 5%, Conn ≥ 45%, ACD ≥ 15s)
                </p>
              </div>
            </div>
            <div className="table-wrap">
              <table className="dense-table">
                <thead>
                  <tr>
                    <th>Hour</th>
                    <th>Active Baseline</th>
                    <th>Recent Mean (Shift)</th>
                    <th>Call Health (Err · Conn · ACD)</th>
                    <th>NOC Reviews</th>
                    <th>Decision</th>
                    <th>Why / Guardrail Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {gov.slot_decisions.map((s) => {
                    const baseProf = activeProfiles[String(s.hour)]
                    const shiftPct =
                      s.current_mean_calls > 0
                        ? ((s.recent_mean_calls - s.current_mean_calls) / s.current_mean_calls) * 100
                        : 0
                    const errPct = ((s.call_outcome_health.mean_technical_failure_rate ?? 0) * 100).toFixed(1)
                    const connPct = ((s.call_outcome_health.mean_connection_rate ?? 0) * 100).toFixed(1)
                    return (
                      <tr key={s.hour}>
                        <td><b>{String(s.hour).padStart(2, '0')}:00</b></td>
                        <td>
                          {s.current_mean_calls.toFixed(0)}
                          {baseProf ? <span className="muted"> ± {baseProf.stddev.toFixed(0)}</span> : null}
                        </td>
                        <td>
                          <b>{s.recent_mean_calls.toFixed(0)}</b>{' '}
                          <span className={Math.abs(shiftPct) >= 25 ? 'c-amber' : 'muted'} style={{ fontSize: 11 }}>
                            ({shiftPct >= 0 ? '+' : ''}{shiftPct.toFixed(0)}%)
                          </span>
                        </td>
                        <td>
                          <span className={`pill ${s.call_outcome_health.healthy ? 'green' : 'red'}`}>
                            {s.call_outcome_health.healthy ? 'HEALTHY' : 'BLOCKED'}
                          </span>
                          <span className="muted" style={{ marginLeft: 8, fontSize: 11.5 }}>
                            {errPct}% err · {connPct}% conn · {s.call_outcome_health.mean_avg_duration_seconds ?? 0}s
                          </span>
                        </td>
                        <td className="muted" style={{ whiteSpace: 'nowrap' }}>
                          Not-Issue: <b>{s.noc_feedback.false_positive_reviews}</b> · Conf:{' '}
                          <b className={s.noc_feedback.confirmed_anomaly_reviews > 0 ? 'c-red' : ''}>
                            {s.noc_feedback.confirmed_anomaly_reviews}
                          </b>
                        </td>
                        <td>
                          <span
                            className={`pill ${
                              s.action === 'RECOMMEND_REVIEW' ? 'green' : s.action === 'OBSERVE' ? 'amber' : 'gray'
                            }`}
                          >
                            {s.action === 'RECOMMEND_REVIEW'
                              ? 'READY'
                              : s.action === 'OBSERVE'
                                ? 'OBSERVE'
                                : 'HOLD'}
                          </span>
                        </td>
                        <td className="muted" style={{ fontSize: 12 }}>
                          {formatSlotReason(s)}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      {/* ================= SUB-TAB 2: DETECTORS & SHADOW ================= */}
      {subTab === 'detectors' && (
        <>
          <section className="widget" style={{ marginBottom: 16 }}>
            <div className="widget-head">
              <div>
                <h2>Live Detection Volume Comparison (PostgreSQL Runtime)</h2>
                <p className="muted">
                  Side-by-side count of signals emitted by the Official 15m Rule vs Shadow Streaming &amp; Online ML detectors
                </p>
              </div>
              <span className="pill gray">SHADOW SIGNALS NEVER AUTO-ALERT</span>
            </div>
            <EChartBox option={detectorVolumeOption} height={220} />
          </section>

          <section className="widget" style={{ marginBottom: 16 }}>
            <div className="widget-head">
              <div>
                <h2>Registered Detectors Inventory ({data.detectors.length})</h2>
                <p className="muted">
                  Clear separation between Official Baseline (production truth) and Shadow-Only experimental/adaptive detectors
                </p>
              </div>
            </div>
            <div className="table-wrap">
              <table className="dense-table">
                <thead>
                  <tr>
                    <th>Detector</th>
                    <th>Role</th>
                    <th>Mode / Status</th>
                    <th>Live Volume</th>
                    <th>Live NOC Precision</th>
                    {hasOfflineMetrics && <th>Offline F1</th>}
                    <th>What It Solves</th>
                  </tr>
                </thead>
                <tbody>
                  {data.detectors.map((d) => {
                    const cat = DETECTOR_CATALOG[d.name]
                    return (
                      <tr key={d.name}>
                        <td>
                          <b>{cat?.label ?? d.name}</b>
                          <div className="muted" style={{ fontSize: 11 }}>
                            <code>{d.name}</code>
                          </div>
                        </td>
                        <td>
                          <span className="pill gray">{cat?.group ?? d.role}</span>
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <span className={`pill ${d.mode === 'OFFICIAL_ACTIVE' ? 'blue' : 'purple'}`}>{d.mode}</span>
                          <div style={{ marginTop: 4 }}>
                            <span className={`pill ${d.status.includes('ACTIVE') || d.status === 'READY' ? 'green' : 'amber'}`}>
                              {d.status}
                            </span>
                          </div>
                        </td>
                        <td><b>{d.detection_volume.toLocaleString()}</b></td>
                        <td>
                          {d.live_reviewed && d.live_reviewed.live_precision != null ? (
                            <span className={d.live_reviewed.live_precision >= 0.7 ? 'c-green' : 'c-amber'}>
                              <b>{(d.live_reviewed.live_precision * 100).toFixed(1)}%</b>{' '}
                              <span className="muted">
                                ({d.live_reviewed.confirmed_tp}/{d.live_reviewed.reviewed})
                              </span>
                            </span>
                          ) : (
                            <span className="muted">Shadow only</span>
                          )}
                        </td>
                        {hasOfflineMetrics && (
                          <td><b>{d.metrics?.f1 != null ? d.metrics.f1.toFixed(3) : '—'}</b></td>
                        )}
                        <td className="muted" style={{ fontSize: 12, maxWidth: 340 }}>
                          {cat?.summary ?? d.label_source}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {ad5Hold && (
            <section className="widget">
              <div className="widget-head">
                <div>
                  <h2>Offline Synthetic Holdout Confusion Matrix (AD-5 Benchmark)</h2>
                  <p className="muted">Controlled synthetic benchmark artifact — strictly separated from Live NOC metrics</p>
                </div>
                <span className="pill amber">SYNTHETIC BENCHMARK</span>
              </div>
              <div className="cm-grid">
                <div className="cm-cell good"><span>True Positive (TP)</span><strong>{ad5Hold.candidate.tp}</strong></div>
                <div className="cm-cell warn"><span>False Positive (FP)</span><strong>{ad5Hold.candidate.fp}</strong></div>
                <div className="cm-cell danger"><span>False Negative (FN)</span><strong>{ad5Hold.candidate.fn}</strong></div>
                <div className="cm-cell good"><span>True Negative (TN)</span><strong>{ad5Hold.candidate.tn}</strong></div>
              </div>
            </section>
          )}
        </>
      )}

      {/* ================= SUB-TAB 3: VERSIONS & ROLLBACK ================= */}
      {subTab === 'versions' && (
        <section className="widget">
          <div className="widget-head">
            <div>
              <h2>Baseline Version Lineage &amp; Instant Rollback</h2>
              <p className="muted">
                Every baseline snapshot is stored in <code>public.baseline_versions</code>. Inspect exact hourly thresholds before promoting or rolling back.
              </p>
            </div>
            <span className="pill green">ACTIVE: {gov.active_version}</span>
          </div>
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Version</th>
                  <th>Parent</th>
                  <th>Status</th>
                  <th>Adapted Hours</th>
                  <th>Updated</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {gov.versions.map((v) => {
                  const isExpanded = expandedVersion === v.version
                  const prof = v.hour_profiles ?? (v.version === gov.active_version ? activeProfiles : {})
                  const hours = Object.keys(prof)
                    .map((k) => Number(k))
                    .filter((n) => !Number.isNaN(n))
                    .sort((a, b) => a - b)

                  return (
                    <React.Fragment key={v.version}>
                      <tr>
                        <td>
                          <button
                            type="button"
                            className="btn sm"
                            style={{ padding: '2px 6px', marginRight: 6 }}
                            onClick={() => setExpandedVersion(isExpanded ? null : v.version)}
                            title="Inspect 10-hour baseline profile"
                          >
                            {isExpanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                          </button>
                          <code>{v.version}</code>
                        </td>
                        <td><code>{v.parent_version ?? '—'}</code></td>
                        <td>
                          <span
                            className={`pill ${
                              v.status === 'ACTIVE'
                                ? 'green'
                                : v.status === 'SHADOW'
                                  ? 'blue'
                                  : v.status === 'ROLLED_BACK'
                                    ? 'amber'
                                    : 'gray'
                            }`}
                          >
                            {v.status}
                          </span>
                        </td>
                        <td>
                          {v.adapted_hours.length
                            ? v.adapted_hours.map((h) => `${String(h).padStart(2, '0')}:00`).join(', ')
                            : 'Default (all 10 hours)'}
                        </td>
                        <td className="muted" style={{ whiteSpace: 'nowrap' }}>
                          {formatShortTime(v.updated_at, prefs.timezone)}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <div style={{ display: 'flex', gap: 6 }}>
                            <button
                              className="btn sm"
                              onClick={() => setExpandedVersion(isExpanded ? null : v.version)}
                            >
                              {isExpanded ? 'Hide Thresholds' : 'Inspect Thresholds'}
                            </button>
                            {v.status === 'ACTIVE' && v.parent_version && (
                              <button
                                className="btn danger sm"
                                disabled={busy}
                                onClick={() => void decide(v.version, 'ROLLBACK')}
                              >
                                <RotateCcw size={12} /> Rollback to {v.parent_version}
                              </button>
                            )}
                            {v.status !== 'ACTIVE' && (
                              <button
                                className="btn primary sm"
                                disabled={busy}
                                onClick={() => void decide(v.version, 'PROMOTE')}
                              >
                                <ShieldAlert size={12} /> Promote
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                      {isExpanded && (
                        <tr>
                          <td colSpan={6} style={{ background: 'rgba(15, 23, 42, 0.35)', padding: '12px 16px' }}>
                            {hours.length === 0 ? (
                              <span className="muted">No hourly profile snapshot stored for this version.</span>
                            ) : (
                              <div className="table-wrap">
                                <table className="dense-table">
                                  <thead>
                                    <tr>
                                      <th>Hour</th>
                                      <th>Mean (calls/15m)</th>
                                      <th>Stddev</th>
                                      <th>P2 Surge Limit</th>
                                      <th>Δ vs Active ({gov.active_version})</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {hours.map((h) => {
                                      const p = prof[String(h)]
                                      const act = activeProfiles[String(h)]
                                      const diff = act ? p.mean - act.mean : 0
                                      const isAdapted = v.adapted_hours.includes(h)
                                      return (
                                        <tr key={h}>
                                          <td>
                                            <b>{String(h).padStart(2, '0')}:00</b>{' '}
                                            {isAdapted && <span className="pill blue" style={{ marginLeft: 6 }}>ADAPTED</span>}
                                          </td>
                                          <td><b>{p.mean.toFixed(1)}</b></td>
                                          <td className="muted">± {p.stddev.toFixed(1)}</td>
                                          <td>&gt; {p2SurgeLimit(p.mean, p.stddev)} calls</td>
                                          <td>
                                            {Math.abs(diff) < 0.1 ? (
                                              <span className="muted">Unchanged</span>
                                            ) : (
                                              <span className={diff > 0 ? 'c-green' : 'c-amber'}>
                                                {diff > 0 ? '+' : ''}{diff.toFixed(1)} calls
                                              </span>
                                            )}
                                          </td>
                                        </tr>
                                      )
                                    })}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  )
}
