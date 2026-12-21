// 렛츠아트 v2 서비스 워커
// - 앱 셸: 사전 캐시 (네트워크 우선, 실패 시 캐시)
// - data/v2: 빌드 해시(?v=)가 주소에 들어가므로 캐시 우선
// - 작품 이미지(R2·미술관 CDN): 캐시 우선 + 최대 400장 유지 → 오프라인 액자 재생
// - '오프라인 저장'(액자 설정)으로 받은 재생목록: 별도 캐시(la-offline), 앱을 업데이트해도 지우지 않음
//   → 미술관 서버나 우리 서버가 멈춰도 저장한 목록은 계속 보여준다 (Electric Objects 서버 종료 사례의 교훈)
const VERSION = "letsart-v2-37";
const OFFLINE = "la-offline";
const SHELL = `${VERSION}-shell`;
const DATA = `${VERSION}-data`;
const IMAGES = `${VERSION}-img`;
const BASE = new URL("./", self.location).pathname;
const SHELL_FILES = ["", "index.html", "frame.html", "explore.html", "collection.html", "settings.html", "me.html",
  "assets/app/app.css", "assets/app/home.css", "assets/app/pages.css", "assets/app/frame.css", "assets/app/core.js", "assets/app/docent.js", "assets/app/fx.js", "assets/app/frame.js", "assets/app/work.js", "assets/app/work.css",
  "manifest.webmanifest", "assets/icons/icon-192.png", "assets/icons/icon-512.png"].map((p) => BASE + p);
// 앱 셸 캐시 상한: 네비게이션 응답이 셸 캐시에 무제한으로 쌓이지 않게 한다.
const SHELL_MAX = 40;
const IMAGE_HOSTS = ["r2.dev", "images.metmuseum.org", "openaccess-cdn.clevelandart.org", "www.artic.edu", "upload.wikimedia.org", "images-assets.nasa.gov", "images.pexels.com", "images.unsplash.com"];

self.addEventListener("install", (e) => {
  self.skipWaiting();
  // addAll()은 파일 하나라도 실패하면 전체가 실패한다. 파일별로 받아서
  // 실패한 것만 기록하고, 나머지는 캐시한다. (work.html은 w/<id>.html로
  // 옮긴 구 주소 리다이렉트 스텁이라 셸 목록에서 뺐다.)
  e.waitUntil((async () => {
    const c = await caches.open(SHELL);
    const failed = [];
    for (const url of SHELL_FILES) {
      try {
        const res = await fetch(url, { cache: "no-cache" });
        if (res && res.ok) await c.put(url, res);
        else failed.push(url + " " + (res ? res.status : "no-response"));
      } catch (err) { failed.push(url + " " + err); }
    }
    if (failed.length) console.warn("[letsart-sw] shell cache failed:", failed);
    await trim(SHELL, SHELL_MAX);
  })());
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
      const hit = (await c.match(req)) || (await caches.open(OFFLINE).then((o) => o.match(req.url)));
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
      try {
        const res = await fetch(req);
        if (res.ok) { c.put(req, res.clone()); trim(DATA, 300); }
        return res;
      } catch (err) {
        // 오프라인: 빌드 번호(?v=)가 달라도 저장해 둔 같은 파일로
        const off = await caches.open(OFFLINE).then((o) => o.match(url.pathname, { ignoreSearch: true }));
        if (off) return off;
        throw err;
      }
    }));
    return;
  }

  // no-cache: 브라우저 HTTP 캐시(10분)가 낡은 CSS·JS 를 내주어 새 HTML 과 어긋나지 않도록 매번 서버에 확인(변경 없으면 304)
  e.respondWith(fetch(req, { cache: "no-cache" }).then((res) => {
    if (res.ok && (req.mode === "navigate" || url.pathname.includes("/assets/"))) caches.open(SHELL).then((c) => { c.put(req, res.clone()); trim(SHELL, SHELL_MAX); });
    return res;
  }).catch(() => caches.match(req, { ignoreSearch: req.mode === "navigate" }).then((r) => r || caches.match(BASE + "index.html"))));
});

// ------------------------------------------------------------ 재생목록 오프라인 저장
// 페이지 → { type: "offline-save", key, urls: [이미지·데이터 주소…] } / { type: "offline-clear" } / { type: "offline-status" }
// 진행 상황은 { type: "offline-progress", key, done, total, failed } 로 돌려준다.
self.addEventListener("message", (e) => {
  const msg = e.data || {};
  const reply = (m) => { if (e.source) e.source.postMessage(m); };
  if (msg.type === "offline-save" && Array.isArray(msg.urls)) {
    e.waitUntil((async () => {
      const c = await caches.open(OFFLINE);
      let done = 0, failed = 0;
      const urls = msg.urls.slice(0, 600);
      const queue = urls.slice();
      const worker = async () => {
        while (queue.length) {
          const u = queue.shift();
          try {
            if (!(await c.match(u, { ignoreSearch: u.includes("/data/v2/") }))) {
              const same = new URL(u, self.location).origin === self.location.origin;
              const res = await fetch(u, same ? {} : { mode: "no-cors", referrerPolicy: "no-referrer" });
              if (res && (res.ok || res.type === "opaque")) await c.put(same ? new URL(u, self.location).pathname : u, res);
              else failed++;
            }
          } catch (err) { failed++; }
          done++;
          if (done % 5 === 0 || done === urls.length) reply({ type: "offline-progress", key: msg.key, done, total: urls.length, failed });
        }
      };
      await Promise.all([worker(), worker(), worker(), worker()]);
    })());
  } else if (msg.type === "offline-clear") {
    e.waitUntil(caches.delete(OFFLINE).then(() => reply({ type: "offline-cleared" })));
  } else if (msg.type === "offline-status") {
    e.waitUntil(caches.open(OFFLINE).then((c) => c.keys()).then((k) => reply({ type: "offline-status", count: k.length })));
  }
});
