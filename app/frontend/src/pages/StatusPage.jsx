import { useState, useEffect, useRef, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { getOrder, cancelOrder } from '../api'
import { buildWsUrl } from '../utils/common'
import ProgressSteps from '../components/ProgressSteps'
import { motion, AnimatePresence } from 'framer-motion'

// Removed unused Token3D lazy import (saves ~978 KB bundle)

// ── Confetti burst ───────────────────────────────────────────
function fireConfetti() {
    const colors = ['#1E3A8A', '#10B981', '#F59E0B', '#EF4444', '#6366F1', '#EC4899']
    for (let i = 0; i < 80; i++) {
        const el = document.createElement('div')
        el.className = 'confetti-piece'
        el.style.left = Math.random() * 100 + 'vw'
        el.style.background = colors[Math.floor(Math.random() * colors.length)]
        el.style.width = (Math.random() * 10 + 6) + 'px'
        el.style.height = (Math.random() * 10 + 6) + 'px'
        el.style.borderRadius = Math.random() > 0.5 ? '50%' : '2px'
        el.style.animationDuration = (Math.random() * 2 + 2) + 's'
        el.style.animationDelay = Math.random() * 0.8 + 's'
        document.body.appendChild(el)
        setTimeout(() => el.remove(), 4000)
    }
}

export default function StatusPage() {
    const { token } = useParams()
    const navigate = useNavigate()
    const [order, setOrder] = useState(null)
    const [loading, setLoading] = useState(true)
    const [notFound, setNotFound] = useState(false)
    const [expanded, setExpanded] = useState(false)
    const celebratedRef = useRef(false)
    const intervalRef = useRef(null)
    const [cancelLoading, setCancelLoading] = useState(false)
    const [cancelMsg, setCancelMsg] = useState('')

    const fetchOrder = useCallback(async (signal) => {
        try {
            const data = await getOrder(token, signal)
            if (signal?.aborted) return
            setOrder(data)
            setNotFound(false)
            const isTerminal = data.status === 'Delivered' || data.status === 'Cancelled'
            if ((data.status === 'Ready for Pickup' || data.status === 'Delivered') && !celebratedRef.current) {
                celebratedRef.current = true
                fireConfetti()
            }
            if (isTerminal && intervalRef.current) {
                clearInterval(intervalRef.current)
                intervalRef.current = null
            }
        } catch (err) {
            if (err?.name === 'AbortError') return
            if (err?.status === 404 || err?.status === 403) {
                setNotFound(true)
                if (intervalRef.current) {
                    clearInterval(intervalRef.current)
                    intervalRef.current = null
                }
            }
        } finally {
            if (!signal?.aborted) setLoading(false)
        }
    }, [token])

    useEffect(() => {
        const controller = new AbortController()
        
        // Initial fetch
        fetchOrder(controller.signal)

        let ws = null
        let closed = false
        let reconnectTimer = null
        const connectWs = () => {
            if (closed) return
            try {
                ws = new WebSocket(buildWsUrl('customer', localStorage.getItem('kgsToken') || ''))
                ws.onmessage = (event) => {
                    try {
                        const data = JSON.parse(event.data)
                        if ((data.type === 'status_update' || data.type === 'payment_confirmed' || data.type === 'payment_rejected') && data.token === token) {
                            fetchOrder(controller.signal)
                        }
                    } catch (err) {
                        console.error("WS parse error:", err)
                    }
                }
                ws.onclose = () => {
                    if (!closed) {
                        reconnectTimer = setTimeout(connectWs, 5000)
                    }
                }
                ws.onerror = () => {}
            } catch {
                // websocket optional fallback
            }
        }
        connectWs()

        // Polling fallback (every 10s) so updates still arrive on flaky mobile networks
        intervalRef.current = setInterval(() => {
            fetchOrder(controller.signal)
        }, 10000)

        return () => {
            closed = true
            controller.abort()
            if (intervalRef.current) {
                clearInterval(intervalRef.current)
                intervalRef.current = null
            }
            if (reconnectTimer) clearTimeout(reconnectTimer)
            if (ws) ws.close()
        }
    }, [token, fetchOrder])

    const handleCancel = async () => {
        setCancelLoading(true)
        try {
            const res = await cancelOrder(token)
            navigate('/', { state: { cancelMessage: res.message } })
        } catch (err) {
            setCancelMsg(err.message || 'Failed to cancel order')
        } finally {
            setCancelLoading(false)
        }
    }

    const isReady = order?.status === 'Ready for Pickup'
    const isDelivered = order?.status === 'Delivered'
    const isCancelled = order?.status === 'Cancelled'
    const deliveryType = order?.delivery_type || 'pickup'
    const deliveryTime = order?.delivery_time || 'same_day'
    let addressObj = null
    if (order?.address) {
        try { addressObj = JSON.parse(order.address) } catch { addressObj = { raw: order.address } }
    }

    let items = []
    if (order?.items_json) {
        try { items = typeof order.items_json === 'string' ? JSON.parse(order.items_json) : order.items_json } catch { items = [] }
    }

    if (loading) {
        return (
            <div className="status-page">
                <div className="status-center" style={{ margin: '80px auto', display: 'flex', justifyContent: 'center' }}>
                    <div className="spinner" style={{ width: 48, height: 48, borderWidth: 4 }} />
                </div>
            </div>
        )
    }

    if (notFound) {
        return (
            <div className="status-page">
                <div className="status-center">
                    <div className="empty-state card" style={{ marginTop: 60 }}>
                        <div className="emoji">😕</div>
                        <h3>Order Not Found</h3>
                        <p>Token <strong>{token}</strong> doesn't exist.</p>
                        <button className="btn btn-primary" onClick={() => navigate('/')} style={{ marginTop: 20 }}>
                            🛍️ Back to Shop
                        </button>
                    </div>
                </div>
            </div>
        )
    }

    return (
        <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.3 }}
        >
            <div className="status-page" style={{ padding: '0 16px 60px' }}>
                <div className="status-center" style={{ maxWidth: '600px', margin: '0 auto', display: 'flex', flexDirection: 'column', gap: '24px' }}>

                    {/* Order Status Card */}
                    <div className="card" style={{ padding: '32px 20px', textAlign: 'center' }}>
                        <ProgressSteps status={order.status} deliveryType={deliveryType} />

                        <motion.div className="status-message" style={{ marginTop: 32 }} layout transition={{ duration: 0.4 }}>
                            <h3 style={{ fontSize: 22, marginBottom: 8, color: isCancelled ? 'var(--danger)' : isDelivered ? 'var(--secondary)' : 'var(--text)' }}>
                                {isCancelled ? 'Order Cancelled' : isDelivered ? 'Delivered!' : isReady ? (deliveryType === 'delivery' ? 'Out for Delivery!' : 'Ready for Pickup!') : 'Preparing'}
                            </h3>
                            <p style={{ color: 'var(--text-muted)', fontSize: 15, lineHeight: 1.5 }}>
                                {isCancelled
                                    ? 'This order was cancelled. Any reserved stock has been released.'
                                    : isDelivered
                                        ? 'Thanks for choosing KGS!'
                                        : isReady
                                            ? (deliveryType === 'delivery' ? "We'll be at your doorstep shortly." : 'Please collect your items at the counter.')
                                            : "We're packing your items. You'll be notified when ready."}
                            </p>

                            {/* ETA Chip — shown only while processing */}
                            {!isDelivered && !isReady && !isCancelled && (
                                <motion.div
                                    className="order-eta-chip"
                                    style={{ margin: '16px auto 0', display: 'inline-flex' }}
                                    initial={{ opacity: 0, scale: 0.9 }}
                                    animate={{ opacity: 1, scale: 1 }}
                                    transition={{ delay: 0.3, type: 'spring', stiffness: 300, damping: 22 }}
                                >
                                    {deliveryTime === 'next_day'
                                        ? '📅 Estimated delivery: tomorrow by 10 AM'
                                        : deliveryType === 'delivery'
                                            ? '🚚 Est. delivery in ~60–90 mins'
                                            : '⚡ Est. ready for pickup in ~60–90 mins'}
                                </motion.div>
                            )}

                            {/* Payment Verification Note for UPI */}
                            {order.payment_method === 'upi' && order.payment_status !== 'paid' && !isDelivered && (
                                <motion.div 
                                    initial={{ opacity: 0, y: 10 }}
                                    animate={{ opacity: 1, y: 0 }}
                                    style={{ 
                                        marginTop: 20, 
                                        padding: '12px 16px', 
                                        background: order.payment_status === 'rejected' ? 'rgba(239, 68, 68, 0.1)' : 'rgba(245, 158, 11, 0.1)', 
                                        borderRadius: 12,
                                        border: order.payment_status === 'rejected' ? '1px solid rgba(239, 68, 68, 0.2)' : '1px solid rgba(245, 158, 11, 0.2)',
                                        fontSize: 14,
                                        color: order.payment_status === 'rejected' ? '#b91c1c' : '#b45309',
                                        lineHeight: 1.4
                                    }}
                                >
                                    {order.payment_status === 'rejected' ? (
                                        <>
                                            <strong>⚠️ Payment Verification Issue</strong><br/>
                                            We couldn&apos;t find this payment yet. Please share your payment screenshot or UTR with us so we can confirm your order right away.
                                            <div style={{ display: 'flex', gap: 8, marginTop: 10, flexWrap: 'wrap' }}>
                                                <a
                                                    href={`https://wa.me/919987502271?text=${encodeURIComponent(`Hi KGS, sharing UPI payment screenshot for Order #${order.token}`)}`}
                                                    target="_blank"
                                                    rel="noopener noreferrer"
                                                    style={{ padding: '7px 12px', borderRadius: 8, background: '#16a34a', color: '#fff', fontWeight: 700, fontSize: 13, textDecoration: 'none' }}
                                                >
                                                    💬 WhatsApp Store
                                                </a>
                                                <a
                                                    href="tel:+919987502271"
                                                    style={{ padding: '7px 12px', borderRadius: 8, background: '#fff', color: '#1d4ed8', border: '1px solid #bfdbfe', fontWeight: 700, fontSize: 13, textDecoration: 'none' }}
                                                >
                                                    📞 Call 99875 02271
                                                </a>
                                            </div>
                                        </>
                                    ) : (
                                        <>
                                            <strong>✨ Payment Verification in Progress</strong><br/>
                                            We&apos;re confirming your payment{order.payment_ref ? ` (Ref: ${order.payment_ref})` : ''}. Your delivery OTP will appear here shortly!
                                        </>
                                    )}
                                </motion.div>
                            )}
                        </motion.div>
                    </div>

                    {/* Order Summary Card */}
                    <div className="card" style={{ padding: '24px' }}>
                        <h3 style={{ fontSize: 16, marginBottom: 20, color: 'var(--text)', borderBottom: '1px solid var(--border)', paddingBottom: '12px' }}>Order Summary</h3>

                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px', marginBottom: '24px' }}>
                            <div>
                                <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 4 }}>Order ID</div>
                                <div className="badge badge-primary" style={{ fontSize: 14, padding: '4px 10px', letterSpacing: '1px' }}>{token}</div>
                            </div>
                            <div>
                                <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 4 }}>Date</div>
                                <div style={{ fontWeight: 600 }}>{order?.timestamp?.split(' ')[0] || '-'}</div>
                            </div>
                            <div>
                                <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 4 }}>Amount</div>
                                <div style={{ fontWeight: 700, color: 'var(--secondary)', fontSize: 16 }}>₹{order?.total?.toFixed(0)}</div>
                            </div>
                            <div>
                                <div style={{ fontSize: 13, color: 'var(--text-muted)', marginBottom: 4 }}>Payment Mode</div>
                                <div style={{ fontWeight: 600 }}>
                                            {order.payment_method === 'upi'
                                                ? (order.payment_status === 'paid' ? 'UPI (Paid ✅)' : order.payment_status === 'rejected' ? 'UPI (Not Received ❌)' : 'UPI (Pending Verification ⏳)')
                                                : `Pay at ${deliveryType === 'delivery' ? 'Delivery' : 'Store'}`}
                                        </div>
                            </div>
                        </div>
                    </div>

                    {/* Delivery Details Card */}
                    <div className="card" style={{ padding: '24px' }}>
                        <h3 style={{ fontSize: 16, marginBottom: 16, color: 'var(--text)', borderBottom: '1px solid var(--border)', paddingBottom: '12px' }}>Delivery Details</h3>

                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: addressObj ? 16 : 0 }}>
                            <span style={{ fontWeight: 600, display: 'flex', alignItems: 'center', gap: 6, fontSize: 15 }}>
                                {deliveryType === 'delivery' ? '🚚 Home Delivery' : '🏪 Store Pickup'}
                                <span style={{ color: 'var(--text-muted)', fontSize: 13, fontWeight: 500 }}>({deliveryTime === 'next_day' ? 'Next Day' : 'Same Day'})</span>
                            </span>
                        </div>

                        {/* OTP Card — shown for delivery orders, visible to customer only */}
                        {order?.delivery_otp && deliveryType === 'delivery' && !isDelivered && (
                            <div style={{ background: 'linear-gradient(135deg, rgba(30,58,138,0.07), rgba(99,102,241,0.07))', border: '2px solid var(--primary)', borderRadius: 14, padding: '16px 20px', marginBottom: 16, textAlign: 'center' }}>
                                <div style={{ fontSize: 11, fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '1px', marginBottom: 6 }}>🔐 Your Delivery OTP</div>
                                <div style={{ fontSize: 36, fontWeight: 900, color: 'var(--primary)', letterSpacing: '10px', marginBottom: 8 }}>{order.delivery_otp}</div>
                                <div style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 }}>Give this OTP to the delivery person when they arrive. <strong>Do not share with anyone else.</strong></div>
                            </div>
                        )}

                        {deliveryType === 'delivery' && addressObj && (
                            <div style={{ fontSize: 14, color: 'var(--text-muted)', lineHeight: 1.6, background: 'var(--bg-surface)', padding: 12, borderRadius: 8 }}>
                                {addressObj.raw ? addressObj.raw : (
                                    <>
                                        <strong>{addressObj.flat_no}, {addressObj.building_name}</strong><br />
                                        {addressObj.road_name}, {addressObj.area_name}<br />
                                        {addressObj.landmark && <span>Landmark: {addressObj.landmark}<br /></span>}
                                        PIN: {addressObj.pincode}
                                    </>
                                )}
                            </div>
                        )}
                    </div>

                    {/* Action Buttons */}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '8px' }}>
                        {items.length > 0 && (
                            <div style={{ marginBottom: 4 }}>
                                <motion.button className="btn btn-primary" onClick={() => setExpanded(e => !e)} style={{ width: '100%', justifyContent: 'center', minHeight: '44px' }}>
                                    {expanded ? 'Hide Details' : 'View Order Details'}
                                </motion.button>
                                <AnimatePresence>
                                    {expanded && (
                                        <motion.div
                                            initial={{ height: 0, opacity: 0 }}
                                            animate={{ height: 'auto', opacity: 1 }}
                                            exit={{ height: 0, opacity: 0 }}
                                            transition={{ duration: 0.3 }}
                                            style={{ overflow: 'hidden' }}
                                        >
                                            <div className="card" style={{ marginTop: 16, padding: 16, textAlign: 'left' }}>
                                                {items.map((item, i) => (
                                                    <div key={i} className="confirm-item-row" style={{ padding: '8px 0', borderBottom: '1px solid var(--border)' }}>
                                                        <span>{item.name} × {item?.quantity || 1}</span>
                                                        <span style={{ fontWeight: 600, color: 'var(--secondary)' }}>
                                                            ₹{Number(item?.subtotal || (item?.price || 0) * (item?.quantity || 1)).toFixed(0)}
                                                        </span>
                                                    </div>
                                                ))}
                                                <div className="confirm-total" style={{ paddingTop: 12, marginTop: 4 }}>
                                                    <span style={{ fontWeight: 600 }}>Total</span>
                                                    <span style={{ color: 'var(--primary)', fontWeight: 700, fontSize: 16 }}>₹{Number(order?.total || 0).toFixed(0)}</span>
                                                </div>
                                            </div>
                                        </motion.div>
                                    )}
                                </AnimatePresence>
                            </div>
                        )}

                        {order?.status === 'Processing' && (
                            <>
                                {cancelMsg && (
                                    <div style={{ padding: '12px', background: cancelMsg.includes('blocked') ? 'rgba(239, 68, 68, 0.1)' : 'rgba(245, 158, 11, 0.1)', borderRadius: '8px', color: cancelMsg.includes('blocked') ? 'var(--danger)' : 'var(--accent)', fontSize: '13px', textAlign: 'center' }}>
                                        {cancelMsg}
                                    </div>
                                )}
                                <motion.button
                                    className="btn btn-danger"
                                    onClick={handleCancel}
                                    disabled={cancelLoading}
                                    whileTap={{ scale: 0.98 }}
                                    style={{ width: '100%', padding: '14px', fontSize: 15, justifyContent: 'center', minHeight: '44px' }}
                                >
                                    {cancelLoading ? 'Cancelling...' : 'Cancel Order'}
                                </motion.button>
                            </>
                        )}

                        <motion.button
                            className="btn btn-outline"
                            onClick={() => navigate('/')}
                            whileTap={{ scale: 0.98 }}
                            style={{ width: '100%', padding: '14px', fontSize: 15, justifyContent: 'center', minHeight: '44px' }}
                        >
                            Start New Order
                        </motion.button>
                    </div>

                </div>
            </div>
        </motion.div>
    )
}
