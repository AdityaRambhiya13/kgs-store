import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { getShoppingLists, createShoppingList, deleteShoppingList } from '../api'
import { useCart } from '../CartContext'
import { formatINR } from '../utils/pricing'

export default function ListsPage() {
  const navigate = useNavigate()
  const { cartItems, addToCart } = useCart()
  const [lists, setLists] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [newName, setNewName] = useState('Monthly Ration')
  const [saving, setSaving] = useState(false)

  const loadLists = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await getShoppingLists()
      setLists(Array.isArray(data?.lists) ? data.lists : [])
    } catch (err) {
      setError(err?.message || 'Could not load your saved lists.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadLists()
  }, [loadLists])

  const handleSaveCartAsList = async (e) => {
    e.preventDefault()
    const cleanName = newName.trim()
    if (!cleanName) return
    if (cartItems.length === 0) {
      setNotice('Add items to your cart first, then save them as a basket!')
      return
    }
    setSaving(true)
    setNotice('')
    setError('')
    try {
      await createShoppingList(
        cleanName,
        cartItems.map(it => ({ product_id: it.id, quantity: it.quantity || 1 }))
      )
      setNotice(`✓ Saved "${cleanName}" with ${cartItems.length} item${cartItems.length !== 1 ? 's' : ''}!`)
      setNewName('')
      await loadLists()
    } catch (err) {
      setError(err?.message || 'Failed to save list.')
    } finally {
      setSaving(false)
    }
  }

  const handleAddListToCart = (list) => {
    const items = list.items || []
    let added = 0
    const skipped = []
    items.forEach(it => {
      if (it.is_visible === false || it.in_stock === false) {
        skipped.push(it.name)
        return
      }
      addToCart({
        id: it.product_id,
        name: it.name,
        price: Number(it.price || 0),
        mrp: Number(it.mrp || it.price || 0),
        unit: it.unit || 'pc',
        image_url: it.image_url || '',
        in_stock: it.in_stock !== false,
      }, Number(it.quantity || 1))
      added += 1
    })
    if (added === 0) {
      setNotice('No items in this list are currently in stock.')
      return
    }
    if (skipped.length > 0) {
      navigate('/confirm', { state: { reorderNotice: `Skipped unavailable items: ${skipped.join(', ')}` } })
    } else {
      navigate('/confirm')
    }
  }

  const handleDelete = async (list) => {
    if (!window.confirm(`Delete "${list.name}"?`)) return
    try {
      await deleteShoppingList(list.id)
      setLists(prev => prev.filter(l => l.id !== list.id))
      setNotice(`Deleted "${list.name}".`)
    } catch (err) {
      setError(err?.message || 'Failed to delete list.')
    }
  }

  return (
    <div className="confirm-page" style={{ minHeight: '80vh', paddingBottom: 96 }}>
      <motion.div
        className="confirm-card"
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        style={{ maxWidth: 680, width: '100%' }}
      >
        <div className="back-link" onClick={() => navigate('/')}>← Back to Shop</div>

        <div style={{ textAlign: 'center', marginBottom: 20 }}>
          <div style={{ fontSize: 38, marginBottom: 6 }}>📋</div>
          <h1 style={{ fontSize: 22, fontWeight: 800, color: '#0f172a', margin: 0 }}>Monthly Grocery Baskets</h1>
          <p style={{ color: '#64748b', fontSize: 13.5, marginTop: 4 }}>
            Save your regular ration list and reorder everything with live prices in 1 tap.
          </p>
        </div>

        {/* Save current cart form */}
        <form onSubmit={handleSaveCartAsList} style={{ background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: 14, padding: 14, marginBottom: 18 }}>
          <label htmlFor="new-list-name" style={{ display: 'block', fontSize: 12.5, fontWeight: 700, color: '#1e3a8a', marginBottom: 8 }}>
            Save current cart ({cartItems.length} item{cartItems.length !== 1 ? 's' : ''}) as a reusable list
          </label>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <input
              id="new-list-name"
              type="text"
              maxLength={60}
              className="input"
              value={newName}
              onChange={e => setNewName(e.target.value)}
              placeholder="e.g., Monthly Ration, Sunday Puja"
              style={{ flex: '1 1 200px', fontSize: 16, padding: '10px 12px', background: '#fff' }}
            />
            <button type="submit" className="btn btn-primary" disabled={saving || cartItems.length === 0}>
              {saving ? 'Saving...' : '+ Save Cart'}
            </button>
          </div>
        </form>

        {notice && (
          <div role="status" style={{ padding: '10px 14px', borderRadius: 10, background: '#dcfce7', border: '1px solid #bbf7d0', color: '#15803d', fontSize: 13, fontWeight: 600, marginBottom: 14 }}>
            {notice}
          </div>
        )}

        {error && (
          <div role="alert" style={{ padding: '10px 14px', borderRadius: 10, background: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', fontSize: 13, fontWeight: 600, marginBottom: 14 }}>
            ⚠️ {error}
          </div>
        )}

        {loading ? (
          <div style={{ textAlign: 'center', padding: '28px 0', color: '#64748b' }}>Loading your saved baskets...</div>
        ) : lists.length === 0 ? (
          <div className="empty-state" style={{ marginTop: 8 }}>
            <div className="emoji">🧺</div>
            <h3>No saved baskets yet</h3>
            <p>Save your current cart above or tap &ldquo;Save as List&rdquo; on any delivered order in My Orders.</p>
            <button type="button" className="btn btn-primary" style={{ marginTop: 14 }} onClick={() => navigate('/')}>
              Browse Groceries
            </button>
          </div>
        ) : (
          <AnimatePresence>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              {lists.map(list => {
                const items = list.items || []
                const avail = items.filter(i => i.is_visible !== false && i.in_stock !== false)
                const oosCount = items.length - avail.length
                const estTotal = avail.reduce((s, i) => s + Number(i.price || 0) * Number(i.quantity || 1), 0)
                return (
                  <motion.div
                    key={list.id}
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    style={{ border: '1px solid #e2e8f0', borderRadius: 16, padding: 16, background: '#fff' }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 10, flexWrap: 'wrap' }}>
                      <div>
                        <h3 style={{ margin: 0, fontSize: 16, fontWeight: 800, color: '#0f172a' }}>{list.name}</h3>
                        <p style={{ margin: '4px 0 0', fontSize: 12.5, color: '#64748b' }}>
                          {items.length} item{items.length !== 1 ? 's' : ''} · Live est. <strong>{formatINR(estTotal)}</strong>
                          {oosCount > 0 && <span style={{ color: '#b45309', fontWeight: 700 }}> · {oosCount} unavailable</span>}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => handleDelete(list)}
                        style={{ border: 'none', background: 'none', color: '#dc2626', fontSize: 12.5, fontWeight: 700, cursor: 'pointer', padding: '4px 8px' }}
                        aria-label={`Delete ${list.name}`}
                      >
                        🗑 Delete
                      </button>
                    </div>

                    {items.length > 0 && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 12 }}>
                        {items.slice(0, 8).map(it => (
                          <span
                            key={it.product_id}
                            style={{
                              fontSize: 11.5, padding: '4px 9px', borderRadius: 999,
                              background: it.in_stock === false ? '#fef2f2' : '#f1f5f9',
                              color: it.in_stock === false ? '#b91c1c' : '#334155',
                              textDecoration: it.in_stock === false ? 'line-through' : 'none',
                            }}
                          >
                            {it.name} ×{it.quantity}
                          </span>
                        ))}
                        {items.length > 8 && (
                          <span style={{ fontSize: 11.5, padding: '4px 9px', color: '#64748b' }}>+{items.length - 8} more</span>
                        )}
                      </div>
                    )}

                    <div style={{ marginTop: 14, display: 'flex', justifyContent: 'flex-end' }}>
                      <button
                        type="button"
                        className="btn btn-primary"
                        disabled={avail.length === 0}
                        onClick={() => handleAddListToCart(list)}
                        style={{ fontSize: 13.5, padding: '9px 18px' }}
                      >
                        🛒 Add {avail.length} Available to Cart
                      </button>
                    </div>
                  </motion.div>
                )
              })}
            </div>
          </AnimatePresence>
        )}
      </motion.div>
    </div>
  )
}
