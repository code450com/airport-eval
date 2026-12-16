// ETP Waypoints offline page (Airport Eval, 2026-12-16): caches only this folder's page, its readers (etpw.js, pcw.js position checks), the icon and land outlines.
// Cache first so it opens in airplane mode; refreshes the copy in the background whenever the network is there.
const C = "etpw-v3", FILES = ["./", "index.html", "etpw.js", "pcw.js", "manifest.webmanifest", "../apple-touch-icon.png", "../land.json"];
self.addEventListener("install", e => { e.waitUntil(caches.open(C).then(c => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(K => Promise.all(K.filter(k => k.startsWith("etpw-") && k !== C).map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => { const r = e.request; if (r.method !== "GET") return; const u = new URL(r.url); if (u.origin !== location.origin) return;
  e.respondWith(caches.open(C).then(async c => { const hit = await c.match(r, { ignoreSearch: true }); const net = fetch(r).then(res => { if (res && res.ok) c.put(r, res.clone()); return res; }).catch(() => null);
    if (hit) { e.waitUntil(net); return hit; } const res = await net; return res || (r.mode === "navigate" ? c.match("index.html") : Response.error()); })); });
