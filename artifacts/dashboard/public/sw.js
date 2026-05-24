/**
 * XAU Master Bot — Service Worker
 *
 * Caching strategy:
 *   /api/*            → Network only  (live trading data must always be fresh)
 *   *.js|css|woff*…   → Cache first   (static assets, re-fetch in background)
 *   navigation        → Network first, offline fallback to cached index
 *   everything else   → Network first
 */

const CACHE_NAME = "xau-master-bot-v1";

// Pages to pre-cache so the shell loads offline
const PRECACHE = ["/"];

// ── Install: pre-cache the app shell ────────────────────────────────────────
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(PRECACHE))
  );
  self.skipWaiting();
});

// ── Activate: purge old caches ───────────────────────────────────────────────
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

// ── Fetch: route-based caching ───────────────────────────────────────────────
self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Only handle GET requests from our origin
  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // ── 1. API calls → always network (live data) ────────────────────────────
  if (url.pathname.startsWith("/api/")) {
    // Let it fall through to the browser's default — no service-worker cache
    return;
  }

  // ── 2. Static assets → cache first, update in background ────────────────
  const isStaticAsset = /\.(js|css|woff2?|ttf|otf|svg|png|ico|jpg|jpeg|webp|gif)(\?.*)?$/.test(
    url.pathname
  );
  if (isStaticAsset) {
    event.respondWith(
      caches.open(CACHE_NAME).then((cache) =>
        cache.match(request).then((cached) => {
          const networkFetch = fetch(request)
            .then((response) => {
              if (response.ok) cache.put(request, response.clone());
              return response;
            })
            .catch(() => cached); // use stale copy if offline
          return cached ?? networkFetch;
        })
      )
    );
    return;
  }

  // ── 3. Navigation → network first, fallback to cached index ─────────────
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match("/").then(
          (r) => r ?? new Response("Offline — open the app when connected.", { status: 503 })
        )
      )
    );
    return;
  }

  // ── 4. Default → network first ───────────────────────────────────────────
  event.respondWith(
    fetch(request).catch(() => caches.match(request))
  );
});
