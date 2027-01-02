// Airport Eval service worker: shows briefing alerts (web push), keeps the Home Screen icon badge number, and (2026-12-19)
// keeps a copy of the site's own files on the device so the app reopens without waiting on the network and still opens offline.
// Other sites (weather, NOTAMs) always go to the network first; a copy is kept for when there is no internet (see "Saved for offline" below).
// ---- Saved copy of the site (Steven picked "instant reopen and offline", 2026-12-19) ----
// The page (index.html): opens from the saved copy at once while a fresh copy downloads for next time; the page's own
// "New version available" bar then offers the newer code. A ?nv= address (that bar's Refresh) always goes to the network.
// Airport data files (data.js, checks.js, shards/...): the saved copy is used at once if it is under 6 hours old (and refreshed
// in the background); older, the network gets 4 seconds before the saved copy is used. The main script app.min.js?v=... is kept per
// version (see "Main script" below). Never saved: other sites, non-GET,
// "no-store" requests, range requests, sw.js itself.
const SITE_C = "ae-site-v1", DATA_FRESH = 6 * 36e5, NET_WAIT = 4000;
const SCOPE = new URL(self.registration.scope), PAGE_KEY = SCOPE.href;
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(SITE_C).then(c => Promise.all([PAGE_KEY, SCOPE.href + "data.js"].map(u => siteGet(c, new Request(u), u).catch(() => {})))).catch(() => {})); });
self.addEventListener("activate", e => e.waitUntil((async () => { try { const K = await caches.keys(); await Promise.all(K.filter(k => /^ae-site-/.test(k) && k !== SITE_C).map(k => caches.delete(k))); } catch (x) {} await self.clients.claim(); })()));
// fetch from the network and save a copy stamped with the time it arrived
// The page (PAGE_KEY) is saved only together with its main script (2027-01-01 fix): a saved page whose app.min.js?v= isn't saved
// opened half-built with no connection (plain tiles, no trip board). If the script can't be saved this time, the older saved page,
// which has its script, stays.
async function siteGet(c, req, key) { const r = await fetch(req); if (r.ok && r.status === 200 && r.type === "basic") {
    const h = new Headers(r.headers); h.set("x-ae-at", String(Date.now())); const b = await r.clone().blob();
    if (key === PAGE_KEY) { const ok = await appWarm(c, await b.text()).catch(() => false); if (!ok && await c.match(PAGE_KEY)) return r; }
    await c.put(key, new Response(b, { status: 200, statusText: r.statusText, headers: h })); }
  return r; }
// ---- Main script (2027-01-01): the page loads app.min.js?v=<first 12 hex digits of its SHA-256>, written by build_app.sh. ----
// Each version is kept as it is (it never changes under the same address) and answered from the saved copy with no network wait.
// A copy is saved only when its digest matches the v= in its address, so a CDN edge still serving the old file can't be saved under
// the new name. Whenever a new copy of the page is saved, the script it names is fetched too, so the saved page always has its script
// (offline, and the next open). The two newest versions are kept: the page being shown may still be the one before.
const APP_RX = /\/app\.min\.js$/;
const hex = buf => [...new Uint8Array(buf)].map(x => x.toString(16).padStart(2, "0")).join("");
async function appGet(c, u) { const r = await fetch(u.href, { credentials: "same-origin" }); if (!r.ok || r.status !== 200 || r.type !== "basic" || !/javascript/i.test(r.headers.get("content-type") || "")) return r;
  const v = u.searchParams.get("v") || "", b = await r.clone().arrayBuffer();
  if (v && hex(await crypto.subtle.digest("SHA-256", b)).startsWith(v)) { const h = new Headers(r.headers); h.set("x-ae-at", String(Date.now()));
    await c.put(u.href, new Response(b, { status: 200, statusText: r.statusText, headers: h }));
    const old = (await c.keys()).filter(q => APP_RX.test(new URL(q.url).pathname) && q.url !== u.href);
    if (old.length > 1) { const at = await Promise.all(old.map(async q => +((await c.match(q)).headers.get("x-ae-at") || 0))); old.map((q, i) => [q, at[i]]).sort((x, y) => y[1] - x[1]).slice(1).forEach(([q]) => c.delete(q)); } }
  return r; }
