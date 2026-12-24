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
