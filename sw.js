// Airport Eval service worker: shows briefing alerts (web push), keeps the Home Screen icon badge number, and (2026-12-19)
// keeps a copy of the site's own files on the device so the app reopens without waiting on the network and still opens offline.
// Live weather, NOTAMs and maps (other sites) are never cached here: they always come from the network.
// ---- Saved copy of the site (Steven picked "instant reopen and offline", 2026-12-19) ----
// The page (index.html): opens from the saved copy at once while a fresh copy downloads for next time; the page's own
// "New version available" bar then offers the newer code. A ?nv= address (that bar's Refresh) always goes to the network.
// Airport data files (data.js, checks.js, shards/...): the saved copy is used at once if it is under 6 hours old (and refreshed
// in the background); older, the network gets 4 seconds before the saved copy is used. Never saved: other sites, non-GET,
// "no-store" requests, range requests, sw.js itself.
const SITE_C = "ae-site-v1", DATA_FRESH = 6 * 36e5, NET_WAIT = 4000;
const SCOPE = new URL(self.registration.scope), PAGE_KEY = SCOPE.href;
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(SITE_C).then(c => Promise.all([PAGE_KEY, SCOPE.href + "data.js"].map(u => siteGet(c, new Request(u), u).catch(() => {})))).catch(() => {})); });
self.addEventListener("activate", e => e.waitUntil((async () => { try { const K = await caches.keys(); await Promise.all(K.filter(k => /^ae-site-/.test(k) && k !== SITE_C).map(k => caches.delete(k))); } catch (x) {} await self.clients.claim(); })()));
// fetch from the network and save a copy stamped with the time it arrived
async function siteGet(c, req, key) { const r = await fetch(req); if (r.ok && r.status === 200 && r.type === "basic") {
    const h = new Headers(r.headers); h.set("x-ae-at", String(Date.now())); const b = await r.clone().blob(); await c.put(key, new Response(b, { status: 200, statusText: r.statusText, headers: h })); }
  return r; }
const ageOf = r => Date.now() - (+r.headers.get("x-ae-at") || 0);
self.addEventListener("fetch", e => { const q = e.request; if (q.method !== "GET" || q.headers.has("range") || q.cache === "no-store" || q.cache === "only-if-cached") return;
  const u = new URL(q.url); if (u.origin !== SCOPE.origin || !u.href.startsWith(SCOPE.href) || /\/sw\.js$/.test(u.pathname)) return;
  const nav = q.mode === "navigate" || (q.destination === "document" && u.pathname === SCOPE.pathname);
  if (nav && u.pathname !== SCOPE.pathname && !/\/index\.html$/.test(u.pathname)) return; // other pages (etp/, mockups) as before
  e.respondWith((async () => { const c = await caches.open(SITE_C);
    if (nav) { const fresh = u.searchParams.has("nv") || q.cache === "reload" || q.cache === "no-cache", net = siteGet(c, new Request(u.href, { credentials: "same-origin" }), PAGE_KEY);
      if (!fresh) { const hit = await c.match(PAGE_KEY); if (hit) { e.waitUntil(net.catch(() => {})); return hit; } }
      try { return await net; } catch (x) { const hit = await c.match(PAGE_KEY); if (hit) return hit; throw x; } }
    const key = u.href, hit = await c.match(key), net = siteGet(c, q, key);
    if (hit && ageOf(hit) < DATA_FRESH && q.cache !== "reload" && q.cache !== "no-cache") { e.waitUntil(net.catch(() => {})); return hit; }
    if (!hit) return net;
    e.waitUntil(net.catch(() => {}));
    const r = await Promise.race([net.catch(() => null), new Promise(res => setTimeout(() => res(null), NET_WAIT))]);
    return r && r.ok ? r : hit; })()); });
