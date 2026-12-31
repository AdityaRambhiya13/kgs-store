/**
 * Shared Text-to-Speech (SpeechSynthesis) helper for K & AI Analyst modes.
 * - Cleans markdown, code, URLs, currency symbols, and emojis for natural speech.
 * - Chunks long LLM replies along sentence boundaries so browsers don't cut off mid-sentence.
 * - Tracks an active session token so cancelled/replaced utterances never leak stale callbacks.
 */

let activeSessionId = 0

export function isSpeechSupported() {
    return (
        typeof window !== 'undefined' &&
        'speechSynthesis' in window &&
        typeof window.SpeechSynthesisUtterance !== 'undefined'
    )
}

export function cleanTextForSpeech(raw) {
    if (!raw) return ''
    let s = String(raw)

    // Replace fenced code blocks with a brief pause instead of reading syntax
    s = s.replace(/```[\s\S]*?```/g, ' (code omitted) ')
    // Replace markdown links [label](url) -> label
    s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^)]+)\)/g, '$1')
    // Drop bare URLs
    s = s.replace(/https?:\/\/\S+/g, '')
    // Convert rupee symbol to spoken word
    s = s.replace(/₹\s*/g, 'rupees ')
    // Friendly arrows & common symbols
    s = s.replace(/\s*→\s*/g, ' to ')
    s = s.replace(/\s*↑\s*/g, ' up ')
    s = s.replace(/\s*↓\s*/g, ' down ')
    s = s.replace(/\s*&\s*/g, ' and ')
    s = s.replace(/\s*\/\s*/g, ' or ')
    s = s.replace(/\s*[•·]\s*/g, '. ')
    // Strip markdown headings, bold/italic, inline code, blockquotes, horizontal rules, table pipes
    s = s.replace(/^#{1,6}\s*/gm, '')
    s = s.replace(/^\s*[-*–—]+\s+/gm, '. ')
    s = s.replace(/[*`~>]+/g, '')
    s = s.replace(/_/g, ' ')
    s = s.replace(/\|+/g, ', ')
    s = s.replace(/[-=]{3,}/g, ' ')
    // Remove emojis / pictographs / variation selectors
    s = s.replace(/[\p{Extended_Pictographic}\uFE0F\u200D]/gu, '')
    // Turn line breaks into sentence pauses
    s = s.replace(/\n+/g, '. ')
    // Tidy punctuation & spaces (preserve decimals like 49.50, thousands commas like 1,249, and times like 10:30)
    s = s.replace(/\s*([;!?])\s*/g, '$1 ')
    s = s.replace(/(?<!\d)\s*,\s*/g, ', ')
    s = s.replace(/,(?!\d)\s*/g, ', ')
    s = s.replace(/(?<!\d)\s*\.\s*(?!\d)/g, '. ')
    s = s.replace(/(?<!\d)\s*:\s*(?!\d)/g, ': ')
    s = s.replace(/\.{2,}/g, '.')
    s = s.replace(/,\s*\./g, '.')
    s = s.replace(/\.\s*,/g, '.')
    s = s.replace(/\s+/g, ' ').trim()
    return s
}

export function detectSpeechLang(text, preferredLang = 'en-IN') {
    if (/[\u0900-\u097F]/.test(String(text || ''))) {
        return 'hi-IN'
    }
    const pref = String(preferredLang || '').toLowerCase()
    if (pref === 'hi' || pref === 'hi-in') {
        return 'hi-IN'
    }
    return 'en-IN'
}

function pickVoice(targetLang) {
    if (!isSpeechSupported()) return null
    const voices = window.speechSynthesis.getVoices?.() || []
    if (!voices.length) return null

    const target = targetLang.toLowerCase()
    const prefix = target.split('-')[0]

    const exactMatches = voices.filter(v => (v.lang || '').toLowerCase() === target)
    const prefixMatches = voices.filter(v => (v.lang || '').toLowerCase().startsWith(prefix))
    const pool = exactMatches.length ? exactMatches : prefixMatches
    if (!pool.length) return null

    // Prefer natural / Google voices when available
    const preferred = pool.find(v => /google|natural|neural|microsoft|samantha|rishi|lekha/i.test(v.name || ''))
    return preferred || pool[0]
}

function splitIntoChunks(text, maxLen = 220) {
    if (!text) return []
    if (text.length <= maxLen) return [text]

    const sentences = text.match(/(?:[^.!?]|\.(?=\d))+(?:[.!?](?!\d))*/g) || [text]
    const chunks = []
    let current = ''

    for (const rawPart of sentences) {
        const part = rawPart.trim()
        if (!part) continue

        if (!current) {
            if (part.length <= maxLen) {
                current = part
            } else {
                // Hard-split oversized sentence on commas/spaces
                let remaining = part
                while (remaining.length > maxLen) {
                    let cut = remaining.lastIndexOf(',', maxLen)
                    if (cut < maxLen * 0.4) cut = remaining.lastIndexOf(' ', maxLen)
                    if (cut < 1) cut = maxLen
                    chunks.push(remaining.slice(0, cut).trim())
                    remaining = remaining.slice(cut).replace(/^,\s*/, '').trim()
                }
                current = remaining
            }
        } else if ((current.length + 1 + part.length) <= maxLen) {
            current = `${current} ${part}`
        } else {
            chunks.push(current)
            if (part.length <= maxLen) {
                current = part
            } else {
                let remaining = part
                while (remaining.length > maxLen) {
                    let cut = remaining.lastIndexOf(',', maxLen)
                    if (cut < maxLen * 0.4) cut = remaining.lastIndexOf(' ', maxLen)
                    if (cut < 1) cut = maxLen
                    chunks.push(remaining.slice(0, cut).trim())
                    remaining = remaining.slice(cut).replace(/^,\s*/, '').trim()
                }
                current = remaining
            }
        }
    }
    if (current) chunks.push(current)
    return chunks
}

export function stopSpeech() {
    activeSessionId += 1
    if (isSpeechSupported()) {
        try {
            window.speechSynthesis.cancel()
        } catch {
            // ignore cancel failures
        }
    }
}

export function speakSequence(rawText, options = {}) {
    const {
        lang = 'en-IN',
        rate = 1.04,
        pitch = 1.0,
        onStart = null,
        onEnd = null,
    } = options

    const cleaned = cleanTextForSpeech(rawText)
    if (!cleaned || !isSpeechSupported()) {
        if (onEnd) onEnd()
        return false
    }

    stopSpeech()
    const sessionId = activeSessionId
    const targetLang = detectSpeechLang(cleaned, lang)
    const voice = pickVoice(targetLang)
    const chunks = splitIntoChunks(cleaned, 220)

    if (!chunks.length) {
        if (onEnd) onEnd()
        return false
    }

    let idx = 0
    let finished = false
    const finish = () => {
        if (finished) return
        finished = true
        if (sessionId === activeSessionId && onEnd) {
            onEnd()
        }
    }

    if (onStart) onStart()

    const speakNext = () => {
        if (sessionId !== activeSessionId) return
        if (idx >= chunks.length) {
            finish()
            return
        }
        try {
            const utter = new window.SpeechSynthesisUtterance(chunks[idx])
            idx += 1
            utter.lang = targetLang
            if (voice) utter.voice = voice
            utter.rate = rate
            utter.pitch = pitch
            utter.onend = () => {
                if (sessionId !== activeSessionId) return
                speakNext()
            }
            utter.onerror = () => {
                if (sessionId !== activeSessionId) return
                finish()
            }
            window.speechSynthesis.speak(utter)
        } catch {
            finish()
        }
    }

    speakNext()
    return true
}
