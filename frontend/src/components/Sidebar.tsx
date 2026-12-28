import React from 'react'
import {
  Activity,
  AlertOctagon,
  BarChart3,
  BrainCircuit,
  ChevronLeft,
  ChevronRight,
  Database,
  FileSearch,
  Megaphone,
  Radio,
  Server,
  Settings,
  ShieldAlert,
} from 'lucide-react'
import { useFilters } from '../context/FilterContext'
import type { NavPage } from '../types'

interface NavItem {
  id: NavPage
  num: string
  label: string
  icon: React.ReactNode
  group: string
}

const NAV_ITEMS: NavItem[] = [
  { id: 'overview', num: '01', label: 'Overview', icon: <Activity size={16} />, group: 'MONITORING' },
  { id: 'carriers', num: '02', label: 'Carriers', icon: <Radio size={16} />, group: 'MONITORING' },
  { id: 'analytics', num: '03', label: 'Analytics', icon: <BarChart3 size={16} />, group: 'MONITORING' },
  { id: 'campaigns', num: '04', label: 'Campaigns', icon: <Megaphone size={16} />, group: 'MONITORING' },
  { id: 'anomalies', num: '05', label: 'Anomalies', icon: <AlertOctagon size={16} />, group: 'INVESTIGATION' },
  { id: 'logs', num: '06', label: 'Logs & Traces', icon: <FileSearch size={16} />, group: 'INVESTIGATION' },
  { id: 'incidents', num: '07', label: 'Incidents', icon: <ShieldAlert size={16} />, group: 'INVESTIGATION' },
  { id: 'ml-drift', num: '08', label: 'ML & Drift', icon: <BrainCircuit size={16} />, group: 'INTELLIGENCE' },
  { id: 'data-quality', num: '09', label: 'Data Quality', icon: <Database size={16} />, group: 'PLATFORM' },
  { id: 'system-health', num: '10', label: 'System Health', icon: <Server size={16} />, group: 'PLATFORM' },
  { id: 'settings', num: '11', label: 'Settings', icon: <Settings size={16} />, group: 'PLATFORM' },
]

export function Sidebar({
  activeAnomalies,
  openIncidents,
}: {
  activeAnomalies: number
  openIncidents: number
}) {
  const { page, setPage, prefs, updatePrefs } = useFilters()
  const collapsed = prefs.sidebarCollapsed
  const groups = ['MONITORING', 'INVESTIGATION', 'INTELLIGENCE', 'PLATFORM']

  return (
    <aside className={collapsed ? 'sidebar collapsed' : 'sidebar'}>
      <div className="sidebar-brand">
        <div className="brand-mark">S</div>
        {!collapsed && (
          <div className="brand-text">
            <b>SCC CALL MONITOR</b>
            <span>OUTBOUND ANOMALY OPS</span>
          </div>
        )}
        <button
          className="collapse-btn"
          onClick={() => updatePrefs({ sidebarCollapsed: !collapsed })}
          title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
        </button>
      </div>

      <div className="sidebar-nav-scroll">
        {groups.map((grp) => (
          <div key={grp} className="nav-group">
            {!collapsed && <div className="nav-group-label">{grp}</div>}
            {NAV_ITEMS.filter((item) => item.group === grp).map((item) => (
              <button
                key={item.id}
                className={page === item.id ? 'nav-item active' : 'nav-item'}
                onClick={() => setPage(item.id)}
                title={collapsed ? `${item.num}. ${item.label}` : undefined}
              >
                <span className="nav-icon">{item.icon}</span>
                {!collapsed && (
                  <>
                    <span className="nav-num">{item.num}</span>
                    <span className="nav-label">{item.label}</span>
                    {item.id === 'anomalies' && activeAnomalies > 0 && (
                      <span className="nav-badge" title="Unreviewed raw 15m anomalies">{activeAnomalies}</span>
                    )}
                    {item.id === 'incidents' && openIncidents > 0 && (
                      <span className="nav-badge" title="Open / Acknowledged grouped NOC incidents">{openIncidents}</span>
                    )}
                  </>
                )}
              </button>
            ))}
          </div>
        ))}
      </div>

      {!collapsed && (
        <div className="sidebar-footer">
          <span className="pill blue">SQL OFFICIAL BASELINE</span>
          <small>HST & ADWIN: SHADOW_ONLY · No auto-alerting</small>
        </div>
      )}
    </aside>
  )
}