// Home Screen icon badge: the page sends { bdg: { m, n, t } } (mode, exact count, alert tags already in that count).
// While the page is closed, each new alert that fits the mode adds one. Saved in Cache Storage only because a worker has no localStorage.
const BDG_C = "ae-badge", BDG_K = "badge-state";
async function bdgGet() { try { const r = await (await caches.open(BDG_C)).match(BDG_K); if (r) return await r.json(); } catch (x) {} return { m: "need", n: 0, t: [] }; }
async function bdgPut(s) { try { await (await caches.open(BDG_C)).put(BDG_K, new Response(JSON.stringify(s))); } catch (x) {} }
async function bdgPush(m) { if (!self.navigator || !("setAppBadge" in self.navigator)) return; const s = await bdgGet(), tag = m.tag || "brief", tl = m.title || "";
  const fits = s.m === "all" || (s.m === "wl" && /^wl-/.test(tag)) || (s.m === "need" && (/^wl-/.test(tag) || (/^d-(?!rem-)/.test(tag) && /^(New trip|Trip #\S* changed)/.test(tl))));
  if (!fits || s.t.includes(tag)) return; s.t.push(tag); s.n = (s.n || 0) + 1; await bdgPut(s); try { await self.navigator.setAppBadge(s.n); } catch (x) {} }
self.addEventListener("message", e => { const b = e.data && e.data.bdg; if (b && typeof b.n === "number") e.waitUntil(bdgPut({ m: b.m, n: b.n, t: Array.isArray(b.t) ? b.t : [] })); });
// Notification log (2026-12-21): every push is also written to Cache Storage "ae-log" (list "q") for the page to move into its notification log.
async function nlogPush(m) { const tag = m.tag || "brief"; if (tag === "test") return; const c = await caches.open("ae-log"), old = await c.match("q"), Q = old ? await old.json() : [], t = Date.now();
  Q.push({ id: t.toString(36) + Math.random().toString(36).slice(2, 7), t, tag, title: String(m.title || "Airport Eval").slice(0, 200), body: String(m.body || "").slice(0, 600), url: String(m.url || "") }); await c.put("q", new Response(JSON.stringify(Q.slice(-100))));
  try { (await self.clients.matchAll({ type: "window", includeUncontrolled: true })).forEach(w => w.postMessage({ nlog: 1 })); } catch (x) {} }
self.addEventListener("push", e => {
  let m = {}; try { m = e.data ? e.data.json() : {}; } catch (x) { m = { body: e.data ? e.data.text() : "" }; }
  const o = { body: m.body || "A trip briefing is ready.", tag: m.tag || "brief", icon: "icon-192.png", badge: "favicon-32.png", data: { url: m.url || "./", ack: m.ack || null, tag: m.tag || "brief" } };
  if (Array.isArray(m.acts) && m.acts.length) o.actions = m.acts.slice(0, 2).map(a => ({ action: String(a.action), title: String(a.title) })); // Chrome/Edge/Android only; iPhone shows none
  e.waitUntil(Promise.all([self.registration.showNotification(m.title || "Airport Eval", o), bdgPush(m).catch(() => {}), nlogPush(m).catch(() => {})]));
});
// Alert replies (2026-12-12): a reply button on a Watch List alert answers without opening the page. Tells the helper (so the next
// check stays quiet), leaves the reply in Cache Storage "ae-ack" for the page to pick up, and takes the alert off the icon badge.
const HELPER = "https://airport-eval-wx.steven-f5b.workers.dev", ACK_C = "ae-ack", ACK_K = "acks";
async function swAck(ack, r, tag) { const at = Date.now();
  try { const c = await caches.open(ACK_C), old = await c.match(ACK_K), L = old ? await old.json() : []; L.push({ l: ack.l, ks: ack.ks, r, at }); await c.put(ACK_K, new Response(JSON.stringify(L.slice(-40)))); } catch (x) {}
  try { const s = await bdgGet(), i = s.t.indexOf(tag); if (i >= 0) { s.t.splice(i, 1); s.n = Math.max(0, (s.n || 0) - 1); await bdgPut(s); if (self.navigator && "setAppBadge" in self.navigator) { if (s.n) await self.navigator.setAppBadge(s.n); else await self.navigator.clearAppBadge(); } } } catch (x) {}
  try { const sub = await self.registration.pushManager.getSubscription(); if (sub) await fetch(HELPER + "/push/ack", { method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify({ endpoint: sub.endpoint, l: ack.l, ks: ack.ks, r }) }); } catch (x) {}
  try { (await self.clients.matchAll({ type: "window", includeUncontrolled: true })).forEach(c => c.postMessage({ ack: 1 })); } catch (x) {} }
self.addEventListener("notificationclick", e => {
  e.notification.close(); const D = e.notification.data || {};
  if (e.action && D.ack && D.ack.l && Array.isArray(D.ack.ks)) { e.waitUntil(swAck(D.ack, e.action, D.tag || "")); return; }
  const url = D.url || "./";
  e.waitUntil((async () => { const L = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of L) { if ("navigate" in c) { try { await c.navigate(url); return c.focus(); } catch (x) {} } }
    return self.clients.openWindow(url); })());
});
