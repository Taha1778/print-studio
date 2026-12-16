const SHELL_CACHE = 'print-studio-shell-v29';
// Only static files from this release. Never cache API responses or query data.
const SHELL_FILES = [
  '/', '/tracker.html', '/messages.html',
  ...['style.css','viewport.js','app.js','sync.js','website-alerts.js','pwa.js',
      'manifest.webmanifest','tracker.css','tracker.js','messages.css','messages.js']
     .map(name => '/'+name+'?v=pwa-29'),
  '/icon-180-v3.png', '/icon-192-v3.png'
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
  const path = url.pathname + url.search;
  if (!SHELL_FILES.includes(path)) return;
  const cached = caches.open(SHELL_CACHE).then(cache => cache.match(request));
  const fetchAsset = async () => {
    const response = await fetch(request, {cache:'no-cache'});
    if (response.ok && response.type === 'basic') {
      const cache = await caches.open(SHELL_CACHE);
      await cache.put(request,response.clone()).catch(()=>{});
    }
    return response;
  };
  // Open the shell immediately and refresh HTML in the background.
  if (request.mode === 'navigate') {
    const update = fetchAsset();
    event.waitUntil(update.then(()=>{},()=>{}));
    event.respondWith(cached.then(hit => hit || update));
  } else {
    event.respondWith(cached.then(hit => hit || fetchAsset()));
  }
});

// Payloads deliberately contain no names, files, addresses or prices.
self.addEventListener('push', event => {
 let data = {};
 try { data = event.data?.json() || {}; } catch {}
 const test = data.kind === 'test';
 event.waitUntil(self.registration.showNotification(test ? 'Printing Dot · Test' : 'Printing Dot', {
  body: test ? 'Notifications are working on this device.' : 'You have a new website order update. Open your dashboard to review it.',
  tag: typeof data.tag === 'string' ? data.tag.slice(0,100) : 'website-order',
  icon: '/icon-192-v3.png', data: {test}
 }));
});
self.addEventListener('notificationclick', event => {
 event.notification.close();
 event.waitUntil((async () => {
  const target = new URL(event.notification.data?.test ? '/#settings' : '/tracker.html', self.location.origin).href;
  const clients = await self.clients.matchAll({type:'window',includeUncontrolled:true});
  for (const client of clients) {
   if (new URL(client.url).origin === self.location.origin && 'focus' in client) {
    await client.navigate(target); return client.focus();
   }
  }
  return self.clients.openWindow(target);
 })());
});
