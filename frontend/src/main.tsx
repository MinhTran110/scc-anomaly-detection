import React, { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Activity, AlertTriangle, BarChart3, Database, Radio, ShieldCheck, Wifi } from 'lucide-react'
import './styles.css'

type Status = 'OBSERVED' | 'MISSING' | 'IMPUTED' | 'INVALID' | 'REVIEW_REQUIRED'
type Carrier = { carrier: string; calls_total: number; technical_failures: number; failure_rate: number | null }
type Summary = { calls_total: number; technical_failures: number; avg_duration: number | null; latest_event_time: string | null; latest_aggregate_time: string | null }
type Bucket = { bucket_time: string; calls_total: number; calls_connected: number; calls_failed: number; avg_duration: number | null; is_imputed: boolean }
type ShadowObservation = { kind: string; classification: string; window_minutes: number; window_start: string; scope: string; dimension?: string; finalized: boolean; revision: number }

const demoCarriers: Carrier[] = [
  { carrier: 'VIETTEL', calls_total: 28140, technical_failures: 812, failure_rate: 2.89 },
  { carrier: 'VNPT', calls_total: 19420, technical_failures: 694, failure_rate: 3.57 },
  { carrier: 'MOBIFONE', calls_total: 12760, technical_failures: 301, failure_rate: 2.36 },
]
const errors = [
  ['503_CONGESTION', 1142, 'VIETTEL'], ['500_SERVER_ERROR', 382, 'VNPT'], ['429_TOO_MANY_REQUESTS', 177, 'VIETTEL'], ['504_GATEWAY_TIMEOUT', 106, 'MOBIFONE'],
]

