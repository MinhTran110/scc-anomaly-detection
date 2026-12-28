import type { GlobalFilterState, TimezonePref } from './types'

const SESSION_KEY_API = 'scc_session_api_key'
const SESSION_KEY_ROLE = 'scc_session_role'

export function getOperatorSession(): { apiKey: string; role: string } {
  try {
    return {
      apiKey: sessionStorage.getItem(SESSION_KEY_API) ?? '',
      role: sessionStorage.getItem(SESSION_KEY_ROLE) ?? 'NOC_OPERATOR',
    }
  } catch {
    return { apiKey: '', role: 'NOC_OPERATOR' }
  }
}

export function setOperatorSession(apiKey: string, role: string): void {
  try {
    if (apiKey.trim()) {
      sessionStorage.setItem(SESSION_KEY_API, apiKey.trim())
      sessionStorage.setItem(SESSION_KEY_ROLE, role)
    } else {
      sessionStorage.removeItem(SESSION_KEY_API)
      sessionStorage.removeItem(SESSION_KEY_ROLE)
    }
  } catch {
    // ignore storage errors
  }
}

export async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const sess = getOperatorSession()
  const headers = new Headers(init?.headers ?? {})
  if (sess.apiKey) {
    headers.set('X-SCC-API-Key', sess.apiKey)
    headers.set('X-SCC-Role', sess.role)
  }
  const res = await fetch(url, { ...init, headers })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status} ${res.statusText}: ${text}`)
  }
  const payload = await res.json()
  return payload.data as T
}

export function buildFilterParams(
  filters: GlobalFilterState,
  extras?: Record<string, string | number | undefined | null>
): string {
  const params = new URLSearchParams()
  if (filters.range === 'custom' && filters.customStart && filters.customEnd) {
    params.set('range', 'all')
    params.set('start', toUtcIso(filters.customStart))
    params.set('end', toUtcIso(filters.customEnd))
  } else {
    params.set('range', filters.range === 'custom' ? '24h' : filters.range)
  }
  if (filters.carrier && filters.carrier !== 'All') params.set('carrier', filters.carrier)
  if (filters.errorCode && filters.errorCode !== 'All') params.set('error_code', filters.errorCode)
  if (extras) {
    for (const [k, v] of Object.entries(extras)) {
      if (v !== undefined && v !== null && v !== '' && v !== 'All') {
        params.set(k, String(v))
      }
    }
  }
  return params.toString()
}

export function toUtcIso(input: string): string {
  if (!input) return ''
  if (input.endsWith('Z') || input.includes('+')) return input
  return input.length === 16 ? `${input}:00Z` : `${input}Z`
}

export function formatTimestamp(iso: string | null | undefined, tz: TimezonePref = 'UTC'): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  if (tz === 'UTC') {
    return `${d.toISOString().replace('T', ' ').slice(0, 19)} UTC`
  }
  const formatted = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(d)
  return `${formatted} ICT`
}

export function formatShortTime(iso: string | null | undefined, tz: TimezonePref = 'UTC'): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  if (tz === 'UTC') {
    return d.toISOString().slice(5, 16).replace('T', ' ')
  }
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Ho_Chi_Minh',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(d)
}
