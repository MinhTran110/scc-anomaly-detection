import React, { useEffect, useRef, useState } from 'react'
import {
  Bot,
  Database,
  ExternalLink,
  Maximize2,
  Minimize2,
  Network,
  RotateCcw,
  Send,
  Sparkles,
  X,
} from 'lucide-react'
import { useFilters } from '../context/FilterContext'

type EvidenceItem = Record<string, unknown>

interface ChatResponseMeta {
  evidence: EvidenceItem[]
  provenance: EvidenceItem[]
  limitations: string[]
}

interface ChatTurn {
  role: 'user' | 'assistant'
  content: string
  meta?: ChatResponseMeta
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
  'Giải thích 503_CONGESTION và quy trình SOP xử lý P1 cho VIETTEL',
  'Tóm tắt tình hình lưu lượng, lỗi SIP và các sự cố đang mở hiện tại',
  'Luồng Redis Stream → Stream Worker → Shadow ML (1m/5m/15m, HST, ADWIN) hoạt động thế nào?',
  'Sự khác nhau giữa 429_TOO_MANY_REQUESTS và 408_REQUEST_TIMEOUT là gì?',
]

function renderFormattedText(text: string): React.ReactNode {
  const lines = text.split('\n')
  return lines.map((raw, i) => {
    const line = raw.trimEnd()
    if (!line.trim()) return <div key={i} style={{ height: 6 }} />
    if (line.startsWith('### ')) {
      return <h4 key={i} className="ai-md-h4">{line.slice(4)}</h4>
    }
    if (line.startsWith('## ')) {
      return <h3 key={i} className="ai-md-h3">{line.slice(3)}</h3>
    }
    if (line.startsWith('> ')) {
      return <blockquote key={i} className="ai-md-quote">{renderInline(line.slice(2))}</blockquote>
    }
    if (line.startsWith('- ') || line.startsWith('* ')) {
      return <div key={i} className="ai-md-li">• {renderInline(line.slice(2))}</div>
    }
    return <p key={i} className="ai-md-p">{renderInline(line)}</p>
  })
}

function renderInline(line: string): React.ReactNode {
  const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g)
  return parts.map((part, idx) => {
    if (part.startsWith('**') && part.endsWith('**')) return <strong key={idx}>{part.slice(2, -2)}</strong>
    if (part.startsWith('`') && part.endsWith('`')) return <code key={idx}>{part.slice(1, -1)}</code>
    if (part.startsWith('*') && part.endsWith('*')) return <em key={idx}>{part.slice(1, -1)}</em>
    return <React.Fragment key={idx}>{part}</React.Fragment>
  })
}

function sourceTag(item: EvidenceItem): { label: string; cls: string } {
  const src = String(item.source ?? item.source_uri ?? '')
  if (src.startsWith('scc_live_api') || src.startsWith('/api/v1/')) return { label: 'LIVE SQL', cls: 'green' }
  if (src.startsWith('neo4j_') || String(item.retrieval ?? '').includes('graph') || String(item.retrieval ?? '').startsWith('get_')) {
    return { label: 'NEO4J GRAPH', cls: 'purple' }
  }
  return { label: 'KNOWLEDGE DOC', cls: 'blue' }
}

