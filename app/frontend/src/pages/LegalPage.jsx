import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { motion } from 'framer-motion'

const TABS = [
  { id: 'terms', label: 'Terms & Conditions', path: '/terms' },
  { id: 'refund', label: 'Cancellation & Refunds', path: '/refund-policy' },
  { id: 'faq', label: 'FAQ', path: '/faq' },
]

const FAQS = [
  {
    q: 'Where do you deliver?',
    a: 'We currently deliver across Dombivali (West & nearby areas) directly from our store at G3, G4, Vasant Chamber, Gupte Road, Dombivali (West) — 421202.',
  },
  {
    q: 'What are the store timings?',
    a: 'We are open Monday to Sunday from 9:00 AM to 10:00 PM.',
  },
  {
    q: 'Which payment methods are supported?',
    a: 'You can pay via Cash on Delivery (COD) or scan our UPI QR code. Online UPI orders are manually verified by the store before dispatch.',
  },
  {
    q: 'How do I cancel an order?',
    a: 'Open My Orders and tap "Cancel Order" while the order status is still Processing. Once packed or out for delivery, please call or WhatsApp the store directly.',
  },
  {
    q: 'What if an item is damaged, expired, or missing?',
    a: 'Contact us within 24 hours of delivery on phone or WhatsApp (+91 99875 02271) with your Order Token and a photo of the item for a quick replacement or refund.',
  },
  {
    q: 'How does the Delivery PIN/OTP work?',
    a: 'Share the 4-digit Delivery PIN shown on your order tracking screen only when your order physically arrives at your doorstep.',
  },
]

export default function LegalPage({ page = 'terms' }) {
  const navigate = useNavigate()
  const [openFaq, setOpenFaq] = useState(0)

  const title =
    page === 'refund'
      ? 'Cancellation & Refund Policy'
      : page === 'faq'
      ? 'Frequently Asked Questions'
      : 'Terms & Conditions'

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
            {TABS.map(t => (
              <Link
                key={t.id}
                to={t.path}
                style={{
                  padding: '6px 12px',
                  borderRadius: 999,
                  fontSize: 12,
                  fontWeight: 700,
                  textDecoration: 'none',
                  background: page === t.id ? '#2563eb' : '#f1f5f9',
                  color: page === t.id ? '#fff' : '#475569',
                }}
              >
                {t.label}
              </Link>
            ))}
          </div>
        </div>

        <h1 style={{ fontSize: '1.85rem', fontWeight: 800, color: '#0f172a', marginBottom: 6 }}>{title}</h1>
        <p style={{ fontSize: 13, color: '#64748b', marginBottom: 24 }}>Ketan General Stores · Dombivali (West) — 421202</p>

        {page === 'terms' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20, fontSize: 14.5, color: '#334155' }}>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>1. Ordering &amp; Pricing</h2>
              <p>All product prices are listed in Indian Rupees (INR) and are subject to change based on market availability and updated MRP. Final payable amounts are calculated and confirmed by the server when your order is placed.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>2. Delivery &amp; Pickup</h2>
              <p>We offer local home delivery across Dombivali and in-store pickup at G3, G4, Vasant Chamber, Gupte Road. Please ensure someone is available to receive the order and provide the 4-digit Delivery PIN upon handover.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>3. Payments</h2>
              <p>Customers may choose Cash on Delivery (COD) or UPI transfer. Orders placed via UPI are prepared once payment receipt is verified by store staff.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>4. Account Responsibility</h2>
              <p>You are responsible for keeping your 4-digit account PIN confidential. Please inform the store promptly if you suspect unauthorized access to your account.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>5. Statutory Notice</h2>
              <p>For store registration details (FSSAI / GSTIN) or official invoices, please ask at our billing counter or contact us using the support details below.</p>
            </section>
          </div>
        )}

        {page === 'refund' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20, fontSize: 14.5, color: '#334155' }}>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>1. Order Cancellation</h2>
              <p>You can cancel an order directly from <strong>My Orders</strong> while its status is <strong>Processing</strong>. Once an order is marked Ready for Pickup or out for delivery, please call us immediately to request cancellation.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>2. Damaged, Wrong, or Missing Items</h2>
              <p>If any item is damaged, expired, incorrect, or missing upon delivery, notify us within <strong>24 hours</strong> with your Order Token and a photo on WhatsApp. We will arrange a replacement or refund for the affected item.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>3. Refund Timeline</h2>
              <p>Approved UPI refunds are processed manually back to the original UPI account within <strong>2–5 business days</strong>. Rejected/unverified UPI payments are not charged; if money was debited by your bank, please share your UTR number so we can reconcile immediately.</p>
            </section>
            <section>
              <h2 style={{ fontSize: 17, fontWeight: 700, color: '#1d4ed8', marginBottom: 6 }}>4. Non-Returnable Items</h2>
              <p>Opened food packs, perishable dairy/bread items (unless damaged or expired on arrival), and personal hygiene products cannot be returned after acceptance.</p>
            </section>
          </div>
        )}

        {page === 'faq' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {FAQS.map((item, idx) => {
              const isOpen = openFaq === idx
              return (
                <div
                  key={idx}
                  style={{
                    border: '1px solid #e2e8f0',
                    borderRadius: 12,
                    overflow: 'hidden',
                    background: isOpen ? '#f8fafc' : '#fff',
                  }}
                >
                  <button
                    onClick={() => setOpenFaq(isOpen ? -1 : idx)}
                    aria-expanded={isOpen}
                    style={{
                      width: '100%',
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      padding: '14px 16px',
                      background: 'transparent',
                      border: 'none',
                      cursor: 'pointer',
                      textAlign: 'left',
                      fontSize: 14.5,
                      fontWeight: 700,
                      color: '#0f172a',
                    }}
                  >
                    <span>{item.q}</span>
                    <span style={{ fontSize: 18, color: '#2563eb', marginLeft: 12 }}>{isOpen ? '−' : '+'}</span>
                  </button>
                  {isOpen && (
                    <div style={{ padding: '0 16px 14px', fontSize: 14, color: '#475569' }}>
                      {item.a}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        )}

        <div style={{ marginTop: 28, paddingTop: 20, borderTop: '1px solid #e2e8f0', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ fontSize: 13.5, color: '#475569' }}>
            Need help? Call{' '}
            <a href="tel:+919987502271" style={{ color: '#2563eb', fontWeight: 700, textDecoration: 'none' }}>+91 99875 02271</a>
            {' '}or{' '}
            <a href="https://wa.me/919987502271" target="_blank" rel="noopener noreferrer" style={{ color: '#16a34a', fontWeight: 700, textDecoration: 'none' }}>WhatsApp us</a>.
          </div>
          <Link to="/privacy" style={{ fontSize: 13, color: '#2563eb', fontWeight: 600, textDecoration: 'none' }}>Privacy Policy →</Link>
        </div>
      </motion.div>
    </div>
  )
}
