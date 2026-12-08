// AvaKetab app-shell service worker: cache-first for local shell files; CDN/HF requests pass through
// (Piper voices use their own Cache API store; transformers.js uses the browser cache).
const CACHE = 'avaketab-shell-v8';
const SHELL = ['./', './index.html', './manifest.json', './icon.svg',
  './vendor/tailwindcss.js', './vendor/pdf.min.js', './vendor/pdf.worker.min.js', './vendor/jszip.min.js',
  './vendor/lame.min.js', './vendor/vazirmatn.css'];
self.addEventListener('install', e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith('avaketab-shell-') && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/')) return;   // never cache the local-server API
  e.respondWith(fetch(e.request).then(r => { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); return r; })
    .catch(() => caches.match(e.request).then(r => r || caches.match('./index.html'))));
});
