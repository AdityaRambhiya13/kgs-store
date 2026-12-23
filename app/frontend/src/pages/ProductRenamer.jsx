import { useState, useEffect, useMemo } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { getAdminProducts, updateProduct, adminLogin } from '../api'
import { cleanProductDetails } from '../components/ProductCard'


export default function ProductRenamer() {
  const [token, setToken] = useState(localStorage.getItem('adminToken') || '')
  const [password, setPassword] = useState('')
  const [products, setProducts] = useState([])
  const [loading, setLoading] = useState(false)
  const [status, setStatus] = useState({ type: '', msg: '' })
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [limit, setLimit] = useState(100)
  const [selectedCategory, setSelectedCategory] = useState('All')
  
  // Bulk Replace State
  const [findText, setFindText] = useState('')
  const [replaceText, setReplaceText] = useState('')

  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(search), 300)
    return () => clearTimeout(timer)
  }, [search])

  useEffect(() => {
    if (token) loadData()
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  async function loadData() {
    setLoading(true)
    try {
      const data = await getAdminProducts(token)
      setProducts(data)
    } catch (err) {
      if (err.message.includes('401')) {
        setToken('')
        localStorage.removeItem('adminToken')
      }
      setStatus({ type: 'error', msg: err.message })
    } finally {
      setLoading(false)
    }
  }

  const handleLogin = async (e) => {
    e.preventDefault()
    setLoading(true)
    try {
      const data = await adminLogin(password.trim())
      localStorage.setItem('adminToken', data.access_token)
      setToken(data.access_token)
      setStatus({ type: 'success', msg: 'Logged in!' })
    } catch (err) {
      setStatus({ type: 'error', msg: err.message })
    } finally {
      setLoading(false)
    }
  }

  const uniqueCategories = useMemo(() => {
    const cats = new Set(products.map(p => p.category).filter(Boolean))
    return ['All', ...Array.from(cats).sort()]
  }, [products])

  const filtered = useMemo(() => {
    const lq = debouncedSearch.toLowerCase()
    return products.filter(p => {
      if (selectedCategory !== 'All' && p.category !== selectedCategory) return false
      return (
        p.name.toLowerCase().includes(lq) || 
        (p.base_name && p.base_name.toLowerCase().includes(lq)) ||
        p.category.toLowerCase().includes(lq)
      )
    })
  }, [products, debouncedSearch, selectedCategory])

  const handleUpdate = async (productId, field, value) => {
    try {
      await updateProduct(productId, { [field]: value }, token)
      setProducts(prev => prev.map(p => p.id === productId ? { ...p, [field]: value } : p))
      // Success feedback is silent unless error to keep it fast
    } catch (err) {
      setStatus({ type: 'error', msg: `Failed to update: ${err.message}` })
    }
  }

  const bulkReplace = async () => {
    if (!findText) return
    const targets = filtered.filter(p => p.name.includes(findText))
    if (!targets.length) return
    
    if (!confirm(`Are you sure you want to replace "${findText}" with "${replaceText}" in ${targets.length} products?`)) return
    
    setLoading(true)
    let successCount = 0
    let failCount = 0
    for (const p of targets) {
      try {
        const newName = p.name.replaceAll(findText, replaceText)
        await updateProduct(p.id, { name: newName }, token)
        successCount++
      } catch (err) {
        failCount++
        console.error(`Failed to update ${p.id}`, err)
      }
    }
    await loadData()
    setLoading(false)
    setStatus({
      type: failCount > 0 ? 'error' : 'success',
      msg: failCount > 0
        ? `Updated ${successCount} products (${failCount} failed).`
        : `Successfully updated ${successCount} products!`,
    })
  }

  if (!token) {
    return (
      <div className="renamer-login">
        <motion.form initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} onSubmit={handleLogin} className="login-card">
          <h2>Admin Renamer</h2>
          <input 
            type="password" 
            placeholder="Admin Password" 
            value={password} 
            onChange={(e) => setPassword(e.target.value)}
            required
          />
          <button type="submit" disabled={loading}>{loading ? 'Checking...' : 'Login'}</button>
          {status.msg && <p className={`status ${status.type}`}>{status.msg}</p>}
        </motion.form>
      </div>
    )
  }

  return (
    <div className="renamer-container">
      <header className="renamer-header">
        <div className="header-left">
          <h1>Product Renamer</h1>
          <p>{products.length} Products Loaded</p>
        </div>
        <div className="header-right" style={{ display: 'flex', gap: '15px', alignItems: 'center' }}>
          <select 
            className="category-select"
            value={selectedCategory}
            onChange={(e) => {
              setSelectedCategory(e.target.value)
              setLimit(100)
            }}
          >
            {uniqueCategories.map(cat => (
              <option key={cat} value={cat}>{cat}</option>
            ))}
          </select>
          <input 
            type="text" 
            placeholder="Search products..." 
            className="search-input"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <button className="btn-refresh" onClick={loadData}>Refresh</button>
        </div>
      </header>

      {/* Bulk Tools */}
      <section className="bulk-tools">
        <h3>Bulk Find & Replace</h3>
        <div className="tools-row">
          <input type="text" placeholder="Find text..." value={findText} onChange={e => setFindText(e.target.value)} />
          <span className="arrow">→</span>
          <input type="text" placeholder="Replace with..." value={replaceText} onChange={e => setReplaceText(e.target.value)} />
          <button className="btn-bulk" onClick={bulkReplace} disabled={loading}>
            Replace in {filtered.filter(p => p.name.includes(findText)).length} items
          </button>
        </div>
      </section>

      <div className="renamer-main">
        <table className="renamer-table">
          <thead>
            <tr>
              <th>ID</th>
              <th>Current Name</th>
              <th>Website Preview</th>
              <th>Base Name (Grouping)</th>
              <th>Category</th>
              <th>KSP Price (₹)</th>
              <th>MRP (₹)</th>
              <th>Unit</th>
            </tr>
          </thead>
          <tbody>
            {filtered.slice(0, limit).map(p => (
              <tr key={p.id}>
                <td className="td-id">{p.id}</td>
                <td>
                  <input 
                    className="edit-input"
                    defaultValue={p.name}
                    onBlur={(e) => {
                      if (e.target.value !== p.name) handleUpdate(p.id, 'name', e.target.value)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') e.target.blur()
                    }}
                  />
                </td>
                <td>
                  {(() => {
                    const { title, subtitle } = cleanProductDetails(p);
                    return (
                      <div style={{ fontSize: '13px', lineHeight: '1.3' }}>
                        <span style={{ fontWeight: '600', color: '#3b82f6' }}>{title}</span>
                        <br />
                        <span style={{ fontSize: '10px', color: '#94a3b8', background: '#334155', padding: '2px 8px', borderRadius: '4px', display: 'inline-block', marginTop: '4px', fontWeight: '500' }}>{subtitle}</span>
                      </div>
                    );
                  })()}
                </td>
                <td>
                  <input 
                    className="edit-input"
                    defaultValue={p.base_name || ''}
                    placeholder="Set base name..."
                    onBlur={(e) => {
                      if (e.target.value !== (p.base_name || '')) handleUpdate(p.id, 'base_name', e.target.value)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') e.target.blur()
                    }}
                  />
                </td>
                <td className="td-cat">{p.category}</td>
                <td>
                  <input 
                    className="edit-input td-price"
                    type="number"
                    defaultValue={p.price}
                    onBlur={(e) => {
                      const val = parseFloat(e.target.value)
                      if (!isNaN(val) && val !== p.price) handleUpdate(p.id, 'price', val)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') e.target.blur()
                    }}
                  />
                </td>
                <td>
                  <input 
                    className="edit-input td-price"
                    type="number"
                    defaultValue={p.mrp || 0}
                    style={{ color: '#ef4444' }}
                    onBlur={(e) => {
                      const val = parseFloat(e.target.value)
                      if (!isNaN(val) && val !== p.mrp) handleUpdate(p.id, 'mrp', val)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') e.target.blur()
                    }}
                  />
                </td>
                <td>
                  <input 
                    className="edit-input td-unit"
                    defaultValue={p.unit || 'kg'}
                    onBlur={(e) => {
                      if (e.target.value !== p.unit) handleUpdate(p.id, 'unit', e.target.value)
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') e.target.blur()
                    }}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        
        {filtered.length > limit && (
          <div className="load-more">
            <button onClick={() => setLimit(l => l + 100)}>Load More (+100)</button>
          </div>
        )}
      </div>

      <AnimatePresence>
        {status.msg && (
          <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className={`floating-status ${status.type}`}>
            {status.msg}
          </motion.div>
        )}
      </AnimatePresence>

      <style dangerouslySetInnerHTML={{ __html: `
        .renamer-container { padding: 0 40px 40px 40px; background: #0f172a; min-height: 100vh; color: white; }
        .renamer-header { 
          position: sticky; 
          top: 0; 
          z-index: 100; 
          background: #0f172a; 
          padding: 40px 0 20px 0; 
          margin-bottom: 30px; 
          border-bottom: 1px solid #334155; 
          display: flex; 
          justify-content: space-between; 
          align-items: center; 
        }
        .renamer-header h1 { margin: 0; font-size: 2rem; color: #3b82f6; }
        
        .search-input { background: #1e293b; border: 1px solid #334155; color: white; padding: 10px 20px; border-radius: 10px; width: 300px; }
        .category-select { background: #1e293b; border: 1px solid #334155; color: white; padding: 10px 20px; border-radius: 10px; outline: none; cursor: pointer; font-size: 14px; font-weight: 500; transition: border-color 0.2s; }
        .category-select:focus { border-color: #3b82f6; }
        
        .bulk-tools { background: #1e293b; padding: 20px; border-radius: 15px; margin-bottom: 30px; border: 1px solid #334155; }
        .tools-row { display: flex; gap: 15px; align-items: center; margin-top: 10px; }
        .tools-row input { background: #0f172a; border: 1px solid #334155; color: white; padding: 8px 15px; border-radius: 8px; flex: 1; }
        .btn-bulk { background: #3b82f6; color: white; border: none; padding: 10px 20px; border-radius: 8px; cursor: pointer; font-weight: 600; }
        
        .renamer-main { width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; }
        .renamer-table { width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 15px; overflow: hidden; }
        .renamer-table th { text-align: left; padding: 15px; background: #334155; color: #94a3b8; font-size: 0.8rem; text-transform: uppercase; }
        .renamer-table td { padding: 10px 15px; border-bottom: 1px solid #334155; }
        
        .edit-input { background: transparent; border: 1px solid transparent; color: white; padding: 8px; border-radius: 5px; width: 100%; transition: 0.2s; }
        .edit-input:focus { background: #0f172a; border-color: #3b82f6; outline: none; }
        
        .td-id { color: #64748b; font-family: monospace; }
        .td-cat { color: #94a3b8; }
        .td-price { color: #10b981; font-weight: 600; }
        
        .load-more { text-align: center; margin-top: 30px; }
        .load-more button { background: transparent; border: 1px solid #3b82f6; color: #3b82f6; padding: 10px 30px; border-radius: 10px; cursor: pointer; }
        
        .floating-status { position: fixed; bottom: 30px; right: 30px; padding: 15px 30px; border-radius: 12px; font-weight: 600; box-shadow: 0 10px 30px rgba(0,0,0,0.5); z-index: 1000; }
        .floating-status.success { background: #10b981; color: white; }
        .floating-status.error { background: #ef4444; color: white; }
        
        .renamer-login { display: flex; align-items: center; justify-content: center; height: 100vh; background: #0f172a; }
        .login-card { background: #1e293b; padding: 40px; border-radius: 20px; width: 100%; max-width: 400px; text-align: center; box-shadow: 0 20px 50px rgba(0,0,0,0.5); }
        .login-card input { width: 100%; padding: 15px; margin: 20px 0; background: #0f172a; border: 1px solid #334155; border-radius: 10px; color: white; }
        .login-card button { width: 100%; padding: 15px; background: #3b82f6; color: white; border: none; border-radius: 10px; font-weight: 700; cursor: pointer; }

        @media (max-width: 768px) {
          .renamer-header {
            flex-direction: column;
            gap: 15px;
            align-items: stretch;
          }
          .header-right {
            flex-direction: column;
            align-items: stretch;
            gap: 10px;
          }
          .search-input, .category-select {
            width: 100% !important;
          }
          .tools-row {
            flex-direction: column;
            gap: 10px;
            align-items: stretch;
          }
          .tools-row .arrow {
            text-align: center;
            transform: rotate(90deg);
            margin: 5px 0;
            display: inline-block;
          }
          .renamer-container {
            padding: 0 15px 20px 15px;
          }
          .renamer-header {
            padding: 20px 0 15px 0;
          }
        }
      `}} />
    </div>
  )
}
