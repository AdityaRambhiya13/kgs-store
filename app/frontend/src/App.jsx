import React, { useState, useEffect, useCallback, lazy, Suspense } from 'react'
import { Routes, Route, useLocation, Navigate, Link } from 'react-router-dom'
import { AnimatePresence, motion, MotionConfig } from 'framer-motion'
import { useAuth } from './AuthContext'
import { FavoritesProvider } from './FavoritesContext'
import { adminLogin, getStoreStatus } from './api'
import ShutdownPage from './pages/ShutdownPage'

// Lazy loaded pages
const CatalogPage = lazy(() => import('./pages/CatalogPage'))
const ConfirmPage = lazy(() => import('./pages/ConfirmPage'))
const StatusPage = lazy(() => import('./pages/StatusPage'))
const AdminPage = lazy(() => import('./pages/AdminPage'))
const OrderHistoryPage = lazy(() => import('./pages/OrderHistoryPage'))
const ProfilePage = lazy(() => import('./pages/ProfilePage'))
const FavoritesPage = lazy(() => import('./pages/FavoritesPage'))
const LoginPage = lazy(() => import('./pages/LoginPage'))
const SignupPage = lazy(() => import('./pages/SignupPage'))
const ForgotPinPage = lazy(() => import('./pages/ForgotPinPage'))
const ResetPinPage = lazy(() => import('./pages/ResetPinPage'))
const ImageMapper = lazy(() => import('./pages/ImageMapper'))
const CategoryMapper = lazy(() => import('./pages/CategoryMapper'))
const ProductRenamer = lazy(() => import('./pages/ProductRenamer'))
const PrintBillPage = lazy(() => import('./pages/PrintBillPage'))
const UPIPaymentPage = lazy(() => import('./pages/UPIPaymentPage'))
const PrivacyPolicy = lazy(() => import('./pages/PrivacyPolicy'))
const LegalPage = lazy(() => import('./pages/LegalPage'))
const ListsPage = lazy(() => import('./pages/ListsPage'))

import CartPanel from './components/CartPanel'
import MobileCartBar from './components/MobileCartBar'
import Navbar from './components/Navbar'
import Footer from './components/Footer'
import BottomNav from './components/BottomNav'
import InstallPrompt from './components/InstallPrompt'
import OfflineBanner from './components/OfflineBanner'

// Page transition variants — slide-in from bottom, fade out
const pageVariants = {
  initial: { opacity: 0, y: 18 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.28, ease: [0.22, 1, 0.36, 1] } },
  exit:    { opacity: 0, y: -8,  transition: { duration: 0.18, ease: [0.4, 0, 1, 1] } },
}

function PageTransition({ children }) {
  return (
    <motion.div
      variants={pageVariants}
      initial="initial"
      animate="animate"
      exit="exit"
      style={{ width: '100%', minHeight: 0 }}
    >
      {children}
    </motion.div>
  )
}

function ProtectedRoute({ children }) {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) return null
  if (!user) return <Navigate to="/login" state={{ from: location }} replace />
  return children
}

function PageLoader() {
  return (
    <div style={{
      display: 'flex',
      flexDirection: 'column',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '70vh',
      gap: '16px'
    }}>
      <div style={{
        width: '40px',
        height: '40px',
        borderRadius: '50%',
        border: '3px solid rgba(37, 99, 235, 0.1)',
        borderTopColor: '#2563eb',
        animation: 'spin 1s linear infinite'
      }} />
      <span style={{ color: '#94a3b8', fontSize: '14px', fontWeight: 500 }}>Loading...</span>
      <style>{`
        @keyframes spin {
          to { transform: rotate(360deg); }
        }
      `}</style>
    </div>
  )
}

function isValidAdminToken(token) {
  if (!token) return false
  try {
    const parts = token.split('.')
    if (parts.length !== 3) return false
    const b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const padded = b64.padEnd(b64.length + ((4 - (b64.length % 4)) % 4), '=')
    const payload = JSON.parse(atob(padded))
    if (payload.role !== 'admin') return false
    if (!payload.exp || payload.exp * 1000 <= Date.now()) return false
    return true
  } catch {
    return false
  }
}

