import { useState, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useCart } from '../CartContext'
import { useFavorites } from '../FavoritesContext'
import { getMRP } from '../utils/pricing'
import { getSimilarProducts } from '../api'
import { cleanProductDetails } from './ProductCard'


// Show ONLY real database-backed metadata — never invent shelf life or storage claims
function getAiMetadata(product) {
  const highlights = [
    { label: 'Pack Size', value: product.unit || '1 unit' },
    { label: 'Category', value: product.category || 'Grocery' },
  ]
  if (product.sub_category) {
    highlights.push({ label: 'Type', value: product.sub_category })
  }
  highlights.push({
    label: 'Availability',
    value: product.in_stock === false ? 'Out of Stock' : 'In Stock',
  })
  highlights.push({
    label: 'Quality Check',
    value: 'Checked at store before packing · 24h replacement for damaged/expired packs',
  })

  const rawDesc = String(product.description || '').trim()
  const description = rawDesc
    ? [rawDesc]
    : ['Check product packaging for exact manufacturer ingredients, expiry, and storage instructions.']

  return { highlights, description }
}

// Compute normalized unit price (e.g. ₹12 / 100g or ₹66 / 1L) when pack size is numeric
function getPricePerUnit(price, unit) {
  if (!unit || !price) return null
  const numPrice = Number(price)
  const m = String(unit).trim().match(/^(\d+(?:\.\d+)?)\s*(kg|g|gm|gms|ml|l|ltr|pc|pcs)$/i)
  if (!m) return `₹${numPrice} / ${unit}`
  const qty = parseFloat(m[1])
  const u = m[2].toLowerCase()
  if (!qty || qty <= 0) return `₹${numPrice} / ${unit}`
  if (u === 'g' || u === 'gm' || u === 'gms') {
    const per100 = (numPrice / qty) * 100
    return `₹${per100.toFixed(per100 < 10 ? 2 : 1)} / 100g`
  }
  if (u === 'kg') {
    return `₹${(numPrice / qty).toFixed(1)} / kg`
  }
  if (u === 'ml') {
    const per100 = (numPrice / qty) * 100
    return `₹${per100.toFixed(per100 < 10 ? 2 : 1)} / 100ml`
  }
  if (u === 'l' || u === 'ltr') {
    return `₹${(numPrice / qty).toFixed(1)} / L`
  }
  return `₹${(numPrice / qty).toFixed(1)} / pc`
}

const PLACEHOLDER_IMAGE = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg==';

