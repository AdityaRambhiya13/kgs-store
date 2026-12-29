// api.js — All API calls to FastAPI backend

// Uses VITE_API_URL for production (Vercel), or fallback to local Vite proxy ('')
const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

async function request(method, path, body = null, signal = null, token = null, timeoutMs = 20000) {
    const defaultToken = localStorage.getItem('kgsToken')
    const activeToken = token || defaultToken
    
    // Create a timeout controller (default 20s; longer for multi-step AI queries) and link any caller signal
    const controller = new AbortController()
    let timedOut = false
    const timeoutId = setTimeout(() => {
        timedOut = true
        controller.abort()
    }, timeoutMs)
    if (signal) {
        if (signal.aborted) controller.abort()
        else signal.addEventListener('abort', () => controller.abort(), { once: true })
    }
    
    const opts = {
        method,
        headers: { 'Content-Type': 'application/json' },
        cache: 'no-store',
        signal: controller.signal
    }
    
    if (activeToken) {
        opts.headers['Authorization'] = `Bearer ${activeToken}`
    }
    if (body) opts.body = JSON.stringify(body)
    
    try {
        const res = await fetch(`${BASE}${path}`, opts)
        clearTimeout(timeoutId)
        
        if (!res.ok) {
            if (res.status === 401) {
                const isAuthFlowRequest = 
                    path.startsWith('/api/auth/login') || 
                    path.startsWith('/api/auth/signup') || 
                    path.startsWith('/api/auth/forgot-pin') || 
                    path.startsWith('/api/auth/reset-pin') ||
                    path.startsWith('/api/auth/admin-login');

                if (!isAuthFlowRequest) {
                    const isAdminRequest = 
                        path.includes('/api/admin') || 
                        (path === '/api/orders' && method === 'GET') ||
                        (path.startsWith('/api/orders/') && path.endsWith('/status')) ||
                        Boolean(activeToken && activeToken === localStorage.getItem('adminToken'));
                    if (isAdminRequest) {
                        window.dispatchEvent(new Event('admin-auth-error'));
                    } else {
                        window.dispatchEvent(new Event('auth-error'));
                    }
                }
            }
            const err = await res.json().catch(() => ({ detail: res.statusText }))
            const error = new Error(err.detail || 'Request failed')
            error.status = res.status
            throw error
        }
        return res.json()
    } catch (err) {
        clearTimeout(timeoutId)
        if (err.name === 'AbortError') {
            if (timedOut) throw new Error(`Request timed out (${Math.round(timeoutMs / 1000)}s). Please retry.`)
            throw err
        }
        throw err
    }
}

export const getProducts = (signal, token = null) => request('GET', '/api/products', null, signal, token)

export const getAdminProducts = (token, signal) => request('GET', '/api/admin/products', null, signal, token)

export const placeOrder = (data, token) => request('POST', '/api/orders', data, null, token)

export const cancelOrder = (token) => request('POST', `/api/orders/${encodeURIComponent(token)}/cancel`)

export const getOrder = (token, signal, authToken = null) => request('GET', `/api/orders/${encodeURIComponent(token)}`, null, signal, authToken)

export const adminLogin = (password) => request('POST', '/api/auth/admin-login', { password })

export const listOrders = (token, signal) =>
    request('GET', '/api/orders', null, signal, token)

export const listCustomers = (token, signal) =>
    request('GET', '/api/admin/customers', null, signal, token)

export const adminResetPin = (phone, newPin, adminToken) =>
    request('POST', `/api/admin/customers/${phone}/reset-pin`, { new_pin: String(newPin) }, null, adminToken)

export const updateStatus = (token, status, adminToken, otp = null) =>
    request('PATCH', `/api/orders/${token}/status`, { status, ...(otp && { otp }) }, null, adminToken)

// ── Admin Product Management ───────────────────────────────────
export const addProduct = (data, adminToken) =>
    request('POST', '/api/admin/products', data, null, adminToken)

export const updateProduct = (id, data, adminToken) =>
    request('PATCH', `/api/admin/products/${id}`, data, null, adminToken)

export const deleteProduct = (id, adminToken) =>
    request('DELETE', `/api/admin/products/${id}`, null, null, adminToken)

export const bulkReorderProducts = (productIds, adminToken, clearIds = []) =>
    request('POST', '/api/admin/products/bulk-reorder', { product_ids: productIds, clear_ids: clearIds }, null, adminToken)

// ── Payment ────────────────────────────────────────────────────
export const confirmPayment = (orderToken, adminToken) =>
    request('POST', `/api/admin/orders/${orderToken}/confirm-payment`, null, null, adminToken)

export const rejectPayment = (orderToken, adminToken) =>
    request('POST', `/api/admin/orders/${orderToken}/reject-payment`, null, null, adminToken)

