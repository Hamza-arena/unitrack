/* UniTrack service worker: offline shell only.
   API/auth responses are NEVER cached — student data must always come
   fresh from the backend, and tokens must never sit in a cache. */
const CACHE = 'unitrack-shell-v13';
const SHELL = [
  '/',
  '/index.html',
  '/style.css',
  '/advanced.css',
  '/student.css',
  '/app.js',
  '/portal.js',
  '/workspace.js',
  '/workspace.css',
  '/theme.js',
  '/manifest.webmanifest',
  '/assets/mark.svg',
  '/assets/student.svg',
  '/assets/books.svg',
  '/assets/dm-sans.woff2',
  '/assets/icon-192.png',
  '/assets/icon-512.png',
  '/assets/icon-maskable-512.png',
  '/assets/apple-touch-icon.png',
];
const API_PREFIXES = [
  '/auth/', '/admin/', '/dashboard', '/assignments', '/attendance',
  '/subjects', '/settings', '/work-items', '/notifications', '/sync',
  '/seed', '/portal/', '/health', '/manual/', '/events',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (API_PREFIXES.some((p) => url.pathname.startsWith(p))) return; // network only
  // Static shell: cache-first, refresh in background.
  event.respondWith(
    caches.match(event.request).then((cached) => {
      const network = fetch(event.request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        }
        return response;
      }).catch(() => cached);
      return cached || network;
    })
  );
});
