import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useCart } from '../CartContext'
import { useFavorites } from '../FavoritesContext'
import { getMRP } from '../utils/pricing'

// Clean and standardize product titles and packaging details dynamically on the client side
// eslint-disable-next-line react-refresh/only-export-components
export function cleanProductDetails(product) {
  if (!product) return { title: '', subtitle: '1 Unit' };

  let name = product.name || '';
  let baseName = product.base_name || '';
  let unit = product.unit || '';

  // 1. Choose base name as base if it exists, otherwise name
  let title = baseName.trim() || name.trim();

  // 2. Remove double rating pattern "4.6 (51)" or "4.6(51)" or "4.6 (51 Reviews)"
  const ratingPattern = /\s*\d\.\d\s*\(\d+(?:\s*reviews)?\)/gi;
  title = title.replace(ratingPattern, '');
  unit = unit.replace(ratingPattern, '');

  // 3. Remove newlines and replace multiple spaces with single space
  title = title.replace(/\r?\n|\r/g, ' ').replace(/\s+/g, ' ').trim();
  unit = unit.replace(/\r?\n|\r/g, ' ').replace(/\s+/g, ' ').trim();

  // 4. Identify suffix packaging descriptors from the title itself
  const suffixPattern = /\s+(?:pcs|1pic|1\s*pic|fl\s*fl|fl\.?\s*fl\.?|fl|1\s*unit|1\s*pc|1\s*kg|500\s*g|250\s*g|100\s*g|50\s*g|1\s*l|1\s*lit|1\s*litre|1\s*piece|1\s*pk|1\s*pack|pack\s*of\s*\d+)\s*$/i;
  
  let extractedSuffix = '';
  const suffixMatch = title.match(suffixPattern);
  if (suffixMatch) {
    extractedSuffix = suffixMatch[0].trim();
    title = title.substring(0, suffixMatch.index).trim();
  }

  // 5. Clean up any trailing punctuation/whitespace from title
  title = title.replace(/[\s,\-/\\|]+$/g, '').trim();

  // 6. Select the best display unit: prioritize database unit, fallback to extracted suffix
  let displayUnit = unit || extractedSuffix;

  // 7. Standardize the subtitle to be extremely premium
  let subtitle = '1 Unit';
  if (displayUnit) {
    const lowUnit = displayUnit.toLowerCase();
    if (lowUnit === 'pcs' || lowUnit === 'pc' || lowUnit === '1pc' || lowUnit === '1 pc' || lowUnit === '1 unit') {
      subtitle = '1 Unit';
    } else if (lowUnit === '1pic' || lowUnit === '1 pic' || lowUnit === '1piece' || lowUnit === '1 piece') {
      subtitle = '1 Piece';
    } else if (lowUnit === 'fl fl' || lowUnit === 'fl' || lowUnit === 'fl.fl.' || lowUnit === 'fl. fl.') {
      subtitle = '1 Unit';
    } else if (lowUnit === '1l' || lowUnit === '1 l' || lowUnit === '1lit' || lowUnit === '1 lit' || lowUnit === '1litre' || lowUnit === '1 litre') {
      subtitle = '1 Litre';
    } else {
      subtitle = displayUnit.charAt(0).toUpperCase() + displayUnit.slice(1);
    }
  }

  // 8. Make sure the subtitle isn't duplicated at the end of the title
  if (subtitle) {
    const escapedSub = subtitle.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&');
    const subRegex = new RegExp(`\\s+${escapedSub}\\s*$`, 'i');
    if (subRegex.test(title)) {
      title = title.replace(subRegex, '').trim();
    }
  }
  if (displayUnit) {
    const escapedUnit = displayUnit.replace(/[-/\\^$*+?.()|[\]{}]/g, '\\$&');
    const unitRegex = new RegExp(`\\s+${escapedUnit}\\s*$`, 'i');
    if (unitRegex.test(title)) {
      title = title.replace(unitRegex, '').trim();
    }
  }

  // Double check trailing punctuation/whitespace again
  title = title.replace(/[\s,\-/\\|]+$/g, '').trim();

  return { title, subtitle };
}


// Pseudo-random ratings removed — only real verified customer ratings should ever be displayed.

