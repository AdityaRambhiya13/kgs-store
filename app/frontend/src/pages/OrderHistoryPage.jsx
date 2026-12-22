import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { getOrderHistory, cancelOrder, getProducts, createListFromOrder } from '../api'
import { motion, AnimatePresence } from 'framer-motion'
import { useCart } from '../CartContext'
import { useAuth } from '../AuthContext'

export default function OrderHistoryPage() {
    const { user } = useAuth()
    const [orders, setOrders] = useState(null)
    const [loading, setLoading] = useState(false)
    const [error, setError] = useState('')
    const navigate = useNavigate()
    const [cancelLoading, setCancelLoading] = useState(null)
    const [cancelMsg, setCancelMsg] = useState('')

    // Privacy: show only last 4 digits
    const maskPhone = (phone = '') => {
        const digits = phone.replace(/\D/g, '')
        if (digits.length >= 4) return '+91 ****' + digits.slice(-4)
        return '****'
    }

    useEffect(() => {
        if (!user) {
            navigate('/')
            return
        }

        const fetchHistory = async () => {
            setLoading(true)
            setError('')
            try {
                const data = await getOrderHistory()
                setOrders(Array.isArray(data) ? data : [])
            } catch (e) {
                setError(e.message || 'Failed to load order history. The server may be starting up — please try again.')
                setOrders([])
            } finally {
                setLoading(false)
            }
        }

        fetchHistory()
    }, [user, navigate])

    const handleRetry = () => {
        if (!user) return
        setLoading(true)
        setError('')
        setOrders(null)
        getOrderHistory()
            .then(data => setOrders(Array.isArray(data) ? data : []))
            .catch(e => { setError(e.message || 'Failed. Please try again.'); setOrders([]) })
            .finally(() => setLoading(false))
    }

    const { addToCart } = useCart()
    const [reorderLoading, setReorderLoading] = useState(null)
    const [savingListToken, setSavingListToken] = useState(null)
    const handleSaveAsList = async (e, orderToken) => {
        e.stopPropagation()
        setSavingListToken(orderToken)
        setCancelMsg('')
        try {
            await createListFromOrder(orderToken)
            navigate('/lists')
        } catch (err) {
            setCancelMsg(err?.message || 'Could not save order as a list.')
        } finally {
            setSavingListToken(null)
        }
    }
    const handleReorder = async (e, order) => {
        e.stopPropagation()
        setCancelMsg('')
        setReorderLoading(order.token)
        try {
            const parsed = JSON.parse(order.items_json || '[]')
            if (!Array.isArray(parsed) || !parsed.length) return
            const liveProducts = await getProducts().catch(() => [])
            const byId = new Map((Array.isArray(liveProducts) ? liveProducts : []).map(p => [p.id, p]))
            const skipped = []
            let added = 0
            parsed.forEach(it => {
                const pid = it.product_id || it.id
                const live = byId.get(pid)
                if (byId.size > 0 && (!live || live.is_visible === false || live.in_stock === false)) {
                    skipped.push(it.name || `Item #${pid}`)
                    return
                }
                const src = live || it
                addToCart({
                    id: pid,
                    name: src.name || it.name,
                    price: Number(src.price ?? it.price ?? 0),
                    mrp: Number(src.mrp ?? it.mrp ?? src.price ?? it.price ?? 0),
                    unit: src.unit || it.unit || 'pc',
                    image_url: src.image_url || it.image_url || '',
                    in_stock: live ? live.in_stock !== false : true,
                }, Number(it.quantity || 1))
                added += 1
            })
            if (added === 0) {
                setCancelMsg('None of the items from this order are currently in stock.')
                return
            }
            if (skipped.length > 0) {
                navigate('/confirm', { state: { reorderNotice: `Skipped unavailable items: ${skipped.join(', ')}` } })
            } else {
                navigate('/confirm')
            }
        } catch {
            setCancelMsg('Could not reorder items from this order.')
        } finally {
            setReorderLoading(null)
        }
    }

    const handleCancel = async (e, token) => {
        e.stopPropagation() // prevent navigating
        if (!window.confirm('Are you sure you want to cancel this order?')) return
        setCancelLoading(token)
        try {
            const res = await cancelOrder(token)
            navigate('/', { state: { cancelMessage: res.message } })
        } catch (err) {
            setCancelMsg(err.message || 'Failed to cancel order')
        } finally {
            setCancelLoading(null)
        }
    }

    const statusColor = s => s === 'Delivered' ? '#10B981' : s === 'Ready for Pickup' ? '#F59E0B' : s === 'Cancelled' ? '#EF4444' : 'var(--primary)'
    const statusEmoji = s => s === 'Delivered' ? '✅' : s === 'Ready for Pickup' ? '🟡' : s === 'Cancelled' ? '❌' : '⏳'

    return (
        <div>
            <div className="confirm-page">
                <motion.div
                    className="confirm-card"
                    initial={{ opacity: 0, y: 24 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.4 }}
                >
                    <div className="back-link" onClick={() => navigate('/')}>← Back to Shop</div>

                    <div style={{ textAlign: 'center', marginBottom: 24 }}>
                        <div style={{ fontSize: 40, marginBottom: 8 }}>📋</div>
                        <h2 style={{ fontSize: 22, fontWeight: 800, marginBottom: 6 }}>My Orders</h2>
                        <p style={{ color: 'var(--text-muted)', fontSize: 14 }}>
                            {user?.phone ? `Orders for ${maskPhone(user.phone)}` : ''}
                        </p>
                    </div>

                    {cancelMsg && (
                        <div style={{ padding: '10px 14px', marginTop: 12, borderRadius: 10, background: 'rgba(239, 68, 68, 0.1)', border: '1px solid rgba(239, 68, 68, 0.25)', color: '#b91c1c', fontSize: 13, fontWeight: 600 }} role="alert">
                            ⚠️ {cancelMsg}
                        </div>
                    )}
                    {error && (
                        <div style={{ textAlign: 'center', marginTop: 24 }}>
                            <p className="error-msg" style={{ marginBottom: 12 }}>⚠️ {error}</p>
                            <button className="btn btn-ghost" onClick={handleRetry} style={{ fontSize: 13 }}>
                                🔄 Retry
                            </button>
                        </div>
                    )}
                    {loading && (
                        <div style={{ textAlign: 'center', margin: '32px 0' }}>
                            <span className="spinner" style={{ width: 32, height: 32 }} />
                            <p style={{ color: 'var(--text-muted)', marginTop: 12, fontSize: 14 }}>Loading your orders...</p>
                        </div>
                    )}

                    <AnimatePresence>
                        {orders !== null && !loading && (
                            <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                                {orders.length === 0 ? (
                                    <div className="empty-state" style={{ marginTop: 0 }}>
                                        <div className="emoji">📭</div>
                                        <h3>No orders found</h3>
                                        <p>No orders placed with this number yet.</p>
                                    </div>
                                ) : (
                                    <div>
                                        <p style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 12 }}>
                                            {orders.length} order{orders.length !== 1 ? 's' : ''} found
                                        </p>
                                        {orders.map(order => (
                                            <motion.div
                                                key={order.token}
                                                className="order-history-card"
                                                whileHover={{ scale: 1.01 }}
                                                onClick={() => navigate(`/status/${order.token}`)}
                                                style={{ cursor: 'pointer' }}
                                            >
                                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                                    <div>
                                                        <div style={{ fontWeight: 700, fontSize: 15 }}>{order.token}</div>
                                                        <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                                                            {order.timestamp} · {order.delivery_type === 'delivery' ? '🚚 Delivery' : '🏪 Pickup'} ({order.delivery_time === 'next_day' ? 'Next Day' : 'Same Day'})
                                                        </div>
                                                    </div>
                                                    <div style={{ textAlign: 'right' }}>
                                                        <div style={{ fontWeight: 700, color: 'var(--primary)' }}>
                                                            ₹{order.total?.toFixed(0)}
                                                        </div>
                                                        <div style={{ fontSize: 12, color: statusColor(order.status), marginTop: 2 }}>
                                                            {statusEmoji(order.status)} {order.status}
                                                        </div>
                                                    </div>
                                                </div>
                                                {order.status === 'Processing' && (
                                                    <div style={{ marginTop: 12, textAlign: 'right' }}>
                                                        <button
                                                            className="btn btn-danger"
                                                            style={{ fontSize: 12, padding: '6px 12px' }}
                                                            onClick={(e) => handleCancel(e, order.token)}
                                                            disabled={cancelLoading === order.token}
                                                        >
                                                            {cancelLoading === order.token ? 'Cancelling...' : 'Cancel Order'}
                                                        </button>
                                                    </div>
                                                )}
                                                {order.status === 'Delivered' && (
                                                    <div style={{ marginTop: 12, display: 'flex', gap: 8, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                                                        <button
                                                            className="btn btn-ghost"
                                                            style={{ fontSize: 12, padding: '6px 12px', border: '1px solid #cbd5e1' }}
                                                            disabled={savingListToken === order.token}
                                                            onClick={(e) => handleSaveAsList(e, order.token)}
                                                        >
                                                            {savingListToken === order.token ? 'Saving...' : '📋 Save as List'}
                                                        </button>
                                                        <button
                                                            className="btn btn-ghost"
                                                            style={{ fontSize: 12, padding: '6px 12px', border: '1px solid #cbd5e1' }}
                                                            disabled={reorderLoading === order.token}
                                                            onClick={(e) => handleReorder(e, order)}
                                                        >
                                                            {reorderLoading === order.token ? 'Checking stock...' : '🔁 Reorder'}
                                                        </button>
                                                        <button
                                                            className="btn btn-primary"
                                                            style={{ fontSize: 12, padding: '6px 12px', background: '#10B981', boxShadow: 'none' }}
                                                            onClick={(e) => {
                                                                e.stopPropagation()
                                                                navigate(`/orders/${order.token}/bill`)
                                                            }}
                                                        >
                                                            📄 Download Bill
                                                        </button>
                                                    </div>
                                                )}
                                            </motion.div>
                                        ))}
                                    </div>
                                )}
                            </motion.div>
                        )}
                    </AnimatePresence>
                </motion.div>
            </div>
        </div>
    )
}
