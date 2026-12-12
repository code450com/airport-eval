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
  e.waitUntil(Promise.all([self.registration.showNotification(m.title || "Airport Eval", { body: m.body || "A trip briefing is ready.", tag: m.tag || "brief", icon: "icon-192.png", badge: "favicon-32.png", data: { url: m.url || "./" } }), bdgPush(m).catch(() => {})]));
});
self.addEventListener("notificationclick", e => {
  e.notification.close(); const url = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil((async () => { const L = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of L) { if ("navigate" in c) { try { await c.navigate(url); return c.focus(); } catch (x) {} } }
    return self.clients.openWindow(url); })());
});
