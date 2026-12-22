import React, { useEffect, useState } from 'react'
import { useParams, useNavigate, useLocation } from 'react-router-dom'
import { getOrder } from '../api'

export default function PrintBillPage() {
    const { token } = useParams()
    const navigate = useNavigate()
    const location = useLocation()
    const [order, setOrder] = useState(null)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState(null)

    useEffect(() => {
        const fetchOrder = async () => {
            try {
                const isAdminPath = location.pathname.startsWith('/admin/')
                const authToken = isAdminPath
                    ? localStorage.getItem('adminToken')
                    : localStorage.getItem('kgsToken')
                const data = await getOrder(token, null, authToken)
                setOrder(data)
            } catch (err) {
                setError(err.message)
            } finally {
                setLoading(false)
            }
        }
        fetchOrder()
    }, [token, location.pathname])

    useEffect(() => {
        if (!order) return
        const timer = setTimeout(() => {
            window.print()
        }, 1000)
        return () => clearTimeout(timer)
    }, [order])

    if (loading) return <div style={{ padding: 20 }}>Loading Bill...</div>
    if (error) return <div style={{ padding: 20, color: 'red' }}>Error: {error}</div>
    if (!order) return <div style={{ padding: 20 }}>Order not found</div>

    let items = []
    try {
        items = JSON.parse(order.items_json || '[]')
        if (!Array.isArray(items)) items = []
    } catch {
        items = []
    }
    const orderTotal = Number(order.total || 0)
    const billNo = String(order.token || '').replace(/-/g, '').slice(0, 10).toUpperCase()
    const subtotal = items.reduce((s, it) => s + (Number(it.price || 0) * Number(it.quantity || 0)), 0)
    const deliveryFee = Math.max(0, orderTotal - subtotal)
    const totalQty = items.reduce((s, it) => s + Number(it.quantity || 0), 0)
    const parsedDate = order.timestamp || order.created_at
    const dateObj = parsedDate ? new Date(String(parsedDate).replace(' ', 'T')) : new Date()
    const safeDate = isNaN(dateObj.getTime()) ? new Date() : dateObj
    const dateStr = safeDate.toLocaleDateString('en-GB')
    const timeStr = safeDate.toLocaleTimeString('en-GB', { hour12: false })

    return (
        <>
            <div className="no-print" style={{ padding: '10px', background: '#1e3a8a', color: 'white', textAlign: 'center', fontFamily: 'sans-serif' }}>
                <p style={{ margin: '0 0 10px 0' }}>Bill Preview for #{order.token}</p>
                <div style={{ display: 'flex', gap: 10, justifyContent: 'center' }}>
                    <button onClick={() => window.print()} style={{ padding: '8px 16px', background: '#10b981', color: 'white', border: 'none', borderRadius: 4, fontWeight: 'bold' }}>Reprint</button>
                    <button onClick={() => navigate(-1)} style={{ padding: '8px 16px', background: 'white', color: '#1e3a8a', border: 'none', borderRadius: 4, fontWeight: 'bold' }}>Back</button>
                </div>
            </div>

            <div id="print-bill-content">
                <div className="text-center bold store-name">KETAN GENERAL STORES</div>
                <div className="text-center store-addr">G3, G4, Vasant Chamber, Gupte Road,<br/>Dombivali (West) - 421202</div>
                <div className="text-center store-meta">Phone: 9987502271 &nbsp; GSTIN: 27AAAPF9753F2ZP</div>
                
                <div className="sep"></div>
                <div className="text-center bold title">ORDER RECEIPT</div>
                
                <div className="meta-row">
                    <span>Date : {dateStr}</span>
                    <span>Time : {timeStr}</span>
                </div>
                <div className="meta-line">Bill No : {billNo}</div>
                <div className="meta-line">Billed By : Ketan Furia</div>
                {order.customer_gstin && <div className="meta-line">Customer GSTIN : {order.customer_gstin}</div>}
                
                <div className="sep"></div>
                
                <table className="items-table">
                    <thead>
                        <tr>
                            <th className="col-sno-name" colSpan="4">SNO ITEM NAME</th>
                        </tr>
                        <tr className="table-nums-row">
                            <th className="col-mrp">MRP</th>
                            <th className="col-rate">RATE</th>
                            <th className="col-qty">QTY</th>
                            <th className="col-total">TOTAL</th>
                        </tr>
                    </thead>
                    <tbody>
                        {items.map((item, index) => {
                            const price = Number(item.price || 0)
                            const qty = Number(item.quantity || 0)
                            const hasRealMrp = Number(item.mrp) > 0
                            const mrpDisplay = hasRealMrp ? Number(item.mrp).toFixed(2) : price.toFixed(2)
                            return (
                                <React.Fragment key={index}>
                                    <tr>
                                        <td colSpan="4" className="item-name-cell">{index + 1}. {item.name}</td>
                                    </tr>
                                    <tr className="item-nums-row">
                                        <td className="col-mrp">{mrpDisplay}</td>
                                        <td className="col-rate">{price.toFixed(2)}</td>
                                        <td className="col-qty">{Number.isInteger(qty) ? qty : qty.toFixed(2)}</td>
                                        <td className="col-total">{(price * qty).toFixed(2)}</td>
                                    </tr>
                                </React.Fragment>
                            )
                        })}

                        {deliveryFee > 0 && (
                            <>
                                <tr>
                                    <td colSpan="4" className="item-name-cell">{items.length + 1}. Delivery Charges</td>
                                </tr>
                                <tr className="item-nums-row">
                                    <td className="col-mrp">{deliveryFee.toFixed(2)}</td>
                                    <td className="col-rate">{deliveryFee.toFixed(2)}</td>
                                    <td className="col-qty">1.000</td>
                                    <td className="col-total">{deliveryFee.toFixed(2)}</td>
                                </tr>
                            </>
                        )}
                    </tbody>
                </table>

                <div className="sep"></div>
                
                <div className="summary-row">
                    <span>Total :</span>
                    <span className="bold">{orderTotal.toFixed(2)}</span>
                </div>
                <div className="summary-row">
                    <span>Round Off :</span>
                    <span>0.00</span>
                </div>
                
                <div className="sep-star"></div>
                
                <div className="net-payable">
                    <span>Net Payable :</span>
                    <span>Rs. {orderTotal.toFixed(2)}</span>
                </div>
                
                <div className="sep-star"></div>
                
                <div className="footer-info">ITEM(S)/QTY: {items.length}/{Number.isInteger(totalQty) ? totalQty : totalQty.toFixed(2)}</div>
                
                <div className="sep"></div>
                
                <div className="summary-row">
                    <span>PAYMENT MODE</span>
                    <span className="bold">{order.payment_method?.toUpperCase() || 'CASH'}</span>
                </div>
                
                <div className="sep"></div>
                
                <div className="text-center thank-you">Thank you, Visit again!!!</div>
            </div>

            <style>{`
                * { margin: 0; padding: 0; box-sizing: border-box; }
                body {
                    background: #f1f5f9;
                }
                #print-bill-content {
                    font-family: monospace;
                    font-size: 12px;
                    line-height: 1.2;
                    color: #000;
                    background: #fff;
                    width: 72mm;
                    margin: 0 auto;
                    padding: 5px 2mm 20px;
                }
                .text-center { text-align: center; }
                .bold { font-weight: 900; }
                .store-name { font-size: 16px; margin-bottom: 4px; letter-spacing: 0.5px; }
                .store-addr { font-size: 10px; line-height: 1.3; margin-bottom: 4px; }
                .store-meta { font-size: 10px; margin-bottom: 6px; }
                .sep { border-top: 1px dashed #000; margin: 6px 0; }
                .sep-star { border-top: 1px dotted #000; margin: 6px 0; }
                .title { font-size: 15px; margin: 8px 0; text-decoration: underline; letter-spacing: 2px; }
                .meta-row { display: flex; justify-content: space-between; margin-bottom: 4px; font-size: 11px; }
                .meta-line { margin-bottom: 4px; font-size: 11px; }
                .items-table { width: 100%; border-collapse: collapse; margin-top: 5px; }
                .col-sno-name { text-align: left; font-size: 11px; font-weight: 900; padding-bottom: 2px; }
                .item-name-cell { font-size: 11px; padding-top: 8px; padding-bottom: 2px; }
                .table-nums-row th { font-size: 10px; font-weight: 900; padding: 4px 0; border-bottom: 1px dashed #000; }
                .item-nums-row td { font-size: 11px; padding: 2px 0; }
                .col-mrp   { width: 22%; text-align: left; }
                .col-rate  { width: 22%; text-align: right; }
                .col-qty   { width: 22%; text-align: right; }
                .col-total { width: 34%; text-align: right; }
                .summary-row { display: flex; justify-content: space-between; margin-bottom: 4px; font-size: 12px; }
                .net-payable { display: flex; justify-content: space-between; margin: 10px 0; font-size: 18px; font-weight: 900; }
                .footer-info { font-size: 11px; margin: 8px 0; }
                .thank-you { font-size: 13px; margin-top: 20px; font-weight: 900; letter-spacing: 1px; }

                @media print {
                    .no-print { display: none !important; }
                    body { background: white !important; margin: 0; padding: 0; }
                    #print-bill-content {
                        width: 100% !important;
                        margin: 0 !important;
                        padding: 0 !important;
                        box-shadow: none !important;
                    }
                    @page { size: auto; margin: 0; }
                }
            `}</style>
        </>
    )
}
