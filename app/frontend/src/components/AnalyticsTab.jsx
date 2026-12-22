import { useState, useEffect, useCallback } from 'react'
import { getAdminAnalytics, getAdminAuditLogs, downloadAdminOrdersCsv } from '../api'

export default function AnalyticsTab({ adminToken }) {
  const [days, setDays] = useState(30)
  const [data, setData] = useState(null)
  const [auditLogs, setAuditLogs] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [exporting, setExporting] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [summary, logsRes] = await Promise.all([
        getAdminAnalytics(days, adminToken),
        getAdminAuditLogs(adminToken, 30),
      ])
      setData(summary)
      setAuditLogs(logsRes?.logs || [])
    } catch (err) {
      setError(err?.message || 'Failed to load analytics')
    } finally {
      setLoading(false)
    }
  }, [days, adminToken])

  useEffect(() => {
    if (adminToken) load()
  }, [adminToken, load])

  const handleExport = async () => {
    setExporting(true)
    try {
      await downloadAdminOrdersCsv(days, adminToken)
    } catch (err) {
      setError(err?.message || 'CSV export failed')
    } finally {
      setExporting(false)
    }
  }

  const maxDailyRev = Math.max(
    1,
    ...(data?.daily_trend || []).map((d) => Number(d.revenue || 0))
  )
  const codRev = Number(data?.payment_split?.cod?.revenue || 0)
  const upiRev = Number(data?.payment_split?.upi?.revenue || 0)
  const splitTotal = Math.max(1, codRev + upiRev)
  const codPct = Math.round((codRev / splitTotal) * 100)
  const upiPct = 100 - codPct

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      {/* Header & Controls */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h3 style={{ fontSize: 22, fontWeight: 800, color: '#0f172a', margin: 0 }}>📊 Sales &amp; Store Analytics</h3>
          <p style={{ fontSize: 13, color: '#64748b', margin: '4px 0 0' }}>
            Real SQL-backed revenue (IST) excluding cancelled &amp; unverified/rejected UPI orders.
          </p>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          {[7, 30, 90].map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => setDays(d)}
              style={{
                padding: '7px 14px',
                borderRadius: 10,
                border: '1px solid #cbd5e1',
                background: days === d ? '#2563eb' : '#fff',
                color: days === d ? '#fff' : '#334155',
                fontWeight: 700,
                fontSize: 13,
                cursor: 'pointer',
              }}
            >
              {d}d
            </button>
          ))}
          <button
            type="button"
            onClick={load}
            style={{ padding: '7px 12px', borderRadius: 10, border: '1px solid #cbd5e1', background: '#fff', color: '#334155', fontWeight: 600, fontSize: 13, cursor: 'pointer' }}
          >
            🔄 Refresh
          </button>
          <button
            type="button"
            onClick={handleExport}
            disabled={exporting}
            style={{ padding: '7px 14px', borderRadius: 10, border: 'none', background: '#10b981', color: '#fff', fontWeight: 700, fontSize: 13, cursor: 'pointer' }}
          >
            {exporting ? 'Exporting...' : '⬇ Export CSV'}
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" style={{ padding: '12px 16px', borderRadius: 12, background: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', fontSize: 13, fontWeight: 600 }}>
          ⚠️ {error}
        </div>
      )}

      {loading && !data && (
        <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Loading analytics...</div>
      )}

      {data && (
        <>
          {/* KPI Cards */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: 14 }}>
            <KpiCard icon="💰" label={`Revenue (${days}d)`} value={`₹${data.total_revenue.toFixed(0)}`} sub={`${data.valid_orders} valid orders`} color="#10b981" />
            <KpiCard icon="📅" label="Today (IST)" value={`₹${data.today_revenue.toFixed(0)}`} sub={`${data.today_orders} orders today`} color="#2563eb" />
            <KpiCard icon="🧾" label="Avg Order Value" value={`₹${data.aov.toFixed(0)}`} sub={`${data.customers?.repeat || 0} repeat / ${data.customers?.unique || 0} unique`} color="#8b5cf6" />
            <KpiCard icon="⚠️" label="Excluded Orders" value={`${data.cancelled_orders + data.rejected_upi_orders + data.pending_upi_orders}`} sub={`${data.cancelled_orders} cancel · ${data.pending_upi_orders} pend UPI · ${data.rejected_upi_orders} rej`} color="#f59e0b" />
            <KpiCard icon="📦" label="Catalog Health" value={`${data.catalog?.total_products || 0} SKUs`} sub={`${data.catalog?.out_of_stock || 0} out · ${data.catalog?.low_stock || 0} low · ${data.catalog?.hidden || 0} hidden`} color="#0ea5e9" />
          </div>

          {/* Payment Split + Daily Trend */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 16 }}>
            <div style={{ background: '#fff', borderRadius: 16, padding: 20, border: '1px solid #e2e8f0' }}>
              <h4 style={{ margin: '0 0 12px', fontSize: 15, fontWeight: 800, color: '#0f172a' }}>Payment Split (COD vs UPI)</h4>
              <div style={{ display: 'flex', height: 22, borderRadius: 999, overflow: 'hidden', background: '#f1f5f9', marginBottom: 12 }}>
                <div style={{ width: `${codPct}%`, background: '#f59e0b' }} title={`COD: ${codPct}%`} />
                <div style={{ width: `${upiPct}%`, background: '#2563eb' }} title={`UPI: ${upiPct}%`} />
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, color: '#334155', gap: 12 }}>
                <div>
                  <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: '#f59e0b', marginRight: 6 }} />
                  <strong>COD:</strong> ₹{codRev.toFixed(0)} ({data.payment_split?.cod?.count || 0} · {codPct}%)
                </div>
                <div>
                  <span style={{ display: 'inline-block', width: 10, height: 10, borderRadius: '50%', background: '#2563eb', marginRight: 6 }} />
                  <strong>UPI:</strong> ₹{upiRev.toFixed(0)} ({data.payment_split?.upi?.count || 0} · {upiPct}%)
                </div>
              </div>
            </div>

            <div style={{ background: '#fff', borderRadius: 16, padding: 20, border: '1px solid #e2e8f0' }}>
              <h4 style={{ margin: '0 0 12px', fontSize: 15, fontWeight: 800, color: '#0f172a' }}>Daily Revenue Trend</h4>
              {(data.daily_trend || []).length === 0 ? (
                <p style={{ fontSize: 13, color: '#94a3b8' }}>No valid orders in this period.</p>
              ) : (
                <div style={{ display: 'flex', alignItems: 'flex-end', gap: 4, height: 96, overflowX: 'auto', paddingBottom: 4 }}>
                  {data.daily_trend.map((d) => {
                    const pct = Math.max(6, Math.round((Number(d.revenue || 0) / maxDailyRev) * 100))
                    return (
                      <div
                        key={d.date}
                        title={`${d.date}: ₹${d.revenue} (${d.orders} orders)`}
                        style={{ flex: '1 0 12px', maxWidth: 28, display: 'flex', flexDirection: 'column', alignItems: 'center', height: '100%', justifyContent: 'flex-end' }}
                      >
                        <div style={{ width: '100%', height: `${pct}%`, background: 'linear-gradient(180deg, #3b82f6, #2563eb)', borderRadius: '4px 4px 0 0' }} />
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          </div>

          {/* Top Selling SKUs */}
          <div style={{ background: '#fff', borderRadius: 16, padding: 20, border: '1px solid #e2e8f0', overflowX: 'auto' }}>
            <h4 style={{ margin: '0 0 12px', fontSize: 15, fontWeight: 800, color: '#0f172a' }}>Top Selling Products</h4>
            {(data.top_skus || []).length === 0 ? (
              <p style={{ fontSize: 13, color: '#94a3b8' }}>No product sales recorded in this period.</p>
            ) : (
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                <thead>
                  <tr style={{ textAlign: 'left', color: '#64748b', borderBottom: '1px solid #e2e8f0' }}>
                    <th style={{ padding: '8px 6px' }}>#</th>
                    <th style={{ padding: '8px 6px' }}>Product</th>
                    <th style={{ padding: '8px 6px', textAlign: 'right' }}>Units</th>
                    <th style={{ padding: '8px 6px', textAlign: 'right' }}>Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {data.top_skus.map((s, idx) => (
                    <tr key={s.name} style={{ borderBottom: '1px solid #f1f5f9' }}>
                      <td style={{ padding: '8px 6px', color: '#94a3b8', fontWeight: 700 }}>{idx + 1}</td>
                      <td style={{ padding: '8px 6px', fontWeight: 600, color: '#1e293b' }}>{s.name}</td>
                      <td style={{ padding: '8px 6px', textAlign: 'right', color: '#475569' }}>{s.units}</td>
                      <td style={{ padding: '8px 6px', textAlign: 'right', fontWeight: 700, color: '#0f172a' }}>₹{s.revenue.toFixed(0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {/* Admin Audit Log */}
          <div style={{ background: '#fff', borderRadius: 16, padding: 20, border: '1px solid #e2e8f0', overflowX: 'auto' }}>
            <h4 style={{ margin: '0 0 12px', fontSize: 15, fontWeight: 800, color: '#0f172a' }}>Recent Admin Audit Trail</h4>
            {auditLogs.length === 0 ? (
              <p style={{ fontSize: 13, color: '#94a3b8' }}>No manual admin actions logged yet.</p>
            ) : (
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5 }}>
                <thead>
                  <tr style={{ textAlign: 'left', color: '#64748b', borderBottom: '1px solid #e2e8f0' }}>
                    <th style={{ padding: '6px' }}>Time</th>
                    <th style={{ padding: '6px' }}>Action</th>
                    <th style={{ padding: '6px' }}>Entity</th>
                    <th style={{ padding: '6px' }}>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {auditLogs.slice(0, 20).map((log) => (
                    <tr key={log.id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                      <td style={{ padding: '6px', color: '#64748b', whiteSpace: 'nowrap' }}>{String(log.created_at || '').replace('T', ' ').slice(0, 19)}</td>
                      <td style={{ padding: '6px', fontWeight: 700, color: '#2563eb' }}>{log.action}</td>
                      <td style={{ padding: '6px', color: '#334155' }}>{log.entity_type} {log.entity_id ? `#${log.entity_id}` : ''}</td>
                      <td style={{ padding: '6px', color: '#64748b', maxWidth: 320, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{log.details_json}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  )
}

function KpiCard({ icon, label, value, sub, color }) {
  return (
    <div style={{ background: '#fff', borderRadius: 16, padding: '16px 18px', border: '1px solid #e2e8f0', borderTop: `3px solid ${color}` }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#64748b', fontWeight: 700, marginBottom: 6 }}>
        <span>{icon}</span>
        <span>{label}</span>
      </div>
      <div style={{ fontSize: 22, fontWeight: 900, color: '#0f172a' }}>{value}</div>
      {sub && <div style={{ fontSize: 11.5, color: '#94a3b8', marginTop: 4 }}>{sub}</div>}
    </div>
  )
}
