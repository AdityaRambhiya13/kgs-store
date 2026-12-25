// Service Worker v42 — Bounded caching for Ketan Stores PWA
// Strategy: Cache-first for fonts/images (max 150 entries), Network-first for API & JS/CSS, Shell cached on install
const CACHE_VERSION = 'v42'
const SHELL_CACHE = `ketan-shell-${CACHE_VERSION}`
const ASSET_CACHE = `ketan-assets-${CACHE_VERSION}`
const MAX_ASSET_ENTRIES = 150

async function trimCache(cacheName, maxEntries) {
  const cache = await caches.open(cacheName)
  const keys = await cache.keys()
  if (keys.length > maxEntries) {
    const deleteCount = keys.length - maxEntries
    await Promise.all(keys.slice(0, deleteCount).map((k) => cache.delete(k)))
  }
}

// App shell resources to pre-cache on install
const SHELL_URLS = [
  '/',
  '/manifest.json',
  '/icon-192.png',
  '/icon-512.png',
]

self.addEventListener('install', (event) => {
  self.skipWaiting()
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => {
      return cache.addAll(SHELL_URLS).catch((err) => {
        console.warn('[SW] Shell pre-cache partial failure:', err)
      })
    })
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== SHELL_CACHE && k !== ASSET_CACHE)
          .map((k) => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  )
})

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url)
  const method = event.request.method

  // Only handle GET requests
  if (method !== 'GET') return

  // ── API calls: always network, offline fallback ──────────────────
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(event.request).catch(() =>
        new Response(JSON.stringify({ error: 'offline', message: 'You are offline' }), {
          status: 503,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    )
    return
  }

  // ── Google Fonts: cache-first ─────────────────────────────────────
  if (
    url.hostname === 'fonts.googleapis.com' ||
    url.hostname === 'fonts.gstatic.com'
  ) {
    event.respondWith(
      caches.open(ASSET_CACHE).then((cache) =>
        cache.match(event.request).then((cached) => {
          if (cached) return cached
          return fetch(event.request).then((response) => {
            if (response && response.status === 200) {
              cache.put(event.request, response.clone()).then(() => trimCache(ASSET_CACHE, MAX_ASSET_ENTRIES))
            }
            return response
          }).catch(() => cached || new Response('Font unavailable', { status: 503 }))
        })
      )
    )
    return
  }

  // ── Product images (Supabase storage / image files): cache-first ──
  const isSupabaseImage = url.hostname.includes('supabase.co') && url.pathname.includes('/storage/')
  if (isSupabaseImage || url.pathname.match(/\.(png|jpg|jpeg|webp|svg|gif|ico)$/i)) {
    event.respondWith(
      caches.open(ASSET_CACHE).then((cache) =>
        cache.match(event.request).then((cached) => {
          if (cached) return cached
          return fetch(event.request).then((response) => {
            if (response && response.status === 200) {
              cache.put(event.request, response.clone()).then(() => trimCache(ASSET_CACHE, MAX_ASSET_ENTRIES))
            }
            return response
          }).catch(() => cached || new Response('', { status: 504 }))
        })
      )
    )
    return
  }

  // ── App shell (HTML / same-origin SPA routes): network-first ──
  if (
    url.origin === self.location.origin &&
    (event.request.destination === 'document' ||
      url.pathname === '/' ||
      !url.pathname.includes('.'))
  ) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response && response.status === 200) {
            const clone = response.clone()
            caches.open(SHELL_CACHE).then((cache) => cache.put(event.request, clone).then(() => trimCache(SHELL_CACHE, 30)))
          }
          return response
        })
        .catch(() =>
          caches.match('/').then((cached) => cached || new Response('<h1>Offline</h1>', {
            headers: { 'Content-Type': 'text/html' }
          }))
        )
    )
    return
  }

  // ── JS/CSS assets: network-first WITH caching for offline reloads ──
  if (
    event.request.destination === 'script' ||
    event.request.destination === 'style'
  ) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response && response.status === 200) {
            const clone = response.clone()
            caches.open(ASSET_CACHE).then((cache) => cache.put(event.request, clone).then(() => trimCache(ASSET_CACHE, MAX_ASSET_ENTRIES)))
          }
          return response
        })
        .catch(() =>
          caches.match(event.request).then((cached) => cached || new Response('', { status: 503 }))
        )
    )
    return
  }

  // ── Default: network with safe fallback ───────────────────────────
  event.respondWith(
    fetch(event.request).catch(() =>
      caches.match(event.request).then((cached) => cached || new Response('', { status: 503 }))
    )
  )
})
