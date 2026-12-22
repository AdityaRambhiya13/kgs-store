import { Link, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'

export default function PrivacyPolicy() {
  const navigate = useNavigate()

  return (
    <div style={{ background: 'var(--bg, #f2f4f6)', color: 'var(--text, #1c1c1c)', minHeight: '100vh', padding: '28px 16px 64px' }}>
      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        style={{
          maxWidth: 820,
          margin: '0 auto',
          background: '#ffffff',
          borderRadius: 20,
          padding: '28px 24px',
          boxShadow: '0 8px 32px rgba(0,0,0,0.06)',
          border: '1px solid rgba(0,0,0,0.06)',
          lineHeight: 1.65,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 20 }}>
          <button
            onClick={() => navigate(-1)}
            className="btn btn-ghost"
            style={{ padding: '8px 14px', fontSize: 13, fontWeight: 600 }}
          >
            ← Back
          </button>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <Link to="/terms" style={{ padding: '6px 12px', borderRadius: 999, fontSize: 12, fontWeight: 700, textDecoration: 'none', background: '#f1f5f9', color: '#475569' }}>Terms</Link>
            <Link to="/refund-policy" style={{ padding: '6px 12px', borderRadius: 999, fontSize: 12, fontWeight: 700, textDecoration: 'none', background: '#f1f5f9', color: '#475569' }}>Refunds</Link>
            <Link to="/faq" style={{ padding: '6px 12px', borderRadius: 999, fontSize: 12, fontWeight: 700, textDecoration: 'none', background: '#f1f5f9', color: '#475569' }}>FAQ</Link>
          </div>
        </div>

        <h1 style={{ fontSize: '1.85rem', fontWeight: 800, color: '#0f172a', marginBottom: 6 }}>Privacy Policy</h1>
        <p style={{ fontSize: 13, color: '#64748b', marginBottom: 24 }}>Last Updated: December 2026 · Ketan General Stores</p>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 20, fontSize: 14.5, color: '#334155' }}>
          <section>
            <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>1. Data We Collect</h2>
            <p>We collect only the information needed to fulfill and support your orders:</p>
            <ul style={{ paddingLeft: 20, marginTop: 8 }}>
              <li>Name, mobile phone number, and optional email (account identification &amp; order updates).</li>
              <li>Delivery address (when you choose home delivery).</li>
              <li>Order history, favorites, and delivery preferences.</li>
            </ul>
          </section>

          <section>
            <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>2. How We Use Your Data</h2>
            <ul style={{ paddingLeft: 20, marginTop: 8 }}>
              <li>Preparing, delivering, and verifying your grocery orders (including 4-digit Delivery PIN).</li>
              <li>Handling support requests, cancellations, and UPI payment reconciliation.</li>
              <li>Securing your account with hashed 4-digit PIN authentication.</li>
            </ul>
          </section>

          <section>
            <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>3. Infrastructure &amp; Third-Party Processors</h2>
            <p>To run this online store reliably, minimal operational data may be processed by our hosting and infrastructure providers under encrypted HTTPS connections:</p>
            <ul style={{ paddingLeft: 20, marginTop: 8 }}>
              <li><strong>Supabase (PostgreSQL &amp; Storage):</strong> Stores product catalog, accounts, and orders.</li>
              <li><strong>Railway &amp; Vercel:</strong> Host our API server and web storefront.</li>
              <li><strong>Firebase / Email Delivery (optional):</strong> Used only when you opt in to notifications or PIN reset emails.</li>
            </ul>
            <p style={{ marginTop: 8 }}>We never sell or rent your personal phone number or address to advertisers or data brokers.</p>
          </section>

          <section>
            <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>4. Security Measures</h2>
            <ul style={{ paddingLeft: 20, marginTop: 8 }}>
              <li><strong>Transport Encryption:</strong> All traffic uses HTTPS/TLS.</li>
              <li><strong>PIN Protection:</strong> Account PINs are stored using one-way bcrypt cryptographic hashing.</li>
              <li><strong>Access Control:</strong> Admin dashboards and customer order lists require authenticated sessions.</li>
            </ul>
          </section>

          <section>
            <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>5. Your Rights &amp; Grievance Contact</h2>
            <p>Under applicable Indian data protection law (IT Act &amp; DPDP Act principles), you may request access to, correction of, or deletion of your personal account data at any time.</p>
            <p style={{ marginTop: 8 }}>
              <strong>Store &amp; Grievance Contact:</strong> Store Manager, Ketan General Stores, G3, G4, Vasant Chamber, Gupte Road, Dombivali (West) — 421202 · Phone:{' '}
              <a href="tel:+919987502271" style={{ color: '#2563eb', fontWeight: 700, textDecoration: 'none' }}>+91 99875 02271</a>
              {' '}·{' '}
              <a href="https://wa.me/919987502271" target="_blank" rel="noopener noreferrer" style={{ color: '#16a34a', fontWeight: 700, textDecoration: 'none' }}>WhatsApp Support</a>.
            </p>
          </section>
        </div>
      </motion.div>
    </div>
  )
}
