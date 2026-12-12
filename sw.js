// Airport Eval service worker: shows briefing alerts (web push) and keeps the Home Screen icon badge number. It does not cache or intercept page requests.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
// Home Screen icon badge: the page sends { bdg: { m, n, t } } (mode, exact count, alert tags already in that count).
// While the page is closed, each new alert that fits the mode adds one. Saved in Cache Storage only because a worker has no localStorage.
const BDG_C = "ae-badge", BDG_K = "badge-state";
async function bdgGet() { try { const r = await (await caches.open(BDG_C)).match(BDG_K); if (r) return await r.json(); } catch (x) {} return { m: "need", n: 0, t: [] }; }
async function bdgPut(s) { try { await (await caches.open(BDG_C)).put(BDG_K, new Response(JSON.stringify(s))); } catch (x) {} }
async function bdgPush(m) { if (!self.navigator || !("setAppBadge" in self.navigator)) return; const s = await bdgGet(), tag = m.tag || "brief", tl = m.title || "";
  const fits = s.m === "all" || (s.m === "wl" && /^wl-/.test(tag)) || (s.m === "need" && (/^wl-/.test(tag) || (/^d-(?!rem-)/.test(tag) && /^(New trip|Trip #\S* changed)/.test(tl))));
  if (!fits || s.t.includes(tag)) return; s.t.push(tag); s.n = (s.n || 0) + 1; await bdgPut(s); try { await self.navigator.setAppBadge(s.n); } catch (x) {} }
self.addEventListener("message", e => { const b = e.data && e.data.bdg; if (b && typeof b.n === "number") e.waitUntil(bdgPut({ m: b.m, n: b.n, t: Array.isArray(b.t) ? b.t : [] })); });
self.addEventListener("push", e => {
  let m = {}; try { m = e.data ? e.data.json() : {}; } catch (x) { m = { body: e.data ? e.data.text() : "" }; }
  const o = { body: m.body || "A trip briefing is ready.", tag: m.tag || "brief", icon: "icon-192.png", badge: "favicon-32.png", data: { url: m.url || "./", ack: m.ack || null, tag: m.tag || "brief" } };
  if (Array.isArray(m.acts) && m.acts.length) o.actions = m.acts.slice(0, 2).map(a => ({ action: String(a.action), title: String(a.title) })); // Chrome/Edge/Android only; iPhone shows none
  e.waitUntil(Promise.all([self.registration.showNotification(m.title || "Airport Eval", o), bdgPush(m).catch(() => {})]));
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
