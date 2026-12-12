// Airport Eval service worker: only shows briefing alerts (web push). It does not cache or intercept page requests.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("push", e => {
  let m = {}; try { m = e.data ? e.data.json() : {}; } catch (x) { m = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(m.title || "Airport Eval", { body: m.body || "A trip briefing is ready.", tag: m.tag || "brief", icon: "icon-192.png", badge: "favicon-32.png", data: { url: m.url || "./" } }));
});
self.addEventListener("notificationclick", e => {
  e.notification.close(); const url = (e.notification.data && e.notification.data.url) || "./";
  e.waitUntil((async () => { const L = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of L) { if ("navigate" in c) { try { await c.navigate(url); return c.focus(); } catch (x) {} } }
    return self.clients.openWindow(url); })());
});