export function AIAssistantPanel() {
  const { page, appliedFilters, aiOpen, setAiOpen, aiContext, setAiContext, aiPendingPrompt, clearAiPendingPrompt } = useFilters()
  const [expanded, setExpanded] = useState(false)
  const [health, setHealth] = useState<ChatbotHealth | null>(null)
  const [messages, setMessages] = useState<ChatTurn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [openEvidenceIdx, setOpenEvidenceIdx] = useState<number | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!aiOpen) return
    fetch('/api/chatbot/health')
      .then((r) => r.json())
      .then((d) => setHealth(d as ChatbotHealth))
      .catch(() => setHealth(null))
  }, [aiOpen])

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages, busy])

  const sendMessage = async (textOverride?: string) => {
    const question = (textOverride ?? input).trim()
    if (!question || busy) return
    setBusy(true)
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
      const finalTurn: ChatTurn = { role: 'assistant', content: answer || 'No response generated.', meta }
      setMessages([...baseMessages, finalTurn])
      setOpenEvidenceIdx(baseMessages.length)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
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
              <h3 style={{ margin: 0, fontSize: 15 }}>SCC AI Assistant</h3>
              <div className="muted" style={{ fontSize: 11 }}>
                Read-Only · Retrieval-First GraphRAG + Live SQL Telemetry
              </div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              className="btn sm"
              onClick={() => { setMessages([]); setError(''); setOpenEvidenceIdx(null) }}
              title="New conversation"
            >
              <RotateCcw size={13} />
            </button>
            <button
              className="btn sm"
              onClick={() => setExpanded((v) => !v)}
              title={expanded ? 'Compact side panel' : 'Expand workspace'}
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
          <span className={`pill ${llmReady ? 'blue' : 'amber'}`} title="LiteLLM reasoning status">
            <Bot size={11} /> {llmReady ? `LLM: ${health?.dependencies?.litellm?.model ?? 'ready'}` : 'Grounded Mode'}
          </span>
          <a
            href="http://localhost:7474"
            target="_blank"
            rel="noreferrer"
            className="pill gray"
            style={{ textDecoration: 'none', marginLeft: 'auto' }}
            title="Open Neo4j Browser to inspect Knowledge Graph"
          >
            Neo4j UI <ExternalLink size={10} />
          </a>
        </div>

        <div className="ai-context-bar">
          <span className="muted" style={{ fontSize: 11 }}>
            Context: <b>{page}</b> · Range <code>{appliedFilters.range}</code>
            {(aiContext?.carrier || (appliedFilters.carrier !== 'All' && appliedFilters.carrier)) && (
              <> · Carrier <code>{aiContext?.carrier ?? appliedFilters.carrier}</code></>
            )}
            {(aiContext?.errorCode || (appliedFilters.errorCode !== 'All' && appliedFilters.errorCode)) && (
              <> · Error <code>{aiContext?.errorCode ?? appliedFilters.errorCode}</code></>
            )}
            {aiContext?.summary && <> · <b>{aiContext.summary}</b></>}
          </span>
          {aiContext && (
            <button className="btn sm" style={{ padding: '2px 6px', fontSize: 10 }} onClick={() => setAiContext(null)}>
              Clear Focus
            </button>
          )}
        </div>

        <div className="ai-messages" ref={scrollRef}>
          {messages.length === 0 && (
            <div className="ai-welcome">
              <p className="muted" style={{ fontSize: 12.5, marginTop: 0 }}>
                Hỏi về mã lỗi SIP, hiệu suất nhà mạng, sự cố đang mở, SOP xử lý P1/P2 hoặc kiến trúc pipeline. Mọi câu trả lời đều truy xuất <b>Live SQL + Neo4j Graph + Runbook</b> trước khi tổng hợp.
              </p>
              <div className="ai-starter-list">
                {STARTER_PROMPTS.map((p) => (
                  <button key={p} className="ai-starter-btn" onClick={() => void sendMessage(p)}>
                    <span>{p}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m, idx) => (
            <div key={idx} className={`ai-turn ${m.role}`}>
              <div className="ai-turn-bubble">
                {m.role === 'user' ? (
                  <div>{m.content}</div>
                ) : (
                  <>
                    <div className="ai-md">{renderFormattedText(m.content)}</div>
                    {m.meta && (
                      <div className="ai-meta-footer">
                        <button
                          className="btn sm"
                          onClick={() => setOpenEvidenceIdx(openEvidenceIdx === idx ? null : idx)}
                        >
                          Evidence ({m.meta.evidence.length}) · Provenance ({m.meta.provenance.length})
                          {openEvidenceIdx === idx ? ' ▲' : ' ▼'}
                        </button>
                        {m.meta.limitations.length > 0 && (
                          <span className="muted" style={{ fontSize: 10.5 }}>
                            {m.meta.limitations.length} note(s)
                          </span>
                        )}
                      </div>
                    )}
                    {m.meta && openEvidenceIdx === idx && (
                      <div className="ai-evidence-list">
                        {m.meta.evidence.map((ev, eIdx) => {
                          const tag = sourceTag(ev)
                          return (
                            <div key={eIdx} className="ai-evidence-card">
                              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 4 }}>
                                <b style={{ fontSize: 11.5 }}>{String(ev.title ?? ev.entity_id ?? `Evidence #${eIdx + 1}`)}</b>
                                <span className={`pill ${tag.cls}`} style={{ fontSize: 10, padding: '1px 6px' }}>{tag.label}</span>
                              </div>
                              <div className="muted" style={{ fontSize: 11.5, lineHeight: 1.45 }}>
                                {String(ev.excerpt ?? JSON.stringify(ev.entity ?? ev)).slice(0, 320)}
                              </div>
                              <div className="muted" style={{ fontSize: 10, marginTop: 4 }}>
                                Source: <code>{String(ev.source_uri ?? ev.source ?? ev.chunk_id ?? 'unknown')}</code>
                              </div>
                            </div>
                          )
                        })}
                        {m.meta.limitations.length > 0 && (
                          <div className="muted" style={{ fontSize: 10.5, paddingTop: 4 }}>
                            Limitations: {m.meta.limitations.join(', ')}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          ))}

          {busy && (
            <div className="ai-turn assistant">
              <div className="ai-turn-bubble muted" style={{ fontSize: 12 }}>
                Retrieving Live SCC metrics, Neo4j Knowledge Graph &amp; approved runbooks…
              </div>
            </div>
          )}

          {error && <div className="alert-banner danger" style={{ margin: '8px 0' }}>{error}</div>}
        </div>

        <form
          className="ai-composer"
          onSubmit={(e) => {
            e.preventDefault()
            void sendMessage()
          }}
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Hỏi về 503_CONGESTION, VIETTEL, sự cố đang mở, SOP…"
            disabled={busy}
          />
          <button type="submit" className="btn primary sm" disabled={busy || !input.trim()}>
            <Send size={13} /> Send
          </button>
        </form>
      </aside>
    </div>
  )
}
