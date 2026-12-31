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

export default function AiAnalystPanel({
    adminToken,
    lang = 'en-IN',
    speakText,
    replayText,
    stopSpeaking,
    isSpeaking = false,
    speakingId = null,
    voiceTriggerRef,
}) {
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
    const handleSendRef = useRef(null)
    const endRef = useRef(null)

    useEffect(() => () => {
        try {
            recognitionRef.current?.stop()
        } catch {
            // ignore unmount stop errors
        }
    }, [])

    const stopVoice = useCallback(() => {
        try {
            recognitionRef.current?.stop()
        } catch {
            // ignore
        }
        setListening(false)
    }, [])

    const startVoice = useCallback(() => {
        const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition
        if (!SpeechRec) {
            const msg = 'Voice input is not supported in this browser.'
            setError(msg)
            speakText?.(msg, 'en', null, 'analyst-voice-err')
            return
        }
        setError('')
        try {
            stopSpeaking?.()
            recognitionRef.current?.abort()
        } catch {
            // ignore
        }
        try {
            const rec = new SpeechRec()
            rec.lang = lang || 'en-IN'
            rec.interimResults = true
            rec.maxAlternatives = 1
            rec.continuous = false
            let finalTranscript = ''

            rec.onstart = () => {
                setSubView('chat')
                setListening(true)
            }
            rec.onerror = (event) => {
                setListening(false)
                if (event?.error === 'not-allowed') {
                    const msg = 'Microphone permission denied. Please allow mic access.'
                    setError(msg)
                    speakText?.(msg, 'en', null, 'analyst-mic-err')
                }
            }
            rec.onresult = (event) => {
                let interim = ''
                for (let i = event.resultIndex; i < event.results.length; i += 1) {
                    const piece = event.results[i][0].transcript
                    if (event.results[i].isFinal) {
                        finalTranscript += `${piece} `
                    } else {
                        interim += piece
                    }
                }
                setInput((finalTranscript + interim).trim())
            }
            rec.onend = () => {
                setListening(false)
                const spoken = finalTranscript.trim()
                if (spoken && handleSendRef.current) {
                    handleSendRef.current(spoken)
                }
            }
            recognitionRef.current = rec
            rec.start()
        } catch {
            setListening(false)
            const msg = 'Could not start microphone. Please allow mic access.'
            setError(msg)
            speakText?.(msg, 'en', null, 'analyst-mic-err')
        }
    }, [lang, speakText, stopSpeaking])

    useEffect(() => {
        if (!voiceTriggerRef) return undefined
        voiceTriggerRef.current = () => {
            if (listening) stopVoice()
            else startVoice()
        }
        return () => {
            voiceTriggerRef.current = null
        }
    }, [voiceTriggerRef, listening, startVoice, stopVoice])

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

    const handleSend = useCallback(async (rawText) => {
        const text = String(rawText ?? input).trim()
        if (!text || busy) return
        stopSpeaking?.()
        setError('')
        setInput('')
        setSubView('chat')
        const tempId = `u-${Date.now()}`
        setMessages(prev => [...prev, { id: tempId, role: 'user', content: text, tool_trace: [] }])
        setBusy(true)
        try {
            const res = await sendAiChat({ message: text, conversation_id: convId }, adminToken)
            if (res.conversation_id) setConvId(res.conversation_id)
            const replyId = res.message?.id || `a-${Date.now()}`
            const replyText = res.reply || ''
            setMessages(prev => [
                ...prev,
                {
                    id: replyId,
                    role: 'assistant',
                    content: replyText,
                    tool_trace: res.tool_trace || [],
                    status: res.status,
                },
            ])
            speakText?.(replyText, lang, null, replyId)
            loadConversations()
            loadRules()
            loadProposals()
        } catch (err) {
            setMessages(prev => prev.filter(m => m.id !== tempId))
            setInput(text)
            const errMsg = err?.message || 'Could not reach AI Analyst.'
            setError(errMsg)
            speakText?.(errMsg, 'en', null, 'analyst-chat-err')
        } finally {
            setBusy(false)
        }
    }, [input, busy, stopSpeaking, convId, adminToken, speakText, lang, loadConversations, loadRules, loadProposals])

    useEffect(() => {
        handleSendRef.current = handleSend
    }, [handleSend])

    const openConversation = async (id) => {
        stopSpeaking?.()
        setError('')
        setBusy(true)
        try {
            const data = await getAiConversationDetail(id, adminToken)
            setConvId(id)
            setMessages(data.messages || [])
            setSubView('chat')
            if (data.conversation?.title) {
                speakText?.(`Opened chat: ${data.conversation.title}`, lang, null, `conv-${id}`)
            }
        } catch (err) {
            const errMsg = err?.message || 'Failed to load chat.'
            setError(errMsg)
            speakText?.(errMsg, 'en', null, 'analyst-conv-err')
        } finally {
            setBusy(false)
        }
    }

    const handleNewChat = () => {
        stopSpeaking?.()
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
            speakText?.('Conversation deleted.', 'en', null, `conv-del-${id}`)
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
            speakText?.(`Saved rule to memory: ${text}`, lang, null, 'analyst-rule-add')
        } catch (err) {
            const errMsg = err?.message || 'Could not save rule.'
            setError(errMsg)
            speakText?.(errMsg, 'en', null, 'analyst-rule-err')
        }
    }

    const handleDeleteRule = async (id) => {
        try {
            await deleteAiRule(id, adminToken)
            loadRules()
            loadStatus()
            speakText?.('Rule removed from memory.', 'en', null, `rule-del-${id}`)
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
                    <AiProposalsView
                        proposals={proposals}
                        adminToken={adminToken}
                        onRefresh={loadProposals}
                        lang={lang}
                        speakText={speakText}
                        replayText={replayText}
                        isSpeaking={isSpeaking}
                        speakingId={speakingId}
                    />
                )}

                {subView === 'security' && (
                    <AiSecurityView
                        adminToken={adminToken}
                        lang={lang}
                        speakText={speakText}
                        replayText={replayText}
                        isSpeaking={isSpeaking}
                        speakingId={speakingId}
                    />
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
                                    <span style={{ fontSize: 12, color: '#f1f5f9', flex: 1 }}>{r.rule_text}</span>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                                        <button
                                            type="button"
                                            className={`jarvis-speak-btn ${isSpeaking && speakingId === `rule-${r.id}` ? 'active' : ''}`}
                                            onClick={() => replayText?.(r.rule_text, lang, `rule-${r.id}`)}
                                            title={isSpeaking && speakingId === `rule-${r.id}` ? 'Stop reading' : 'Read rule aloud'}
                                            aria-label={isSpeaking && speakingId === `rule-${r.id}` ? 'Stop reading rule' : 'Read rule aloud'}
                                        >
                                            {isSpeaking && speakingId === `rule-${r.id}` ? '⏹' : '🔊'}
                                        </button>
                                        <button type="button" className="jarvis-chip-btn" onClick={() => handleDeleteRule(r.id)}>×</button>
                                    </div>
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
                                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                                            {m.tool_trace?.length > 0 && (
                                                <span style={{ fontSize: 10, color: '#6ee7b7' }}>
                                                    {m.tool_trace.length} DB {m.tool_trace.length === 1 ? 'query' : 'queries'}
                                                </span>
                                            )}
                                            <button
                                                type="button"
                                                className={`jarvis-speak-btn ${isSpeaking && speakingId === m.id ? 'active' : ''}`}
                                                onClick={() => replayText?.(m.content, lang, m.id)}
                                                title={isSpeaking && speakingId === m.id ? 'Stop reading' : 'Read aloud'}
                                                aria-label={isSpeaking && speakingId === m.id ? 'Stop reading reply' : 'Read reply aloud'}
                                            >
                                                {isSpeaking && speakingId === m.id ? '⏹' : '🔊'}
                                            </button>
                                        </span>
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