class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }
  static getDerivedStateFromError() {
    return { hasError: true }
  }
  componentDidCatch(error) {
    console.error('UI ErrorBoundary caught:', error)
  }
  render() {
    if (this.state.hasError) {
      return (
        <div style={{ minHeight: '70vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 24 }}>
          <div style={{ maxWidth: 420, background: '#fff', borderRadius: 20, padding: 28, textAlign: 'center', border: '1px solid #e2e8f0' }}>
            <h2 style={{ fontSize: 20, fontWeight: 800, marginBottom: 8 }}>Something went wrong</h2>
            <p style={{ fontSize: 14, color: '#64748b', marginBottom: 18 }}>Please refresh the page to continue shopping.</p>
            <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>Reload Page</button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

function ScrollToTop() {
  const { pathname } = useLocation()
  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' })
    const titles = {
      '/confirm': 'Checkout — Ketan General Stores',
      '/orders': 'My Orders — Ketan General Stores',
      '/profile': 'My Profile — Ketan General Stores',
      '/favorites': 'Favorites — Ketan General Stores',
      '/lists': 'Monthly Baskets — Ketan General Stores',
      '/login': 'Login — Ketan General Stores',
      '/signup': 'Sign Up — Ketan General Stores',
      '/forgot-pin': 'Forgot PIN — Ketan General Stores',
      '/reset-pin': 'Reset PIN — Ketan General Stores',
      '/pay/upi': 'UPI Payment — Ketan General Stores',
      '/privacy': 'Privacy Policy — Ketan General Stores',
      '/terms': 'Terms & Conditions — Ketan General Stores',
      '/refund-policy': 'Refund Policy — Ketan General Stores',
      '/faq': 'FAQ — Ketan General Stores',
    }
    if (pathname.startsWith('/status/')) document.title = 'Order Status — Ketan General Stores'
    else if (titles[pathname]) document.title = titles[pathname]
  }, [pathname])
  return null
}

function AdminRoute({ children }) {
  const [authed, setAuthed] = useState(() => {
    const token = localStorage.getItem('adminToken')
    if (isValidAdminToken(token)) return true
    if (token) localStorage.removeItem('adminToken')
    return false
  })
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const onAuthError = () => {
      localStorage.removeItem('adminToken')
      setAuthed(false)
      setError('Session expired. Please sign in again.')
    }
    window.addEventListener('admin-auth-error', onAuthError)
    return () => window.removeEventListener('admin-auth-error', onAuthError)
  }, [])

  const handleLogin = async (e) => {
    e?.preventDefault()
    setError('')
    setLoading(true)
    try {
      const res = await adminLogin(password.trim())
      localStorage.setItem('adminToken', res.access_token)
      setAuthed(true)
    } catch (err) {
      setError(err.message || 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  if (authed) return children

  return (
    <div style={{
      display: 'flex',
      alignItems: 'center',
      justifyContent: 'center',
      minHeight: '100vh',
      background: '#0b0f1a',
      padding: '20px'
    }}>
      <div style={{
        background: 'rgba(30, 41, 59, 0.7)',
        backdropFilter: 'blur(16px)',
        border: '1px solid rgba(255, 255, 255, 0.1)',
        borderRadius: '24px',
        padding: '32px',
        width: '100%',
        maxWidth: '400px',
        textAlign: 'center',
        boxShadow: '0 20px 25px -5px rgba(0,0,0,0.5)'
      }}>
        <div style={{ fontSize: '40px', marginBottom: '16px' }}>🔐</div>
        <h2 style={{ color: '#fff', fontSize: '20px', fontWeight: 800, marginBottom: '8px' }}>Admin Verification</h2>
        <p style={{ color: '#94a3b8', fontSize: '13px', marginBottom: '24px' }}>Please enter admin password to access this page.</p>
        <form onSubmit={handleLogin}>
          <input
            type="password"
            placeholder="Admin Password"
            value={password}
            onChange={e => setPassword(e.target.value)}
            style={{
              width: '100%',
              padding: '12px 16px',
              borderRadius: '12px',
              border: '1px solid rgba(255, 255, 255, 0.1)',
              background: 'rgba(15, 23, 42, 0.6)',
              color: '#fff',
              outline: 'none',
              fontSize: '14px',
              marginBottom: '16px'
            }}
            autoFocus
          />
          {error && <p style={{ color: '#ef4444', fontSize: '13px', marginBottom: '16px' }}>⚠️ {error}</p>}
          <button
            type="submit"
            disabled={loading}
            style={{
              width: '100%',
              padding: '12px',
              borderRadius: '12px',
              background: '#2563eb',
              color: '#fff',
              border: 'none',
              fontWeight: 'bold',
              cursor: 'pointer',
              opacity: loading ? 0.7 : 1
            }}
          >
            {loading ? 'Verifying...' : 'Verify'}
          </button>
        </form>
      </div>
    </div>
  )
}

// Allow normal back navigation across pages in standalone PWA mode.
function usePWABackGuard() {
  // Disabled unconditional popstate re-push which trapped users on sub-pages.
}

export default function App() {
  const location = useLocation()
  const [searchQuery, setSearchQuery] = useState('')
  const [navCategory, setNavCategory] = useState(null)

  // Store shutdown / maintenance state
  const [storeStatus, setStoreStatus] = useState({
    is_shutdown: false,
    title: '',
    message: ''
  })
  const [statusChecking, setStatusChecking] = useState(false)

  usePWABackGuard()

  const fetchStoreStatus = useCallback(async () => {
    try {
      setStatusChecking(true)
      const data = await getStoreStatus()
      if (data && typeof data.is_shutdown === 'boolean') {
        setStoreStatus(data)
      }
    } catch (err) {
      if (err.message !== 'Not Found' && !err.message?.includes('404')) {
        console.error("Failed to fetch store status:", err)
      }
    } finally {
      setStatusChecking(false)
    }
  }, [])

  useEffect(() => {
    fetchStoreStatus()
    const interval = setInterval(fetchStoreStatus, 20000)
    return () => clearInterval(interval)
  }, [fetchStoreStatus])

  // Real-time WebSocket connection to receive instant shutdown updates
  useEffect(() => {
    let ws = null
    try {
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      let host = window.location.host
      const apiUrl = import.meta.env.VITE_API_URL
      if (apiUrl) {
        try {
          const u = new URL(apiUrl)
          host = u.host
        } catch {
          // keep default host
        }
      }
      ws = new WebSocket(`${protocol}//${host}/ws/customer`)
      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data)
          if (msg.type === 'store_status_changed') {
            setStoreStatus(prev => ({
              ...prev,
              is_shutdown: msg.is_shutdown,
              title: msg.title || prev.title,
              message: msg.message || prev.message
            }))
          }
        } catch {
          // ignore malformed ws payloads
        }
      }
    } catch {
      // websocket optional fallback
    }
    return () => {
      if (ws) ws.close()
    }
  }, [])

  // Hide Navbar/Cart on Auth and Admin pages
  const isAuthPage = ['/login', '/signup', '/forgot-pin', '/reset-pin'].includes(location.pathname) ||
                     location.pathname.startsWith('/manage-store') ||
                     location.pathname === '/admin/mapper' ||
                     location.pathname === '/admin/category-mapper' ||
                     location.pathname === '/admin/renamer' ||
                     location.pathname.startsWith('/admin/print/') ||
                     /^\/orders\/[^/]+\/bill/.test(location.pathname) ||
                     location.pathname.startsWith('/pay/')
  const showSearch = location.pathname === '/'

  const handleCategorySelect = (catName) => {
    setNavCategory(catName)
    setTimeout(() => setNavCategory(null), 100)
  }

  const isAdminRoute = location.pathname.startsWith('/manage-store') ||
                       location.pathname.startsWith('/admin')

  // If store is temporarily shut down and the visitor is not in admin portal, display the shutdown screen
  if (storeStatus.is_shutdown && !isAdminRoute) {
    return (
      <FavoritesProvider>
        <>
          <OfflineBanner />
          <ShutdownPage
            status={storeStatus}
            onCheckAgain={fetchStoreStatus}
            isChecking={statusChecking}
          />
        </>
      </FavoritesProvider>
    )
  }

  return (
    <MotionConfig reducedMotion="user">
    <FavoritesProvider>
      <>
        {!isAuthPage && (
          <Navbar
            searchQuery={showSearch ? searchQuery : undefined}
            onSearchChange={setSearchQuery}
            onCategorySelect={handleCategorySelect}
          />
        )}

        {/* Offline banner — always visible on connectivity loss */}
        <OfflineBanner />

        <ScrollToTop />
        <ErrorBoundary>
        <AnimatePresence mode="wait">
          <Suspense fallback={<PageLoader />}>
            <Routes location={location} key={location.pathname}>
              {/* Auth Routes */}
              <Route path="/login"      element={<PageTransition><LoginPage /></PageTransition>} />
              <Route path="/signup"     element={<PageTransition><SignupPage /></PageTransition>} />
              <Route path="/forgot-pin" element={<PageTransition><ForgotPinPage /></PageTransition>} />
              <Route path="/reset-pin"  element={<PageTransition><ResetPinPage /></PageTransition>} />

              {/* Protected Routes */}
              <Route path="/"        element={<PageTransition><CatalogPage searchQuery={searchQuery} navCategory={navCategory} /></PageTransition>} />
              <Route path="/confirm" element={<ProtectedRoute><PageTransition><ConfirmPage /></PageTransition></ProtectedRoute>} />
              <Route path="/status/:token" element={<ProtectedRoute><PageTransition><StatusPage /></PageTransition></ProtectedRoute>} />
              <Route path="/orders"    element={<ProtectedRoute><PageTransition><OrderHistoryPage /></PageTransition></ProtectedRoute>} />
              <Route path="/orders/:token/bill" element={<ProtectedRoute><PrintBillPage /></ProtectedRoute>} />
              <Route path="/profile"   element={<ProtectedRoute><PageTransition><ProfilePage /></PageTransition></ProtectedRoute>} />
              <Route path="/favorites" element={<ProtectedRoute><PageTransition><FavoritesPage /></PageTransition></ProtectedRoute>} />
              <Route path="/lists"     element={<ProtectedRoute><PageTransition><ListsPage /></PageTransition></ProtectedRoute>} />

              {/* Admin Routes */}
              <Route path="/manage-store-99"       element={<AdminRoute><AdminPage /></AdminRoute>} />
              <Route path="/admin/mapper"          element={<AdminRoute><ImageMapper /></AdminRoute>} />
              <Route path="/admin/category-mapper" element={<AdminRoute><CategoryMapper /></AdminRoute>} />
              <Route path="/admin/renamer"         element={<AdminRoute><ProductRenamer /></AdminRoute>} />
              <Route path="/admin/print/:token"    element={<AdminRoute><PrintBillPage /></AdminRoute>} />
              <Route path="/pay/upi"               element={<ProtectedRoute><UPIPaymentPage /></ProtectedRoute>} />
              <Route path="/privacy"               element={<PrivacyPolicy />} />
              <Route path="/terms"                 element={<LegalPage page="terms" />} />
              <Route path="/refund-policy"         element={<LegalPage page="refund" />} />
              <Route path="/faq"                   element={<LegalPage page="faq" />} />
              <Route path="*" element={
                <div style={{ minHeight: '70vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '32px 16px' }}>
                  <div style={{ maxWidth: 420, width: '100%', background: '#fff', borderRadius: 20, padding: '32px 24px', textAlign: 'center', border: '1px solid #e2e8f0', boxShadow: '0 8px 24px rgba(15,23,42,0.06)' }}>
                    <div style={{ fontSize: 44, marginBottom: 10 }}>🌾</div>
                    <h1 style={{ fontSize: 22, fontWeight: 800, color: '#0f172a', marginBottom: 6 }}>Page Not Found</h1>
                    <p style={{ fontSize: 14, color: '#64748b', marginBottom: 20 }}>We couldn&apos;t find that page. Head back to browse groceries or message us on WhatsApp.</p>
                    <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
                      <Link to="/" className="btn btn-primary" style={{ textDecoration: 'none' }}>Back to Shop</Link>
                      <a href="https://wa.me/919987502271" target="_blank" rel="noopener noreferrer" style={{ padding: '10px 18px', borderRadius: 12, background: '#dcfce7', color: '#15803d', fontWeight: 700, fontSize: 14, textDecoration: 'none' }}>💬 WhatsApp</a>
                    </div>
                  </div>
                </div>
              } />
            </Routes>
          </Suspense>
        </AnimatePresence>
        </ErrorBoundary>

        {!isAuthPage && <CartPanel />}
        {!isAuthPage && <MobileCartBar />}
        {!isAuthPage && <BottomNav />}
        {!isAuthPage && <Footer />}
        <InstallPrompt />
      </>
    </FavoritesProvider>
    </MotionConfig>
  )
}
