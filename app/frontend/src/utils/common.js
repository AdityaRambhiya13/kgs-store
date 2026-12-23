/**
 * Shared frontend utilities for KGS (single source of truth).
 * Eliminates duplicated helpers across pages and components.
 */

export const PLACEHOLDER_IMAGE =
  'data:image/svg+xml;base64,PHN2ZyB3aWR0aD0iMjAwIiBoZWlnaHQ9IjIwMCIgdmlld0JveD0iMCAwIDIwMCAyMDAiIHhtbG5zPSJodHRwOi8vd3d3LnczLm9yZy8yMDAwL3N2ZyI+PHJlY3Qgd2lkdGg9IjIwMCIgaGVpZ2h0PSIyMDAiIGZpbGw9IiNmM2Y0ZjYiLz48dGV4dCB4PSI1MCUiIHk9IjUwJSIgZm9udC1mYW1pbHk9IkFyaWFsIiBmb250LXNpemU9IjgwIiBmaWxsPSIjOWNhM2FmIiB0ZXh0LWFuY2hvcj0ibWlkZGxlIiBkb21pbmFudC1iYXNlbGluZT0ibWlkZGxlIj4/PC90ZXh0Pjwvc3ZnPg=='

export function unescapeHTML(str) {
  if (!str) return ''
  let curr = String(str)
  const txt = document.createElement('textarea')
  for (let i = 0; i < 4; i++) {
    txt.innerHTML = curr
    const next = txt.value
    if (next === curr) break
    curr = next
  }
  return curr.trim()
}

export function maskPhone(phone = '') {
  const digits = String(phone).replace(/\D/g, '')
  if (digits.length >= 4) return '+91 ****' + digits.slice(-4)
  return '****'
}

export function buildWsUrl(channel = 'customer', token = '') {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  let host = window.location.host
  const envApiUrl = import.meta.env.VITE_API_URL
  if (envApiUrl) {
    try {
      host = new URL(envApiUrl).host
    } catch {
      host = envApiUrl.replace(/^https?:\/\//, '').split('/')[0]
    }
  } else if (window.location.hostname === 'localhost') {
    host = 'localhost:8000'
  }
  const query = token ? `?token=${encodeURIComponent(token)}` : ''
  return `${protocol}//${host}/ws/${channel}${query}`
}
