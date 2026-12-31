import { useState, useEffect, useRef, useCallback } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
    sendJarvisCommand,
    applyJarvisBatch,
    undoJarvisAction,
    getJarvisHistory,
} from '../api'
import AiAnalystPanel from './AiAnalystPanel'
import { speakSequence, stopSpeech } from '../utils/speech'
import './JarvisSuperBot.css'

const GRACE_SECONDS = 12

const QUICK_PROMPTS = [
    'Land me to displayer tab',
    'Only chocolates category',
    'List all Amul butter',
    "Today's sales",
]

function fmtVal(field, val) {
    if (field === 'price' || field === 'mrp') {
        const n = Number(val)
        return Number.isInteger(n) ? `₹${n}` : `₹${n.toFixed(2)}`
    }
    if (field === 'in_stock') return val ? 'In Stock' : 'Out of Stock'
    if (field === 'is_visible') return val ? 'Visible' : 'Hidden'
    if (field === 'is_newly_launched') return val ? 'New' : 'Standard'
    return String(val)
}

function playChime(type = 'listen') {
    try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext
        if (!AudioCtx) return
        const ctx = new AudioCtx()
        const osc = ctx.createOscillator()
        const gain = ctx.createGain()
        osc.connect(gain)
        gain.connect(ctx.destination)
        gain.gain.setValueAtTime(0.08, ctx.currentTime)
        if (type === 'listen') {
            osc.frequency.setValueAtTime(520, ctx.currentTime)
            osc.frequency.exponentialRampToValueAtTime(840, ctx.currentTime + 0.12)
        } else if (type === 'applied') {
            osc.frequency.setValueAtTime(660, ctx.currentTime)
            osc.frequency.setValueAtTime(880, ctx.currentTime + 0.08)
        } else if (type === 'reverted') {
            osc.frequency.setValueAtTime(520, ctx.currentTime)
            osc.frequency.exponentialRampToValueAtTime(300, ctx.currentTime + 0.16)
        } else {
            osc.frequency.setValueAtTime(440, ctx.currentTime)
            osc.frequency.setValueAtTime(440, ctx.currentTime + 0.12)
        }
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.22)
        osc.start()
        osc.stop(ctx.currentTime + 0.24)
    } catch {
        // Ignore audio errors when autoplay blocked
    }
}

