// 렛츠아트 v2 서비스 워커
// - 앱 셸: 사전 캐시 (네트워크 우선, 실패 시 캐시)
// - data/v2: 빌드 해시(?v=)가 주소에 들어가므로 캐시 우선
// - 작품 이미지(R2·미술관 CDN): 캐시 우선 + 최대 400장 유지 → 오프라인 액자 재생
const VERSION = "letsart-v2-7";
const SHELL = `${VERSION}-shell`;
const DATA = `${VERSION}-data`;
const IMAGES = `${VERSION}-img`;
const BASE = new URL("./", self.location).pathname;
const SHELL_FILES = ["", "index.html", "frame.html", "explore.html", "collection.html", "work.html", "settings.html",
  "assets/app/app.css", "assets/app/frame.css", "assets/app/core.js", "assets/app/docent.js", "assets/app/frame.js", "assets/app/work.js", "assets/app/work.css",
  "manifest.webmanifest", "assets/icons/icon-192.png", "assets/icons/icon-512.png"].map((p) => BASE + p);
const IMAGE_HOSTS = ["r2.dev", "images.metmuseum.org", "openaccess-cdn.clevelandart.org", "www.artic.edu", "upload.wikimedia.org", "images-assets.nasa.gov", "images.pexels.com", "images.unsplash.com"];

self.addEventListener("install", (e) => {
  self.skipWaiting();
  e.waitUntil(caches.open(SHELL).then((c) => c.addAll(SHELL_FILES)).catch(() => {}));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith("letsart") && !k.startsWith(VERSION)).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

async function trim(cacheName, max) {
  const c = await caches.open(cacheName);
  const keys = await c.keys();
  for (let i = 0; i < keys.length - max; i++) await c.delete(keys[i]);
}

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);

  if (IMAGE_HOSTS.some((h) => url.hostname.endsWith(h)) && req.destination === "image") {
    e.respondWith(caches.open(IMAGES).then(async (c) => {
      const hit = await c.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res && (res.ok || res.type === "opaque")) { c.put(req, res.clone()); trim(IMAGES, 400); }
      return res;
    }));
    return;
  }
  if (url.origin !== self.location.origin) return;

  if (url.pathname.includes("/data/v2/") && url.searchParams.has("v")) {
    e.respondWith(caches.open(DATA).then(async (c) => {
      const hit = await c.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) { c.put(req, res.clone()); trim(DATA, 300); }
      return res;
    }));
    return;
  }

  e.respondWith(fetch(req).then((res) => {
    if (res.ok && (req.mode === "navigate" || url.pathname.includes("/assets/"))) caches.open(SHELL).then((c) => c.put(req, res.clone()));
    return res;
  }).catch(() => caches.match(req, { ignoreSearch: req.mode === "navigate" }).then((r) => r || caches.match(BASE + "index.html"))));
});
