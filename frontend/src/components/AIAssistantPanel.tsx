import React, { useEffect, useMemo, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  Database,
  ExternalLink,
  FileText,
  Info,
  Maximize2,
  Minimize2,
  Network,
  RefreshCw,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  X,
} from 'lucide-react'
import { useFilters } from '../context/FilterContext'

type EvidenceItem = Record<string, unknown>
type SourceKind = 'all' | 'live' | 'graph' | 'doc' | 'notes'

interface ChatResponseMeta {
  evidence: EvidenceItem[]
  provenance: EvidenceItem[]
  limitations: string[]
}

interface ChatTurn {
  role: 'user' | 'assistant'
  content: string
  meta?: ChatResponseMeta
  latencyMs?: number
}

interface ChatbotHealth {
  status: string
  dependencies?: {
    litellm?: { configured: boolean; reachable: boolean; model: string; fallback_retrieval_only?: boolean }
    scc_api?: { configured: boolean; reachable: boolean; status?: string }
    neo4j?: { configured: boolean; transport: string }
  }
}

const STARTER_PROMPTS = [
  { tag: 'SIP & SOP', text: 'Giải thích 503_CONGESTION và quy trình SOP xử lý P1 cho VIETTEL' },
  { tag: 'Live NOC', text: 'Tóm tắt tình hình lưu lượng, lỗi SIP theo nhà mạng và sự cố đang mở hiện tại' },
  { tag: 'Shadow ML', text: 'Hệ thống Early Warning 1m/5m/15m, HST, AD2 và ADWIN đang hoạt động như thế nào?' },
  { tag: 'Campaigns & DQ', text: 'Kiểm tra tiến độ chiến dịch, đối soát dữ liệu và Redis DLQ hiện tại' },
]

function classifySource(item: EvidenceItem): { kind: 'live' | 'graph' | 'doc'; label: string; cls: string } {
  const src = String(item.source ?? item.source_uri ?? '')
  const ret = String(item.retrieval ?? '')
  if (src.startsWith('scc_live_api') || src.startsWith('/api/v1/') || ret.includes('live_metrics')) {
    return { kind: 'live', label: 'LIVE SQL', cls: 'green' }
  }
  if (src.startsWith('neo4j_') || ret.includes('graph') || ret.startsWith('get_')) {
    return { kind: 'graph', label: 'NEO4J GRAPH', cls: 'purple' }
  }
  return { kind: 'doc', label: 'DOC', cls: 'blue' }
}

