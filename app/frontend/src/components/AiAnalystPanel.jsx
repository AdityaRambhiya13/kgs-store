import { useState, useEffect, useRef, useCallback } from 'react'
import {
    getAiStatus,
    sendAiChat,
    getAiConversations,
    getAiConversationDetail,
    deleteAiConversation,
    getAiRules,
    addAiRule,
    deleteAiRule,
    getAiProposals,
} from '../api'
import { AiProposalsView, AiSecurityView } from './AiProposalsView'

const STARTER_PROMPTS = [
    "Today vs yesterday sales",
    "Run a security & fraud audit",
    "How can we increase traffic? Check papers & gaps",
    "Pending UPI orders",
    "Out of stock items",
]

export default function AiAnalystPanel({ adminToken, lang = 'en-IN' }) {
    const [status, setStatus] = useState(null)
    const [subView, setSubView] = useState('chat') // 'chat' | 'proposals' | 'security' | 'chats' | 'rules'
    const [convId, setConvId] = useState(null)
    const [conversations, setConversations] = useState([])
    const [proposals, setProposals] = useState([])
    const [messages, setMessages] = useState([])
    const [rules, setRules] = useState([])
    const [input, setInput] = useState('')
    const [ruleInput, setRuleInput] = useState('')
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const [listening, setListening] = useState(false)
    const recognitionRef = useRef(null)
    const endRef = useRef(null)

    useEffect(() => () => {
        try {
            recognitionRef.current?.stop()
        } catch {
            // ignore unmount stop errors
        }
    }, [])

    const stopVoice = () => {
        try {
            recognitionRef.current?.stop()
        } catch {
            // ignore
        }
        setListening(false)
    }

    const startVoice = () => {
        const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition
        if (!SpeechRec) {
            setError('Voice input is not supported in this browser.')
            return
        }
        setError('')
        try {
            const rec = new SpeechRec()
            rec.lang = lang || 'en-IN'
            rec.interimResults = true
            rec.maxAlternatives = 1
            rec.onstart = () => setListening(true)
            rec.onend = () => setListening(false)
            rec.onerror = () => setListening(false)
            rec.onresult = (event) => {
                let transcript = ''
                for (let i = 0; i < event.results.length; i += 1) {
                    transcript += event.results[i][0].transcript
                }
                setInput(transcript.trim())
            }
            recognitionRef.current = rec
            rec.start()
        } catch {
            setListening(false)
            setError('Could not start microphone. Please allow mic access.')
        }
    }

    const loadStatus = useCallback(async () => {
        try {
            const s = await getAiStatus(adminToken)
            setStatus(s)
        } catch {
            // Keep UI usable even if status probe fails
        }
    }, [adminToken])

    const loadConversations = useCallback(async () => {
        try {
            const list = await getAiConversations(adminToken, 25)
            setConversations(Array.isArray(list) ? list : [])
        } catch {
            setConversations([])
        }
    }, [adminToken])

    const loadRules = useCallback(async () => {
        try {
            const list = await getAiRules(adminToken)
            setRules(Array.isArray(list) ? list : [])
        } catch {
            setRules([])
        }
    }, [adminToken])

    const loadProposals = useCallback(async () => {
        try {
            const list = await getAiProposals(adminToken)
            setProposals(Array.isArray(list) ? list : [])
        } catch {
            setProposals([])
        }
    }, [adminToken])

    useEffect(() => {
        loadStatus()
        loadConversations()
        loadRules()
        loadProposals()
    }, [loadStatus, loadConversations, loadRules, loadProposals])

    useEffect(() => {
        endRef.current?.scrollIntoView({ behavior: 'smooth' })
    }, [messages, busy])

    const handleSend = async (rawText) => {
        const text = String(rawText ?? input).trim()
        if (!text || busy) return
        setError('')
        setInput('')
        setSubView('chat')
        const tempId = `u-${Date.now()}`
        setMessages(prev => [...prev, { id: tempId, role: 'user', content: text, tool_trace: [] }])
        setBusy(true)
        try {
            const res = await sendAiChat({ message: text, conversation_id: convId }, adminToken)
            if (res.conversation_id) setConvId(res.conversation_id)
            setMessages(prev => [
                ...prev,
                {
                    id: res.message?.id || `a-${Date.now()}`,
                    role: 'assistant',
                    content: res.reply || '',
                    tool_trace: res.tool_trace || [],
                    status: res.status,
                },
            ])
            loadConversations()
            loadRules()
            loadProposals()
        } catch (err) {
            setMessages(prev => prev.filter(m => m.id !== tempId))
            setInput(text)
            setError(err?.message || 'Could not reach AI Analyst.')
        } finally {
            setBusy(false)
        }
    }

    const openConversation = async (id) => {
        setError('')
        setBusy(true)
        try {
            const data = await getAiConversationDetail(id, adminToken)
            setConvId(id)
            setMessages(data.messages || [])
            setSubView('chat')
        } catch (err) {
            setError(err?.message || 'Failed to load chat.')
        } finally {
            setBusy(false)
        }
    }

    const handleNewChat = () => {
        setConvId(null)
        setMessages([])
        setError('')
        setSubView('chat')
    }

    const handleDeleteConv = async (id, e) => {
        e.stopPropagation()
        try {
            await deleteAiConversation(id, adminToken)
            if (convId === id) handleNewChat()
            loadConversations()
        } catch {
            // ignore
        }
    }

    const handleAddRule = async (e) => {
        e.preventDefault()
        const text = ruleInput.trim()
        if (!text) return
        try {
            await addAiRule(text, adminToken)
            setRuleInput('')
            loadRules()
            loadStatus()
        } catch (err) {
            setError(err?.message || 'Could not save rule.')
        }
    }

    const handleDeleteRule = async (id) => {
        try {
            await deleteAiRule(id, adminToken)
            loadRules()
            loadStatus()
        } catch {
            // ignore
        }
    }

    return (
        <div style={{ display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 }}>
            {/* Sub-navigation strip */}
            <div className="jarvis-modebar" style={{ justifyContent: 'space-between', gap: 4, flexWrap: 'wrap' }}>
                <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                    <button
                        type="button"
                        className={`jarvis-chip-btn ${subView === 'chat' ? 'active' : ''}`}
                        onClick={() => setSubView('chat')}
                    >
                        Chat
                    </button>
                    <button
                        type="button"
                        className={`jarvis-chip-btn ${subView === 'proposals' ? 'active' : ''}`}
                        onClick={() => { loadProposals(); setSubView('proposals') }}
                    >
                        Actions ({proposals.filter(p => p.status === 'pending').length})
                    </button>
                    <button
                        type="button"
                        className={`jarvis-chip-btn ${subView === 'security' ? 'active' : ''}`}
                        onClick={() => setSubView('security')}
                    >
                        Security
                    </button>
                    <button
                        type="button"
                        className={`jarvis-chip-btn ${subView === 'chats' ? 'active' : ''}`}
                        onClick={() => { loadConversations(); setSubView('chats') }}
                    >
                        Saved ({conversations.length})
                    </button>
                    <button
                        type="button"
                        className={`jarvis-chip-btn ${subView === 'rules' ? 'active' : ''}`}
                        onClick={() => { loadRules(); setSubView('rules') }}
                    >
                        Memory ({rules.length})
                    </button>
                </div>
                <button type="button" className="jarvis-chip-btn" onClick={handleNewChat}>
                    + New
                </button>
            </div>

            <div className="jarvis-body" style={{ flex: 1, minHeight: 0 }}>
                {status && !status.configured && (
                    <div className="jarvis-msg bot needs_confirm" style={{ fontSize: 12 }}>
                        <strong>Setup needed:</strong> Add <code>GEMINI_API_KEY</code> in Railway → Variables
                        (create a free key at <strong>aistudio.google.com/apikey</strong> using your existing KGS Google Cloud project).
                    </div>
                )}

                {subView === 'proposals' && (
                    <AiProposalsView proposals={proposals} adminToken={adminToken} onRefresh={loadProposals} />
                )}

                {subView === 'security' && (
                    <AiSecurityView adminToken={adminToken} />
                )}

                {subView === 'chats' && (
                    conversations.length === 0 ? (
                        <div style={{ fontSize: 12, color: '#94a3b8', padding: 12, textAlign: 'center' }}>
                            No saved analyst conversations yet.
                        </div>
                    ) : (
                        conversations.map(c => (
                            <div
                                key={c.id}
                                className="jarvis-history-card"
                                style={{ cursor: 'pointer', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}
                                onClick={() => openConversation(c.id)}
                            >
                                <div style={{ minWidth: 0 }}>
                                    <div style={{ fontSize: 12, fontWeight: 700, color: '#f8fafc', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                        {c.title}
                                    </div>
                                    <div style={{ fontSize: 10.5, color: '#94a3b8' }}>{c.message_count || 0} msgs</div>
                                </div>
                                <button
                                    type="button"
                                    className="jarvis-chip-btn"
                                    onClick={(e) => handleDeleteConv(c.id, e)}
                                    title="Delete chat"
                                >
                                    ×
                                </button>
                            </div>
                        ))
                    )
                )}

                {subView === 'rules' && (
                    <>
                        <div style={{ fontSize: 11.5, color: '#cbd5e1', marginBottom: 6 }}>
                            Durable notes & rules the AI remembers in every chat:
                        </div>
                        <form onSubmit={handleAddRule} style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
                            <input
                                type="text"
                                className="jarvis-input"
                                style={{ flex: 1, fontSize: 12 }}
                                placeholder="e.g. Ramesh is a wholesale buyer..."
                                value={ruleInput}
                                onChange={e => setRuleInput(e.target.value)}
                            />
                            <button type="submit" className="jarvis-send-btn" disabled={!ruleInput.trim()}>
                                Save
                            </button>
                        </form>
                        {rules.length === 0 ? (
                            <div style={{ fontSize: 12, color: '#94a3b8', padding: 12, textAlign: 'center' }}>
                                No rules saved yet. Add one above or tell the AI &ldquo;Remember that…&rdquo;.
                            </div>
                        ) : (
                            rules.map(r => (
                                <div key={r.id} className="jarvis-history-card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                                    <span style={{ fontSize: 12, color: '#f1f5f9' }}>{r.rule_text}</span>
                                    <button type="button" className="jarvis-chip-btn" onClick={() => handleDeleteRule(r.id)}>×</button>
                                </div>
                            ))
                        )}
                    </>
                )}

                {subView === 'chat' && (
                    <>
                        {messages.length === 0 && (
                            <div className="jarvis-msg bot info">
                                <div className="jarvis-msg-meta"><span>AI ANALYST • LIVE DB TOOLS</span></div>
                                Ask anything about sales, orders, customers, stock, WhatsApp alerts, or audit logs in English, Hinglish, Hindi, or Marathi. Every number comes directly from Postgres.
                                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
                                    {STARTER_PROMPTS.map(p => (
                                        <button
                                            key={p}
                                            type="button"
                                            className="jarvis-chip-btn"
                                            style={{ fontSize: 11 }}
                                            onClick={() => handleSend(p)}
                                        >
                                            {p}
                                        </button>
                                    ))}
                                </div>
                            </div>
                        )}

                        {messages.map(m => (
                            <div key={m.id} className={`jarvis-msg ${m.role === 'user' ? 'user' : 'bot info'}`}>
                                {m.role !== 'user' && (
                                    <div className="jarvis-msg-meta">
                                        <span>🧠 ANALYST</span>
                                        {m.tool_trace?.length > 0 && (
                                            <span style={{ fontSize: 10, color: '#6ee7b7' }}>
                                                {m.tool_trace.length} DB {m.tool_trace.length === 1 ? 'query' : 'queries'}
                                            </span>
                                        )}
                                    </div>
                                )}
                                <div style={{ whiteSpace: 'pre-wrap' }}>{m.content}</div>
                                {m.tool_trace?.length > 0 && (
                                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                                        {m.tool_trace.map((t, idx) => (
                                            <span
                                                key={`${m.id}-t-${idx}`}
                                                style={{
                                                    fontSize: 9.5,
                                                    padding: '2px 6px',
                                                    borderRadius: 999,
                                                    background: t.ok ? 'rgba(16,185,129,0.16)' : 'rgba(244,63,94,0.18)',
                                                    color: t.ok ? '#6ee7b7' : '#fda4af',
                                                    border: `1px solid ${t.ok ? 'rgba(16,185,129,0.35)' : 'rgba(244,63,94,0.35)'}`,
                                                }}
                                            >
                                                {t.tool}
                                            </span>
                                        ))}
                                    </div>
                                )}
                            </div>
                        ))}

                        {busy && (
                            <div className="jarvis-msg bot info" style={{ fontSize: 12, color: '#93c5fd' }}>
                                Checking live store records…
                            </div>
                        )}

                        {error && (
                            <div className="jarvis-msg bot needs_confirm" style={{ fontSize: 12 }}>
                                {error}
                            </div>
                        )}
                        <div ref={endRef} />
                    </>
                )}
            </div>

            {subView === 'chat' && (
                <form
                    className="jarvis-composer"
                    onSubmit={(e) => {
                        e.preventDefault()
                        stopVoice()
                        handleSend(input)
                    }}
                >
                    <button
                        type="button"
                        className={`jarvis-mic-btn ${listening ? 'active' : ''}`}
                        onClick={() => (listening ? stopVoice() : startVoice())}
                        title={listening ? 'Stop listening' : `Speak (${lang === 'hi-IN' ? 'Hindi' : 'English / Hinglish'})`}
                        aria-label={listening ? 'Stop voice input' : 'Start voice input'}
                    >
                        {listening ? '⏹' : '🎙'}
                    </button>
                    <input
                        type="text"
                        className="jarvis-input"
                        placeholder={listening ? 'Listening…' : 'Ask about orders, sales, customers, logs…'}
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        disabled={busy}
                    />
                    <button type="submit" className="jarvis-send-btn" disabled={busy || !input.trim()}>
                        {busy ? '…' : 'Ask'}
                    </button>
                </form>
            )}
        </div>
    )
}
