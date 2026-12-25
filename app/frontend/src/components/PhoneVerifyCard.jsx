import { useEffect, useState } from 'react'
import {
  confirmPhoneOtp,
  getAuthProviders,
  getPhoneVerificationStatus,
  startPhoneVerification,
} from '../api'

function checkClientJunkPhone(raw) {
  const digits = String(raw || '').replace(/\D/g, '').slice(-10)
  if (!/^[6-9]\d{9}$/.test(digits)) {
    return 'Enter a valid 10-digit Indian mobile number starting with 6–9.'
  }
  if (new Set(digits).size <= 2) {
    return 'That looks like a fake/placeholder number. Enter your real WhatsApp number.'
  }
  if (digits.slice(0, 2).repeat(5) === digits || digits.slice(0, 5).repeat(2) === digits) {
    return 'Please enter your real WhatsApp number.'
  }
  const blocked = new Set(['9876543210', '9123456789', '9012345678', '8765432109', '7654321098', '6543210987'])
  if (blocked.has(digits)) {
    return 'Please enter your real WhatsApp number.'
  }
  return ''
}

export default function PhoneVerifyCard({ initialPhone = '', onVerified, title = 'Verify Your Real WhatsApp Number' }) {
  const [phone, setPhone] = useState(initialPhone)
  const [otp, setOtp] = useState('')
  const [mode, setMode] = useState(null) // 'whatsapp_link' | 'whatsapp_otp'
  const [providers, setProviders] = useState({ whatsapp_otp_enabled: false, whatsapp_link_enabled: true })
  const [waUrl, setWaUrl] = useState('')
  const [verifyCode, setVerifyCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    getAuthProviders().then(p => { if (p) setProviders(p) }).catch(() => {})
  }, [])

  // Auto-poll when waiting for customer to send incoming VERIFY-XXXXXX on WhatsApp
  useEffect(() => {
    if (mode !== 'whatsapp_link' || !verifyCode) return
    const timer = setInterval(() => {
      getPhoneVerificationStatus()
        .then(res => {
          if (res?.phone_verified) {
            clearInterval(timer)
            setMsg('Phone verified successfully!')
            onVerified?.(res)
          }
        })
        .catch(() => {})
    }, 3500)
    return () => clearInterval(timer)
  }, [mode, verifyCode, onVerified])

  const start = async (chosenMode) => {
    setError('')
    setMsg('')
    const validationErr = checkClientJunkPhone(phone)
    if (validationErr) {
      setError(validationErr)
      return
    }
    const cleanPhone = phone.replace(/\D/g, '').slice(-10)
    setBusy(true)
    try {
      const res = await startPhoneVerification(cleanPhone, chosenMode)
      setMode(res.mode)
      if (res.mode === 'whatsapp_link') {
        setWaUrl(res.wa_url || '')
        setVerifyCode(res.verify_code || '')
        setMsg('Tap the WhatsApp button below and send the pre-filled code. This page updates automatically!')
      } else {
        setMsg(res.message || '6-digit OTP sent to your WhatsApp.')
      }
    } catch (err) {
      setError(err?.message || 'Could not start phone verification.')
    } finally {
      setBusy(false)
    }
  }

  const submitOtp = async (e) => {
    e.preventDefault()
    setError('')
    if (!/^\d{6}$/.test(otp.trim())) {
      setError('Enter the 6-digit OTP from WhatsApp.')
      return
    }
    setBusy(true)
    try {
      const cleanPhone = phone.replace(/\D/g, '').slice(-10)
      const res = await confirmPhoneOtp(cleanPhone, otp.trim())
      setMsg('Phone verified successfully!')
      onVerified?.(res)
    } catch (err) {
      setError(err?.message || 'Invalid OTP.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      style={{
        background: '#eff6ff',
        border: '1px solid #bfdbfe',
        borderRadius: 14,
        padding: 16,
        marginBottom: 16,
      }}
    >
      <div style={{ fontWeight: 800, fontSize: 14, color: '#1e3a8a', marginBottom: 4 }}>{title}</div>
      <p style={{ fontSize: 12, color: '#475569', margin: '0 0 10px' }}>
        Required once so our delivery team can reach you and send live WhatsApp order updates (no fake numbers like 9999999999).
      </p>

      <label htmlFor="verify-phone-input" style={{ display: 'block', fontSize: 12, fontWeight: 700, color: '#334155', marginBottom: 4 }}>
        10-digit WhatsApp / Mobile Number
      </label>
      <input
        id="verify-phone-input"
        type="tel"
        inputMode="numeric"
        maxLength={10}
        className="input"
        placeholder="e.g. 9820471935"
        value={phone}
        onChange={e => setPhone(e.target.value.replace(/\D/g, '').slice(0, 10))}
        disabled={mode === 'whatsapp_otp' && busy}
        style={{ marginBottom: 10 }}
      />

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {providers.whatsapp_link_enabled && (
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => start('whatsapp_link')}
            style={{ background: '#16a34a', flex: 1, minWidth: 180, fontSize: 13 }}
          >
            {busy && mode === 'whatsapp_link' ? 'Preparing…' : 'Verify Free on WhatsApp'}
          </button>
        )}
        {providers.whatsapp_otp_enabled && (
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy}
            onClick={() => start('whatsapp_otp')}
            style={{ flex: 1, minWidth: 160, fontSize: 13 }}
          >
            {busy && mode === 'whatsapp_otp' ? 'Sending…' : 'Send WhatsApp OTP'}
          </button>
        )}
      </div>

      {mode === 'whatsapp_link' && waUrl && (
        <div style={{ marginTop: 12, background: '#fff', borderRadius: 10, padding: 12, border: '1px solid #bbf7d0' }}>
          <div style={{ fontSize: 12, color: '#334155', marginBottom: 8 }}>
            Code: <strong style={{ letterSpacing: 1 }}>{verifyCode}</strong>
          </div>
          <a
            href={waUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn-primary"
            style={{ display: 'inline-block', background: '#16a34a', textDecoration: 'none', fontSize: 13, padding: '8px 16px' }}
          >
            Open WhatsApp & Send Code
          </a>
          <div style={{ fontSize: 11, color: '#64748b', marginTop: 6 }}>Waiting for confirmation… (auto-checks every 3.5s)</div>
        </div>
      )}

      {mode === 'whatsapp_otp' && (
        <form onSubmit={submitOtp} style={{ marginTop: 12, display: 'flex', gap: 8 }}>
          <input
            type="text"
            inputMode="numeric"
            maxLength={6}
            className="input"
            aria-label="WhatsApp 6-digit OTP"
            placeholder="6-digit OTP"
            value={otp}
            onChange={e => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
            style={{ flex: 1, textAlign: 'center', letterSpacing: 4, fontWeight: 700 }}
          />
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? 'Checking…' : 'Confirm'}
          </button>
        </form>
      )}

      {msg && <div style={{ marginTop: 8, fontSize: 12, fontWeight: 600, color: '#15803d' }}>{msg}</div>}
      {error && <div role="alert" style={{ marginTop: 8, fontSize: 12, fontWeight: 600, color: '#dc2626' }}>{error}</div>}
    </div>
  )
}
