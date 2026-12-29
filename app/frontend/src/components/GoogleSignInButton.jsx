import { useEffect, useRef, useState } from 'react'
import { googleLogin } from '../api'

const GSI_SRC = 'https://accounts.google.com/gsi/client'

function loadGoogleScript() {
  return new Promise((resolve, reject) => {
    if (window.google?.accounts?.id) {
      resolve()
      return
    }
    const existing = document.querySelector(`script[src="${GSI_SRC}"]`)
    if (existing) {
      existing.addEventListener('load', resolve, { once: true })
      existing.addEventListener('error', reject, { once: true })
      return
    }
    const script = document.createElement('script')
    script.src = GSI_SRC
    script.async = true
    script.defer = true
    script.onload = resolve
    script.onerror = reject
    document.head.appendChild(script)
  })
}

export default function GoogleSignInButton({ onSuccess, onError, text = 'continue_with' }) {
  const containerRef = useRef(null)
  const onSuccessRef = useRef(onSuccess)
  const onErrorRef = useRef(onError)
  const [busy, setBusy] = useState(false)
  const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID || ''

  useEffect(() => {
    onSuccessRef.current = onSuccess
    onErrorRef.current = onError
  }, [onSuccess, onError])

  useEffect(() => {
    if (!clientId) return
    let active = true
    loadGoogleScript()
      .then(() => {
        if (!active || !containerRef.current || !window.google?.accounts?.id) return
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: async (response) => {
            if (!response?.credential) return
            setBusy(true)
            try {
              const res = await googleLogin(response.credential)
              onSuccessRef.current?.(res)
            } catch (err) {
              onErrorRef.current?.(err?.message || 'Google sign-in failed. Please try again.')
            } finally {
              setBusy(false)
            }
          },
        })
        containerRef.current.innerHTML = ''
        window.google.accounts.id.renderButton(containerRef.current, {
          theme: 'outline',
          size: 'large',
          width: 300,
          text,
          shape: 'pill',
        })
      })
      .catch(() => {
        if (active) onErrorRef.current?.('Could not load Google Sign-In. Check your connection.')
      })
    return () => {
      active = false
    }
  }, [clientId, text])

  if (!clientId) return null

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6, marginBottom: 14 }}>
      <div ref={containerRef} style={{ opacity: busy ? 0.6 : 1 }} />
      {busy && <span style={{ fontSize: 12, color: '#64748b' }}>Signing in with Google…</span>}
    </div>
  )
}