export default function ProductCard({ product, onDetailClick, onVariantClick }) {
  const { cartItems, addToCart } = useCart()
  const { isFavorite, toggleFavorite } = useFavorites()
  const [addPulse, setAddPulse] = useState(false)
  const variants = product.variants ?? [product]
  const minPrice = Math.min(...variants.map(v => Number(v.price ?? product.price ?? 0)))
  const variantCount = variants.length

  const cartItem = variantCount === 1 ? cartItems.find(item => item.id === variants[0].id) : null
  const qtyInCart = cartItem ? cartItem.quantity : 0

  const displayPrice = variantCount > 1 ? minPrice : Number(product.price ?? minPrice)
  const mrp = getMRP(displayPrice, product.id || 1, product.mrp)
  const fav = isFavorite(product.id)
  const isOutOfStock = variantCount > 1
    ? variants.every(v => v.in_stock === false)
    : product.in_stock === false

  const handleAddClick = (e) => {
    e.stopPropagation()
    if (isOutOfStock) return
    if (variantCount === 1) {
      addToCart(variants[0])
      // Trigger pulse animation
      setAddPulse(true)
      setTimeout(() => setAddPulse(false), 400)
    } else {
      onVariantClick(product, mrp)
    }
  }

  const handleMinusClick = (e) => {
    e.stopPropagation()
    if (variantCount === 1 && qtyInCart > 0) {
      addToCart(variants[0], -1)
    }
  }

  const handleCardClick = () => {
    onDetailClick(product, mrp)
  }

  const handleFavClick = (e) => {
    e.stopPropagation()
    toggleFavorite(product)
  }

  const { title: cleanName, subtitle: cleanSubtitle } = cleanProductDetails(product)
  const displayMrp = mrp

  return (
    <motion.div
      className="product-card"
      style={{ cursor: 'pointer', position: 'relative', borderRadius: 'var(--r-lg)' }}
      whileTap={{ scale: 0.98 }}
      whileHover={{ y: -2 }}
      transition={{ duration: 0.15 }}
      onClick={handleCardClick}
    >
      {/* Favorite Button — frosted glass pill backdrop */}
      <motion.button
        className={`pc-fav-btn ${fav ? 'active' : ''}`}
        onClick={handleFavClick}
        whileTap={{ scale: 0.8 }}
        animate={fav ? { scale: [1, 1.35, 1] } : { scale: 1 }}
        transition={{ duration: 0.3, type: 'spring', stiffness: 400 }}
        title={fav ? 'Remove from Favorites' : 'Add to Favorites'}
        aria-label={fav ? 'Remove from Favorites' : 'Add to Favorites'}
      >
        {fav ? '❤️' : '🤍'}
      </motion.button>

      {/* Product Image */}
      <div className="pc-img-wrap">
        {product.is_newly_launched && (
          <div style={{ position: 'absolute', top: 8, left: 8, background: '#fbbf24', color: '#78350f', padding: '4px 8px', borderRadius: 8, fontSize: 10, fontWeight: 800, zIndex: 10, boxShadow: '0 2px 4px rgba(0,0,0,0.1)' }}>
            ⭐ NEWLY LAUNCHED
          </div>
        )}
        <img
          src={product.image_url?.includes('supabase.co') ? `${product.image_url}?width=300` : product.image_url}
          alt={cleanName}
          loading="lazy"
          className="pc-img"
          onError={e => {
            e.target.src = 'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg=='
          }}
        />

        {variantCount > 1 && (
          <div className="pc-variants-badge">{variantCount} options</div>
        )}
        {isOutOfStock && (
          <div className="pc-out-of-stock-label">Item Unavailable</div>
        )}
      </div>

      {/* Card Body */}
      <div className="pc-body">
        <p className="pc-name" title={cleanName}>{cleanName}</p>
        <p className="pc-pack-size">{cleanSubtitle}</p>

        {/* Real ratings only — hidden until verified customer reviews exist */}

        <div className="pc-footer-row">
          <div className="pc-price-block">
            <span className="pc-price">₹{displayPrice}</span>
            {displayMrp > displayPrice && <span className="pc-mrp">₹{displayMrp}</span>}
          </div>

          <div className="pc-add-zone" onClick={e => e.stopPropagation()}>
            <AnimatePresence mode="wait" initial={false}>
              {qtyInCart > 0 && variantCount === 1 ? (
                <motion.div
                  key="stepper"
                  className="pc-stepper"
                  initial={{ opacity: 0, scale: 0.8 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.8 }}
                  transition={{ duration: 0.18 }}
                >
                  <button className="pc-step-btn" aria-label={`Decrease quantity of ${cleanName}`} onClick={handleMinusClick}>−</button>
                  <span className="pc-step-count">{qtyInCart}</span>
                  <button className="pc-step-btn" aria-label={`Increase quantity of ${cleanName}`} disabled={isOutOfStock || qtyInCart >= 100} onClick={handleAddClick}>+</button>
                </motion.div>
              ) : (
                <motion.button
                  key="add"
                  className={`pc-add-btn ${isOutOfStock ? 'disabled' : ''} ${addPulse ? 'pulse' : ''}`}
                  onClick={handleAddClick}
                  whileTap={isOutOfStock ? {} : { scale: 0.88 }}
                  animate={addPulse ? { scale: [1, 1.18, 0.95, 1] } : { scale: 1 }}
                  initial={{ opacity: 0, scale: 0.8 }}
                  exit={{ opacity: 0, scale: 0.8 }}
                  transition={{ duration: 0.18 }}
                  disabled={isOutOfStock}
                >
                  {isOutOfStock ? 'NA' : 'ADD'}
                </motion.button>
              )}
            </AnimatePresence>
          </div>
        </div>
      </div>
    </motion.div>
  )
}