export default function ProductDetailsModal({ product: propProduct, onClose }) {
  const { cart, addToCart } = useCart()
  const { isFavorite, toggleFavorite } = useFavorites()
  
  const [currentProduct, setCurrentProduct] = useState(propProduct)
  const [similarProducts, setSimilarProducts] = useState([])
  const [similarLoading, setSimilarLoading] = useState(false)

  // Sync state with prop if the prop changes
  useEffect(() => {
    setCurrentProduct(propProduct)
  }, [propProduct])

  // Ensure we have a variants array (handle single product case)
  const variants = currentProduct?.variants && currentProduct.variants.length > 0 ? currentProduct.variants : [currentProduct]
  const [activeVariant, setActiveVariant] = useState(
    variants.find(v => v.id === currentProduct?.id) || variants[0] || currentProduct
  )
  
  useEffect(() => {
    const freshVariants = currentProduct?.variants && currentProduct.variants.length > 0 ? currentProduct.variants : [currentProduct]
    const defaultVariant = freshVariants.find(v => v.id === currentProduct?.id) || freshVariants[0] || currentProduct
    setActiveVariant(defaultVariant)
  }, [currentProduct])

  const hasMultipleVariants = variants.length > 1
  
  // Fetch similar products
  useEffect(() => {
    if (!currentProduct || !currentProduct.id) return
    setSimilarLoading(true)
    getSimilarProducts(currentProduct.id)
      .then(data => {
        // Exclude the current product itself
        const items = (data || []).filter(p => p.id !== currentProduct.id)
        setSimilarProducts(items)
        setSimilarLoading(false)
      })
      .catch(err => {
        console.error('Failed to fetch similar products:', err)
        setSimilarLoading(false)
      })
  }, [currentProduct])

  // Close on Escape and lock background body scroll while dialog is open
  useEffect(() => {
    const prevOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.body.style.overflow = prevOverflow
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [onClose])

  if (!currentProduct) return null

  // For metadata, use the active variant
  const metadata = getAiMetadata(activeVariant)

  const getQty = (id) => cart[id]?.quantity || 0

  return (
    <div className="pdm-wrapper" role="dialog" aria-modal="true" aria-label={cleanProductDetails(activeVariant).title || 'Product details'}>
      <motion.div
        className="pdm-backdrop"
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
      />
      <motion.div
        className="pdm-container"
        initial={{ y: '100%', opacity: 0, scale: 0.95 }}
        animate={{ y: 0, opacity: 1, scale: 1 }}
        exit={{ y: '100%', opacity: 0, scale: 0.95 }}
        transition={{ type: 'spring', damping: 25, stiffness: 200 }}
      >
        <div className="pdm-header">
          <button className="pdm-close" onClick={onClose} aria-label="Close product details">✕</button>
          <motion.button
            className={`pdm-fav-btn ${isFavorite(currentProduct.id) ? 'active' : ''}`}
            onClick={() => toggleFavorite(currentProduct)}
            whileTap={{ scale: 0.8 }}
            animate={isFavorite(currentProduct.id) ? { scale: [1, 1.3, 1] } : { scale: 1 }}
            transition={{ duration: 0.3 }}
            title={isFavorite(currentProduct.id) ? 'Remove from Favorites' : 'Save to Favorites'}
          >
            <span className="pdm-fav-icon">{isFavorite(currentProduct.id) ? '❤️' : '🤍'}</span>
            <span className="pdm-fav-label">{isFavorite(currentProduct.id) ? 'Saved' : 'Save'}</span>
          </motion.button>
        </div>

        <div className="pdm-content">
          <div className="pdm-hero">
            <div className="pdm-img-wrap">
              <AnimatePresence mode="wait">
                <motion.img 
                  key={activeVariant.image_url || activeVariant.id}
                  src={activeVariant.image_url || PLACEHOLDER_IMAGE} 
                  alt={activeVariant.name} 
                  className="pdm-img" 
                  initial={{ opacity: 0, scale: 0.9 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.9 }}
                  transition={{ duration: 0.2 }}
                  onError={e => { e.target.src = PLACEHOLDER_IMAGE }}
                />
              </AnimatePresence>

            </div>
            <div className="pdm-main-info">
               <h2 className="pdm-title">
                {cleanProductDetails(activeVariant).title}
              </h2>
              <p className="pdm-subtitle">
                {currentProduct.category} · {cleanProductDetails(activeVariant).subtitle}
              </p>
              
              {/* If single choice, show price prominently. If multiple, it's shown in the list below. */}
              {!hasMultipleVariants && (
                <div className="pdm-price-row">
                  <div className="pdm-price-block">
                    <span className="pdm-price">₹{activeVariant.price}</span>
                    {(() => {
                      const displayMrp = getMRP(activeVariant.price, activeVariant.id || 1, activeVariant.mrp);
                      return displayMrp > activeVariant.price ? (
                        <span className="pdm-mrp">₹{displayMrp}</span>
                      ) : null;
                    })()}
                  </div>

                  <div className="pdm-add-action">
                    {getQty(activeVariant.id) > 0 ? (
                      <div className="pc-stepper">
                        <button className="pc-step-btn" aria-label="Decrease quantity" onClick={() => addToCart(activeVariant, -1)}>−</button>
                        <span className="pc-step-count">{getQty(activeVariant.id)}</span>
                        <button type="button" className="pc-step-btn" aria-label="Increase quantity" disabled={activeVariant.in_stock === false || getQty(activeVariant.id) >= 100} onClick={() => activeVariant.in_stock !== false && addToCart(activeVariant, 1)}>+</button>
                      </div>
                    ) : (
                      <button 
                        className={`btn btn-primary ${activeVariant.in_stock === false ? 'disabled' : ''}`} 
                        onClick={() => activeVariant.in_stock !== false && addToCart(activeVariant, 1)} 
                        style={{ padding: '8px 32px' }}
                        disabled={activeVariant.in_stock === false}
                      >
                        {activeVariant.in_stock === false ? 'OUT OF STOCK' : 'ADD'}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* ── Variants Section (Horizontal List / Vertical List) ── */}
          {hasMultipleVariants && (
            <div className="pdm-section pdm-options-section">
              <h2 className="pdm-section-title">Select Unit</h2>
              <div className="pdm-variant-list">
                {variants.map(variant => {
                  const qty = getQty(variant.id)
                  const unitPrice = getPricePerUnit(variant.price, variant.unit)
                  
                  return (
                    <div 
                      key={variant.id} 
                      className={`pdm-variant-row ${activeVariant.id === variant.id ? 'active' : ''}`}
                      onClick={() => setActiveVariant(variant)}
                      style={{ cursor: 'pointer' }}
                    >
                      <div className="pdm-vr-img-wrap">
                        <img 
                          src={variant.image_url || PLACEHOLDER_IMAGE} 
                          alt={variant.name} 
                          onError={e => { e.target.src = PLACEHOLDER_IMAGE }}
                        />
                      </div>
                      <div className="pdm-vr-info">
                        <div className="pdm-vr-name">{variant.unit || variant.name}</div>
                        {unitPrice && <div className="pdm-vr-unit-price">{unitPrice}</div>}
                      </div>
                      <div className="pdm-vr-price-col">
                        <div className="pdm-vr-price">₹{variant.price}</div>
                        {(() => {
                          const mrpVal = getMRP(variant.price, variant.id, variant.mrp);
                          return mrpVal > variant.price ? (
                            <div className="pdm-vr-mrp">₹{mrpVal}</div>
                          ) : null;
                        })()}
                      </div>
                      <div className="pdm-vr-action" onClick={e => e.stopPropagation()}>
                        {qty > 0 ? (
                          <div className="pc-stepper small">
                            <button className="pc-step-btn" aria-label={`Decrease quantity of ${variant.unit || variant.name}`} onClick={() => addToCart(variant, -1)}>−</button>
                            <span className="pc-step-count">{qty}</span>
                            <button type="button" className="pc-step-btn" aria-label={`Increase quantity of ${variant.unit || variant.name}`} disabled={variant.in_stock === false || qty >= 100} onClick={() => variant.in_stock !== false && addToCart(variant, 1)}>+</button>
                          </div>
                        ) : (
                          <button 
                            className={`pdm-vr-add-btn ${variant.in_stock === false ? 'disabled' : ''}`} 
                            onClick={() => variant.in_stock !== false && addToCart(variant, 1)}
                            disabled={variant.in_stock === false}
                          >
                            {variant.in_stock === false ? 'NA' : 'ADD'}
                          </button>
                        )}
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          <div className="pdm-section">
            <h2 className="pdm-section-title">Highlights</h2>
            <table className="pdm-highlights-table">
              <tbody>
                {metadata.highlights.map((h, i) => (
                  <tr key={i}>
                    <td className="pdm-highlights-label">{h.label}</td>
                    <td className="pdm-highlights-value">{h.value}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pdm-section">
            <h2 className="pdm-section-title">Description</h2>
            <ul className="pdm-desc-list">
              {metadata.description.map((d, i) => (
                <li key={i} className="pdm-desc-item">{d}</li>
              ))}
            </ul>
          </div>

          {/* Similar Products Grid */}
          {(similarLoading || similarProducts.length > 0) && (
            <div className="pdm-section pdm-similar-section">
              <h2 className="pdm-section-title">Similar Products</h2>
              {similarLoading && similarProducts.length === 0 ? (
                <div style={{ fontSize: 13, color: 'var(--text-muted)', padding: '8px 0' }}>Loading similar products...</div>
              ) : (
              <div className="pdm-similar-grid">
                {similarProducts.map(prod => {
                  const sPrice = prod.price || (prod.variants && prod.variants[0]?.price) || 0
                  const sMrp = getMRP(sPrice, prod.id || 1, prod.mrp)
                  const sQty = getQty(prod.id)
                  const sOos = prod.in_stock === false
                  return (
                    <div
                      key={prod.id}
                      className="pdm-similar-card"
                      onClick={() => setCurrentProduct(prod)}
                    >
                      <div className="pdm-similar-img-wrap">
                        <img
                          src={prod.image_url}
                          alt={prod.name}
                          className="pdm-similar-img"
                          onError={e => e.target.src = PLACEHOLDER_IMAGE}
                        />
                      </div>
                      <div className="pdm-similar-name">{prod.name}</div>
                      <div className="pdm-similar-price-row">
                        <span className="pdm-similar-price">₹{sPrice}</span>
                        {sMrp > sPrice && <span className="pdm-similar-mrp">₹{sMrp}</span>}
                      </div>
                      {sQty > 0 ? (
                        <div
                          className="pc-stepper small pdm-similar-stepper"
                          onClick={e => e.stopPropagation()}
                        >
                          <button
                            type="button"
                            className="pc-step-btn"
                            aria-label={`Decrease quantity of ${prod.name}`}
                            onClick={() => addToCart(prod, -1)}
                          >
                            −
                          </button>
                          <span className="pc-step-count">{sQty}</span>
                          <button
                            type="button"
                            className="pc-step-btn"
                            aria-label={`Increase quantity of ${prod.name}`}
                            disabled={sOos || sQty >= 100}
                            onClick={() => !sOos && addToCart(prod, 1)}
                          >
                            +
                          </button>
                        </div>
                      ) : (
                        <button
                          type="button"
                          className="pdm-similar-add-btn"
                          disabled={sOos}
                          style={sOos ? { opacity: 0.5, cursor: 'not-allowed' } : undefined}
                          onClick={e => {
                            e.stopPropagation()
                            if (!sOos) addToCart(prod, 1)
                          }}
                        >
                          {sOos ? 'NA' : '+ ADD'}
                        </button>
                      )}
                    </div>
                  )
                })}
              </div>
              )}
            </div>
          )}
        </div>
      </motion.div>
    </div>
  )
}
