import React, { useState } from 'react'
import { Bookmark, Calendar, Check, Filter, RefreshCw, RotateCcw } from 'lucide-react'
import { useFilters } from '../context/FilterContext'
import type { TimeRangePreset } from '../types'

const TIME_PRESETS: Array<{ value: TimeRangePreset; label: string }> = [
  { value: '15m', label: 'Last 15 minutes' },
  { value: '1h', label: 'Last 1 hour' },
  { value: '6h', label: 'Last 6 hours' },
  { value: '24h', label: 'Last 24 hours' },
  { value: '7d', label: 'Last 7 days' },
  { value: '30d', label: 'Last 30 days' },
  { value: 'all', label: 'All Available' },
  { value: 'custom', label: 'Custom Range (UTC)' },
]

export function GlobalFilterBar() {
  const {
    draftFilters,
    updateDraft,
    applyFilters,
    resetFilters,
    triggerRefresh,
    savedViews,
    saveCurrentView,
    loadSavedView,
    prefs,
    updatePrefs,
  } = useFilters()

  const [savePromptOpen, setSavePromptOpen] = useState(false)
  const [viewName, setViewName] = useState('')

  const handlePresetChange = (val: TimeRangePreset) => {
    if (val === 'custom') {
      const now = new Date()
      const yesterday = new Date(now.getTime() - 24 * 3600 * 1000)
      updateDraft({
        range: 'custom',
        customStart: draftFilters.customStart || yesterday.toISOString().slice(0, 16),
        customEnd: draftFilters.customEnd || now.toISOString().slice(0, 16),
      })
    } else {
      updateDraft({ range: val })
      applyFilters({ range: val })
    }
  }

  return (
    <div className="global-filter-bar">
      <div className="filter-row">
        <div className="filter-group">
          <Calendar size={14} className="muted-icon" />
          <select
            aria-label="Time Range"
            value={draftFilters.range}
            onChange={(e) => handlePresetChange(e.target.value as TimeRangePreset)}
          >
            {TIME_PRESETS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </div>

        {draftFilters.range === 'custom' && (
          <div className="filter-group custom-range-inputs">
            <input
              type="datetime-local"
              aria-label="Start UTC"
              value={draftFilters.customStart}
              onChange={(e) => updateDraft({ customStart: e.target.value })}
            />
            <span className="muted">→</span>
            <input
              type="datetime-local"
              aria-label="End UTC"
              value={draftFilters.customEnd}
              onChange={(e) => updateDraft({ customEnd: e.target.value })}
            />
          </div>
        )}

        <div className="filter-group">
          <Filter size={13} className="muted-icon" />
          <select
            aria-label="Carrier Filter"
            value={draftFilters.carrier}
            onChange={(e) => updateDraft({ carrier: e.target.value })}
          >
            <option value="All">Carrier: All</option>
            <option value="VIETTEL">VIETTEL</option>
            <option value="VNPT">VNPT</option>
            <option value="MOBIFONE">MOBIFONE</option>
          </select>
        </div>

        <select
          aria-label="Error Code Filter"
          value={draftFilters.errorCode}
          onChange={(e) => updateDraft({ errorCode: e.target.value })}
        >
          <option value="All">Error Code: All</option>
          <option value="503_CONGESTION">503_CONGESTION</option>
          <option value="504_GATEWAY_TIMEOUT">504_GATEWAY_TIMEOUT</option>
          <option value="500_SERVER_ERROR">500_SERVER_ERROR</option>
          <option value="429_TOO_MANY_REQUESTS">429_TOO_MANY_REQUESTS</option>
          <option value="408_REQUEST_TIMEOUT">408_REQUEST_TIMEOUT</option>
        </select>

        <select
          aria-label="Detector Filter"
          value={draftFilters.detector}
          onChange={(e) => updateDraft({ detector: e.target.value })}
        >
          <option value="All">Detector: All</option>
          <option value="P1_4">P1_4_STATIC (Official)</option>
          <option value="ML_">ML Isolation Forest (Shadow)</option>
        </select>

        <select
          aria-label="Detection Status Filter"
          value={draftFilters.detectionStatus}
          onChange={(e) => updateDraft({ detectionStatus: e.target.value })}
        >
          <option value="All">Status: All</option>
          <option value="UNREVIEWED">UNREVIEWED</option>
          <option value="CONFIRMED">CONFIRMED</option>
          <option value="FALSE_POSITIVE">FALSE_POSITIVE</option>
          <option value="INCONCLUSIVE">INCONCLUSIVE</option>
        </select>

        <select
          aria-label="Data Quality Filter"
          value={draftFilters.dataQuality}
          onChange={(e) => updateDraft({ dataQuality: e.target.value })}
        >
          <option value="All">Quality: All</option>
          <option value="VALID">VALID</option>
          <option value="ZERO_DURATION">ZERO_DURATION</option>
          <option value="SHORT_BOT">SHORT (≤4s)</option>
        </select>

        <div className="filter-actions">
          <button className="btn primary sm" onClick={() => applyFilters()}>
            <Check size={13} /> Apply
          </button>
          <button className="btn sm" onClick={resetFilters} title="Reset all filters">
            <RotateCcw size={13} /> Reset
          </button>
          <button className="btn sm" onClick={() => setSavePromptOpen((v) => !v)} title="Save current filter view">
            <Bookmark size={13} /> Save View
          </button>
          {savedViews.length > 0 && (
            <select
              aria-label="Load Saved View"
              defaultValue=""
              onChange={(e) => {
                const found = savedViews.find((v) => v.id === e.target.value)
                if (found) loadSavedView(found)
                e.target.value = ''
              }}
            >
              <option value="" disabled>
                Load View ({savedViews.length})
              </option>
              {savedViews.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} ({v.page})
                </option>
              ))}
            </select>
          )}
          <select
            aria-label="Auto Refresh"
            value={String(prefs.autoRefreshSec)}
            onChange={(e) => updatePrefs({ autoRefreshSec: Number(e.target.value) })}
          >
            <option value="0">Auto: Off</option>
            <option value="15">Auto: 15s</option>
            <option value="30">Auto: 30s</option>
            <option value="60">Auto: 60s</option>
          </select>
          <button className="btn sm" onClick={triggerRefresh} title="Refresh data now">
            <RefreshCw size={13} />
          </button>
        </div>
      </div>

      {savePromptOpen && (
        <div className="save-view-inline">
          <input
            type="text"
            placeholder="View name (e.g., Viettel 503 Investigation)..."
            value={viewName}
            onChange={(e) => setViewName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && viewName.trim()) {
                saveCurrentView(viewName)
                setViewName('')
                setSavePromptOpen(false)
              }
            }}
          />
          <button
            className="btn primary sm"
            onClick={() => {
              if (viewName.trim()) {
                saveCurrentView(viewName)
                setViewName('')
                setSavePromptOpen(false)
              }
            }}
          >
            Save
          </button>
          <button className="btn sm" onClick={() => setSavePromptOpen(false)}>
            Cancel
          </button>
        </div>
      )}
    </div>
  )
}
