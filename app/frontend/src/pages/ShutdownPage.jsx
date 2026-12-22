import { useState, useEffect } from 'react'
import { motion } from 'framer-motion'

export default function ShutdownPage({ status, onCheckAgain, isChecking = false }) {
  const [countdown, setCountdown] = useState(20)

  useEffect(() => {
    const timer = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          if (onCheckAgain) onCheckAgain()
          return 20
        }
        return prev - 1
      })
    }, 1000)
    return () => clearInterval(timer)
  }, [onCheckAgain])

  const title = status?.title || 'Store Temporarily Paused'
  const message = status?.message || "We're restocking or performing quick maintenance. Please check back shortly!"

  return (
    <div style={{
      minHeight: '100vh',
      width: '100%',
      display: 'flex',
      flexDirection: 'column',
      justifyContent: 'center',
      alignItems: 'center',
      padding: '24px 16px',
      background: 'linear-gradient(180deg, #f8fafc 0%, #eff6ff 100%)',
      color: '#1e293b',
      position: 'relative',
      overflow: 'hidden',
    }}>
      <motion.div
        initial={{ opacity: 0, y: 18 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4, ease: 'easeOut' }}
        style={{
          width: '100%',
          maxWidth: '520px',
          background: '#ffffff',
          border: '1px solid rgba(37, 99, 235, 0.12)',
          borderRadius: '24px',
          padding: '40px 28px',
          boxShadow: '0 20px 50px -15px rgba(15, 23, 42, 0.12)',
          textAlign: 'center',
        }}
      >
        <div style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: '8px',
          padding: '6px 14px',
          borderRadius: '999px',
          background: '#eff6ff',
          border: '1px solid #bfdbfe',
          marginBottom: '24px',
        }}>
          <span style={{ fontSize: '16px' }}>🌾</span>
          <span style={{ fontSize: '12px', fontWeight: 700, color: '#1d4ed8', letterSpacing: '0.4px' }}>
            KETAN GENERAL STORES · DOMBIVALI
          </span>
        </div>

        <motion.div
          animate={{ rotate: [0, 6, -6, 0] }}
          transition={{ repeat: Infinity, duration: 4, ease: 'easeInOut' }}
          style={{
            width: '76px',
            height: '76px',
            borderRadius: '22px',
            background: 'linear-gradient(135deg, #2563eb 0%, #3b82f6 100%)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: '36px',
            margin: '0 auto 22px',
            boxShadow: '0 12px 24px -6px rgba(37, 99, 235, 0.35)',
          }}
        >
          🛠️
        </motion.div>

        <h1 style={{ fontSize: '26px', fontWeight: 800, color: '#0f172a', lineHeight: 1.3, marginBottom: '12px' }}>
          {title}
        </h1>

        <p style={{ fontSize: '15px', lineHeight: 1.6, color: '#475569', maxWidth: '420px', margin: '0 auto 28px' }}>
          {message}
        </p>

        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '12px' }}>
          <button
            onClick={() => {
              setCountdown(20)
              if (onCheckAgain) onCheckAgain()
            }}
            disabled={isChecking}
            className="btn btn-primary"
            style={{
              padding: '13px 26px',
              borderRadius: '999px',
              fontSize: '15px',
              fontWeight: 700,
              cursor: isChecking ? 'default' : 'pointer',
              opacity: isChecking ? 0.75 : 1,
            }}
          >
            <motion.span
              animate={isChecking ? { rotate: 360 } : {}}
              transition={isChecking ? { repeat: Infinity, duration: 1, ease: 'linear' } : {}}
              style={{ display: 'inline-block', marginRight: 8 }}
            >
              🔄
            </motion.span>
            {isChecking ? 'Checking Store Status...' : "Check If We're Back"}
          </button>

          <span style={{ fontSize: '12px', color: '#64748b', fontWeight: 500 }}>
            Auto-checking in <strong style={{ color: '#1e293b' }}>{countdown}s</strong>
          </span>

          <div style={{
            marginTop: '16px',
            paddingTop: '16px',
            borderTop: '1px solid #e2e8f0',
            width: '100%',
            display: 'flex',
            justifyContent: 'center',
            gap: '16px',
            flexWrap: 'wrap',
            fontSize: '13.5px',
          }}>
            <a href="tel:+919987502271" style={{ color: '#2563eb', fontWeight: 700, textDecoration: 'none' }}>
              📞 +91 99875 02271
            </a>
            <a
              href="https://wa.me/919987502271"
              target="_blank"
              rel="noopener noreferrer"
              style={{ color: '#16a34a', fontWeight: 700, textDecoration: 'none' }}
            >
              💬 WhatsApp Store
            </a>
          </div>
        </div>
      </motion.div>
    </div>
  )
}
