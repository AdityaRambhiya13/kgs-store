import { useState, useEffect, useRef } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { useCart } from '../CartContext'
import { placeOrder, cancelOrder, getStoreConfig } from '../api'
import PhoneVerifyCard from '../components/PhoneVerifyCard'
import { formatINR } from '../utils/pricing'
import { motion, AnimatePresence } from 'framer-motion'
import { useAuth } from '../AuthContext'

// ── Confetti burst ──────────────────────────────────────────────
function fireConfetti() {
    const colors = ['#1E3A8A', '#10B981', '#F59E0B', '#EF4444', '#6366F1', '#EC4899', '#38BDF8']
    for (let i = 0; i < 90; i++) {
        const el = document.createElement('div')
        el.className = 'confetti-piece'
        el.style.left = Math.random() * 100 + 'vw'
        el.style.background = colors[Math.floor(Math.random() * colors.length)]
        el.style.width = (Math.random() * 10 + 5) + 'px'
        el.style.height = (Math.random() * 10 + 5) + 'px'
        el.style.borderRadius = Math.random() > 0.5 ? '50%' : '3px'
        el.style.animationDuration = (Math.random() * 2 + 2.2) + 's'
        el.style.animationDelay = Math.random() * 0.6 + 's'
        document.body.appendChild(el)
        setTimeout(() => el.remove(), 5000)
    }
}

function CheckmarkSVG() {
    return (
        <motion.svg
            width="80" height="80" viewBox="0 0 80 80" fill="none"
            xmlns="http://www.w3.org/2000/svg"
            initial={{ scale: 0.5, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ type: 'spring', stiffness: 260, damping: 18, delay: 0.1 }}
        >
            <motion.circle
                cx="40" cy="40" r="38"
                stroke="#2563EB" strokeWidth="4" fill="rgba(37,99,235,0.1)"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.6, ease: 'easeOut', delay: 0.15 }}
            />
            <motion.path
                d="M22 40L35 53L58 28"
                stroke="#2563EB" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round"
                fill="none"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.5, ease: 'easeOut', delay: 0.5 }}
            />
        </motion.svg>
    )
}

