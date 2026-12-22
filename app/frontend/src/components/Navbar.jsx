import { useState, useEffect, useRef } from 'react'
import { useCart } from '../CartContext'
import { useAuth } from '../AuthContext'
import { motion, AnimatePresence } from 'framer-motion'
import { useNavigate } from 'react-router-dom'
import { getCategories } from '../api'

const SEARCH_CATEGORIES = [
  { name: 'Atta, Rice & Dal',           emoji: '🌾' },
  { name: 'Masala & Dry Fruits',        emoji: '🌶️' },
  { name: 'Snacks & Munchies',          emoji: '🍿' },
  { name: 'Sweet Tooth',                emoji: '🍭' },
  { name: 'Cleaning Essentials',        emoji: '🧼' },
  { name: 'Instant & Frozen Food',      emoji: '🍜' },
  { name: 'Dairy & Bread',              emoji: '🥛' },
  { name: 'Personal Care',              emoji: '💄' },
  { name: 'Cold Drinks & Juices',       emoji: '🥤' },
  { name: 'Wellness',                  emoji: '💊' },
  { name: 'Tea, Coffee & Health Drinks',emoji: '☕' },
  { name: 'Home & Lifestyle',           emoji: '🏠' },
  { name: 'Pooja Needs',                emoji: '🪔' },
  { name: 'Miscellaneous',              emoji: '📦' },
]