const appOf = html => { const m = /<script src="(app\.min\.js\?v=[0-9a-f]+)"/.exec(html); return m ? new URL(m[1], SCOPE.href).href : ""; };
// true when the page's script is saved (or the page has none, like the old one-file page)
async function appWarm(c, html) { const u = appOf(html); if (!u || await c.match(u)) return true; await appGet(c, new URL(u)).catch(() => {}); return !!(await c.match(u)); }
async function appHas(c, page) { try { const u = appOf(await page.clone().text()); return !u || !!(await c.match(u)); } catch (x) { return true; } }
// newest saved main script of any version: used when this page's own version can't be fetched (no connection). Versions work with each other's page.
async function appAny(c) { let best = null, at = -1; for (const q of await c.keys()) if (APP_RX.test(new URL(q.url).pathname)) { const r = await c.match(q), t = +(r && r.headers.get("x-ae-at") || 0); if (r && t > at) { best = r; at = t; } } return best; }
const ageOf = r => Date.now() - (+r.headers.get("x-ae-at") || 0);
self.addEventListener("fetch", e => { const q = e.request; if (q.method !== "GET" || q.headers.has("range") || q.cache === "no-store" || q.cache === "only-if-cached") return;
  const u = new URL(q.url); if (u.origin !== SCOPE.origin || !u.href.startsWith(SCOPE.href) || /\/sw\.js$/.test(u.pathname)) return;
  const nav = q.mode === "navigate" || (q.destination === "document" && u.pathname === SCOPE.pathname);
  if (nav && u.pathname !== SCOPE.pathname && !/\/index\.html$/.test(u.pathname)) return; // other pages (etp/, mockups) as before
  e.respondWith((async () => { const c = await caches.open(SITE_C);
    if (nav) { const fresh = u.searchParams.has("nv") || q.cache === "reload" || q.cache === "no-cache", net = siteGet(c, new Request(u.href, { credentials: "same-origin" }), PAGE_KEY);
      if (!fresh) { const hit = await c.match(PAGE_KEY); if (hit) { if (await appHas(c, hit)) { e.waitUntil(net.catch(() => {})); return hit; }
          try { const r = await net; if (r.ok) return r; } catch (x) {} return hit; } } // saved page without its script (saved by an older sw.js): the network copy first
      try { return await net; } catch (x) { const hit = await c.match(PAGE_KEY); if (hit) return hit; throw x; } }
    if (APP_RX.test(u.pathname) && u.searchParams.has("v")) { const hit = await c.match(u.href); if (hit) return hit;
      const net = appGet(c, u).then(r => r.ok && /javascript/i.test(r.headers.get("content-type") || "") ? r : null, () => null), any = await appAny(c);
      if (!any) { const r = await net; if (r) return r; return fetch(q); }
      e.waitUntil(net); const r = await Promise.race([net, new Promise(res => setTimeout(() => res(null), NET_WAIT))]); return r || any; }
    const key = u.href, hit = await c.match(key), net = siteGet(c, q, key);
    if (hit && ageOf(hit) < DATA_FRESH && q.cache !== "reload" && q.cache !== "no-cache") { e.waitUntil(net.catch(() => {})); return hit; }
    if (!hit) return net;
    e.waitUntil(net.catch(() => {}));
    const r = await Promise.race([net.catch(() => null), new Promise(res => setTimeout(() => res(null), NET_WAIT))]);
    return r && r.ok ? r : hit; })()); });
// ---- Saved for offline (Steven 2026-12-29: "fly oceanic with as much usability as possible") ----
// Every reply from another site that the page asks for (helper, Open-Meteo, NWS, layers job, FAA plates via the helper; never map tiles: size and
// the map services' terms) is kept in Cache Storage "ae-off-v1", stamped with the time it arrived, so whatever was looked at recently is there
// with no internet. Kept 36 hours (METAR and D-ATIS only 12, Steven 2027-01-02), unless the page's "Save for offline" pins it to a trip: pinned copies stay until the trip's clear time, but never past 7 days from when they were saved (Steven 2027-01-02)
// (a week after it lands, Steven 2026-12-29). When a request fails, takes over 12 s, or gets an airplane Wi-Fi sign-in page, the saved copy
// answers and the page is told how old it is ({ offHit }). "Use saved data first" (meta.use) answers from the saved copy at once.
// While a save runs (meta.rec), pictures from sites without CORS are kept too (at most 80: they take a lot of room).
const OFF_C = "ae-off-v1", OFF_MK = "https://ae-off.invalid/meta", OFF_WAIT = 12000, OFF_OPQ = 80, OFF_RECENT = 36 * 36e5, OFF_WX = 12 * 36e5, OFF_MAX = 7 * 864e5, OFF_MAXN = 4000, OFF_BIG = 8 * 1048576;
let OFF_M = null, OFF_P = null, OFF_SV = 0, OFF_PR = 0;
const offMeta = () => OFF_M ? Promise.resolve(OFF_M) : OFF_P || (OFF_P = caches.open(OFF_C).then(c => c.match(OFF_MK)).then(r => r ? r.json() : null).catch(() => null)
  .then(m => { OFF_M = m && m.at ? m : { at: {}, op: {}, pin: {}, rec: 0, use: false }; OFF_M.op = OFF_M.op || {}; OFF_M.pin = OFF_M.pin || {}; OFF_P = null; return OFF_M; }));
