const CACHE = 'helixia-v10';
const ASSETS = [
  '/offline.html',
  '/static/style.css',
  '/static/app.js',
  '/static/pwa.js',
  '/static/manifest.webmanifest',
  '/static/hero-dna.svg',
  '/static/icons/icon-192.png',
  '/static/icons/icon-512.png'
];

self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(
    caches.open(CACHE).then(c =>
      Promise.allSettled(ASSETS.map(url => c.add(new Request(url, { cache: 'reload' }))))
    )
  );
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;

  // Navigations: network only. Never return a redirected response from SW (iOS Safari PWA error).
  if (e.request.mode === 'navigate') {
    e.respondWith((async () => {
      try {
        const resp = await fetch(e.request);
        return resp; // pass-through; browser handles redirects
      } catch {
        const off = await caches.match('/offline.html');
        return off || new Response('Hors ligne', { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } });
      }
    })());
    return;
  }

  // Non-navigation: network-first for API/auth/share, cache-first for static assets.
  const networkFirst = url.pathname.startsWith('/api/') || url.pathname.startsWith('/admin') ||
    url.pathname.startsWith('/login') || url.pathname.startsWith('/register') ||
    url.pathname.startsWith('/logout') || url.pathname.startsWith('/share/');

  if (networkFirst) {
    e.respondWith(fetch(e.request).catch(async () => (await caches.match('/offline.html')) || Response.error()));
    return;
  }

  e.respondWith((async () => {
    const cached = await caches.match(e.request);
    if (cached && !cached.redirected) return cached;
    try {
      const resp = await fetch(e.request);
      if (resp && resp.ok && !resp.redirected && resp.type === 'basic') {
        const copy = resp.clone();
        caches.open(CACHE).then(c => c.put(e.request, copy)).catch(() => {});
      }
      return resp;
    } catch {
      if (cached) return cached;
      return (await caches.match('/offline.html')) || Response.error();
    }
  })());
});
