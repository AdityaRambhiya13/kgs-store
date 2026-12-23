import { useState, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useAuth } from '../AuthContext'
import { useFavorites } from '../FavoritesContext'
import { useCart } from '../CartContext'
import { getRecommendations, getTrending } from '../api'
import ProductDetailsModal from './ProductDetailsModal'
import { getMRP } from '../utils/pricing'

function RecommendationCard({ product, onDetailClick }) {
  const { cartItems, addToCart } = useCart()
  const { isFavorite, toggleFavorite } = useFavorites()
  const variants = product.variants ?? [product]
  const minPrice = Math.min(...variants.map(v => Number(v.price || 0)))
  const mrp = getMRP(minPrice, product.id || 1, product.mrp)
  const cartItem = cartItems.find(item => item.id === product.id)
  const qtyInCart = cartItem?.quantity || 0
  const fav = isFavorite(product.id)
  const isOutOfStock = product.in_stock === false

  return (
    <motion.div
      className="rec-card"
      onClick={() => onDetailClick(product, mrp)}
      whileHover={{ y: -4, boxShadow: '0 12px 32px rgba(0,0,0,0.15)' }}
      whileTap={{ scale: 0.97 }}
      transition={{ duration: 0.2 }}
    >
      {/* Favorite */}
      <motion.button
        className={`rec-fav-btn ${fav ? 'active' : ''}`}
        onClick={e => { e.stopPropagation(); toggleFavorite(product) }}
        whileTap={{ scale: 0.75 }}
        animate={fav ? { scale: [1, 1.4, 1] } : {}}
        transition={{ duration: 0.3 }}
      >
        {fav ? '❤️' : '🤍'}
      </motion.button>

      <div className="rec-img-wrap">
        <img
          src={product.image_url}
          alt={product.base_name || product.name}
          className="rec-img"
          loading="lazy"
          onError={e => { e.target.src = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg==' }}
        />
        {isOutOfStock && <div className="pc-out-of-stock-label">Item Unavailable</div>}
      </div>

      <div className="rec-body">
        <p className="rec-name">{product.base_name || product.name}</p>
        <div className="rec-price-row">
          <span className="rec-price">₹{minPrice}</span>
          {mrp > minPrice && <span className="rec-mrp">₹{mrp}</span>}
        </div>
        <div className="rec-add-zone" onClick={e => e.stopPropagation()}>
          <AnimatePresence mode="wait" initial={false}>
            {qtyInCart > 0 ? (
              <motion.div
                key="stepper"
                className="pc-stepper"
                initial={{ opacity: 0, scale: 0.8 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.8 }}
              >
                <button type="button" className="pc-step-btn" aria-label={`Decrease quantity of ${product.base_name || product.name}`} onClick={() => addToCart(product, -1)}>−</button>
                <span className="pc-step-count">{qtyInCart}</span>
                <button type="button" className="pc-step-btn" aria-label={`Increase quantity of ${product.base_name || product.name}`} disabled={isOutOfStock || qtyInCart >= 100} onClick={() => !isOutOfStock && addToCart(product, 1)}>+</button>
              </motion.div>
            ) : (
              <motion.button
                key="add"
                type="button"
                className={`pc-add-btn ${isOutOfStock ? 'disabled' : ''}`}
                style={{ width: '100%', fontSize: '12px', padding: '6px 0' }}
                disabled={isOutOfStock}
                onClick={() => !isOutOfStock && addToCart(product, 1)}
                whileTap={isOutOfStock ? {} : { scale: 0.88 }}
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
              >
                {isOutOfStock ? 'NA' : 'ADD'}
              </motion.button>
            )}
          </AnimatePresence>
        </div>
      </div>
    </motion.div>
  )
}

export default function RecommendationsSection() {
  const { user } = useAuth()
  const [products, setProducts] = useState([])
  const [loading, setLoading] = useState(true)
  const [selectedProductDetails, setSelectedProductDetails] = useState(null)
  const [label, setLabel] = useState('🔥 Trending Now')

  useEffect(() => {
    let active = true
    if (user) {
      getRecommendations()
        .then(data => {
          if (!active) return
          setLabel('✨ Just For You')
          setProducts(Array.isArray(data) ? data : [])
          setLoading(false)
        })
        .catch(() => {
          getTrending()
            .then(data => {
              if (!active) return
              setLabel('🔥 Trending Now')
              setProducts(Array.isArray(data) ? data : [])
              setLoading(false)
            })
            .catch(() => { if (active) setLoading(false) })
        })
    } else {
      getTrending()
        .then(data => {
          if (!active) return
          setLabel('🔥 Trending Now')
          setProducts(Array.isArray(data) ? data : [])
          setLoading(false)
        })
        .catch(() => { if (active) setLoading(false) })
    }
    return () => { active = false }
  }, [user])

  if (loading) {
    return (
      <section className="rec-section">
        <div className="rec-header">
          <div className="skeleton" style={{ width: 220, height: 24, borderRadius: 8 }} />
        </div>
        <div className="rec-scroll-track">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="skeleton-card" style={{ minWidth: 160, height: 240 }} />
          ))}
        </div>
      </section>
    )
  }

  if (!products.length) return null

  return (
    <>
      <section className="rec-section">
        <div className="rec-header">
          <div className="rec-title-group">
            <h2 className="rec-title">{label}</h2>
            {user && (
              <span className="rec-subtitle">Based on your shopping history &amp; favorites</span>
            )}
          </div>
          <div className="rec-badge">
            {user ? '🤖 AI Picks' : '📈 Popular'}
          </div>
        </div>

        <div className="rec-scroll-outer">
          <div className="rec-scroll-track">
            {products.map((product, i) => (
              <motion.div
                key={product.id}
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: i * 0.05, duration: 0.3 }}
              >
                <RecommendationCard
                  product={product}
                  onDetailClick={(prod, mrp) => setSelectedProductDetails({ product: prod, mrp })}
                />
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      <AnimatePresence>
        {selectedProductDetails && (
          <ProductDetailsModal
            product={selectedProductDetails.product}
            mrp={selectedProductDetails.mrp}
            onClose={() => setSelectedProductDetails(null)}
          />
        )}
      </AnimatePresence>
    </>
  )
}