// ── Auth ───────────────────────────────────────────────────────
// ── Auth ───────────────────────────────────────────────────────
export const signup = (phone, pin, name, securityQuestion, securityAnswer) =>
    request('POST', '/api/auth/signup', {
        phone: `+91${phone}`,
        pin: String(pin),
        name,
        security_question: securityQuestion,
        security_answer: securityAnswer
    })

export const login = (identifier, pin) =>
    request('POST', '/api/auth/login', {
        identifier: identifier.includes('@') ? identifier : `+91${identifier.replace(/\D/g, '').slice(-10)}`,
        pin: String(pin)
    })

export const getSecurityQuestion = (phone) =>
    request('POST', '/api/auth/forgot-pin/question', { phone: `+91${phone}` })

export const verifySecurityAnswer = (phone, answer) =>
    request('POST', '/api/auth/forgot-pin/verify', { phone: `+91${phone}`, security_answer: answer })

export const resetPin = (token, new_pin) =>
    request('POST', '/api/auth/reset-pin', { token, new_pin: String(new_pin) })

export const getProfile = () =>
    request('GET', `/api/auth/me?t=${Date.now()}`)

export const updateProfile = (name, securityQuestion = null, securityAnswer = null) => {
    const body = { name }
    if (securityQuestion) body.security_question = securityQuestion
    if (securityAnswer) body.security_answer = securityAnswer
    return request('PATCH', '/api/auth/profile', body)
}

// ── Order History ──────────────────────────────────────────────
export const getOrderHistory = () => {
    // Always use the fresh token from localStorage at call time
    // This prevents any stale-token crossover between accounts
    const freshToken = localStorage.getItem('kgsToken')
    if (!freshToken) return Promise.resolve([])
    // Use a timestamp to cache-bust any old Service Worker that might be caching the API call
    return request('GET', `/api/orders/history?t=${Date.now()}`, null, null, freshToken)
}

// ── Favorites ─────────────────────────────────────────────

export const getFavorites = () =>
    request('GET', `/api/favorites?t=${Date.now()}`)

export const toggleFavorite = (productId) =>
    request('POST', `/api/favorites/${productId}`)

// ── Recommendations ─────────────────────────────────────────

export const getRecommendations = () =>
    request('GET', `/api/recommendations?t=${Date.now()}`)

export const getTrending = () =>
    request('GET', '/api/trending')

export const getFrequentlyBoughtTogether = (productIds, signal = null) =>
    request('POST', '/api/recommendations/frequently-bought-together', { product_ids: productIds }, signal)

export const getReorderReminders = () =>
    request('GET', '/api/recommendations/reorder')

export const getSimilarProducts = (productId) =>
    request('GET', `/api/recommendations/similar/${productId}`)

export const getAvailableImages = (token) =>
    request('GET', '/api/admin/available-images', null, null, token)

export const getCategories = (signal) =>
    request('GET', '/api/categories', null, signal)

export const makeCategoryOfficial = (name, emoji, color, adminToken) =>
    request('POST', '/api/admin/categories/make-official', { name, emoji, color }, null, adminToken)

export const renameCategory = (oldName, newName, adminToken) =>
    request('POST', '/api/admin/categories/rename', { old_name: oldName, new_name: newName }, null, adminToken)


// ── Store Status / Temporary Shutdown ──────────────────────────
export const getStoreStatus = (signal) =>
    request('GET', `/api/store-status?t=${Date.now()}`, null, signal)

export const getAdminStoreStatus = (adminToken, signal) =>
    request('GET', `/api/admin/store-status?t=${Date.now()}`, null, signal, adminToken)

export const updateStoreStatus = (data, adminToken) =>
    request('POST', '/api/admin/store-status', data, null, adminToken)

// ── Jarvis Admin SuperBot ──────────────────────────────────────
export const sendJarvisCommand = (payload, adminToken) =>
    request('POST', '/api/admin/jarvis/command', payload, null, adminToken)

export const applyJarvisBatch = (payload, adminToken) =>
    request('POST', '/api/admin/jarvis/apply', payload, null, adminToken)

export const undoJarvisAction = (logId, adminToken) =>
    request('POST', '/api/admin/jarvis/undo', { log_id: logId ?? null }, null, adminToken)

export const getJarvisHistory = (adminToken, limit = 25) =>
    request('GET', `/api/admin/jarvis/history?limit=${limit}&t=${Date.now()}`, null, null, adminToken)

// ── Admin Analytics & Audit Logs (Wave 4/5) ────────────────────
export const getAdminAnalytics = (days = 30, adminToken) =>
    request('GET', `/api/admin/analytics/summary?days=${days}&t=${Date.now()}`, null, null, adminToken)

export const getAdminAuditLogs = (adminToken, limit = 50) =>
    request('GET', `/api/admin/audit-logs?limit=${limit}&t=${Date.now()}`, null, null, adminToken)

