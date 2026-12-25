import { useState } from 'react'
import { sendEmailOtp, verifyEmailOtp } from '../api'

export default function EmailOtpForm({ onSuccess, onError }) {
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [otp, setOtp] = useState('')
  const [step, setStep] = useState('email') // 'email' | 'otp'
  const [busy, setBusy] = useState(false)
  const [info, setInfo] = useState('')

  const handleSend = async (e) => {
    e.preventDefault()
    onError?.('')
    setInfo('')
    const clean = email.trim().toLowerCase()
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(clean)) {
      onError?.('Please enter a valid Gmail or email address.')
      return
    }
    setBusy(true)
    try {
      const res = await sendEmailOtp(clean)
      setStep('otp')
      setInfo(res.message || '6-digit code sent to your email.')
    } catch (err) {
      onError?.(err?.message || 'Could not send OTP email.')
    } finally {
      setBusy(false)
    }
  }

  const handleVerify = async (e) => {
    e.preventDefault()
    onError?.('')
    if (!/^\d{6}$/.test(otp.trim())) {
      onError?.('Enter the 6-digit code from your email.')
      return
    }
    setBusy(true)
    try {
      const res = await verifyEmailOtp(email.trim().toLowerCase(), otp.trim(), name.trim())
      onSuccess?.(res)
    } catch (err) {
      onError?.(err?.message || 'Invalid verification code.')
    } finally {
      setBusy(false)
    }
  }

  if (step === 'otp') {
    return (
      <form onSubmit={handleVerify} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {info && <div style={{ fontSize: 12, color: '#15803d', background: '#f0fdf4', padding: '8px 10px', borderRadius: 8 }}>{info}</div>}
        <label htmlFor="email-otp-code" style={{ fontSize: 12, fontWeight: 700, color: '#334155' }}>
          6-digit code sent to {email}
        </label>
        <input
          id="email-otp-code"
          type="text"
          inputMode="numeric"
          maxLength={6}
          className="input"
          placeholder="••••••"
          value={otp}
          onChange={e => setOtp(e.target.value.replace(/\D/g, '').slice(0, 6))}
          required
          style={{ textAlign: 'center', letterSpacing: 6, fontWeight: 800, fontSize: 18 }}
        />
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? 'Verifying…' : 'Verify & Continue'}
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          onClick={() => { setStep('email'); setOtp(''); setInfo('') }}
          style={{ fontSize: 12 }}
        >
          Change email or resend code
        </button>
      </form>
    )
  }

  return (
    <form onSubmit={handleSend} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
      <label htmlFor="email-otp-name" style={{ fontSize: 12, fontWeight: 700, color: '#334155' }}>Name (for new accounts)</label>
      <input
        id="email-otp-name"
        type="text"
        className="input"
        placeholder="Your full name"
        value={name}
        onChange={e => setName(e.target.value)}
        maxLength={60}
      />
      <label htmlFor="email-otp-addr" style={{ fontSize: 12, fontWeight: 700, color: '#334155' }}>Gmail / Email Address</label>
      <input
        id="email-otp-addr"
        type="email"
        className="input"
        placeholder="you@gmail.com"
        value={email}
        onChange={e => setEmail(e.target.value)}
        required
      />
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? 'Sending code…' : 'Send 6-digit Email OTP'}
      </button>
    </form>
  )
}