function EvidenceDrawer({ meta }: { meta: ChatResponseMeta }) {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<SourceKind>('all')
  const [expandedRow, setExpandedRow] = useState<number | null>(null)

  const counts = useMemo(() => {
    let live = 0
    let graph = 0
    let doc = 0
    for (const ev of meta.evidence) {
      const k = classifySource(ev).kind
      if (k === 'live') live += 1
      else if (k === 'graph') graph += 1
      else doc += 1
    }
    return { all: meta.evidence.length, live, graph, doc, notes: meta.limitations.length }
  }, [meta])

  const filtered = useMemo(() => {
    return meta.evidence
      .map((item, idx) => ({ item, idx, meta: classifySource(item) }))
      .filter((entry) => tab === 'all' || entry.meta.kind === tab)
  }, [meta.evidence, tab])

  return (
    <div className="ai-sources-block">
      <button
        type="button"
        className="ai-sources-toggle"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
      >
        <span className="ai-sources-toggle-left">
          {open ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          <span>Sources ({counts.all})</span>
          <span className="ai-count-chip green">SQL {counts.live}</span>
          <span className="ai-count-chip purple">Graph {counts.graph}</span>
          <span className="ai-count-chip blue">Docs {counts.doc}</span>
        </span>
        <span className="muted" style={{ fontSize: 10.5 }}>
          {meta.provenance.length} provenance
        </span>
      </button>

      {open && (
        <div className="ai-sources-drawer">
          <div className="ai-sources-tabs">
            {([
              ['all', `All (${counts.all})`],
              ['live', `Live SQL (${counts.live})`],
              ['graph', `Neo4j (${counts.graph})`],
              ['doc', `Docs (${counts.doc})`],
              ['notes', `Notes (${counts.notes})`],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`ai-src-tab ${tab === key ? 'active' : ''}`}
                onClick={() => {
                  setTab(key)
                  setExpandedRow(null)
                }}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="ai-sources-scroll">
            {tab === 'notes' ? (
              meta.limitations.length === 0 ? (
                <div className="muted" style={{ padding: '8px 10px', fontSize: 11.5 }}>
                  No limitations or warnings recorded.
                </div>
              ) : (
                <div className="ai-notes-list">
                  {meta.limitations.map((note, idx) => (
                    <div key={idx} className="ai-note-row">
                      <Info size={12} style={{ flexShrink: 0, marginTop: 2 }} />
                      <span>{note}</span>
                    </div>
                  ))}
                </div>
              )
            ) : filtered.length === 0 ? (
              <div className="muted" style={{ padding: '8px 10px', fontSize: 11.5 }}>
                No sources in this category.
              </div>
            ) : (
              filtered.map(({ item, idx, meta: tag }) => {
                const isExp = expandedRow === idx
                const title = String(item.title ?? item.entity_id ?? `Evidence #${idx + 1}`)
                const uri = String(item.source_uri ?? item.source ?? item.chunk_id ?? 'unknown')
                const excerpt = String(item.excerpt ?? JSON.stringify(item.entity ?? item))
                const status = String((item.provenance as Record<string, unknown> | undefined)?.status ?? item.status ?? 'verified')
                return (
                  <div key={idx} className={`ai-acc-row ${isExp ? 'open' : ''}`}>
                    <button
                      type="button"
                      className="ai-acc-head"
                      onClick={() => setExpandedRow(isExp ? null : idx)}
                    >
                      <span className="ai-acc-index">[{String(idx + 1).padStart(2, '0')}]</span>
                      <span className="ai-acc-title" title={title}>{title}</span>
                      <span className={`ai-count-chip ${tag.cls}`}>{tag.label}</span>
                      {isExp ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                    </button>
                    {isExp && (
                      <div className="ai-acc-body">
                        <p className="ai-acc-excerpt">{excerpt}</p>
                        <div className="ai-acc-meta">
                          <span>URI: <code>{uri}</code></span>
                          {Boolean(item.chunk_id) && <span>Chunk: <code>{String(item.chunk_id)}</code></span>}
                          <span>Status: <code>{status}</code></span>
                        </div>
                      </div>
                    )}
                  </div>
                )
              })
            )}
          </div>
        </div>
      )}
    </div>
  )
}

interface KnowledgeStatus {
  syncing: boolean
  auto_sync_seconds: number
  documents: number
  chunks: number
  neo4j_entities: number | null
  last_synced_at: string | null
  last_trigger: string | null
  last_error: string | null
}

export function AIAssistantPanel() {
  const { page, appliedFilters, aiOpen, setAiOpen, aiContext, setAiContext, aiPendingPrompt, clearAiPendingPrompt, showToast } = useFilters()
  const [expanded, setExpanded] = useState(false)
  const [health, setHealth] = useState<ChatbotHealth | null>(null)
  const [kbStatus, setKbStatus] = useState<KnowledgeStatus | null>(null)
  const [syncingKb, setSyncingKb] = useState(false)
  const [messages, setMessages] = useState<ChatTurn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [stageLabel, setStageLabel] = useState('')
  const [error, setError] = useState('')
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    if (!aiOpen) return
    fetch('/api/chatbot/health')
      .then((r) => r.json())
      .then((d) => setHealth(d as ChatbotHealth))
      .catch(() => setHealth(null))
    fetch('/api/chatbot/knowledge/status')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => d && setKbStatus(d as KnowledgeStatus))
      .catch(() => setKbStatus(null))
  }, [aiOpen])

  const syncKnowledgeNow = async () => {
    if (syncingKb) return
    setSyncingKb(true)
    try {
      const res = await fetch('/api/chatbot/knowledge/reindex', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: 'manual_ai_panel' }),
      })
      const d = (await res.json()) as KnowledgeStatus
      setKbStatus(d)
      if (d.last_error) {
        showToast(`Knowledge sync error: ${d.last_error}`)
      } else {
        showToast(`Knowledge synced · ${d.documents} docs · ${d.chunks} chunks${d.neo4j_entities != null ? ` · ${d.neo4j_entities} Neo4j nodes` : ''}`)
      }
    } catch (e) {
      showToast(`Knowledge sync failed: ${e instanceof Error ? e.message : String(e)}`)
    } finally {
      setSyncingKb(false)
    }
  }

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages, busy])

  const stopGeneration = () => {
    abortRef.current?.abort()
    abortRef.current = null
    setBusy(false)
    setStageLabel('')
  }

  const copyAnswer = async (text: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedIdx(idx)
      window.setTimeout(() => setCopiedIdx((cur) => (cur === idx ? null : cur)), 1800)
    } catch {
      /* clipboard permission denied */
    }
  }

  const sendMessage = async (textOverride?: string) => {
    const question = (textOverride ?? input).trim()
    if (!question || busy) return
    const controller = new AbortController()
    abortRef.current = controller
    const t0 = performance.now()
    setBusy(true)
    setStageLabel('Retrieving Live SQL + Neo4j Graph + Runbooks…')
    setError('')
    setInput('')

    const historyPayload = messages.slice(-8).map((m) => ({ role: m.role, content: m.content }))
    const pageContext = {
      page,
      range: appliedFilters.range,
      carrier: aiContext?.carrier ?? appliedFilters.carrier,
      errorCode: aiContext?.errorCode ?? appliedFilters.errorCode,
      incidentId: aiContext?.incidentId,
      summary: aiContext?.summary,
    }

    const userTurn: ChatTurn = { role: 'user', content: question }
    const baseMessages = [...messages, userTurn]
    setMessages(baseMessages)

    try {
      const response = await fetch('/api/chatbot/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: question, history: historyPayload, pageContext }),
        signal: controller.signal,
      })
      if (!response.ok || !response.body) {
        const raw = await response.text()
        throw new Error(raw || `Chatbot HTTP ${response.status}`)
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = new Uint8Array(0)
      let answer = ''
      let meta: ChatResponseMeta = { evidence: [], provenance: [], limitations: [] }

      const appendBytes = (chunk: Uint8Array) => {
        const next = new Uint8Array(buffer.length + chunk.length)
        next.set(buffer)
        next.set(chunk, buffer.length)
        buffer = next
      }

      const drainFrames = () => {
        while (true) {
          let sep = -1
          for (let i = 0; i < buffer.length; i += 1) {
            if (buffer[i] === 10) {
              sep = i
              break
            }
          }
          if (sep < 0) return
          const len = Number(decoder.decode(buffer.slice(0, sep)))
          if (!Number.isSafeInteger(len) || len < 0) throw new Error('Invalid chatbot stream frame')
          const start = sep + 1
          if (buffer.length < start + len) return
          const payload = decoder.decode(buffer.slice(start, start + len))
          buffer = buffer.slice(start + len)
          if (buffer[0] === 10) buffer = buffer.slice(1)
          const frame = JSON.parse(payload) as {
            type: string
            content?: string
            evidence?: EvidenceItem[]
            provenance?: EvidenceItem[]
            limitations?: string[]
          }
          if (frame.type === 'meta') {
            meta = {
              evidence: frame.evidence ?? [],
              provenance: frame.provenance ?? [],
              limitations: frame.limitations ?? [],
            }
            setStageLabel(`Synthesizing answer from ${meta.evidence.length} grounded sources…`)
          }
          if (frame.type === 'delta') {
            answer += frame.content ?? ''
            setMessages([...baseMessages, { role: 'assistant', content: answer, meta }])
          }
        }
      }

      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        if (value) appendBytes(value)
        drainFrames()
      }
      drainFrames()
      const latencyMs = Math.round(performance.now() - t0)
      setMessages([...baseMessages, { role: 'assistant', content: answer || 'No response generated.', meta, latencyMs }])
    } catch (e) {
      if ((e as { name?: string })?.name === 'AbortError') {
        setError('Generation stopped by user.')
      } else {
        setError(e instanceof Error ? e.message : String(e))
      }
    } finally {
      abortRef.current = null
      setBusy(false)
      setStageLabel('')
    }
  }

  useEffect(() => {
    if (aiOpen && aiPendingPrompt && !busy) {
      const prompt = aiPendingPrompt
      clearAiPendingPrompt()
      void sendMessage(prompt)
    }
  }, [aiOpen, aiPendingPrompt])

  if (!aiOpen) return null

  const neo4jReady = Boolean(health?.dependencies?.neo4j?.configured)
  const neo4jTransport = health?.dependencies?.neo4j?.transport ?? 'none'
  const sccReady = Boolean(health?.dependencies?.scc_api?.reachable)
  const llmReady = Boolean(health?.dependencies?.litellm?.configured && health?.dependencies?.litellm?.reachable)

  return (
    <div className="ai-panel-backdrop" onClick={() => setAiOpen(false)}>
      <aside
        className={`ai-panel ${expanded ? 'expanded' : ''}`}
        onClick={(e) => e.stopPropagation()}
        aria-label="SCC GraphRAG AI Assistant"
      >
        <div className="ai-panel-head">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <div className="ai-avatar-badge"><Sparkles size={15} /></div>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <h3 style={{ margin: 0, fontSize: 14.5, fontWeight: 600 }}>SCC AI Assistant</h3>
                <span className="ai-readonly-tag">READ-ONLY</span>
              </div>
              <div className="muted" style={{ fontSize: 11 }}>
                Retrieval-First GraphRAG · Live SQL + Neo4j
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              className="btn sm"
              onClick={() => {
                stopGeneration()
                setMessages([])
                setError('')
              }}
              title="New conversation"
            >
              <RotateCcw size={13} />
            </button>
            <button
              className="btn sm"
              onClick={() => setExpanded((v) => !v)}
              title={expanded ? 'Compact side panel' : 'Expand investigation workspace'}
            >
              {expanded ? <Minimize2 size={13} /> : <Maximize2 size={13} />}
            </button>
            <button className="btn sm" onClick={() => setAiOpen(false)} title="Close">
              <X size={14} />
            </button>
          </div>
        </div>

        <div className="ai-status-strip">
          <span className={`pill ${neo4jReady ? 'purple' : 'gray'}`} title="Neo4j Knowledge Graph transport">
            <Network size={11} /> Neo4j: {neo4jReady ? neo4jTransport.toUpperCase() : 'OFF'}
          </span>
          <span className={`pill ${sccReady ? 'green' : 'amber'}`} title="Live read-only connection to FastAPI v2">
            <Database size={11} /> Live SCC: {sccReady ? 'ON' : 'OFF'}
          </span>
          <span className={`pill ${llmReady ? 'blue' : 'amber'}`} title="Configured LLM model">
            <Bot size={11} /> {llmReady ? `${health?.dependencies?.litellm?.model ?? 'ready'}` : 'Grounded Mode'}
          </span>
          <button
            type="button"
            className="pill gray"
            style={{ cursor: syncingKb ? 'wait' : 'pointer', marginLeft: 'auto', border: 'none' }}
            disabled={syncingKb}
            onClick={() => void syncKnowledgeNow()}
            title={
              kbStatus
                ? `Corpus: ${kbStatus.documents} docs · ${kbStatus.chunks} chunks · Auto-sync every ${kbStatus.auto_sync_seconds}s · Click to reindex docs & Neo4j now`
                : 'Reindex docs & sync Neo4j Knowledge Graph without restarting container'
            }
          >
            <RefreshCw size={10} /> {syncingKb ? 'Syncing…' : kbStatus ? `Sync Docs (${kbStatus.documents})` : 'Sync Docs'}
          </button>
          <a
            href="http://localhost:7474"
            target="_blank"
            rel="noreferrer"
            className="pill gray"
            style={{ textDecoration: 'none' }}
            title="Open Neo4j Browser to inspect Knowledge Graph"
          >
            Neo4j UI <ExternalLink size={10} />
          </a>
        </div>

        <div className="ai-context-bar">
          <span className="muted" style={{ fontSize: 11 }}>
            Scope: <b>{page}</b> · <code>{appliedFilters.range}</code>
            {(aiContext?.carrier || (appliedFilters.carrier !== 'All' && appliedFilters.carrier)) && (
              <> · <code>{aiContext?.carrier ?? appliedFilters.carrier}</code></>
            )}
            {(aiContext?.errorCode || (appliedFilters.errorCode !== 'All' && appliedFilters.errorCode)) && (
              <> · <code>{aiContext?.errorCode ?? appliedFilters.errorCode}</code></>
            )}
            {aiContext?.summary && <> · <b>{aiContext.summary}</b></>}
          </span>
          {aiContext && (
            <button className="btn sm" style={{ padding: '2px 6px', fontSize: 10 }} onClick={() => setAiContext(null)}>
              Clear
            </button>
          )}
        </div>

        <div className="ai-messages" ref={scrollRef}>
          {messages.length === 0 && (
            <div className="ai-welcome">
              <div className="ai-welcome-banner">
                <FileText size={15} className="c-blue" />
                <div>
                  <b>Evidence-First NOC &amp; Analytics Copilot</b>
                  <p className="muted" style={{ margin: '3px 0 0', fontSize: 12, lineHeight: 1.55 }}>
                    Mọi câu trả lời đều truy xuất đồng thời <b>Live PostgreSQL Telemetry</b>, <b>Neo4j Knowledge Graph</b> và <b>Runbook v2</b>. Không bịa số liệu, không tự gửi Telegram.
                  </p>
                </div>
              </div>
              <div className="ai-starter-list">
                {STARTER_PROMPTS.map((p) => (
                  <button key={p.text} className="ai-starter-btn" onClick={() => void sendMessage(p.text)}>
                    <span className="ai-starter-tag">{p.tag}</span>
                    <span>{p.text}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, idx) => (
            <div key={idx} className={`ai-turn ${m.role}`}>
              <div className="ai-turn-bubble">
                {m.role === 'user' ? (
                  <div className="ai-user-text">{m.content}</div>
                ) : (
                  <>
                    <div className="ai-assistant-top">
                      <span className="ai-assistant-label"><Sparkles size={11} /> SCC Assistant</span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        {m.latencyMs != null && (
                          <span className="muted" style={{ fontSize: 10.5 }}>{(m.latencyMs / 1000).toFixed(1)}s</span>
                        )}
                        <button
                          type="button"
                          className="ai-icon-action"
                          onClick={() => void copyAnswer(m.content, idx)}
                          title="Copy answer"
                        >
                          {copiedIdx === idx ? <><Check size={11} /> Copied</> : <><Copy size={11} /> Copy</>}
                        </button>
                      </div>
                    </div>

                    <div className="ai-markdown">
                      <ReactMarkdown
                        remarkPlugins={[remarkGfm]}
                        components={{
                          table: ({ children }) => (
                            <div className="ai-table-wrap">
                              <table className="ai-md-table">{children}</table>
                            </div>
                          ),
                          pre: ({ children }) => <pre className="ai-md-pre">{children}</pre>,
                        }}
                      >
                        {m.content}
                      </ReactMarkdown>
                    </div>

                    {m.meta && <EvidenceDrawer meta={m.meta} />}
                  </>
                )}
              </div>
            </div>
          ))}

          {busy && (
            <div className="ai-turn assistant">
              <div className="ai-loading-pill">
                <span className="ai-pulse-dot" />
                <span>{stageLabel || 'Investigating…'}</span>
              </div>
            </div>
          )}

          {error && <div className="alert-banner danger" style={{ margin: '4px 0' }}>{error}</div>}
        </div>

        <form
          className="ai-composer"
          onSubmit={(e) => {
            e.preventDefault()
            void sendMessage()
          }}
        >
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                void sendMessage()
              }
            }}
            placeholder="Hỏi về 503_CONGESTION, nhà mạng, sự cố, ML shadow, chiến dịch… (Enter để gửi)"
            disabled={busy}
          />
          {busy ? (
            <button type="button" className="btn sm danger-outline" onClick={stopGeneration} title="Stop generation">
              <Square size={12} /> Stop
            </button>
          ) : (
            <button type="submit" className="btn primary sm" disabled={!input.trim()}>
              <Send size={13} /> Send
            </button>
          )}
        </form>
      </aside>
    </div>
  )
}
