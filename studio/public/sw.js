const SHELL_CACHE = 'print-studio-shell-v23';
const SHELL_FILES = [
  '/',
  '/style.css?v=pwa-23',
  '/app.js?v=pwa-23',
  '/sync.js?v=pwa-3',
  '/pwa.js?v=pwa-23',
  '/manifest.webmanifest',
  '/icon-180-v3.png',
  '/icon-192-v3.png',
  '/icon-512-v3.png'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then(cache => Promise.allSettled(SHELL_FILES.map(file => cache.add(file))))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(key => key.startsWith('print-studio-shell-') && key !== SHELL_CACHE).map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  // Accounting records and workbook exports are always fetched live, never cached.
  if (url.pathname.startsWith('/api/')) return;

  event.respondWith(
    fetch(request, { cache: 'no-cache' }).then(response => {
      if (response.ok && response.type === 'basic') {
        const copy = response.clone();
        caches.open(SHELL_CACHE).then(cache => cache.put(request, copy));
      }
      return response;
    }).catch(async () => {
      const cached = await caches.match(request);
      if (cached) return cached;
      if (request.mode === 'navigate') return caches.match('/');
      return Response.error();
    })
  );
});
