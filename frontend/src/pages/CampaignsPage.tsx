import React, { useEffect, useMemo, useState } from 'react'
import { Edit3, FileSearch, Pause, Play, Plus, RefreshCw, Users } from 'lucide-react'
import { apiFetch, formatShortTime, formatTimestamp } from '../api'
import { DetailDrawer } from '../components/DetailDrawer'
import { EChartBox } from '../components/EChartBox'
import { useFilters } from '../context/FilterContext'
import type { CampaignDetailData, CampaignItem, CampaignsListResponse } from '../types'

const STATUS_BADGE: Record<CampaignItem['status'], string> = {
  running: 'green',
  draft: 'blue',
  paused: 'amber',
  completed: 'purple',
  canceled: 'red',
}

export function CampaignsPage() {
  const { refreshTick, triggerRefresh, drillToLogs, prefs, showToast } = useFilters()
  const [data, setData] = useState<CampaignsListResponse | null>(null)
  const [statusFilter, setStatusFilter] = useState<string>('All')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<CampaignDetailData | null>(null)
  const [detailTab, setDetailTab] = useState<'overview' | 'targets' | 'calls'>('overview')

  // Create / Edit drawer state
  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<CampaignItem | null>(null)
  const [formName, setFormName] = useState('')
  const [formDesc, setFormDesc] = useState('')
  const [formStart, setFormStart] = useState(new Date().toISOString().slice(0, 10))
  const [formEnd, setFormEnd] = useState('')
  const [formStatus, setFormStatus] = useState<CampaignItem['status']>('draft')
  const [formManager, setFormManager] = useState<number>(1)
  const [busy, setBusy] = useState(false)
  const [selectedCustomers, setSelectedCustomers] = useState<number[]>([])

  useEffect(() => {
    let active = true
    const qs = statusFilter !== 'All' ? `?status=${encodeURIComponent(statusFilter)}` : ''
    apiFetch<CampaignsListResponse>(`/api/v1/campaigns${qs}`).then((res) => {
      if (!active) return
      setData(res)
      if (selectedId === null && res.campaigns.length > 0) {
        setSelectedId(res.campaigns[0].campaign_id)
      }
    })
    return () => {
      active = false
    }
  }, [statusFilter, refreshTick])

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null)
      return
    }
    let active = true
    apiFetch<CampaignDetailData>(`/api/v1/campaigns/${selectedId}`)
      .then((d) => active && setDetail(d))
      .catch(() => active && setDetail(null))
    return () => {
      active = false
    }
  }, [selectedId, refreshTick])

  const openCreate = () => {
    setEditing(null)
    setFormName('')
    setFormDesc('')
    setFormStart(new Date().toISOString().slice(0, 10))
    setFormEnd('')
    setFormStatus('draft')
    setFormManager(data?.employees[0]?.employee_id ?? 1)
    setFormOpen(true)
  }

  const openEdit = (c: CampaignItem) => {
    setEditing(c)
    setFormName(c.campaign_name)
    setFormDesc(c.description ?? '')
    setFormStart(c.start_date.slice(0, 10))
    setFormEnd(c.end_date ? c.end_date.slice(0, 10) : '')
    setFormStatus(c.status)
    setFormManager(c.manager_id)
    setFormOpen(true)
  }

  const submitForm = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!formName.trim()) return
    setBusy(true)
    try {
      if (editing) {
        await apiFetch(`/api/v1/campaigns/${editing.campaign_id}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            campaign_name: formName.trim(),
            description: formDesc.trim(),
            start_date: formStart,
            end_date: formEnd || null,
            status: formStatus,
            manager_id: formManager,
          }),
        })
        showToast(`Updated campaign #${editing.campaign_id} (${formName.trim()}) in PostgreSQL`)
      } else {
        const created = await apiFetch<{ campaign_id: number }>('/api/v1/campaigns', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            campaign_name: formName.trim(),
            description: formDesc.trim(),
            start_date: formStart,
            end_date: formEnd || null,
            status: formStatus,
            manager_id: formManager,
            created_by: formManager,
          }),
        })
        setSelectedId(created.campaign_id)
        showToast(`Created campaign #${created.campaign_id} (${formName.trim()}) in PostgreSQL`)
      }
      setFormOpen(false)
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const assignTargets = async () => {
    if (!selectedId || selectedCustomers.length === 0) return
    setBusy(true)
    try {
      await apiFetch(`/api/v1/campaigns/${selectedId}/targets`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ customer_ids: selectedCustomers, status: 'queued' }),
      })
      showToast(`Assigned ${selectedCustomers.length} customer(s) to Campaign #${selectedId}`)
      setSelectedCustomers([])
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const updateTargetStatus = async (customerId: number, status: string) => {
    if (!selectedId) return
    await apiFetch(`/api/v1/campaigns/${selectedId}/targets/${customerId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    })
    showToast(`Customer #${customerId} target status → ${status}`)
    triggerRefresh()
  }

  const toggleCampaignLifecycle = async (c: CampaignItem) => {
    const nextStatus: CampaignItem['status'] = c.status === 'running' ? 'paused' : 'running'
    setBusy(true)
    try {
      await apiFetch(`/api/v1/campaigns/${c.campaign_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ status: nextStatus }),
      })
      showToast(`Campaign #${c.campaign_id} status changed: ${c.status} → ${nextStatus}`)
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const reconcileTargets = async (campaignId?: number) => {
    setBusy(true)
    try {
      const url = campaignId
        ? `/api/v1/campaigns/${campaignId}/reconcile-targets`
        : '/api/v1/campaigns/reconcile-targets'
      const res = await apiFetch<{
        updated: number
        distribution: { done: number; in_progress: number; queued: number; failed: number; declined: number }
      }>(url, { method: 'POST' })
      showToast(
        `Synced ${res.updated} target(s) from actual calls · Done: ${res.distribution.done} · In Progress: ${res.distribution.in_progress} · Queued: ${res.distribution.queued}`
      )
      triggerRefresh()
    } finally {
      setBusy(false)
    }
  }

  const campaigns = data?.campaigns ?? []
  const totals = useMemo(() => {
    const running = campaigns.filter((c) => c.status === 'running').length
    const targets = campaigns.reduce((s, c) => s + c.targets_total, 0)
    const calls = campaigns.reduce((s, c) => s + c.calls_total, 0)
    const answered = campaigns.reduce((s, c) => s + c.calls_answered, 0)
    return {
      running,
      targets,
      calls,
      asr: calls > 0 ? Number(((100 * answered) / calls).toFixed(1)) : 0,
    }
  }, [campaigns])

  const campTsOption = useMemo(() => {
    const rows = detail?.timeseries ?? []
    return {
      grid: { left: 48, right: 48, top: 42, bottom: 32 },
      tooltip: { trigger: 'axis' as const },
      legend: { top: 2, itemGap: 14 },
      xAxis: { type: 'category' as const, data: rows.map((r) => formatShortTime(r.bucket_time, prefs.timezone)) },
      yAxis: [
        { type: 'value' as const, name: 'Calls', nameGap: 12 },
        { type: 'value' as const, name: 'ASR %', nameGap: 12, max: 100 },
      ],
      series: [
        { name: 'Total Calls', type: 'bar' as const, data: rows.map((r) => r.calls_total), itemStyle: { color: '#3b82f6' } },
        { name: 'Tech Failures', type: 'bar' as const, data: rows.map((r) => r.technical_failures), itemStyle: { color: '#ef4444' } },
        { name: 'ASR %', type: 'line' as const, yAxisIndex: 1, smooth: true, data: rows.map((r) => r.asr_pct), itemStyle: { color: '#10b981' } },
      ],
    }
  }, [detail, prefs.timezone])

  return (
    <div>
      <div className="kpi-grid-4">
        <div className="kpi-card">
          <div className="kpi-head"><span>Total Campaigns</span></div>
          <strong>{campaigns.length}</strong>
          <small className="c-green">{totals.running} running</small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Assigned Target Customers</span></div>
          <strong>{totals.targets.toLocaleString()}</strong>
          <small className="muted">Out of {data?.customers_total.toLocaleString() ?? 0} in public.customers</small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Linked Campaign Calls</span></div>
          <strong>{totals.calls.toLocaleString()}</strong>
          <small className="muted">Joined via calls_stream &amp; call_timeseries_campaign</small>
        </div>
        <div className="kpi-card">
          <div className="kpi-head"><span>Overall Campaign ASR</span></div>
          <strong className="c-green">{totals.asr}%</strong>
          <small className="muted">Across active &amp; historical campaigns</small>
        </div>
      </div>

      {/* Campaigns Master Table */}
      <section className="widget" style={{ marginBottom: 14 }}>
        <div className="widget-head">
          <div>
            <h2>Outbound Campaigns Registry</h2>
            <p className="muted">
              Backed directly by <code>public.campaigns</code>, <code>campaign_targets</code>, <code>customers</code>, <code>employees</code>, <code>calls</code> &amp; <code>call_timeseries_campaign</code>
            </p>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="All">Status: All</option>
              <option value="running">running</option>
              <option value="draft">draft</option>
              <option value="paused">paused</option>
              <option value="completed">completed</option>
              <option value="canceled">canceled</option>
            </select>
            <button
              className="btn sm"
              disabled={busy}
              onClick={() => reconcileTargets()}
              title="Reconcile campaign_targets status (done / in_progress / failed) from actual call records"
            >
              <RefreshCw size={13} /> Sync Targets
            </button>
            <button className="btn sm primary" onClick={openCreate}>
              <Plus size={13} /> New Campaign
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="dense-table">
            <thead>
              <tr>
                <th>Campaign</th>
                <th>Status</th>
                <th>Manager</th>
                <th>Schedule</th>
                <th>Targets</th>
                <th>Calls</th>
                <th>ASR %</th>
                <th>Fail %</th>
                <th>Avg Dur</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {campaigns.length === 0 ? (
                <tr><td colSpan={10} className="muted">No campaigns found.</td></tr>
              ) : (
                campaigns.map((c) => (
                  <tr
                    key={c.campaign_id}
                    className="clickable-row"
                    style={selectedId === c.campaign_id ? { background: 'var(--bg-hover)' } : undefined}
                    onClick={() => setSelectedId(c.campaign_id)}
                  >
                    <td>
                      <b>#{c.campaign_id} {c.campaign_name}</b>
                      {c.description && <div className="muted" style={{ fontSize: 11 }}>{c.description}</div>}
                    </td>
                    <td><span className={`pill ${STATUS_BADGE[c.status]}`}>{c.status.toUpperCase()}</span></td>
                    <td>
                      <b>{c.manager_name ?? `EMP#${c.manager_id}`}</b>
                      <div className="muted" style={{ fontSize: 11 }}>{c.active_agents} active agents</div>
                    </td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {c.start_date.slice(0, 10)}
                      <div className="muted" style={{ fontSize: 11 }}>→ {c.end_date ? c.end_date.slice(0, 10) : 'Ongoing'}</div>
                    </td>
                    <td style={{ minWidth: 132 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5 }}>
                        <b>{c.targets_done}/{c.targets_total}</b>
                        <span className={c.target_completion_pct >= 80 ? 'c-green' : 'muted'}>{c.target_completion_pct}%</span>
                      </div>
                      <div style={{ height: 5, borderRadius: 3, background: 'var(--border)', overflow: 'hidden', margin: '4px 0' }}>
                        <div
                          style={{
                            width: `${Math.min(100, c.target_completion_pct)}%`,
                            height: '100%',
                            background: c.target_completion_pct >= 80 ? 'var(--green)' : 'var(--accent)',
                          }}
                        />
                      </div>
                      <div className="muted" style={{ fontSize: 10.5 }}>
                        {c.targets_in_progress} active · {c.targets_queued} queued
                      </div>
                    </td>
                    <td><b>{c.calls_total.toLocaleString()}</b></td>
                    <td className="c-green">{c.asr_pct.toFixed(1)}%</td>
                    <td className={c.failure_rate_pct >= 5 ? 'c-red' : 'muted'}>{c.failure_rate_pct.toFixed(2)}%</td>
                    <td>{c.avg_duration_s.toFixed(1)}s</td>
                    <td onClick={(e) => e.stopPropagation()} style={{ whiteSpace: 'nowrap' }}>
                      <div style={{ display: 'flex', gap: 6 }}>
                        {(c.status === 'running' || c.status === 'paused' || c.status === 'draft') && (
                          <button
                            className={`btn sm ${c.status === 'running' ? '' : 'success'}`}
                            disabled={busy}
                            onClick={() => toggleCampaignLifecycle(c)}
                            title={c.status === 'running' ? 'Pause campaign' : 'Start / Resume campaign'}
                          >
                            {c.status === 'running' ? <><Pause size={12} /> Pause</> : <><Play size={12} /> {c.status === 'draft' ? 'Start' : 'Resume'}</>}
                          </button>
                        )}
                        <button className="btn sm" onClick={() => openEdit(c)} title="Edit campaign settings">
                          <Edit3 size={12} /> Edit
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Campaign Linkage Detail Panel */}
      {detail && (
        <section className="widget">
          <div className="widget-head">
            <div>
              <h2>
                Campaign #{detail.campaign.campaign_id}: {detail.campaign.campaign_name}
              </h2>
              <p className="muted">
                End-to-end linkage: Campaign → Target Customers ({detail.targets.length}) → Agent Calls ({detail.campaign.calls_total.toLocaleString()}) → 15m Campaign Mart ({detail.timeseries.length} buckets)
              </p>
            </div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              <button className={detailTab === 'overview' ? 'btn sm primary' : 'btn sm'} onClick={() => setDetailTab('overview')}>
                Performance &amp; Trend
              </button>
              <button className={detailTab === 'targets' ? 'btn sm primary' : 'btn sm'} onClick={() => setDetailTab('targets')}>
                <Users size={12} /> Targets ({detail.targets.length})
              </button>
              <button className={detailTab === 'calls' ? 'btn sm primary' : 'btn sm'} onClick={() => setDetailTab('calls')}>
                Linked Calls ({detail.recent_calls.length})
              </button>
              <button
                className="btn sm"
                onClick={() => drillToLogs({ q: `campaign_id:${detail.campaign.campaign_id}` })}
              >
                <FileSearch size={12} /> Open in Logs
              </button>
            </div>
          </div>

          {detailTab === 'overview' && (
            <div className="grid-12">
              <div className="span-7">
                <h3>15m Campaign Time-Series (public.call_timeseries_campaign)</h3>
                {detail.timeseries.length === 0 ? (
                  <p className="muted">No aggregated buckets yet for this campaign. Once calls arrive for Campaign #{detail.campaign.campaign_id}, 15-minute buckets appear automatically.</p>
                ) : (
                  <EChartBox option={campTsOption} height={270} />
                )}
              </div>
              <div className="span-5">
                <h3>Call Dispositions (calls_stream × call_results)</h3>
                <div className="table-wrap" style={{ maxHeight: 270, overflowY: 'auto' }}>
                  <table className="dense-table">
                    <thead>
                      <tr>
                        <th>Result Code</th>
                        <th>Category</th>
                        <th>Calls</th>
                        <th>Share</th>
                        <th>Avg Dur</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.dispositions.length === 0 ? (
                        <tr><td colSpan={5} className="muted">No calls recorded yet for this campaign.</td></tr>
                      ) : (
                        detail.dispositions.map((d) => (
                          <tr key={d.result_code}>
                            <td><code>{d.result_code}</code></td>
                            <td>
                              <span className={`pill ${d.category === 'CONNECTED' ? 'green' : d.category === 'TECHNICAL_ERROR' ? 'red' : 'amber'}`}>
                                {d.category === 'CONNECTED' ? 'CONNECTED' : d.category === 'TECHNICAL_ERROR' ? 'SIP_ERR' : 'BUSINESS'}
                              </span>
                            </td>
                            <td><b>{d.calls.toLocaleString()}</b></td>
                            <td>{d.share_pct}%</td>
                            <td>{d.avg_duration_s}s</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {detailTab === 'targets' && (
            <div className="grid-12">
              <div className="span-8">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8, gap: 8, flexWrap: 'wrap' }}>
                  <h3 style={{ margin: 0 }}>Assigned Customers (campaign_targets × customers × calls)</h3>
                  <button
                    className="btn sm"
                    disabled={busy}
                    onClick={() => reconcileTargets(detail.campaign.campaign_id)}
                    title="Auto-update queued/in_progress targets from actual call outcomes (preserves manually declined targets)"
                  >
                    <RefreshCw size={12} /> Sync Status from Calls
                  </button>
                </div>
                <div className="table-wrap" style={{ maxHeight: 340, overflowY: 'auto' }}>
                  <table className="dense-table">
                    <thead>
                      <tr>
                        <th>Customer</th>
                        <th>Phone</th>
                        <th>Attempts</th>
                        <th>Last Result</th>
                        <th>Target Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.targets.length === 0 ? (
                        <tr><td colSpan={5} className="muted">No customers assigned to this campaign yet.</td></tr>
                      ) : (
                        detail.targets.map((t) => (
                          <tr key={t.customer_id}>
                            <td>
                              <b>#{t.customer_id} {t.full_name}</b>
                              {t.email && <div className="muted" style={{ fontSize: 11 }}>{t.email}</div>}
                            </td>
                            <td><code>{t.phone}</code></td>
                            <td><b>{t.call_attempts}</b></td>
                            <td><code>{t.last_result_code ?? '—'}</code></td>
                            <td>
                              <select value={t.status} onChange={(e) => updateTargetStatus(t.customer_id, e.target.value)}>
                                <option value="queued">queued</option>
                                <option value="in_progress">in_progress</option>
                                <option value="done">done</option>
                                <option value="failed">failed</option>
                                <option value="declined">declined</option>
                              </select>
                            </td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="span-4">
                <h3>Assign Customers from public.customers</h3>
                <p className="muted" style={{ marginBottom: 8 }}>Select unassigned customers to add into <code>campaign_targets</code>:</p>
                <div style={{ maxHeight: 240, overflowY: 'auto', border: '1px solid var(--border)', borderRadius: 6, padding: 8, marginBottom: 10 }}>
                  {detail.available_customers.length === 0 ? (
                    <span className="muted">All sample customers are already assigned.</span>
                  ) : (
                    detail.available_customers.map((cu) => (
                      <label key={cu.customer_id} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0', fontSize: 12, cursor: 'pointer' }}>
                        <input
                          type="checkbox"
                          checked={selectedCustomers.includes(cu.customer_id)}
                          onChange={(e) => {
                            if (e.target.checked) setSelectedCustomers((prev) => [...prev, cu.customer_id])
                            else setSelectedCustomers((prev) => prev.filter((id) => id !== cu.customer_id))
                          }}
                        />
                        <span><b>#{cu.customer_id}</b> {cu.full_name} <span className="muted">({cu.phone})</span></span>
                      </label>
                    ))
                  )}
                </div>
                <button className="btn sm primary" disabled={busy || selectedCustomers.length === 0} onClick={assignTargets}>
                  Assign {selectedCustomers.length} Customer(s)
                </button>
              </div>
            </div>
          )}

          {detailTab === 'calls' && (
            <div className="table-wrap" style={{ maxHeight: 360, overflowY: 'auto' }}>
              <table className="dense-table">
                <thead>
                  <tr>
                    <th>Call ID</th>
                    <th>Timestamp</th>
                    <th>Customer</th>
                    <th>Agent</th>
                    <th>Carrier</th>
                    <th>Result</th>
                    <th>Duration</th>
                  </tr>
                </thead>
                <tbody>
                  {detail.recent_calls.length === 0 ? (
                    <tr><td colSpan={7} className="muted">No calls recorded in public.calls for this campaign yet.</td></tr>
                  ) : (
                    detail.recent_calls.map((cl) => (
                      <tr
                        key={cl.call_id}
                        className="clickable-row"
                        onClick={() => drillToLogs({ q: `call_id:${cl.call_id}` })}
                      >
                        <td><code>#{cl.call_id}</code></td>
                        <td style={{ whiteSpace: 'nowrap' }}>{formatTimestamp(cl.start_time, prefs.timezone)}</td>
                        <td>
                          <b>{cl.customer_name ?? `Customer #${cl.customer_id ?? '—'}`}</b>
                          {cl.customer_phone && <div className="muted" style={{ fontSize: 11 }}>{cl.customer_phone}</div>}
                        </td>
                        <td>
                          <b>{cl.employee_name ?? `EMP#${cl.employee_id}`}</b>
                          {cl.employee_code && <div className="muted" style={{ fontSize: 11 }}><code>{cl.employee_code}</code></div>}
                        </td>
                        <td><b>{cl.carrier}</b></td>
                        <td>
                          <span className={`pill ${cl.is_system_error ? 'red' : cl.result_code === 'ANSWERED' ? 'green' : 'amber'}`}>
                            {cl.result_code}
                          </span>
                        </td>
                        <td>{cl.duration}s</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Create / Edit Campaign Drawer */}
      <DetailDrawer
        open={formOpen}
        title={editing ? `Edit Campaign #${editing.campaign_id}` : 'Create New Outbound Campaign'}
        subtitle="Persists directly into canonical PostgreSQL table public.campaigns"
        onClose={() => setFormOpen(false)}
      >
        <form className="review-form" onSubmit={submitForm}>
          <label className="muted">Campaign Name *</label>
          <input type="text" required value={formName} onChange={(e) => setFormName(e.target.value)} placeholder="e.g. Q1 VIP Renewal Wave D" />

          <label className="muted">Description</label>
          <textarea rows={3} value={formDesc} onChange={(e) => setFormDesc(e.target.value)} placeholder="Campaign objective, target segment, dialing notes..." />

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <div>
              <label className="muted">Start Date *</label>
              <input type="date" required value={formStart} onChange={(e) => setFormStart(e.target.value)} style={{ width: '100%' }} />
            </div>
            <div>
              <label className="muted">End Date (optional)</label>
              <input type="date" value={formEnd} onChange={(e) => setFormEnd(e.target.value)} style={{ width: '100%' }} />
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <div>
              <label className="muted">Status</label>
              <select value={formStatus} onChange={(e) => setFormStatus(e.target.value as CampaignItem['status'])} style={{ width: '100%' }}>
                <option value="draft">draft</option>
                <option value="running">running</option>
                <option value="paused">paused</option>
                <option value="completed">completed</option>
                <option value="canceled">canceled</option>
              </select>
            </div>
            <div>
              <label className="muted">Campaign Manager (public.employees)</label>
              <select value={formManager} onChange={(e) => setFormManager(Number(e.target.value))} style={{ width: '100%' }}>
                {(data?.employees ?? []).map((emp) => (
                  <option key={emp.employee_id} value={emp.employee_id}>
                    {emp.employee_code} · {emp.full_name} ({emp.position})
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div style={{ display: 'flex', gap: 8, marginTop: 10 }}>
            <button type="submit" className="btn primary" disabled={busy}>
              {editing ? 'Save Changes' : 'Create Campaign'}
            </button>
            <button type="button" className="btn" onClick={() => setFormOpen(false)}>Cancel</button>
          </div>
        </form>
      </DetailDrawer>
    </div>
  )
}