export const downloadAdminOrdersCsv = async (days = 30, adminToken) => {
    const res = await fetch(`${BASE}/api/admin/analytics/export.csv?days=${days}`, {
        headers: adminToken ? { Authorization: `Bearer ${adminToken}` } : {},
    })
    if (!res.ok) throw new Error('Failed to export orders CSV')
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `kgs-orders-${days}d.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
}

// ── Store Config & UPI UTR Reference (P0) ──────────────────────
export const getStoreConfig = (signal) =>
    request('GET', `/api/store-config?t=${Date.now()}`, null, signal)

export const submitOrderPaymentRef = (orderToken, paymentRef) =>
    request('PATCH', `/api/orders/${encodeURIComponent(orderToken)}/payment-ref`, { payment_ref: paymentRef })

// ── Saved Monthly Baskets / Shopping Lists & Buy Again (P1) ────
export const getBuyAgain = (limit = 12) =>
    request('GET', `/api/orders/buy-again?limit=${limit}&t=${Date.now()}`)

export const getShoppingLists = () =>
    request('GET', `/api/lists?t=${Date.now()}`)

export const createShoppingList = (name, items = []) =>
    request('POST', '/api/lists', { name, items })

export const updateShoppingList = (listId, data) =>
    request('PATCH', `/api/lists/${listId}`, data)

export const deleteShoppingList = (listId) =>
    request('DELETE', `/api/lists/${listId}`)

export const createListFromOrder = (orderToken) =>
    request('POST', `/api/lists/from-order/${encodeURIComponent(orderToken)}`)

// ── Deterministic Paste-List-to-Cart Matcher (P2) ──────────────
export const matchGroceryList = (text) =>
    request('POST', '/api/catalog/match-list', { text })

// ── Auth v2 (Google Sign-In, Email OTP, Verified Phone) ────────
export const getAuthProviders = () =>
    request('GET', '/api/auth/providers')

export const googleLogin = (credential) =>
    request('POST', '/api/auth/google', { credential })

export const sendEmailOtp = (email) =>
    request('POST', '/api/auth/email-otp/send', { email })

export const verifyEmailOtp = (email, otp, name = '') =>
    request('POST', '/api/auth/email-otp/verify', { email, otp, name })

export const startPhoneVerification = (phone, mode = 'whatsapp_link') =>
    request('POST', '/api/auth/phone/start-verification', { phone, mode })

export const confirmPhoneOtp = (phone, otp) =>
    request('POST', '/api/auth/phone/confirm-otp', { phone, otp })

export const getPhoneVerificationStatus = () =>
    request('GET', `/api/auth/phone/verification-status?t=${Date.now()}`)

// ── AI Store Analyst (Tool-Calling + Memory) ───────────────────
export const getAiStatus = (adminToken) =>
    request('GET', `/api/admin/ai/status?t=${Date.now()}`, null, null, adminToken)

export const sendAiChat = (payload, adminToken) =>
    request('POST', '/api/admin/ai/chat', payload, null, adminToken, 90000)

export const getAiConversations = (adminToken, limit = 20) =>
    request('GET', `/api/admin/ai/conversations?limit=${limit}&t=${Date.now()}`, null, null, adminToken)

export const getAiConversationDetail = (convId, adminToken) =>
    request('GET', `/api/admin/ai/conversations/${convId}?t=${Date.now()}`, null, null, adminToken)

export const deleteAiConversation = (convId, adminToken) =>
    request('DELETE', `/api/admin/ai/conversations/${convId}`, null, null, adminToken)

export const getAiRules = (adminToken) =>
    request('GET', `/api/admin/ai/rules?t=${Date.now()}`, null, null, adminToken)

export const addAiRule = (ruleText, adminToken) =>
    request('POST', '/api/admin/ai/rules', { rule_text: ruleText }, null, adminToken)

export const deleteAiRule = (ruleId, adminToken) =>
    request('DELETE', `/api/admin/ai/rules/${ruleId}`, null, null, adminToken)

export const getAiProposals = (adminToken, status = '') =>
    request('GET', `/api/admin/ai/proposals?t=${Date.now()}${status ? `&status=${encodeURIComponent(status)}` : ''}`, null, null, adminToken)

export const approveAiProposal = (proposalId, adminToken) =>
    request('POST', `/api/admin/ai/proposals/${proposalId}/approve`, null, null, adminToken)

export const rejectAiProposal = (proposalId, adminToken) =>
    request('POST', `/api/admin/ai/proposals/${proposalId}/reject`, null, null, adminToken)

export const runAiSecurityAudit = (adminToken) =>
    request('GET', `/api/admin/ai/security-audit?t=${Date.now()}`, null, null, adminToken)

export const getAiExperiments = (adminToken) =>
    request('GET', `/api/admin/ai/experiments?t=${Date.now()}`, null, null, adminToken)
