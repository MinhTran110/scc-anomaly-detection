import React from 'react'
import { Globe, Lock, Moon, Play, Sparkles, Sun } from 'lucide-react'
import { useFilters } from '../context/FilterContext'
import type { HealthData, NavPage } from '../types'

const PAGE_TITLES: Record<NavPage, { section: string; title: string }> = {
  overview: { section: 'Monitoring', title: '01. Overview' },
  carriers: { section: 'Monitoring', title: '02. Carriers' },
  analytics: { section: 'Monitoring', title: '03. Analytics' },
  campaigns: { section: 'Monitoring', title: '04. Campaigns' },
  anomalies: { section: 'Investigation', title: '05. Anomalies' },
  logs: { section: 'Investigation', title: '06. Logs & Traces' },
  incidents: { section: 'Investigation', title: '07. Incidents' },
  'ml-drift': { section: 'Intelligence', title: '08. ML & Drift' },
  'data-quality': { section: 'Platform', title: '09. Data Quality' },
  'system-health': { section: 'Platform', title: '10. System Health' },
  settings: { section: 'Platform', title: '11. Settings' },
}

export function TopHeader({
  health,
  onSimulate,
  simBusy,
}: {
  health: HealthData | null
  onSimulate: (scenario: string) => void
  simBusy: boolean
}) {
  const { page, prefs, updatePrefs, askAI } = useFilters()
  const meta = PAGE_TITLES[page]

  return (
    <header className="top-header">
      <div className="breadcrumb-wrap">
        <div className="breadcrumb">
          <span>SCC Call Monitor</span>
          <span>/</span>
          <span>{meta.section}</span>
          <span>/</span>
          <b>{meta.title}</b>
        </div>
      </div>

      <div className="header-right">
        <span className={health?.status === 'healthy' ? 'pill green' : 'pill amber'}>
          <span className="status-dot" />
          {health?.status === 'healthy' ? 'API Connected' : 'Connecting...'}
        </span>
        {health?.env && (
          <span className={health.env === 'production' ? 'pill purple' : 'pill gray'} title="Backend SCC_ENV runtime mode">
            {health.env === 'production' ? 'PRODUCTION' : 'STAGING'}
          </span>
        )}
        {health?.auth_required && (
          <span className="pill amber" title="API-Key RBAC is enforced on write operations">
            <Lock size={11} /> RBAC ON
          </span>
        )}
        {health && (
          <span
            className={
              health.reconciliation.status === 'MATCH'
                ? 'pill blue'
                : health.reconciliation.status === 'SYNCING'
                ? 'pill amber'
                : 'pill red'
            }
            title={
              health.reconciliation.status === 'MATCH'
                ? 'All raw CDR buckets match 15m SQL aggregation 100%'
                : health.reconciliation.status === 'SYNCING'
                ? `Live stream is aggregating ${health.reconciliation.syncing_count ?? 1} in-flight/queued 15m bucket(s); 0 closed bucket mismatches`
                : `${health.reconciliation.closed_mismatch_count ?? health.reconciliation.mismatch_count} closed historical bucket(s) drifted from raw CDRs`
            }
          >
            Reconcile: {health.reconciliation.status}
            {health.reconciliation.status === 'SYNCING' && (health.reconciliation.syncing_count ?? 0) > 0
              ? ` (${health.reconciliation.syncing_count})`
              : ''}
          </span>
        )}
        <span className="pill gray" title="Active display timezone">
          <Globe size={12} /> {prefs.timezone === 'UTC' ? 'UTC' : 'ICT (UTC+7)'}
        </span>
        {(health?.simulation_enabled ?? true) && (
          <button
            className="btn sm"
            disabled={simBusy}
            onClick={() => onSimulate('sip_503_outage')}
            title="Ingest one live 15m CDR test batch through the 3-stage pipeline (disabled in SCC_ENV=production)"
          >
            <Play size={12} /> Ingest Test Batch
          </button>
        )}
        <button
          className="btn sm primary"
          onClick={() => askAI()}
          title="Open SCC GraphRAG AI Assistant Side Panel (Read-Only)"
        >
          <Sparkles size={13} /> Ask AI
        </button>
        <button
          className="btn sm"
          onClick={() => updatePrefs({ theme: prefs.theme === 'dark' ? 'light' : 'dark' })}
          title="Toggle Dark / Light Mode"
        >
          {prefs.theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
        </button>
      </div>
    </header>
  )
}