export default function JarvisSuperBot({ adminToken, onProductsChanged, onNavigateTab }) {
    const [open, setOpen] = useState(false)
    const [view, setView] = useState('chat') // 'chat' | 'history'
    const [lang, setLang] = useState('en-IN') // 'en-IN' (English/Hinglish) | 'hi-IN' (Hindi)
    const [voiceReply, setVoiceReply] = useState(() => {
        try {
            const saved = localStorage.getItem('kgs_k_voice_reply')
            return saved === null ? true : saved === 'true'
        } catch {
            return true
        }
    })
    const [handsFree, setHandsFree] = useState(true)
    const [safePreview, setSafePreview] = useState(false)
    const [isSpeaking, setIsSpeaking] = useState(false)
    const [speakingId, setSpeakingId] = useState(null)

    const [orbState, setOrbState] = useState('idle') // idle | listening | processing | applied | warning | reverted
    const [listening, setListening] = useState(false)
    const [interimText, setInterimText] = useState('')
    const [inputText, setInputText] = useState('')
    const [busy, setBusy] = useState(false)

    const [messages, setMessages] = useState([
        {
            id: 'welcome',
            role: 'bot',
            status: 'info',
            text: "Namaste! I'm K — your live store AI. Speak or type in English, Hinglish, Hindi, or Marathi. I handle chained commands, MRP discounts, stock, visibility & live sales. If anything looks wrong, just say 'galat hai' or 'ye wala nahi'!",
        },
    ])

    // Terminal-style command history for ArrowUp/ArrowDown recall
    const [cmdHistory, setCmdHistory] = useState([])
    const cmdHistIdxRef = useRef(-1)

    // Active conversational context + multi-turn memory window
    const [sessionCtx, setSessionCtx] = useState({
        lastLogId: null,
        lastCommand: '',
        lastAlternatives: [],
        pendingConfirm: null, // { command, actionType, summary, changes, language }
        contextProductIds: [],
        contextLabel: '',
        conversationMemory: [], // last 12 turns for context window
    })

    // Selected IDs keyed per message id when safety-confirm batches are showing
    const [checkedIdsByMsg, setCheckedIdsByMsg] = useState({})
    const [expandedMsgIds, setExpandedMsgIds] = useState(new Set())
    const getCheckedSet = (msg) => checkedIdsByMsg[msg.id] || new Set((msg.changes || []).map(c => c.product_id))

    // 12-second visual validation bar after an auto-applied change
    const [graceRemaining, setGraceRemaining] = useState(0)
    const graceLogIdRef = useRef(null)

    const [history, setHistory] = useState([])
    const [historyLoading, setHistoryLoading] = useState(false)

    const recognitionRef = useRef(null)
    const feedEndRef = useRef(null)
    const sessionCtxRef = useRef(sessionCtx)
    const handleSendRef = useRef(null)
    const followUpListenRef = useRef(false)
    const analystVoiceTriggerRef = useRef(null)

    useEffect(() => {
        sessionCtxRef.current = sessionCtx
    }, [sessionCtx])

    useEffect(() => {
        feedEndRef.current?.scrollIntoView({ behavior: 'smooth' })
    }, [messages, interimText, open])

    // Grace countdown ticker
    useEffect(() => {
        if (graceRemaining <= 0) {
            if (orbState === 'applied') setOrbState('idle')
            return
        }
        const t = setTimeout(() => {
            setGraceRemaining(prev => Math.max(0, +(prev - 0.2).toFixed(1)))
        }, 200)
        return () => clearTimeout(t)
    }, [graceRemaining, orbState])

    useEffect(() => () => {
        stopSpeech()
        try {
            recognitionRef.current?.stop()
        } catch {
            // noop
        }
    }, [])

    useEffect(() => {
        try {
            localStorage.setItem('kgs_k_voice_reply', String(voiceReply))
        } catch {
            // ignore storage failures
        }
        if (!voiceReply) {
            stopSpeech()
            setIsSpeaking(false)
            setSpeakingId(null)
        }
    }, [voiceReply])

    const stopSpeaking = useCallback(() => {
        stopSpeech()
        setIsSpeaking(false)
        setSpeakingId(null)
    }, [])

    const toggleVoiceReply = useCallback(() => {
        setVoiceReply(prev => !prev)
    }, [])

    // Core speech synthesis helper (works across Chat, Analyst, Actions, Security, Memory, Log)
    const runSpeak = useCallback((text, responseLang = 'en', onEnd = null, msgId = null) => {
        if (!text) {
            if (onEnd) onEnd()
            return
        }
        const started = speakSequence(text, {
            lang: responseLang === 'hi' || responseLang === 'hi-IN' ? 'hi-IN' : 'en-IN',
            rate: 1.04,
            pitch: 1.0,
            onStart: () => {
                setIsSpeaking(true)
                setSpeakingId(msgId)
            },
            onEnd: () => {
                setIsSpeaking(false)
                setSpeakingId(null)
                if (onEnd) onEnd()
            },
        })
        if (!started) {
            setIsSpeaking(false)
            setSpeakingId(null)
        }
    }, [])

    // Auto-speak helper (respects Voice Reply toggle)
    const speakText = useCallback((text, responseLang = 'en', onEnd = null, msgId = null) => {
        if (!voiceReply || !text) {
            if (onEnd) onEnd()
            return
        }
        runSpeak(text, responseLang, onEnd, msgId)
    }, [voiceReply, runSpeak])

    // Manual Listen / Replay / Stop button handler (always speaks on user tap)
    const replayText = useCallback((text, responseLang = 'en', msgId = null) => {
        if (isSpeaking && msgId !== null && speakingId === msgId) {
            stopSpeaking()
            return
        }
        runSpeak(text, responseLang, null, msgId)
    }, [isSpeaking, speakingId, stopSpeaking, runSpeak])

    const stopListening = useCallback(() => {
        try {
            recognitionRef.current?.stop()
        } catch {
            // noop
        }
        setListening(false)
        setInterimText('')
    }, [])

    const startListening = useCallback((isFollowUp = false) => {
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition
        if (!SR) {
            const errText = 'Voice recognition is not supported in this browser. Please use Chrome/Edge or type your command below.'
            const errId = `err-${Date.now()}`
            setMessages(prev => [
                ...prev,
                {
                    id: errId,
                    role: 'bot',
                    status: 'unknown',
                    text: errText,
                },
            ])
            speakText(errText, 'en', null, errId)
            return
        }
        try {
            stopSpeaking()
            recognitionRef.current?.abort()
        } catch {
            // noop
        }

        const rec = new SR()
        rec.lang = lang
        rec.interimResults = true
        rec.maxAlternatives = 1
        rec.continuous = false

        let finalTranscript = ''

        rec.onstart = () => {
            setOpen(true)
            setView('chat')
            setListening(true)
            setOrbState('listening')
            setInterimText(isFollowUp ? 'Listening for feedback ("galat hai" / "ye wala nahi")...' : 'Listening...')
            playChime('listen')
        }

        rec.onresult = (event) => {
            let interim = ''
            for (let i = event.resultIndex; i < event.results.length; i++) {
                const tr = event.results[i][0].transcript
                if (event.results[i].isFinal) {
                    finalTranscript += tr + ' '
                } else {
                    interim += tr
                }
            }
            setInterimText((finalTranscript + interim).trim())
        }

        rec.onerror = (event) => {
            setListening(false)
            setInterimText('')
            if (event.error === 'not-allowed') {
                const micText = 'Microphone permission denied. Please allow mic access in your browser address bar.'
                const micId = `mic-${Date.now()}`
                setMessages(prev => [
                    ...prev,
                    {
                        id: micId,
                        role: 'bot',
                        status: 'unknown',
                        text: micText,
                    },
                ])
                speakText(micText, 'en', null, micId)
            }
            if (orbState === 'listening') setOrbState('idle')
        }

        rec.onend = () => {
            setListening(false)
            const spoken = finalTranscript.trim()
            setInterimText('')
            if (spoken && handleSendRef.current) {
                handleSendRef.current(spoken)
            } else {
                setOrbState(prev => (prev === 'listening' ? 'idle' : prev))
            }
        }

        recognitionRef.current = rec
        try {
            rec.start()
        } catch {
            setListening(false)
            setOrbState('idle')
        }
    }, [lang, orbState, speakText, stopSpeaking])

    const handleSend = useCallback(async (rawText, opts = {}) => {
        const text = (rawText || '').trim()
        if (!text && !opts.overrideProductId) return
        stopListening()
        setOpen(true)
        setView('chat')
        setInputText('')
        setBusy(true)
        setOrbState('processing')

        if (!opts.silentUserBubble) {
            setMessages(prev => [...prev, { id: `u-${Date.now()}`, role: 'user', text }])
            if (text) {
                setCmdHistory(prev => [text, ...prev.filter(x => x !== text)].slice(0, 30))
                cmdHistIdxRef.current = -1
            }
        }

        const ctx = sessionCtxRef.current
        try {
            const payload = {
                command: text,
                auto_apply: !safePreview,
                override_product_id: opts.overrideProductId ?? null,
                force_apply: Boolean(opts.forceApply),
                last_log_id: ctx.lastLogId,
                last_command: ctx.lastCommand || null,
                last_alternatives: ctx.lastAlternatives?.length ? ctx.lastAlternatives : null,
                pending_command: ctx.pendingConfirm?.command || null,
                pending_action_type: ctx.pendingConfirm?.actionType || null,
                pending_summary: ctx.pendingConfirm?.summary || null,
                pending_changes: ctx.pendingConfirm?.changes || null,
                context_product_ids: ctx.contextProductIds?.length ? ctx.contextProductIds : null,
                context_label: ctx.contextLabel || null,
                conversation_memory: (ctx.conversationMemory || []).slice(-12),
            }
            const res = await sendJarvisCommand(payload, adminToken)
            const msgId = `b-${Date.now()}`

            const appendMemory = (prev, nextIds, nextLabel) => {
                const mem = [
                    ...(prev.conversationMemory || []),
                    { role: 'user', text },
                    { role: 'assistant', text: res.reply || '', status: res.status },
                ].slice(-12)
                return {
                    conversationMemory: mem,
                    contextProductIds: Array.isArray(nextIds) ? nextIds : prev.contextProductIds,
                    contextLabel: typeof nextLabel === 'string' ? nextLabel : prev.contextLabel,
                }
            }

            if (res.navigate_tab && onNavigateTab) {
                onNavigateTab(res.navigate_tab, {
                    categoryFilter: res.filter_category || '',
                    searchQuery: res.filter_search || '',
                })
            }

            if (res.status === 'navigate') {
                playChime('listen')
                setOrbState('idle')
                followUpListenRef.current = handsFree
            } else if (res.status === 'memory_cleared') {
                setOrbState('idle')
                setSessionCtx(prev => ({
                    ...prev,
                    contextProductIds: [],
                    contextLabel: '',
                    conversationMemory: [],
                    pendingConfirm: null,
                }))
                followUpListenRef.current = false
            } else if (res.status === 'applied') {
                playChime('applied')
                setOrbState('applied')
                graceLogIdRef.current = res.log?.id ?? null
                setGraceRemaining(GRACE_SECONDS)
                setSessionCtx(prev => ({
                    lastLogId: res.log?.id ?? null,
                    lastCommand: res.original_command || text,
                    lastAlternatives: res.alternatives || [],
                    pendingConfirm: null,
                    ...appendMemory(
                        prev,
                        res.context_product_ids?.length ? res.context_product_ids : prev.contextProductIds,
                        res.context_label || prev.contextLabel,
                    ),
                }))
                if (onProductsChanged) {
                    onProductsChanged(res.updated_product_ids || [], 'applied', res.summary, {
                        navigateTab: res.navigate_tab || '',
                        categoryFilter: res.filter_category || '',
                        searchQuery: res.filter_search || '',
                    })
                }
                followUpListenRef.current = handsFree && (res.alternatives?.length > 0 || (res.updated_product_ids?.length || 0) <= 3)
            } else if (res.status === 'undone') {
                playChime('reverted')
                setOrbState('reverted')
                setGraceRemaining(0)
                setSessionCtx(prev => ({
                    ...prev,
                    lastLogId: null,
                    pendingConfirm: null,
                    ...appendMemory(prev, prev.contextProductIds, prev.contextLabel),
                }))
                if (onProductsChanged) {
                    onProductsChanged(res.reverted_product_ids || [], 'reverted', res.reply)
                }
                setTimeout(() => setOrbState('idle'), 2200)
                followUpListenRef.current = false
            } else if (res.status === 'disambiguate') {
                playChime('warn')
                setOrbState('warning')
                setGraceRemaining(0)
                setSessionCtx(prev => ({
                    ...prev,
                    lastLogId: null,
                    lastCommand: res.original_command || prev.lastCommand,
                    lastAlternatives: res.alternatives || [],
                    pendingConfirm: null,
                    ...appendMemory(prev, prev.contextProductIds, prev.contextLabel),
                }))
                if (onProductsChanged && res.reverted_product_ids?.length) {
                    onProductsChanged(res.reverted_product_ids, 'reverted', 'Reverted wrong match')
                }
                followUpListenRef.current = handsFree
            } else if (res.status === 'needs_confirm') {
                playChime('warn')
                setOrbState('warning')
                setGraceRemaining(0)
                const allIds = new Set((res.changes || []).map(c => c.product_id))
                setCheckedIdsByMsg(prev => ({ ...prev, [msgId]: allIds }))
                setSessionCtx(prev => ({
                    ...prev,
                    pendingConfirm: {
                        command: res.original_command || text,
                        actionType: res.action_type || 'price_change',
                        summary: res.summary || '',
                        changes: res.changes || [],
                        language: res.language || 'en',
                    },
                    ...appendMemory(
                        prev,
                        res.context_product_ids?.length ? res.context_product_ids : prev.contextProductIds,
                        res.context_label || prev.contextLabel,
                    ),
                }))
                followUpListenRef.current = handsFree
            } else if (res.status === 'lookup' || res.status === 'analytics') {
                setOrbState('idle')
                if (res.context_product_ids?.length) {
                    setSessionCtx(prev => ({
                        ...prev,
                        ...appendMemory(prev, res.context_product_ids, res.context_label || text),
                    }))
                }
                if (onProductsChanged && res.matches?.length) {
                    onProductsChanged(res.matches.map(m => m.id), 'lookup', res.reply, {
                        navigateTab: res.navigate_tab || 'products',
                        categoryFilter: res.filter_category || '',
                        searchQuery: res.filter_search || '',
                    })
                }
                followUpListenRef.current = false
            } else if (res.status === 'ack') {
                setOrbState('idle')
                setGraceRemaining(0)
                followUpListenRef.current = false
            } else {
                setOrbState('idle')
                followUpListenRef.current = false
            }

            setMessages(prev => [
                ...prev,
                {
                    id: msgId,
                    role: 'bot',
                    status: res.status,
                    text: res.reply,
                    summary: res.summary,
                    confidence: res.confidence || 0,
                    chainCount: res.chain_count || 1,
                    kpis: res.kpis || [],
                    logId: res.log?.id ?? null,
                    changes: res.changes || [],
                    warnings: res.warnings || [],
                    alternatives: res.alternatives || [],
                    matches: res.matches || [],
                    originalCommand: res.original_command || text,
                    actionType: res.action_type || 'price_change',
                    language: res.language || 'en',
                },
            ])

            const shouldFollowUp = followUpListenRef.current
            speakText(res.reply, res.language, () => {
                if (shouldFollowUp) {
                    followUpListenRef.current = false
                    setTimeout(() => startListening(true), 250)
                }
            }, msgId)
        } catch (err) {
            setOrbState('idle')
            const rawErr = err.message || 'Could not process command.'
            const friendly = rawErr === 'Not Found'
                ? 'Backend API for K returned 404 — redeploy your Railway backend so the latest endpoints are live.'
                : rawErr
            const errId = `e-${Date.now()}`
            setMessages(prev => [
                ...prev,
                {
                    id: errId,
                    role: 'bot',
                    status: 'unknown',
                    text: friendly,
                },
            ])
            speakText(friendly, 'en', null, errId)
        } finally {
            setBusy(false)
        }
    }, [adminToken, handsFree, onNavigateTab, onProductsChanged, safePreview, speakText, startListening, stopListening])

    useEffect(() => {
        handleSendRef.current = handleSend
    }, [handleSend])

    // Keyboard shortcut: Alt+Space toggles listening in active mode (Chat or Analyst)
    useEffect(() => {
        const onKey = (e) => {
            const tag = e.target?.tagName
            if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return
            if (e.altKey && e.code === 'Space') {
                e.preventDefault()
                if (open && view === 'analyst' && analystVoiceTriggerRef.current) {
                    analystVoiceTriggerRef.current()
                } else if (listening) {
                    stopListening()
                } else {
                    startListening(false)
                }
            }
        }
        window.addEventListener('keydown', onKey)
        return () => window.removeEventListener('keydown', onKey)
    }, [open, view, listening, startListening, stopListening])

    const handleQuickUndo = async (logId) => {
        setBusy(true)
        try {
            const res = await undoJarvisAction(logId, adminToken)
            playChime('reverted')
            setOrbState('reverted')
            setGraceRemaining(0)
            setSessionCtx(prev => ({ ...prev, lastLogId: prev.lastLogId === logId ? null : prev.lastLogId }))
            if (onProductsChanged) {
                onProductsChanged(res.reverted_product_ids || [], 'reverted', res.reply)
            }
            const undoId = `undo-${Date.now()}`
            setMessages(prev => [
                ...prev,
                {
                    id: undoId,
                    role: 'bot',
                    status: 'undone',
                    text: res.reply,
                    changes: res.log?.changes || [],
                },
            ])
            speakText(res.reply || 'Reverted! Wapas pehle jaisa kar diya.', 'hinglish', null, undoId)
            if (view === 'history') loadHistory()
            setTimeout(() => setOrbState('idle'), 2200)
        } catch (err) {
            const errText = err.message || 'Undo failed'
            const errId = `uerr-${Date.now()}`
            setMessages(prev => [
                ...prev,
                { id: errId, role: 'bot', status: 'unknown', text: errText },
            ])
            speakText(errText, 'en', null, errId)
        } finally {
            setBusy(false)
        }
    }

    const handleApplySelected = async (msg) => {
        const activeSet = getCheckedSet(msg)
        const selected = (msg.changes || []).filter(c => activeSet.has(c.product_id))
        if (selected.length === 0) return
        setBusy(true)
        setOrbState('processing')
        try {
            const res = await applyJarvisBatch({
                command_text: msg.originalCommand,
                language: msg.language || 'en',
                action_type: msg.actionType || 'price_change',
                summary: `Updated ${selected.length} products`,
                changes: selected,
            }, adminToken)
            playChime('applied')
            setOrbState('applied')
            graceLogIdRef.current = res.log?.id ?? null
            setGraceRemaining(GRACE_SECONDS)
            setSessionCtx(prev => ({
                ...prev,
                lastLogId: res.log?.id ?? null,
                pendingConfirm: null,
            }))
            if (onProductsChanged) {
                onProductsChanged(res.updated_product_ids || [], 'applied', res.summary)
            }
            const appId = `app-${Date.now()}`
            setMessages(prev => [
                ...prev,
                {
                    id: appId,
                    role: 'bot',
                    status: 'applied',
                    text: res.reply,
                    summary: res.summary,
                    logId: res.log?.id ?? null,
                    changes: selected,
                },
            ])
            speakText(res.reply || `Done! Updated ${selected.length} products live.`, 'en', null, appId)
        } catch (err) {
            setOrbState('idle')
            const errText = err.message || 'Apply failed'
            const errId = `aerr-${Date.now()}`
            setMessages(prev => [
                ...prev,
                { id: errId, role: 'bot', status: 'unknown', text: errText },
            ])
            speakText(errText, 'en', null, errId)
        } finally {
            setBusy(false)
        }
    }

    const loadHistory = async () => {
        setHistoryLoading(true)
        try {
            const rows = await getJarvisHistory(adminToken, 25)
            setHistory(Array.isArray(rows) ? rows : [])
        } catch {
            setHistory([])
        } finally {
            setHistoryLoading(false)
        }
    }

    const toggleHistory = () => {
        if (view === 'history') {
            setView('chat')
        } else {
            setView('history')
            loadHistory()
        }
    }

    const renderDiffRow = (ch, selectable = false, msg = null) => {
        const fields = Object.keys(ch.after || {})
        const activeSet = msg ? getCheckedSet(msg) : new Set()
        return (
            <div key={ch.product_id} className="jarvis-diff-row">
                {selectable && msg && (
                    <input
                        type="checkbox"
                        checked={activeSet.has(ch.product_id)}
                        onChange={() => {
                            setCheckedIdsByMsg(prev => {
                                const current = prev[msg.id] || new Set((msg.changes || []).map(c => c.product_id))
                                const next = new Set(current)
                                if (next.has(ch.product_id)) next.delete(ch.product_id)
                                else next.add(ch.product_id)
                                return { ...prev, [msg.id]: next }
                            })
                        }}
                        style={{ accentColor: '#f59e0b', cursor: 'pointer' }}
                    />
                )}
                {ch.image_url && (
                    <img
                        src={ch.image_url}
                        alt=""
                        className="jarvis-diff-img"
                        onError={(e) => { e.target.style.display = 'none' }}
                    />
                )}
                <div className="jarvis-diff-info">
                    <div className="jarvis-diff-name">{ch.product_name}</div>
                    <div className="jarvis-diff-sub">{ch.unit || ch.category}</div>
                </div>
                <div className="jarvis-diff-pills">
                    {fields.map(f => {
                        const oldV = ch.before?.[f]
                        const newV = ch.after?.[f]
                        let cls = 'neutral'
                        if (typeof oldV === 'number' && typeof newV === 'number') {
                            cls = newV >= oldV ? '' : 'down'
                        } else if (f === 'in_stock' || f === 'is_visible') {
                            cls = newV ? '' : 'down'
                        }
                        return (
                            <span key={f} className={`jarvis-delta-pill ${cls}`}>
                                {f === 'price' || f === 'mrp' ? `${f.toUpperCase()} ` : ''}
                                {fmtVal(f, oldV)} → {fmtVal(f, newV)}
                            </span>
                        )
                    })}
                </div>
            </div>
        )
    }

    const orbStatusLabel =
        listening ? 'K is listening...' :
        busy ? 'K thinking...' :
        graceRemaining > 0 ? `Live (${Math.ceil(graceRemaining)}s)` :
        orbState === 'warning' ? 'Confirm?' :
        'K'

    return (
        <div className="jarvis-root">
            <AnimatePresence>
                {open && (
                    <motion.div
                        className="jarvis-panel"
                        initial={{ opacity: 0, y: 20, scale: 0.94 }}
                        animate={{ opacity: 1, y: 0, scale: 1 }}
                        exit={{ opacity: 0, y: 16, scale: 0.95 }}
                        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
                    >
                        {/* Header */}
                        <div className="jarvis-header">
                            <div className="jarvis-title-group">
                                <span className={`jarvis-status-dot ${listening ? 'listening' : orbState}`} />
                                <div>
                                    <div className="jarvis-title">K</div>
                                    <div className="jarvis-subtitle">
                                        {listening ? `Hearing (${lang === 'hi-IN' ? 'Hindi' : 'EN/HI/MR'})...` : isSpeaking ? 'Speaking aloud...' : 'Store AI • Voice & Live Ops'}
                                    </div>
                                </div>
                            </div>
                            <div className="jarvis-header-actions">
                                {isSpeaking && (
                                    <button
                                        type="button"
                                        className="jarvis-chip-btn jarvis-stop-speak-btn"
                                        onClick={stopSpeaking}
                                        title="Stop speaking"
                                        aria-label="Stop speaking"
                                    >
                                        ⏹
                                    </button>
                                )}
                                <button
                                    type="button"
                                    className={`jarvis-chip-btn jarvis-audio-chip ${voiceReply ? 'active' : ''}`}
                                    onClick={toggleVoiceReply}
                                    title={voiceReply ? 'Audio enabled across all modes (click to mute)' : 'Audio muted (click to enable voice replies in all modes)'}
                                    aria-label={voiceReply ? 'Mute voice replies' : 'Enable voice replies'}
                                    aria-pressed={voiceReply}
                                >
                                    {voiceReply ? '🔊' : '🔇'}
                                </button>
                                <button
                                    type="button"
                                    className={`jarvis-chip-btn ${lang === 'hi-IN' ? 'active' : ''}`}
                                    onClick={() => setLang(l => (l === 'hi-IN' ? 'en-IN' : 'hi-IN'))}
                                    title="Switch speech recognition language between Hindi and English/Hinglish"
                                >
                                    {lang === 'hi-IN' ? 'हिंदी' : 'EN/HI'}
                                </button>
                                <button
                                    type="button"
                                    className={`jarvis-chip-btn ${view === 'analyst' ? 'active' : ''}`}
                                    onClick={() => setView(v => (v === 'analyst' ? 'chat' : 'analyst'))}
                                    title="AI Store Analyst — live database Q&A with persistent memory"
                                >
                                    🧠 Analyst
                                </button>
                                <button
                                    type="button"
                                    className={`jarvis-chip-btn ${view === 'history' ? 'active' : ''}`}
                                    onClick={toggleHistory}
                                    title="View Action Log & Undo"
                                >
                                    ↺ Log
                                </button>
                                <button
                                    type="button"
                                    className="jarvis-chip-btn"
                                    onClick={() => setOpen(false)}
                                    title="Minimize"
                                >
                                    ✕
                                </button>
                            </div>
                        </div>

                        {view === 'analyst' ? (
                            <AiAnalystPanel
                                adminToken={adminToken}
                                lang={lang}
                                voiceReply={voiceReply}
                                onToggleVoiceReply={toggleVoiceReply}
                                speakText={speakText}
                                replayText={replayText}
                                stopSpeaking={stopSpeaking}
                                isSpeaking={isSpeaking}
                                speakingId={speakingId}
                                voiceTriggerRef={analystVoiceTriggerRef}
                            />
                        ) : (
                        <>
                        {/* Mode toggles */}
                        <div className="jarvis-modebar">
                            <label className="jarvis-toggle-label">
                                <input type="checkbox" checked={voiceReply} onChange={e => setVoiceReply(e.target.checked)} />
                                Voice reply
                            </label>
                            <label className="jarvis-toggle-label" title="Auto-listen right after applying so you can say 'galat hai' hands-free">
                                <input type="checkbox" checked={handsFree} onChange={e => setHandsFree(e.target.checked)} />
                                Hands-free
                            </label>
                            <label className="jarvis-toggle-label" title="Preview diffs before applying any live change">
                                <input type="checkbox" checked={safePreview} onChange={e => setSafePreview(e.target.checked)} />
                                Preview first
                            </label>
                        </div>

                        {/* Body */}
                        <div className="jarvis-body">
                            {view === 'history' ? (
                                <>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                        <span style={{ fontSize: 12, fontWeight: 700, color: '#cbd5e1' }}>Recent K Actions</span>
                                        <button className="jarvis-chip-btn" onClick={loadHistory}>Refresh</button>
                                    </div>
                                    {historyLoading ? (
                                        <div style={{ fontSize: 12, color: '#94a3b8', padding: 12, textAlign: 'center' }}>Loading history...</div>
                                    ) : history.length === 0 ? (
                                        <div style={{ fontSize: 12, color: '#94a3b8', padding: 12, textAlign: 'center' }}>No actions logged yet.</div>
                                    ) : (
                                        history.map(item => (
                                            <div key={item.id} className={`jarvis-history-card ${item.status === 'reverted' ? 'reverted' : ''}`}>
                                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                                                    <strong style={{ color: '#f8fafc' }}>{item.summary}</strong>
                                                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                                                        <button
                                                            type="button"
                                                            className={`jarvis-speak-btn ${isSpeaking && speakingId === `log-${item.id}` ? 'active' : ''}`}
                                                            onClick={() => replayText(`${item.summary}. ${item.status}. Command: ${item.command_text}`, lang, `log-${item.id}`)}
                                                            title={isSpeaking && speakingId === `log-${item.id}` ? 'Stop reading' : 'Read log entry aloud'}
                                                            aria-label={isSpeaking && speakingId === `log-${item.id}` ? 'Stop reading log entry' : 'Read log entry aloud'}
                                                        >
                                                            {isSpeaking && speakingId === `log-${item.id}` ? '⏹' : '🔊'}
                                                        </button>
                                                        <span style={{
                                                            fontSize: 10,
                                                            fontWeight: 800,
                                                            color: item.status === 'reverted' ? '#fda4af' : '#6ee7b7',
                                                        }}>
                                                            {item.status.toUpperCase()}
                                                        </span>
                                                    </span>
                                                </div>
                                                <div style={{ color: '#94a3b8', fontSize: 10.5, marginBottom: 6 }}>
                                                    &ldquo;{item.command_text}&rdquo;
                                                </div>
                                                {item.status === 'applied' && (
                                                    <button
                                                        className="jarvis-btn danger"
                                                        disabled={busy}
                                                        onClick={() => handleQuickUndo(item.id)}
                                                    >
                                                        ↺ Undo this change
                                                    </button>
                                                )}
                                            </div>
                                        ))
                                    )}
                                </>
                            ) : (
                                <>
                                    {messages.map(msg => (
                                        <div key={msg.id} className={`jarvis-msg ${msg.role} ${msg.status || ''}`}>
                                            {msg.role === 'bot' && (
                                                <div className="jarvis-msg-meta">
                                                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                                                        {msg.status === 'applied' ? '● APPLIED LIVE' :
                                                         msg.status === 'needs_confirm' ? '▲ NEEDS CONFIRM' :
                                                         msg.status === 'undone' ? '↺ REVERTED' :
                                                         msg.status === 'disambiguate' ? '? WHICH PRODUCT?' :
                                                         msg.status === 'analytics' ? '◆ LIVE ANALYTICS' :
                                                         msg.status === 'navigate' ? '↗ NAVIGATED' :
                                                         msg.status === 'lookup' ? '🔍 LOOKUP' :
                                                         'K'}
                                                        {msg.chainCount > 1 && (
                                                            <span className="jarvis-chain-badge">CHAIN • {msg.chainCount}</span>
                                                        )}
                                                        {msg.confidence > 0 && msg.status !== 'analytics' && (
                                                            <span className="jarvis-conf-badge">{msg.confidence}% MATCH</span>
                                                        )}
                                                    </span>
                                                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                                                        {msg.language && <span>{msg.language.toUpperCase()}</span>}
                                                        <button
                                                            type="button"
                                                            className={`jarvis-speak-btn ${isSpeaking && speakingId === msg.id ? 'active' : ''}`}
                                                            onClick={() => replayText(msg.text, msg.language || lang, msg.id)}
                                                            title={isSpeaking && speakingId === msg.id ? 'Stop reading' : 'Read aloud'}
                                                            aria-label={isSpeaking && speakingId === msg.id ? 'Stop reading message' : 'Read message aloud'}
                                                        >
                                                            {isSpeaking && speakingId === msg.id ? '⏹' : '🔊'}
                                                        </button>
                                                    </span>
                                                </div>
                                            )}
                                            <div>{msg.text}</div>

                                            {/* Live Analytics KPI Grid */}
                                            {msg.status === 'analytics' && msg.kpis?.length > 0 && (
                                                <div className="jarvis-kpi-grid">
                                                    {msg.kpis.map(k => (
                                                        <div key={k.label} className={`jarvis-kpi-card ${k.tone || ''}`}>
                                                            <div className="k-l">{k.label}</div>
                                                            <div className="k-v">{k.value}</div>
                                                        </div>
                                                    ))}
                                                </div>
                                            )}

                                            {/* Applied Diff List + Live Grace Bar */}
                                            {msg.status === 'applied' && msg.changes?.length > 0 && (
                                                <>
                                                    <div className="jarvis-diff-list">
                                                        {(expandedMsgIds.has(msg.id) ? msg.changes : msg.changes.slice(0, 8)).map(c => renderDiffRow(c, false, msg))}
                                                        {msg.changes.length > 8 && (
                                                            <button
                                                                type="button"
                                                                onClick={() => setExpandedMsgIds(prev => {
                                                                    const next = new Set(prev)
                                                                    if (next.has(msg.id)) next.delete(msg.id)
                                                                    else next.add(msg.id)
                                                                    return next
                                                                })}
                                                                style={{ fontSize: 11, color: '#93c5fd', textAlign: 'center', background: 'none', border: 'none', cursor: 'pointer', padding: '4px 0', width: '100%' }}
                                                            >
                                                                {expandedMsgIds.has(msg.id) ? 'Show less' : `Show all ${msg.changes.length} updated items`}
                                                            </button>
                                                        )}
                                                    </div>
                                                    {msg.logId && graceLogIdRef.current === msg.logId && graceRemaining > 0 && (
                                                        <div className="jarvis-grace-wrap">
                                                            <div className="jarvis-grace-track">
                                                                <div
                                                                    className="jarvis-grace-fill"
                                                                    style={{ width: `${(graceRemaining / GRACE_SECONDS) * 100}%` }}
                                                                />
                                                            </div>
                                                            <div style={{ fontSize: 10, color: '#6ee7b7' }}>
                                                                Do nothing if correct ({Math.ceil(graceRemaining)}s) — or say &ldquo;galat hai&rdquo;
                                                            </div>
                                                        </div>
                                                    )}
                                                    {msg.logId && (
                                                        <div className="jarvis-action-row">
                                                            <button
                                                                className="jarvis-btn ok"
                                                                onClick={() => { setGraceRemaining(0); setOrbState('idle') }}
                                                            >
                                                                ✓ Right
                                                            </button>
                                                            <button
                                                                className="jarvis-btn danger"
                                                                disabled={busy}
                                                                onClick={() => handleQuickUndo(msg.logId)}
                                                            >
                                                                ✗ Wrong (Undo)
                                                            </button>
                                                            {msg.alternatives?.length > 0 && (
                                                                <button
                                                                    className="jarvis-btn alt"
                                                                    disabled={busy}
                                                                    onClick={() => handleSend('ye wala nahi')}
                                                                >
                                                                    ⇄ Not this one
                                                                </button>
                                                            )}
                                                        </div>
                                                    )}
                                                </>
                                            )}

                                            {/* Safety Confirm Batch */}
                                            {msg.status === 'needs_confirm' && msg.changes?.length > 0 && (
                                                <>
                                                    <div className="jarvis-diff-list">
                                                        {(expandedMsgIds.has(msg.id) ? msg.changes : msg.changes.slice(0, 15)).map(c => renderDiffRow(c, true, msg))}
                                                        {msg.changes.length > 15 && (
                                                            <button
                                                                type="button"
                                                                onClick={() => setExpandedMsgIds(prev => {
                                                                    const next = new Set(prev)
                                                                    if (next.has(msg.id)) next.delete(msg.id)
                                                                    else next.add(msg.id)
                                                                    return next
                                                                })}
                                                                style={{ fontSize: 11, color: '#fcd34d', textAlign: 'center', background: 'none', border: 'none', cursor: 'pointer', padding: '4px 0', width: '100%' }}
                                                            >
                                                                {expandedMsgIds.has(msg.id) ? 'Show less' : `Show all ${msg.changes.length} items in this batch`}
                                                            </button>
                                                        )}
                                                    </div>
                                                    <div className="jarvis-action-row">
                                                        <button
                                                            className="jarvis-btn warn"
                                                            disabled={busy || getCheckedSet(msg).size === 0}
                                                            onClick={() => handleApplySelected(msg)}
                                                        >
                                                            ✓ Apply ({getCheckedSet(msg).size})
                                                        </button>
                                                        <button
                                                            className="jarvis-btn ghost"
                                                            onClick={() => {
                                                                setSessionCtx(p => ({ ...p, pendingConfirm: null }))
                                                                setOrbState('idle')
                                                                const cText = 'Cancelled! No changes made.'
                                                                const cId = `c-${Date.now()}`
                                                                setMessages(prev => [...prev, { id: cId, role: 'bot', status: 'ack', text: cText }])
                                                                speakText(cText, 'en', null, cId)
                                                            }}
                                                        >
                                                            Cancel
                                                        </button>
                                                    </div>
                                                </>
                                            )}

                                            {/* Disambiguation Alternative Cards */}
                                            {msg.status === 'disambiguate' && msg.alternatives?.length > 0 && (
                                                <div className="jarvis-alt-list">
                                                    {msg.alternatives.map((alt, i) => (
                                                        <button
                                                            key={alt.id}
                                                            className="jarvis-alt-card"
                                                            disabled={busy}
                                                            onClick={() => handleSend(
                                                                msg.originalCommand || sessionCtx.lastCommand,
                                                                { overrideProductId: alt.id, forceApply: true }
                                                            )}
                                                        >
                                                            <span className="jarvis-alt-num">{i + 1}</span>
                                                            <div className="jarvis-diff-info">
                                                                <div className="jarvis-diff-name">{alt.name}</div>
                                                                <div className="jarvis-diff-sub">{alt.unit} • {alt.category}</div>
                                                            </div>
                                                            <span className="jarvis-delta-pill neutral">
                                                                ₹{alt.price}
                                                            </span>
                                                        </button>
                                                    ))}
                                                </div>
                                            )}

                                            {/* Lookup & Analytics product list */}
                                            {(msg.status === 'lookup' || msg.status === 'analytics') && msg.matches?.length > 0 && (
                                                <div className="jarvis-diff-list">
                                                    {msg.matches.map(m => (
                                                        <div key={m.id} className="jarvis-diff-row">
                                                            {m.image_url && <img src={m.image_url} alt="" className="jarvis-diff-img" onError={(e) => { e.target.style.display = 'none' }} />}
                                                            <div className="jarvis-diff-info">
                                                                <div className="jarvis-diff-name">{m.name}</div>
                                                                <div className="jarvis-diff-sub">{m.unit} • {m.in_stock ? 'In Stock' : 'Out of Stock'}</div>
                                                            </div>
                                                            <span className="jarvis-delta-pill neutral">₹{m.price}</span>
                                                        </div>
                                                    ))}
                                                </div>
                                            )}
                                        </div>
                                    ))}

                                    {/* Live interim voice transcript */}
                                    {interimText && (
                                        <div className="jarvis-transcript">
                                            <span className="jarvis-transcript-dot" />
                                            <span>{interimText}</span>
                                        </div>
                                    )}

                                    {/* Quick prompt chips (shown when fresh) */}
                                    {messages.length <= 2 && !listening && (
                                        <div className="jarvis-suggestions">
                                            {QUICK_PROMPTS.map(p => (
                                                <button key={p} className="jarvis-suggest-chip" onClick={() => handleSend(p)}>
                                                    {p}
                                                </button>
                                            ))}
                                        </div>
                                    )}

                                    <div ref={feedEndRef} />
                                </>
                            )}
                        </div>

                        {/* Active Context Window Memory Bar */}
                        {sessionCtx.contextProductIds?.length > 0 && view === 'chat' && (
                            <div className="jarvis-memory-bar">
                                <span>
                                    🧠 Remembering <strong>{sessionCtx.contextProductIds.length}</strong> product{sessionCtx.contextProductIds.length > 1 ? 's' : ''}
                                    {sessionCtx.contextLabel ? ` ("${sessionCtx.contextLabel}")` : ''}
                                </span>
                                <button
                                    type="button"
                                    onClick={() => setSessionCtx(prev => ({ ...prev, contextProductIds: [], contextLabel: '', conversationMemory: [] }))}
                                    title="Clear context memory"
                                >
                                    Clear ×
                                </button>
                            </div>
                        )}

                        {/* Composer */}
                        <form
                            className="jarvis-composer"
                            onSubmit={(e) => {
                                e.preventDefault()
                                handleSend(inputText)
                            }}
                        >
                            <button
                                type="button"
                                className={`jarvis-mic-btn ${listening ? 'active' : ''}`}
                                onClick={() => (listening ? stopListening() : startListening(false))}
                                title={listening ? 'Stop listening' : 'Speak in Hindi or English'}
                            >
                                {listening ? '⏹' : '🎙'}
                            </button>
                            <input
                                type="text"
                                className="jarvis-input"
                                placeholder={lang === 'hi-IN' ? 'K से बोलें या टाइप करें...' : 'Ask or command K...'}
                                value={inputText}
                                onChange={(e) => setInputText(e.target.value)}
                                onKeyDown={(e) => {
                                    if (e.key === 'ArrowUp' && cmdHistory.length > 0) {
                                        e.preventDefault()
                                        const nextIdx = Math.min(cmdHistory.length - 1, cmdHistIdxRef.current + 1)
                                        cmdHistIdxRef.current = nextIdx
                                        setInputText(cmdHistory[nextIdx])
                                    } else if (e.key === 'ArrowDown' && cmdHistIdxRef.current >= 0) {
                                        e.preventDefault()
                                        const nextIdx = cmdHistIdxRef.current - 1
                                        cmdHistIdxRef.current = nextIdx
                                        setInputText(nextIdx >= 0 ? cmdHistory[nextIdx] : '')
                                    }
                                }}
                                disabled={busy}
                            />
                            <button
                                type="submit"
                                className="jarvis-send-btn"
                                disabled={busy || !inputText.trim()}
                            >
                                {busy ? '...' : 'Go'}
                            </button>
                        </form>
                        </>
                        )}
                    </motion.div>
                )}
            </AnimatePresence>

            {/* Floating Arc-Reactor Orb */}
            <div className="jarvis-orb-wrap">
                {!open && (
                    <span className="jarvis-orb-label">
                        {orbStatusLabel}
                    </span>
                )}
                <button
                    className={`jarvis-orb state-${listening ? 'listening' : busy ? 'processing' : orbState}`}
                    onClick={() => {
                        if (!open) {
                            setOpen(true)
                        } else if (view === 'analyst' && analystVoiceTriggerRef.current) {
                            analystVoiceTriggerRef.current()
                        } else if (listening) {
                            stopListening()
                        } else {
                            startListening(false)
                        }
                    }}
                    title="Open K — Store AI (Alt+Space to speak)"
                >
                    <span className="jarvis-orb-ring" />
                    <span className="jarvis-orb-core">
                        {listening ? (
                            <div className="jarvis-wave-bars">
                                <span /><span /><span /><span />
                            </div>
                        ) : busy ? (
                            '⚡'
                        ) : (
                            'K'
                        )}
                    </span>
                </button>
            </div>
        </div>
    )
}
