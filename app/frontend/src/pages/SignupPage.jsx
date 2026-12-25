import { useState, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { signup, getAuthProviders } from '../api'
import { motion } from 'framer-motion'
import { useAuth } from '../AuthContext'
import GoogleSignInButton from '../components/GoogleSignInButton'
import EmailOtpForm from '../components/EmailOtpForm'

export default function SignupPage() {
    const { user, loading: authLoading, completeAuth } = useAuth()
    const [providers, setProviders] = useState({ google_enabled: false, email_otp_enabled: false })
    const [signupMode, setSignupMode] = useState('pin') // 'pin' | 'email'
    const [formData, setFormData] = useState({
        name: '',
        phone: '',
        pin: '',
        security_question: 'What was the name of your first pet?',
        security_answer: ''
    })
    const [error, setError] = useState('')
    const [loading, setLoading] = useState(false)
    const navigate = useNavigate()

    useEffect(() => {
        getAuthProviders().then(p => { if (p) setProviders(p) }).catch(() => {})
    }, [])

    // Redirect if already logged in (inside useEffect, never during render)
    useEffect(() => {
        if (!authLoading && user) {
            navigate('/', { replace: true })
        }
    }, [authLoading, user, navigate])

    const handleChange = (e) => {
        const { name, value } = e.target
        setFormData(prev => ({ ...prev, [name]: value }))
    }

    const handleSubmit = async (e) => {
        e.preventDefault()
        setError('')
        if (formData.phone.length !== 10) { setError('Valid 10-digit phone required'); return }
        if (formData.pin.length !== 4) { setError('PIN must be exactly 4 digits'); return }

        setLoading(true)
        try {
            const res = await signup(formData.phone, formData.pin, formData.name, formData.security_question, formData.security_answer)
            // Auto-login
            completeAuth(res)
            // Redirect to home
            navigate('/')
        } catch (err) {
            setError(err.message || 'Signup failed')
        } finally {
            setLoading(false)
        }
    }

    return (
        <div className="catalog-container" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', minHeight: '90vh', padding: '20px 0' }}>
            <motion.div
                className="confirm-card"
                initial={{ opacity: 0, y: 20 }}
                animate={{ opacity: 1, y: 0 }}
                style={{ width: '100%', maxWidth: '450px' }}
            >
                <Link to="/" style={{ display: 'inline-block', marginBottom: 16, fontSize: 13, fontWeight: 600, color: 'var(--text-muted)', textDecoration: 'none' }}>← Back to Shop</Link>
                <h2 style={{ fontSize: 24, fontWeight: 800, marginBottom: 8, color: 'var(--primary)' }}>Create Account</h2>
                <p style={{ color: 'var(--text-muted)', fontSize: 14, marginBottom: 24 }}>
                    Join Ketan General Stores today
                </p>

                {error && <p className="error-msg" style={{ marginBottom: 16 }}>⚠️ {error}</p>}

                {providers.google_enabled && (
                    <GoogleSignInButton
                        text="signup_with"
                        onSuccess={(res) => { completeAuth(res); navigate('/') }}
                        onError={(msg) => setError(msg)}
                    />
                )}

                {providers.email_otp_enabled && (
                    <div style={{ display: 'flex', gap: 6, marginBottom: 14 }}>
                        <button type="button" className={`btn ${signupMode === 'email' ? 'btn-primary' : 'btn-ghost'}`} style={{ flex: 1, fontSize: 12, padding: '8px' }} onClick={() => { setSignupMode('email'); setError('') }}>Gmail OTP</button>
                        <button type="button" className={`btn ${signupMode === 'pin' ? 'btn-primary' : 'btn-ghost'}`} style={{ flex: 1, fontSize: 12, padding: '8px' }} onClick={() => { setSignupMode('pin'); setError('') }}>Phone + PIN</button>
                    </div>
                )}

                {signupMode === 'email' && providers.email_otp_enabled ? (
                    <EmailOtpForm
                        onSuccess={(res) => { completeAuth(res); navigate('/') }}
                        onError={(msg) => setError(msg)}
                    />
                ) : (
                <form onSubmit={handleSubmit}>
                    <div className="confirm-phone-group" style={{ marginBottom: 16 }}>
                        <label>Full Name</label>
                        <input type="text" name="name" className="input" value={formData.name} onChange={handleChange} required placeholder="John Doe" />
                    </div>



                    <div className="confirm-phone-group" style={{ marginBottom: 16 }}>
                        <label>Phone Number</label>
                        <div className="phone-input-row" style={{ background: 'var(--surface)', border: '1px solid var(--border)' }}>
                            <span className="phone-prefix" style={{ padding: '0 12px' }}>🇮🇳 +91</span>
                            <input
                                className="input" type="tel" inputMode="numeric" maxLength={10} name="phone"
                                value={formData.phone}
                                onChange={e => handleChange({ target: { name: 'phone', value: e.target.value.replace(/\D/g, '') } })}
                                placeholder="9820471935" required
                                style={{ border: 'none', background: 'transparent', boxShadow: 'none' }}
                            />
                        </div>
                    </div>



                    <div className="confirm-phone-group" style={{ marginBottom: 24 }}>
                        <label>Set 4-Digit PIN</label>
                        <input
                            type="password" inputMode="numeric" className="input" maxLength={4} name="pin"
                            value={formData.pin}
                            onChange={e => handleChange({ target: { name: 'pin', value: e.target.value.replace(/\D/g, '') } })}
                            placeholder="••••" required
                        />
                    </div>

                    <div className="confirm-phone-group" style={{ marginBottom: 16 }}>
                        <label>Security Question</label>
                        <select
                            name="security_question"
                            className="input"
                            value={formData.security_question}
                            onChange={handleChange}
                            required
                            style={{ width: '100%', padding: '12px', borderRadius: '12px', border: '1px solid var(--border)', background: 'var(--surface)', color: 'var(--text)' }}
                        >
                            <option value="What was the name of your first pet?">What was the name of your first pet?</option>
                            <option value="What is your mother's maiden name?">What is your mother's maiden name?</option>
                            <option value="What was the name of your first school?">What was the name of your first school?</option>
                            <option value="In which city were you born?">In which city were you born?</option>
                            <option value="What is your favorite food?">What is your favorite food?</option>
                        </select>
                    </div>

                    <div className="confirm-phone-group" style={{ marginBottom: 24 }}>
                        <label>Security Answer</label>
                        <input
                            type="text"
                            name="security_answer"
                            className="input"
                            value={formData.security_answer}
                            onChange={handleChange}
                            placeholder="Your answer (case insensitive)"
                            required
                            maxLength={100}
                        />
                    </div>

                    <motion.button
                        type="submit" className="btn btn-primary" disabled={loading} whileTap={{ scale: 0.98 }}
                        style={{ width: '100%', justifyContent: 'center', padding: '14px', fontSize: 16 }}
                    >
                        {loading ? 'Creating...' : 'Sign up'}
                    </motion.button>
                </form>
                )}

                <div style={{ textAlign: 'center', marginTop: 24, fontSize: 14 }}>
                    <span style={{ color: 'var(--text-muted)' }}>Already have an account? </span>
                    <Link to="/login" style={{ color: 'var(--primary)', fontWeight: 600, textDecoration: 'none' }}>Log in</Link>
                </div>
            </motion.div>
        </div>
    )
}
