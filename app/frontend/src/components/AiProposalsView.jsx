import { useState } from 'react'
import { approveAiProposal, rejectAiProposal, runAiSecurityAudit } from '../api'

const SEV_COLORS = {
    CRITICAL: '#ef4444',
    HIGH: '#f97316',
    MEDIUM: '#eab308',
    LOW: '#60a5fa',
}

export function AiProposalsView({ proposals, adminToken, onRefresh }) {
    const [busyId, setBusyId] = useState(null)
    const [feedback, setFeedback] = useState('')

    const handleDecision = async (id, action) => {
        setBusyId(id)
        setFeedback('')
        try {
            if (action === 'approve') {
                await approveAiProposal(id, adminToken)
                setFeedback(`Proposal #${id} approved and executed.`)
            } else {
                await rejectAiProposal(id, adminToken)
                setFeedback(`Proposal #${id} rejected.`)
            }
            onRefresh?.()
        } catch (err) {
            setFeedback(err?.message || 'Action failed.')
        } finally {
            setBusyId(null)
        }
    }

    if (!proposals.length) {
        return (
            <div style={{ fontSize: 12, color: '#94a3b8', padding: 14, textAlign: 'center' }}>
                No pending or past action proposals yet. Ask the AI to propose price, stock, order, or WhatsApp actions — nothing runs until you click Approve.
            </div>
        )
    }

    return (
        <>
            {feedback && (
                <div className="jarvis-msg bot info" style={{ fontSize: 11.5 }}>{feedback}</div>
            )}
            {proposals.map(p => (
                <div key={p.id} className="jarvis-history-card" style={{ marginBottom: 6 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6, marginBottom: 4 }}>
                        <strong style={{ color: '#f8fafc', fontSize: 12 }}>{p.title}</strong>
                        <span style={{
                            fontSize: 9.5,
                            fontWeight: 800,
                            color: p.status === 'executed' ? '#6ee7b7' : p.status === 'pending' ? '#fde047' : '#fda4af',
                        }}>
                            {String(p.status).toUpperCase()}
                        </span>
                    </div>
                    {p.reason && (
                        <div style={{ fontSize: 11, color: '#cbd5e1', marginBottom: 6 }}>{p.reason}</div>
                    )}
                    {p.preview?.rows?.length > 0 && (
                        <div style={{ fontSize: 10.5, color: '#94a3b8', marginBottom: 6 }}>
                            {p.preview.rows.slice(0, 5).map(r => (
                                <div key={r.product_id}>
                                    • {r.name}: {r.diffs.map(d => `${d.field} ${d.before} → ${d.after}`).join(', ')}
                                </div>
                            ))}
                            {p.preview.rows.length > 5 && <div>…+{p.preview.rows.length - 5} more</div>}
                        </div>
                    )}
                    {p.preview?.message && (
                        <div style={{ fontSize: 10.5, color: '#94a3b8', marginBottom: 6 }}>
                            To {p.preview.phone_masked}: &ldquo;{p.preview.message}&rdquo;
                        </div>
                    )}
                    {p.action_type === 'order_status_update' && p.preview?.from && p.preview?.to && (
                        <div style={{ fontSize: 10.5, color: '#94a3b8', marginBottom: 6 }}>
                            Order #{p.preview.token}: {p.preview.from} → {p.preview.to}
                            {p.preview.total != null ? ` (₹${Number(p.preview.total).toFixed(0)})` : ''}
                        </div>
                    )}
                    {p.status === 'pending' && (
                        <div style={{ display: 'flex', gap: 6 }}>
                            <button
                                type="button"
                                className="jarvis-chip-btn active"
                                disabled={busyId === p.id}
                                onClick={() => handleDecision(p.id, 'approve')}
                            >
                                {busyId === p.id ? 'Running…' : '✓ Approve'}
                            </button>
                            <button
                                type="button"
                                className="jarvis-btn danger"
                                disabled={busyId === p.id}
                                onClick={() => handleDecision(p.id, 'reject')}
                            >
                                ✕ Reject
                            </button>
                        </div>
                    )}
                </div>
            ))}
        </>
    )
}

export function AiSecurityView({ adminToken }) {
    const [report, setReport] = useState(null)
    const [loading, setLoading] = useState(false)
    const [err, setErr] = useState('')

    const runScan = async () => {
        setLoading(true)
        setErr('')
        try {
            const data = await runAiSecurityAudit(adminToken)
            setReport(data)
        } catch (e) {
            setErr(e?.message || 'Security scan failed.')
        } finally {
            setLoading(false)
        }
    }

    return (
        <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
                <span style={{ fontSize: 12, fontWeight: 700, color: '#f8fafc' }}>
                    Live Security & Fraud Sentinel
                </span>
                <button type="button" className="jarvis-chip-btn active" onClick={runScan} disabled={loading}>
                    {loading ? 'Scanning…' : 'Run Scan'}
                </button>
            </div>
            {err && <div className="jarvis-msg bot needs_confirm" style={{ fontSize: 11.5 }}>{err}</div>}
            {!report && !loading && (
                <div style={{ fontSize: 12, color: '#94a3b8', padding: 12, textAlign: 'center' }}>
                    Checks config hygiene, duplicate UTR fraud, junk-phone orders, rapid cancellations, zero/steep-discount prices, and OTP brute-force attempts.
                </div>
            )}
            {report && (
                <>
                    <div className="jarvis-history-card" style={{ marginBottom: 8 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                            <strong style={{ color: '#f8fafc', fontSize: 13 }}>Score: {report.security_score}/100</strong>
                            <span style={{ fontSize: 10.5, color: '#94a3b8' }}>
                                {report.orders_scanned} orders • {report.products_scanned} SKUs
                            </span>
                        </div>
                        <div style={{ fontSize: 10.5, color: '#cbd5e1', marginTop: 4 }}>
                            C:{report.summary_counts.CRITICAL} · H:{report.summary_counts.HIGH} · M:{report.summary_counts.MEDIUM} · L:{report.summary_counts.LOW}
                        </div>
                    </div>
                    {report.findings.length === 0 ? (
                        <div className="jarvis-msg bot info" style={{ fontSize: 12 }}>
                            No runtime anomalies or config issues detected.
                        </div>
                    ) : (
                        report.findings.map((f, idx) => (
                            <div key={`${f.title}-${idx}`} className="jarvis-history-card" style={{ marginBottom: 6 }}>
                                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 6, marginBottom: 2 }}>
                                    <strong style={{ color: '#f8fafc', fontSize: 11.5 }}>{f.title}</strong>
                                    <span style={{ fontSize: 9.5, fontWeight: 800, color: SEV_COLORS[f.severity] || '#cbd5e1' }}>
                                        {f.severity}
                                    </span>
                                </div>
                                <div style={{ fontSize: 10.5, color: '#cbd5e1', marginBottom: 2 }}>{f.evidence}</div>
                                <div style={{ fontSize: 10.5, color: '#93c5fd' }}>Fix: {f.recommendation}</div>
                            </div>
                        ))
                    )}
                </>
            )}
        </>
    )
}
