import { useState, useEffect, useMemo } from 'react'
import { useCart } from '../CartContext'
import { motion, AnimatePresence } from 'framer-motion'
import { useNavigate } from 'react-router-dom'
import { getMRP } from '../utils/pricing'
import { getFrequentlyBoughtTogether } from '../api'

const FREE_DELIVERY_THRESHOLD = 1000
const MIN_ORDER = 0

export default function CartPanel() {
  const { cartItems, cartOpen, setCartOpen, cartTotal, cartCount, addToCart, removeFromCart } = useCart()
  const navigate = useNavigate()
  
  const [fbtProducts, setFbtProducts] = useState([])
  const [fbtLoading, setFbtLoading] = useState(false)

  // Stable sorted ID key so quantity +/- taps don't re-spam FBT endpoint
  const cartIdsKey = useMemo(
    () => cartItems.map(item => item.id).sort((a, b) => a - b).join(','),
    [cartItems]
  )

  useEffect(() => {
    if (!cartOpen || !cartIdsKey) {
      if (!cartIdsKey) setFbtProducts([])
      return
    }
    const controller = new AbortController()
    const productIds = cartIdsKey.split(',').map(Number)
    setFbtLoading(true)
    getFrequentlyBoughtTogether(productIds)
      .then(data => {
        if (controller.signal.aborted) return
        const cartIds = new Set(productIds)
        const suggestions = (data || []).filter(p => !cartIds.has(p.id) && p.in_stock !== false)
        setFbtProducts(suggestions)
        setFbtLoading(false)
      })
      .catch(err => {
        if (controller.signal.aborted) return
        console.error('Failed to fetch FBT recommendations:', err)
        setFbtLoading(false)
      })
    return () => controller.abort()
  }, [cartOpen, cartIdsKey])

  // Escape key close & background scroll lock for accessibility
  useEffect(() => {
    if (!cartOpen) return
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setCartOpen(false)
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [cartOpen, setCartOpen])

  const goCheckout = () => {
    setCartOpen(false)
    navigate('/confirm')
  }

  // Compute savings vs MRP
  const totalSavings = cartItems.reduce((acc, item) => {
    const mrp = getMRP(item.price, item.id || 1, item.mrp)
    return acc + (mrp - item.price) * item.quantity
  }, 0)

  const remaining = Math.max(0, FREE_DELIVERY_THRESHOLD - cartTotal)
  const deliveryProgress = Math.min(100, (cartTotal / FREE_DELIVERY_THRESHOLD) * 100)

  return (
    <AnimatePresence>
      {/* Backdrop */}
      {cartOpen && (
        <motion.div
          key="backdrop"
          className="cart-backdrop"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.25, ease: 'easeInOut' }}
          onClick={() => setCartOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Panel */}
      {cartOpen && (
        <motion.div
          key="panel"
          className="cart-panel"
          role="dialog"
          aria-modal="true"
          aria-label="Shopping cart"
          initial={{ x: '100%' }}
          animate={{ x: 0 }}
          exit={{ x: '100%' }}
          transition={{ type: 'tween', ease: [0.22, 1, 0.36, 1], duration: 0.3 }}
        >
          {/* Header */}
          <div className="cart-header">
            <div>
              <h2 className="cart-title">🛒 My Cart</h2>
            </div>
            <button className="cart-close" aria-label="Close cart" onClick={() => setCartOpen(false)}>✕</button>
          </div>

          {/* Free delivery upsell bar */}
          {cartCount > 0 && remaining > 0 && (
            <div className="upsell-bar">
              <p className="upsell-text">
                🎁 Add <strong>₹{Math.ceil(remaining)}</strong> more for <strong>FREE delivery</strong>
              </p>
              <div className="upsell-progress-track">
                <motion.div
                  className="upsell-progress-fill"
                  initial={{ width: 0 }}
                  animate={{ width: `${deliveryProgress}%` }}
                  transition={{ duration: 0.5, ease: 'easeOut' }}
                />
              </div>
            </div>
          )}
          {cartCount > 0 && remaining === 0 && (
            <div className="upsell-bar upsell-success">
              🎉 You've unlocked <strong>FREE delivery!</strong>
            </div>
          )}

          {/* Items */}
          <div className="cart-items">
            {cartItems.length === 0 ? (
              <div className="cart-empty">
                <span className="emoji">🛍️</span>
                <p>Your cart is empty</p>
                <button className="btn btn-ghost" onClick={() => { setCartOpen(false); navigate('/'); }}>Browse Products</button>
              </div>
            ) : (
              <>
                {cartItems.map(item => (
                  <motion.div
                    key={item.id}
                    className="cart-item"
                    initial={{ opacity: 0, x: 30 }}
                    animate={{ opacity: 1, x: 0 }}
                    exit={{ opacity: 0, x: 30, height: 0, margin: 0, padding: 0 }}
                    transition={{ duration: 0.22 }}
                    layout
                  >
                    <img
                      className="cart-item-img"
                      src={item.image_url}
                      alt={item.name}
                      onError={e => e.target.src = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg=='}
                    />
                    <div className="cart-item-info">
                      <div className="cart-item-name">{item.name}</div>
                      <div className="cart-item-price">₹{item.price.toFixed(0)} each</div>
                      <div className="cart-item-actions">
                        <div className="qty-stepper">
                          <button className="qty-btn qty-btn-minus" onClick={() => addToCart(item, -1)}>−</button>
                          <span className="qty-count">{item.quantity}</span>
                          <button className="qty-btn qty-btn-plus" onClick={() => addToCart(item, 1)}>+</button>
                        </div>
                        <span className="cart-item-subtotal">₹{(item.price * item.quantity).toFixed(0)}</span>
                      </div>
                    </div>
                    <motion.button
                      className="cart-remove"
                      whileTap={{ scale: 0.8 }}
                      onClick={() => removeFromCart(item.id)}
                      title="Remove"
                    >✕</motion.button>
                  </motion.div>
                ))}

                {/* Frequently Bought Together Slider */}
                {fbtProducts.length > 0 && (
                  <div className="cart-fbt-section">
                    <h3 className="cart-fbt-title">🏷️ Frequently Bought Together</h3>
                    <div className="cart-fbt-scroll">
                      {fbtProducts.map(prod => {
                        const mrp = getMRP(prod.price, prod.id, prod.mrp)
                        return (
                          <div key={prod.id} className="cart-fbt-card">
                            <img
                              className="cart-fbt-img"
                              src={prod.image_url}
                              alt={prod.name}
                              onError={e => e.target.src = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg=='}
                            />
                            <div className="cart-fbt-info">
                              <div className="cart-fbt-name" title={prod.name}>{prod.name}</div>
                              <div className="cart-fbt-price-row">
                                <span className="cart-fbt-price">₹{prod.price.toFixed(0)}</span>
                                {mrp > prod.price && <span className="cart-fbt-mrp">₹{mrp.toFixed(0)}</span>}
                              </div>
                            </div>
                            <button className="cart-fbt-add-btn" onClick={() => addToCart(prod, 1)}>+ Add</button>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                )}
              </>
            )}
          </div>

          {/* Footer */}
          {cartItems.length > 0 && (
            <div className="cart-footer">


              {totalSavings > 0 && (
                <div className="cart-savings-row">
                  <span>🎉 Total Savings</span>
                  <span className="cart-savings-amount">−₹{totalSavings.toFixed(0)}</span>
                </div>
              )}
              <div className="cart-total-row">
                <span className="cart-total-label">To Pay</span>
                <span className="cart-total-amount">₹{cartTotal.toFixed(0)}</span>
              </div>

              {/* COD trust chip */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 8 }}>
                <span className="trust-chip trust-chip-cod">
                  <span className="trust-chip-cod-dot" />
                  Cash on Delivery Available
                </span>
                <span className="trust-chip trust-chip-secure">
                  🔒 Secure Checkout
                </span>
              </div>

              <motion.button
                className="btn btn-primary cart-checkout-btn"
                whileTap={{ scale: 0.97 }}
                onClick={goCheckout}
              >
                Proceed to Checkout →
              </motion.button>
            </div>
          )}
        </motion.div>
      )}
    </AnimatePresence>
  )
}
