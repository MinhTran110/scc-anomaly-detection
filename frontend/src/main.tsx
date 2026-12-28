import React, { useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { CheckCircle2 } from 'lucide-react'
import { apiFetch } from './api'
import { AIAssistantPanel } from './components/AIAssistantPanel'
import { GlobalFilterBar } from './components/GlobalFilterBar'
import { Sidebar } from './components/Sidebar'
import { TopHeader } from './components/TopHeader'
import { FilterProvider, useFilters } from './context/FilterContext'
import { AnalyticsPage } from './pages/AnalyticsPage'
import { AnomaliesPage } from './pages/AnomaliesPage'
import { CampaignsPage } from './pages/CampaignsPage'
import { CarriersPage } from './pages/CarriersPage'
import { DataQualityPage } from './pages/DataQualityPage'
import { IncidentsPage } from './pages/IncidentsPage'
import { LogsExplorerPage } from './pages/LogsExplorerPage'
import { MLDriftPage } from './pages/MLDriftPage'
import { OverviewPage } from './pages/OverviewPage'
import { SettingsPage } from './pages/SettingsPage'
import { SystemHealthPage } from './pages/SystemHealthPage'
import type { HealthData } from './types'
import './styles.css'

function Shell() {
  const { page, refreshTick, triggerRefresh, toast, showToast } = useFilters()
  const [health, setHealth] = useState<HealthData | null>(null)
  const [simBusy, setSimBusy] = useState(false)

  useEffect(() => {
    let active = true
    apiFetch<HealthData>('/api/v1/health')
      .then((h) => active && setHealth(h))
      .catch(() => active && setHealth(null))
    return () => {
      active = false
    }
  }, [refreshTick])

  const handleSimulate = async (scenario: string) => {
    setSimBusy(true)
    try {
      const res = await apiFetch<{ inserted: number; incidents_detected: number; reconciliation_mismatches: number }>(
        '/api/v1/pipeline/simulate',
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ scenario, outage_carrier: 'VIETTEL' }),
        }
      )
      showToast(
        `Ingested ${res.inserted} CDRs (${scenario}) · Reconcile mismatches: ${res.reconciliation_mismatches} · New detections: ${res.incidents_detected}`
      )
      triggerRefresh()
    } finally {
      setSimBusy(false)
    }
  }

  return (
    <div className="enterprise-shell">
      <Sidebar
        activeAnomalies={health?.counts.unreviewed_anomalies ?? health?.counts.unreviewed_incidents ?? 0}
        openIncidents={health?.counts.open_incidents ?? health?.counts.unreviewed_incidents ?? 0}
      />
      <div className="enterprise-main">
        <TopHeader health={health} onSimulate={handleSimulate} simBusy={simBusy} />
        {page !== 'settings' && page !== 'system-health' && page !== 'campaigns' && <GlobalFilterBar />}
        {toast && (
          <div className="toast-bar">
            <CheckCircle2 size={15} /> <span>{toast}</span>
          </div>
        )}
        <div className="page-content">
          {page === 'overview' && <OverviewPage />}
          {page === 'carriers' && <CarriersPage />}
          {page === 'analytics' && <AnalyticsPage />}
          {page === 'campaigns' && <CampaignsPage />}
          {page === 'anomalies' && <AnomaliesPage />}
          {page === 'logs' && <LogsExplorerPage />}
          {page === 'incidents' && <IncidentsPage />}
          {page === 'ml-drift' && <MLDriftPage />}
          {page === 'data-quality' && <DataQualityPage />}
          {page === 'system-health' && <SystemHealthPage />}
          {page === 'settings' && <SettingsPage />}
        </div>
      </div>
      <AIAssistantPanel />
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <FilterProvider>
    <Shell />
  </FilterProvider>
)
