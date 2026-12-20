/* StayClose service worker: push notifications and a small offline shell.
 *
 * Push payloads use the Declarative Web Push format ({"web_push": 8030, "notification": {...}}).
 * Safari 18.4+ displays those without running this worker; other browsers deliver them here.
 */
const SHELL = "stayclose-shell-v3";
const ASSETS = "stayclose-assets-v1";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.addAll(["/", "/manifest.webmanifest"])).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== SHELL && k !== ASSETS).map((k) => caches.delete(k))),
    ).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  // Never cache the API or the server-rendered invite pages.
  if (/^\/(api|i|tasks|telegram)\//.test(url.pathname)) return;

  if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/fonts/")) {
    // Hashed build output, and fonts that never change: cache first.
    event.respondWith(
      caches.open(ASSETS).then(async (cache) => {
        const hit = await cache.match(request);
        if (hit) return hit;
        const response = await fetch(request);
        if (response.ok) cache.put(request, response.clone());
        return response;
      }),
    );
    return;
  }

  if (request.mode === "navigate") {
    // Network first; fall back to the cached shell when offline.
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response.ok) caches.open(SHELL).then((cache) => cache.put("/", response.clone()));
          return response;
        })
        .catch(() => caches.match("/").then((hit) => hit || Response.error())),
    );
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { notification: { title: "StayClose", body: event.data ? event.data.text() : "" } };
  }
  const n = data.notification || {};
  event.waitUntil(
    self.registration.showNotification(n.title || "StayClose", {
      body: n.body || "",
      icon: "/icon-192.png",
      lang: n.lang,
      dir: n.dir,
      silent: Boolean(n.silent),
      tag: "stayclose-digest", // a new digest replaces the old one: never a pile-up...
      renotify: true, // ...but still announces itself (it's at most one a day)
      data: { url: n.navigate || "/today" },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  let target = new URL("/today", self.location.origin);
  try {
    const url = new URL((event.notification.data && event.notification.data.url) || "/today", self.location.origin);
    if (url.origin === self.location.origin) target = url; // never open somewhere else
  } catch {}
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const open = windows.find((client) => new URL(client.url).origin === target.origin);
      if (open) {
        try {
          const focused = await open.focus();
          // navigate() only works on pages this worker controls; otherwise the focused tab is fine.
          if (focused && "navigate" in focused) await focused.navigate(target.href);
          return;
        } catch {}
      }
      await self.clients.openWindow(target.href);
    })(),
  );
});
