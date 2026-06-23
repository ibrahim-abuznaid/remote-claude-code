/* Pocket Claude service worker — installable shell + push */
const CACHE = "pocket-v9";
const SHELL = ["/", "/app.js?v=9", "/md.js?v=9", "/debug.js?v=9", "/styles.css?v=9", "/manifest.webmanifest",
  "/icons/icon-192.png", "/icons/icon-512.png",
  "/fonts/inter-400.woff2", "/fonts/inter-500.woff2", "/fonts/inter-600.woff2",
  "/fonts/inter-700.woff2", "/fonts/fraunces-500.woff2", "/fonts/fraunces-600.woff2"];

self.addEventListener("install", (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL).catch(() => {})));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// Network-first for everything (always fresh when online; cache is only an
// offline fallback). This prevents a stale cached asset from ever stranding
// the UI — e.g. an old stylesheet keeping a modal stuck open.
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws") || url.pathname.startsWith("/scratch/")) return;
  e.respondWith(
    fetch(req).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(req, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(req).then((hit) => hit || caches.match("/")))
  );
});

self.addEventListener("push", (e) => {
  let data = { title: "Pocket Claude", body: "Update", url: "/" };
  try { data = { ...data, ...e.data.json() }; } catch {}
  e.waitUntil(self.registration.showNotification(data.title, {
    body: data.body,
    icon: "/icons/icon-192.png",
    badge: "/icons/icon-192.png",
    tag: data.tag || "pocket",
    data: { url: data.url || "/" },
    vibrate: [60, 30, 60],
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = (e.notification.data && e.notification.data.url) || "/";
  e.waitUntil(clients.matchAll({ type: "window", includeUncontrolled: true }).then((wins) => {
    for (const w of wins) { if ("focus" in w) { w.navigate(url); return w.focus(); } }
    return clients.openWindow(url);
  }));
});
