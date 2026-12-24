/*
 * Lanecast service worker: keeps the app itself usable on a weak or lost signal.
 *
 * - Pages: network first; the last good copy of the app's HTML is the offline fallback.
 * - Built files (/assets/, /icons/): cache first. Their names carry a content hash, so a
 *   cached copy is never stale; the cache is trimmed to the newest few dozen.
 * - The API (/api/) and other sites (map tiles, fonts) are never touched: live data and
 *   personal data are not stored here. The driver screen keeps its own small offline copy.
 */
const VERSION = "1";
const SHELL = `lanecast-shell-${VERSION}`;
const FILES = `lanecast-files-${VERSION}`;
const MAX_FILES = 80;

self.addEventListener("install", () => self.skipWaiting());

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((k) => k.startsWith("lanecast-") && k !== SHELL && k !== FILES).map((k) => caches.delete(k)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

async function trim(cache) {
  const keys = await cache.keys();
  await Promise.all(keys.slice(0, Math.max(0, keys.length - MAX_FILES)).map((k) => cache.delete(k)));
}

async function page(request) {
  try {
    const response = await fetch(request);
    if (response.ok && response.headers.get("content-type")?.includes("text/html")) {
      const copy = response.clone();
      caches.open(SHELL).then((c) => c.put("/", copy));
    }
    return response;
  } catch {
    return (await caches.match("/", { cacheName: SHELL })) ?? Response.error();
  }
}

async function file(request) {
  const cache = await caches.open(FILES);
  const hit = await cache.match(request);
  if (hit) return hit;
  const response = await fetch(request);
  if (response.ok) {
    await cache.put(request, response.clone());
    trim(cache);
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;
  if (request.mode === "navigate") event.respondWith(page(request));
  else if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/icons/")) event.respondWith(file(request));
});

/*
 * Push notifications (backend alerts/push.py). The server encrypts each message to this
 * browser; here it is shown, and a tap brings Lanecast forward at the page the message
 * names. Only paths on this site are followed, so a message can't send anyone elsewhere.
 */
function sitePath(value) {
  return typeof value === "string" && value.startsWith("/") && !value.startsWith("//") ? value : "/";
}

self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch {
    message = {};
  }
  const text = (value) => (typeof value === "string" ? value.slice(0, 300) : "");
  const tag = text(message.tag);
  event.waitUntil(
    self.registration.showNotification(text(message.title) || "Lanecast", {
      body: text(message.body),
      tag: tag || undefined,
      renotify: Boolean(tag), // a newer alert on the same trip replaces the old one, and still sounds
      requireInteraction: message.urgent === true,
      lang: text(message.lang) || undefined,
      dir: message.dir === "rtl" ? "rtl" : "auto",
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      data: { url: sitePath(message.url) },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(sitePath(event.notification.data?.url), self.location.origin).href;
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      const open = windows.find((w) => new URL(w.url).origin === self.location.origin);
      if (open) {
        await open.focus();
        if (open.url !== target && "navigate" in open) await open.navigate(target).catch(() => {});
        return;
      }
      await self.clients.openWindow(target);
    })(),
  );
});
