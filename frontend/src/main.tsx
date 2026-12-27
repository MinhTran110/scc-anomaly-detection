import React, { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  Clock,
  Cpu,
  Play,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  XCircle,
} from 'lucide-react'
import './styles.css'

type RangeKey = '24h' | '7d' | 'all'
type TabId = 'operations' | 'incidents' | 'carriers' | 'analytics' | 'governance'

type HealthData = {
  service: string
  status: string
  os: string
  storage_backend: string
  ml_inference_ready: boolean
  active_baseline_version: string
  counts: { calls_stream: number; call_timeseries: number; detection_incidents: number }
  reconciliation: { status: string; raw_buckets: number; agg_buckets: number; mismatch_count: number }
}

type SummaryData = {
  range: { key: string; start: string; end: string }
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate_pct: number
  avg_duration: number
  latest_event_time: string | null
  latest_aggregate_time: string | null
  buckets: number
  incidents: { P1: number; P2: number; ML_RISK: number }
  active_baseline_version: string
}

type BucketRow = {
  bucket_time: string
  hour: number
  calls_total: number
  calls_answered: number
  calls_connected: number
  calls_failed: number
  failure_rate_pct: number
  avg_duration: number
  failed_carrier: string
  specific_error: string
  is_imputed: boolean
  baseline_mean: number
  baseline_upper: number
  severities: string[]
}

type CarrierRow = {
  carrier: string
  calls_total: number
  calls_answered: number
  calls_connected: number
  technical_failures: number
  asr_pct: number
  connection_rate_pct: number
  failure_rate: number
  avg_duration: number
}

type ErrorRow = {
  error_code: string
  carrier: string
  calls_failed: number
  affected_buckets: number
}

type IncidentRow = {
  incident_id: number
  incident_key: string
  bucket_time: string
  severity: 'P1' | 'P2' | 'ML_RISK'
  detector_name: string
  entity_type: string
  entity_id: string
  error_code: string | null
  calls_total: number
  calls_failed: number
  error_rate: number
  avg_duration: number
  anomaly_score: number | null
  top_reason: string
  review_label: 'UNREVIEWED' | 'CONFIRMED' | 'FALSE_POSITIVE' | 'INCONCLUSIVE'
}

type DurationAnalyticsData = {
  records: number
  global: {
    duration: { valid: number; missing: number; invalid: number; min: number | null; max: number | null; mean: number | null; median: number | null }
    distribution: Record<string, number>
  }
  hourly: Record<string, { calls_total: number; technical_failures: number; technical_failure_rate: number | null }>
  golden_hour: { top_hours: number[]; method: string; hours: Array<{ hour: number; calls_total: number; technical_failure_rate: number | null }> }
}

type SlotDecision = {
  hour: number
  action: 'RECOMMEND_REVIEW' | 'OBSERVE' | 'SUPPRESS_UPDATE'
  reason: string
  has_drift: boolean
  drift_event_count: number
  sustained_days: number
  min_sustained_days: number
  current_mean_calls: number
  recent_mean_calls: number
  call_outcome_health: {
    healthy: boolean
    mean_technical_failure_rate: number | null
    mean_connection_rate: number | null
    mean_avg_duration_seconds: number | null
    violations: string[]
  }
  noc_feedback: { false_positive_reviews: number; confirmed_anomaly_reviews: number }
}

