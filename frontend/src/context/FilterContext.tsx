import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import type { GlobalFilterState, NavPage, SavedView, ThemeMode, TimezonePref } from '../types'

export const DEFAULT_FILTERS: GlobalFilterState = {
  range: '7d',
  customStart: '',
  customEnd: '',
  carrier: 'All',
  errorCode: 'All',
  detectionStatus: 'All',
  detector: 'All',
  dataQuality: 'All',
  processingStatus: 'All',
  logQuery: '',
}

const STORAGE_VIEWS = 'scc_obs_saved_views_v1'
const STORAGE_PREFS = 'scc_obs_prefs_v1'

interface Prefs {
  theme: ThemeMode
  timezone: TimezonePref
  autoRefreshSec: number
  defaultRange: GlobalFilterState['range']
  sidebarCollapsed: boolean
}

const DEFAULT_PREFS: Prefs = {
  theme: 'dark',
  timezone: 'UTC',
  autoRefreshSec: 30,
  defaultRange: '7d',
  sidebarCollapsed: false,
}

export interface AiFocusContext {
  carrier?: string
  errorCode?: string
  incidentId?: string
  summary?: string
}

interface FilterContextValue {
  page: NavPage
  setPage: (p: NavPage) => void
  draftFilters: GlobalFilterState
  appliedFilters: GlobalFilterState
  updateDraft: (patch: Partial<GlobalFilterState>) => void
  applyFilters: (override?: Partial<GlobalFilterState>) => void
  resetFilters: () => void
  refreshTick: number
  triggerRefresh: () => void
  savedViews: SavedView[]
  saveCurrentView: (name: string) => void
  loadSavedView: (view: SavedView) => void
  deleteSavedView: (id: string) => void
  prefs: Prefs
  updatePrefs: (patch: Partial<Prefs>) => void
  drillToLogs: (opts: { start?: string; end?: string; carrier?: string; errorCode?: string; q?: string }) => void
  drillToCarrier: (carrier: string) => void
  selectedCarrierForDetail: string | null
  setSelectedCarrierForDetail: (c: string | null) => void
  toast: string
  showToast: (msg: string) => void
  aiOpen: boolean
  setAiOpen: (v: boolean) => void
  aiContext: AiFocusContext | null
  setAiContext: (ctx: AiFocusContext | null) => void
  aiPendingPrompt: string
  clearAiPendingPrompt: () => void
  askAI: (prompt?: string, focus?: AiFocusContext) => void
}

const FilterContext = createContext<FilterContextValue | null>(null)

function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? ({ ...fallback, ...JSON.parse(raw) } as T) : fallback
  } catch {
    return fallback
  }
}