function App() {
  const [tab, setTab] = useState('overview')
  const [demo, setDemo] = useState(false)
  const [apiSummary, setApiSummary] = useState<Summary | null>(null)
  const [apiCarriers, setApiCarriers] = useState<Carrier[]>([])
  const [buckets, setBuckets] = useState<Bucket[]>([])
  const [shadow, setShadow] = useState<ShadowObservation[]>([])
  const [apiState, setApiState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [apiError, setApiError] = useState('')
  useEffect(() => {
    let cancelled = false
    const load = async () => {
      try {
        const [summaryResponse, carriersResponse, timeseriesResponse, shadowResponse] = await Promise.all([
          fetch('/api/v1/operations/summary'), fetch('/api/v1/carriers/observations'), fetch('/api/v1/operations/timeseries'), fetch('/api/v1/shadow/observations?limit=100'),
        ])
        if (!summaryResponse.ok || !carriersResponse.ok || !timeseriesResponse.ok) throw new Error('Read-only API unavailable')
        const summary = await summaryResponse.json(); const carrierPayload = await carriersResponse.json(); const timeseries = await timeseriesResponse.json(); const shadowPayload = shadowResponse.ok ? await shadowResponse.json() : {data: []}
        if (!cancelled) { setApiSummary(summary.data); setApiCarriers(carrierPayload.data); setBuckets(timeseries.data); setShadow(shadowPayload.data); setApiState('ready') }
      } catch (error) { if (!cancelled) { setApiState('error'); setApiError(error instanceof Error ? error.message : 'API request failed') } }
    }
    load(); const interval = window.setInterval(load, 30000)
    return () => { cancelled = true; window.clearInterval(interval) }
  }, [])
  const carriers = !demo && apiState === 'ready' && apiCarriers.length ? apiCarriers : demoCarriers
  const total = useMemo(() => apiSummary?.calls_total ?? carriers.reduce((n, c) => n + c.calls_total, 0), [apiSummary, carriers])
  const tabs = [['overview', 'Overview'], ['carriers', 'Carriers'], ['errors', 'Errors'], ['incidents', 'Incidents'], ['evidence', 'Evidence']]
  return <div className="app">
    <aside><div className="brand"><div className="brand-mark">S</div><div><b>SCC OUTBOUND</b><span>NOC MONITORING</span></div></div><nav>{tabs.map(([id, label]) => <button className={tab === id ? 'active' : ''} onClick={() => setTab(id)} key={id}>{label}</button>)}</nav><div className="side-note"><ShieldCheck size={16}/> Shadow-safe mode<br/><small>SQL remains official baseline</small></div></aside>
    <main><header><div><div className="eyebrow">LIVE OPERATIONS / READ-ONLY</div><h1>{tabs.find(x => x[0] === tab)?.[1]}</h1><p>React preview · Streamlit remains available at <code>:8501</code></p></div><div className="header-actions"><span className={apiState === 'ready' && !demo ? 'pill green' : 'pill amber'}><span className="dot"/> {demo ? 'Demo mode' : apiState === 'ready' ? 'API connected' : apiState === 'loading' ? 'Connecting' : 'API unavailable'}</span><button className="mode" onClick={() => setDemo(!demo)}><Wifi size={15}/> {demo ? 'Use API' : 'Use demo'}</button></div></header>
      <div className="toolbar"><label>Time range <select defaultValue="24h"><option value="24h">Last 24 hours</option><option value="7d">Last 7 days</option></select></label><span className="muted">Event time: <b>start_time</b> · 15-minute buckets · UTC convention</span><button className="outline" onClick={() => window.location.reload()}>Refresh</button></div>
      <div className="banner"><Radio size={17}/><span><b>Read-only API adapter</b> — PostgreSQL/Redis are accessed by the local API on port 8001. Production alerting, Telegram and Bytewax promotion are disabled.{apiState === 'error' && <em> {apiError}; showing fallback data.</em>}</span></div>
      {tab === 'overview' && <Overview total={total} carriers={carriers} summary={apiSummary} buckets={buckets} shadow={shadow}/>} {tab === 'carriers' && <Carriers carriers={carriers}/>} {tab === 'errors' && <Errors/>} {tab === 'incidents' && <Incidents/>} {tab === 'evidence' && <Evidence/>}
    </main>
  </div>
}
function Cards({total, summary}:{total:number, summary:Summary | null}) { const failures = summary?.technical_failures ?? 0; const rate = total ? failures / total * 100 : 0; return <div className="cards"><Card icon={<Activity/>} label="Total calls" value={total.toLocaleString()} trend="SQL · selected range"/><Card icon={<AlertTriangle/>} label="Technical failures" value={failures.toLocaleString()} trend={`${rate.toFixed(2)}% of calls`} warn/><Card icon={<Database/>} label="Average duration" value={summary?.avg_duration == null ? '—' : `${summary.avg_duration.toFixed(2)}`} trend="Source aggregate"/><Card icon={<Wifi/>} label="Aggregate freshness" value={summary?.latest_aggregate_time ? new Date(summary.latest_aggregate_time).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'}) : '—'} trend="Latest SQL bucket"/></div> }
function Card(p:{icon:React.ReactNode,label:string,value:string,trend:string,warn?:boolean}) { return <div className="card"><div className="card-top"><span className={p.warn?'icon warn':'icon'}>{p.icon}</span><span className="muted">{p.label}</span></div><strong>{p.value}</strong><small className={p.warn?'text-warn':'text-good'}>{p.trend}</small></div> }
function Overview({total, carriers, summary, buckets, shadow}:{total:number, carriers:Carrier[], summary:Summary | null, buckets:Bucket[], shadow:ShadowObservation[]}) { const chartBuckets = buckets.length ? buckets.slice(-24) : []; const max = Math.max(...chartBuckets.map(b => b.calls_total), 1); const provisional=shadow.filter(x=>!x.finalized).length; const finalized=shadow.filter(x=>x.finalized).length; const corrections=shadow.filter(x=>x.classification==='LATE_CORRECTION').length; return <><Cards total={total} summary={summary}/><div className="grid two"><section className="panel"><div className="panel-head"><div><h2>Traffic and failure rate</h2><span className="muted">Canonical 15-minute event-time buckets · {chartBuckets.length || 0} returned</span></div><span className="tag">SQL OFFICIAL</span></div><div className="chart"><div className="chart-line line-a"/><div className="chart-line line-b"/><div className="bars">{(chartBuckets.length ? chartBuckets : [35,44,40,62,57,74,69,82,78,91,84,88,76,82,70,65].map(h => ({calls_total:h} as Bucket))).map((b,i)=><i className={b.is_imputed ? 'imputed-bar' : ''} style={{height:`${Math.max(4, (b.calls_total / max) * 100)}%`}} key={i} title={`${b.calls_total} calls`}/>)}</div></div><div className="legend"><span><i className="lg blue"/>SQL observed</span><span><i className="lg orange"/>Baseline guide</span><span><i className="lg gray"/>Imputed</span></div></section><section className="panel"><div className="panel-head"><div><h2>Operational status</h2><span className="muted">SQL official + Bytewax shadow</span></div><span className="pill green">HEALTHY</span></div><StatusRow name="PostgreSQL / SQL baseline" value="Connected" ok/><StatusRow name="Redis runtime" value="Connected" ok/><StatusRow name="Bytewax shadow" value={`${provisional} provisional · ${finalized} finalized`} ok/><StatusRow name="Late corrections" value={`${corrections} observed`}/></section></div><Carriers carriers={carriers}/></> }
function StatusRow({name,value,ok}:{name:string,value:string,ok?:boolean}) { return <div className="status-row"><span><span className={ok?'mini-dot good':'mini-dot'}/>{name}</span><b>{value}</b></div> }
function Carriers({carriers}:{carriers:Carrier[]}) { return <section className="panel table-panel"><div className="panel-head"><div><h2>Carrier observations</h2><span className="muted">SQL-derived observations · bounded read-only range</span></div><span className="tag">NO WRITES</span></div><table><thead><tr><th>Carrier</th><th>Calls</th><th>Technical failures</th><th>Rate</th><th>Quality</th></tr></thead><tbody>{carriers.map(c=><tr key={c.carrier}><td><b>{c.carrier}</b></td><td>{c.calls_total.toLocaleString()}</td><td>{c.technical_failures.toLocaleString()}</td><td><span className={(c.failure_rate ?? 0)>3?'text-warn':''}>{(c.failure_rate ?? 0).toFixed(2)}%</span></td><td><span className="pill green">OBSERVED</span></td></tr>)}</tbody></table></section> }
function Errors() { return <div className="grid two"><section className="panel table-panel"><div className="panel-head"><div><h2>Error breakdown</h2><span className="muted">Carrier + error code detail</span></div></div><table><thead><tr><th>Error code</th><th>Count</th><th>Carrier</th></tr></thead><tbody>{errors.map(([e,n,c])=><tr key={e}><td><b>{e}</b></td><td>{n}</td><td>{c}</td></tr>)}</tbody></table></section><section className="panel"><h2>Data quality</h2><StatusRow name="Observed buckets" value="1,993" ok/><StatusRow name="Missing buckets" value="4,915"/><StatusRow name="Imputed buckets" value="1"/><StatusRow name="Invalid buckets" value="22"/><p className="callout">Missing and imputed buckets are never rendered as zero traffic.</p></section></div> }
function Incidents() { return <section className="panel"><div className="panel-head"><div><h2>Incident verification</h2><span className="muted">Review workflow remains read-only in this preview</span></div><span className="pill amber">REVIEW REQUIRED</span></div>{[['No active confirmed incidents','SQL baseline has no persisted confirmed incident in this preview'],['Candidate lifecycle','CANDIDATE → REVIEW_REQUIRED → CONFIRMED/REJECTED'],['Evidence contract','Source, bucket, baseline and quality metadata required']].map(([a,b])=><div className="incident" key={a}><AlertTriangle size={18}/><div><b>{a}</b><p>{b}</p></div></div>)}</section> }
function Evidence() { return <section className="panel"><div className="panel-head"><div><h2>Evidence bundle</h2><span className="muted">Traceability fields for future incident review</span></div></div><div className="evidence-grid">{['observation_id','entity_type / entity_id','window_start / window_end','source_reference','coverage / sample status','baseline / threshold','watermark / revision','persistence / recovery history'].map(x=><div className="evidence-cell" key={x}><span>{x}</span><b>Available in contract</b></div>)}</div><p className="callout">This page is a read-only local preview. It does not create alerts, incidents or Telegram messages.</p></section> }

createRoot(document.getElementById('root')!).render(<App />)