export default function ConfirmPage() {
    const { cartItems, cartTotal, clearCart } = useCart()
    const { user, updateAddress, completeAuth, markPhoneVerified } = useAuth()
    const navigate = useNavigate()
    const location = useLocation()
    const reorderNotice = location.state?.reorderNotice || ''

    const [error, setError] = useState('')
    const [loading, setLoading] = useState(false)
    const [apiError, setApiError] = useState('')
    const [orderPlaced, setOrderPlaced] = useState(false)
    const [deliveryType, setDeliveryType] = useState('pickup')
    const [deliveryTime, setDeliveryTime] = useState('same_day')
    const [deliverySlot, setDeliverySlot] = useState('')
    const [substitutionPref, setSubstitutionPref] = useState('call_me')
    const [deliveryNote, setDeliveryNote] = useState('')
    const [customerGstin, setCustomerGstin] = useState('')
    const [paymentMethod, setPaymentMethod] = useState('cod')  // 'upi' | 'cod'
    const [confirmDialogOpen, setConfirmDialogOpen] = useState(false)
    const [storeConfig, setStoreConfig] = useState({
        serviceable_pincodes: ['421202', '421201', '421203'],
        delivery_slots: ['09:00-12:00', '13:00-17:00', '17:30-21:00'],
        free_delivery_threshold: 1000,
        delivery_fee: 40,
    })

    useEffect(() => {
        getStoreConfig().then(cfg => {
            if (cfg && Array.isArray(cfg.serviceable_pincodes)) {
                setStoreConfig(cfg)
            }
        }).catch(() => {})
    }, [])

    const FREE_DELIVERY_THRESHOLD = Number(storeConfig.free_delivery_threshold ?? 1000)
    const DELIVERY_FEE = Number(storeConfig.delivery_fee ?? 40)

    const isFreeDelivery = cartTotal >= FREE_DELIVERY_THRESHOLD
    const activeDeliveryFee = (deliveryType === 'delivery' && !isFreeDelivery) ? DELIVERY_FEE : 0
    const finalTotal = cartTotal + activeDeliveryFee

    const [step, setStep] = useState('form')
    const [token, setToken] = useState('')
    const [deliveryOtp, setDeliveryOtp] = useState('')
    const [cancelLoading, setCancelLoading] = useState(false)
    const [cancelMsg, setCancelMsg] = useState('')
    const [copied, setCopied] = useState(false)
    const confettiFired = useRef(false)

    const [addressForm, setAddressForm] = useState({
        flat_no: '', building_name: '', road_name: '', area_name: '', landmark: '', pincode: ''
    })
    const [saveAsHome, setSaveAsHome] = useState(true)

    useEffect(() => {
        if (user?.address) {
            try {
                const parsed = typeof user.address === 'string' ? JSON.parse(user.address) : user.address;
                if (parsed && typeof parsed === 'object') {
                    setAddressForm(prev => ({ ...prev, ...parsed }));
                }
            } catch (e) {
                console.error("Failed to parse address in ConfirmPage:", e);
            }
        }
    }, [user])

    const handleAddressChange = (e) => {
        const { name, value } = e.target
        setAddressForm(prev => ({ ...prev, [name]: value }))
    }

    useEffect(() => {
        if (cartItems.length === 0 && !orderPlaced) navigate('/')
    }, [cartItems, navigate, orderPlaced])

    useEffect(() => {
        if (step === 'success' && !confettiFired.current) {
            confettiFired.current = true
            setTimeout(fireConfetti, 250)
        }
    }, [step])

    // Called after user confirms payment method in dialog
    const handleSubmit = async () => {
        setError('')
        setApiError('')
        setLoading(true)
        setConfirmDialogOpen(false)
        try {
            const items = cartItems.map(item => ({
                product_id: item.id, name: item.name, price: item.price,
                quantity: item.quantity, unit: item.unit || 'kg'
            }))
            // Only home delivery gets a payment choice; pickup is always COD
            const effectivePayment = deliveryType === 'delivery' ? paymentMethod : 'cod'
            const cleanGstin = customerGstin.trim().toUpperCase()
            if (cleanGstin && !/^[0-9A-Z]{15}$/.test(cleanGstin)) {
                setError('GSTIN must be exactly 15 alphanumeric characters (or leave blank).')
                setLoading(false); return
            }
            const payload = {
                items,
                total: finalTotal,
                delivery_type: deliveryType,
                delivery_time: deliveryTime,
                delivery_slot: deliverySlot || undefined,
                substitution_pref: substitutionPref,
                delivery_note: deliveryNote.trim() || undefined,
                customer_gstin: cleanGstin || undefined,
                payment_method: effectivePayment
            }

            if (deliveryType === 'delivery') {
                if (!addressForm.flat_no || !addressForm.building_name || !addressForm.road_name || !addressForm.area_name || !addressForm.pincode) {
                    setError('Please fill in all required address fields.')
                    setLoading(false); return
                }
                if (addressForm.pincode.length !== 6) {
                    setError('Pincode must be exactly 6 digits.')
                    setLoading(false); return
                }
                if (!storeConfig.serviceable_pincodes.includes(addressForm.pincode)) {
                    setError(`Home delivery currently serves PINs: ${storeConfig.serviceable_pincodes.join(', ')}. Switch to free Store Pickup or message us on WhatsApp.`)
                    setLoading(false); return
                }
                payload.address = addressForm
                payload.save_as_home = saveAsHome
            }

            const result = await placeOrder(payload, user.token)
            setToken(result.token)
            if (result.delivery_otp) setDeliveryOtp(result.delivery_otp)
            setOrderPlaced(true)
            clearCart()

            if (deliveryType === 'delivery' && saveAsHome && updateAddress) {
                updateAddress(addressForm)
            }

            if (effectivePayment === 'upi') {
                // Redirect to UPI payment page — do NOT show success here
                navigate('/pay/upi', { state: { orderToken: result.token, total: finalTotal } })
                return
            }
            // COD: show standard success screen
            setStep('success')
        } catch (err) {
            setApiError(err.message || 'Something went wrong. Please try again.')
        } finally {
            setLoading(false)
        }
    }

    // Validate form then open confirmation dialog
    const handleProceedClick = () => {
        setError('')
        if (deliveryType === 'delivery') {
            if (!addressForm.flat_no || !addressForm.building_name || !addressForm.road_name || !addressForm.area_name || !addressForm.pincode) {
                setError('Please fill in all required address fields.')
                return
            }
            if (addressForm.pincode.length !== 6) {
                setError('Pincode must be exactly 6 digits.')
                return
            }
            if (!storeConfig.serviceable_pincodes.includes(addressForm.pincode)) {
                setError(`Home delivery currently serves PINs: ${storeConfig.serviceable_pincodes.join(', ')}. Switch to free Store Pickup or message us on WhatsApp.`)
                return
            }
        }
        const cleanGstin = customerGstin.trim().toUpperCase()
        if (cleanGstin && !/^[0-9A-Z]{15}$/.test(cleanGstin)) {
            setError('GSTIN must be exactly 15 alphanumeric characters (or leave blank).')
            return
        }
        setConfirmDialogOpen(true)
    }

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

    const handleCopyToken = () => {
        navigator.clipboard?.writeText(token).catch(() => { })
        setCopied(true)
        setTimeout(() => setCopied(false), 2200)
    }

    const etaText = deliveryTime === 'next_day'
        ? '📅 Delivered tomorrow by 10 AM'
        : deliveryType === 'pickup'
            ? '⚡ Ready for pickup in 60 mins'
            : '🚚 Delivered in 60–90 mins'

    const whatsappMsg = encodeURIComponent(
        `Hi KGS! My order token is *${token}*. Please confirm my ${deliveryType === 'delivery' ? 'home delivery' : 'store pickup'} order.`
    )
    const whatsappUrl = `https://wa.me/919987502271?text=${whatsappMsg}`

    return (
        <div>
            <div className="confirm-page">
                <AnimatePresence mode="wait">
                    {step === 'form' && (
                        <motion.div
                            key="form"
                            className="confirm-card"
                            initial={{ opacity: 0, y: 24 }}
                            animate={{ opacity: 1, y: 0 }}
                            exit={{ opacity: 0, y: -20 }}
                            transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
                        >
                            <div className="back-link" onClick={() => navigate('/')}>
                                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" style={{ marginRight: '4px' }}><path d="M19 12H5M12 19l-7-7 7-7"/></svg>
                                Back to Shop
                            </div>
                            <h2 style={{ fontSize: 24, fontWeight: 800, marginBottom: 8 }}>📋 Confirm Your Order</h2>
                            <p style={{ color: 'var(--text-muted)', fontSize: 14, marginBottom: 24 }}>Review your items and place your order</p>

                            {user && !user.phone_verified && (
                                <PhoneVerifyCard
                                    initialPhone={user.phone || ''}
                                    onVerified={(res) => {
                                        if (res?.access_token) completeAuth(res)
                                        else if (res?.phone_verified) markPhoneVerified(res.phone)
                                    }}
                                />
                            )}

                            {/* Order Summary */}
                            <div className="confirm-order-summary">
                                <h3>Order Summary</h3>
                                {cartItems.map(item => (
                                    <div key={item.id} className="confirm-item-row">
                                        <span>{item.name} × {item.quantity}</span>
                                        <span style={{ fontWeight: 600, color: 'var(--text)' }}>
                                            ₹{(item.price * item.quantity).toFixed(0)}
                                        </span>
                                    </div>
                                ))}
                                
                                {deliveryType === 'delivery' && (
                                    <>
                                        <div className="confirm-item-row delivery-fee-row" style={{ marginTop: '8px', paddingTop: '8px', borderTop: '1px dashed var(--border)' }}>
                                            <span style={{ color: 'var(--text-muted)' }}>Delivery Fee</span>
                                            <span style={{ fontWeight: 600, color: activeDeliveryFee > 0 ? 'var(--text)' : 'var(--secondary)' }}>
                                                {activeDeliveryFee > 0 ? `₹${activeDeliveryFee}` : '🎉 FREE'}
                                            </span>
                                        </div>
                                        {!isFreeDelivery && (
                                            <div style={{ marginTop: 6, padding: '6px 10px', background: 'rgba(16,185,129,0.08)', borderRadius: 8, fontSize: 12, color: 'var(--secondary)', textAlign: 'center' }}>
                                                Add ₹{(FREE_DELIVERY_THRESHOLD - cartTotal).toFixed(0)} more for <strong>FREE delivery</strong> 🚀
                                            </div>
                                        )}
                                    </>
                                )}

                                <div className="confirm-total">
                                    <span>To Pay</span>
                                    <span style={{ color: 'var(--primary)', fontSize: '24px' }}>{formatINR(finalTotal)}</span>
                                </div>
                            </div>

                            {reorderNotice && (
                                <div role="status" style={{ marginBottom: 14, padding: '10px 12px', borderRadius: 10, background: '#fffbeb', border: '1px solid #fde68a', color: '#92400e', fontSize: 13, fontWeight: 600 }}>
                                    ℹ️ {reorderNotice}
                                </div>
                            )}

                            {/* Delivery Type */}
                            <div className="delivery-toggle">
                                <label>Delivery Method</label>
                                <div className="delivery-options">
                                    <button className={`delivery-option ${deliveryType === 'pickup' ? 'active' : ''}`} onClick={() => { setDeliveryType('pickup'); setError('') }} type="button">
                                        🏪 Store Pickup
                                    </button>
                                    <button className={`delivery-option ${deliveryType === 'delivery' ? 'active' : ''}`} onClick={() => { setDeliveryType('delivery'); setError('') }} type="button">
                                        🚚 Home Delivery
                                    </button>
                                </div>
                            </div>

                            {/* Payment Method — only for home delivery */}
                            {deliveryType === 'delivery' && (
                                <div className="delivery-toggle" style={{ marginTop: '16px' }}>
                                    <label>💳 Payment Method</label>
                                    <div className="delivery-options">
                                        <button
                                            className={`delivery-option ${paymentMethod === 'upi' ? 'active' : ''}`}
                                            onClick={() => setPaymentMethod('upi')} type="button"
                                        >
                                            📲 UPI
                                        </button>
                                        <button
                                            className={`delivery-option ${paymentMethod === 'cod' ? 'active' : ''}`}
                                            onClick={() => setPaymentMethod('cod')} type="button"
                                        >
                                            💵 Cash on Delivery
                                        </button>
                                    </div>
                                </div>
                            )}

                            <div className="delivery-toggle" style={{ marginTop: '16px' }}>
                                <label>Schedule Time</label>
                                <div className="delivery-options">
                                    <button className={`delivery-option ${deliveryTime === 'same_day' ? 'active' : ''}`} onClick={() => setDeliveryTime('same_day')} type="button" style={{ fontSize: 14 }}>
                                        ⚡ Same Day
                                    </button>
                                    <button className={`delivery-option ${deliveryTime === 'next_day' ? 'active' : ''}`} onClick={() => setDeliveryTime('next_day')} type="button" style={{ fontSize: 14 }}>
                                        📅 Next Day
                                    </button>
                                </div>
                                {deliveryType === 'delivery' && (storeConfig.delivery_slots || []).length > 0 && (
                                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 10 }}>
                                        {storeConfig.delivery_slots.map(slot => (
                                            <button
                                                key={slot}
                                                type="button"
                                                onClick={() => setDeliverySlot(prev => prev === slot ? '' : slot)}
                                                style={{
                                                    padding: '6px 12px',
                                                    borderRadius: 999,
                                                    border: deliverySlot === slot ? '1.5px solid #2563eb' : '1px solid #cbd5e1',
                                                    background: deliverySlot === slot ? '#eff6ff' : '#fff',
                                                    color: deliverySlot === slot ? '#1d4ed8' : '#475569',
                                                    fontSize: 12,
                                                    fontWeight: 700,
                                                    cursor: 'pointer',
                                                }}
                                            >
                                                🕐 {slot}
                                            </button>
                                        ))}
                                    </div>
                                )}
                                {deliveryType === 'pickup' && (
                                    <p style={{ fontSize: 12.5, color: '#475569', marginTop: 8 }}>
                                        📍 Pickup at G3, G4, Vasant Chamber, Gupte Rd, Dombivli (W) · Open 9 AM–10 PM
                                    </p>
                                )}
                            </div>

                            {/* Substitution Preference */}
                            <div className="delivery-toggle" style={{ marginTop: '16px', marginBottom: '16px' }}>
                                <label>If an item is unavailable while packing</label>
                                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 6 }}>
                                    {[
                                        { id: 'call_me', label: '📞 Call me first' },
                                        { id: 'best_match', label: '⇄ Best equivalent' },
                                        { id: 'refund', label: '₹ Remove / refund' },
                                    ].map(opt => (
                                        <button
                                            key={opt.id}
                                            type="button"
                                            onClick={() => setSubstitutionPref(opt.id)}
                                            style={{
                                                padding: '7px 12px',
                                                borderRadius: 10,
                                                border: substitutionPref === opt.id ? '1.5px solid #2563eb' : '1px solid #cbd5e1',
                                                background: substitutionPref === opt.id ? '#eff6ff' : '#fff',
                                                color: substitutionPref === opt.id ? '#1d4ed8' : '#475569',
                                                fontSize: 12.5,
                                                fontWeight: 700,
                                                cursor: 'pointer',
                                            }}
                                        >
                                            {opt.label}
                                        </button>
                                    ))}
                                </div>
                            </div>

                            <div className="confirm-phone-group" style={{ marginBottom: 16 }}>
                                <label>Customer Details</label>
                                <div style={{ background: 'var(--bg-surface)', padding: '12px', borderRadius: '8px', fontSize: 14 }}>
                                    <strong>{user.name || 'User'}</strong><br />
                                    📞 {user.phone}
                                </div>
                            </div>

                            {deliveryType === 'delivery' && (
                                <div className="address-form-group" style={{ marginBottom: 16 }}>
                                    <h3 style={{ fontSize: 16, marginBottom: 12 }}>Delivery Address</h3>
                                    <div className="confirm-address-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginBottom: '12px' }}>
                                        <div>
                                            <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Flat / Wing No. *</label>
                                            <input type="text" className="input" name="flat_no" value={addressForm.flat_no} onChange={handleAddressChange} style={{ padding: '10px', fontSize: 16 }} />
                                        </div>
                                        <div>
                                            <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Building/Society *</label>
                                            <input type="text" className="input" name="building_name" value={addressForm.building_name} onChange={handleAddressChange} style={{ padding: '10px', fontSize: 16 }} />
                                        </div>
                                    </div>
                                    <div className="confirm-address-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginBottom: '12px' }}>
                                        <div>
                                            <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Road/Street *</label>
                                            <input type="text" className="input" name="road_name" value={addressForm.road_name} onChange={handleAddressChange} style={{ padding: '10px', fontSize: 16 }} />
                                        </div>
                                        <div>
                                            <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Area/Locality *</label>
                                            <input type="text" list="dombivli-areas" className="input" name="area_name" value={addressForm.area_name} onChange={handleAddressChange} style={{ padding: '10px', fontSize: 16 }} placeholder="e.g., Gupte Road" />
                                            <datalist id="dombivli-areas">
                                                <option value="Gupte Road, Dombivli West" />
                                                <option value="Vishnu Nagar, Dombivli West" />
                                                <option value="Garibacha Wada, Dombivli West" />
                                                <option value="Phadke Road, Dombivli East" />
                                                <option value="Tilak Nagar, Dombivli East" />
                                                <option value="Ramnagar, Dombivli East" />
                                                <option value="Manpada, Dombivli East" />
                                                <option value="Sagaon, Dombivli East" />
                                            </datalist>
                                        </div>
                                    </div>
                                    <div className="confirm-address-grid" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginBottom: '12px' }}>
                                        <div>
                                            <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Landmark (Optional)</label>
                                            <input type="text" className="input" name="landmark" value={addressForm.landmark} onChange={handleAddressChange} style={{ padding: '10px', fontSize: 16 }} />
                                        </div>
                                        <div>
                                            <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Pincode *</label>
                                            <input type="text" inputMode="numeric" maxLength={6} className="input" name="pincode" value={addressForm.pincode} onChange={e => setAddressForm(prev => ({ ...prev, pincode: e.target.value.replace(/\D/g, '') }))} style={{ padding: '10px', fontSize: 16 }} placeholder="421202" />
                                        </div>
                                    </div>
                                    <p style={{ fontSize: 11.5, color: '#64748b', marginTop: -4 }}>
                                        Serviceable delivery PINs: {storeConfig.serviceable_pincodes.join(', ')}
                                    </p>
                                    <div style={{ marginTop: 12 }}>
                                        <label style={{ fontSize: 13, color: 'var(--text-muted)' }}>Delivery Note / Gate Instructions (Optional)</label>
                                        <input type="text" maxLength={200} className="input" value={deliveryNote} onChange={e => setDeliveryNote(e.target.value)} style={{ padding: '10px', fontSize: 16 }} placeholder="e.g., Leave at security gate, Ring twice" />
                                    </div>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginTop: '16px' }}>
                                        <input type="checkbox" id="saveAsHome" checked={saveAsHome} onChange={(e) => setSaveAsHome(e.target.checked)} style={{ width: '16px', height: '16px', accentColor: 'var(--primary)' }} />
                                        <label htmlFor="saveAsHome" style={{ fontSize: 14, cursor: 'pointer', margin: 0 }}>Save as Home Address</label>
                                    </div>
                                </div>
                            )}

                            {error && <p className="error-msg" style={{ marginTop: 12 }}>⚠️ {error}</p>}

                            {/* Optional Business / Office GSTIN */}
                            <div style={{ marginTop: 14, padding: '10px 12px', borderRadius: 12, background: '#f8fafc', border: '1px solid #e2e8f0' }}>
                                <label htmlFor="customer-gstin" style={{ display: 'block', fontSize: 12.5, fontWeight: 700, color: '#334155', marginBottom: 4 }}>
                                    🏢 Buying for Office / Business? Customer GSTIN (Optional)
                                </label>
                                <input
                                    id="customer-gstin"
                                    type="text"
                                    maxLength={15}
                                    className="input"
                                    value={customerGstin}
                                    onChange={e => setCustomerGstin(e.target.value.toUpperCase().replace(/[^0-9A-Z]/g, ''))}
                                    placeholder="15-character GSTIN (leave blank for personal)"
                                    style={{ padding: '9px 10px', fontSize: 15, background: '#fff' }}
                                />
                            </div>

                            <motion.button
                                className="btn btn-primary"
                                style={{ width: '100%', justifyContent: 'center', fontSize: 16, padding: '15px', marginBottom: 12, marginTop: 16 }}
                                onClick={handleProceedClick}
                                disabled={loading}
                                whileTap={{ scale: 0.97 }}
                            >
                                {loading ? (<><span className="spinner spinner-sm" /> Processing...</>) : '🎉 Proceed with Order'}
                            </motion.button>

                            {apiError && (
                                <motion.div className="toast error" style={{ position: 'static', margin: '0 0 16px' }} initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
                                    ❌ {apiError}
                                </motion.div>
                            )}

                            {/* Confirmation Dialog */}
                            <AnimatePresence>
                                {confirmDialogOpen && (
                                    <motion.div
                                        initial={{ opacity: 0 }}
                                        animate={{ opacity: 1 }}
                                        exit={{ opacity: 0 }}
                                        style={{
                                            position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.5)',
                                            zIndex: 999, display: 'flex', alignItems: 'flex-end', justifyContent: 'center'
                                        }}
                                        onClick={() => setConfirmDialogOpen(false)}
                                    >
                                        <motion.div
                                            initial={{ y: 80, opacity: 0 }}
                                            animate={{ y: 0, opacity: 1 }}
                                            exit={{ y: 80, opacity: 0 }}
                                            transition={{ type: 'spring', damping: 25, stiffness: 300 }}
                                            onClick={e => e.stopPropagation()}
                                            style={{
                                                background: 'white', borderRadius: '24px 24px 0 0',
                                                padding: '28px 24px 36px', width: '100%', maxWidth: 480
                                            }}
                                        >
                                            <div style={{ width: 40, height: 4, background: '#e2e8f0', borderRadius: 99, margin: '0 auto 20px' }} />
                                            <h3 style={{ fontSize: 20, fontWeight: 800, marginBottom: 8, textAlign: 'center' }}>Confirm Your Order</h3>
                                            <p style={{ textAlign: 'center', color: '#64748b', fontSize: 14, marginBottom: 20 }}>
                                                You are about to place an order worth <strong style={{ color: '#2563eb' }}>₹{finalTotal.toFixed(0)}</strong> via{' '}
                                                <strong>{deliveryType === 'delivery' && paymentMethod === 'upi' ? '📲 UPI' : '💵 Cash on Delivery'}</strong>.
                                            </p>
                                            {deliveryType === 'delivery' && paymentMethod === 'upi' && (
                                                <div style={{ background: '#eff6ff', border: '1.5px solid #bfdbfe', borderRadius: 12, padding: '12px 16px', marginBottom: 20, fontSize: 13, color: '#1e40af' }}>
                                                    💡 You'll be taken to a <strong>UPI payment screen</strong> after confirming.
                                                </div>
                                            )}
                                            <div style={{ display: 'flex', gap: 12 }}>
                                                <button
                                                    onClick={() => setConfirmDialogOpen(false)}
                                                    style={{ flex: 1, padding: '14px', borderRadius: 12, border: '2px solid #e2e8f0', background: 'white', fontWeight: 700, fontSize: 15, cursor: 'pointer' }}
                                                >
                                                    Go Back
                                                </button>
                                                <motion.button
                                                    whileTap={{ scale: 0.97 }}
                                                    onClick={handleSubmit}
                                                    disabled={loading}
                                                    style={{ flex: 1, padding: '14px', borderRadius: 12, border: 'none', background: 'linear-gradient(135deg, #2563eb, #3b82f6)', color: 'white', fontWeight: 800, fontSize: 15, cursor: 'pointer' }}
                                                >
                                                    {loading ? '...' : 'Yes, Confirm!'}
                                                </motion.button>
                                            </div>
                                        </motion.div>
                                    </motion.div>
                                )}
                            </AnimatePresence>
                        </motion.div>
                    )}

                    {/* ── Success Step ── */}
                    {step === 'success' && (
                        <motion.div
                            key="success"
                            className="confirm-card order-success-card"
                            initial={{ opacity: 0, scale: 0.95 }}
                            animate={{ opacity: 1, scale: 1 }}
                            exit={{ opacity: 0 }}
                            transition={{ duration: 0.2 }}
                        >
                            {/* Animated Checkmark */}
                            <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 16 }}>
                                <CheckmarkSVG />
                            </div>

                            <motion.h2
                                className="order-success-title"
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ duration: 0.2 }}
                            >
                                Order Confirmed! 🎉
                            </motion.h2>

                            <motion.p
                                style={{ color: 'var(--text-muted)', fontSize: 15, marginBottom: 24, textAlign: 'center' }}
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                            >
                                Your order has been placed successfully
                            </motion.p>

                            {/* Token Box */}
                            <motion.div
                                className="order-token-box"
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ duration: 0.2 }}
                            >
                                <div className="order-token-label">Order Token</div>
                                <div className="order-token-value">{token}</div>
                                <motion.button
                                    className="order-token-copy"
                                    onClick={handleCopyToken}
                                    whileTap={{ scale: 0.88 }}
                                    animate={copied ? { backgroundColor: '#2563EB', color: '#fff', borderColor: '#2563EB' } : {}}
                                >
                                    {copied ? '✓ Copied!' : '📋 Copy'}
                                </motion.button>
                            </motion.div>

                            {/* Delivery OTP */}
                            {deliveryOtp && (
                                <div className="order-otp-box" style={{ background: 'linear-gradient(135deg, rgba(30,58,138,0.06), rgba(99,102,241,0.06))', border: '2px solid var(--primary)', borderRadius: 16, padding: '16px 20px', marginTop: 16, textAlign: 'center' }}>
                                    <div style={{ fontSize: 12, fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '1px', marginBottom: 6 }}>🔐 Your Delivery OTP</div>
                                    <div style={{ fontSize: 38, fontWeight: 900, color: 'var(--primary)', letterSpacing: '10px', marginBottom: 8 }}>{deliveryOtp}</div>
                                    <div style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 }}>Share this OTP with the delivery person when your order arrives. <strong>Do not share with anyone else.</strong></div>
                                </div>
                            )}

                            {/* ETA Chip */}
                            <div className="order-eta-chip" style={{ marginTop: '12px', marginBottom: '16px' }}>
                                {etaText}
                            </div>

                            {cancelMsg && (
                                <div style={{ padding: '12px', background: cancelMsg.includes('blocked') ? 'rgba(239,68,68,0.1)' : 'rgba(245,158,11,0.1)', borderRadius: '8px', marginBottom: '16px', color: cancelMsg.includes('blocked') ? 'var(--danger)' : 'var(--accent)', fontSize: '14px', textAlign: 'center' }}>
                                    {cancelMsg}
                                </div>
                            )}

                            {/* Buttons */}
                            <motion.div
                                style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginTop: 8 }}
                                initial={{ opacity: 0 }}
                                animate={{ opacity: 1 }}
                                transition={{ duration: 0.2 }}
                            >
                                <motion.a
                                    href={whatsappUrl}
                                    target="_blank"
                                    rel="noopener noreferrer"
                                    className="btn order-whatsapp-btn"
                                    style={{ justifyContent: 'center', textDecoration: 'none', padding: '13px' }}
                                    whileTap={{ scale: 0.97 }}
                                >
                                    <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" style={{ flexShrink: 0 }}>
                                        <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z" />
                                    </svg>
                                    Share on WhatsApp
                                </motion.a>

                                <div style={{ display: 'flex', gap: '12px' }}>
                                    <motion.button className="btn btn-ghost" style={{ flex: 1, justifyContent: 'center', padding: '14px' }} onClick={() => navigate('/')} whileTap={{ scale: 0.97 }}>
                                        🛒 Shop More
                                    </motion.button>
                                    <motion.button className="btn btn-primary" style={{ flex: 1, justifyContent: 'center', padding: '14px' }} onClick={() => navigate(`/status/${token}`)} whileTap={{ scale: 0.97 }}>
                                        🎯 Track Order
                                    </motion.button>
                                </div>

                                <motion.button
                                    className="btn btn-danger"
                                    style={{ width: '100%', justifyContent: 'center', padding: '14px', marginTop: '4px' }}
                                    onClick={handleCancel}
                                    disabled={cancelLoading || !!cancelMsg}
                                    whileTap={{ scale: 0.97 }}
                                >
                                    {cancelLoading ? 'Cancelling...' : 'Cancel Order'}
                                </motion.button>
                            </motion.div>
                        </motion.div>
                    )}
                </AnimatePresence>
            </div>
        </div>
    )
}