export function FilterProvider({ children }: { children: React.ReactNode }) {
  const [prefs, setPrefs] = useState<Prefs>(() => loadJson<Prefs>(STORAGE_PREFS, DEFAULT_PREFS))
  const [page, setPage] = useState<NavPage>('overview')
  const [draftFilters, setDraftFilters] = useState<GlobalFilterState>(() => ({
    ...DEFAULT_FILTERS,
    range: prefs.defaultRange,
  }))
  const [appliedFilters, setAppliedFilters] = useState<GlobalFilterState>(() => ({
    ...DEFAULT_FILTERS,
    range: prefs.defaultRange,
  }))
  const [refreshTick, setRefreshTick] = useState(0)
  const [selectedCarrierForDetail, setSelectedCarrierForDetail] = useState<string | null>(null)
  const [toast, setToast] = useState('')
  const [aiOpen, setAiOpen] = useState(false)
  const [aiContext, setAiContext] = useState<AiFocusContext | null>(null)
  const [aiPendingPrompt, setAiPendingPrompt] = useState('')
  const [savedViews, setSavedViews] = useState<SavedView[]>(() => {
    try {
      const raw = localStorage.getItem(STORAGE_VIEWS)
      return raw ? (JSON.parse(raw) as SavedView[]) : []
    } catch {
      return []
    }
  })

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', prefs.theme)
    localStorage.setItem(STORAGE_PREFS, JSON.stringify(prefs))
  }, [prefs])

  useEffect(() => {
    localStorage.setItem(STORAGE_VIEWS, JSON.stringify(savedViews))
  }, [savedViews])

  useEffect(() => {
    if (!prefs.autoRefreshSec || prefs.autoRefreshSec <= 0) return
    const id = window.setInterval(() => setRefreshTick((n) => n + 1), prefs.autoRefreshSec * 1000)
    return () => window.clearInterval(id)
  }, [prefs.autoRefreshSec])

  const showToast = useCallback((msg: string) => {
    setToast(msg)
    window.setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 5000)
  }, [])

  const updateDraft = useCallback((patch: Partial<GlobalFilterState>) => {
    setDraftFilters((prev) => ({ ...prev, ...patch }))
  }, [])

  const applyFilters = useCallback((override?: Partial<GlobalFilterState>) => {
    setDraftFilters((prev) => {
      const next = override ? { ...prev, ...override } : prev
      setAppliedFilters(next)
      setRefreshTick((n) => n + 1)
      return next
    })
  }, [])

  const resetFilters = useCallback(() => {
    const clean = { ...DEFAULT_FILTERS, range: prefs.defaultRange }
    setDraftFilters(clean)
    setAppliedFilters(clean)
    setRefreshTick((n) => n + 1)
  }, [prefs.defaultRange])

  const triggerRefresh = useCallback(() => setRefreshTick((n) => n + 1), [])

  const saveCurrentView = useCallback(
    (name: string) => {
      const trimmed = name.trim()
      if (!trimmed) return
      const view: SavedView = {
        id: `view-${Date.now()}`,
        name: trimmed,
        page,
        filters: appliedFilters,
        createdAt: new Date().toISOString(),
      }
      setSavedViews((prev) => [view, ...prev].slice(0, 20))
      showToast(`Saved view "${trimmed}"`)
    },
    [appliedFilters, page, showToast]
  )

  const loadSavedView = useCallback(
    (view: SavedView) => {
      setPage(view.page)
      setDraftFilters(view.filters)
      setAppliedFilters(view.filters)
      setRefreshTick((n) => n + 1)
      showToast(`Loaded view "${view.name}"`)
    },
    [showToast]
  )

  const deleteSavedView = useCallback((id: string) => {
    setSavedViews((prev) => prev.filter((v) => v.id !== id))
  }, [])

  const updatePrefs = useCallback((patch: Partial<Prefs>) => {
    setPrefs((prev) => ({ ...prev, ...patch }))
  }, [])

  const drillToLogs = useCallback(
    (opts: { start?: string; end?: string; carrier?: string; errorCode?: string; q?: string }) => {
      const next: GlobalFilterState = {
        ...appliedFilters,
        range: opts.start && opts.end ? 'custom' : appliedFilters.range,
        customStart: opts.start ? opts.start.slice(0, 16) : appliedFilters.customStart,
        customEnd: opts.end ? opts.end.slice(0, 16) : appliedFilters.customEnd,
        carrier: opts.carrier ?? 'All',
        errorCode: opts.errorCode ?? 'All',
        logQuery: opts.q ?? '',
      }
      setDraftFilters(next)
      setAppliedFilters(next)
      setPage('logs')
      setRefreshTick((n) => n + 1)
    },
    [appliedFilters]
  )

  const drillToCarrier = useCallback((carrier: string) => {
    setSelectedCarrierForDetail(carrier)
    setPage('carriers')
  }, [])

  const clearAiPendingPrompt = useCallback(() => setAiPendingPrompt(''), [])

  const askAI = useCallback((prompt?: string, focus?: AiFocusContext) => {
    if (focus) setAiContext(focus)
    if (prompt) setAiPendingPrompt(prompt)
    setAiOpen(true)
  }, [])

  return (
    <FilterContext.Provider
      value={{
        page,
        setPage,
        draftFilters,
        appliedFilters,
        updateDraft,
        applyFilters,
        resetFilters,
        refreshTick,
        triggerRefresh,
        savedViews,
        saveCurrentView,
        loadSavedView,
        deleteSavedView,
        prefs,
        updatePrefs,
        drillToLogs,
        drillToCarrier,
        selectedCarrierForDetail,
        setSelectedCarrierForDetail,
        toast,
        showToast,
        aiOpen,
        setAiOpen,
        aiContext,
        setAiContext,
        aiPendingPrompt,
        clearAiPendingPrompt,
        askAI,
      }}
    >
      {children}
    </FilterContext.Provider>
  )
}

export function useFilters(): FilterContextValue {
  const ctx = useContext(FilterContext)
  if (!ctx) throw new Error('useFilters must be used inside FilterProvider')
  return ctx
}