type GovernanceData = {
  active_version: string
  slot_decisions: SlotDecision[]
  shadow_candidate: null | {
    candidate_id: string
    parent_version: string
    adapted_hours: number[]
    hour_profiles: Record<string, { mean: number; stddev: number }>
    evaluation: {
      recommendation: string
      untouched_hours_degraded: boolean
      improvement_f1: number
      current: { f1: number; precision: number; recall: number; false_alarms_per_day: number }
      candidate: { f1: number; precision: number; recall: number; false_alarms_per_day: number }
    }
  }
  versions: Array<{ version: string; parent_version: string | null; status: string; adapted_hours: number[]; updated_at: string }>
  mode: string
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status}: ${text || res.statusText}`)
  }
  const payload = await res.json()
  return payload.data as T
}

function fmtTime(iso: string | null): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toISOString().replace('T', ' ').slice(0, 16) + ' UTC'
}

function App() {
  const [tab, setTab] = useState<TabId>('operations')
  const [range, setRange] = useState<RangeKey>('24h')
  const [carrierFilter, setCarrierFilter] = useState<string>('All')
  const [severityFilter, setSeverityFilter] = useState<string>('All')
  const [reviewFilter, setReviewFilter] = useState<string>('All')
  const [simScenario, setSimScenario] = useState<string>('sip_503_outage')

  const [health, setHealth] = useState<HealthData | null>(null)
  const [summary, setSummary] = useState<SummaryData | null>(null)
  const [buckets, setBuckets] = useState<BucketRow[]>([])
  const [carriers, setCarriers] = useState<CarrierRow[]>([])
  const [errors, setErrors] = useState<ErrorRow[]>([])
  const [incidents, setIncidents] = useState<IncidentRow[]>([])
  const [durationData, setDurationData] = useState<DurationAnalyticsData | null>(null)
  const [governance, setGovernance] = useState<GovernanceData | null>(null)

  const [loading, setLoading] = useState<boolean>(true)
  const [busy, setBusy] = useState<boolean>(false)
  const [errorMsg, setErrorMsg] = useState<string>('')
  const [toast, setToast] = useState<string>('')

  const loadAll = useCallback(async () => {
    try {
      setErrorMsg('')
      const carrierQuery = carrierFilter !== 'All' ? `&carrier=${encodeURIComponent(carrierFilter)}` : ''
      const [h, s, ts, c, e, inc, dur, gov] = await Promise.all([
        fetchJson<HealthData>('/api/v1/health'),
        fetchJson<SummaryData>(`/api/v1/operations/summary?range=${range}`),
        fetchJson<BucketRow[]>(`/api/v1/operations/timeseries?range=${range}`),
        fetchJson<CarrierRow[]>(`/api/v1/carriers/observations?range=${range}${carrierQuery}`),
        fetchJson<ErrorRow[]>(`/api/v1/errors/breakdown?range=${range}${carrierQuery}`),
        fetchJson<IncidentRow[]>('/api/v1/incidents?limit=150'),
        fetchJson<DurationAnalyticsData>(`/api/v1/analytics/duration-golden-hour?range=${range === '24h' ? '7d' : range}`),
        fetchJson<GovernanceData>('/api/v1/governance/adaptation'),
      ])
      setHealth(h)
      setSummary(s)
      setBuckets(ts)
      setCarriers(c)
      setErrors(e)
      setIncidents(inc)
      setDurationData(dur)
      setGovernance(gov)
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to connect to FastAPI backend')
    } finally {
      setLoading(false)
    }
  }, [range, carrierFilter])

  useEffect(() => {
    loadAll()
    const timer = window.setInterval(loadAll, 20000)
    return () => window.clearInterval(timer)
  }, [loadAll])

  const triggerSimulation = async () => {
    setBusy(true)
    setToast('')
    try {
      const res = await fetchJson<{ scenario: string; generated_cdrs: number; inserted: number; incidents_detected: number; reconciliation_mismatches: number }>(
        '/api/v1/pipeline/simulate',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ scenario: simScenario, outage_carrier: 'VIETTEL' }),
        }
      )
      setToast(
        `Pipeline v2 hoàn tất [${res.scenario}]: nạp ${res.inserted} CDRs → đối soát ${res.reconciliation_mismatches} lỗi lệch → phát hiện ${res.incidents_detected} sự cố mới.`
      )
      await loadAll()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Simulation failed')
    } finally {
      setBusy(false)
    }
  }

  const submitReview = async (incidentId: number, reviewLabel: 'CONFIRMED' | 'FALSE_POSITIVE') => {
    setBusy(true)
    try {
      await fetchJson(`/api/v1/incidents/${incidentId}/review`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          review_label: reviewLabel,
          reviewer: 'noc_operator',
          rationale: reviewLabel === 'CONFIRMED' ? 'Verified real incident by NOC' : 'Expected campaign/schedule traffic',
        }),
      })
      setToast(`Đã lưu nhãn ${reviewLabel} cho sự cố #${incidentId} — dữ liệu đã cập nhật vào vòng phản hồi ADWIN/Controller.`)
      await loadAll()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Review failed')
    } finally {
      setBusy(false)
    }
  }

  const submitGovernance = async (version: string, action: 'PROMOTE' | 'ROLLBACK') => {
    setBusy(true)
    try {
      const res = await fetchJson<{ active_version: string }>(`/api/v1/governance/adaptation/${encodeURIComponent(version)}/decision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      })
      setToast(`Đã thực hiện ${action}. Phiên bản baseline đang chạy: ${res.active_version}.`)
      await loadAll()
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Governance update failed')
    } finally {
      setBusy(false)
    }
  }

  const unreviewedCount = incidents.filter((i) => i.review_label === 'UNREVIEWED').length
  const filteredIncidents = incidents.filter(
    (i) => (severityFilter === 'All' || i.severity === severityFilter) && (reviewFilter === 'All' || i.review_label === reviewFilter)
  )

  return (
    <div className="app">
      <aside>
        <div className="brand">
          <div className="brand-mark">S</div>
          <div>
            <b>SCC OUTBOUND</b>
            <span>REACT + FASTAPI V2</span>
          </div>
        </div>

        <div className="nav-section">NOC Operator</div>
        <nav>
          <button className={tab === 'operations' ? 'active' : ''} onClick={() => setTab('operations')}>
            <Activity size={16} /> Live Operations
          </button>
          <button className={tab === 'incidents' ? 'active' : ''} onClick={() => setTab('incidents')}>
            <AlertTriangle size={16} /> Incidents & Review
            {unreviewedCount > 0 && <span className="nav-badge">{unreviewedCount}</span>}
          </button>
        </nav>

        <div className="nav-section">Campaign Supervisor</div>
        <nav>
          <button className={tab === 'carriers' ? 'active' : ''} onClick={() => setTab('carriers')}>
            <Radio size={16} /> Carriers & Errors
          </button>
          <button className={tab === 'analytics' ? 'active' : ''} onClick={() => setTab('analytics')}>
            <BarChart3 size={16} /> Duration & Golden Hour
          </button>
        </nav>

        <div className="nav-section">ML / Data Admin</div>
        <nav>
          <button className={tab === 'governance' ? 'active' : ''} onClick={() => setTab('governance')}>
            <Sliders size={16} /> Adaptation Governance
          </button>
        </nav>

        <div className="side-note">
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <ShieldCheck size={15} /> <b>Pipeline 3 tầng tách biệt</b>
          </div>
          <small>
            OS: {health?.os ?? 'Checking...'}
            <br />
            Store: <code>{health?.storage_backend ?? '—'}</code>
            <br />
            Baseline: <code>{health?.active_baseline_version ?? '—'}</code>
          </small>
        </div>
      </aside>

      <main>
        <header>
          <div>
            <div className="eyebrow">SCC CONTACT CENTER · CROSS-PLATFORM V2</div>
            <h1>
              {tab === 'operations' && 'Live Operations'}
              {tab === 'incidents' && 'Incidents & NOC Feedback Loop'}
              {tab === 'carriers' && 'Carrier Scorecard & SIP Error Breakdown'}
              {tab === 'analytics' && 'Call Duration & Data-Driven Golden Hour'}
              {tab === 'governance' && 'Time-Slot ADWIN & Baseline Governance'}
            </h1>
            <p>
              FastAPI OpenAPI tại <code>/docs</code> · Đối soát Raw ↔ 15m Mart tự động · Nhân bản đồng nhất Windows & Linux
            </p>
          </div>
          <div className="header-actions">
            <span className={health?.status === 'healthy' ? 'pill green' : 'pill amber'}>
              <span className="dot" /> {health?.status === 'healthy' ? 'FastAPI Connected' : loading ? 'Connecting...' : 'Offline'}
            </span>
            {health && (
              <span className={health.reconciliation.mismatch_count === 0 ? 'pill blue' : 'pill red'}>
                Reconcile: {health.reconciliation.status} ({health.reconciliation.mismatch_count})
              </span>
            )}
            <button className="btn" onClick={loadAll} disabled={busy}>
              <RefreshCw size={14} /> Refresh
            </button>
          </div>
        </header>

        <div className="toolbar">
          <label>
            Khung thời gian
            <select value={range} onChange={(e) => setRange(e.target.value as RangeKey)}>
              <option value="24h">24 giờ gần nhất</option>
              <option value="7d">7 ngày gần nhất</option>
              <option value="all">Toàn bộ dữ liệu</option>
            </select>
          </label>
          <label>
            Nhà mạng
            <select value={carrierFilter} onChange={(e) => setCarrierFilter(e.target.value)}>
              <option value="All">Tất cả nhà mạng</option>
              <option value="VIETTEL">VIETTEL</option>
              <option value="VNPT">VNPT</option>
              <option value="MOBIFONE">MOBIFONE</option>
            </select>
          </label>
          <div className="sim-group">
            <select value={simScenario} onChange={(e) => setSimScenario(e.target.value)}>
              <option value="normal">Kịch bản: Bình thường</option>
              <option value="sip_503_outage">Kịch bản: Nghẽn SIP 503 (P1)</option>
              <option value="stuck_bot">Kịch bản: Kẹt Bot 3s (ML Risk)</option>
              <option value="traffic_drop">Kịch bản: Sập PBX (P1)</option>
              <option value="campaign_shift_h14">Kịch bản: Chiến dịch mới 14h</option>
            </select>
            <button className="btn primary" onClick={triggerSimulation} disabled={busy}>
              <Play size={14} /> Chạy 1 khung 15p qua Pipeline mới
            </button>
          </div>
        </div>

        {errorMsg && (
          <div className="banner" style={{ borderColor: '#823648', background: '#361620', color: '#ff9fae' }}>
            <ShieldAlert size={17} /> <span><b>Lỗi kết nối API:</b> {errorMsg}</span>
          </div>
        )}
        {toast && (
          <div className="banner toast">
            <CheckCircle2 size={17} /> <span>{toast}</span>
          </div>
        )}

        {tab === 'operations' && summary && (
          <>
            <div className="cards">
              <div className="card">
                <div className="card-top"><span className="icon"><Activity size={17} /></span><span className="muted">Tổng cuộc gọi</span></div>
                <strong>{summary.calls_total.toLocaleString()}</strong>
                <small className="text-good">{summary.buckets} khung 15p · {summary.range.key}</small>
              </div>
              <div className="card">
                <div className="card-top"><span className="icon warn"><AlertTriangle size={17} /></span><span className="muted">Lỗi kỹ thuật (SIP)</span></div>
                <strong>{summary.technical_failures.toLocaleString()}</strong>
                <small className={summary.failure_rate_pct > 5 ? 'text-danger' : 'text-warn'}>{summary.failure_rate_pct.toFixed(2)}% tổng lưu lượng</small>
              </div>
              <div className="card">
                <div className="card-top"><span className="icon good"><CheckCircle2 size={17} /></span><span className="muted">ASR / Thời lượng TB</span></div>
                <strong>{summary.asr_pct.toFixed(1)}%</strong>
                <small className="text-good">ACD: {summary.avg_duration.toFixed(1)}s · Kết nối: {summary.connection_rate_pct.toFixed(1)}%</small>
              </div>
              <div className="card">
                <div className="card-top"><span className="icon danger"><ShieldAlert size={17} /></span><span className="muted">Sự cố đang mở</span></div>
                <strong>{summary.incidents.P1 + summary.incidents.P2 + summary.incidents.ML_RISK}</strong>
                <small className="text-warn">P1: {summary.incidents.P1} · P2: {summary.incidents.P2} · ML Risk: {summary.incidents.ML_RISK}</small>
              </div>
            </div>

            <div className="grid two">
              <section className="panel">
                <div className="panel-head">
                  <div>
                    <h2>Lưu lượng 15 phút & Đánh dấu bất thường</h2>
                    <span className="muted">Hiển thị tối đa 32 khung gần nhất · Hover để xem baseline & tỷ lệ lỗi</span>
                  </div>
                  <span className="tag">BASELINE: {summary.active_baseline_version}</span>
                </div>
                <TrafficChart buckets={buckets.slice(-32)} />
                <div className="legend">
                  <span><i className="lg blue" />Bình thường</span>
                  <span><i className="lg red" />P1 (Sập PBX / SIP)</span>
                  <span><i className="lg amber" />P2 (Đột biến tải)</span>
                  <span><i className="lg purple" />ML Risk (Chất lượng / Bot)</span>
                </div>
              </section>

              <section className="panel">
                <div className="panel-head">
                  <div>
                    <h2>Trạng thái luồng xử lý 3 tầng</h2>
                    <span className="muted">Source → Ingest/Aggregate → Detect/Adapt</span>
                  </div>
                  <span className="pill green">ACTIVE</span>
                </div>
                <div className="status-row"><span><span className="mini-dot good" />1. Raw CDR Store (calls_stream)</span><b>{health?.counts.calls_stream.toLocaleString() ?? 0} bản ghi</b></div>
                <div className="status-row"><span><span className="mini-dot good" />2. 15m Analytics Mart</span><b>{health?.counts.call_timeseries.toLocaleString() ?? 0} khung giờ</b></div>
                <div className="status-row"><span><span className="mini-dot good" />Đối soát Raw ↔ Aggregate</span><b>{health?.reconciliation.status ?? '—'} ({health?.reconciliation.mismatch_count ?? 0} lệch)</b></div>
                <div className="status-row"><span><span className="mini-dot good" />3. ML Inference Engine (IF)</span><b>{health?.ml_inference_ready ? 'Ready (<2ms)' : 'Unavailable'}</b></div>
                <div className="status-row"><span><span className="mini-dot warn" />Dữ liệu mới nhất</span><b>{fmtTime(summary.latest_event_time)}</b></div>
              </section>
            </div>

            <CarrierTable carriers={carriers} />
          </>
        )}

        {tab === 'incidents' && (
          <section className="panel">
            <div className="panel-head">
              <div>
                <h2>Danh sách sự cố & Vòng phản hồi trực ban NOC</h2>
                <span className="muted">Mỗi lượt bấm Xác nhận / Báo nhầm sẽ lưu vào detection_reviews và đưa vào ADWIN / Learning Controller</span>
              </div>
              <div style={{ display: 'flex', gap: 8 }}>
                <select value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)} style={{ background: '#111c2e', color: '#e2ecf8', border: '1px solid #2b4566', borderRadius: 6, padding: '6px 10px' }}>
                  <option value="All">Mọi mức độ</option>
                  <option value="P1">P1 (Khẩn cấp)</option>
                  <option value="P2">P2 (Cảnh báo tải)</option>
                  <option value="ML_RISK">ML Risk (Đa biến)</option>
                </select>
                <select value={reviewFilter} onChange={(e) => setReviewFilter(e.target.value)} style={{ background: '#111c2e', color: '#e2ecf8', border: '1px solid #2b4566', borderRadius: 6, padding: '6px 10px' }}>
                  <option value="All">Mọi trạng thái</option>
                  <option value="UNREVIEWED">Chưa duyệt</option>
                  <option value="CONFIRMED">Đã xác nhận sự cố</option>
                  <option value="FALSE_POSITIVE">Báo nhầm (FP)</option>
                </select>
              </div>
            </div>

            {filteredIncidents.length === 0 ? (
              <p className="muted">Không có sự cố nào phù hợp bộ lọc.</p>
            ) : (
              filteredIncidents.map((inc) => (
                <div className="incident-card" key={inc.incident_id}>
                  <div style={{ flex: 1, minWidth: 280 }}>
                    <div className="incident-meta">
                      <span className={`pill ${inc.severity === 'P1' ? 'red' : inc.severity === 'P2' ? 'amber' : 'purple'}`}>{inc.severity}</span>
                      <span className="pill gray">{inc.entity_type}: {inc.entity_id}</span>
                      {inc.error_code && <span className="pill blue">{inc.error_code}</span>}
                      <span className={`pill ${inc.review_label === 'CONFIRMED' ? 'red' : inc.review_label === 'FALSE_POSITIVE' ? 'green' : 'amber'}`}>
                        {inc.review_label}
                      </span>
                      <span className="muted"><Clock size={12} style={{ verticalAlign: 'middle' }} /> {fmtTime(inc.bucket_time)}</span>
                    </div>
                    <div style={{ fontWeight: 600, marginBottom: 4 }}>{inc.top_reason}</div>
                    <div className="muted">
                      Detector: <code>{inc.detector_name}</code> · Tổng gọi: <b>{inc.calls_total}</b> · Lỗi SIP: <b>{inc.calls_failed}</b> ({(inc.error_rate * 100).toFixed(1)}%) · Thời lượng TB: <b>{inc.avg_duration.toFixed(1)}s</b>
                    </div>
                  </div>
                  <div className="incident-actions">
                    <button
                      className="btn danger sm"
                      disabled={busy || inc.review_label === 'CONFIRMED'}
                      onClick={() => submitReview(inc.incident_id, 'CONFIRMED')}
                    >
                      <ShieldAlert size={13} /> Confirm Incident
                    </button>
                    <button
                      className="btn success sm"
                      disabled={busy || inc.review_label === 'FALSE_POSITIVE'}
                      onClick={() => submitReview(inc.incident_id, 'FALSE_POSITIVE')}
                    >
                      <XCircle size={13} /> Mark False Positive
                    </button>
                  </div>
                </div>
              ))
            )}
          </section>
        )}

        {tab === 'carriers' && (
          <>
            <CarrierTable carriers={carriers} />
            <section className="panel" style={{ marginTop: 18 }}>
              <div className="panel-head">
                <div>
                  <h2>Chi tiết mã lỗi kỹ thuật theo Nhà mạng (call_timeseries_error_detail)</h2>
                  <span className="muted">Dữ liệu thực từ API /api/v1/errors/breakdown</span>
                </div>
                <span className="tag">{errors.length} NHÓM LỖI</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Mã lỗi SIP</th>
                      <th>Nhà mạng</th>
                      <th>Số cuộc lỗi</th>
                      <th>Số khung 15p bị ảnh hưởng</th>
                    </tr>
                  </thead>
                  <tbody>
                    {errors.length === 0 ? (
                      <tr><td colSpan={4} className="muted">Không có lỗi kỹ thuật trong khoảng thời gian đã chọn.</td></tr>
                    ) : (
                      errors.map((e) => (
                        <tr key={`${e.carrier}-${e.error_code}`}>
                          <td><b>{e.error_code}</b></td>
                          <td>{e.carrier}</td>
                          <td className="text-warn"><b>{e.calls_failed.toLocaleString()}</b></td>
                          <td>{e.affected_buckets}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}

        {tab === 'analytics' && durationData && (
          <>
            <section className="panel" style={{ marginBottom: 18 }}>
              <div className="panel-head">
                <div>
                  <h2>Khung Giờ Vàng theo dữ liệu thực tế (Data-Driven Golden Hour)</h2>
                  <span className="muted">Tính trực tiếp bằng duration_analytics.py trên {durationData.records.toLocaleString()} cuộc gọi — không fix cứng 08:00–17:30</span>
                </div>
                <span className="tag">TOP 3 PEAK HOURS</span>
              </div>
              <div className="golden-strip">
                {durationData.golden_hour.hours.map((g, idx) => (
                  <div className="golden-box" key={g.hour}>
                    <span>Hạng #{idx + 1} · Khung giờ vàng</span>
                    <b>{String(g.hour).padStart(2, '0')}:00 – {String(g.hour + 1).padStart(2, '0')}:00</b>
                    <span>{g.calls_total.toLocaleString()} cuộc gọi · Tỷ lệ lỗi SIP: {((g.technical_failure_rate ?? 0) * 100).toFixed(2)}%</span>
                  </div>
                ))}
              </div>
              <HourlyChart hourly={durationData.hourly} goldenHours={durationData.golden_hour.top_hours} />
            </section>

            <div className="grid equal">
              <section className="panel">
                <h2>Phân phối thời lượng cuộc gọi (ACD)</h2>
                <p className="muted" style={{ marginBottom: 14 }}>
                  Trung bình: <b>{durationData.global.duration.mean ?? 0}s</b> · Trung vị: <b>{durationData.global.duration.median ?? 0}s</b> · Min/Max: <b>{durationData.global.duration.min ?? 0}s / {durationData.global.duration.max ?? 0}s</b>
                </p>
                {Object.entries(durationData.global.distribution).map(([label, cnt]) => {
                  const pct = durationData.records ? (cnt / durationData.records) * 100 : 0
                  return (
                    <div key={label} style={{ marginBottom: 10 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
                        <span>{label}</span>
                        <b>{cnt.toLocaleString()} ({pct.toFixed(1)}%)</b>
                      </div>
                      <div style={{ height: 8, background: '#19273b', borderRadius: 4, overflow: 'hidden' }}>
                        <div style={{ width: `${Math.min(100, pct)}%`, height: '100%', background: label === '1-10s' || label === '0s' ? '#ffc36e' : '#5eaaff' }} />
                      </div>
                    </div>
                  )
                })}
              </section>
              <section className="panel">
                <h2>Chất lượng dữ liệu thời lượng</h2>
                <div className="status-row"><span>Bản ghi hợp lệ</span><b>{durationData.global.duration.valid.toLocaleString()}</b></div>
                <div className="status-row"><span>Thiếu thời lượng (Missing)</span><b>{durationData.global.duration.missing}</b></div>
                <div className="status-row"><span>Thời lượng âm / sai (Invalid)</span><b>{durationData.global.duration.invalid}</b></div>
                <div className="callout">
                  Quản lý chiến dịch sử dụng biểu đồ này để phát hiện nhanh tình trạng khách dập máy sớm (tỷ lệ nhóm <code>1-10s</code> tăng đột biến) và điều chỉnh tốc độ quay số theo Khung Giờ Vàng thực tế.
                </div>
              </section>
            </div>
          </>
        )}

        {tab === 'governance' && governance && (
          <>
            {governance.shadow_candidate && (
              <section className="panel" style={{ marginBottom: 18, borderColor: '#2d6399' }}>
                <div className="panel-head">
                  <div>
                    <h2><Cpu size={16} style={{ verticalAlign: 'middle', marginRight: 6 }} />Đề xuất thích ứng Baseline mới (Shadow Candidate)</h2>
                    <span className="muted">
                      Chỉ cập nhật khung giờ <b>{governance.shadow_candidate.adapted_hours.map((h) => `${h}h`).join(', ')}</b> · Các khung giờ khác giữ nguyên hoàn toàn · Có rollback về <code>{governance.shadow_candidate.parent_version}</code>
                    </span>
                  </div>
                  <div style={{ display: 'flex', gap: 8 }}>
                    <button
                      className="btn primary"
                      disabled={busy}
                      onClick={() => submitGovernance(governance.shadow_candidate!.candidate_id, 'PROMOTE')}
                    >
                      <CheckCircle2 size={14} /> Duyệt nâng cấp ({governance.shadow_candidate.candidate_id.slice(0, 14)})
                    </button>
                  </div>
                </div>
                <div className="compare-grid">
                  <div className="compare-box">
                    <span>F1 Score trên Holdout (Hiện tại → Bản mới)</span>
                    <strong>
                      {governance.shadow_candidate.evaluation.current.f1.toFixed(3)} →{' '}
                      <span className="text-good">{governance.shadow_candidate.evaluation.candidate.f1.toFixed(3)}</span>
                    </strong>
                  </div>
                  <div className="compare-box">
                    <span>Báo động giả / ngày (Hiện tại → Bản mới)</span>
                    <strong>
                      {governance.shadow_candidate.evaluation.current.false_alarms_per_day} →{' '}
                      <span className="text-good">{governance.shadow_candidate.evaluation.candidate.false_alarms_per_day}</span>
                    </strong>
                  </div>
                  <div className="compare-box">
                    <span>Khuyến nghị hệ thống / Ảnh hưởng khung khác</span>
                    <strong>
                      {governance.shadow_candidate.evaluation.recommendation}{' '}
                      <span className="muted" style={{ fontSize: 12 }}>
                        ({governance.shadow_candidate.evaluation.untouched_hours_degraded ? 'Degraded' : '0% ảnh hưởng'})
                      </span>
                    </strong>
                  </div>
                </div>
              </section>
            )}

            <section className="panel" style={{ marginBottom: 18 }}>
              <div className="panel-head">
                <div>
                  <h2>Giám sát ADWIN & Learning Controller theo từng khung giờ</h2>
                  <span className="muted">Chỉ khung giờ đổi chế độ bền vững (≥ 3 ngày) VÀ sức khỏe cuộc gọi tốt mới được đề xuất học lại</span>
                </div>
                <span className="tag">ACTIVE: {governance.active_version}</span>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Khung giờ</th>
                      <th>Chuẩn hiện tại → Gần đây</th>
                      <th>ADWIN Drift</th>
                      <th>Sức khỏe cuộc gọi</th>
                      <th>NOC Feedback</th>
                      <th>Quyết định Controller</th>
                    </tr>
                  </thead>
                  <tbody>
                    {governance.slot_decisions.map((d) => (
                      <tr key={d.hour}>
                        <td><b>{String(d.hour).padStart(2, '0')}:00</b></td>
                        <td>{d.current_mean_calls.toFixed(0)} → <b>{d.recent_mean_calls.toFixed(0)}</b> cuộc/15p</td>
                        <td>
                          <span className={`pill ${d.has_drift ? 'amber' : 'gray'}`}>
                            {d.has_drift ? `DRIFT (${d.drift_event_count})` : 'STABLE'}
                          </span>
                        </td>
                        <td>
                          <span className={`pill ${d.call_outcome_health.healthy ? 'green' : 'red'}`}>
                            {d.call_outcome_health.healthy ? 'HEALTHY' : 'UNHEALTHY'}
                          </span>
                          <div className="muted" style={{ marginTop: 4 }}>
                            Err: {((d.call_outcome_health.mean_technical_failure_rate ?? 0) * 100).toFixed(1)}% · ACD: {d.call_outcome_health.mean_avg_duration_seconds ?? 0}s
                          </div>
                        </td>
                        <td className="muted">FP: {d.noc_feedback.false_positive_reviews} · Conf: {d.noc_feedback.confirmed_anomaly_reviews}</td>
                        <td>
                          <span className={`pill ${d.action === 'RECOMMEND_REVIEW' ? 'blue' : d.action === 'OBSERVE' ? 'amber' : 'gray'}`}>
                            {d.action}
                          </span>
                          <div className="muted" style={{ marginTop: 4 }}>{d.reason}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel">
              <div className="panel-head">
                <div>
                  <h2>Lịch sử phiên bản Baseline & Rollback 1 bước</h2>
                  <span className="muted">Mọi lần nâng cấp đều có thể quay lại bản trước tức thì</span>
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Phiên bản</th>
                      <th>Bản cha</th>
                      <th>Trạng thái</th>
                      <th>Khung giờ thích ứng</th>
                      <th>Hành động</th>
                    </tr>
                  </thead>
                  <tbody>
                    {governance.versions.map((v) => (
                      <tr key={v.version}>
                        <td><code>{v.version}</code></td>
                        <td><code>{v.parent_version ?? '—'}</code></td>
                        <td><span className={`pill ${v.status === 'ACTIVE' ? 'green' : v.status === 'SHADOW' ? 'blue' : 'gray'}`}>{v.status}</span></td>
                        <td>{v.adapted_hours.length ? v.adapted_hours.map((h) => `${h}h`).join(', ') : 'Mặc định'}</td>
                        <td>
                          {v.status === 'ACTIVE' && v.parent_version && (
                            <button className="btn danger sm" disabled={busy} onClick={() => submitGovernance(v.version, 'ROLLBACK')}>
                              <RotateCcw size={13} /> Rollback về {v.parent_version}
                            </button>
                          )}
                          {v.status === 'SHADOW' && (
                            <button className="btn primary sm" disabled={busy} onClick={() => submitGovernance(v.version, 'PROMOTE')}>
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
          </>
        )}
      </main>
    </div>
  )
}

function TrafficChart({ buckets }: { buckets: BucketRow[] }) {
  if (!buckets.length) {
    return <div className="chart"><span className="muted" style={{ margin: 'auto' }}>Chưa có dữ liệu chuỗi thời gian</span></div>
  }
  const maxVal = Math.max(...buckets.map((b) => Math.max(b.calls_total, b.baseline_mean)), 10)
  return (
    <div className="chart">
      {buckets.map((b, idx) => {
        const cls = b.is_imputed
          ? 'bar imputed'
          : b.severities.includes('P1')
          ? 'bar p1'
          : b.severities.includes('P2')
          ? 'bar p2'
          : b.severities.includes('ML_RISK')
          ? 'bar ml'
          : 'bar'
        const hPct = Math.max(4, Math.round((b.calls_total / maxVal) * 86))
        const label = idx % 4 === 0 ? b.bucket_time.slice(11, 16) : ''
        return (
          <div
            className="bar-col"
            key={b.bucket_time}
            title={`${b.bucket_time}\nCuộc gọi: ${b.calls_total} (Chuẩn: ${b.baseline_mean})\nLỗi SIP: ${b.calls_failed} (${b.failure_rate_pct}%)\nThời lượng TB: ${b.avg_duration}s${b.severities.length ? `\nCảnh báo: ${b.severities.join(', ')}` : ''}`}
          >
            <div className={cls} style={{ height: `${hPct}%` }} />
            <span className="bar-label">{label}</span>
          </div>
        )
      })}
    </div>
  )
}

function HourlyChart({
  hourly,
  goldenHours,
}: {
  hourly: Record<string, { calls_total: number; technical_failures: number; technical_failure_rate: number | null }>
  goldenHours: number[]
}) {
  const entries = Object.entries(hourly).sort((a, b) => Number(a[0]) - Number(b[0]))
  const maxVal = Math.max(...entries.map(([, v]) => v.calls_total), 10)
  return (
    <div className="chart" style={{ height: 190 }}>
      {entries.map(([hourStr, stats]) => {
        const h = Number(hourStr)
        const isGolden = goldenHours.includes(h)
        const pct = Math.max(6, Math.round((stats.calls_total / maxVal) * 84))
        return (
          <div
            className="bar-col"
            key={hourStr}
            title={`Khung ${hourStr}h: ${stats.calls_total} cuộc gọi · Lỗi SIP: ${stats.technical_failures} (${((stats.technical_failure_rate ?? 0) * 100).toFixed(2)}%)`}
          >
            <div className={isGolden ? 'bar golden' : 'bar'} style={{ height: `${pct}%` }} />
            <span className="bar-label">{hourStr}h</span>
          </div>
        )
      })}
    </div>
  )
}

function CarrierTable({ carriers }: { carriers: CarrierRow[] }) {
  return (
    <section className="panel">
      <div className="panel-head">
        <div>
          <h2>Carrier Scorecard (Hiệu suất theo nhà mạng)</h2>
          <span className="muted">Tổng hợp trực tiếp từ raw CDRs trong khoảng thời gian đã chọn</span>
        </div>
        <span className="tag">REALTIME SQL</span>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Nhà mạng</th>
              <th>Tổng cuộc gọi</th>
              <th>ASR (Nghe máy)</th>
              <th>Kết nối</th>
              <th>Lỗi kỹ thuật (SIP)</th>
              <th>Tỷ lệ lỗi</th>
              <th>Thời lượng TB</th>
            </tr>
          </thead>
          <tbody>
            {carriers.length === 0 ? (
              <tr><td colSpan={7} className="muted">Chưa có dữ liệu nhà mạng.</td></tr>
            ) : (
              carriers.map((c) => (
                <tr key={c.carrier}>
                  <td><b>{c.carrier}</b></td>
                  <td>{c.calls_total.toLocaleString()}</td>
                  <td>{c.asr_pct.toFixed(1)}%</td>
                  <td>{c.connection_rate_pct.toFixed(1)}%</td>
                  <td>{c.technical_failures.toLocaleString()}</td>
                  <td className={c.failure_rate > 5 ? 'text-danger' : c.failure_rate > 2.5 ? 'text-warn' : 'text-good'}>
                    <b>{c.failure_rate.toFixed(2)}%</b>
                  </td>
                  <td>{c.avg_duration.toFixed(1)}s</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
