import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { motion, AnimatePresence } from 'framer-motion'
import { getShoppingLists, createShoppingList, deleteShoppingList, matchGroceryList } from '../api'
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

  // P2: Deterministic WhatsApp / text-list parser
  const [rawListText, setRawListText] = useState('')
  const [matching, setMatching] = useState(false)
  const [matchRows, setMatchRows] = useState([]) // [{ ...row, selected: bool, chosenId: number|null, qty: number }]

  const handleMatchList = async (e) => {
    e.preventDefault()
    if (!rawListText.trim()) return
    setMatching(true)
    setError('')
    setNotice('')
    try {
      const res = await matchGroceryList(rawListText)
      const rows = (res?.matches || []).map(m => ({
        ...m,
        selected: m.status === 'matched' && m.best_match?.in_stock !== false,
        chosenId: m.best_match?.id ?? null,
        baseQty: m.base_quantity || 1,
        qty: m.best_match?.suggested_qty ?? m.quantity ?? 1,
        unitNote: m.best_match?.unit_note ?? m.unit_note ?? null,
        unitMismatch: Boolean(m.best_match?.unit_mismatch ?? m.unit_mismatch),
      }))
      setMatchRows(rows)
      if (rows.length === 0) setNotice('No grocery items detected in the pasted text.')
    } catch (err) {
      setError(err?.message || 'Could not match list right now.')
    } finally {
      setMatching(false)
    }
  }

  const getChosenCandidate = (row) =>
    (row.candidates || []).find(c => c.id === row.chosenId) || row.best_match || null

  const handleAddMatchedToCart = () => {
    let added = 0
    matchRows.forEach(row => {
      if (!row.selected) return
      const cand = getChosenCandidate(row)
      if (!cand || cand.in_stock === false) return
      addToCart({
        id: cand.id,
        name: cand.name,
        price: Number(cand.price || 0),
        mrp: Number(cand.mrp || cand.price || 0),
        unit: cand.unit || 'pc',
        image_url: cand.image_url || '',
        in_stock: cand.in_stock !== false,
      }, Math.max(1, Math.min(100, Number(row.qty) || 1)))
      added += 1
    })
    if (added > 0) {
      setNotice(`✓ Added ${added} matched item${added !== 1 ? 's' : ''} to your cart!`)
      navigate('/confirm')
    } else {
      setNotice('Select at least one in-stock matched item to add.')
    }
  }

  const handleSaveMatchedAsList = async () => {
    const picked = matchRows
      .filter(r => r.selected)
      .map(r => ({ cand: getChosenCandidate(r), qty: r.qty }))
      .filter(x => x.cand)
    if (picked.length === 0) {
      setNotice('Select at least one matched item to save.')
      return
    }
    const listLabel = (newName || 'Pasted Grocery List').trim()
    setSaving(true)
    setError('')
    try {
      await createShoppingList(
        listLabel,
        picked.map(x => ({ product_id: x.cand.id, quantity: Math.max(1, Math.min(100, Number(x.qty) || 1)) }))
      )
      setNotice(`✓ Saved "${listLabel}" (${picked.length} items)!`)
      setMatchRows([])
      setRawListText('')
      await loadLists()
    } catch (err) {
      setError(err?.message || 'Failed to save matched list.')
    } finally {
      setSaving(false)
    }
  }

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
        <form onSubmit={handleSaveCartAsList} style={{ background: '#eff6ff', border: '1px solid #bfdbfe', borderRadius: 14, padding: 14, marginBottom: 16 }}>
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

        {/* P2: Deterministic WhatsApp / Plain-Text List Parser */}
        <form onSubmit={handleMatchList} style={{ background: '#f0fdf4', border: '1px solid #bbf7d0', borderRadius: 14, padding: 14, marginBottom: 18 }}>
          <label htmlFor="paste-list-input" style={{ display: 'block', fontSize: 13, fontWeight: 800, color: '#166534', marginBottom: 4 }}>
            💬 Paste WhatsApp / Text Grocery List
          </label>
          <p style={{ fontSize: 12, color: '#475569', margin: '0 0 8px' }}>
            One item per line (supports English, Hindi &amp; Marathi — e.g. <em>2 amul butter 100g</em>, <em>1kg atta</em>, <em>500g sakhar</em>). You always review matches before adding.
          </p>
          <textarea
            id="paste-list-input"
            rows={4}
            maxLength={3000}
            className="input"
            value={rawListText}
            onChange={e => setRawListText(e.target.value)}
            placeholder={'2 amul butter 100g\n1kg atta\n500g sakhar'}
            style={{ width: '100%', fontSize: 15, padding: '10px 12px', background: '#fff', resize: 'vertical', marginBottom: 10 }}
          />
          <button type="submit" className="btn btn-primary" disabled={matching || !rawListText.trim()} style={{ background: '#16a34a' }}>
            {matching ? 'Matching items...' : '🔍 Match Items from Catalog'}
          </button>

          {matchRows.length > 0 && (() => {
            const selectedRows = matchRows.filter(r => r.selected)
            const matchedEstTotal = selectedRows.reduce((sum, r) => {
              const c = getChosenCandidate(r)
              return sum + Number(c?.price || 0) * Math.max(1, Number(r.qty) || 1)
            }, 0)
            const formatCandLabel = (c) => {
              const u = String(c.unit || '').trim()
              const nameNorm = String(c.name || '').toLowerCase().replace(/\s+/g, '')
              const unitNorm = u.toLowerCase().replace(/\s+/g, '')
              const showUnit = u && !nameNorm.includes(unitNorm)
              return `${c.name}${showUnit ? ` (${u})` : ''} — ${formatINR(c.price)}${c.in_stock === false ? ' (Out of stock)' : ''}`
            }
            return (
            <div style={{ marginTop: 14, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div style={{ fontSize: 12.5, fontWeight: 700, color: '#0f172a', display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
                <span>Review Matches ({selectedRows.length} selected)</span>
                {selectedRows.length > 0 && (
                  <span style={{ color: '#15803d' }}>Est. {formatINR(matchedEstTotal)}</span>
                )}
              </div>
              {matchRows.map((row, idx) => {
                const cand = getChosenCandidate(row)
                const isOos = cand && cand.in_stock === false
                const lineTotal = cand ? Number(cand.price || 0) * Math.max(1, Number(row.qty) || 1) : 0
                return (
                  <div key={`${row.raw_line}-${idx}`} style={{ background: '#fff', border: row.unitMismatch ? '1px solid #fcd34d' : '1px solid #e2e8f0', borderRadius: 10, padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 6 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <input
                        type="checkbox"
                        checked={row.selected}
                        disabled={!cand || isOos}
                        onChange={e => setMatchRows(prev => prev.map((r, i) => i === idx ? { ...r, selected: e.target.checked } : r))}
                        aria-label={`Select ${row.raw_line}`}
                      />
                      <span style={{ fontSize: 12, color: '#64748b', flex: '1 1 140px' }}>
                        &ldquo;{row.raw_line}&rdquo;
                      </span>
                      {cand && (
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <span style={{ fontSize: 11.5, color: '#64748b' }}>Qty</span>
                          <input
                            type="number"
                            min={1}
                            max={100}
                            value={row.qty}
                            onChange={e => {
                              const nextQty = Math.max(1, Math.min(100, Number(e.target.value) || 1))
                              setMatchRows(prev => prev.map((r, i) => i === idx ? { ...r, qty: nextQty, unitMismatch: false } : r))
                            }}
                            aria-label={`Quantity for ${cand.name}`}
                            style={{ width: 58, padding: '4px 6px', borderRadius: 6, border: '1px solid #cbd5e1', fontSize: 13 }}
                          />
                          <span style={{ fontSize: 12.5, fontWeight: 700, color: '#0f172a', minWidth: 52, textAlign: 'right' }}>
                            {formatINR(lineTotal)}
                          </span>
                        </div>
                      )}
                    </div>
                    {cand ? (
                      <>
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                          <select
                            value={row.chosenId || cand.id}
                            onChange={e => {
                              const newId = Number(e.target.value)
                              const nextCand = (row.candidates || []).find(c => c.id === newId)
                              setMatchRows(prev => prev.map((r, i) => i === idx ? {
                                ...r,
                                chosenId: newId,
                                selected: nextCand?.in_stock !== false,
                                qty: nextCand?.suggested_qty ?? r.baseQty ?? r.qty,
                                unitNote: nextCand?.unit_note ?? null,
                                unitMismatch: Boolean(nextCand?.unit_mismatch),
                              } : r))
                            }}
                            style={{ flex: '1 1 200px', padding: '6px 8px', borderRadius: 8, border: '1px solid #cbd5e1', fontSize: 13, background: '#f8fafc' }}
                          >
                            {(row.candidates || [cand]).map(c => (
                              <option key={c.id} value={c.id}>
                                {formatCandLabel(c)}
                              </option>
                            ))}
                          </select>
                          {isOos && <span style={{ fontSize: 11, color: '#b91c1c', fontWeight: 700 }}>Out of stock</span>}
                        </div>
                        {row.unitNote && (
                          <div style={{
                            fontSize: 11.5,
                            fontWeight: 600,
                            color: row.unitMismatch ? '#b45309' : '#1d4ed8',
                            background: row.unitMismatch ? '#fffbeb' : '#eff6ff',
                            border: `1px solid ${row.unitMismatch ? '#fde68a' : '#bfdbfe'}`,
                            borderRadius: 6,
                            padding: '4px 8px',
                          }}>
                            {row.unitMismatch ? '⚠️ ' : 'ℹ️ '}{row.unitNote}
                          </div>
                        )}
                      </>
                    ) : (
                      <div style={{ fontSize: 12, color: '#b45309', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                        <span>No exact match found.</span>
                        <a
                          href={`https://wa.me/919987502271?text=${encodeURIComponent(`Hi KGS, do you have "${row.raw_line}" available?`)}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          style={{ color: '#15803d', fontWeight: 700, textDecoration: 'none' }}
                        >
                          Ask on WhatsApp →
                        </a>
                      </div>
                    )}
                  </div>
                )
              })}
              <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', flexWrap: 'wrap', marginTop: 6 }}>
                <button type="button" className="btn btn-ghost" style={{ border: '1px solid #cbd5e1', fontSize: 13 }} onClick={handleSaveMatchedAsList} disabled={saving}>
                  📋 Save as Basket
                </button>
                <button type="button" className="btn btn-primary" style={{ fontSize: 13 }} onClick={handleAddMatchedToCart}>
                  🛒 Add Selected to Cart
                </button>
              </div>
            </div>
            )
          })()}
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