async function offSave(now) { if (!now) { if (OFF_SV) return; OFF_SV = 1; await new Promise(r => setTimeout(r, 1500)); } OFF_SV = 0; try { await (await caches.open(OFF_C)).put(OFF_MK, new Response(JSON.stringify(OFF_M), { headers: { "content-type": "application/json" } })); } catch (x) {} }
// drop what's past its time: unpinned after 36 h, METAR/D-ATIS 12 h, anything after 7 days (oldest first past 1,500 items), pinned at the trip's clear time
async function offPrune(force) { if (!force && Date.now() - OFF_PR < 10 * 6e4) return; OFF_PR = Date.now(); const M = await offMeta(), now = Date.now(); if (M.rec > now) { OFF_PR = 0; return; } /* never mid-save: the new copies aren't pinned yet */
  let dead = Object.keys(M.at).filter(k => { const age = now - M.at[k]; return age > OFF_MAX || (M.pin[k] ? M.pin[k] < now && age > OFF_RECENT : age > (/\/(metars?|datis)(\?|$)|\/api\/data\/metar/i.test(k) ? OFF_WX : OFF_RECENT)); });
  const loose = Object.keys(M.at).filter(k => !M.pin[k] && !dead.includes(k)); if (loose.length > OFF_MAXN) dead = dead.concat(loose.sort((x, y) => M.at[x] - M.at[y]).slice(0, loose.length - OFF_MAXN));
  if (!dead.length) return; const c = await caches.open(OFF_C); for (const k of dead) { await c.delete(k); delete M.at[k]; delete M.op[k]; delete M.pin[k]; } await offSave(true); }
offMeta().then(() => offPrune(true)).catch(() => {});
// same address for the same data: cache-busting parameters (t=, _=, fresh=, an epoch number) are left out of the key
function offKey(u) { const x = new URL(u); x.hash = ""; [...x.searchParams.keys()].forEach(k => { const v = x.searchParams.get(k) || ""; if (/^(t|_|ts|cb|nv|fresh|nocache|rnd|bust)$/i.test(k) || /^\d{10,13}$/.test(v)) x.searchParams.delete(k); }); return x.href; }
// IFR High chart tiles (our own, from the FAA charts) are the one base map kept: Save offline stores them along the route
const OFF_IFR = /\/airport-eval-layers\/ifrh\/tiles\//;
const offTile = u => /\{[xyz]\}|\/tile[s]?\/|\/\d{1,2}\/\d{1,6}\/\d{1,6}(@2x)?(\.\w{3,4})?$|basemaps|arcgisonline|tiles\.arcgis|gibs\.earthdata|tile\.openstreetmap|mesonet\.agron|adsb|api\.github\.com/i.test(u);
function offTell(e, k, at, r) { e.waitUntil((async () => { try { const id = e.clientId || e.resultingClientId; const L = id ? [await self.clients.get(id)] : await self.clients.matchAll({ type: "window" }); L.forEach(c => c && c.postMessage({ offHit: { k, at, r } })); } catch (x) {} })()); }
async function offNet(q, rec) { if (rec && q.mode === "no-cors") { try { const r = await fetch(q.url, { mode: "cors", credentials: "omit" }); if (r.ok) return r; } catch (x) {} } return fetch(q); }
async function offPut(c, k, r, rec) { const M = await offMeta(); if (r.type === "opaque") { if (!rec && !M.op[k]) return; if (!M.op[k] && Object.keys(M.op).length >= OFF_OPQ) return; M.op[k] = 1; }
  else if (!r.ok || +(r.headers.get("content-length") || 0) > OFF_BIG || /no-store/i.test(r.headers.get("cache-control") || "") && /private/i.test(r.headers.get("cache-control") || "")) return;
  try { await c.put(k, r); M.at[k] = Date.now(); await offSave(); offPrune(); } catch (x) {} }
