const CACHE = 'helixia-v18';
const ASSETS = [
  '/offline.html',
  '/static/style.css',
  '/static/ui.js',
  '/static/app.js',
  '/static/biometrics.js',
  '/static/pwa.js',
  '/manifest.webmanifest',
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

  // Navigations : laisser le navigateur suivre les redirections lui-même.
  if (e.request.mode === 'navigate') {
    if (self.navigator && self.navigator.onLine === false) {
      e.respondWith(caches.match('/offline.html'));
    }
    return;
  }

  // API : réponse JSON 503 hors ligne (jamais du HTML qui ferait planter le JS).
  if (url.pathname.startsWith('/api/')) {
    e.respondWith(fetch(e.request).catch(() => new Response(
      JSON.stringify({ error: 'Hors ligne. Vérifie ta connexion.' }),
      { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } }
    )));
    return;
  }

  // Pages sensibles : toujours réseau.
  if (url.pathname.startsWith('/admin') ||
      url.pathname.startsWith('/login') || url.pathname.startsWith('/register') ||
      url.pathname.startsWith('/logout') || url.pathname.startsWith('/share/')) {
    e.respondWith(fetch(e.request).catch(() => Response.error()));
    return;
  }

  // Assets : réseau d'abord (déploiements immédiats), cache en secours hors ligne.
  if (url.pathname.startsWith('/static/') || url.pathname === '/manifest.webmanifest') {
    e.respondWith((async () => {
      try {
        const resp = await fetch(e.request);
        if (resp && resp.ok && !resp.redirected && resp.type === 'basic') {
          const copy = resp.clone();
          caches.open(CACHE).then(c => c.put(e.request, copy)).catch(() => {});
        }
        return resp;
      } catch {
        const cached = await caches.match(e.request);
        return cached || Response.error();
      }
    })());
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
      return Response.error();
    }
  })());
});
