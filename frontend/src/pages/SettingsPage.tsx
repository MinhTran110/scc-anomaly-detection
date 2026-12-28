import React, { useState } from 'react'
import { Lock, Trash2 } from 'lucide-react'
import { formatTimestamp, getOperatorSession, setOperatorSession } from '../api'
import { useFilters } from '../context/FilterContext'
import type { ThemeMode, TimeRangePreset, TimezonePref } from '../types'

export function SettingsPage() {
  const { prefs, updatePrefs, savedViews, loadSavedView, deleteSavedView, showToast } = useFilters()
  const initialSess = getOperatorSession()
  const [apiKey, setApiKey] = useState(initialSess.apiKey)
  const [role, setRole] = useState(initialSess.role)

  const saveCredentials = () => {
    setOperatorSession(apiKey, role)
    showToast(apiKey.trim() ? `Operator session saved for role ${role} (sessionStorage only)` : 'Operator API key cleared')
  }

  return (
    <div className="grid-12">
      <section className="widget span-6">
        <div className="widget-head">
          <div>
            <h2>Display & Operational Preferences</h2>
            <p className="muted">All settings below are actively applied and persisted in browser storage</p>
          </div>
        </div>
        <div className="kv-list">
          <div className="kv-row">
            <span>Theme Mode</span>
            <select value={prefs.theme} onChange={(e) => updatePrefs({ theme: e.target.value as ThemeMode })}>
              <option value="dark">Enterprise Dark</option>
              <option value="light">Enterprise Light</option>
            </select>
          </div>
          <div className="kv-row">
            <span>Display Timezone</span>
            <select value={prefs.timezone} onChange={(e) => updatePrefs({ timezone: e.target.value as TimezonePref })}>
              <option value="UTC">UTC (Canonical Event Time)</option>
              <option value="Asia/Ho_Chi_Minh">Asia/Ho_Chi_Minh (ICT / UTC+7)</option>
            </select>
          </div>
          <div className="kv-row">
            <span>Auto-Refresh Interval</span>
            <select value={String(prefs.autoRefreshSec)} onChange={(e) => updatePrefs({ autoRefreshSec: Number(e.target.value) })}>
              <option value="0">Disabled (Manual)</option>
              <option value="15">Every 15 seconds</option>
              <option value="30">Every 30 seconds</option>
              <option value="60">Every 60 seconds</option>
            </select>
          </div>
          <div className="kv-row">
            <span>Default Time Range</span>
            <select value={prefs.defaultRange} onChange={(e) => updatePrefs({ defaultRange: e.target.value as TimeRangePreset })}>
              <option value="15m">Last 15 minutes</option>
              <option value="1h">Last 1 hour</option>
              <option value="6h">Last 6 hours</option>
              <option value="24h">Last 24 hours</option>
              <option value="7d">Last 7 days</option>
              <option value="30d">Last 30 days</option>
              <option value="all">All Available</option>
            </select>
          </div>
          <div className="kv-row">
            <span>Sidebar Layout</span>
            <select value={prefs.sidebarCollapsed ? 'collapsed' : 'expanded'} onChange={(e) => updatePrefs({ sidebarCollapsed: e.target.value === 'collapsed' })}>
              <option value="expanded">Expanded (248px)</option>
              <option value="collapsed">Collapsed (Icon rail)</option>
            </select>
          </div>
        </div>
      </section>

      <section className="widget span-6">
        <div className="widget-head">
          <div>
            <h2>Saved Filter Views ({savedViews.length})</h2>
            <p className="muted">Use "Save View" in the Global Filter Bar to bookmark investigation scopes</p>
          </div>
        </div>
        {savedViews.length === 0 ? (
          <p className="muted">No saved views yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="dense-table">
              <thead>
                <tr><th>Name</th><th>Page</th><th>Saved At</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {savedViews.map((v) => (
                  <tr key={v.id}>
                    <td><b>{v.name}</b></td>
                    <td><code>{v.page}</code></td>
                    <td className="muted">{formatTimestamp(v.createdAt, prefs.timezone)}</td>
                    <td style={{ display: 'flex', gap: 6 }}>
                      <button className="btn primary sm" onClick={() => loadSavedView(v)}>Load</button>
                      <button className="btn danger sm" onClick={() => deleteSavedView(v.id)}><Trash2 size={12} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="widget span-12">
        <div className="widget-head">
          <div>
            <h2><Lock size={14} style={{ verticalAlign: 'middle', marginRight: 6 }} />Operator RBAC Session (Production Auth)</h2>
            <p className="muted">
              Used only when backend sets <code>SCC_AUTH_REQUIRED=true</code>. Stored in browser <code>sessionStorage</code> (cleared when tab closes) and sent via <code>X-SCC-API-Key</code> / <code>X-SCC-Role</code>.
            </p>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="NOC_OPERATOR">NOC_OPERATOR (Incident Review &amp; Lifecycle)</option>
            <option value="CAMPAIGN_MANAGER">CAMPAIGN_MANAGER (Campaigns &amp; Targets)</option>
            <option value="ML_ADMIN">ML_ADMIN (Baseline Promote / Rollback)</option>
            <option value="ADMIN">ADMIN (Full Platform Access)</option>
          </select>
          <input
            type="password"
            value={apiKey}
            onChange={(e) => setApiKey(e.target.value)}
            placeholder="Enter X-SCC-API-Key (optional in staging)"
            style={{ width: 280, background: 'var(--bg-surface)', color: 'var(--text-main)', border: '1px solid var(--border-strong)', borderRadius: 5, padding: '5px 8px', fontSize: 12 }}
          />
          <button className="btn primary sm" onClick={saveCredentials}>Save Session Key</button>
          <button
            className="btn sm"
            onClick={() => {
              setApiKey('')
              setOperatorSession('', 'NOC_OPERATOR')
              showToast('Operator API key cleared from session')
            }}
          >
            Clear
          </button>
        </div>
      </section>
    </div>
  )
}