// Why the saved copy answered, for the page's bar: "use" (Use saved data first), "net" (no answer, over 12 s, or a Wi-Fi sign-in page: looks offline),
// "err" (the site answered with an error, so the internet works). After an error the saved copy is only used while it is under 6 h old:
// a day-old forecast shown as if live is worse than the tile's own "didn't load" note (2026-12-31: iPad showed 24 h old data while online).
const OFF_ERRMAX = 6 * 36e5;
// tell the page a real answer just came from the internet: the page then knows it is online (2027-01-02: bar said "saved data 19 h ago" with fresh tiles)
function offLive(e) { e.waitUntil((async () => { try { const L = await self.clients.matchAll({ type: "window" }); L.forEach(c => c.postMessage({ offLive: Date.now() })); } catch (x) {} })()); }
async function offFetch(e, q) { const M = await offMeta(), k = offKey(q.url), rec = M.rec > Date.now(), have = !!M.at[k];
  const c = await caches.open(OFF_C), saved = async r => { const h = have && await c.match(k); if (h) offTell(e, k, M.at[k], r); return h; };
  if (M.use && have && !rec) { const h = await saved("use"); if (h) { e.waitUntil(offNet(q, false).then(r => r && (r.ok || r.type === "opaque") ? offPut(c, k, r, false) : 0).catch(() => {})); return h; } }
  let net = null; const go = offNet(q, rec);
  try { net = have ? await Promise.race([go, new Promise(r => setTimeout(() => r(null), OFF_WAIT))]) : await go; } catch (x) { net = null; }
  const html = net && net.ok && /text\/html/i.test(net.headers.get("content-type") || "") && !/\.html?$/i.test(new URL(k).pathname); // airplane Wi-Fi sign-in page in place of the data
  if (net && (net.ok || net.type === "opaque") && !(html && have)) { if (!html) e.waitUntil(offPut(c, k, net.clone(), rec)); if (net.ok && !html) offLive(e); return net; }
  if (!net && have) e.waitUntil(go.then(r => r && (r.ok || r.type === "opaque") ? offPut(c, k, r, rec) : 0).catch(() => {})); // came back late: keep it for next time
  if (net && !html && (!have || Date.now() - M.at[k] > OFF_ERRMAX)) return net; // online, the site said no, and the saved copy is old: let the page show it didn't load
  const h = await saved(net && !html ? "err" : "net"); if (h) return h; if (net) return net; return Response.error(); }
self.addEventListener("fetch", e => { const q = e.request; if (q.method !== "GET" || q.headers.has("range")) return;
  const u = q.url; if (!/^https:/.test(u) || u.startsWith(SCOPE.origin + "/") || (offTile(u) && !OFF_IFR.test(u)) || /^(audio|video|iframe|frame|document|script|style|font)$/.test(q.destination) || /\/(push|sync|stats|usage|fa)\b/.test(new URL(u).pathname)) return;
  e.respondWith(offFetch(e, q)); });
// page controls: { off: { rec: ms (0 stops), use: true|false, clear: true, pin: { keys, exp }, unpin: [keys] } }
self.addEventListener("message", e => { const o = e.data && e.data.off; if (!o) return; e.waitUntil((async () => { const M = await offMeta();
  if (o.rec != null) M.rec = o.rec ? Date.now() + Math.min(+o.rec, 15 * 6e4) : 0;
  if (o.use != null) M.use = !!o.use;
  if (o.clear) { await caches.delete(OFF_C); M.at = {}; M.op = {}; M.pin = {}; M.use = false; }
  if (o.pin && Array.isArray(o.pin.keys)) o.pin.keys.forEach(k => { if (M.at[k]) M.pin[k] = Math.max(M.pin[k] || 0, +o.pin.exp || 0); });
  if (Array.isArray(o.unpin)) o.unpin.forEach(k => { delete M.pin[k]; });
  await offSave(true); if (o.unpin || o.clear) await offPrune(true);
  try { e.source && e.source.postMessage({ offOk: { rec: M.rec, use: M.use, n: Object.keys(M.at).length, id: o.id } }); } catch (x) {} })()); });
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
