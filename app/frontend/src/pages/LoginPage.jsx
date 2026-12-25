import { useState, useEffect } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import { useAuth } from '../AuthContext'
import { getAuthProviders } from '../api'
import GoogleSignInButton from '../components/GoogleSignInButton'
import EmailOtpForm from '../components/EmailOtpForm'
import { motion } from 'framer-motion'

export default function LoginPage() {
    const [identifier, setIdentifier] = useState('')
    const [pin, setPin] = useState('')
    const [error, setError] = useState('')
    const [loading, setLoading] = useState(false)
    const [authMode, setAuthMode] = useState('pin') // 'pin' | 'email'
    const [providers, setProviders] = useState({ google_enabled: false, email_otp_enabled: false })

    const { login, completeAuth } = useAuth()
    const navigate = useNavigate()
    const location = useLocation()
    const from = location.state?.from?.pathname || '/'

    useEffect(() => {
        getAuthProviders().then(p => { if (p) setProviders(p) }).catch(() => {})
    }, [])

    const handleSubmit = async (e) => {
        e.preventDefault()
        setError('')
        setLoading(true)
        try {
            await login(identifier, pin)
            navigate(from, { replace: true })
        } catch (err) {
            setError(err.message || 'Login failed')
        } finally {
            setLoading(false)
        }
    }

    return (
        <>
            <div className="catalog-container" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: '80vh' }}>
                <motion.div
                    className="confirm-card"
                    initial={{ opacity: 0, y: 20 }}
                    animate={{ opacity: 1, y: 0 }}
                    style={{ width: '100%', maxWidth: '400px' }}
                >
                    <Link to="/" className="back-link" style={{ display: 'inline-block', marginBottom: 12, textDecoration: 'none' }}>← Back to Shop</Link>
                    <h2 style={{ fontSize: 24, fontWeight: 800, marginBottom: 8, color: 'var(--primary)' }}>Welcome Back</h2>
                    <p style={{ color: 'var(--text-muted)', fontSize: 14, marginBottom: 24 }}>
                        Log in to access Ketan General Stores
                    </p>

                    {error && <p className="error-msg" style={{ marginBottom: 16 }}>⚠️ {error}</p>}

                    {providers.google_enabled && (
                        <GoogleSignInButton
                            onSuccess={(res) => { completeAuth(res); navigate(from, { replace: true }) }}
                            onError={(msg) => setError(msg)}
                        />
                    )}

                    {providers.email_otp_enabled && (
                        <div style={{ display: 'flex', gap: 6, marginBottom: 14 }}>
                            <button type="button" className={`btn ${authMode === 'email' ? 'btn-primary' : 'btn-ghost'}`} style={{ flex: 1, fontSize: 12, padding: '8px' }} onClick={() => { setAuthMode('email'); setError('') }}>Gmail OTP</button>
                            <button type="button" className={`btn ${authMode === 'pin' ? 'btn-primary' : 'btn-ghost'}`} style={{ flex: 1, fontSize: 12, padding: '8px' }} onClick={() => { setAuthMode('pin'); setError('') }}>Phone + PIN</button>
                        </div>
                    )}

                    {authMode === 'email' && providers.email_otp_enabled ? (
                        <EmailOtpForm
                            onSuccess={(res) => { completeAuth(res); navigate(from, { replace: true }) }}
                            onError={(msg) => setError(msg)}
                        />
                    ) : (
                    <form onSubmit={handleSubmit}>
                        <div className="confirm-phone-group" style={{ marginBottom: 16 }}>
                            <label>Phone Number</label>
                            <input
                                type="text"
                                className="input"
                                value={identifier}
                                onChange={e => setIdentifier(e.target.value)}
                                placeholder="Enter 10-digit number"
                                required
                            />
                        </div>
                        <div className="confirm-phone-group" style={{ marginBottom: 16 }}>
                            <label>4-Digit PIN</label>
                            <input
                                type="password"
                                inputMode="numeric"
                                className="input"
                                maxLength={4}
                                value={pin}
                                onChange={e => setPin(e.target.value.replace(/\D/g, ''))}
                                placeholder="••••"
                                required
                            />
                        </div>
                        <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 24 }}>
                            <Link to="/forgot-pin" style={{ color: 'var(--secondary)', fontSize: 13, textDecoration: 'none' }}>Forgot PIN?</Link>
                        </div>
                        <motion.button
                            type="submit"
                            className="btn btn-primary"
                            disabled={loading}
                            whileTap={{ scale: 0.98 }}
                            style={{ width: '100%', justifyContent: 'center', padding: '14px', fontSize: 16 }}
                        >
                            {loading ? 'Logging in...' : 'Login'}
                        </motion.button>
                    </form>
                    )}

                    <div style={{ textAlign: 'center', marginTop: 24, fontSize: 14 }}>
                        <span style={{ color: 'var(--text-muted)' }}>Don't have an account? </span>
                        <Link to="/signup" style={{ color: 'var(--primary)', fontWeight: 600, textDecoration: 'none' }}>Sign up</Link>
                    </div>
                </motion.div>
            </div>
        </>
    )
}