export default function Navbar({ searchQuery, onSearchChange, onCategorySelect }) {
  const [categories, setCategories] = useState(SEARCH_CATEGORIES)

  useEffect(() => {
    let active = true
    getCategories()
      .then(data => {
        if (active && Array.isArray(data) && data.length > 0) {
          setCategories(data.map(c => ({
            name: c.name,
            emoji: c.emoji || '📦'
          })))
        }
      })
      .catch(err => console.error("Error fetching categories for Navbar:", err))
    return () => { active = false }
  }, [])
  const { cartCount, setCartOpen, lastAddedAt } = useCart()
  const { user } = useAuth()
  const navigate = useNavigate()
  const [locationName, setLocationName] = useState(() => localStorage.getItem('kgs_area_label') || 'Dombivli (W)')
  const [locationOpen, setLocationOpen] = useState(false)
  const [searchFocused, setSearchFocused] = useState(false)
  const [voiceListening, setVoiceListening] = useState(false)
  const searchWrapRef = useRef(null)
  const speechSupported = typeof window !== 'undefined' && !!(window.SpeechRecognition || window.webkitSpeechRecognition)

  const handleVoiceSearch = () => {
    if (!speechSupported || voiceListening) return
    try {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition
      const rec = new SR()
      rec.lang = 'en-IN'
      rec.interimResults = false
      rec.maxAlternatives = 1
      setVoiceListening(true)
      rec.onresult = (evt) => {
        const spoken = evt.results?.[0]?.[0]?.transcript || ''
        if (spoken && onSearchChange) onSearchChange(spoken.trim())
      }
      rec.onerror = () => setVoiceListening(false)
      rec.onend = () => setVoiceListening(false)
      rec.start()
    } catch {
      setVoiceListening(false)
    }
  }

  const AREA_PRESETS = [
    { label: 'Dombivli (W) · 421202', pin: '421202' },
    { label: 'Dombivli (E) · 421201', pin: '421201' },
    { label: 'MIDC / Manpada · 421203', pin: '421203' },
    { label: 'Store Pickup (Free)', pin: 'pickup' },
  ]
  const selectArea = (label) => {
    const short = label.split(' · ')[0]
    setLocationName(short)
    localStorage.setItem('kgs_area_label', short)
    setLocationOpen(false)
  }

  // Geolocation is only requested on explicit user click (never auto-prompted on load)
  const handleDetectLocation = () => {
    if (!("geolocation" in navigator)) return
    navigator.geolocation.getCurrentPosition(async (position) => {
      try {
        const { latitude, longitude } = position.coords
        const res = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${latitude}&lon=${longitude}&zoom=10&addressdetails=1`)
        const data = await res.json()
        if (data.address) {
          const city = data.address.city || data.address.town || data.address.village || data.address.suburb || 'My Location'
          setLocationName(city)
        }
      } catch (err) {
        console.error("Location fetch failed:", err)
      }
    }, () => {})
  }

  // Close dropdown when clicking outside
  useEffect(() => {
    const handler = (e) => {
      if (searchWrapRef.current && !searchWrapRef.current.contains(e.target)) {
        setSearchFocused(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  const handleCategoryClick = (catName) => {
    if (onCategorySelect) onCategorySelect(catName)
    if (onSearchChange) onSearchChange('')
    setSearchFocused(false)
  }

  // Whether to show category dropdown
  const showCategoryDropdown = searchFocused && !(searchQuery && searchQuery.trim())

  return (
    <nav className="navbar">
      <div className="navbar-inner">
        {/* Row 1: logo + location + actions */}
        <div className="nav-top-row">

          {/* Left group: Logo + Location */}
          <div className="nav-left">
            <div className="nav-logo" onClick={() => navigate('/')} style={{ cursor: 'pointer' }}>
              <img src="/icon-192.png" alt="Ketan Stores" className="nav-logo-img" />
              <span className="nav-logo-text">Ketan Stores</span>
            </div>

            {/* Location selector */}
            <button
              type="button"
              className="nav-location-btn"
              style={{ minHeight: '44px' }}
              onClick={() => setLocationOpen(o => !o)}
              aria-expanded={locationOpen}
              aria-label="Choose delivery area"
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z"/><circle cx="12" cy="10" r="3"/></svg>
              <span className="nav-location-text">
                <span className="nav-location-label">Deliver to</span>
                <span className="nav-location-name">{locationName}</span>
              </span>
              <svg className="nav-location-chevron" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><polyline points="6 9 12 15 18 9"/></svg>
            </button>
            {locationOpen && (
              <div
                role="dialog"
                aria-label="Select Dombivli delivery area"
                style={{
                  position: 'fixed', top: 68, left: 16, right: 16, maxWidth: 320, zIndex: 1200,
                  background: '#fff', borderRadius: 14, border: '1px solid #e2e8f0',
                  boxShadow: '0 12px 32px rgba(15,23,42,0.16)', padding: 12,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                  <strong style={{ fontSize: 13, color: '#0f172a' }}>Select Area / Pickup</strong>
                  <button type="button" onClick={() => setLocationOpen(false)} aria-label="Close area menu" style={{ border: 'none', background: 'none', fontSize: 16, cursor: 'pointer', color: '#64748b' }}>✕</button>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {AREA_PRESETS.map(a => (
                    <button
                      key={a.label}
                      type="button"
                      onClick={() => selectArea(a.label)}
                      style={{
                        textAlign: 'left', padding: '9px 12px', borderRadius: 10, border: '1px solid #e2e8f0',
                        background: locationName === a.label.split(' · ')[0] ? '#eff6ff' : '#f8fafc',
                        color: locationName === a.label.split(' · ')[0] ? '#1d4ed8' : '#334155',
                        fontSize: 13, fontWeight: 600, cursor: 'pointer',
                      }}
                    >
                      {a.pin === 'pickup' ? '🏪 ' : '📍 '}{a.label}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => { handleDetectLocation(); setLocationOpen(false) }}
                    style={{ textAlign: 'left', padding: '8px 12px', borderRadius: 10, border: 'none', background: 'transparent', color: '#2563eb', fontSize: 12.5, fontWeight: 700, cursor: 'pointer' }}
                  >
                    📡 Use my current location
                  </button>
                </div>
              </div>
            )}
          </div>

          {/* Right: Profile + Favorite + Cart */}
          <div className="nav-actions">
            {user ? (
              <>
                <motion.button
                  className="icon-btn"
                  whileTap={{ scale: 0.88 }}
                  onClick={() => navigate('/profile')}
                  title="My Profile"
                >
                  <svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
                </motion.button>

                <motion.button
                  className="icon-btn nav-fav-btn"
                  whileTap={{ scale: 0.88 }}
                  onClick={() => navigate('/favorites')}
                  title="My Favorites"
                >
                  <svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="currentColor"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
                </motion.button>
              </>
            ) : (
              <motion.button
                className="btn btn-primary nav-login-btn"
                whileTap={{ scale: 0.88 }}
                onClick={() => navigate('/login')}
              >
                👤 Login
              </motion.button>
            )}

            <motion.button
              className="nav-cart-btn icon-btn"
              whileTap={{ scale: 0.92 }}
              onClick={() => setCartOpen(true)}
              title="Open cart"
              key={lastAddedAt}
              animate={lastAddedAt > 0
                ? { scale: [1, 1.32, 0.9, 1.12, 1], rotate: [0, -8, 6, -4, 0] }
                : {}}
              transition={{ duration: 0.45, ease: 'easeOut' }}
              style={{ position: 'relative' }}
            >
              <svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="9" cy="21" r="1"/><circle cx="20" cy="21" r="1"/><path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6"/></svg>
              {cartCount > 0 && (
                <motion.span
                  key={cartCount}
                  className="cart-badge"
                  initial={{ scale: 0 }}
                  animate={{ scale: 1 }}
                  transition={{ type: 'spring', stiffness: 500, damping: 25 }}
                >
                  {cartCount}
                </motion.span>
              )}
            </motion.button>
          </div>
        </div>

        {/* Row 2: Search bar (only on catalog page) with category dropdown */}
        {searchQuery !== undefined && (
          <div className="nav-search-row">
            <div className="nav-search-wrap" ref={searchWrapRef}>
              <svg className="nav-search-icon-svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
              <input
                type="text"
                className="nav-search-input"
                placeholder="Search atta, kanda, milk, ghee…"
                value={searchQuery || ''}
                onChange={e => onSearchChange(e.target.value)}
                onFocus={() => setSearchFocused(true)}
                onBlur={() => setTimeout(() => setSearchFocused(false), 150)}
              />
              {speechSupported && !searchQuery && (
                <button
                  type="button"
                  onClick={handleVoiceSearch}
                  aria-label="Voice search"
                  title="Search by voice (English / Hindi / Marathi)"
                  style={{
                    border: 'none', background: voiceListening ? '#fee2e2' : 'transparent',
                    color: voiceListening ? '#dc2626' : '#475569', cursor: 'pointer',
                    padding: '6px 8px', borderRadius: 999, fontSize: 16, minWidth: 36, minHeight: 36,
                    display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                  }}
                >
                  {voiceListening ? '🔴' : '🎤'}
                </button>
              )}
              {searchQuery && (
                <button className="nav-search-clear" onClick={() => { onSearchChange(''); setSearchFocused(true) }}>✕</button>
              )}

              {/* Category dropdown on search focus */}
              <AnimatePresence>
                {showCategoryDropdown && (
                  <motion.div
                    className="search-category-dropdown"
                    initial={{ opacity: 0, y: -8, scaleY: 0.95 }}
                    animate={{ opacity: 1, y: 0, scaleY: 1 }}
                    exit={{ opacity: 0, y: -8, scaleY: 0.95 }}
                    transition={{ duration: 0.18 }}
                  >
                    <p className="search-dropdown-label">Browse Categories</p>
                    <div className="search-dropdown-grid">
                      {categories.map(cat => (
                        <button
                          key={cat.name}
                          className="search-dropdown-cat-btn"
                          onMouseDown={(e) => { e.preventDefault(); handleCategoryClick(cat.name) }}
                        >
                          <span className="search-dropdown-emoji">{cat.emoji}</span>
                          <span>{cat.name}</span>
                        </button>
                      ))}
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>
        )}
      </div>

      {/* Trust strip — COD + payment icons below navbar */}
      <div className="navbar-trust-strip">
        <span className="trust-chip trust-chip-cod">
          <span className="trust-chip-cod-dot" />
          Cash on Delivery
        </span>
        <span className="trust-chip trust-chip-delivery">
          ⚡ Express Delivery
        </span>
        <span className="trust-chip trust-chip-secure">
          🔒 Secure Payments
        </span>
        <span className="navbar-payment-pills">
          <span className="payment-icon-pill upi">UPI</span>
          <span className="payment-icon-pill gpay">GPay</span>
          <span className="payment-icon-pill cash">COD</span>
        </span>
      </div>
    </nav>
  )
}
