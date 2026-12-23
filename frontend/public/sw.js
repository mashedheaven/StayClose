/* StayClose service worker: push notifications and a small offline shell.
 *
 * Push payloads use the Declarative Web Push format ({"web_push": 8030, "notification": {...}}).
 * Safari 18.4+ displays those without running this worker; other browsers deliver them here.
 */
const SHELL = "stayclose-shell-v4";
const ASSETS = "stayclose-assets-v1";

/** Keep the app's page for when there's no connection, along with the files it needs, and drop the
 * files only an older release needed. The page is stored last: until its files are here, the
 * previous page and its files stay usable. */
async function keepShell(response) {
  if (!response.ok) return;
  const html = await response.clone().text();
  const needed = Array.from(html.matchAll(/(?:src|href)="(\/(?:assets|fonts)\/[^"]+)"/g), (match) => match[1]);
  if (!needed.some((file) => file.startsWith("/assets/"))) return; // some other page, not the app
  const assets = await caches.open(ASSETS);
  await Promise.all(needed.map(async (file) => (await assets.match(file)) || assets.add(file)));
  const shell = await caches.open(SHELL);
  await shell.put("/", response);
  for (const request of await assets.keys()) {
    const { pathname } = new URL(request.url);
    if (pathname.startsWith("/assets/") && !needed.includes(pathname)) await assets.delete(request);
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(fetch("/").then(keepShell).catch(() => {}));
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
          // Copied right away: once the browser starts reading the page, it's too late.
          event.waitUntil(keepShell(response.clone()).catch(() => {}));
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
